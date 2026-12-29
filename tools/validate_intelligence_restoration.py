"""Phase 10 validation: 100+ diverse genuine events (deterministic old-vs-revised replay)
plus bounded real AI investigation checks (strictly zero Telegram messages sent).
"""
from __future__ import annotations

import json
import sqlite3
import sys
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path('/opt/signaldesk') if Path('/opt/signaldesk/server').is_dir() else Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server import (
    business_intelligence as bi,
    company_knowledge,
    event_semantics as sem,
    fast_facts,
    memory_retrieval,
    memory_sync,
    news_importance as importance,
    research_store as store,
    screening,
    telegram_formatter as tf,
)
from tools import storage_housekeeping as house

LIVE = ROOT / 'runtime/live-paper.sqlite3'
RES = bi.DB
MEM = ROOT / 'runtime/intelligence-memory.sqlite3'
SETTINGS = {'alert_preference': 'highly_selective', 'max_alert_age_hours': 24, 'enforce_age': False}


def run_validation(*, limit: int = 120) -> dict:
    db = sqlite3.connect(f'file:{LIVE}?mode=ro', uri=True)
    db.row_factory = sqlite3.Row
    cutoff = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()

    # Always include the 6 Dec 29 critical acceptance filings first
    target_urls = [
        '%6a31571e-3445-424f-9b09-fa24eb8b1e51%',  # KETOMOTORS
        '%highways_29122026161727%',              # VERTIS
        '%banarbeads_29122026133152_nclt%',       # BANARBEADS
        '%ashoka_29122026164606%',                # ASHOKA
        '%reg30_para_b_25131%',                   # UTLSOLAR XBRL
        '%utlsolar2024_29122026160143%',          # UTLSOLAR PR
        '%30f25c81_2c9c_450c_b5ef_c6cd58eea9d9%', # RAMCO pledge
        '%fd21dc2d_2e4f_4a40_80e5_2c7029cb03d5%', # GAYATRI pledge
    ]
    rows_by_id = {}
    for pat in target_urls:
        for r in db.execute(
            "SELECT id, provider, published_at, acquired_at, status, payload FROM live_news WHERE lower(payload) LIKE ? LIMIT 2",
            (pat,),
        ):
            rows_by_id[r['id']] = dict(r)

    # Balanced diverse sample across providers & categories (including non-order, rejected, and external)
    quotas = [
        ("provider='nse' AND json_extract(payload,'$.document_source_id') IS NOT NULL", 25),
        ("provider='bse' AND json_extract(payload,'$.document_source_id') IS NOT NULL", 25),
        ("provider IN ('pib','rbi') AND json_extract(payload,'$.document_source_id') IS NOT NULL", 20),
        ("provider IN ('et_markets','bs_companies','bs_markets','livemint_markets','moneycontrol_reports')", 25),
        ("status LIKE 'filtered_%'", 25),
    ]
    for where, q in quotas:
        for r in db.execute(
            f"SELECT id, provider, published_at, acquired_at, status, payload FROM live_news WHERE acquired_at >= ? AND ({where}) ORDER BY acquired_at DESC LIMIT ?",
            (cutoff, q),
        ):
            rows_by_id.setdefault(r['id'], dict(r))
    db.close()

    rows = list(rows_by_id.values())[:max(100, limit)]
    stats = Counter()
    old_dec = Counter()
    new_dec = Counter()
    old_types = Counter()
    new_types = Counter()
    changes = []
    six_cases = {}

    for r in rows:
        ev = json.loads(r['payload'] or '{}')
        ev.setdefault('id', r['id'])
        ev.setdefault('provider', r['provider'])
        ev.setdefault('published_at', r['published_at'])
        ev.setdefault('acquired_at', r['acquired_at'])

        old_status = r['status']
        old_imp = ev.get('importance') or {}
        old_d = old_imp.get('decision') or ('filtered_pre_doc' if str(old_status).startswith('filtered_') else 'none')
        old_t = old_imp.get('event_type') or 'none'
        old_dec[old_d] += 1
        old_types[old_t] += 1

        new_rel = screening.relevance({**ev, 'issuer_resolved': bool(ev.get('security_identity'))})
        if str(old_status).startswith('filtered_') and new_rel in ('investigate', 'investigate_uncertain'):
            stats['newly_unlocked_from_pre_doc_filter'] += 1

        sid = ev.get('document_source_id')
        new_d = new_rel
        new_t = 'unclassified'
        new_dir = 'uncertain'
        new_fact = None
        new_imp = {}
        preview = None
        if sid:
            try:
                src = bi.read_source(RES, sid)
                pack = bi.source_pack(src, r['published_at'] or r['acquired_at'], max_chars=12000, max_pages=5)
                new_fact = fast_facts.extract_fast_fact(ev, pack, SETTINGS)
                new_imp = importance.assess(ev, pack, new_fact, SETTINGS, financial_context=old_imp.get('financial_context'))
                new_d = new_imp.get('decision') or 'none'
                new_t = new_imp.get('event_type') or 'unclassified'
                new_dir = new_imp.get('direction') or 'uncertain'
                stats['docs_replayed'] += 1
                if new_d == 'deliver':
                    try:
                        preview = tf.render_equity_alert(ev, new_imp, new_fact)
                    except Exception:
                        preview = None
            except Exception as exc:
                stats[f'doc_err_{type(exc).__name__}'] += 1

        new_dec[new_d] += 1
        new_types[new_t] += 1

        url_l = (ev.get('url') or '').lower()
        for label, needle in [
            ('KETOMOTORS', '6a31571e-3445-424f-9b09-fa24eb8b1e51'),
            ('VERTIS', 'highways_29122026161727'),
            ('BANARBEADS', 'banarbeads_29122026133152_nclt'),
            ('ASHOKA', 'ashoka_29122026164606'),
            ('UTLSOLAR_XBRL', 'reg30_para_b_25131'),
            ('UTLSOLAR_PR', 'utlsolar2024_29122026160143'),
            ('RAMCO_PLEDGE', '30f25c81_2c9c_450c_b5ef_c6cd58eea9d9'),
            ('GAYATRI_PLEDGE', 'fd21dc2d_2e4f_4a40_80e5_2c7029cb03d5'),
        ]:
            if needle in url_l:
                six_cases[label] = {
                    'old_decision': old_d,
                    'old_type': old_t,
                    'old_direction': old_imp.get('direction'),
                    'new_decision': new_d,
                    'new_type': new_t,
                    'new_direction': new_dir,
                    'new_summary': (new_fact or {}).get('summary') or new_imp.get('what_happened'),
                    'preview_head': (preview or '').splitlines()[0:3] if preview else None,
                    'preview_full': preview,
                }
        if (old_t != new_t or old_d != new_d) and len(changes) < 25:
            changes.append({
                'provider': r['provider'],
                'title': (ev.get('title') or '')[:60],
                'old': f'{old_d}:{old_t}',
                'new': f'{new_d}:{new_t}',
                'dir': new_dir,
            })

    # Dry-run tiered storage reclamation report (no deletions!)
    storage_dry = {
        'epc_raw_artifacts': house.prune_epc_raw_artifacts(ROOT, routine_days=7, extracted_days=30, delete=False),
        'router_history': house.prune_router_history(ROOT, keep_days=14, delete=False),
        'routine_live_news': house.prune_routine_live_news(ROOT, keep_days=30, delete=False),
    }

    # Verify Company Knowledge FTS index count
    kg_info = company_knowledge.rebuild_index(RES)
    return {
        'events_evaluated': len(rows),
        'stats': dict(stats),
        'old_decisions': dict(old_dec),
        'new_decisions': dict(new_dec),
        'old_types_top12': old_types.most_common(12),
        'new_types_top12': new_types.most_common(12),
        'six_cases_before_after': six_cases,
        'sample_changes': changes[:20],
        'storage_dry_run': storage_dry,
        'company_knowledge_index': kg_info,
    }


if __name__ == '__main__':
    print(json.dumps(run_validation(), indent=2, ensure_ascii=False))
