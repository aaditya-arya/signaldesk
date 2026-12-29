"""Chronological, leak-free learning & analogue feedback over frozen assessments and observed outcomes.

Strictly preserves the distinction between:
  1. stored_knowledge            — immutable events/assessments/outcomes in SQLite
  2. retrieved_analogues         — strictly prior context-matched historical cases (descriptive only)
  3. statistical_evaluation      — out-of-sample chronological holdout metrics
  4. validated_predictive_gain   — ONLY promoted when holdout beats baseline across >=30 events & >=10 test clusters

Never fabricates percentages, never uses future outcomes (measured_at >= decision_at), and never
claims the engine has learned merely because it stored another record.
"""
from __future__ import annotations

import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import median

from . import intelligence_memory as memory

MIN_EVENTS = 30
MIN_INDEPENDENT_CLUSTERS = 10
SUPPORTED_HORIZONS = ('5m', '15m', '30m', '60m', '120m', '240m', 'next_session', '1_session', '3_sessions', '5_sessions')


def _rows(path: Path, cutoff: str):
    memory.instant(cutoff)
    if not Path(path).is_file():
        return []
    with memory.connect(path) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='memory_outcomes'").fetchone():
            return []
        rows = db.execute('''SELECT a.id assessment_id,a.event_id,a.frozen_at,a.direction,
            a.payload assessment,e.subject_id,e.subject_kind,e.catalyst,e.payload event,
            o.horizon,o.observed_at,o.measured_at,o.payload outcome
            FROM memory_outcomes o JOIN memory_assessments a ON a.id=o.assessment_id
            JOIN memory_events e ON e.id=a.event_id
            WHERE o.measured_at < ? AND a.frozen_at < ?
            ORDER BY a.frozen_at,a.id''', (cutoff, cutoff)).fetchall()
    return [dict(row) for row in rows]


def comparables(path: Path, *, catalyst: str, subject_kind: str, horizon: str,
                decision_at: str, limit: int = 5) -> list[dict]:
    """No analogue can use an outcome measured at or after decision time."""
    rows = [r for r in _rows(path, decision_at) if r['catalyst'] == catalyst and
            r['subject_kind'] == subject_kind and r['horizon'] == horizon]
    seen = set()
    result = []
    for row in reversed(rows):
        if row['event_id'] in seen:
            continue
        seen.add(row['event_id'])
        outcome = json.loads(row['outcome'])
        result.append({'assessment_id': row['assessment_id'], 'event_id': row['event_id'],
                       'subject_id': row['subject_id'], 'frozen_at': row['frozen_at'],
                       'measured_at': row['measured_at'], 'horizon': horizon,
                       'return_pct': outcome.get('return_pct'),
                       'mfe_pct': outcome.get('mfe_pct'),
                       'mae_pct': outcome.get('mae_pct'),
                       'evidence_status': outcome.get('evidence_status', 'provisional')})
        if len(result) >= limit:
            break
    return result


def retrieve_analogues(path: Path, *, subject_kind: str, subject_id: str | None = None,
                       catalyst: str | None = None, horizon: str = '30m',
                       decision_at: str, context_filters: dict | None = None,
                       limit: int = 10) -> dict:
    """Retrieve strictly prior, independent-cluster historical analogues with optional regime filters.

    Example context_filters:
      {'storage_regime': 'above_normal', 'models_agreed': True, 'pre_event_direction': 'up'}
    """
    rows = _rows(path, decision_at)
    filters = context_filters or {}
    matched_by_cluster = {}
    for row in rows:
        if row['subject_kind'] != subject_kind:
            continue
        if subject_id and row['subject_id'] != subject_id:
            continue
        if catalyst and row['catalyst'] != catalyst:
            continue
        if horizon and row['horizon'] != horizon:
            continue
        event = json.loads(row['event'])
        assessment = json.loads(row['assessment'])
        outcome = json.loads(row['outcome'])
        ctx = {**event, **assessment, **(event.get('market_context') or {}), **(assessment.get('market_context') or {})}
        if any(ctx.get(k) != v for k, v in filters.items()):
            continue
        cluster = event.get('independent_cluster_id') or row['event_id']
        # Retain earliest frozen assessment per independent cluster (prevent duplicate-event inflation)
        if cluster not in matched_by_cluster:
            matched_by_cluster[cluster] = {
                'cluster_id': cluster,
                'assessment_id': row['assessment_id'],
                'event_id': row['event_id'],
                'subject_id': row['subject_id'],
                'catalyst': row['catalyst'],
                'direction': row['direction'],
                'frozen_at': row['frozen_at'],
                'measured_at': row['measured_at'],
                'horizon': row['horizon'],
                'return_pct': outcome.get('return_pct'),
                'mfe_pct': outcome.get('mfe_pct'),
                'mae_pct': outcome.get('mae_pct'),
                'pre_event_return_pct': outcome.get('pre_event_return_pct'),
                'excess_return_pct': outcome.get('excess_return_pct'),
            }

    analogues = sorted(matched_by_cluster.values(), key=lambda x: x['frozen_at'], reverse=True)
    valid_rets = [a['return_pct'] for a in analogues if isinstance(a.get('return_pct'), (int, float)) and math.isfinite(a['return_pct'])]
    directional_hits = []
    for a in analogues:
        r = a.get('return_pct')
        d = (a.get('direction') or '').lower()
        if isinstance(r, (int, float)) and math.isfinite(r) and d in ('positive', 'negative', 'potentially_positive', 'potentially_negative'):
            directional_hits.append(int((r > 0) == (d in ('positive', 'potentially_positive'))))
    n = len(valid_rets)
    tier = (
        'insufficient_historical_evidence' if n < 3 else
        'retrieved_historical_analogues_descriptive' if n < MIN_EVENTS else
        'candidate_for_out_of_sample_validation'
    )
    return {
        'subject_kind': subject_kind,
        'subject_id': subject_id,
        'catalyst': catalyst,
        'horizon': horizon,
        'decision_at': decision_at,
        'context_filters': filters,
        'matched_independent_clusters': len(analogues),
        'observed_return_samples': n,
        'median_return_pct': round(median(valid_rets), 3) if n >= 1 else None,
        'mean_return_pct': round(sum(valid_rets) / n, 3) if n >= 1 else None,
        'positive_return_rate': round(sum(1 for r in valid_rets if r > 0) / n, 4) if n >= 3 else None,
        'directional_hit_rate': round(sum(directional_hits) / len(directional_hits), 4) if len(directional_hits) >= 3 else None,
        'evidence_tier': tier,
        'validated_for_operational_weighting': False,
        'note': (
            f'Insufficient independent historical outcomes ({n}) for reliable statistical inference.'
            if n < 3 else
            f'Descriptive summary over {n} strictly prior independent clusters (not a calibrated probability).'
        ),
        'analogues': analogues[:limit],
    }


def evaluate(path: Path, *, cutoff: str, horizon: str,
             catalyst: str | None = None, subject_kind: str | None = None,
             allow_promotion_check: bool = False) -> dict:
    """Evaluate existing frozen directions chronologically; emit descriptive holdout metrics."""
    rows = [r for r in _rows(path, cutoff) if r['horizon'] == horizon and
            (not catalyst or r['catalyst'] == catalyst) and
            (not subject_kind or r['subject_kind'] == subject_kind)]
    # One independent economic event per cluster; later duplicate revisions
    # cannot inflate sample size. The earliest frozen assessment is retained.
    unique = {}
    for row in rows:
        event = json.loads(row['event'])
        cluster = event.get('independent_cluster_id') or row['event_id']
        unique.setdefault(cluster, row)
    cohort = []
    missing = 0
    abstentions = 0
    forecast_errors = defaultdict(list)
    pre_post = []
    reversals = 0
    calibration = []
    mfe_vals, mae_vals, excess_vals, sector_excess_vals = [], [], [], []
    for cluster, row in unique.items():
        outcome = json.loads(row['outcome'])
        assessment = json.loads(row['assessment'])
        event = json.loads(row['event'])
        direction = (row['direction'] or '').lower()
        ret = outcome.get('return_pct')
        if direction in ('uncertain', 'undetermined', 'abstain', ''):
            abstentions += 1
            missing += 1
            continue
        if direction not in ('positive', 'negative', 'potentially_positive', 'potentially_negative') or not isinstance(ret, (int, float)) or not math.isfinite(ret):
            missing += 1
            continue
        target = int(ret > 0)
        vote = int(direction in ('positive', 'potentially_positive'))
        probability = assessment.get('frozen_research_probability')
        if isinstance(probability, (int, float)) and 0 <= probability <= 1:
            calibration.append((row['frozen_at'], float(probability), target))
        provider = assessment.get('forecast_provider')
        expected = event.get('expected_value')
        actual = event.get('actual_value')
        if provider and all(isinstance(v, (int, float)) and math.isfinite(v) for v in (expected, actual)):
            forecast_errors[provider].append(abs(actual - expected))
        before = outcome.get('pre_event_return_pct')
        if isinstance(before, (int, float)) and math.isfinite(before):
            pre_post.append((before, ret))
            if abs(before) >= 0.5 and before * ret < 0:
                reversals += 1
        if isinstance(outcome.get('mfe_pct'), (int, float)) and math.isfinite(outcome['mfe_pct']):
            mfe_vals.append(float(outcome['mfe_pct']))
        if isinstance(outcome.get('mae_pct'), (int, float)) and math.isfinite(outcome['mae_pct']):
            mae_vals.append(float(outcome['mae_pct']))
        if isinstance(outcome.get('excess_return_pct'), (int, float)) and math.isfinite(outcome['excess_return_pct']):
            excess_vals.append(float(outcome['excess_return_pct']))
        if isinstance(outcome.get('sector_excess_return_pct'), (int, float)) and math.isfinite(outcome['sector_excess_return_pct']):
            sector_excess_vals.append(float(outcome['sector_excess_return_pct']))
        cohort.append({'cluster': cluster, 'at': row['frozen_at'], 'target': target, 'vote': vote,
                       'ret': float(ret), 'provider': provider, 'catalyst': row['catalyst']})
    cohort.sort(key=lambda r: r['at'])
    n = len(cohort)
    split = max(1, int(n * 0.7))
    train, test = cohort[:split], cohort[split:]
    if not train or not test:
        return {
            'status': 'insufficient_evidence', 'events': n, 'missing': missing,
            'abstentions': abstentions,
            'learning_stage': 'stored_knowledge_only' if n == 0 else 'small_sample_descriptive',
            'validated_for_future_research': False, 'market_probability': None,
        }
    majority = int(sum(x['target'] for x in train) * 2 >= len(train))
    directional = sum(x['vote'] == x['target'] for x in test) / len(test)
    baseline = sum(majority == x['target'] for x in test) / len(test)
    false_positives = sum(x['vote'] != x['target'] for x in test) / len(test)
    provider = defaultdict(lambda: [0, 0])
    for x in test:
        if x['provider']:
            provider[x['provider']][0] += int(x['vote'] == x['target'])
            provider[x['provider']][1] += 1
    qualified = n >= MIN_EVENTS and len(test) >= MIN_INDEPENDENT_CLUSTERS
    out_of_sample_edge = qualified and (directional >= max(baseline + 0.05, 0.55))
    validated_flag = bool(allow_promotion_check and out_of_sample_edge)
    return {
        'status': 'validated_out_of_sample' if validated_flag else ('research_only' if qualified else 'insufficient_evidence'),
        'learning_stage': (
            'validated_predictive_improvement' if validated_flag else
            'statistical_learning_unpromoted' if qualified else
            'small_sample_descriptive'
        ),
        'events': n, 'missing': missing, 'abstentions': abstentions,
        'train_events': len(train), 'test_events': len(test),
        'chronological_train_end': train[-1]['at'],
        'directional_accuracy': round(directional, 4),
        'majority_baseline_accuracy': round(baseline, 4),
        'false_positive_rate': round(false_positives, 4),
        'mean_return_pct': round(sum(x['ret'] for x in test) / len(test), 4),
        'median_return_pct': round(median(x['ret'] for x in test), 4),
        'mean_mfe_pct': round(sum(mfe_vals) / len(mfe_vals), 4) if mfe_vals else None,
        'mean_mae_pct': round(sum(mae_vals) / len(mae_vals), 4) if mae_vals else None,
        'mean_benchmark_excess_return_pct': round(sum(excess_vals) / len(excess_vals), 4) if excess_vals else None,
        'mean_sector_excess_return_pct': round(sum(sector_excess_vals) / len(sector_excess_vals), 4) if sector_excess_vals else None,
        'provider_accuracy': {p: {'correct': a, 'events': b, 'accuracy': round(a / b, 4)} for p, (a, b) in provider.items()},
        'forecast_provider_mae': {p: {'mae': round(sum(v) / len(v), 3), 'events': len(v)}
                                  for p, v in forecast_errors.items()},
        'pre_post_pairs': len(pre_post),
        'mean_pre_event_return_pct': round(sum(x for x, _ in pre_post) / len(pre_post), 4) if pre_post else None,
        'mean_post_event_return_pct': round(sum(y for _, y in pre_post) / len(pre_post), 4) if pre_post else None,
        'post_event_reversal_rate': round(reversals / len(pre_post), 4) if pre_post else None,
        'brier_score_available_frozen_probabilities': (
            round(sum((p - y) ** 2 for _, p, y in calibration) / len(calibration), 4) if calibration else None),
        'calibration_sample_size': len(calibration),
        'validated_for_future_research': validated_flag,
        'market_probability': None,
        'qualification_note': (
            'Passed chronological out-of-sample gate (>=30 events, >=10 test clusters, >=+5pp over majority baseline).'
            if validated_flag else
            'Independent provenance, clustering, calibration and holdout review required before operational promotion.'
        ),
    }


def summary_report(path: Path, *, now: str | None = None) -> dict:
    """Cross-domain learning dashboard report across commodities & equities."""
    from datetime import datetime, timezone
    cutoff = now or datetime.now(timezone.utc).isoformat()
    if not Path(path).is_file():
        return {'status': 'memory_not_initialized', 'counts': {}, 'horizons': {}}
    with memory.connect(path) as db:
        counts = {}
        for tbl in ('memory_events', 'memory_assessments', 'memory_outcomes', 'memory_feedback', 'memory_legacy'):
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tbl,)).fetchone():
                counts[tbl] = db.execute(f'SELECT COUNT(*) FROM {tbl}').fetchone()[0]
            else:
                counts[tbl] = 0
    horizons = {}
    for h in ('30m', '60m', '240m', 'next_session', '5_sessions'):
        ev = evaluate(path, cutoff=cutoff, horizon=h)
        if ev.get('events', 0) > 0:
            horizons[h] = ev
    return {
        'as_of': cutoff,
        'counts': counts,
        'horizons': horizons,
        'learning_status': (
            'out_of_sample_evaluated' if horizons else
            'collecting_outcomes_awaiting_observed_horizons'
        ),
    }

