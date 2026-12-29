"""Persistent point-in-time commodity analyst assessments & pre-outcome evaluation ledger."""
import json
from datetime import datetime, timedelta, timezone

from . import commodity, commodity_alerts, commodity_sources as sources, research_store as store
from .commodity_benchmarks import BENCHMARKS
from .public_research import utc

HORIZONS = {'immediate': timedelta(days=2), 'short': timedelta(days=14), 'medium': timedelta(days=120)}
OPPOSITE = {'potentially_positive', 'potentially_negative'}


def initialize(path):
    commodity.initialize(path)
    with store.connect(path) as db:
        db.executescript('''
          CREATE TABLE IF NOT EXISTS commodity_outlook_snapshots(
            id INTEGER PRIMARY KEY, asset TEXT NOT NULL, captured_at TEXT NOT NULL,
            content_hash TEXT NOT NULL, payload TEXT NOT NULL);
          CREATE INDEX IF NOT EXISTS commodity_outlook_asset ON commodity_outlook_snapshots(asset,id DESC);
          CREATE TABLE IF NOT EXISTS commodity_assessment_ledger(
            id TEXT PRIMARY KEY, asset TEXT NOT NULL, captured_at TEXT NOT NULL,
            direction TEXT NOT NULL, category TEXT NOT NULL,
            mcx_symbol TEXT, entry_price REAL, outcome_status TEXT NOT NULL,
            payload TEXT NOT NULL);
          CREATE INDEX IF NOT EXISTS commodity_ledger_asset ON commodity_assessment_ledger(asset, captured_at DESC);
        ''')


def timestamp(item):
    if item.get('as_of'):
        return utc(item['as_of'])
    if item.get('observation_date'):
        return datetime.fromisoformat(item['observation_date']).replace(tzinfo=timezone.utc)
    return None


def outlook_direction(drivers):
    directions = {item['direction'] for item in drivers if item['confidence'] != 'open_status_unconfirmed'}
    if OPPOSITE <= directions:
        return 'mixed'
    return next(iter(directions & OPPOSITE), 'undetermined')


def macro_background(context):
    from .commodity_knowledge import normalize_monthly_volume
    for key, direction in (('dry_gas_production', 'potentially_negative'), ('lng_exports', 'potentially_positive'),
                           ('domestic_consumption', 'potentially_positive')):
        row = context.get('gas_flows', {}).get(key) or {}
        if row.get('value') is None or not row.get('period'):
            continue
        norm = normalize_monthly_volume(
            row['period'], row['value'], row.get('comparison_period'),
            row.get('comparison_value'), raw_change=row.get('change'),
        )
        if not norm.get('daily_rate'):
            continue
        daily_pct = norm.get('daily_change_pct')
        daily_diff = norm.get('daily_change')
        material_shift = bool(norm.get('material_daily_shift'))
        if material_shift and daily_diff is not None:
            rising = daily_diff > 0
            resolved_dir = direction if rising else (
                'potentially_positive' if direction == 'potentially_negative' else 'potentially_negative'
            )
            fact_tail = f"daily avg {daily_diff:+.2f} Bcf/day ({daily_pct:+.2f}%)"
        elif daily_diff is not None and daily_pct is not None:
            resolved_dir = 'uncertain'
            fact_tail = f"daily avg {daily_diff:+.2f} Bcf/day ({daily_pct:+.2f}%, essentially flat after {norm['days_in_month']}d vs {norm.get('comparison_days_in_month')}d calendar normalization)"
        else:
            resolved_dir = 'uncertain'
            fact_tail = 'no prior comparison period'
        prior_str = (
            f" vs {norm['comparison_daily_rate']:.2f} Bcf/day in {row['comparison_period']} ({norm['comparison_value']:,.0f} Bcf / {norm['comparison_days_in_month']}d)"
            if norm.get('comparison_daily_rate') is not None else ''
        )
        yield {
            'asset': 'natural_gas', 'key': key + ':' + row['period'], 'family': key, 'as_of': None,
            'observation_date': row['period'] + '-01', 'title': row['name'],
            'facts': f"{row['period']}: {norm['daily_rate']:.2f} Bcf/day ({row['value']:,.0f} Bcf / {norm['days_in_month']}d){prior_str}; {fact_tail}.",
            'why': 'Calendar-normalized US monthly flow in Bcf/day. Higher supply loosens the balance; higher use or exports tighten it, other flows equal.',
            'gaps': 'Monthly EIA flow totals lag daily operating conditions and must be normalized by days in month.',
            'links': [row['source_url']], 'direction': resolved_dir,
            'importance': 'context', 'alert_category': 'context', 'horizon': 'medium',
            'evidence_confidence': 'official_monthly_observation',
        }
    macro = context.get('macro') or {}
    y10 = macro.get('DFII10') or {}
    usd = macro.get('DTWEXBGS') or {}
    cop = macro.get('PCOPPUSDM') or {}
    if y10.get('value') is not None and y10.get('period'):
        ch = y10.get('change')
        d = 'potentially_negative' if (ch is not None and ch > 0.03) else ('potentially_positive' if (ch is not None and ch < -0.03) else 'uncertain')
        for asset in ('gold', 'silver'):
            yield {
                'asset': asset, 'key': 'macro_yield:' + y10['period'], 'family': 'macro', 'as_of': None,
                'observation_date': y10['period'], 'title': 'US 10Y Real Yield backdrop',
                'facts': f"US 10Y TIPS real yield at {y10['value']:.2f}% ({y10['period']})" + (f"; {ch*100:+.0f} bps vs {y10.get('comparison_period')}." if ch is not None else '.'),
                'why': 'Higher US real yields increase the opportunity cost of holding non-yielding bullion.',
                'gaps': 'Macro backdrop only; market rate expectations and ETF/central-bank flows can offset.',
                'links': [y10['source_url']], 'direction': d,
                'importance': 'context', 'alert_category': 'context', 'horizon': 'medium',
                'evidence_confidence': 'official_daily_observation',
            }
    if usd.get('value') is not None and usd.get('period'):
        ch = usd.get('change')
        d = 'potentially_negative' if (ch is not None and ch > 0.3) else ('potentially_positive' if (ch is not None and ch < -0.3) else 'uncertain')
        for asset in ('gold', 'silver'):
            yield {
                'asset': asset, 'key': 'macro_usd:' + usd['period'], 'family': 'macro', 'as_of': None,
                'observation_date': usd['period'], 'title': 'Broad US Dollar backdrop',
                'facts': f"Broad USD index at {usd['value']:.2f} ({usd['period']})" + (f"; {ch:+.2f} vs {usd.get('comparison_period')}." if ch is not None else '.'),
                'why': 'A firmer US dollar typically creates headwinds for USD-denominated precious metals.',
                'gaps': 'USD direction must be weighed alongside real yields and geopolitical safe-haven demand.',
                'links': [usd['source_url']], 'direction': d,
                'importance': 'context', 'alert_category': 'context', 'horizon': 'medium',
                'evidence_confidence': 'official_daily_observation',
            }
    if cop.get('value') is not None and cop.get('period'):
        ch = cop.get('change')
        d = 'potentially_positive' if (ch is not None and ch > 0) else ('potentially_negative' if (ch is not None and ch < 0) else 'uncertain')
        yield {
            'asset': 'silver', 'key': 'macro_copper:' + cop['period'], 'family': 'industrial_demand', 'as_of': None,
            'observation_date': cop['period'] if len(cop['period']) == 10 else cop['period'] + '-01',
            'title': 'Global Copper (Silver industrial proxy)',
            'facts': f"Global copper at ${cop['value']:,.0f}/t ({cop['period']})" + (f"; {ch:+,.0f} vs {cop.get('comparison_period')}." if ch is not None else '.'),
            'why': 'Silver carries substantial industrial/solar/electronics demand alongside its monetary drivers.',
            'gaps': 'Monthly global copper lags real-time industrial PMIs.',
            'links': [cop['source_url']], 'direction': d,
            'importance': 'context', 'alert_category': 'context', 'horizon': 'medium',
            'evidence_confidence': 'official_monthly_observation',
        }


def _commodity_unknowns(asset, drivers, context, mcx_quote):
    unknowns = []
    families = {d['family'] for d in drivers}
    if not mcx_quote or not mcx_quote.get('last_price'):
        unknowns.append('Live MCX futures price & basis unavailable.')
    if asset == 'natural_gas':
        if not any(d['family'] == 'storage' and d['confidence'] == 'official_actual_and_verified_consensus' for d in drivers):
            unknowns.append('Pre-release EIA storage market consensus unavailable.')
        models_present = set()
        for d in drivers:
            if d['family'] == 'weather':
                if 'GFS' in d['fact']:
                    models_present.add('GFS')
                if 'ECMWF' in d['fact']:
                    models_present.add('ECMWF')
        if models_present == {'GFS'}:
            unknowns.append('Matching ECMWF confirmation unavailable for current revision window.')
        elif models_present == {'ECMWF'}:
            unknowns.append('Matching GFS confirmation unavailable for current revision window.')
        unknowns.append('Daily real-time dry-gas production & LNG feedgas flows not directly metered (EIA monthly lags).')
    elif asset == 'crude_oil':
        if not any(d['family'] == 'inventory' and d['confidence'] == 'official_actual_and_verified_consensus' for d in drivers):
            unknowns.append('Pre-release EIA petroleum consensus unavailable (using seasonal median comparison).')
        if (context.get('sources') or {}).get('opec', {}).get('error'):
            unknowns.append('OPEC+ official release feed currently blocked/unavailable (HTTP 403).')
        unknowns.append('Cushing hub sub-breakdown and live tanker tracking not yet wired.')
    elif asset == 'gold':
        if 'macro' not in families:
            unknowns.append('Recent US real-yield / USD directional shift not yet confirmed.')
        unknowns.append('ETF holdings flows and central-bank monthly reserve purchases not yet connected.')
    elif asset == 'silver':
        if not (context.get('macro') or {}).get('PCOPPUSDM'):
            unknowns.append('Global industrial/copper demand proxy not yet refreshed.')
        unknowns.append('Global manufacturing PMI and solar-module silver demand feeds not yet connected.')
    return unknowns


def build(items, context, *, now):
    from .commodity_knowledge import COMMODITY_KNOWLEDGE, classify_horizon
    from . import cross_commodity as cc
    assets = {asset: {} for asset in BENCHMARKS}
    mcx_all = (context.get('mcx_benchmarks') or {}).get('quotes') or {}
    macro_all = context.get('macro') or {}
    metals_eval = cc.evaluate_precious_metals(macro_all, context.get('positioning') or {}, mcx_all)
    crude_balance = cc.evaluate_crude_balance(context.get('crude_oil'), macro_all)
    for item in sorted([*items, *macro_background(context)], key=lambda x: timestamp(x) or datetime.min.replace(tzinfo=timezone.utc), reverse=True):
        stamp = timestamp(item)
        if not stamp or stamp > now:
            continue
        horizon = item['horizon']
        age = now - stamp
        family = item['family']
        facility = item.get('facility')
        context_only = family == 'positioning' or (item.get('importance') == 'context' and family != 'storage')
        if age > HORIZONS[horizon] and item.get('operating_state') != 'disrupted':
            continue
        key = (family, facility or '', horizon, item.get('key', '').split(':')[-2] if family == 'weather' else '')
        if key in assets[item['asset']]:
            continue
        confidence = item['evidence_confidence']
        if age > HORIZONS[horizon]:
            confidence = 'open_status_unconfirmed'
        assets[item['asset']][key] = {
            'event_key': item['key'], 'family': family, 'title': item['title'], 'fact': item['facts'],
            'source_time': item.get('as_of'), 'source_date': item.get('observation_date'),
            'received_at': item.get('received_at'), 'direction': item['direction'],
            'horizon': horizon, 'intelligence_horizon': classify_horizon(family, horizon),
            'confidence': confidence, 'importance': item['importance'],
            'alert_category': item.get('alert_category', 'context'), 'urgency': item.get('urgency', 'routine'),
            'fresh': bool(item.get('fresh')), 'mechanism': item['why'], 'uncertainty': item['gaps'],
            'sources': item['links'], 'facility': facility, 'duration': None,
            'evidence_group':item.get('evidence_group') or item['key'],
            'comparisons':item.get('comparisons'),
            'operating_state': item.get('operating_state'), 'context_only': context_only,
            'international_lng_direction': item.get('international_lng_direction'),
            'supporting_notes': list(item.get('supporting_factors') or []),
            'opposing_notes': list(item.get('opposing_factors') or []),
        }

    result = {}
    for asset, by_factor in assets.items():
        drivers = list(by_factor.values())
        material = [item for item in drivers if not item['context_only'] and item['family'] not in ('fomc_decision', 'upcoming_catalyst')]
        supporting = [{'event_key': d['event_key'], 'title': d['title'], 'fact': d['fact'], 'fresh': d['fresh'], 'source': (d['sources'] or [None])[0]}
                      for d in drivers if d['direction'] == 'potentially_positive']
        seen_supp = {s['fact'] for s in supporting}
        for d in drivers:
            for note in d.get('supporting_notes') or []:
                if note and note not in seen_supp and len(supporting) < 6:
                    seen_supp.add(note)
                    supporting.append({'event_key': d['event_key'], 'title': d['title'], 'fact': note, 'fresh': d['fresh'], 'source': (d['sources'] or [None])[0]})
        opposing = [{'event_key': d['event_key'], 'title': d['title'], 'fact': d['fact'], 'fresh': d['fresh'], 'source': (d['sources'] or [None])[0]}
                    for d in drivers if d['direction'] == 'potentially_negative']
        seen_opp = {o['fact'] for o in opposing}
        for d in drivers:
            for note in d.get('opposing_notes') or []:
                if note and note not in seen_opp and len(opposing) < 6:
                    seen_opp.add(note)
                    opposing.append({'event_key': d['event_key'], 'title': d['title'], 'fact': note, 'fresh': d['fresh'], 'source': (d['sources'] or [None])[0]})
        mcx_q = mcx_all.get(asset)
        stamps = [d['source_time'] or d['source_date'] for d in drivers if d.get('source_time') or d.get('source_date')]
        fresh_n = sum(1 for d in drivers if d.get('fresh'))
        knowledge = COMMODITY_KNOWLEDGE.get(asset) or {}
        macro_all = context.get('macro') or {}
        fx_inr = macro_all.get('DEXINUS')
        intl_refs = {}
        if fx_inr:
            intl_refs['usd_inr'] = fx_inr
        if asset == 'natural_gas' and macro_all.get('DHHNGSP'):
            intl_refs['henry_hub_spot'] = macro_all['DHHNGSP']
        elif asset == 'crude_oil':
            if macro_all.get('DCOILWTICO'):
                intl_refs['wti_spot'] = macro_all['DCOILWTICO']
            if macro_all.get('DCOILBRENTEU'):
                intl_refs['brent_spot'] = macro_all['DCOILBRENTEU']
        elif asset in ('gold', 'silver'):
            if macro_all.get('DFII10'):
                intl_refs['us_10y_real_yield'] = macro_all['DFII10']
            if macro_all.get('DTWEXBGS'):
                intl_refs['broad_usd'] = macro_all['DTWEXBGS']
            if asset == 'silver' and macro_all.get('PCOPPUSDM'):
                intl_refs['copper_industrial'] = macro_all['PCOPPUSDM']
        cal_match = {
            'natural_gas': ('natural gas', 'storage', 'short-term energy'),
            'crude_oil': ('crude oil', 'petroleum', 'opec', 'short-term energy'),
            'gold': ('fomc', 'consumer price', 'employment', 'cpi'),
            'silver': ('fomc', 'consumer price', 'employment', 'cpi'),
        }[asset]
        upcoming_cals = [
            ev for ev in (context.get('calendar') or [])
            if any(tok in (ev.get('label') or '').lower() for tok in cal_match)
        ][:4]
        from . import learning_feedback
        mem_path = commodity.DB.parent / 'intelligence-memory.sqlite3'
        analogues_ctx = (
            learning_feedback.retrieve_analogues(
                mem_path, subject_kind='commodity', subject_id=asset,
                horizon='30m', decision_at=now.isoformat(), limit=5,
            ) if mem_path.is_file() else {
                'matched_independent_clusters': 0, 'observed_return_samples': 0,
                'evidence_tier': 'insufficient_historical_evidence',
                'validated_for_operational_weighting': False, 'analogues': [],
            }
        )
        result[asset] = {
            'asset': asset,
            'benchmark': BENCHMARKS[asset]['name'],
            'direction': outlook_direction(material),
            'historical_analogues': analogues_ctx,
            'evidence_sufficiency': 'sufficient_for_conditional_direction' if any(d['direction'] in OPPOSITE and d['confidence']!='open_status_unconfirmed' for d in material) else 'insufficient',
            'data_freshness': 'current' if any(d['fresh'] and d['direction'] in OPPOSITE for d in material) else 'older_or_unverified',
            'investigation_status': 'rule_assessed' if material else 'abstained_insufficient_evidence',
            'forecast_horizon': sorted({d['horizon'] for d in material}),
            'contradiction_status': ('cross_driver_conflict' if OPPOSITE <= {d['direction'] for d in material} else
                                     'within_source_or_unresolved' if any(d['direction']=='mixed' for d in material) else 'none'),
            'independent_evidence_groups':len({d['evidence_group'] for d in material}),
            'by_horizon': {h: outlook_direction([item for item in material if item['horizon'] == h]) for h in HORIZONS},
            'horizons_grouped': {
                'short_term': [d for d in drivers if d.get('intelligence_horizon') in ('short_term_catalyst', 'daily_development', 'weekly_development')],
                'medium_term': [d for d in drivers if d.get('intelligence_horizon') == 'medium_term_trend'],
                'structural': knowledge.get('structural_theses') or [],
            },
            'supporting_factors': supporting,
            'opposing_factors': opposing,
            'unknowns': _commodity_unknowns(asset, drivers, context, mcx_q),
            'structural_theses': knowledge.get('structural_theses') or [],
            'upcoming_catalysts': upcoming_cals,
            'international_reference': intl_refs,
            'economic_framework': {
                'primary_drivers': knowledge.get('primary_drivers') or [],
                'additional_drivers': knowledge.get('additional_drivers') or [],
                'primary_benchmark': knowledge.get('primary_benchmark'),
            },
            'evidence_freshness': {
                'fresh_drivers': fresh_n,
                'stale_drivers': len(drivers) - fresh_n,
                'newest_source': max(stamps) if stamps else None,
                'oldest_source': min(stamps) if stamps else None,
            },
            'mcx_context': mcx_q,
            'asset_analytics': (
                crude_balance if asset == 'crude_oil'
                else metals_eval['gold'] if asset == 'gold'
                else metals_eval['silver'] if asset == 'silver'
                else {'weather_models': sorted((context.get('weather') or {}).keys())}
            ),
            'invalidation_conditions': [
                s.get('watch_to_invalidate') for s in (knowledge.get('structural_theses') or []) if s.get('watch_to_invalidate')
            ] + (
                ['Subsequent GFS/ECMWF runs reverse the temperature revision or fail to converge on intensity.']
                if asset == 'natural_gas' else []
            ),
            'drivers': drivers,
            'unresolved': [item for item in drivers if item.get('operating_state') == 'disrupted'],
            'basis': 'Conditional fundamental drivers. No market probability.',
        }
    return result


def refresh(path=commodity.DB, *, now=None):
    now = now or datetime.now(timezone.utc)
    initialize(path)
    context = sources.context_status(path)
    current = build(commodity_alerts.assess(path, now=now), context, now=now)
    with store.connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        for asset, result in current.items():
            old = db.execute(
                'SELECT content_hash,payload FROM commodity_outlook_snapshots WHERE asset=? ORDER BY id DESC LIMIT 1',
                (asset,),
            ).fetchone()
            # Hash substantive driver content (excluding volatile captured_at) so unchanged polls never fire fake changes!
            digest = store.fingerprint({
                'direction': result['direction'],
                'drivers': [{k: d[k] for k in ('event_key', 'direction', 'importance', 'fact')} for d in result['drivers']],
            })
            if old and old['content_hash'] == digest:
                # Recompute freshness and evidence states even when the
                # substantive driver set has not changed since the snapshot.
                result['captured_at']=json.loads(old['payload']).get('captured_at')
                result['material_outlook_change']=False
                continue
            previous = json.loads(old['payload']) if old else {}
            new_keys = {driver['event_key'] for driver in result['drivers']}
            old_keys = {driver['event_key'] for driver in previous.get('drivers', [])}
            added = sorted(new_keys - old_keys)
            retired = sorted(old_keys - new_keys)
            dir_changed = bool(previous and previous.get('direction') != result['direction'])
            changes = []
            if dir_changed:
                prev_lbl = str(previous.get('direction') or 'undetermined').replace('_', ' ')
                cur_lbl = str(result['direction']).replace('_', ' ')
                changes.append(f"Outlook shifted from {prev_lbl} to {cur_lbl}.")
            if added:
                added_drivers = [d for d in result['drivers'] if d['event_key'] in added]
                if added_drivers:
                    for ad in added_drivers[:2]:
                        changes.append(f"{ad['title']}: {ad['fact']}")
                else:
                    changes.append(f"Added {len(added)} new driver(s).")
            if retired:
                changes.append(f"Retired {len(retired)} older driver(s).")
            material_change = bool(dir_changed or any(
                d['event_key'] in added and d.get('alert_category') in ('breaking_material', 'evolving_fundamental')
                for d in result['drivers']
            ))
            result.update(
                captured_at=now.isoformat(),
                previous_direction=previous.get('direction'),
                added_driver_keys=added,
                retired_driver_keys=retired,
                direction_changed=dir_changed,
                changes_since_previous=changes,
                material_outlook_change=material_change,
            )
            db.execute(
                'INSERT INTO commodity_outlook_snapshots(asset,captured_at,content_hash,payload) VALUES(?,?,?,?)',
                (asset, result['captured_at'], digest, store.encode(result)),
            )
            # Freeze pre-outcome assessment into immutable learner ledger whenever outlook changes materially or on first baseline
            has_ledger = db.execute('SELECT 1 FROM commodity_assessment_ledger WHERE asset=? LIMIT 1', (asset,)).fetchone()
            has_substantive = bool(result['direction'] != 'undetermined' or any(
                d.get('alert_category') in ('breaking_material', 'evolving_fundamental') for d in result['drivers']
            ))
            mcx = result.get('mcx_context') or {}
            # A prior-day or otherwise delayed quote is context, never an assessment entry.
            if (material_change or (not has_ledger and has_substantive)) and mcx.get('status') == 'LIVE':
                lid = store.fingerprint([asset, digest, now.date().isoformat()])[:24]
                db.execute(
                    'INSERT OR IGNORE INTO commodity_assessment_ledger VALUES(?,?,?,?,?,?,?,?,?)',
                    (
                        lid, asset, result['captured_at'], result['direction'],
                        'outlook_shift' if dir_changed else ('evolving_fundamental' if material_change else 'initial_baseline'),
                        mcx.get('symbol'), mcx.get('last_price'), 'pending_outcome',
                        store.encode(result),
                    ),
                )
    return current


def history(path=commodity.DB, *, limit=5):
    from .commodity_knowledge import COMMODITY_KNOWLEDGE
    if not path.exists():
        return {}
    with store.connect(path, readonly=True) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='commodity_outlook_snapshots'").fetchone():
            return {}
        out = {}
        for asset in BENCHMARKS:
            rows = [json.loads(row[0]) for row in db.execute(
                'SELECT payload FROM commodity_outlook_snapshots WHERE asset=? ORDER BY id DESC LIMIT ?', (asset, limit)
            )]
            k = COMMODITY_KNOWLEDGE.get(asset) or {}
            for r in rows:
                if not r.get('structural_theses'):
                    r['structural_theses'] = k.get('structural_theses') or []
                if not r.get('economic_framework'):
                    r['economic_framework'] = {
                        'primary_drivers': k.get('primary_drivers') or [],
                        'additional_drivers': k.get('additional_drivers') or [],
                        'primary_benchmark': k.get('primary_benchmark'),
                    }
            out[asset] = rows
        return out


def ledger_summary(path=commodity.DB):
    if not path.exists():
        return {'total': 0, 'by_asset': {}, 'by_status': {}}
    with store.connect(path, readonly=True) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='commodity_assessment_ledger'").fetchone():
            return {'total': 0, 'by_asset': {}, 'by_status': {}}
        total = db.execute('SELECT COUNT(*) FROM commodity_assessment_ledger').fetchone()[0]
        by_asset = dict(db.execute('SELECT asset, COUNT(*) FROM commodity_assessment_ledger GROUP BY asset').fetchall())
        by_status = dict(db.execute('SELECT outcome_status, COUNT(*) FROM commodity_assessment_ledger GROUP BY outcome_status').fetchall())
    return {'total': total, 'by_asset': by_asset, 'by_status': by_status}
