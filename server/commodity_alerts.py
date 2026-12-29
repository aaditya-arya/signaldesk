"""Explainable commodity intelligence decisions across 3 alert categories:
  1. breaking_material   — breaking shock, outage, consensus surprise, multi-model weather shock
  2. evolving_fundamental — significant single-model weather shift, seasonal inventory divergence,
                            macro real-yield/USD shift, or material outlook transition
  3. upcoming_catalyst   — pre-release preparation ahead of scheduled EIA / FOMC releases

Strict guarantees:
  - Never presents collection time (acquired_at) as publication time (fixes OFAC date discrepancies).
  - Never fabricates market consensus, live prices, or price-reaction probabilities.
  - Missing MCX price data never blocks an evidence-supported fundamental alert.
"""
from datetime import date, datetime, timedelta, timezone
from html import escape
from urllib.parse import urlsplit

from . import commodity, commodity_news, commodity_sources as sources
from .commodity_benchmarks import BENCHMARKS
from .notification_time import timing_line
from .news_importance import direction_badge
from .public_research import utc

LABELS = {'natural_gas': 'Natural Gas', 'crude_oil': 'Crude Oil', 'gold': 'Gold', 'silver': 'Silver'}
CATEGORY_LABELS = {
    'breaking_material': 'Breaking material development',
    'evolving_fundamental': 'Developing catalyst',
    'upcoming_catalyst': 'Upcoming scheduled catalyst',
    'context': 'Background context',
}
DIRECTION_LABELS = {
    'potentially_positive': 'Potentially bullish development',
    'potentially_negative': 'Potentially bearish development',
    'mixed': 'Mixed / conflicting fundamental signals',
    'uncertain': 'Direction undetermined — monitor confirmation',
    'undetermined': 'Direction undetermined — monitor confirmation',
}
MONITORING_HINTS = {
    'natural_gas': 'Next GFS & ECMWF runs, US dry-gas production, LNG feedgas demand, and Thursday EIA storage.',
    'crude_oil': 'Gasoline & distillate balances, Cushing stocks, refinery runs, OPEC+ notices, and Wednesday EIA report.',
    'gold': 'US 10Y real yields, broad USD index, Fed rate path, inflation prints, and CFTC positioning.',
    'silver': 'US real yields, USD trend, industrial/copper demand backdrop, and CFTC positioning.',
}


def decision(asset, key, as_of, title, facts, why, gaps, links, *, magnitude, threshold,
             received_at=None, time_label='Published (source)', observation_date=None, direction='uncertain',
             family=None, horizon='short', evidence_confidence='official_observation',
             alert_category=None, supporting=None, opposing=None):
    important = abs(magnitude) >= threshold
    cat = alert_category or ('breaking_material' if important else 'context')
    return {
        'asset': asset, 'key': key, 'as_of': as_of, 'title': title, 'facts': facts, 'why': why, 'gaps': gaps,
        'received_at': received_at, 'time_label': time_label, 'observation_date': observation_date, 'direction': direction,
        'links': links, 'importance': 'high' if important else 'watch',
        'alert_category': cat,
        'supporting_factors': list(supporting or []),
        'opposing_factors': list(opposing or []),
        'benchmark': BENCHMARKS[asset]['name'], 'family': family or key.split(':', 1)[0],
        'horizon': horizon, 'evidence_confidence': evidence_confidence,
        'urgency': 'breaking' if cat == 'breaking_material' else ('developing' if cat == 'evolving_fundamental' else 'routine'),
        'magnitude': magnitude,
        'explanation': f'Measured change {magnitude:+.2f}. Primary threshold {threshold:g} in the same units.',
    }


def inventory_decisions(gas, oil):
    report = gas.get('latest_release')
    if report:
        surprise = report['surprise']
        facts = (f"US Lower 48 storage changed {report['net_change_bcf']:+,} Bcf to {report['working_gas_bcf']:,} Bcf "
                 f"for the week ending {report['week_ending']}.")
        average = report.get('five_year_average_bcf')
        surplus_bcf = report.get('surplus_to_five_year_average_bcf')
        deficit = (average - report['working_gas_bcf']) / average if average else None
        if deficit is not None:
            facts += f" Stocks are {-deficit:+.1%} ({surplus_bcf:+,} Bcf) relative to the five-year average." if surplus_bcf is not None else f" Stocks are {-deficit:+.1%} relative to the five-year average."
        seasonal = report.get('seasonal_net_change_bcf')
        balance_reason = 'Weekly inventories update the Henry Hub supply-demand balance.'
        if seasonal is not None:
            difference = report['net_change_bcf']-seasonal
            facts += f" Seasonal change {seasonal:+g} Bcf. Storage gap moved from {report['prior_surplus_pct']:+.1f}% to {-deficit:+.1%}."
            balance_reason = (f"The weekly balance was {abs(difference):g} Bcf "
                              + ('looser' if difference>0 else 'tighter') + ' than seasonal.' if difference else
                              'The weekly change matched the seasonal reference.')
        if surprise.get('surprise_bcf') is None:
            significant_balance = (seasonal is not None and abs(report['net_change_bcf']-seasonal) >= 35) or (deficit is not None and abs(deficit) >= 0.05)
            supp = []
            opp = []
            # An ordinary winter draw is not independently bullish. Compare it
            # with the seasonal draw before assigning directional support.
            if seasonal is not None:
                deviation=report['net_change_bcf']-seasonal
                if deviation < 0:
                    supp.append(f"Weekly storage change was {abs(deviation):g} Bcf tighter than its seasonal reference.")
                elif deviation > 0:
                    opp.append(f"Weekly storage change was {abs(deviation):g} Bcf looser than its seasonal reference.")
            if surplus_bcf is not None and surplus_bcf > 0:
                opp.append(f"Total storage remains +{surplus_bcf:,} Bcf above the 5-year seasonal average.")
            elif surplus_bcf is not None and surplus_bcf < 0:
                supp.append(f"Total storage sits {surplus_bcf:,} Bcf below the 5-year seasonal average.")
            review = decision(
                'natural_gas', 'storage:' + report['week_ending'], report['released_at'], 'EIA weekly natural gas storage',
                facts, balance_reason,
                'Pre-release market consensus is unavailable. Forecasts and five-year averages are separate comparisons.',
                [report['source_url']], magnitude=report['net_change_bcf'], threshold=50,
                received_at=report.get('acquired_at'), time_label='Published (EIA)',
                alert_category='evolving_fundamental' if significant_balance else 'context',
                supporting=supp, opposing=opp,
            )
            review.update(
                importance='developing' if significant_balance else 'context',
                urgency='developing' if significant_balance else 'routine',
                explanation='EIA storage release evaluated on actual draw/build and 5-year seasonal balance; pre-release market consensus unavailable.',
                direction=('potentially_positive' if deficit is not None and deficit >= .05 else
                           'potentially_negative' if deficit is not None and deficit <= -.05 else 'uncertain'),
                evidence_group='eia_storage:'+report['week_ending'],
                comparisons={'absolute_change_bcf':report['net_change_bcf'],
                             'seasonal_deviation_bcf':report['net_change_bcf']-seasonal if seasonal is not None else None,
                             'consensus_surprise_bcf':None,
                             'stock_surplus_bcf':surplus_bcf},
            )
            yield review
        else:
            delta = surprise['surprise_bcf']
            expected = surprise['expectation']
            consensus_verified=bool(surprise.get('consensus_independently_verified'))
            tight_reinforce = deficit is not None and deficit >= .05 and delta <= -8
            is_breaking = consensus_verified and (abs(delta) >= 15 or tight_reinforce)
            is_evolving = abs(delta) >= 8
            review = decision(
                'natural_gas', 'storage:' + report['week_ending'], report['released_at'], 'EIA storage surprise',
                facts + f" Captured consensus was {expected['expected_net_change_bcf']:+g} Bcf. Surprise {delta:+g} Bcf.",
                'Storage was looser than expected.' if delta > 0 else 'Storage was tighter than expected.' if delta < 0 else 'Storage matched expectations.',
                'Weather, LNG feedgas, production and positioning can offset the inventory signal.',
                [report['source_url'], expected['source_url']], magnitude=delta, threshold=15,
                received_at=report.get('acquired_at'), time_label='Published (EIA)',
                direction='potentially_negative' if delta > 0 else 'potentially_positive' if delta < 0 else 'uncertain',
                evidence_confidence='official_actual_and_verified_consensus' if consensus_verified else 'official_actual_and_provisional_consensus',
                alert_category='breaking_material' if is_breaking else ('evolving_fundamental' if is_evolving else 'context'),
            )
            review['urgency'] = 'breaking' if is_breaking else ('developing' if is_evolving else 'scheduled')
            if tight_reinforce and consensus_verified:
                review.update(importance='high', explanation='Tighter-than-expected storage reinforced an existing seasonal inventory deficit.')
            elif is_evolving and not is_breaking:
                review.update(importance='developing')
            review.update(evidence_group='eia_storage:'+report['week_ending'],
                          comparisons={'absolute_change_bcf':report['net_change_bcf'],
                                       'seasonal_deviation_bcf':report['net_change_bcf']-seasonal if seasonal is not None else None,
                                       'consensus_surprise_bcf':delta,'stock_surplus_bcf':surplus_bcf})
            yield review

    if oil:
        baseline = oil.get('seasonal_typical_change_million_bbl')
        expectation = oil.get('consensus')
        consensus_verified=bool(expectation and expectation.get('verification')=='independently_verified_market_consensus')
        actual = oil['net_change_million_bbl']
        delta = actual - expectation['expected_net_change_million_bbl'] if expectation else (actual - baseline if baseline is not None else 0)
        facts = f"US commercial crude stocks changed {actual:+.2f}M bbl to {oil['stock_million_bbl']:.2f}M bbl (week ending {oil['week_ending']})."
        if expectation:
            facts += f" Captured consensus {expectation['expected_net_change_million_bbl']:+.2f}M. Surprise {delta:+.2f}M."
        if baseline is not None:
            facts += f" Seasonal 5-year median {baseline:+.2f}M (seasonal diff {actual - baseline:+.2f}M; seasonal median is not market consensus)."
        balance = oil.get('balance') or {}
        supp, opp = [], []
        if not expectation:
            opp.append('Pre-release market consensus unavailable; comparison uses historical seasonal median.')
        for field, label in (('gasoline', 'Gasoline stocks'), ('distillates', 'Distillate stocks'),
                             ('imports', 'Crude imports'), ('exports', 'Crude exports'), ('refinery_crude_input', 'Refinery crude runs')):
            row = balance.get(field) or {}
            if row.get('change') is not None:
                unit = 'M bbl/day' if 'per day' in row['unit'] else 'M bbl'
                val_m = row['change'] / 1000
                facts += f" {label} {val_m:+.2f} {unit}."
                if field in ('gasoline', 'distillates'):
                    (opp if val_m > 0 else supp).append(f"{label} changed {val_m:+.2f} {unit}.")
        product_moves = [balance.get(field, {}).get('change') for field in ('gasoline', 'distillates')]
        confirm = all(move is not None and move * delta > 0 for move in product_moves)
        disagree = all(move is not None and move * delta < 0 for move in product_moves)
        if delta > 0:
            opp.insert(0, f"Commercial crude build ({actual:+.2f}M bbl) ran {delta:+.2f}M looser than {'consensus' if expectation else 'seasonal median'}.")
        elif delta < 0:
            supp.insert(0, f"Commercial crude draw ({actual:+.2f}M bbl) ran {delta:+.2f}M tighter than {'consensus' if expectation else 'seasonal median'}.")
        why = ('Commercial crude and both refined product inventories moved in a consistent direction.'
               if confirm else 'Refined product inventories moved against the headline crude signal.' if disagree
               else 'Crude stocks reflect the balance of US production, trade timing and refinery runs.')
        gas_m = abs((balance.get('gasoline') or {}).get('change') or 0) / 1000
        dist_m = abs((balance.get('distillates') or {}).get('change') or 0) / 1000
        is_breaking = bool((consensus_verified and abs(delta) >= 4 and not disagree) or (confirm and abs(delta) >= 3))
        is_evolving = bool(not is_breaking and (abs(delta) >= 2.5 or abs(actual) >= 1.5 or gas_m >= 2.0 or dist_m >= 2.0))
        review = decision(
            'crude_oil', 'inventory:' + oil['week_ending'], oil['scheduled_at'], 'EIA weekly petroleum balance', facts, why,
            'Gasoline, distillate, Cushing inventories, refinery runs, OPEC+ and geopolitics can alter net impact. Seasonal median is not market consensus.',
            [oil['source_url'], sources.OIL_HISTORY] + ([expectation['source_url']] if expectation else []),
            magnitude=delta, threshold=4 if expectation else 6, received_at=oil.get('acquired_at'),
            time_label='Scheduled release (EIA)',
            direction='mixed' if disagree else 'potentially_negative' if delta > 0 else 'potentially_positive' if delta < 0 else 'uncertain',
            evidence_confidence=('official_actual_and_verified_consensus' if consensus_verified else
                                 'official_actual_and_provisional_consensus' if expectation else 'official_seasonal_comparison'),
            alert_category='breaking_material' if is_breaking else ('evolving_fundamental' if is_evolving else 'context'),
            supporting=supp, opposing=opp,
        )
        review.update(
            urgency='breaking' if is_breaking else ('developing' if is_evolving else 'scheduled'),
            importance='high' if is_breaking else ('developing' if is_evolving else 'watch'),
            evidence_group='eia_petroleum:'+oil['week_ending'],
            comparisons={'absolute_change_million_bbl':actual,
                         'seasonal_deviation_million_bbl':actual-baseline if baseline is not None else None,
                         'consensus_surprise_million_bbl':actual-expectation['expected_net_change_million_bbl'] if expectation else None},
            explanation=('Unexpected inventory change judged against captured consensus and product balances.'
                         if expectation else 'Seasonal inventory deviation assessed alongside refined products (distinct from market consensus).'),
        )
        yield review


def weather_decisions(weather, now, *, tight_storage=False, storage_surplus_bcf=None):
    from . import weather_intelligence as wi
    runs = [(name, run, utc(run['latest_issued_at'])) for name, run in weather.items() if run]
    runs = [item for item in runs if timedelta(0) <= now - item[2] <= timedelta(hours=24)]
    if not runs:
        return
    issue = max(item[2] for item in runs)
    start = issue.date() + timedelta(days=bool(issue.hour))
    for offset, horizon in ((0, 'immediate'), (5, 'short'), (10, 'medium')):
        days = [(start + timedelta(days=offset + day)).isoformat() for day in range(5)]
        normal_totals = {
            'hdd': sum(wi.seasonal_normal_dd(d)['hdd'] for d in days),
            'cdd': sum(wi.seasonal_normal_dd(d)['cdd'] for d in days),
            'gwhdd': sum(wi.seasonal_normal_dd(d)['gwhdd'] for d in days),
        }
        for metric, label in (('hdd', 'heating'), ('cdd', 'cooling')):
            changes = []
            for model, run, stamp in runs:
                if not all(day in run['daily'] for day in days):
                    continue
                # Enforce authentic per-model forecast horizon (e.g., reject 06Z/18Z ECMWF past 144h)
                if model in wi.MODEL_SPECS:
                    covered, _reason = wi.validate_horizon_coverage(model, stamp, days)
                    if not covered:
                        continue
                # Unrounded internal float arithmetic; round only for display
                prev = sum(float(run['daily'][day][metric]['previous']) for day in days)
                latest = sum(float(run['daily'][day][metric]['latest']) for day in days)
                delta = latest - prev
                pct = delta / prev if prev else None
                gw_latest = (
                    sum(float(run['daily'][day]['gwhdd']['latest']) for day in days)
                    if metric == 'hdd' and all('gwhdd' in run['daily'][day] for day in days) else None
                )
                gw_prev = (
                    sum(float(run['daily'][day]['gwhdd']['previous']) for day in days)
                    if metric == 'hdd' and all('gwhdd' in run['daily'][day] for day in days) else None
                )
                trend = wi.analyze_consecutive_trend(run.get('run_history') or [], days, metric)
                anomaly = latest - normal_totals[metric]
                regime = wi.classify_temperature_regime(delta, anomaly, metric)
                changes.append({
                    'model': model,
                    'label': 'GFS' if model.startswith('gfs') else 'ECMWF',
                    'run': run,
                    'stamp': stamp,
                    'previous': prev,
                    'latest': latest,
                    'change': delta,
                    'pct': pct,
                    'percent_change': pct * 100.0 if pct is not None else None,
                    'gwhdd_latest': gw_latest,
                    'gwhdd_change': (gw_latest - gw_prev) if (gw_latest is not None and gw_prev is not None) else None,
                    'normal': normal_totals[metric],
                    'anomaly_vs_normal': anomaly,
                    'regime': regime,
                    'trend': trend,
                    'dates': days,
                    'regional_revisions': wi.regional_forecast_revision(run.get('run_history') or [], days),
                    'model_initialized_at': run.get('model_initialized_at', run.get('latest_issued_at')),
                    'previous_initialized_at': run.get('previous_issued_at'),
                    'revision_step_hours': run.get('revision_step_hours'),
                    'provider_available_at': run.get('provider_available_at'),
                    'estimated_available_at': run.get('estimated_available_at'),
                    'availability_basis': run.get('availability_basis', 'nominal_lag_estimate'),
                    'first_seen_at': run.get('first_seen_at', run.get('latest_acquired_at')),
                    'collected_at': run.get('collected_at', run.get('latest_acquired_at')),
                    'population_weight_total_millions': wi.TOTAL_POPULATION_MILLIONS,
                    'division_count': run.get('division_count', len(wi.LOCATIONS)),
                })
            if not changes:
                continue
            leading = max(changes, key=lambda x: abs(x['change']))
            if abs(leading['change']) < 2.0:
                continue

            agreement = wi.assess_model_agreement(changes)
            positive = leading['change'] > 0
            opposing = any(x['change'] * leading['change'] < 0 and abs(x['change']) >= 5.0 for x in changes)
            any_opposite_sign = agreement['opposite_revision_direction']
            same_direction = len(changes) > 1 and all(x['change'] * leading['change'] > 0 and abs(x['change']) >= 1.5 for x in changes)
            severe_disagreement = agreement['severe_intensity_disagreement']
            still_warmer_than_normal = (
                metric == 'hdd' and positive and all(x['anomaly_vs_normal'] < -5.0 for x in changes)
            )
            any_warmer_than_normal = (
                metric == 'hdd' and positive and any(x['anomaly_vs_normal'] < -5.0 for x in changes)
            )
            consensus_high = (
                len(changes) > 1 and not severe_disagreement
                and all(x['change'] * leading['change'] > 0 and abs(x['change']) >= 8.0 and (x['pct'] is None or abs(x['pct']) >= 0.08) for x in changes)
            )
            consensus_developing = len(changes) > 1 and all(x['change'] * leading['change'] > 0 and abs(x['change']) >= 3.5 for x in changes)
            solo_high = (not severe_disagreement) and abs(leading['change']) >= 18.0 and (leading['pct'] is None or abs(leading['pct']) >= 0.15)
            solo_developing = abs(leading['change']) >= 12.0 and (leading['pct'] is None or abs(leading['pct']) >= 0.10)
            constrained = tight_storage and positive and leading['change'] >= 10.0

            is_breaking = (
                horizon != 'medium' and not severe_disagreement
                and (consensus_high or solo_high or constrained)
                and (not opposing or abs(leading['change']) >= 25.0)
            )
            is_evolving = (
                (not is_breaking) and (not opposing) and (not any_opposite_sign)
                and (solo_developing or consensus_developing or constrained)
                and (horizon != 'medium' or same_direction)
            )

            # Never emit an unqualified bullish badge when models severely disagree on intensity or revise oppositely
            if opposing or any_opposite_sign:
                direction = 'mixed'
            elif severe_disagreement:
                direction = 'mixed'
            else:
                direction = 'potentially_positive' if positive else 'potentially_negative'

            model_names = {'gfs' if m['model'].startswith('gfs') else 'ecmwf' for m in changes}
            missing_model = ('ECMWF' if 'ecmwf' not in model_names else ('GFS' if 'gfs' not in model_names else None))

            supp, opp = [], []
            if same_direction:
                agree_msg = (
                    f"Both GFS and ECMWF revised {'colder (higher heating demand)' if (metric == 'hdd' and positive) else 'warmer (lower heating demand)' if metric == 'hdd' else 'hotter' if positive else 'cooler'} "
                    f"for Days {offset+1}–{offset+5}."
                )
                (supp if positive else opp).append(agree_msg)
            elif any_opposite_sign:
                opp.append(f"Models revised in opposite directions for Days {offset+1}–{offset+5}; cross-model confirmation is absent.")
            elif len(changes) > 1:
                opp.append(f"Only one model showed a meaningful revision for Days {offset+1}–{offset+5}; cross-model confirmation is weak.")
            elif missing_model:
                opp.append(f"Equivalent Days {offset+1}–{offset+5} {missing_model} confirmation is unavailable (single-model revision).")

            if severe_disagreement:
                opp.append(
                    f"Models strongly disagree on absolute cold intensity "
                    f"({agreement['absolute_spread_pct']:.0f}% spread: {min(x['latest'] for x in changes):.1f} vs {max(x['latest'] for x in changes):.1f} {metric.upper()})."
                )
            if agreement['mixed_initialization_times']:
                inits_desc = ', '.join(
                    f"{x['label']} {utc(x['model_initialized_at']).strftime('%HZ')}" for x in changes
                )
                opp.append(f"Models have different initialization times ({inits_desc}); revisions cover different cycle intervals.")
            if still_warmer_than_normal:
                opp.append(
                    f"Both models remain warmer than the ~{normal_totals['hdd']:.0f} HDD seasonal normal despite turning colder."
                )
            elif any_warmer_than_normal:
                warm_models = [f"{x['label']} ({x['latest']:.1f} vs ~{normal_totals['hdd']:.0f} normal)" for x in changes if x['anomaly_vs_normal'] < -5.0]
                opp.append(f"Still warmer than seasonal normal in {', '.join(warm_models)}.")
            if horizon == 'medium':
                opp.append('Days 11–15 deterministic forecasts carry elevated meteorological uncertainty.')
            if storage_surplus_bcf is not None and storage_surplus_bcf > 0 and positive:
                opp.append(f"US storage remains +{storage_surplus_bcf:,} Bcf above its 5-year seasonal average.")
            elif storage_surplus_bcf is not None and storage_surplus_bcf < 0 and positive:
                supp.append(f"US storage sits {storage_surplus_bcf:,} Bcf below its 5-year seasonal average.")

            per_model_facts = []
            for x in changes:
                init_utc = utc(x['model_initialized_at']).strftime('%d %b %HZ')
                pct_s = f", {x['pct']:+.1%}" if x['pct'] is not None else ''
                norm_s = f" [vs ~{x['normal']:.0f} normal]"
                per_model_facts.append(
                    f"{x['label']} ({init_utc} run): {x['previous']:.1f} → {x['latest']:.1f} {metric.upper()} ({x['change']:+.1f}{pct_s}){norm_s}"
                )
            facts = f"Forecast period: {days[0]} to {days[-1]} (Days {offset+1}–{offset+5}, UTC). " + '; '.join(per_model_facts) + '.'
            temp_phrase = ('colder' if positive else 'warmer') if metric == 'hdd' else ('hotter' if positive else 'cooler')
            if opposing or any_opposite_sign:
                title = f"US {label} models diverging ({days[0]} to {days[-1]})"
            elif severe_disagreement:
                title = f"US forecast turning {temp_phrase}, models disagree on intensity ({days[0]} to {days[-1]})"
            elif still_warmer_than_normal:
                title = f"US forecast turning {temp_phrase}, still warmer than normal ({days[0]} to {days[-1]})"
            else:
                title = f"US forecast turning {temp_phrase} ({days[0]} to {days[-1]})"
            why = (
                'GFS and ECMWF revised in opposite directions; cross-model confirmation is absent.' if (opposing or any_opposite_sign) else
                f"Both models revised {temp_phrase}, but a {agreement['absolute_spread_pct']:.0f}% absolute HDD gap keeps heating-demand conviction low until models converge."
                if severe_disagreement else
                f"{'Colder' if (metric == 'hdd' and positive) else 'Warmer' if metric == 'hdd' else 'Hotter' if positive else 'Cooler'} "
                f"US forecasts could {'increase' if positive else 'reduce'} residential/power {label} demand and expected EIA storage withdrawals."
            )
            cat = 'breaking_material' if is_breaking else ('evolving_fundamental' if is_evolving else 'context')
            data_conf = (
                'under_verification_model_divergence' if severe_disagreement
                else 'multiple_deterministic_runs' if len(changes) > 1
                else 'single_deterministic_run'
            )
            # Never attribute a newer model's initialization time to an older model; store explicit per-model provenance
            per_model_provenance = {
                x['label']: {
                    'model': x['model'],
                    'model_initialized_at': x['model_initialized_at'],
                    'previous_initialized_at': x['previous_initialized_at'],
                    'revision_step_hours': x['revision_step_hours'],
                    'provider_available_at': x['provider_available_at'],
                    'estimated_available_at': x['estimated_available_at'],
                    'availability_basis': x['availability_basis'],
                    'first_seen_at': x['first_seen_at'],
                    'acquired_at': x['collected_at'],
                    'previous': round(x['previous'], 2),
                    'latest': round(x['latest'], 2),
                    'change': round(x['change'], 2),
                    'change_pct': round(x['percent_change'], 2) if x['percent_change'] is not None else None,
                    'normal': round(x['normal'], 2),
                    'anomaly_vs_normal': round(x['anomaly_vs_normal'], 2),
                    'regime': x['regime'],
                    'gwhdd_latest': round(x['gwhdd_latest'], 2) if x['gwhdd_latest'] is not None else None,
                    'gwhdd_change': round(x['gwhdd_change'], 2) if x['gwhdd_change'] is not None else None,
                    'trend': x['trend'],
                } for x in changes
            }
            review = decision(
                'natural_gas', f'weather:{start}:{offset}:{metric}:{direction}', max(x['stamp'] for x in changes).isoformat(),
                title, facts, why,
                'Deterministic forecast revision; verify confirmation on subsequent GFS/ECMWF runs, seasonal normal gap, production, and LNG feedgas.',
                [x['run']['latest_source'] for x in changes], magnitude=leading['change'], threshold=18,
                received_at=max((x['collected_at'] for x in changes), key=utc),
                time_label='Per-model forecast runs (UTC converted to IST)', direction=direction, family='weather', horizon=horizon,
                evidence_confidence=data_conf,
                alert_category=cat, supporting=supp, opposing=opp,
            )
            review.update(
                importance='high' if is_breaking else ('developing' if is_evolving else 'watch'),
                urgency='breaking' if is_breaking else ('developing' if is_evolving else 'routine'),
                explanation=(
                    'Multi-model or large immediate weather shock.' if is_breaking else
                    'Both models revised in the same direction, but severe absolute HDD intensity disagreement downgrades conviction.' if severe_disagreement else
                    'Significant developing weather revision; seasonal normal & cross-model context retained.' if is_evolving else
                    'Moderate weather update retained for trend tracking.'
                ),
                forecast_period={'start': days[0], 'end': days[-1], 'window': f'Days {offset+1}–{offset+5}', 'metric': metric},
                model_agreement=agreement,
                per_model_provenance=per_model_provenance,
                seasonal_normal_dd=round(normal_totals[metric], 2),
                storage_surplus_bcf=storage_surplus_bcf,
                forecast_evidence=[{
                    'model': x['model'], 'label': x['label'],
                    'previous': round(x['previous'], 3), 'latest': round(x['latest'], 3),
                    'change': round(x['change'], 3),
                    'percent_change': round(x['percent_change'], 2) if x['percent_change'] is not None else None,
                    'normal': round(x['normal'], 2), 'anomaly_vs_normal': round(x['anomaly_vs_normal'], 2),
                    'regime': x['regime'], 'dates': days,
                    'model_initialized_at': x['model_initialized_at'],
                    'previous_initialized_at': x['previous_initialized_at'],
                    'provider_available_at': x['provider_available_at'],
                    'estimated_available_at': x['estimated_available_at'],
                    'first_seen_at': x['first_seen_at'],
                    'collected_at': x['collected_at'],
                    'population_weight_total_millions': x['population_weight_total_millions'],
                    'division_count': x['division_count'],
                    'regional_revisions': x['regional_revisions'],
                } for x in changes],
                regions_affected=[{'model': x['label'], **region}
                                  for x in changes for region in x['regional_revisions'][:3]],
                weather_timestamps={
                    'per_model': {
                        x['label']: {
                            'model_initialized_at': x['model_initialized_at'],
                            'provider_available_at': x['provider_available_at'],
                            'estimated_available_at': x['estimated_available_at'],
                            'first_seen_at': x['first_seen_at'],
                            'acquired_at': x['collected_at'],
                        } for x in changes
                    },
                    'mixed_initialization_times': agreement['mixed_initialization_times'],
                    'model_initialized_at': max(x['stamp'] for x in changes).isoformat(),
                    'estimated_available_at': max((x['estimated_available_at'] for x in changes if x.get('estimated_available_at')), default=None),
                    'collected_at': max((x['collected_at'] for x in changes), key=utc),
                },
            )
            yield review


def metal_decisions(context, now):
    from . import cross_commodity as cc
    macro = context.get('macro') or {}
    positioning = context.get('positioning') or {}
    mcx_quotes = (context.get('mcx_benchmarks') or {}).get('quotes') or {}
    metals = cc.evaluate_precious_metals(macro, positioning, mcx_quotes)

    yields = macro.get('DFII10') or {}
    dollar = macro.get('DTWEXBGS') or {}
    copper = macro.get('PCOPPUSDM') or {}

    if (yields.get('change') is not None and dollar.get('change') is not None and dollar.get('value', 0) > 0
            and yields.get('comparison_period') == dollar.get('comparison_period') and yields.get('period') == dollar.get('period')
            and 0 <= (now.date() - date.fromisoformat(yields['period'])).days <= 4):
        bps = 100 * yields['change']
        dollar_change = 100 * dollar['change'] / (dollar['value'] - dollar['change']) if dollar['value'] > dollar['change'] else 0
        same_dir = bps * dollar_change > 0
        if same_dir or abs(bps) >= 10 or abs(dollar_change) >= 0.8:
            received = context['received_at'].get('macro')
            if received:
                is_breaking = same_dir and abs(bps) >= 15 and abs(dollar_change) >= 1.0
                is_evolving = (not is_breaking) and ((same_dir and (abs(bps) >= 8 or abs(dollar_change) >= 0.7)) or abs(bps) >= 12)
                cat = 'breaking_material' if is_breaking else ('evolving_fundamental' if is_evolving else 'context')
                gold_eval = metals['gold']
                opp_gold = list(gold_eval['opposing']) + ['ETF flows, central-bank buying, geopolitical risk and real-time futures positioning can offset yields/USD.']
                gold_dir = ('potentially_negative' if bps > 0 else 'potentially_positive') if same_dir else 'mixed'
                review = decision(
                    'gold', 'macro:' + yields['period'], received,
                    'US real yields & USD shifting together' if same_dir else 'US real yield / USD macro shift',
                    f"Over five observations to {yields['period']}, US 10Y real yields moved {bps:+.0f} bps (to {yields['value']:.2f}%) "
                    f"and the broad USD index moved {dollar_change:+.2f}% (to {dollar['value']:.2f}).",
                    'Higher US real yields and a firmer dollar raise the opportunity cost of holding non-yielding gold.' if bps > 0
                    else 'Softer US real yields and a weaker dollar ease macro headwinds for gold.',
                    'Distinguish actual Fed moves from changes in already-priced rate expectations; central-bank & ETF flows remain essential.',
                    [yields['source_url'], dollar['source_url']], magnitude=bps, threshold=15,
                    received_at=received, observation_date=yields['period'],
                    direction=gold_dir,
                    alert_category=cat, supporting=gold_eval['supporting'][:3], opposing=opp_gold[:3],
                )
                review.update(
                    importance='high' if is_breaking else ('developing' if is_evolving else 'watch'),
                    metals_context=gold_eval['metrics'],
                )
                yield review

                # Independent Silver conclusion (never blindly cloning Gold's direction when industrial regime diverges!)
                sil_eval = metals['silver']
                sil_dir = 'mixed' if sil_eval['recession_divergence_active'] else (
                    sil_eval['direction'] if sil_eval['direction'] != 'undetermined' else gold_dir
                )
                copper_note = (
                    f" Industrial backdrop: global copper ${copper['value']:,.0f}/t "
                    f"({copper['change']:+,.0f} vs {copper['comparison_period']})."
                    if copper.get('value') and copper.get('change') is not None
                    else ' Industrial demand & manufacturing PMI context unavailable locally.'
                )
                gs_note = (
                    f" Gold/Silver ratio {sil_eval['metrics']['gold_silver_ratio']:.1f}x."
                    if sil_eval['metrics'].get('gold_silver_ratio') is not None else ''
                )
                sil_why = (
                    'Safe-haven monetary support competes with weakening industrial demand (copper/production), producing a mixed Silver setup distinct from Gold.'
                    if sil_eval['recession_divergence_active'] else
                    review['why'] + ' Silver additionally depends on industrial, solar, and copper demand.'
                )
                yield {
                    **review, 'asset': 'silver', 'benchmark': BENCHMARKS['silver']['name'],
                    'direction': sil_dir,
                    'title': ('Silver faces monetary vs industrial divergence' if sil_eval['recession_divergence_active'] else review['title']),
                    'facts': review['facts'] + copper_note + gs_note,
                    'why': sil_why,
                    'supporting_factors': sil_eval['supporting'][:3],
                    'opposing_factors': sil_eval['opposing'][:3],
                    'importance': 'developing' if (is_breaking or is_evolving) else 'watch',
                    'alert_category': 'evolving_fundamental' if (is_breaking or is_evolving) else 'context',
                    'gaps': 'Silver combines monetary sensitivity with industrial/solar/electronics demand; copper, COMEX stocks, and Chinese PMI can diverge from gold.',
                    'metals_context': sil_eval['metrics'],
                }

    for asset in ('gold', 'silver'):
        row = context['positioning'].get(asset) or {}
        if (not row.get('previous_open_interest') or row.get('net_change') is None
                or (now.astimezone(commodity.EASTERN).date() - date.fromisoformat(row['positions_as_of'])).days != 3):
            continue
        shift = 100 * row['net_change'] / row['previous_open_interest']
        received = context['received_at'].get('positioning')
        if not received:
            continue
        review = decision(
            asset, 'positioning:' + row['positions_as_of'], received, 'Managed-money positioning shifted',
            f"CFTC futures-only data dated {row['positions_as_of']} show a {row['net_change']:+,} net-contract "
            f"change in managed-money positions, {shift:+.1f}% of prior open interest.",
            'A large change in speculative exposure matters for crowding and reversal risk.',
            'CFTC positions are delayed. The move alone gives no evidence of a change in industrial demand or physical supply.',
            [sources.COT_URL], magnitude=shift, threshold=5,
            received_at=received, observation_date=row['positions_as_of'],
            alert_category='context',
        )
        yield {**review, 'importance': 'context', 'explanation': 'Delayed positioning is useful context for crowding, not an immediate supply or demand catalyst.'}


def upcoming_catalyst_decisions(context, gas, oil, now):
    """Prepare pre-release intelligence 1 to 12 hours ahead of scheduled EIA & FOMC catalysts."""
    calendar = context.get('calendar') or []
    for ev in calendar:
        sched = ev.get('scheduled_at')
        if not sched:
            continue
        try:
            sched_dt = utc(sched)
        except Exception:
            continue
        hours_away = (sched_dt - now).total_seconds() / 3600.0
        if not (0.5 <= hours_away <= 12.0):
            continue
        label = ev.get('label') or ''
        low = label.lower()
        if 'natural gas' in low or 'storage' in low:
            asset = 'natural_gas'
            prior = gas.get('latest_release') or {}
            fc = context.get('upcoming_gas_forecast') or {}
            facts = f"Scheduled EIA Weekly Natural Gas Storage report in {hours_away:.1f} hours ({sched_dt.astimezone(commodity.INDIA).strftime('%d %b %I:%M %p IST')})."
            if fc.get('expected_net_change_bcf') is not None:
                facts += f" Captured individual estimate: {fc['expected_net_change_bcf']:+g} Bcf ({fc.get('forecast_provider', 'provider')})."
            else:
                facts += " Pre-release market consensus not captured."
            if prior.get('surplus_to_five_year_average_bcf') is not None:
                facts += f" Prior storage stood {prior['surplus_to_five_year_average_bcf']:+,} Bcf vs 5-year average."
            why = 'Scheduled EIA storage releases frequently drive sharp Henry Hub & MCX Natural Gas repricing when actual flows deviate from expectations.'
            links = [ev.get('source_url') or 'https://www.eia.gov/naturalgas/storage/']
        elif 'petroleum' in low or 'crude' in low:
            asset = 'crude_oil'
            facts = f"Scheduled EIA Weekly Petroleum Status Report in {hours_away:.1f} hours ({sched_dt.astimezone(commodity.INDIA).strftime('%d %b %I:%M %p IST')})."
            if oil and oil.get('net_change_million_bbl') is not None:
                facts += f" Prior week crude change was {oil['net_change_million_bbl']:+.2f}M bbl."
            facts += " Watch headline crude, Cushing, gasoline, distillates, and refinery utilization together."
            why = 'Weekly US crude & refined product balances are a primary scheduled catalyst for WTI, Brent, and MCX Crude Oil.'
            links = [ev.get('source_url') or 'https://www.eia.gov/petroleum/supply/weekly/']
        elif 'fomc' in low or 'federal reserve' in low:
            asset = 'gold'
            facts = f"Scheduled Federal Reserve FOMC statement in {hours_away:.1f} hours ({sched_dt.astimezone(commodity.INDIA).strftime('%d %b %I:%M %p IST')})."
            why = 'FOMC rate decisions and forward guidance directly move US real yields and USD — primary macro drivers for Gold & Silver.'
            links = [ev.get('source_url') or 'https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm']
        else:
            continue
        review = decision(
            asset, f"upcoming:{asset}:{ev.get('date_eastern')}", now.isoformat(),
            f"Upcoming catalyst · {label}", facts, why,
            'Pre-release preparation only; actual release numbers and market consensus surprise are not yet known.',
            links, magnitude=1, threshold=1,
            received_at=now.isoformat(), time_label='Scheduled release countdown',
            direction='uncertain', family='upcoming_catalyst', horizon='immediate',
            evidence_confidence='official_release_schedule', alert_category='upcoming_catalyst',
        )
        review.update(importance='scheduled', urgency='scheduled', scheduled_at=sched)
        yield review


def news_decisions(events):
    from . import cross_commodity as cc
    for event in events:
        result = event['interpretation']
        if not result or (result.get('family')=='central_bank_decision' and
                          (event.get('verification')!='official_publisher_detail' or not event.get('article_body'))):
            # Old title-only ECB rows remain in raw storage, never in analysis.
            continue
        cross = cc.evaluate_cross_commodity_event(result['headline'], event.get('article_body') or result['fact'])
        geo = cc.classify_geopolitical_event(result['headline'], event.get('article_body') or result['fact']) if result['family'] in ('opec_or_geopolitical_report', 'energy_sanctions') else None
        for asset in result['assets']:
            # STRICT TIMESTAMP INTEGRITY: NEVER substitute acquired_at for publication time!
            pub_ts = event.get('published_at')
            pub_date = event.get('public_date')
            direction = result['direction']
            # Prevent unverified geopolitical speculation headlines from firing strong bullish oil conclusions
            if geo and asset == 'crude_oil' and geo['severity_tier'] == 'geopolitical_speculation':
                direction = 'uncertain'
            item = decision(
                asset, 'news:' + event['id'], pub_ts, result['headline'][:180],
                result['fact'][:400], result['mechanism'], result['counterargument'], [event['url']],
                magnitude=0, threshold=1, received_at=event['acquired_at'],
                observation_date=pub_date if not pub_ts else None,
                direction=direction, family=result['family'], horizon=result['horizon'],
                evidence_confidence=event['verification'],
            )
            urgent = result['urgency'] == 'time_sensitive' and event['verification'] == 'official_publisher_detail'
            if geo and not geo['allow_breaking_alert']:
                urgent = False
            is_breaking = bool(urgent and pub_ts)
            is_evolving = bool(not is_breaking and result['family'] in ('energy_sanctions', 'lng_outage', 'lng_restart', 'fomc_decision', 'tropical_weather'))
            cat = 'breaking_material' if is_breaking else ('evolving_fundamental' if is_evolving else 'context')
            item.update(
                importance='high' if is_breaking else ('developing' if is_evolving else 'watch'),
                alert_category=cat,
                urgency='breaking' if is_breaking else ('developing' if is_evolving else result['urgency']),
                news_id=event['id'], facility=result['facility'], operating_state=result['operating_state'],
                international_lng_direction=result['international_lng_direction'],
                geopolitical_severity=geo,
                cross_commodity_impact=cross,
                explanation='Primary-source event and benchmark-specific mechanism. Undisclosed quantities are left open.',
            )
            yield item


def assess(path=commodity.DB, *, now=None, inventory_only=False):
    now = now or datetime.now(timezone.utc)
    context = {} if inventory_only else sources.context_status(path)
    oil = commodity.oil_expectations(path, sources.latest_context(path, 'crude_oil')) if inventory_only and path.exists() else context.get('crude_oil')
    gas = commodity.status(path)
    updates = list(inventory_decisions(gas, oil))
    if context:
        storage = gas.get('latest_release') or {}
        tight = bool(storage and storage.get('five_year_average_bcf') and storage['working_gas_bcf'] <= .95 * storage['five_year_average_bcf'])
        surplus_bcf = storage.get('surplus_to_five_year_average_bcf') if storage else None
        updates.extend(weather_decisions(context['weather'], now, tight_storage=tight, storage_surplus_bcf=surplus_bcf))
        updates.extend(metal_decisions(context, now))
        updates.extend(upcoming_catalyst_decisions(context, gas, oil, now))
        updates.extend(news_decisions(commodity_news.recent(path, interpreted=True)))

    for item in updates:
        if item.get('as_of'):
            item['fresh'] = bool(timedelta(0) <= now - utc(item['as_of']) <= timedelta(hours=18))
        elif item.get('observation_date'):
            # Date-only notice (e.g. OFAC): fresh ONLY if official notice date is today or yesterday (NEVER based on acquired_at!)
            try:
                age_days = (now.astimezone(commodity.EASTERN).date() - date.fromisoformat(item['observation_date'])).days
                item['fresh'] = bool(0 <= age_days <= 1)
            except ValueError:
                item['fresh'] = False
        else:
            item['fresh'] = False
        base = {'breaking_material':8,'evolving_fundamental':6,'upcoming_catalyst':4,'context':2}.get(item.get('alert_category'),2)
        item['importance_score'] = base + int(item['fresh']) + int(item.get('evidence_confidence')=='official_actual_and_verified_consensus')
        item['importance_basis'] = 'Research priority: category base (2/4/6/8), +1 fresh, +1 official actual with independently verified consensus.'
    return updates


def render(item, *, outlook=None, mcx_quote=None, ai_investigation=None):
    """Render a mobile-first, 5-second scannable Commodity Intelligence Telegram alert without fabricated forecasts."""
    from .telegram_formatter import render_commodity_alert
    return render_commodity_alert(item, outlook=outlook, mcx_quote=mcx_quote, ai_investigation=ai_investigation)
