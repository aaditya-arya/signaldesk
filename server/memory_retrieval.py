"""Mechanism-based historical memory retrieval (Engine 3).

Retrieves comparable economic events strictly prior to ``decision_at`` by matching
economic mechanism, development description, industries, and catalyst — NEVER merely
matching company names — and strictly forbidding future outcome leakage
(``outcome.measured_at < decision_at``).

Historical analogues remain descriptive context only; unvalidated feedback never
automatically overrides live directional conclusions.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import intelligence_memory as memory

_STOP = {
    'the', 'and', 'for', 'with', 'from', 'that', 'this', 'have', 'has', 'had', 'been',
    'will', 'into', 'about', 'under', 'their', 'limited', 'ltd', 'company', 'india',
    'reported', 'disclosed', 'official', 'source', 'event', 'development', 'market',
    'share', 'shares', 'crore', 'inr', 'percent', 'year', 'quarter', 'period', 'based',
}


def _terms(text: str) -> set[str]:
    return {
        w[:-1] if len(w) > 4 and w.endswith('s') else w
        for w in re.findall(r'[a-z]{3,}', (text or '').lower())
        if w not in _STOP
    }


def retrieve_comparable_events(
    memory_path: Path | str,
    development: dict,
    *,
    decision_at: str,
    exclude_event_ids: set[str] | None = None,
    limit: int = 5,
    min_score: float = 0.14,
) -> list[dict]:
    """Retrieve strictly prior mechanism-comparable historical events & observed outcomes."""
    mpath = Path(memory_path)
    if not mpath.is_file():
        return []
    cutoff = memory.instant(decision_at)
    query_blob = ' '.join(
        str(development.get(k) or '')
        for k in ('title', 'economic_development', 'products', 'industries', 'geographies')
    )
    query_terms = _terms(query_blob)
    if not query_terms:
        return []

    excluded = set(exclude_event_ids or ())
    with memory.connect(mpath) as db:
        has_t = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='memory_assessments'").fetchone()
        if not has_t:
            return []
        rows = db.execute(
            '''SELECT a.id AS assessment_id, a.event_id, a.frozen_at, a.direction, a.mechanism,
                      e.subject_kind, e.subject_id, e.catalyst, e.published_at, e.payload AS event_payload,
                      a.payload AS assessment_payload
               FROM memory_assessments a
               JOIN memory_events e ON e.id = a.event_id
               WHERE a.frozen_at < ? AND e.published_at < ?
                 AND COALESCE(json_extract(a.payload, '$.decision'), '') NOT LIKE 'filtered%'
                 AND COALESCE(json_extract(a.payload, '$.assessment_kind'), '') != 'screening_filtered_without_document'
               ORDER BY a.frozen_at DESC
               LIMIT 1500''',
            (decision_at, decision_at),
        ).fetchall()

        outcome_rows = db.execute(
            '''SELECT assessment_id, horizon, observed_at, measured_at, payload
               FROM memory_outcomes
               WHERE measured_at < ?''',
            (decision_at,),
        ).fetchall()

    outcomes_by_aid: dict[str, list[dict]] = {}
    for o in outcome_rows:
        try:
            op = json.loads(o['payload'] or '{}')
        except ValueError:
            op = {}
        outcomes_by_aid.setdefault(o['assessment_id'], []).append({
            'horizon': o['horizon'],
            'observed_at': o['observed_at'],
            'measured_at': o['measured_at'],
            'return_pct': op.get('return_pct'),
            'excess_return_pct': op.get('excess_return_pct'),
            'evidence_status': op.get('evidence_status', 'provisional_unadjusted'),
        })

    scored: list[tuple[float, dict]] = []
    seen_clusters: set[str] = set()
    for r in rows:
        if r['event_id'] in excluded:
            continue
        try:
            ep = json.loads(r['event_payload'] or '{}')
            ap = json.loads(r['assessment_payload'] or '{}')
        except ValueError:
            continue
        # Exclude routine filtered / screening-noise records from economic mechanism analogues
        dec = str(ap.get('decision') or '')
        if dec.startswith('filtered') or ap.get('assessment_kind') == 'screening_filtered_without_document':
            continue
        # Double-check timezone-aware strict prior timestamp
        try:
            if memory.instant(r['frozen_at']) >= cutoff or memory.instant(r['published_at']) >= cutoff:
                continue
        except ValueError:
            continue
        cluster = ep.get('independent_cluster_id') or r['event_id']
        if cluster in seen_clusters:
            continue
        # Score on MECHANISM & CATALYST & DEVELOPMENT (not merely matching company name!)
        cand_blob = ' '.join(
            str(x or '')
            for x in (r['mechanism'], r['catalyst'], ap.get('development_title'), ep.get('catalyst'))
        )
        cand_terms = _terms(cand_blob)
        if not cand_terms:
            continue
        overlap = query_terms & cand_terms
        if len(overlap) < 2:
            continue
        jaccard = len(overlap) / max(1, len(query_terms | cand_terms))
        if jaccard < min_score:
            continue
        seen_clusters.add(cluster)
        outs = outcomes_by_aid.get(r['assessment_id']) or []
        scored.append((
            jaccard,
            {
                'assessment_id': r['assessment_id'],
                'event_id': r['event_id'],
                'subject_kind': r['subject_kind'],
                'subject_id': r['subject_id'],
                'catalyst': r['catalyst'],
                'public_at': r['published_at'],
                'frozen_at': r['frozen_at'],
                'direction': r['direction'],
                'mechanism': (r['mechanism'] or '')[:320],
                'alternative_explanations': (ap.get('alternative_explanations') or [])[:2],
                'similarity_score': round(jaccard, 4),
                'matched_terms': sorted(overlap)[:8],
                'outcomes': outs,
                'matching_basis': 'economic_mechanism_lexical_overlap_strictly_prior',
                'validated_causal_evidence': False,
            },
        ))

    scored.sort(key=lambda x: (-x[0], x[1]['frozen_at']))
    return [item for _, item in scored[:limit]]


def persist_analogues(memory_path: Path | str, assessment_id: str, analogues: list[dict]) -> int:
    """Persist retrieved analogue links in ``memory_analogues`` for Engine 3 auditability."""
    mpath = Path(memory_path)
    if not mpath.is_file() or not analogues or not assessment_id:
        return 0
    saved = 0
    with memory.connect(mpath) as db:
        for a in analogues:
            aid = a.get('assessment_id')
            if not aid or aid == assessment_id:
                continue
            cur = db.execute(
                'INSERT OR IGNORE INTO memory_analogues(assessment_id, analogue_assessment_id, score, basis) VALUES(?,?,?,?)',
                (assessment_id, aid, float(a.get('similarity_score') or 0.0), a.get('matching_basis') or 'mechanism'),
            )
            saved += cur.rowcount
    return saved
