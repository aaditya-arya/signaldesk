"""Public-source drivers for the commodity research workspace."""
import csv
import io
import json
import math
import os
import re
import statistics
import time
import zipfile
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlencode, urljoin
from urllib.request import Request, urlopen
from bs4 import BeautifulSoup

from . import commodity, research_store as store, weather_intelligence as wi
from .public_research import PublicResearch, utc

WEATHER_URL = wi.WEATHER_SINGLE_RUN_URL
LOCATIONS = tuple((label, lat, lon, pop) for label, lat, lon, pop, _ in wi.LOCATIONS)
WEATHER_SAMPLE = wi.WEATHER_SAMPLE
WEATHER_WEIGHTS = wi.WEATHER_WEIGHTS_SOURCE
WEATHER_HOURS = {'gfs_global': 384, 'ecmwf_ifs025': 360}
FRED_URL = 'https://fred.stlouisfed.org/graph/fredgraph.csv'
FRED_SERIES = {
    'DFII10': ('US 10-year real yield', '%'),
    'DGS10': ('US 10-year nominal Treasury yield', '%'),
    'DGS2': ('US 2-year nominal Treasury yield', '%'),
    'T10YIE': ('US 10-year breakeven inflation', '%'),
    'DTWEXBGS': ('Broad US dollar index', 'index points'),
    'DFF': ('Effective federal funds rate', '%'),
    'DEXINUS': ('USD/INR reference rate', 'INR per USD'),
    'DHHNGSP': ('Henry Hub spot natural gas', 'USD per MMBtu'),
    'DCOILWTICO': ('WTI Cushing spot crude', 'USD per barrel'),
    'DCOILBRENTEU': ('Europe Brent spot crude', 'USD per barrel'),
    'PCOPPUSDM': ('Global copper price (industrial demand proxy)', 'USD per metric ton'),
    'CPIAUCSL': ('US Consumer Price Index (CPI)', 'index 1982-84=100'),
    'CPILFESL': ('US Core CPI (ex food & energy)', 'index 1982-84=100'),
    'PCEPI': ('US PCE Price Index', 'index 2017=100'),
    'UNRATE': ('US Unemployment Rate', '%'),
    'INDPRO': ('US Industrial Production Index', 'index 2017=100'),
}
COT_URL = 'https://publicreporting.cftc.gov/resource/72hh-3qpy.json'
COT_CONTRACTS = {'088691':'gold','084691':'silver','067651':'crude_oil','023651':'natural_gas'}
OIL_TABLE = 'https://ir.eia.gov/wpsr/psw01.2.csv'
OIL_HISTORY = 'https://ir.eia.gov/wpsr/psw00.csv'
OIL_SCHEDULE = 'https://www.eia.gov/petroleum/supply/weekly/schedule.php'
STEO_SCHEDULE = 'https://www.eia.gov/outlooks/steo/release_schedule.php'
FED_SCHEDULE = 'https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm'
OPEC_PRESS = 'https://www.opec.org/press-releases.html'
ARC_GAS = 'https://www.getarcresearch.com/commodities/natural-gas'
GAS_MONTHLY = {
    'domestic_consumption': ('https://www.eia.gov/dnav/ng/hist/n9140us2m.htm','U.S. Natural Gas Total Consumption'),
    'dry_gas_production': ('https://www.eia.gov/dnav/ng/hist/n9070us2m.htm','U.S. Dry Natural Gas Production'),
    'lng_exports': ('https://www.eia.gov/dnav/ng/hist/n9133us2m.htm','Liquefied U.S. Natural Gas Exports'),
}
MODELS = {'gfs_global': 6, 'ecmwf_ifs025': 12}

SOURCE_CADENCE = {
    'poll': ('weekly', 7 * 86400, 'Bcf', 'EIA Weekly Natural Gas Storage'),
    'crude_oil': ('weekly', 7 * 86400, 'million barrels', 'EIA Weekly Petroleum Status Report'),
    'weather_gfs_global': ('6_hourly', 6 * 3600, 'HDD/CDD (°F base 65)', 'Open-Meteo NOAA GFS Single-Run'),
    'weather_ecmwf_ifs025': ('12_hourly', 12 * 3600, 'HDD/CDD (°F base 65)', 'Open-Meteo ECMWF IFS Single-Run'),
    'noaa_observations': ('hourly', 3 * 3600, 'degrees Fahrenheit', 'NOAA NWS station observations'),
    'fred': ('daily_and_monthly', 3 * 86400, 'mixed_macro', 'Federal Reserve Economic Data (FRED)'),
    'positioning': ('weekly', 8 * 86400, 'contracts', 'CFTC Disaggregated COT'),
    'dry_gas_production': ('monthly_lagged', 45 * 86400, 'Bcf/day (calendar-normalized)', 'EIA Monthly Dry Gas Production'),
    'domestic_consumption': ('monthly_lagged', 45 * 86400, 'Bcf/day (calendar-normalized)', 'EIA Monthly NG Consumption'),
    'lng_exports': ('monthly_lagged', 45 * 86400, 'Bcf/day (calendar-normalized)', 'EIA Monthly LNG Exports'),
    'mcx_benchmarks': ('realtime_30s', 900, 'INR', 'Angel One SmartAPI MCX'),
    'opec': ('ad_hoc', 14 * 86400, 'calendar', 'OPEC Press Releases'),
    'steo': ('monthly', 35 * 86400, 'calendar', 'EIA Short-Term Energy Outlook'),
    'fomc': ('scheduled', 30 * 86400, 'calendar', 'Federal Reserve FOMC Calendar'),
    'arc_individual_forecast': ('weekly', 7 * 86400, 'Bcf', 'Arc Research NG Estimate'),
}


def normalize_source_record(key: str, state: dict, *, source_url: str | None = None,
                            observation_period: str | None = None, published_at: str | None = None,
                            available_at: str | None = None, first_seen_at: str | None = None,
                            now: datetime | None = None) -> dict:
    """Emit standardized provenance/freshness envelope for every provider."""
    now = now or datetime.now(timezone.utc)
    cadence, stale_after_s, units, label = SOURCE_CADENCE.get(key, ('periodic', 7 * 86400, 'mixed', key))
    acquired_at = state.get('last_success_at')
    processed_at = state.get('last_attempt_at')
    fcat = state.get('failure_category')
    if not fcat and (state.get('error') or state.get('error_detail')):
        err_txt = f"{state.get('error') or ''} {state.get('error_detail') or ''}".lower()
        if 'certificate_verify_failed' in err_txt or 'ssl' in err_txt:
            fcat = 'tls_certificate_error'
        elif 'just a moment' in err_txt or 'cloudflare' in err_txt or 'bot' in err_txt:
            fcat = 'provider_bot_challenge'
        elif '403' in err_txt or 'access denied' in err_txt:
            fcat = 'access_denied'
        elif 'timeout' in err_txt or 'timed out' in err_txt:
            fcat = 'network_timeout'
        else:
            fcat = 'provider_error'
    status = state.get('source_status') or 'unknown'
    age_s = None
    if acquired_at:
        try:
            age_s = max(0.0, (now - utc(acquired_at)).total_seconds())
        except (TypeError, ValueError):
            age_s = None
    if status == 'unavailable' or fcat:
        freshness = 'unavailable' if age_s is None else 'stale_degraded'
        verification = 'failed_collection'
    elif age_s is None:
        freshness = 'never_acquired'
        verification = 'unverified'
    elif age_s > stale_after_s:
        freshness = 'stale'
        verification = 'acquired_but_overdue'
    else:
        freshness = 'fresh'
        verification = 'official_or_verified_feed'
    next_ep = state.get('next_poll_epoch')
    expected_next = (
        datetime.fromtimestamp(float(next_ep), timezone.utc).isoformat()
        if isinstance(next_ep, (int, float)) and next_ep > 1_000_000_000 else None
    )
    return {
        'source': label,
        'source_key': key,
        'source_url': source_url,
        'observation_period': observation_period,
        'published_at': published_at,
        'available_at': available_at,
        'first_seen_at': first_seen_at or acquired_at,
        'acquired_at': acquired_at,
        'processed_at': processed_at,
        'units': units,
        'update_frequency': cadence,
        'expected_next_update': expected_next,
        'freshness_status': freshness,
        'verification_status': verification,
        'failure_category': fcat,
        'data_age_seconds': round(age_s) if age_s is not None else None,
        'latency_seconds': state.get('latency_seconds'),
    }


def source_state(path, key):
    with store.connect(path,readonly=True) as db:
        row = db.execute('SELECT payload FROM commodity_source_state WHERE key=?',(key,)).fetchone()
    return json.loads(row[0]) if row else {}


def save_source_state(path, key, value):
    with store.connect(path) as db:
        db.execute('INSERT OR REPLACE INTO commodity_source_state VALUES(?,?)',(key,store.encode(value)))


def capture(path, key, payload, identity=None):
    digest = identity or store.fingerprint(payload)
    with store.connect(path) as db:
        db.execute('INSERT OR IGNORE INTO commodity_context_versions VALUES(?,?,?,?)',
                   (key,digest,store.stamp(),store.encode(payload)))


def latest_context(path, key, *, cutoff='9999'):
    with store.connect(path,readonly=True) as db:
        row = db.execute('SELECT payload FROM commodity_context_versions WHERE series=? AND acquired_at<? ORDER BY acquired_at DESC LIMIT 1',
                         (key,cutoff)).fetchone()
    return json.loads(row[0]) if row else None


def series_received_at(path, key, values):
    if not values:
        return None
    with store.connect(path,readonly=True) as db:
        return db.execute("""SELECT MIN(acquired_at) FROM commodity_context_versions
            WHERE series=? AND json_extract(payload,'$.series')=?""",(key,store.encode(values))).fetchone()[0]


def weather_url(model, issued):
    hours = wi.max_supported_hours(model, issued)
    return WEATHER_URL+'?'+urlencode({
        'latitude':','.join(str(lat) for _,lat,_,_ in LOCATIONS),
        'longitude':','.join(str(lon) for _,_,lon,_ in LOCATIONS),
        'models':model,'run':issued.strftime('%Y-%m-%dT%H:%M'),'timezone':'GMT',
        'hourly':'temperature_2m','temperature_unit':'fahrenheit','forecast_hours':hours,
    })


def degree_days(content, issued, *, model=None):
    days, grids, _diag = wi.compute_degree_days(content, issued, model=model)
    return days, grids


def weather_runs(path, model, cycle_hours):
    now = datetime.now(timezone.utc)
    # Archived runs lag the nominal issue time (~5h for GFS, ~8h for ECMWF IFS). Poll again when missing.
    lag_hours = 8 if model.startswith('ecmwf') else 5
    bounded = now-timedelta(hours=lag_hours)
    newest = bounded.replace(hour=bounded.hour-bounded.hour%cycle_hours,minute=0,second=0,microsecond=0)
    expected = (newest,newest-timedelta(hours=cycle_hours))
    versioned_model=model+'@'+WEATHER_SAMPLE
    with store.connect(path,readonly=True) as db:
        existing = {row[0] for row in db.execute('SELECT issued_at FROM commodity_forecast_runs WHERE model=?',(versioned_model,))}
    missing = [issue for issue in reversed(expected) if issue.isoformat() not in existing]
    if not missing:
        return
    meta = wi.fetch_model_metadata(model)
    for issued in missing:
        url = weather_url(model,issued)
        # This is a documented machine API endpoint for non-commercial use.
        with urlopen(Request(url,headers={'User-Agent':'SignalDesk/1.0 (financial-research-client)','Accept':'application/json'}),timeout=15) as response:
            if not response.url.startswith(WEATHER_URL+'?'):
                raise ValueError('Unexpected redirect from the weather API')
            content=response.read(1_200_001)
        if len(content)>1_200_000:
            raise ValueError('Weather API response exceeds the sample size bound')
        days, grids, diag = wi.compute_degree_days(content, issued, model=model)
        store.artifact(path,url,content,'application/json')
        acquired = store.stamp()
        available_est = (issued + timedelta(hours=lag_hours)).isoformat()
        # NEVER attribute a current meta.json timestamp to an older historical run!
        # Accept meta.json availability ONLY when meta's exact run init matches THIS issued run
        # and the run is live-observed (within 24h of init).
        provider_avail = None
        provider_mod = None
        if meta and meta.get('last_run_initialisation_time') == issued.isoformat():
            if abs((now - issued).total_seconds()) <= 24 * 3600:
                provider_avail = meta.get('last_run_availability_time')
                provider_mod = meta.get('last_run_modification_time')
        run = {
            'model': model,
            'issued_at': issued.isoformat(),
            'model_initialized_at': issued.isoformat(),
            'provider_available_at': provider_avail,
            'provider_modified_at': provider_mod,
            'estimated_available_at': provider_avail or available_est,
            'availability_basis': 'provider_meta_observed_for_run' if provider_avail else 'unverified_historical_first_seen_only',
            'first_seen_at': acquired,
            'acquired_at': acquired,
            'collected_at': acquired,
            'max_supported_hours': diag['max_supported_hours'],
            'days': days,
            'grid': grids,
            'diagnostics': diag,
            'source_url': url,
            'source_sha256': store.fingerprint(content),
            'sampling_version': WEATHER_SAMPLE,
            'weighting_source': WEATHER_WEIGHTS,
            'population_weight_total_millions': wi.TOTAL_POPULATION_MILLIONS,
            'gas_weight_total_pct': wi.TOTAL_GAS_WEIGHT,
            'division_count': len(LOCATIONS),
            'forecast_kind': 'deterministic',
            'weighting': 'One city grid per U.S. Census division, weighted by 2020 division population and EIA RECS gas-heating exposure.',
        }
        with store.connect(path) as db:
            db.execute('INSERT OR IGNORE INTO commodity_forecast_runs VALUES(?,?,?,?)',
                       (versioned_model,run['issued_at'],acquired,store.encode(run)))


def compare_runs(previous, latest, *, run_history=None):
    if (previous['model']!=latest['model'] or previous['grid']!=latest['grid']
            or previous.get('sampling_version')!=latest.get('sampling_version')):
        return None
    common = sorted(previous['days'].keys() & latest['days'].keys())
    if not common:
        return None
    metrics = {}
    for name in ('hdd','cdd'):
        # Keep unrounded floats internally; round display summaries at presentation
        before = sum(float(previous['days'][day][name]) for day in common)
        after = sum(float(latest['days'][day][name]) for day in common)
        metrics[name] = {
            'previous': round(before, 2), 'latest': round(after, 2),
            'change': round(after - before, 2),
            'change_pct': round((after - before) / before * 100, 2) if before else None,
            'previous_exact': before, 'latest_exact': after, 'change_exact': after - before,
        }
    # Optional gas-weighted HDD/CDD totals when available on both runs
    gw_metrics = {}
    if all('gwhdd' in previous['days'][d] and 'gwhdd' in latest['days'][d] for d in common):
        for name in ('gwhdd', 'gwcdd'):
            before = sum(float(previous['days'][d][name]) for d in common)
            after = sum(float(latest['days'][d][name]) for d in common)
            gw_metrics[name] = {
                'previous': round(before, 2), 'latest': round(after, 2),
                'change': round(after - before, 2),
                'change_pct': round((after - before) / before * 100, 2) if before else None,
                'previous_exact': before, 'latest_exact': after, 'change_exact': after - before,
            }
    try:
        step_hours = round((utc(latest['issued_at']) - utc(previous['issued_at'])).total_seconds() / 3600.0, 1)
    except (TypeError, ValueError):
        step_hours = None
    daily = {}
    for day in common:
        normal = wi.seasonal_normal_dd(day)
        entry = {
            metric: {
                'previous': float(previous['days'][day][metric]),
                'latest': float(latest['days'][day][metric]),
            } for metric in ('hdd', 'cdd')
        }
        if 'gwhdd' in latest['days'][day] and 'gwhdd' in previous['days'][day]:
            entry['gwhdd'] = {'previous': float(previous['days'][day]['gwhdd']), 'latest': float(latest['days'][day]['gwhdd'])}
            entry['gwcdd'] = {'previous': float(previous['days'][day]['gwcdd']), 'latest': float(latest['days'][day]['gwcdd'])}
        entry['normal_hdd'] = normal['hdd']
        entry['normal_cdd'] = normal['cdd']
        entry['normal_gwhdd'] = normal['gwhdd']
        if 'regions' in latest['days'][day]:
            entry['regions'] = latest['days'][day]['regions']
        daily[day] = entry
    return {
        'model': latest['model'], 'common_dates': common,
        'previous_issued_at': previous['issued_at'],
        'latest_issued_at': latest['issued_at'],
        'revision_step_hours': step_hours,
        'model_initialized_at': latest.get('model_initialized_at', latest['issued_at']),
        'provider_available_at': latest.get('provider_available_at'),
        'estimated_available_at': latest.get('estimated_available_at'),
        'availability_basis': latest.get('availability_basis', 'nominal_lag_estimate'),
        'first_seen_at': latest.get('first_seen_at', latest['acquired_at']),
        'latest_acquired_at': latest['acquired_at'],
        'collected_at': latest.get('collected_at', latest['acquired_at']),
        'max_supported_hours': latest.get('max_supported_hours'),
        'latest_source': latest['source_url'], 'previous_source': previous['source_url'],
        'weighting': latest.get('weighting', 'One city grid per U.S. Census division, 2020 population + gas-heating weighted. UTC days, 65 °F base.'),
        'weighting_source': latest.get('weighting_source'),
        'population_weight_total_millions': wi.TOTAL_POPULATION_MILLIONS,
        'gas_weight_total_pct': wi.TOTAL_GAS_WEIGHT,
        'division_count': latest.get('division_count', len(LOCATIONS)),
        'sampling_version': latest.get('sampling_version'),
        'forecast_kind': latest.get('forecast_kind', 'deterministic'),
        'run_history_count': len(run_history) if run_history else 2,
        'run_history': [{'issued_at': r['issued_at'], 'days': r['days']} for r in (run_history or [latest, previous])[:4]],
        'daily': daily,
        **metrics,
        **gw_metrics,
    }


def latest_weather(path, model, *, cutoff='9999'):
    with store.connect(path,readonly=True) as db:
        query='SELECT payload FROM commodity_forecast_runs WHERE model=? AND acquired_at<? ORDER BY issued_at DESC LIMIT 4'
        runs=[json.loads(row[0]) for row in db.execute(query,(model+'@'+WEATHER_SAMPLE,cutoff))]
        if len(runs)<2:
            runs=[json.loads(row[0]) for row in db.execute(query,(model,cutoff))]
    return compare_runs(runs[1],runs[0], run_history=runs) if len(runs)>=2 else None


def parse_fred(raw, today):
    exports=[raw]
    if raw.startswith(b'PK'):
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            members=[entry for entry in archive.infolist()
                     if (entry.filename.startswith('daily') or entry.filename.startswith('monthly')) and entry.filename.endswith('.csv')]
            if not members or sum(entry.file_size for entry in members)>3_000_000:
                raise ValueError('FRED export exceeds the observation bound')
            exports=[archive.read(entry) for entry in members]
    observations={key:{} for key in FRED_SERIES}
    for export in exports:
        rows=csv.DictReader(io.StringIO(export.decode('utf-8-sig')))
        if not rows.fieldnames:
            continue
        time_col=rows.fieldnames[0]
        series=set(FRED_SERIES).intersection(rows.fieldnames)
        for row in rows:
            observed=date.fromisoformat(row[time_col].strip())
            if observed>today:
                continue
            for key in series:
                raw_value=row[key].strip()
                if raw_value not in ('','.'):
                    value=float(raw_value)
                    if math.isfinite(value):
                        observations[key][observed.isoformat()]=value
    result={}
    for key,values in observations.items():
        dates=sorted(values)[-6:]
        if not dates:
            continue
        name,unit=FRED_SERIES[key]
        result[key]={'name':name,'unit':unit,'period':dates[-1],'value':values[dates[-1]],
                     'change':round(values[dates[-1]]-values[dates[0]],4) if len(dates)==6 else None,
                     'comparison_period':dates[0] if len(dates)==6 else None,
                     'source_url':'https://fred.stlouisfed.org/series/'+key}
    if not result:
        raise ValueError('FRED has no valid dated observations')
    return result


def fetch_fred(client):
    """Fetch FRED macro series in fast small batches (avoiding 45s multi-series ZIP timeouts)."""
    today=datetime.now(commodity.EASTERN).date()
    cosd=(today-timedelta(days=150)).isoformat()
    combined={}
    hashes=[]
    series_keys=list(FRED_SERIES)
    # Fetch individually or in small batches so one slow series never breaks the whole macro refresh
    for key in series_keys:
        url=FRED_URL+'?'+urlencode({'id':key,'cosd':cosd})
        try:
            raw,_=client.fetch(url,persist_artifact=False)
            parsed=parse_fred(raw,today)
            combined.update(parsed)
            hashes.append(store.fingerprint(raw))
        except Exception:
            continue
    if not combined:
        # Fallback: single combined request (also preserves unit-test mock compatibility)
        url=FRED_URL+'?'+urlencode({'id':','.join(FRED_SERIES),'cosd':cosd})
        raw,_=client.fetch(url)
        return {'source_url':url,'source_sha256':store.fingerprint(raw),'series':parse_fred(raw,today)}
    return {
        'source_url': FRED_URL + '?' + urlencode({'id': ','.join(sorted(combined)), 'cosd': cosd}),
        'source_sha256': store.fingerprint(hashes),
        'series': combined,
        'series_acquired': len(combined),
        'series_requested': len(series_keys),
    }


def fetch_cot(client):
    fields=('market_and_exchange_names','cftc_contract_market_code','report_date_as_yyyy_mm_dd',
            'open_interest_all','m_money_positions_long_all','m_money_positions_short_all')
    predicate='cftc_contract_market_code in ('+','.join("'"+code+"'" for code in COT_CONTRACTS)+')'
    url=COT_URL+'?'+urlencode({'$select':','.join(fields),'$where':predicate,
                               '$order':'report_date_as_yyyy_mm_dd DESC','$limit':32})
    raw,_=client.fetch(url)
    data=defaultdict(list)
    for row in json.loads(raw):
        code=row['cftc_contract_market_code'].strip()
        day=date.fromisoformat(row['report_date_as_yyyy_mm_dd'][:10])
        if code not in COT_CONTRACTS or day>=datetime.now(commodity.EASTERN).date():
            continue
        market=row['market_and_exchange_names']
        oi,long,short=(int(row[k]) for k in fields[-3:])
        if min(oi,long,short)<0 or max(long,short)>oi:
            raise ValueError('CFTC received inconsistent managed-money positions')
        data[COT_CONTRACTS[code]].append({'market':market,'positions_as_of':day.isoformat(),
                                          'net_contracts':long-short,'open_interest':oi,'contract_code':code})
    if not data:
        raise ValueError('CFTC returned no in-scope contract observations')
    result={}
    for group, rows in data.items():
        current=rows[0]
        previous=next((row for row in rows[1:] if row['positions_as_of']<current['positions_as_of']),None)
        result[group]={**current,'net_change':current['net_contracts']-previous['net_contracts'] if previous else None,
                       'previous_open_interest':previous['open_interest'] if previous else None}
    return {'source_url':url,'source_sha256':store.fingerprint(raw),'series':result}


def table_rows(html, *, selector='tr'):
    for row in BeautifulSoup(html,'html.parser').select(selector):
        cells=[cell.get_text(' ',strip=True) for cell in row.find_all(('td','th'),recursive=False)]
        if cells:
            yield cells


def scheduled_event(label, day, time, link, basis):
    return {'label':label,'date_eastern':day.isoformat(),
            'scheduled_at':time.isoformat() if time else None,
            'scheduled_at_ist':time.astimezone(commodity.INDIA).isoformat() if time else None,
            'source_url':link,'basis':basis}


def oil_calendar(raw):
    overrides={}
    for row in table_rows(raw):
        if len(row)==5 and re.fullmatch(commodity.MONTH_DATE,row[0]):
            week=datetime.strptime(row[0],'%B %d, %Y').date()
            overrides[week]=commodity.official_time(row[1],row[3])
    if not overrides:
        raise ValueError('EIA petroleum release exceptions were not found')
    return overrides


def oil_release(week, overrides):
    normal=week+timedelta(days=5)
    time=overrides.get(week) or commodity.official_time(normal.strftime('%B %d, %Y'),'10:30 a.m.')
    return scheduled_event('EIA crude oil inventories',time.date(),time,OIL_SCHEDULE,
                           'official_holiday_schedule' if week in overrides else 'official_standard_schedule')


def parse_oil(table, history, schedule, *, previous_context=None):
    overrides=oil_calendar(schedule)
    rows=list(csv.DictReader(io.StringIO(table.decode('utf-8-sig'))))
    total=next((row for row in rows if row['Sourcekey']=='WCESTUS1' and row['Frequency']=='Weekly'),None)
    if not total or total['Units']!='thousand barrels' or total['Suppression_Flag']:
        raise ValueError('EIA has no usable weekly commercial crude stocks')
    week=date.fromisoformat(total['Date'])
    prev_week=week-timedelta(days=7)
    released=date.fromisoformat(total['Release_Date'])
    event=oil_release(week,overrides)
    if event['date_eastern']!=released.isoformat():
        raise ValueError('EIA crude export date does not match the official release schedule')
    archive=defaultdict(dict)
    for row in csv.DictReader(io.StringIO(history.decode('utf-8-sig'))):
        if row['Release_Date']==total['Release_Date'] and row['Region']=='U.S.' and row['Value'] and not row['Suppression_Flag']:
            archive[row['Sourcekey']][date.fromisoformat(row['Date'])]=float(row['Value'])
    values=archive['WCESTUS1']
    current=float(total['Value'])
    prior=values.get(prev_week)
    if prior is None or not math.isfinite(current+prior) or min(current,prior)<0 or values.get(week)!=current:
        raise ValueError('EIA crude stock levels do not reconcile across the same release archive')
    seasonal=[(value-values[day-timedelta(days=7)])/1000 for day,value in values.items()
              if week.year-5<=day.year<week.year and day.isocalendar().week==week.isocalendar().week
              and day-timedelta(days=7) in values and math.isfinite(value+values[day-timedelta(days=7)])]
    names={'WCSSTUS1':'spr','WGTSTUS1':'gasoline','WDISTUS1':'distillates',
           'WCRFPUS2':'production','WCRIMUS2':'imports','WCREXUS2':'exports',
           'WCRRIUS2':'refinery_crude_input','WPULEUS3':'refinery_utilization',
           'WGFUPUS2':'gasoline_supplied','WDIUPUS2':'distillates_supplied',
           'W_EPC0_SAX_YCUOK_MBBL':'cushing_stocks'}
    table_prev={}
    for row in rows:
        if (row['Date']==prev_week.isoformat() and row['Frequency']=='Weekly' and row['Value']
                and not row['Suppression_Flag'] and row['Sourcekey'] in names):
            val=float(row['Value'])
            if math.isfinite(val):
                table_prev[row['Sourcekey']]=val
    ctx_prev={}
    if previous_context and previous_context.get('week_ending')==prev_week.isoformat():
        for code,field in (previous_context.get('details') or {}).items():
            val=field.get('value') if isinstance(field,dict) else None
            if isinstance(val,(int,float)) and math.isfinite(val):
                ctx_prev[code]=float(val)
    changes,balance={},{}
    for row in rows:
        if (row['Date']==total['Date'] and row['Frequency']=='Weekly' and row['Value']
                and not row['Suppression_Flag'] and row['Sourcekey'] in names):
            value=float(row['Value'])
            if math.isfinite(value):
                code=row['Sourcekey']
                previous=archive.get(code,{}).get(prev_week)
                if previous is None:
                    previous=table_prev.get(code)
                if previous is None:
                    previous=ctx_prev.get(code)
                if previous is not None and not math.isfinite(previous):
                    previous=None
                field={'name':row['Description'],'value':value,'unit':row['Units'],
                       'previous':previous,'change':round(value-previous,3) if previous is not None else None}
                changes[code]=field
                balance[names[code]]=field
    return {'week_ending':week.isoformat(),'scheduled_at':event['scheduled_at'],
            'release_time_basis':event['basis'],'release_date':released.isoformat(),
            'source_url':OIL_TABLE,'source_sha256':store.fingerprint(table),
            'acquired_at':store.stamp(),'stock_million_bbl':current/1000,'previous_million_bbl':prior/1000,
            'net_change_million_bbl':round((current-prior)/1000,3),
            'seasonal_typical_change_million_bbl':round(statistics.median(seasonal),3) if len(seasonal)>=3 else None,
            'seasonal_sample_years':len(seasonal),
            'details':changes,'balance':balance,'next_release':oil_release(week+timedelta(days=7),overrides)}


def fetch_oil_api_v2(*, previous_context=None):
    """Official EIA Open Data API v2 fallback for weekly US commercial crude & product stocks."""
    api_key = (os.getenv('EIA_API_KEY') or '').strip() or 'DEMO_KEY'
    url = (
        f'https://api.eia.gov/v2/petroleum/sum/sndw/data/?api_key={api_key}'
        '&frequency=weekly&data[0]=value'
        '&facets[series][]=WCESTUS1&facets[series][]=WCSSTUS1'
        '&facets[series][]=WGTSTUS1&facets[series][]=WDISTUS1'
        '&facets[series][]=WCRFPUS2&facets[series][]=WPULEUS3'
        '&facets[series][]=W_EPC0_SAX_YCUOK_MBBL'
        '&sort[0][column]=period&sort[0][direction]=desc&length=60'
    )
    req = Request(url, headers={'User-Agent': 'SignalDesk/1.0 (financial-research-client)', 'Accept': 'application/json'})
    with urlopen(req, timeout=20) as resp:
        raw = resp.read(500_000)
    rows = (json.loads(raw).get('response') or {}).get('data') or []
    by_series = defaultdict(dict)
    for row in rows:
        sid = row.get('series')
        period = row.get('period')
        val = row.get('value')
        if sid and period and val is not None:
            try:
                fv = float(val)
                if math.isfinite(fv):
                    by_series[sid][period] = (fv, row.get('series-description') or sid, row.get('units') or '')
            except (TypeError, ValueError):
                pass
    crude_pts = sorted(by_series.get('WCESTUS1', {}).items())
    if len(crude_pts) < 2:
        raise ValueError('EIA API v2 returned fewer than 2 weekly commercial crude observations')
    prev_period, (prior_val, _, _) = crude_pts[-2]
    curr_period, (curr_val, _, _) = crude_pts[-1]
    week = date.fromisoformat(curr_period)
    if week-date.fromisoformat(prev_period)!=timedelta(days=7):
        raise ValueError('Missing preceding EIA reporting week')
    for period in (curr_period, prev_period):
        if by_series['WCESTUS1'][period][2].strip().lower() not in ('mbbl','thousand barrels'):
            raise ValueError('Unverified EIA inventory units')
    with urlopen(Request(OIL_SCHEDULE), timeout=15) as response:
        overrides=oil_calendar(response.read(500_000))
    release=oil_release(week, overrides)
    sched_dt=datetime.fromisoformat(release['scheduled_at'])
    release_day=sched_dt.date()
    names = {
        'WCSSTUS1': 'spr', 'WGTSTUS1': 'gasoline', 'WDISTUS1': 'distillates',
        'WCRFPUS2': 'production', 'WPULEUS3': 'refinery_utilization',
        'W_EPC0_SAX_YCUOK_MBBL': 'cushing_stocks',
    }
    details, balance = {}, {}
    for code, field_key in names.items():
        pts = sorted(by_series.get(code, {}).items())
        if not pts:
            continue
        p_curr, (v_curr, desc, units) = pts[-1]
        if p_curr != curr_period:
            continue
        v_prev = by_series[code].get(prev_period, (None,))[0]
        entry = {
            'name': desc, 'value': v_curr, 'unit': units,
            'previous': v_prev, 'change': round(v_curr - v_prev, 3) if v_prev is not None else None,
        }
        details[code] = entry
        balance[field_key] = entry
    public_url = 'https://api.eia.gov/v2/petroleum/sum/sndw/data/'
    next_event = oil_release(week + timedelta(days=7), overrides)
    return {
        'week_ending': week.isoformat(),
        'scheduled_at': sched_dt.isoformat(),
        'release_time_basis': release['basis'],
        'release_date': release_day.isoformat(),
        'source_url': public_url,
        'source_sha256': store.fingerprint(raw),
        'acquired_at': store.stamp(),
        'stock_million_bbl': curr_val / 1000.0,
        'previous_million_bbl': prior_val / 1000.0,
        'net_change_million_bbl': round((curr_val - prior_val) / 1000.0, 3),
        'seasonal_typical_change_million_bbl': (previous_context or {}).get('seasonal_typical_change_million_bbl'),
        'seasonal_sample_years': (previous_context or {}).get('seasonal_sample_years', 0),
        'details': details,
        'balance': balance,
        'next_release': next_event,
    }


def fetch_oil(client, *, previous_context=None):
    try:
        table,_=client.fetch(OIL_TABLE)
        history,_=client.fetch(OIL_HISTORY)
        schedule,_=client.fetch(OIL_SCHEDULE)
        return parse_oil(table,history,schedule,previous_context=previous_context)
    except Exception:
        return fetch_oil_api_v2(previous_context=previous_context)


def fetch_gas_monthly(path, url, label):
    series=url.rsplit('/',1)[-1].split('.')[0].upper()
    if not series.endswith('M'):
        raise ValueError('Expected a monthly EIA history path')
    series=series[:-1]
    if (url,label) not in GAS_MONTHLY.values():
        raise ValueError('Unknown monthly EIA series')
    api_key=(os.getenv('EIA_API_KEY') or '').strip() or 'DEMO_KEY'
    api_url=f'https://api.eia.gov/v2/seriesid/NG.{series}.M?api_key={api_key}&length=2'
    public_data_url=f'https://api.eia.gov/v2/seriesid/NG.{series}.M?length=2' if api_key!='DEMO_KEY' else api_url
    # The public EIA Open Data API is a JSON service with a documented demo key
    # (or an optional user-supplied EIA_API_KEY in the local environment).
    # Fetch two monthly records directly; keep HTTP errors visible to run_source.
    with urlopen(api_url,timeout=20) as response:
        raw=response.read(100001)
    if len(raw)>100000:
        raise ValueError('Oversized EIA monthly response')
    values={}
    for row in json.loads(raw)['response']['data']:
        if row['series']!=series or row['units'].upper()!='MMCF' or not re.fullmatch(r'\d{4}-(?:0[1-9]|1[0-2])',row['period']):
            raise ValueError('Unexpected EIA series identity, period or units')
        value=float(row['value'])/1000
        if not math.isfinite(value) or value<0:
            raise ValueError('Invalid EIA monthly volume')
        values[row['period']]=value
    if not values:
        raise ValueError('EIA monthly table contains no dated volumes')
    store.artifact(path,public_data_url,raw,'application/json')
    periods=sorted(values)[-2:]
    from .commodity_knowledge import normalize_monthly_volume
    norm=normalize_monthly_volume(
        periods[-1], values[periods[-1]],
        periods[0] if len(periods)==2 else None,
        values[periods[0]] if len(periods)==2 else None,
    )
    return {'name':label,'unit':'Bcf per month','period':periods[-1],'value':values[periods[-1]],
            'comparison_period':periods[0] if len(periods)==2 else None,
            'change':round(values[periods[-1]]-values[periods[0]],3) if len(periods)==2 else None,
            **norm,
            'source_url':url,'data_url':public_data_url,'source_sha256':store.fingerprint(raw)}


def fetch_steo(client):
    raw,_=client.fetch(STEO_SCHEDULE)
    today=datetime.now(commodity.EASTERN).date()
    entries=[]
    for row in table_rows(raw):
        if len(row)>=2 and re.match(r'\d{2}/\d{2}/\d{4}',row[1]):
            day=datetime.strptime(row[1][:10],'%m/%d/%Y').date()
            if day>=today:
                entries.append(scheduled_event('EIA Short-Term Energy Outlook',day,None,STEO_SCHEDULE,'official_date'))
    if not entries:
        raise ValueError('STEO schedule has no upcoming release')
    return {'events':entries[:4],'source_url':STEO_SCHEDULE,'source_sha256':store.fingerprint(raw)}


def fetch_bls(client, year):
    url=f'https://www.bls.gov/schedule/{year}/home.htm'
    raw,_=client.fetch(url)
    today=datetime.now(commodity.EASTERN).date()
    entries=[]
    for row in table_rows(raw):
        if len(row)<3 or not re.match(r'Consumer Price Index for |Employment Situation for ',row[2]):
            continue
        day=datetime.strptime(row[0],'%A, %B %d, %Y').date()
        if day>=today:
            start=datetime.strptime(row[1],'%I:%M %p').time()
            time=datetime.combine(day,start,commodity.EASTERN)
            entries.append(scheduled_event(row[2],day,time,url,'official_eastern_schedule'))
    return {'events':entries[:8],'source_url':url,'source_sha256':store.fingerprint(raw)}


def fetch_opec(client):
    index,_=client.fetch(OPEC_PRESS)
    links=[]
    for anchor in BeautifulSoup(index,'html.parser').find_all('a',href=True):
        title=anchor.get_text(' ',strip=True)
        if re.search(r'OPEC and non-OPEC Ministerial Meeting',title,re.I) and re.match(r'^/?pr-detail/',anchor['href']):
            links.append(urljoin(OPEC_PRESS,anchor['href']))
    if not links:
        raise ValueError('OPEC press index yielded no ministerial release links')
    url=links[0]
    raw,_=client.fetch(url)
    body=' '.join(BeautifulSoup(raw,'html.parser').get_text(' ',strip=True).split())
    today=datetime.now(commodity.EASTERN).date()
    entries=[]
    for value in re.findall(r'(?:Ministerial Meeting on|next meeting will be held on)\s+(\d{1,2}\s+[A-Z][a-z]+\s+\d{4})',body,re.I):
        day=datetime.strptime(value,'%d %B %Y').date()
        if day>=today and not any(item['date_eastern']==day.isoformat() for item in entries):
            entries.append(scheduled_event('OPEC+ meeting',day,None,url,'date_announced_in_official_release'))
    return {'events':entries,'source_url':url,'source_sha256':store.fingerprint(raw)}


def fetch_individual_forecast(path, client):
    gas=commodity.status(path)
    report,next_event=gas.get('latest_release'),gas.get('next_release')
    now=datetime.now(timezone.utc)
    if not report or not next_event or not next_event.get('scheduled_at'):
        raise ValueError('EIA next release and reporting week are required for forecast matching')
    deadline=utc(next_event['scheduled_at'])
    if not now<deadline:
        return {'state':'awaiting_next_release_schedule'}
    week=date.fromisoformat(report['week_ending'])+timedelta(days=7)
    raw,_=client.fetch(ARC_GAS)
    text=' '.join(BeautifulSoup(raw,'html.parser').get_text(' ',strip=True).replace('−','-').split())
    forecast=re.search(r'([+-]?\d+(?:\.\d+)?)\s*Bcf\s+(?:withdraw(?:al)?|inject(?:ion)?)\s+As of\s+([A-Za-z]+\s+\d{1,2},\s+\d{4})\s*[·|]\s*week ending\s+([A-Za-z]+\s+\d{1,2},\s+\d{4})',
                       text,re.I)
    if not forecast:
        raise ValueError('No publicly dated, week-specific individual forecast in the source')
    dated=datetime.strptime(forecast[2],'%b %d, %Y').date()
    target=datetime.strptime(forecast[3],'%b %d, %Y').date()
    bound=datetime.combine(dated,datetime.max.time(),commodity.EASTERN)
    if target!=week or bound>=min(now,deadline):
        raise ValueError('Forecast date or reporting week could not be bounded before the release')
    estimate=float(forecast[1])
    preceding=latest_context(path,'arc_individual_forecast')
    if preceding and preceding['week_ending']==week.isoformat() and preceding['expected_net_change_bcf']==estimate:
        return preceding
    item=commodity.record_expectation(path,week_ending=week.isoformat(),change_bcf=estimate,
                                      public_at=bound.isoformat(),source_url=ARC_GAS,evidence=forecast[0],
                                      kind='individual_forecast')
    return {**item,'source_sha256':store.fingerprint(raw),'publication_basis':'publisher_date_conservative_end_of_day',
            'forecast_provider':'Arc Research'}


def fetch_fed(client):
    raw,_=client.fetch(FED_SCHEDULE)
    today=datetime.now(commodity.EASTERN).date()
    page=BeautifulSoup(raw,'html.parser')
    entries=[]
    for heading in page.find_all('h4'):
        match=re.fullmatch(r'(\d{4}) FOMC Meetings',heading.get_text(' ',strip=True))
        if not match or int(match[1])<today.year:
            continue
        for row in heading.parent.parent.select('.fomc-meeting'):
            month=row.select_one('.fomc-meeting__month').get_text(' ',strip=True).split('/')[-1]
            days=row.select_one('.fomc-meeting__date').get_text(' ',strip=True)
            match_day=re.search(r'(\d{1,2})[^\d]*$',days)
            if not match_day:
                continue
            day=datetime.strptime(f'{month} {match_day[1]}, {match[1]}','%B %d, %Y').date()
            if day>=today:
                entries.append(scheduled_event('FOMC meeting ends',day,None,FED_SCHEDULE,'official_meeting_date'))
    if not entries:
        raise ValueError('FOMC calendar has no upcoming dates')
    return {'events':sorted(entries,key=lambda e:e['date_eastern'])[:5],
            'source_url':FED_SCHEDULE,'source_sha256':store.fingerprint(raw)}


def run_source(path, key, interval, load, *, force=False, retain_summary=False, error_interval=None):
    state=source_state(path,key)
    now=datetime.now(timezone.utc)
    if not force and state.get('next_poll_epoch',0)>now.timestamp():
        return False
    started=time.monotonic()
    try:
        result=load()
        if callable(interval):
            interval=interval(result)
        state={'source_status':'acquired','last_success_at':store.stamp(),
               'latency_seconds':round(time.monotonic()-started,3)}
        if retain_summary:
            state['summary']=result
    except (OSError,ValueError,KeyError,IndexError,TypeError,zipfile.BadZipFile) as exc:
        message=str(exc).lower()
        category=('rate_limited' if '429' in message or 'rate limit' in message else
                  'tls_certificate_error' if 'certificate_verify_failed' in message or 'ssl' in message else
                  'provider_bot_challenge' if ('403' in message and 'cloudflare' in message) or ('just a moment' in message) else
                  'access_denied' if '403' in message else
                  'authentication_failed' if '401' in message or 'authentication' in message else
                  'transport_failure' if isinstance(exc,OSError) else 'invalid_source_data')
        state={'source_status':'unavailable','last_success_at':state.get('last_success_at'),
               'latency_seconds':round(time.monotonic()-started,3),
               'failure_category':category,'error_type':type(exc).__name__}
        if callable(error_interval):
            interval=error_interval(now)
        else:
            interval=900 if callable(interval) else min(interval,900)
    save_source_state(path,key,{**state,'last_attempt_at':now.isoformat(),
                                'next_poll_epoch':datetime.now(timezone.utc).timestamp()+interval})
    return state['source_status']=='acquired'


def refresh_crude(path=commodity.DB, *, force=False):
    commodity.initialize(path)

    def load():
        prior=latest_context(path,'crude_oil')
        result=fetch_oil(PublicResearch(path,max_requests=3),previous_context=prior)
        capture(path,'crude_oil',result,store.fingerprint(['balance_v2',result['source_sha256']]))
        return result

    def wait(result):
        now=datetime.now(timezone.utc)
        due=utc(result['next_release']['scheduled_at'])
        return commodity.poll_after_release(due,now,3600)-now.timestamp()

    def on_error_wait(now):
        prior=latest_context(path,'crude_oil') or {}
        sched=(prior.get('next_release') or {}).get('scheduled_at')
        if sched:
            try:
                due=utc(sched)
                # Near a scheduled EIA release (-30m to +25m), retry politely every 60s (or at due+5s) instead of sleeping 15m across the release
                if -1800 <= (due - now).total_seconds() <= 1800:
                    target=max(now.timestamp()+45, min(now.timestamp()+90, due.timestamp()+5) if due>now else now.timestamp()+60)
                    return max(30, target - now.timestamp())
            except ValueError:
                pass
        return 900

    return run_source(path,'crude_oil',wait,load,force=force,error_interval=on_error_wait)


def refresh_context(path=commodity.DB, *, force=False, include_crude=True, on_alert_sources=None):
    commodity.initialize(path)
    client=PublicResearch(path,max_requests=32)

    def collect(key, load):
        result=load()
        capture(path,key,result,result.get('source_sha256'))
        return result

    def refresh(key, interval, load):
        run_source(path,key,interval,load,force=force)

    for model,cycle in MODELS.items():
        refresh('weather_'+model,45*60,lambda m=model,c=cycle:weather_runs(path,m,c))
    refresh('noaa_observations',3600,lambda:collect('noaa_observations',wi.fetch_noaa_observations))
    refresh('weather_ensemble',3*3600,lambda:collect('weather_ensemble',lambda:wi.fetch_ensemble_spread('gfs_seamless') or {'unavailable':True}))
    if include_crude:
        refresh_crude(path,force=force)
    refresh('fred',6*3600,lambda:collect('fred',lambda:fetch_fred(client)))
    refresh('positioning',6*3600,lambda:collect('positioning',lambda:fetch_cot(client)))
    if on_alert_sources:
        on_alert_sources()
    for name,(url,label) in GAS_MONTHLY.items():
        refresh(name,12*3600,lambda u=url,l=label:collect(name,lambda:fetch_gas_monthly(path,u,l)))
    year=datetime.now(commodity.EASTERN).year
    for target in (year,year+1):
        key=f'bls_{target}'
        refresh(key,12*3600,lambda t=target,k=key:collect(k,lambda:fetch_bls(client,t)))
    refresh('steo',12*3600,lambda:collect('steo',lambda:fetch_steo(client)))
    refresh('fomc',12*3600,lambda:collect('fomc',lambda:fetch_fed(client)))
    refresh('opec',6*3600,lambda:collect('opec',lambda:fetch_opec(client)))
    refresh('arc_individual_forecast',6*3600,lambda:collect('arc_individual_forecast',lambda:fetch_individual_forecast(path,client)))


def context_status(path=commodity.DB):
    if not path.exists():
        return {}
    with store.connect(path,readonly=True) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='commodity_context_versions'").fetchone():
            return {}
        states={row['key']:json.loads(row['payload']) for row in db.execute(
            "SELECT key,payload FROM commodity_source_state WHERE key!='poll'")}
    observed_now=datetime.now(timezone.utc)
    diagnostics={}
    for key,state in states.items():
        success=state.get('last_success_at')
        try:age=round(max(0,(observed_now-utc(success)).total_seconds())) if success else None
        except (TypeError,ValueError):age=None
        error=str(state.get('error') or '').lower()
        category=state.get('failure_category') or (
            'rate_limited' if 'rate' in error or '429' in error else
            'authentication_failed' if 'login' in error or 'authentication' in error or 'token' in error else
            'access_denied' if '403' in error else
            'transport_failure' if error else None)
        diagnostics[key]={'source_status':state.get('source_status'),
                          'last_attempt_at':state.get('last_attempt_at'),
                          'last_success_at':success,'latency_seconds':state.get('latency_seconds'),
                          'failure_category':category,'next_retry_epoch':state.get('next_poll_epoch'),
                          'data_age_seconds':age}
    year=datetime.now(commodity.EASTERN).year
    calendar=[]
    for key in ('verified_calendar','steo','fomc','opec',f'bls_{year}',f'bls_{year+1}'):
        calendar.extend((latest_context(path,key) or {}).get('events',[]))
    oil=commodity.oil_expectations(path,latest_context(path,'crude_oil'))
    gas=commodity.status(path)
    if oil:
        calendar.append(oil['next_release'])
    if gas.get('next_release'):
        calendar.append({**gas['next_release'],'label':'EIA natural gas storage'})
    today=datetime.now(commodity.EASTERN).date().isoformat()
    unique={(e['label'],e['date_eastern']):e for e in calendar if e['date_eastern']>=today}
    upcoming=sorted(unique.values(),key=lambda e:(e['date_eastern'],e.get('scheduled_at') or ''))
    upcoming_forecast=latest_context(path,'arc_individual_forecast')
    if (upcoming_forecast and (not gas.get('latest_release') or
        upcoming_forecast.get('week_ending','')<=gas['latest_release']['week_ending'])):
        upcoming_forecast=None
    macro=(latest_context(path,'fred') or {}).get('series',{})
    positioning=(latest_context(path,'positioning') or {}).get('series',{})
    from .commodity_knowledge import normalize_monthly_volume
    gas_flows={}
    for name in GAS_MONTHLY:
        flow=latest_context(path,name)
        if isinstance(flow,dict) and flow.get('value') is not None and flow.get('period') and flow.get('daily_rate') is None:
            norm=normalize_monthly_volume(
                flow['period'], flow['value'],
                flow.get('comparison_period'),
                raw_change=flow.get('change'),
            )
            flow={**flow, **norm}
        gas_flows[name]=flow
    from .commodity_market import quote_snapshot
    normalized_sources = {
        key: normalize_source_record(key, state, now=observed_now)
        for key, state in states.items()
    }
    return {'weather':{model:latest_weather(path,model) for model in MODELS},
            'noaa_observations':latest_context(path,'noaa_observations'),
            'weather_ensemble':latest_context(path,'weather_ensemble'),
            'crude_oil':oil,
            'macro':macro,'positioning':positioning,
            'mcx_benchmarks':quote_snapshot(path),
            'received_at':{'macro':series_received_at(path,'fred',macro),
                           'positioning':series_received_at(path,'positioning',positioning)},
            'gas_flows':gas_flows,
            'upcoming_gas_forecast':upcoming_forecast,'calendar':upcoming[:10], 'sources':states,
            'normalized_sources':normalized_sources,
            'collector_diagnostics':diagnostics}
