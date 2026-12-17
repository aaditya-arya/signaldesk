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
        if surprise.get('surprise_bcf') is None:
            significant_balance = (abs(report['net_change_bcf']) >= 35) or (deficit is not None and abs(deficit) >= 0.05)
            supp = []
            opp = ['Pre-release market consensus is unavailable; cannot measure an expectations surprise.']
            if report['net_change_bcf'] < 0:
                supp.append(f"Weekly net withdrawal of {report['net_change_bcf']:,} Bcf reduces working gas inventory.")
            elif report['net_change_bcf'] > 0:
                opp.append(f"Weekly net injection of +{report['net_change_bcf']:,} Bcf adds to inventory.")
            if surplus_bcf is not None and surplus_bcf > 0:
                opp.append(f"Total storage remains +{surplus_bcf:,} Bcf above the 5-year seasonal average.")
            elif surplus_bcf is not None and surplus_bcf < 0:
                supp.append(f"Total storage sits {surplus_bcf:,} Bcf below the 5-year seasonal average.")
            review = decision(
                'natural_gas', 'storage:' + report['week_ending'], report['released_at'], 'EIA weekly natural gas storage',
                facts, 'Weekly storage withdrawals or injections update the US Henry Hub supply-demand balance.',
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
            )
            yield review
        else:
            delta = surprise['surprise_bcf']
            expected = surprise['expectation']
            tight_reinforce = deficit is not None and deficit >= .05 and delta <= -8
            is_breaking = abs(delta) >= 15 or tight_reinforce
            is_evolving = abs(delta) >= 8
            review = decision(
                'natural_gas', 'storage:' + report['week_ending'], report['released_at'], 'EIA storage surprise',
                facts + f" Captured consensus was {expected['expected_net_change_bcf']:+g} Bcf. Surprise {delta:+g} Bcf.",
                'Storage was looser than expected.' if delta > 0 else 'Storage was tighter than expected.' if delta < 0 else 'Storage matched expectations.',
                'Weather, LNG feedgas, production and positioning can offset the inventory signal.',
                [report['source_url'], expected['source_url']], magnitude=delta, threshold=15,
                received_at=report.get('acquired_at'), time_label='Published (EIA)',
                direction='potentially_negative' if delta > 0 else 'potentially_positive' if delta < 0 else 'uncertain',
                evidence_confidence='official_actual_and_retained_consensus',
                alert_category='breaking_material' if is_breaking else ('evolving_fundamental' if is_evolving else 'context'),
            )
            review['urgency'] = 'breaking' if is_breaking else ('developing' if is_evolving else 'scheduled')
            if tight_reinforce:
                review.update(importance='high', explanation='Tighter-than-expected storage reinforced an existing seasonal inventory deficit.')
            elif is_evolving and not is_breaking:
                review.update(importance='developing')
            yield review

    if oil:
        baseline = oil.get('seasonal_typical_change_million_bbl')
        expectation = oil.get('consensus')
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
        is_breaking = bool((expectation and abs(delta) >= 4 and not disagree) or (confirm and abs(delta) >= 3))
        is_evolving = bool(not is_breaking and (abs(delta) >= 2.5 or abs(actual) >= 1.5 or gas_m >= 2.0 or dist_m >= 2.0))
        review = decision(
            'crude_oil', 'inventory:' + oil['week_ending'], oil['scheduled_at'], 'EIA weekly petroleum balance', facts, why,
            'Gasoline, distillate, Cushing inventories, refinery runs, OPEC+ and geopolitics can alter net impact. Seasonal median is not market consensus.',
            [oil['source_url'], sources.OIL_HISTORY] + ([expectation['source_url']] if expectation else []),
            magnitude=delta, threshold=4 if expectation else 6, received_at=oil.get('acquired_at'),
            time_label='Scheduled release (EIA)',
            direction='mixed' if disagree else 'potentially_negative' if delta > 0 else 'potentially_positive' if delta < 0 else 'uncertain',
            evidence_confidence='official_actual_and_retained_consensus' if expectation else 'official_seasonal_comparison',
            alert_category='breaking_material' if is_breaking else ('evolving_fundamental' if is_evolving else 'context'),
            supporting=supp, opposing=opp,
        )
        review.update(
            urgency='breaking' if is_breaking else ('developing' if is_evolving else 'scheduled'),
            importance='high' if is_breaking else ('developing' if is_evolving else 'watch'),
            explanation=('Unexpected inventory change judged against captured consensus and product balances.'
                         if expectation else 'Seasonal inventory deviation assessed alongside refined products (distinct from market consensus).'),
        )
        yield review


def weather_decisions(weather, now, *, tight_storage=False, storage_surplus_bcf=None):
    runs = [(name, run, utc(run['latest_issued_at'])) for name, run in weather.items() if run]
    runs = [item for item in runs if timedelta(0) <= now - item[2] <= timedelta(hours=24)]
    if not runs:
        return
    issue = max(item[2] for item in runs)
    start = issue.date() + timedelta(days=bool(issue.hour))
    for offset, horizon in ((0, 'immediate'), (5, 'short'), (10, 'medium')):
        days = [(start + timedelta(days=offset + day)).isoformat() for day in range(5)]
        for metric, label in (('hdd', 'heating'), ('cdd', 'cooling')):
            changes = []
            for model, run, stamp in runs:
                if not all(day in run['daily'] for day in days):
                    continue
                prev = sum(run['daily'][day][metric]['previous'] for day in days)
                latest = sum(run['daily'][day][metric]['latest'] for day in days)
                delta = latest - prev
                changes.append((model, run, stamp, prev, latest, delta, delta / prev if prev else None))
            if not changes:
                continue
            leading = max(changes, key=lambda x: abs(x[5]))
            if abs(leading[5]) < 2:
                continue
            positive = leading[5] > 0
            opposing = any(x[5] * leading[5] < 0 and abs(x[5]) >= 5 for x in changes)
            any_opposite_sign = len(changes) > 1 and any(x[5] * leading[5] < 0 for x in changes)
            same_direction = len(changes) > 1 and all(x[5] * leading[5] > 0 and abs(x[5]) >= 1.5 for x in changes)
            consensus_high = len(changes) > 1 and all(
                x[5] * leading[5] > 0 and abs(x[5]) >= 8 and (x[6] is None or abs(x[6]) >= .08) for x in changes
            )
            consensus_developing = len(changes) > 1 and all(x[5] * leading[5] > 0 and abs(x[5]) >= 3.5 for x in changes)
            solo_high = abs(leading[5]) >= 18 and (leading[6] is None or abs(leading[6]) >= .15)
            # Significant single-model revision (e.g. GFS +15.7 HDD / +14.2% on Days 11-15) qualifies as evolving_fundamental
            solo_developing = abs(leading[5]) >= 12.0 and (leading[6] is None or abs(leading[6]) >= 0.10)
            constrained = tight_storage and positive and leading[5] >= 10

            is_breaking = (horizon != 'medium' and (consensus_high or solo_high or constrained)
                           and (not opposing or abs(leading[5]) >= 25))
            is_evolving = (not is_breaking) and (not opposing) and (not any_opposite_sign) and (solo_developing or consensus_developing or constrained)

            direction = 'mixed' if (opposing or any_opposite_sign) else ('potentially_positive' if positive else 'potentially_negative')
            model_names = {'gfs' if m.startswith('gfs') else 'ecmwf' for m, *_ in changes}
            missing_model = ('ECMWF' if 'ecmwf' not in model_names else ('GFS' if 'gfs' not in model_names else None))

            supp, opp = [], []
            if same_direction:
                agree_msg = (
                    f"Both GFS and ECMWF revised {'colder (higher heating demand)' if (metric == 'hdd' and positive) else 'warmer (lower heating demand)' if metric == 'hdd' else 'hotter' if positive else 'cooler'} "
                    f"for Days {offset+1}–{offset+5}."
                )
                (supp if positive else opp).append(agree_msg)
            elif any_opposite_sign:
                opp.append(
                    f"Models did not agree on direction for Days {offset+1}–{offset+5} (opposite-sign GFS vs ECMWF revisions; unconfirmed single-model shift)."
                )
            elif len(changes) > 1:
                opp.append(
                    f"Only one model showed a meaningful revision for Days {offset+1}–{offset+5}; cross-model confirmation is weak."
                )
            elif missing_model:
                opp.append(f"Equivalent Days {offset+1}–{offset+5} {missing_model} confirmation is currently unavailable (single-model revision).")
            if horizon == 'medium':
                opp.append('Days 11–15 deterministic forecasts carry elevated meteorological uncertainty.')
            if storage_surplus_bcf is not None and storage_surplus_bcf > 0 and positive:
                opp.append(f"US storage remains +{storage_surplus_bcf:,} Bcf above its 5-year seasonal average.")
            elif storage_surplus_bcf is not None and storage_surplus_bcf < 0 and positive:
                supp.append(f"US storage sits {storage_surplus_bcf:,} Bcf below its 5-year seasonal average.")

            facts = f"Days {offset+1}–{offset+5} ({days[0]} to {days[-1]} UTC), US population-weighted. "
            facts += '; '.join(
                f"{'GFS' if model.startswith('gfs') else 'ECMWF'} {prev:.1f} → {latest:.1f} {metric.upper()}"
                f" ({delta:+.1f}" + (f", {pct:+.1%}" if pct is not None else '') + ')'
                for model, _, _, prev, latest, delta, pct in changes
            ) + '.'
            temp_phrase = ('colder' if positive else 'warmer') if metric == 'hdd' else ('hotter' if positive else 'cooler')
            title = (
                f"US {label} models diverging (Days {offset+1}–{offset+5})"
                if (opposing or any_opposite_sign)
                else f"US forecast turning {temp_phrase} (Days {offset+1}–{offset+5})"
            )
            why = (
                'GFS and ECMWF revised in opposite directions; cross-model confirmation is absent.' if (opposing or any_opposite_sign) else
                f"{'Colder' if (metric == 'hdd' and positive) else 'Warmer' if metric == 'hdd' else 'Hotter' if positive else 'Cooler'} "
                f"US forecasts could {'increase' if positive else 'reduce'} residential/power {label} demand and expected EIA storage withdrawals."
            )
            cat = 'breaking_material' if is_breaking else ('evolving_fundamental' if is_evolving else 'context')
            review = decision(
                'natural_gas', f'weather:{start}:{offset}:{metric}:{direction}', max(x[2] for x in changes).isoformat(),
                title, facts, why,
                'Deterministic forecast revision; verify confirmation on subsequent GFS/ECMWF runs, production, and LNG feedgas.',
                [x[1]['latest_source'] for x in changes], magnitude=leading[5], threshold=18,
                received_at=max((x[1]['latest_acquired_at'] for x in changes), key=utc),
                time_label='Forecast run (UTC converted to IST)', direction=direction, family='weather', horizon=horizon,
                evidence_confidence='multiple_deterministic_runs' if len(changes) > 1 else 'single_deterministic_run',
                alert_category=cat, supporting=supp, opposing=opp,
            )
            review.update(
                importance='high' if is_breaking else ('developing' if is_evolving else 'watch'),
                urgency='breaking' if is_breaking else ('developing' if is_evolving else 'routine'),
                explanation=('Multi-model or large immediate weather shock.' if is_breaking else
                             'Significant developing weather revision; single-model confirmation gap explicitly noted.' if is_evolving else
                             'Moderate weather update retained for trend tracking.'),
                forecast_evidence=[{
                    'model': x[0], 'previous': x[3], 'latest': x[4], 'change': x[5],
                    'percent_change': x[6] * 100 if x[6] is not None else None, 'dates': days,
                    'model_initialized_at': x[1].get('model_initialized_at', x[1].get('latest_issued_at')),
                    'estimated_available_at': x[1].get('estimated_available_at'),
                    'collected_at': x[1].get('collected_at', x[1].get('latest_acquired_at')),
                    'population_weight_total_millions': x[1].get('population_weight_total_millions'),
                    'division_count': x[1].get('division_count'),
                } for x in changes],
                weather_timestamps={
                    'model_initialized_at': max(x[2] for x in changes).isoformat(),
                    'estimated_available_at': max((x[1].get('estimated_available_at') for x in changes if x[1].get('estimated_available_at')), default=None),
                    'collected_at': max((x[1]['latest_acquired_at'] for x in changes), key=utc),
                },
            )
            yield review


def metal_decisions(context, now):
    yields = context['macro'].get('DFII10') or {}
    dollar = context['macro'].get('DTWEXBGS') or {}
    copper = context['macro'].get('PCOPPUSDM') or {}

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
                opp_gold = ['ETF flows, central-bank buying, geopolitical risk and real-time futures positioning can offset yields/USD.']
                review = decision(
                    'gold', 'macro:' + yields['period'], received,
                    'US real yields & USD shifting together' if same_dir else 'US real yield / USD macro shift',
                    f"Over five observations to {yields['period']}, US 10Y real yields moved {bps:+.0f} bps (to {yields['value']:.2f}%) "
                    f"and the broad USD index moved {dollar_change:+.2f}% (to {dollar['value']:.2f}).",
                    'Higher US real yields and a firmer dollar raise the opportunity cost of holding non-yielding gold.' if bps > 0
                    else 'Softer US real yields and a weaker dollar ease macro headwinds for gold.',
                    'Market rate expectations, central-bank flows and live price confirmation remain essential.',
                    [yields['source_url'], dollar['source_url']], magnitude=bps, threshold=15,
                    received_at=received, observation_date=yields['period'],
                    direction=('potentially_negative' if bps > 0 else 'potentially_positive') if same_dir else 'mixed',
                    alert_category=cat, opposing=opp_gold,
                )
                review.update(importance='high' if is_breaking else ('developing' if is_evolving else 'watch'))
                yield review

                # Silver: combine monetary driver with copper industrial-demand backdrop
                copper_note = (
                    f" Industrial backdrop: global copper {copper['value']:,.0f} {copper['unit']} "
                    f"({copper['change']:+,.0f} vs {copper['comparison_period']})."
                    if copper.get('value') and copper.get('change') is not None
                    else ' Industrial demand & manufacturing PMI context unavailable locally.'
                )
                yield {
                    **review, 'asset': 'silver', 'benchmark': BENCHMARKS['silver']['name'],
                    'facts': review['facts'] + copper_note,
                    'importance': 'developing' if (is_breaking or is_evolving) else 'watch',
                    'alert_category': 'evolving_fundamental' if (is_breaking or is_evolving) else 'context',
                    'gaps': 'Silver combines monetary sensitivity with industrial/solar/electronics demand; copper and PMI trends can offset USD/yield moves.',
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
    for event in events:
        result = event['interpretation']
        for asset in result['assets']:
            # STRICT TIMESTAMP INTEGRITY: NEVER substitute acquired_at for publication time!
            pub_ts = event.get('published_at')
            pub_date = event.get('public_date')
            item = decision(
                asset, 'news:' + event['id'], pub_ts, result['headline'][:180],
                result['fact'][:400], result['mechanism'], result['counterargument'], [event['url']],
                magnitude=0, threshold=1, received_at=event['acquired_at'],
                observation_date=pub_date if not pub_ts else None,
                direction=result['direction'], family=result['family'], horizon=result['horizon'],
                evidence_confidence=event['verification'],
            )
            urgent = result['urgency'] == 'time_sensitive' and event['verification'] == 'official_publisher_detail'
            is_breaking = bool(urgent and pub_ts)
            is_evolving = bool(not is_breaking and result['family'] in ('energy_sanctions', 'lng_outage', 'lng_restart', 'fomc_decision', 'tropical_weather'))
            cat = 'breaking_material' if is_breaking else ('evolving_fundamental' if is_evolving else 'context')
            item.update(
                importance='high' if is_breaking else ('developing' if is_evolving else 'watch'),
                alert_category=cat,
                urgency='breaking' if is_breaking else ('developing' if is_evolving else result['urgency']),
                news_id=event['id'], facility=result['facility'], operating_state=result['operating_state'],
                international_lng_direction=result['international_lng_direction'],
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
    return updates


def render(item, *, outlook=None, mcx_quote=None):
    """Render an informative, structured Commodity Intelligence Telegram alert without fabricated forecasts."""
    cat = item.get('alert_category') or ('breaking_material' if item.get('importance') == 'high' else 'evolving_fundamental')
    cat_label = CATEGORY_LABELS.get(cat, 'Commodity update')
    if item.get('observation_date') and not item.get('as_of'):
        timing = f"Official notice date · {escape(item['observation_date'])} (exact time unavailable)"
    elif item.get('as_of'):
        timing = timing_line(item['time_label'], item['as_of'])
    else:
        timing = 'Timestamp requires verification'

    supp = list(item.get('supporting_factors') or [])
    opp = list(item.get('opposing_factors') or [])
    if outlook:
        item_key = item.get('key')
        item_title = item.get('title')
        for f in (outlook.get('supporting_factors') or [])[:3]:
            if isinstance(f, dict) and (f.get('event_key') == item_key or f.get('title') == item_title):
                continue
            line = f if isinstance(f, str) else f"{f.get('title')}: {f.get('fact')}"
            if line and line not in supp and len(supp) < 3:
                supp.append(line[:220])
        for f in (outlook.get('opposing_factors') or [])[:3]:
            if isinstance(f, dict) and (f.get('event_key') == item_key or f.get('title') == item_title):
                continue
            line = f if isinstance(f, str) else f"{f.get('title')}: {f.get('fact')}"
            if line and line not in opp and len(opp) < 3:
                opp.append(line[:220])
    if not opp and item.get('gaps'):
        opp.append(item['gaps'])

    if mcx_quote and mcx_quote.get('last_price'):
        pct_s = f" ({mcx_quote['change_pct']:+.2f}%)" if mcx_quote.get('change_pct') is not None else ''
        mcx_line = f"MCX {escape(mcx_quote['symbol'])} (exp {escape(mcx_quote['expiry'])}) · ₹{mcx_quote['last_price']:,.2f}{pct_s} · {escape(mcx_quote.get('freshness', ''))}"
    else:
        mcx_line = 'MCX price feed unavailable · Price-reaction probability unvalidated'
    fx_ref = (outlook or {}).get('international_reference', {}).get('usd_inr')
    if fx_ref and fx_ref.get('value'):
        mcx_line += f" · USD/INR ₹{fx_ref['value']:.2f}"

    links = ' · '.join(
        f'<a href="{escape(url, quote=True)}">Source {index}</a>'
        for index, url in enumerate(item.get('links') or [], 1) if urlsplit(url).scheme == 'https'
    )

    header_line = (
        f"<b>SignalDesk · Scheduled Reminder · Commodity · {LABELS[item['asset']]}</b>"
        if cat == 'upcoming_catalyst'
        else f"<b>SignalDesk · Fundamental Update · Commodity · {LABELS[item['asset']]}</b>"
    )
    lines = [
        header_line,
        f"<i>{escape(cat_label)}" + (" · Informational only (not directional)" if cat == 'upcoming_catalyst' else '') + "</i>",
        '',
        f"{direction_badge(item.get('direction'))} <b>{LABELS[item['asset']]} — {escape(item['title'])}</b>",
        f"{escape(item.get('benchmark', BENCHMARKS[item['asset']]['name']))}",
        timing,
        '',
        '<b>What changed</b>',
        escape(item['facts']),
        '',
        '<b>Why it matters</b>',
        escape(item['why']),
    ]
    if supp:
        lines += ['', '<b>Supporting factors</b>'] + [f"• {escape(s)}" for s in supp[:3]]
    if opp:
        lines += ['', '<b>Opposing factors &amp; gaps</b>'] + [f"• {escape(o)}" for o in opp[:3]]

    assess_label = DIRECTION_LABELS.get(item.get('direction'), 'Direction undetermined')
    if outlook and outlook.get('direction'):
        assess_label += f" (Overall outlook: {outlook['direction'].replace('_', ' ')})"
    lines += [
        '',
        f"<b>Assessment</b> · {escape(assess_label)}",
        f"<b>Monitoring</b> · {escape(MONITORING_HINTS.get(item['asset'], 'Next official releases and market confirmation.'))}",
        f"<i>Official data checks · No AI · {mcx_line}</i>",
    ]
    if links:
        lines.append(links)
    return '\n'.join(lines)
