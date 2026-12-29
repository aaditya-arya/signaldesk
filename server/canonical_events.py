"""Canonical underlying event ledger, earliest-timestamp preservation, and insider history.

Solves two critical production failures:
  1. Duplicate exchange filings (BSE Press Release, NSE Press Release, BSE Reg 30 Cover Letter,
     NSE Cover Letter, NSE XBRL) are combined into ONE canonical underlying event while retaining
     every exchange source URL/provider/timestamp.
  2. Earliest verified public disclosure timestamp is preserved permanently on the canonical event
     and NEVER reset when a later duplicate arrives; delivery deduplication checks whether the
     canonical event was ALREADY delivered (never suppressing source #2 just because undelivered
     source #1 shared a PDF hash!).
  3. Tracks SEBI PIT / SAST insider transactions per (company_key, person) to surface repeated
     open-market buying/selling without confusing legal disclosures with unlawful insider trading.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

from . import research_store as store
from .public_research import utc


def initialize(db) -> None:
    db.executescript('''
        CREATE TABLE IF NOT EXISTS canonical_events(
            canonical_id TEXT PRIMARY KEY,
            company_key TEXT,
            ticker TEXT,
            event_category TEXT,
            earliest_published_at TEXT,
            first_discovered_at TEXT,
            delivered_alert_id TEXT,
            delivered_at TEXT,
            payload TEXT
        );
        CREATE INDEX IF NOT EXISTS ce_company_pub ON canonical_events(company_key, earliest_published_at DESC);
        CREATE TABLE IF NOT EXISTS canonical_event_sources(
            source_event_id TEXT PRIMARY KEY,
            canonical_id TEXT NOT NULL,
            provider TEXT,
            category TEXT,
            url TEXT,
            source_sha256 TEXT,
            published_at TEXT,
            acquired_at TEXT,
            payload TEXT
        );
        CREATE INDEX IF NOT EXISTS ces_canonical ON canonical_event_sources(canonical_id);
        CREATE INDEX IF NOT EXISTS ces_sha ON canonical_event_sources(source_sha256);
        CREATE TABLE IF NOT EXISTS insider_transactions(
            id TEXT PRIMARY KEY,
            company_key TEXT,
            ticker TEXT,
            person_norm TEXT,
            person_name TEXT,
            role TEXT,
            action TEXT,
            mode TEXT,
            shares INTEGER,
            value_inr REAL,
            tx_date TEXT,
            published_at TEXT,
            source_event_id TEXT,
            payload TEXT
        );
        CREATE INDEX IF NOT EXISTS it_company_person ON insider_transactions(company_key, person_norm, published_at DESC);
    ''')


def _norm_person(name: str | None) -> str:
    cleaned = re.sub(r'\b(?:mr|ms|mrs|shri|smt|dr|m/s)\b\.?', '', str(name or ''), flags=re.I)
    return re.sub(r'[^a-z0-9]', '', cleaned.lower())


def _canonical_category(fact: dict | None, decision: dict | None) -> str:
    cat = ((fact or {}).get('category') or '').lower()
    ev_type = ((decision or {}).get('event_type') or '').lower()
    if 'order' in cat or 'cancellation' in cat or ev_type in ('order_win', 'order_cancellation', 'contract_development'):
        return 'contract'
    if 'pit' in cat or 'insider' in cat or ev_type == 'insider_transaction':
        return 'insider_pit'
    if 'sast' in cat or 'pledge' in cat or ev_type in ('sast_shareholding', 'promoter_pledge'):
        return 'sast_shareholding'
    if 'acquisition' in cat or ev_type in ('acquisition_disclosure', 'group_acquisition_update'):
        return 'acquisition'
    if 'commercial production' in cat or ev_type == 'commercial_production':
        return 'commercial_production'
    if 'financial results' in cat or ev_type in ('financial_results', 'earnings_update'):
        return 'earnings'
    if 'insolvency' in cat or ev_type == 'insolvency_or_debt_event':
        return 'insolvency'
    if 'restriction' in cat or ev_type == 'operational_restriction':
        return 'regulatory_restriction'
    if 'governance' in cat or ev_type == 'governance_exit':
        return 'governance'
    if 'capital allocation' in cat or ev_type in ('capital_allocation', 'capital_return_consideration'):
        return 'capital_allocation'
    return ev_type or 'general'


def _signature(event: dict, fact: dict | None, decision: dict | None) -> dict:
    fact = fact or {}
    decision = decision or {}
    amount = fact.get('order_value_cr') or fact.get('deal_value_cr')
    person_norm = _norm_person(fact.get('person_name'))
    shares = fact.get('shares')
    tx_date = fact.get('transaction_date')
    action = fact.get('transaction_action')
    blob = ' '.join(str(x or '') for x in (
        event.get('title'), event.get('description'), fact.get('summary'),
        fact.get('source_quote'), decision.get('what_happened'),
    ))
    stops = {
        'the', 'and', 'for', 'with', 'from', 'that', 'this', 'have', 'has', 'had', 'been', 'will',
        'limited', 'ltd', 'company', 'informed', 'exchange', 'regarding', 'intimation', 'disclosure',
        'regulation', 'sebi', 'subject', 'update', 'updates', 'press', 'release', 'order', 'contract',
        'india', 'indian', 'private', 'public', 'shares', 'equity', 'value', 'crore', 'crores', 'inr',
        'letter', 'dated', 'december', 'january', 'february', 'march', 'april', 'june', 'july',
        'august', 'september', 'october', 'november', 'bagging', 'receiving', 'orders', 'contracts',
    }
    tokens = {t for t in re.findall(r'[a-z0-9]{4,}', blob.lower()) if t not in stops and not t.isdigit()}
    return {
        'amount': float(amount) if isinstance(amount, (int, float)) and amount > 0 else None,
        'person_norm': person_norm,
        'shares': int(shares) if isinstance(shares, int) and shares > 0 else None,
        'tx_date': tx_date,
        'action': action,
        'tokens': sorted(tokens)[:40],
    }


def _same_underlying_event(cat: str, s_new: dict, s_old: dict) -> bool:
    if cat in ('insider_pit', 'sast_shareholding'):
        # Same insider + same shares (and matching date if both known) = same filing across BSE/NSE
        if s_new.get('person_norm') and s_old.get('person_norm') and s_new['person_norm'] != s_old['person_norm']:
            return False
        if s_new.get('shares') and s_old.get('shares') and s_new['shares'] != s_old['shares']:
            return False
        if s_new.get('tx_date') and s_old.get('tx_date') and s_new['tx_date'] != s_old['tx_date']:
            return False
        if s_new.get('person_norm') and s_new['person_norm'] == s_old.get('person_norm'):
            return True
        if s_new.get('shares') and s_new['shares'] == s_old.get('shares'):
            return True
    if s_new.get('amount') and s_old.get('amount'):
        hi = max(s_new['amount'], s_old['amount'])
        lo = min(s_new['amount'], s_old['amount'])
        return (hi - lo) / hi <= 0.02
    a, b = set(s_new.get('tokens') or ()), set(s_old.get('tokens') or ())
    if not a or not b:
        return False
    shared = a & b
    return len(shared) >= 2 and (len(shared) / max(1, min(len(a), len(b)))) >= 0.35


def _min_iso(a: str | None, b: str | None) -> str | None:
    if not a:
        return b
    if not b:
        return a
    try:
        return a if utc(a) <= utc(b) else b
    except (TypeError, ValueError):
        return min(a, b)


def link_event(db, event: dict, fact: dict | None, decision: dict | None) -> dict:
    """Attach an exchange announcement to its canonical underlying event, preserving earliest timestamp."""
    initialize(db)
    issuer = (decision or {}).get('issuer') or event.get('security_identity') or {}
    company_key = issuer.get('company_key') or issuer.get('isin') or ''
    ticker = issuer.get('ticker') or ''
    cat = _canonical_category(fact, decision)
    sha = event.get('source_sha256') or ''
    pub = event.get('published_at')
    acq = event.get('acquired_at')
    sig = _signature(event, fact, decision)

    matched = None
    # 1. Exact document SHA-256 match across exchanges
    if sha:
        row = db.execute(
            """SELECT c.* FROM canonical_event_sources s
               JOIN canonical_events c ON c.canonical_id = s.canonical_id
               WHERE s.source_sha256 = ? AND s.source_event_id <> ?
               ORDER BY c.earliest_published_at ASC LIMIT 1""",
            (sha, event['id']),
        ).fetchone()
        if row:
            matched = dict(row)

    # 2. Semantic same-event match within 24h for the same issuer & category
    if not matched and company_key and cat != 'general':
        ref_dt = utc(pub or acq) if (pub or acq) else datetime.now(timezone.utc)
        lo_iso = (ref_dt - timedelta(hours=24)).isoformat()
        hi_iso = (ref_dt + timedelta(hours=24)).isoformat()
        cands = db.execute(
            """SELECT * FROM canonical_events
               WHERE company_key = ? AND event_category = ?
                 AND COALESCE(earliest_published_at, first_discovered_at) BETWEEN ? AND ?
               ORDER BY earliest_published_at ASC LIMIT 20""",
            (company_key, cat, lo_iso, hi_iso),
        ).fetchall()
        for c in cands:
            cpay = json.loads(c['payload'] or '{}')
            if _same_underlying_event(cat, sig, cpay.get('signature') or {}):
                matched = dict(c)
                break

    if matched:
        cid = matched['canonical_id']
        earliest_pub = _min_iso(matched['earliest_published_at'], pub)
        first_disc = _min_iso(matched['first_discovered_at'], acq)
        cpay = json.loads(matched['payload'] or '{}')
        # Keep richest signature (e.g. if earlier was XBRL without amount or vice versa)
        old_sig = cpay.get('signature') or {}
        merged_sig = {
            'amount': old_sig.get('amount') or sig.get('amount'),
            'person_norm': old_sig.get('person_norm') or sig.get('person_norm'),
            'shares': old_sig.get('shares') or sig.get('shares'),
            'tx_date': old_sig.get('tx_date') or sig.get('tx_date'),
            'action': old_sig.get('action') or sig.get('action'),
            'tokens': sorted(set(old_sig.get('tokens') or ()) | set(sig.get('tokens') or ()))[:50],
        }
        cpay['signature'] = merged_sig
        db.execute(
            """UPDATE canonical_events
               SET company_key = COALESCE(NULLIF(company_key, ''), ?),
                   ticker = COALESCE(NULLIF(ticker, ''), ?),
                   earliest_published_at = ?, first_discovered_at = ?, payload = ?
               WHERE canonical_id = ?""",
            (company_key, ticker, earliest_pub, first_disc, store.encode(cpay), cid),
        )
        is_duplicate = True
        already_delivered = bool(matched.get('delivered_alert_id'))
        delivered_alert_id = matched.get('delivered_alert_id')
    else:
        cid = 'ce-' + store.fingerprint([company_key or event['id'], cat, event['id']])[:24]
        earliest_pub = pub
        first_disc = acq
        cpay = {'signature': sig, 'primary_event_id': event['id']}
        db.execute(
            """INSERT OR IGNORE INTO canonical_events
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (cid, company_key, ticker, cat, earliest_pub, first_disc, None, None, store.encode(cpay)),
        )
        is_duplicate = False
        already_delivered = False
        delivered_alert_id = None

    # Record this source sighting unconditionally so EVERY exchange source is retained
    src_cat = (fact or {}).get('category') or event.get('screen_status') or 'exchange_filing'
    db.execute(
        """INSERT OR REPLACE INTO canonical_event_sources
           VALUES(?,?,?,?,?,?,?,?,?)""",
        (
            event['id'], cid, event.get('provider'), src_cat, event.get('url'), sha,
            pub, acq, store.encode({'title': event.get('title'), 'description': (event.get('description') or '')[:300]}),
        ),
    )

    sources = [
        dict(r) for r in db.execute(
            """SELECT source_event_id, provider, category, url, source_sha256, published_at, acquired_at
               FROM canonical_event_sources WHERE canonical_id = ?
               ORDER BY COALESCE(published_at, acquired_at) ASC""",
            (cid,),
        ).fetchall()
    ]
    return {
        'canonical_id': cid,
        'earliest_published_at': earliest_pub,
        'first_discovered_at': first_disc,
        'is_duplicate_source': is_duplicate,
        'already_delivered': already_delivered,
        'delivered_alert_id': delivered_alert_id,
        'sources': sources,
    }


def mark_delivered(db, canonical_id: str | None, alert_id: str, delivered_at: str) -> None:
    if not canonical_id:
        return
    initialize(db)
    db.execute(
        """UPDATE canonical_events
           SET delivered_alert_id = COALESCE(delivered_alert_id, ?),
               delivered_at = COALESCE(delivered_at, ?)
           WHERE canonical_id = ?""",
        (alert_id, delivered_at, canonical_id),
    )


def record_insider_transaction(db, event: dict, fact: dict | None, issuer: dict | None) -> dict:
    """Persist a SEBI PIT / SAST insider transaction and return 90-day repeated-activity context."""
    initialize(db)
    if not fact or fact.get('category') not in ('SEBI PIT insider transaction disclosure', 'SAST shareholding disclosure'):
        return {}
    issuer = issuer or event.get('security_identity') or {}
    company_key = issuer.get('company_key') or issuer.get('isin') or ''
    ticker = issuer.get('ticker') or ''
    person = fact.get('person_name') or ''
    person_norm = _norm_person(person)
    action = fact.get('transaction_action') or 'unknown'
    mode = fact.get('transaction_mode') or 'unspecified'
    shares = fact.get('shares')
    value_inr = fact.get('transaction_value_inr')
    tx_date = fact.get('transaction_date') or (event.get('published_at') or '')[:10]
    pub = event.get('published_at') or event.get('acquired_at') or store.stamp()

    if not company_key or not person_norm:
        return {'prior_same_person_90d': [], 'prior_company_insiders_30d': [], 'repeated_insider_activity': False}

    tx_id = store.fingerprint([company_key, person_norm, action, shares or 0, tx_date])
    db.execute(
        """INSERT OR IGNORE INTO insider_transactions
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            tx_id, company_key, ticker, person_norm, person, fact.get('person_role'),
            action, mode, shares, value_inr, tx_date, pub, event['id'], store.encode(fact),
        ),
    )

    ref_dt = utc(pub) if pub else datetime.now(timezone.utc)
    cutoff_90 = (ref_dt - timedelta(days=90)).isoformat()
    cutoff_30 = (ref_dt - timedelta(days=30)).isoformat()

    prior_same = [
        dict(r) for r in db.execute(
            """SELECT id, person_name, role, action, mode, shares, value_inr, tx_date, published_at
               FROM insider_transactions
               WHERE company_key = ? AND person_norm = ? AND action = ? AND id <> ? AND published_at >= ?
               ORDER BY published_at DESC LIMIT 10""",
            (company_key, person_norm, action, tx_id, cutoff_90),
        ).fetchall()
    ]
    prior_others = [
        dict(r) for r in db.execute(
            """SELECT id, person_name, role, action, mode, shares, value_inr, tx_date, published_at
               FROM insider_transactions
               WHERE company_key = ? AND person_norm <> ? AND action = ? AND published_at >= ?
               ORDER BY published_at DESC LIMIT 10""",
            (company_key, person_norm, action, cutoff_30),
        ).fetchall()
    ]
    total_shares_90d = (shares or 0) + sum(int(r['shares'] or 0) for r in prior_same)
    return {
        'transaction_id': tx_id,
        'prior_same_person_90d': prior_same,
        'prior_company_insiders_30d': prior_others,
        'repeated_insider_activity': bool(prior_same or prior_others),
        'same_person_90d_count': 1 + len(prior_same),
        'same_person_90d_shares': total_shares_90d,
    }
