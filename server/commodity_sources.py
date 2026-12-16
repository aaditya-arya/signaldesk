"""Public-source drivers for the commodity research workspace."""
import csv
import io
import json
import math
import re
import statistics
import zipfile
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlencode, urljoin
from urllib.request import Request, urlopen
from bs4 import BeautifulSoup

from . import commodity, research_store as store
from .public_research import PublicResearch, utc

WEATHER_URL = 'https://single-runs-api.open-meteo.com/v1/forecast'
LOCATIONS = (
    ('New England • Boston',42.36,-71.06,15116205),
    ('Middle Atlantic • Philadelphia',39.95,-75.16,42492943),
    ('East North Central • Chicago',41.88,-87.63,47368533),
    ('West North Central • Des Moines',41.59,-93.62,21616921),
    ('South Atlantic • Atlanta',33.75,-84.39,66089734),
    ('East South Central • Nashville',36.16,-86.78,19402234),
    ('West South Central • Dallas',32.78,-96.80,40774139),
    ('Mountain • Denver',39.74,-104.99,24919150),
    ('Pacific • Sacramento',38.58,-121.49,53669422),
)
WEATHER_SAMPLE='census_divisions_2020_v1'
WEATHER_WEIGHTS='https://tigerweb.geo.census.gov/tigerwebmain/Files/acs25/tigerweb_acs25_division_2020_tab20_us.html'
WEATHER_HOURS={'gfs_global':384,'ecmwf_ifs025':360}
FRED_URL = 'https://fred.stlouisfed.org/graph/fredgraph.csv'
FRED_SERIES = {
    'DFII10': ('US 10-year real yield', '%'),
    'DTWEXBGS': ('Broad US dollar index', 'index points'),
    'DFF': ('Effective federal funds rate', '%'),
    'DEXINUS': ('USD/INR reference rate', 'INR per USD'),
    'DHHNGSP': ('Henry Hub spot natural gas', 'USD per MMBtu'),
    'DCOILWTICO': ('WTI Cushing spot crude', 'USD per barrel'),
    'DCOILBRENTEU': ('Europe Brent spot crude', 'USD per barrel'),
    'PCOPPUSDM': ('Global copper price (industrial demand proxy)', 'USD per metric ton'),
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
    'dry_gas_production': ('https://www.eia.gov/dnav/ng/hist/n9070us2m.htm','U.S. Dry Natural Gas Production'),
    'lng_exports': ('https://www.eia.gov/dnav/ng/hist/n9133us2m.htm','Liquefied U.S. Natural Gas Exports'),
}
MODELS={'gfs_global':6,'ecmwf_ifs025':12}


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
    return WEATHER_URL+'?'+urlencode({
        'latitude':','.join(str(lat) for _,lat,_,_ in LOCATIONS),
        'longitude':','.join(str(lon) for _,_,lon,_ in LOCATIONS),
        'models':model,'run':issued.strftime('%Y-%m-%dT%H:%M'),'timezone':'GMT',
        'hourly':'temperature_2m','temperature_unit':'fahrenheit','forecast_hours':WEATHER_HOURS[model],
    })


def degree_days(content, issued):
    rows = json.loads(content)
    if not isinstance(rows,list) or len(rows)!=len(LOCATIONS):
        raise ValueError('Weather response does not cover the full location sample')
    by_day = defaultdict(list)
    grids = []
    for (_,lat,lon,weight), row in zip(LOCATIONS,rows):
        if (abs(row['latitude']-lat)>0.35 or abs(row['longitude']-lon)>0.35
                or row['utc_offset_seconds']!=0 or row['hourly_units']['temperature_2m']!='°F'):
            raise ValueError('Weather response has an unexpected grid, timezone or unit')
        grids.append([row['latitude'],row['longitude']])
        times, values = (row['hourly'][k] for k in ('time','temperature_2m'))
        if len(times)!=len(values) or not times or datetime.fromisoformat(times[0]).replace(tzinfo=timezone.utc)!=issued:
            raise ValueError('Weather data does not begin at the requested model issue time')
        hourly = defaultdict(dict)
        for time,value in zip(times,values):
            stamp = datetime.fromisoformat(time)
            if isinstance(value,(int,float)) and math.isfinite(value) and stamp.minute==0:
                hourly[stamp.date().isoformat()][stamp.hour] = value
        for day, hours in hourly.items():
            if len(hours)==24:
                mean = sum(hours.values())/24
                by_day[day].append((max(0,65-mean),max(0,mean-65),weight))
    population=sum(weight for *_,weight in LOCATIONS)
    days = {day:{'hdd':round(sum(h*w for h,_,w in values)/population,3),
                 'cdd':round(sum(c*w for _,c,w in values)/population,3)}
            for day,values in sorted(by_day.items()) if len(values)==len(LOCATIONS)}
    if not days:
        raise ValueError('Weather response has no complete forecast days across the sample')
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
    for issued in missing:
        url = weather_url(model,issued)
        # This is a documented machine API endpoint for non-commercial use.
        with urlopen(Request(url,headers={'User-Agent':'SignalDesk/0.3','Accept':'application/json'}),timeout=15) as response:
            if not response.url.startswith(WEATHER_URL+'?'):
                raise ValueError('Unexpected redirect from the weather API')
            content=response.read(1_200_001)
        if len(content)>1_200_000:
            raise ValueError('Weather API response exceeds the sample size bound')
        days, grids = degree_days(content,issued)
        store.artifact(path,url,content,'application/json')
        acquired = store.stamp()
        available_est = (issued + timedelta(hours=lag_hours)).isoformat()
        pop_total = round(sum(w for *_, w in LOCATIONS), 2)
        run = {'model':model,'issued_at':issued.isoformat(),'model_initialized_at':issued.isoformat(),
               'estimated_available_at':available_est,'acquired_at':acquired,'collected_at':acquired,
               'days':days,'grid':grids,'source_url':url,'source_sha256':store.fingerprint(content),
               'sampling_version':WEATHER_SAMPLE,'weighting_source':WEATHER_WEIGHTS,
               'population_weight_total_millions':pop_total,'division_count':len(LOCATIONS),
               'forecast_kind':'deterministic','weighting':'One city grid per U.S. Census division, weighted by 2020 division population.'}
        with store.connect(path) as db:
            db.execute('INSERT OR IGNORE INTO commodity_forecast_runs VALUES(?,?,?,?)',
                       (versioned_model,run['issued_at'],acquired,store.encode(run)))


def compare_runs(previous, latest):
    if (previous['model']!=latest['model'] or previous['grid']!=latest['grid']
            or previous.get('sampling_version')!=latest.get('sampling_version')):
        return None
    common = sorted(previous['days'].keys() & latest['days'].keys())
    if not common:
        return None
    metrics = {}
    for name in ('hdd','cdd'):
        before = sum(previous['days'][day][name] for day in common)
        after = sum(latest['days'][day][name] for day in common)
        metrics[name] = {'previous':round(before,2),'latest':round(after,2),'change':round(after-before,2),
                         'change_pct':round((after-before)/before*100,2) if before else None}
    return {'model':latest['model'],'common_dates':common,'previous_issued_at':previous['issued_at'],
            'latest_issued_at':latest['issued_at'],'model_initialized_at':latest.get('model_initialized_at', latest['issued_at']),
            'estimated_available_at':latest.get('estimated_available_at'),
            'latest_acquired_at':latest['acquired_at'],'collected_at':latest.get('collected_at', latest['acquired_at']),
            'latest_source':latest['source_url'],'previous_source':previous['source_url'],
            'weighting':latest.get('weighting','Equal weights across 8 US city grid points. UTC days and 65 °F base.'),
            'weighting_source':latest.get('weighting_source'),
            'population_weight_total_millions':latest.get('population_weight_total_millions', round(sum(w for *_, w in LOCATIONS), 2)),
            'division_count':latest.get('division_count', len(LOCATIONS)),
            'sampling_version':latest.get('sampling_version'),
            'forecast_kind':latest.get('forecast_kind','deterministic'),
            'daily':{day:{metric:{'previous':previous['days'][day][metric],'latest':latest['days'][day][metric]}
                          for metric in ('hdd','cdd')} for day in common},
            **metrics}


def latest_weather(path, model, *, cutoff='9999'):
    with store.connect(path,readonly=True) as db:
        query='SELECT payload FROM commodity_forecast_runs WHERE model=? AND acquired_at<? ORDER BY issued_at DESC LIMIT 2'
        runs=[json.loads(row[0]) for row in db.execute(query,(model+'@'+WEATHER_SAMPLE,cutoff))]
        if len(runs)<2:
            runs=[json.loads(row[0]) for row in db.execute(query,(model,cutoff))]
    return compare_runs(runs[1],runs[0]) if len(runs)==2 else None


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
    today=datetime.now(commodity.EASTERN).date()
    # 120-day lookback captures both daily benchmarks (WTI, Brent, HH, USD/INR, DFII10) and monthly copper (PCOPPUSDM)
    url=FRED_URL+'?'+urlencode({'id':','.join(FRED_SERIES),'cosd':(today-timedelta(days=120)).isoformat()})
    raw,_=client.fetch(url)
    return {'source_url':url,'source_sha256':store.fingerprint(raw),'series':parse_fred(raw,today)}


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
           'WGFUPUS2':'gasoline_supplied','WDIUPUS2':'distillates_supplied'}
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


def fetch_oil(client, *, previous_context=None):
    table,_=client.fetch(OIL_TABLE)
    history,_=client.fetch(OIL_HISTORY)
    schedule,_=client.fetch(OIL_SCHEDULE)
    return parse_oil(table,history,schedule,previous_context=previous_context)


def fetch_gas_monthly(client, url, label):
    raw,_=client.fetch(url)
    soup=BeautifulSoup(raw,'html.parser')
    if not soup.title or label not in soup.title.get_text(' ',strip=True):
        raise ValueError('EIA monthly data label does not match requested series')
    values={}
    for row in table_rows(raw):
        if len(row)!=13 or not re.fullmatch(r'20\d{2}',row[0]):
            continue
        for month,cell in enumerate(row[1:],1):
            if re.fullmatch(r'[0-9,]+',cell):
                day=date(int(row[0]),month,1)
                values[day.isoformat()[:7]]=int(cell.replace(',',''))/1000
    if not values:
        raise ValueError('EIA monthly table contains no dated volumes')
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
            'source_url':url,'source_sha256':store.fingerprint(raw)}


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
    try:
        result=load()
        if callable(interval):
            interval=interval(result)
        state={'source_status':'acquired','last_success_at':store.stamp()}
        if retain_summary:
            state['summary']=result
    except (OSError,ValueError,KeyError,IndexError,TypeError,zipfile.BadZipFile) as exc:
        state={'source_status':'unavailable','last_success_at':state.get('last_success_at'),
               'error':str(exc)[:220]}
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
    client=PublicResearch(path,max_requests=16)

    def collect(key, load):
        result=load()
        capture(path,key,result,result.get('source_sha256'))
        return result

    def refresh(key, interval, load):
        run_source(path,key,interval,load,force=force)

    for model,cycle in MODELS.items():
        refresh('weather_'+model,45*60,lambda:weather_runs(path,model,cycle))
    if include_crude:
        refresh_crude(path,force=force)
    refresh('fred',6*3600,lambda:collect('fred',lambda:fetch_fred(client)))
    refresh('positioning',6*3600,lambda:collect('positioning',lambda:fetch_cot(client)))
    if on_alert_sources:
        on_alert_sources()
    for name,(url,label) in GAS_MONTHLY.items():
        refresh(name,12*3600,lambda:collect(name,lambda:fetch_gas_monthly(client,url,label)))
    year=datetime.now(commodity.EASTERN).year
    for target in (year,year+1):
        key=f'bls_{target}'
        refresh(key,12*3600,lambda:collect(key,lambda:fetch_bls(client,target)))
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
    return {'weather':{model:latest_weather(path,model) for model in MODELS},'crude_oil':oil,
            'macro':macro,'positioning':positioning,
            'mcx_benchmarks':latest_context(path,'mcx_benchmarks'),
            'received_at':{'macro':series_received_at(path,'fred',macro),
                           'positioning':series_received_at(path,'positioning',positioning)},
            'gas_flows':{name:latest_context(path,name) for name in GAS_MONTHLY},
            'upcoming_gas_forecast':upcoming_forecast,'calendar':upcoming[:10], 'sources':states}
