"""Refresh experimental eligibility separately; refit only on new eligible rows."""
import argparse
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from server import business_intelligence as bi, fundamental as f, research_store as store
from server.research_experiments import run_experiments


def prospective_learning_candidates(db_path, *, include_labeled_replay=False):
    """Convert observed prospective outcomes into tier-separated experimental candidates.

    Provisional unadjusted outcomes enter Tier C experimental cohorts only and NEVER
    promote to verified Tier A training labels.
    """
    candidates = []
    if not Path(db_path).exists():
        return candidates
    with store.connect(db_path, readonly=True) as db:
        has_table = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='research_prospective_outcomes'").fetchone()
        if not has_table:
            return candidates
        rows = db.execute("""
            SELECT o.id AS task_id, o.assessment_id, o.state, o.payload AS task_payload,
                   a.payload AS assessment_payload
            FROM research_prospective_outcomes o
            JOIN research_prospective_assessments a ON a.id = o.assessment_id
            WHERE o.state LIKE 'observed%'
        """).fetchall()
    for r in rows:
        task = json.loads(r['task_payload'])
        if task.get('horizon') != '1_session':
            continue
        is_replay = (
            str(r['assessment_id']).startswith('replay-test')
            or 'REPLAYED_HISTORICAL_TEST_NOT_PROSPECTIVE' in r['assessment_payload']
            or 'REPLAYED_HISTORICAL_TEST_NOT_PROSPECTIVE' in r['task_payload']
        )
        if is_replay and not include_labeled_replay:
            continue
        obs = task.get('observation') or {}
        excess = obs.get('excess_return_pct') if obs.get('excess_return_pct') is not None else obs.get('excess_return_pp')
        stock_ret = obs.get('stock_return_pct')
        bench_ret = obs.get('benchmark_return_pct')
        exit_day = obs.get('exit_day')
        if excess is None or stock_ret is None or not exit_day:
            continue
        assessment = json.loads(r['assessment_payload'])
        event = assessment.get('original_news') or {}
        pub = assessment.get('news_publication_at') or event.get('published_at')
        if not pub:
            continue
        imp = event.get('importance') or {}
        fact = event.get('fast_fact') or {}
        mat = imp.get('order_revenue_ratio_pct')
        if mat is None and fact.get('order_value_cr') and (imp.get('financial_context') or {}).get('annual_revenue_cr'):
            mat = 100.0 * fact['order_value_cr'] / imp['financial_context']['annual_revenue_cr']
        if mat is None:
            continue
        verified = bool(obs.get('independently_verified_label') and obs.get('source_adjustments_verified'))
        tier = 'A' if verified else 'C'
        row_id = 'prospective-' + store.fingerprint([r['assessment_id'], task['company_id'], task['horizon']])[:24]
        pub_ist = datetime.fromisoformat(pub).astimezone(ZoneInfo('Asia/Kolkata'))
        outcome_after = f"{exit_day}T15:35:00+05:30"
        candidates.append({
            'id': row_id,
            'eligibility': 'research_verified' if verified else 'provisional',
            'eligible_for_training': verified,
            'research_verified': verified,
            'flags': [] if verified else ['provisional_unadjusted_prospective_observation'],
            'prospective_provenance': 'REPLAYED_HISTORICAL_TEST_NOT_PROSPECTIVE' if is_replay else 'live_prospective_observed',
            'event': {
                'identity_key': event.get('id') or r['assessment_id'],
                'company': task['company_id'],
                'public_lower': pub_ist.isoformat(),
                'public_at': pub_ist.isoformat(),
                'pdf_date': pub_ist.date().isoformat(),
                'title': event.get('title', task['company_id']),
                'economic_development': (assessment.get('analysis') or {}).get('development', {}).get('economic_development') or fact.get('summary') or event.get('description', ''),
                'kind': 'cancellation' if imp.get('event_type') == 'order_cancellation' else 'win',
                'contract_status': 'confirmed',
                'event_class': 'confirmed_order',
                'segment': 'prospective_equity',
                'order_value_cr': fact.get('order_value_cr'),
                'source_url': event.get('url'),
                'source_sha256': event.get('source_sha256'),
            },
            'features': {
                'materiality_pct': float(mat),
                'backlog_to_annual_revenue': None,
                'net_debt_to_annual_revenue': None,
                'annual_ebitda_margin_pct': None,
                'rally_20d_pct': None,
                'missing': [],
                'optional_model_inputs': {},
            },
            'pre_context': {},
            'volume_context': {},
            'outcomes': {
                '1D': {
                    'label': int(excess > 0),
                    'excess_return_pct': float(excess),
                    'stock_return_pct': float(stock_ret),
                    'benchmark_return_pct': float(bench_ret) if bench_ret is not None else None,
                    'outcome_public_after': outcome_after,
                    'status': obs.get('status'),
                }
            },
            'experimental_evidence': {
                'tier': tier,
                'meaning': 'Independently verified' if verified else 'Provisional observed outcome (experimental only)',
                'reasons': [] if verified else ['unverified_corporate_actions_and_label'],
                'complete_experimental_inputs': True,
                'experimental_model_eligible': True,
                'verified_training_eligibility_unchanged': verified,
                'adjusted_prices_independently_verified': verified,
            },
        })
    return candidates


def refresh(db_path=None, *, include_labeled_replay=False, output_dir=None):
    db_path = Path(db_path or bi.DB)
    baseline = f.ROOT/'research/results/historical-expansion/experiments.json'
    out_root = Path(output_dir or (f.ROOT/'research/results/live-learning'))
    out_root.mkdir(parents=True, exist_ok=True)
    # General catalyst evidence remains separate from the legacy order-feature
    # experiment and cannot promote any verified-training label.
    from server.catalyst_learning import sync_observed_prospective
    general = sync_observed_prospective(db_path, out_root/'general-catalysts.sqlite3')
    latest = out_root/'latest.json'
    old = json.loads(latest.read_text(encoding='utf-8')) if latest.exists() else json.loads(baseline.read_text(encoding='utf-8'))
    before = {p:store.fingerprint(p.read_bytes()) for p in [baseline,baseline.parent/'scorecard.json',f.ROOT/'research/results/current/experiments.json',f.ROOT/'research/results/current/scorecard.json']}
    old_results = f.RESULTS
    f.RESULTS = out_root/'eligibility'; f.RESULTS.mkdir(parents=True, exist_ok=True)
    try:
        report, rows = f.build()
    finally:
        f.RESULTS = old_results
    prospective = prospective_learning_candidates(db_path, include_labeled_replay=include_labeled_replay)
    existing_ids = {r['id'] for r in rows}
    prospective_added = [c for c in prospective if c['id'] not in existing_ids]
    rows = rows + prospective_added
    eligible = {r['id'] for r in rows if r['experimental_evidence']['experimental_model_eligible']}
    added = eligible - set(old['cohort']['ids'])
    verified_added = sum(1 for r in prospective_added if r['eligible_for_training'])
    result = {'checked_at': store.stamp(), 'eligible_records': len(eligible),
              'general_catalyst_feedback': general,
              'new_eligible_records': len(added), 'prospective_experimental_candidates': len(prospective_added),
              'verified_labels_added': verified_added, 'include_labeled_replay': include_labeled_replay,
              'refit': False, 'automatic_promotion': False}
    # One new eligible event warrants an exploratory refit; this confers no trust.
    if added or (include_labeled_replay and prospective_added):
        experiment = run_experiments(report, rows, f.ROOT)
        experiment['prospective_feedback'] = {'prospective_candidates_ingested': len(prospective_added),
            'verified_labels_added': verified_added, 'replayed_test_data_included': include_labeled_replay,
            'candidate_ids': [c['id'] for c in prospective_added]}
        dest = out_root/experiment['experiment_id']; dest.mkdir(parents=True, exist_ok=True)
        (dest/'experiments.json').write_text(json.dumps(experiment, indent=2), encoding='utf-8')
        latest.write_text(json.dumps(experiment, indent=2), encoding='utf-8')
        result['refit'] = True
        result['experiment_id'] = experiment['experiment_id']
    if any(store.fingerprint(p.read_bytes()) != digest for p, digest in before.items()):
        raise ValueError('Preserved study changed')
    (out_root/'status.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--include-labeled-replay', action='store_true')
    args = parser.parse_args()
    result = refresh(include_labeled_replay=args.include_labeled_replay)
    print(json.dumps(result))


if __name__=='__main__':main()
