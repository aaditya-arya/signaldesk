"""Shadow-mode ledger for Engine 2 open-ended / indirect economic investigations.

Allows validating new unbiased investigations (including external macro/policy/supply-chain
events naming no Indian company and previously unseen event types) safely WITHOUT sending
unvalidated notifications to live Telegram.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from . import research_store as store
from .telegram_formatter import render_intelligence_alert


def initialize(db: sqlite3.Connection) -> None:
    db.executescript('''
    CREATE TABLE IF NOT EXISTS engine2_shadow_results(
        id TEXT PRIMARY KEY,
        event_id TEXT,
        provider TEXT,
        event_type TEXT,
        is_external_indirect INTEGER DEFAULT 0,
        published_at TEXT,
        created_at TEXT,
        decision TEXT,
        review_status TEXT,
        payload TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS e2_shadow_created ON engine2_shadow_results(created_at DESC);
    ''')


def record_shadow(
    live_path: Path | str,
    event: dict,
    analysis: dict,
    decision: dict,
    *,
    is_external_indirect: bool = False,
    tokens: dict | None = None,
    latency_seconds: float | None = None,
) -> dict:
    """Persist an Engine 2 open-ended investigation result and its Type B Telegram preview."""
    dev = (analysis or {}).get('development') or {}
    hypotheses = ((analysis or {}).get('reasoning') or {}).get('hypotheses') or []
    review = (analysis or {}).get('financial_review') or {}
    ev_id = str(event.get('id') or '')
    rec_id = store.fingerprint([ev_id, analysis.get('id') or dev.get('title')])

    ev_quote = None
    if dev.get('evidence'):
        ev_quote = dev['evidence'][0].get('quote')
    inv_list = (hypotheses[0].get('unknowns') or hypotheses[0].get('counterarguments') or []) if hypotheses else []
    inv_text = inv_list[0] if inv_list else None
    sig_text = (hypotheses[0].get('materiality_basis') or decision.get('financial_materiality')) if hypotheses else None

    preview_html = None
    try:
        preview_html = render_intelligence_alert(
            title=dev.get('title') or event.get('title') or 'Economic Intelligence Finding',
            published_at=event.get('earliest_published_at') or event.get('published_at'),
            what_changed=dev.get('economic_development') or decision.get('what_happened') or '',
            affected_companies=[
                {'company_id': h.get('company_id'), 'direction': h.get('direction'), 'mechanism': h.get('mechanism')}
                for h in hypotheses[:4]
            ],
            significance=str(sig_text) if sig_text else None,
            evidence_quote=ev_quote,
            invalidation=inv_text,
            source_url=event.get('url'),
        )
    except ValueError:
        preview_html = None

    questions_investigated: list[str] = []
    for q in ((analysis or {}).get('research_questions') or dev.get('open_questions') or []):
        if q and str(q).strip():
            questions_investigated.append(str(q).strip())
    for h in hypotheses[:3]:
        for u in (h.get('unknowns') or [])[:2]:
            if u and str(u).strip() and str(u).strip() not in questions_investigated:
                questions_investigated.append(str(u).strip())
    company_evidence = []
    claims_by_id = {
        c.get('id'): c
        for c in (((analysis or {}).get('retrieval') or {}).get('claims') or [])
        if c.get('id')
    }
    for h in hypotheses[:4]:
        cited_quotes = []
        for cid in (h.get('connection_claim_ids') or [])[:3]:
            cl = claims_by_id.get(cid)
            if cl:
                cited_quotes.append({
                    'claim_id': cid,
                    'relationship': cl.get('relationship'),
                    'object': cl.get('object'),
                    'quote': ((cl.get('evidence') or {}).get('quote') or '')[:240],
                    'source_url': cl.get('source_url'),
                })
        company_evidence.append({
            'company_id': h.get('company_id'),
            'direction': h.get('direction'),
            'materiality': h.get('materiality'),
            'cited_claims': cited_quotes,
        })
    contradictory_evidence = []
    for h in hypotheses[:3]:
        for c in (h.get('counterarguments') or [])[:3]:
            if c and str(c).strip() and str(c).strip() not in contradictory_evidence:
                contradictory_evidence.append(str(c).strip())
    critique_issues = list(review.get('unsupported_or_overstated_claims') or [])

    payload = {
        'original_headline': event.get('title'),
        'title': dev.get('title') or event.get('title'),
        'development': dev,
        'hypotheses': hypotheses,
        'questions_investigated': questions_investigated[:6],
        'company_evidence': company_evidence,
        'contradictory_evidence': contradictory_evidence[:6],
        'critique_issues': critique_issues,
        'financial_review': review,
        'financial_review_status': analysis.get('financial_review_status'),
        'historical_memory_candidates': (analysis.get('historical_memory_candidates') or [])[:3],
        'decision': decision,
        'tokens': tokens or {},
        'latency_seconds': latency_seconds,
        'preview_html': preview_html,
        'source_url': event.get('url'),
    }
    now_s = store.stamp()
    with store.connect(live_path) as db:
        initialize(db)
        db.execute(
            '''INSERT OR REPLACE INTO engine2_shadow_results(
                   id, event_id, provider, event_type, is_external_indirect,
                   published_at, created_at, decision, review_status, payload
               ) VALUES(?,?,?,?,?,?,?,?,?,?)''',
            (
                rec_id,
                ev_id,
                event.get('provider') or '',
                decision.get('event_type') or 'unclassified',
                1 if is_external_indirect else 0,
                event.get('earliest_published_at') or event.get('published_at'),
                now_s,
                decision.get('decision') or 'investigate',
                analysis.get('financial_review_status') or '',
                store.encode(payload),
            ),
        )
    return {'id': rec_id, 'preview_html': preview_html, 'decision': decision.get('decision')}


def list_recent(live_path: Path | str, limit: int = 40) -> list[dict]:
    with store.connect(live_path, readonly=True) as db:
        has_t = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='engine2_shadow_results'").fetchone()
        if not has_t:
            return []
        rows = db.execute(
            'SELECT * FROM engine2_shadow_results ORDER BY created_at DESC LIMIT ?',
            (max(1, min(limit, 100)),),
        ).fetchall()
    out = []
    for r in rows:
        try:
            pay = json.loads(r['payload'] or '{}')
        except ValueError:
            pay = {}
        out.append({
            'id': r['id'],
            'event_id': r['event_id'],
            'provider': r['provider'],
            'event_type': r['event_type'],
            'is_external_indirect': bool(r['is_external_indirect']),
            'published_at': r['published_at'],
            'created_at': r['created_at'],
            'decision': r['decision'],
            'review_status': r['review_status'],
            **pay,
        })
    return out
