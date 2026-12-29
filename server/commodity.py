"""Source-backed US natural gas storage, expectations and release timing."""
import csv
import io
import json
import math
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from . import research_store as store
from .public_research import PublicResearch, utc

DB = Path(__file__).resolve().parents[1] / 'runtime/commodity.sqlite3'
REPORT_URL = 'https://ir.eia.gov/ngs/wngsr.csv'
SCHEDULE_URL = 'https://ir.eia.gov/ngs/schedule.html'
EASTERN = ZoneInfo('America/New_York')
INDIA = ZoneInfo('Asia/Kolkata')
MONTH_DATE = r'[A-Za-z]+ \d{1,2}, \d{4}'
CLOCK = r'\d{1,2}:\d{2}\s*[ap]\.m\.'


def official_time(day, clock):
    text = f'{day} {clock.replace(".", "")}'
    return datetime.strptime(text, '%B %d, %Y %I:%M %p').replace(tzinfo=EASTERN)


def parse_storage(content):
    rows = list(csv.reader(io.StringIO(content.decode('utf-8-sig'))))
    released = next((row[0] for row in rows if row and row[0].startswith('Released:')), '')
    match = re.fullmatch(
        rf'Released:\s+({MONTH_DATE}) at ({CLOCK}) \(eastern time\) for the Week Ending ({MONTH_DATE})',
        released.strip(), re.I)
    if not match or not any(row and row[0].strip() == 'Working Gas in Underground Storage, Lower 48' for row in rows):
        raise ValueError('EIA CSV is missing the official Lower 48 release timestamp or scope')
    publication = official_time(match[1], match[2])
    week_end = datetime.strptime(match[3], '%B %d, %Y').date()
    next_date = next((row[0].split(':',1)[1].strip() for row in rows if row and row[0].startswith('Next Release:')), '')
    following = datetime.strptime(next_date, '%B %d, %Y').date()
    if not week_end < publication.date() < following:
        raise ValueError('EIA report dates are inconsistent')

    header = next((row for row in rows if 'net change (Bcf)' in row and 'implied flow (Bcf)' in row), None)
    totals = [row for row in rows if row and row[0].strip() == 'Total']
    if not header or len(totals) != 1 or header[1] != week_end.strftime('%d-%b-%y'):
        raise ValueError('EIA CSV is missing the dated storage totals layout')
    total = totals[0]
    net_index = header.index('net change (Bcf)')
    flow_index = header.index('implied flow (Bcf)')
    history_indices = [index for index, value in enumerate(header) if value == 'stocks (Bcf)']
    previous_columns = [i for i in range(2,net_index) if re.fullmatch(r'\d{2}-[A-Za-z]{3}-\d{2}',header[i])]
    if len(history_indices) != 2 or len(previous_columns) != 1:
        raise ValueError('EIA CSV is missing the previous week and historical reference columns')
    previous_index = previous_columns[0]
    if datetime.strptime(header[previous_index],'%d-%b-%y').date() != week_end-timedelta(days=7):
        raise ValueError('EIA CSV previous week does not match the report week')
    if len(total)<=max(flow_index,*history_indices):
        raise ValueError('EIA storage totals row is incomplete')

    def number(index):
        raw = total[index].strip().replace(',','').replace('−','-')
        # EIA appends revision and reclassification markers to published numbers.
        parsed = re.fullmatch(r'(-?\d+)(?:\s*[RrCc])*', raw)
        if not parsed:
            raise ValueError('An EIA storage total could not be read in Bcf')
        return int(parsed[1])

    current, previous, change = number(1), number(previous_index), number(net_index)
    if min(current,previous) < 0 or abs(current-previous-change)>1:
        raise ValueError('Published EIA net change does not reconcile with storage totals')
    return {'week_ending':week_end.isoformat(),'released_at':publication.isoformat(),
            'published_next_date':following.isoformat(),'unit':'Bcf','region':'US Lower 48',
            'working_gas_bcf':current,'previous_working_gas_bcf':previous,'net_change_bcf':change,
            'implied_flow_bcf':number(flow_index),'year_ago_bcf':number(history_indices[0]),
            'five_year_average_bcf':number(history_indices[1]),'source_url':REPORT_URL,
            'source_sha256':store.fingerprint(content)}


def parse_schedule(content):
    table = next((node for node in BeautifulSoup(content,'html.parser').find_all('table')
                  if 'Alternate release date' in node.get_text(' ',strip=True)), None)
    if not table:
        raise ValueError('EIA holiday release schedule table is missing')
    exceptions = {}
    for row in table.find_all('tr'):
        cells = [node.get_text(' ',strip=True) for node in row.find_all('td',recursive=False)]
        if not cells:
            continue
        day = re.match(MONTH_DATE,cells[0])
        if len(cells)!=4 or not day or not re.fullmatch(CLOCK,cells[2]):
            raise ValueError('EIA holiday release schedule row could not be read')
        release = official_time(day[0],cells[2])
        exceptions[release.date().isoformat()] = {'time':release,'reason':cells[3]}
    return exceptions


def next_release(day, exceptions=None):
    override = (exceptions or {}).get(day)
    official_date = date.fromisoformat(day)
    release = (override['time'] if override else
               official_time(official_date.strftime('%B %d, %Y'),'10:30 a.m.')
               if exceptions is not None and official_date.weekday()==3 else None)
    return {'date_eastern':day,'scheduled_at':release.isoformat() if release else None,
            'scheduled_at_ist':release.astimezone(INDIA).isoformat() if release else None,
            'basis':'eia_holiday_exception' if override else 'eia_standard_schedule' if release else 'time_unconfirmed',
            'exception_reason':override['reason'] if override else None,'source_url':SCHEDULE_URL}


def initialize(path):
    store.initialize(path)
    with store.connect(path) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS commodity_storage_reports(
                id TEXT PRIMARY KEY, week_ending TEXT NOT NULL, acquired_at TEXT NOT NULL, payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS commodity_storage_expectations(
                id TEXT PRIMARY KEY, week_ending TEXT NOT NULL, captured_at TEXT NOT NULL, payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS commodity_source_state(key TEXT PRIMARY KEY, payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS commodity_forecast_runs(
                model TEXT NOT NULL, issued_at TEXT NOT NULL, acquired_at TEXT NOT NULL, payload TEXT NOT NULL,
                PRIMARY KEY(model,issued_at));
            CREATE TABLE IF NOT EXISTS commodity_context_versions(
                series TEXT NOT NULL, observation_id TEXT NOT NULL, acquired_at TEXT NOT NULL, payload TEXT NOT NULL,
                PRIMARY KEY(series,observation_id));
            CREATE TABLE IF NOT EXISTS commodity_market_outcomes(
                series TEXT NOT NULL, event_id TEXT NOT NULL, acquired_at TEXT NOT NULL, payload TEXT NOT NULL,
                PRIMARY KEY(series,event_id));
        """)


def record_expectation(path, *, week_ending, change_bcf, public_at, source_url, evidence, kind,
                       asset='natural_gas'):
    """Capture a dated gas or crude expectation using the declared market units."""
    captured_at = datetime.now(timezone.utc)
    published = utc(public_at)
    url = urlsplit(source_url)
    if (date.fromisoformat(week_ending).weekday()!=4 or published>captured_at
            or not math.isfinite(change_bcf) or url.scheme!='https' or not url.hostname
            or url.username or url.password or not evidence.strip()
            or kind not in ('market_consensus','individual_forecast') or asset not in ('natural_gas','crude_oil')):
        raise ValueError('Provide a sourced weekly net-change expectation and a valid public time')
    initialize(path)
    field='expected_net_change_bcf' if asset=='natural_gas' else 'expected_net_change_million_bbl'
    item = {'asset':asset,'week_ending':week_ending,field:change_bcf,
            'source_public_at':published.isoformat(),'captured_at':captured_at.isoformat(),
            'source_url':source_url,'source_excerpt':evidence.strip(),'kind':kind,
            'verification':'operator_supplied_source_not_independently_verified'}
    with store.connect(path) as db:
        db.execute('INSERT INTO commodity_storage_expectations VALUES(?,?,?,?)',
                   (store.fingerprint(item),week_ending,item['captured_at'],store.encode(item)))
    return item


def storage_surprise(report, expectations):
    expected=eligible_consensus(report,expectations,asset='natural_gas')
    if not expected:
        return {'status':'pre_release_consensus_missing','surprise_bcf':None,'inventory_signal':None}
    surprise = round(report['net_change_bcf']-expected['expected_net_change_bcf'],3)
    verified=expected.get('verification')=='independently_verified_market_consensus'
    return {'status':'verified_consensus_comparison' if verified else 'provisional_consensus_comparison',
            'surprise_bcf':surprise,'expectation':expected,'consensus_independently_verified':verified,
            'inventory_signal':'looser_than_expected' if surprise>0 else 'tighter_than_expected' if surprise<0 else 'in_line'}


def eligible_consensus(report,expectations,*,asset):
    cutoff=utc(report['released_at'] if asset=='natural_gas' else report['scheduled_at'])
    eligible = [e for e in expectations if e['week_ending']==report['week_ending']
                and e.get('asset','natural_gas')==asset
                and e['kind']=='market_consensus'
                and utc(e['source_public_at'])<=utc(e['captured_at'])<cutoff]
    return max(eligible,key=lambda e:(e['source_public_at'],e['captured_at']),default=None)


def oil_expectations(path, report):
    if not report:
        return report
    with store.connect(path,readonly=True) as db:
        rows=[json.loads(row[0]) for row in db.execute(
            'SELECT payload FROM commodity_storage_expectations WHERE week_ending=?',(report['week_ending'],))]
    return {**report,'consensus':eligible_consensus(report,rows,asset='crude_oil')}


def status(path=DB):
    if not Path(path).is_file():
        return {'latest_release':None,'next_release':None,'source_status':'awaiting_first_poll'}
    with store.connect(path,readonly=True) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='commodity_source_state'").fetchone():
            return {'latest_release':None,'next_release':None,'source_status':'awaiting_first_poll'}
        latest = db.execute('SELECT payload FROM commodity_storage_reports ORDER BY week_ending DESC, acquired_at DESC LIMIT 1').fetchone()
        poll = db.execute("SELECT payload FROM commodity_source_state WHERE key='poll'").fetchone()
        report = json.loads(latest[0]) if latest else None
        if report:
            expectations = [json.loads(row[0]) for row in db.execute(
                'SELECT payload FROM commodity_storage_expectations WHERE week_ending=?',(report['week_ending'],))]
            report['surprise'] = storage_surprise(report,expectations)
            report['surplus_to_five_year_average_bcf'] = report['working_gas_bcf']-report['five_year_average_bcf']
            previous_week = (date.fromisoformat(report['week_ending'])-timedelta(days=7)).isoformat()
            prior = db.execute("""SELECT payload FROM commodity_storage_reports WHERE week_ending=?
                AND acquired_at<=? ORDER BY acquired_at DESC LIMIT 1""",
                (previous_week,report['acquired_at'])).fetchone()
            if prior:
                baseline = json.loads(prior[0]).get('five_year_average_bcf')
                if baseline and report['five_year_average_bcf']:
                    report['seasonal_net_change_bcf'] = report['five_year_average_bcf']-baseline
                    report['prior_surplus_pct'] = 100*(report['previous_working_gas_bcf']/baseline-1)
    return {'latest_release':report,'next_release':None,'source_status':'awaiting_first_poll',
            **(json.loads(poll[0]) if poll else {})}


def refresh(path=DB, *, on_release=None):
    initialize(path)
    prior = status(path)
    attempted = datetime.now(timezone.utc)
    state = {'last_attempt_at':attempted.isoformat(),'next_release':prior['next_release']}
    try:
        client = PublicResearch(path,max_requests=2)
        content,_ = client.fetch(REPORT_URL)
        report = parse_storage(content)
        acquired = datetime.now(timezone.utc)
        if utc(report['released_at'])>acquired:
            raise ValueError('EIA CSV publication time is after acquisition')
        report['acquired_at'] = acquired.isoformat()
        retained = prior['latest_release']
        if retained and report['week_ending']<retained['week_ending']:
            raise ValueError('EIA returned an older report than the latest retained week')
        with store.connect(path) as db:
            inserted=db.execute('INSERT OR IGNORE INTO commodity_storage_reports VALUES(?,?,?,?)',
                                (report['source_sha256'],report['week_ending'],report['acquired_at'],store.encode(report))).rowcount
        if inserted and on_release:
            on_release()
        upcoming = state['next_release']
        schedule_age = attempted-utc(prior['schedule_checked_at']) if prior.get('schedule_checked_at') else timedelta(days=1)
        if (not upcoming or upcoming['date_eastern']!=report['published_next_date']
                or not upcoming['scheduled_at'] or schedule_age>=timedelta(hours=6)):
            try:
                schedule,_ = client.fetch(SCHEDULE_URL)
                upcoming = next_release(report['published_next_date'],parse_schedule(schedule))
                upcoming['source_sha256'] = store.fingerprint(schedule)
                state['schedule_checked_at'] = store.stamp()
            except (OSError,ValueError) as exc:
                upcoming = next_release(report['published_next_date'])
                state['schedule_error'] = str(exc)[:200]
        else:
            state['schedule_checked_at'] = prior['schedule_checked_at']
        due = utc(upcoming['scheduled_at']) if upcoming['scheduled_at'] else acquired+timedelta(minutes=15)
        overdue = bool(upcoming['scheduled_at'] and due<acquired)
        state.update(source_status='awaiting_new_release' if overdue else 'fresh_response',
                     last_success_at=acquired.isoformat(),next_release=upcoming,
                     next_poll_epoch=poll_after_release(due,acquired,21600))
    except (OSError,ValueError) as exc:
        state.update(source_status='unavailable',last_success_at=prior.get('last_success_at'),
                     schedule_checked_at=prior.get('schedule_checked_at'),error=str(exc)[:250],
                     next_poll_epoch=attempted.timestamp()+300)
    with store.connect(path) as db:
        db.execute("INSERT OR REPLACE INTO commodity_source_state VALUES('poll',?)",(store.encode(state),))
    return status(path)


def poll_after_release(due, now, maximum_wait):
    seconds=(due-now).total_seconds()+5
    return now.timestamp()+(60 if seconds<=0 else min(maximum_wait,seconds))
