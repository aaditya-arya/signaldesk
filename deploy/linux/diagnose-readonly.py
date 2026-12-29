"""Standalone, read-only host report for old and new SignalDesk deployments.

Uses only Python's standard library. It never reads .env, broker session files,
raw delivery payloads, authentication headers or private keys.
"""
import argparse
import hashlib
import json
import os
import re
import sqlite3
import subprocess
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen

ASSETS=('natural_gas','crude_oil','gold','silver')
COLLECTORS={
    'mcx_benchmarks':('commodity_quotes',30),
    'poll':('commodity',5),
    'crude_oil':('commodity_crude',5),
    'weather_gfs_global':('commodity_context',60),
    'weather_ecmwf_ifs025':('commodity_context',60),
    'fred':('commodity_context',60),
    'positioning':('commodity_context',60),
    'domestic_consumption':('commodity_context',60),
    'dry_gas_production':('commodity_context',60),
    'lng_exports':('commodity_context',60),
    'steo':('commodity_context',60),
    'fomc':('commodity_context',60),
    'opec':('commodity_context',60),
    'arc_individual_forecast':('commodity_context',60),
    'news_ofac':('commodity_news_ofac',30),
    'news_nhc':('commodity_news_nhc',30),
    'news_fed':('commodity_news_fed',30),
    'news_freeport':('commodity_news_freeport',30),
    'news_cheniere':('commodity_news_cheniere',30),
    'news_eia_today':('commodity_news_eia_today',30),
    'news_eia_press':('commodity_news_eia_press',30),
    'news_ecb':('commodity_news_ecb',30),
    'news_et_commodities':('commodity_news_et_commodities',30),
}
BROKER_KEYS=('ANGEL_API_KEY','ANGEL_CLIENT_CODE','ANGEL_PIN','ANGEL_TOTP_SECRET')


def query(path, sql, args=()):
    if not path.is_file():
        return None
    try:
        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True, timeout=2)) as db:
            db.row_factory=sqlite3.Row
            return [dict(row) for row in db.execute(sql,args)]
    except (sqlite3.Error,OSError):
        return None


def decode(value):
    try:
        return json.loads(value) if value else {}
    except (ValueError,TypeError):
        return {}


def status_endpoint(path):
    try:
        with urlopen('http://127.0.0.1:3000'+path,timeout=2) as response:
            return json.load(response)
    except (OSError,ValueError):
        return None


def service_state():
    keys={'ActiveState','SubState','MainPID','ExecMainStartTimestamp','NRestarts'}
    try:
        result=subprocess.run(['systemctl','show','signaldesk.service',
            '--property='+','.join(sorted(keys))],capture_output=True,text=True,timeout=5,
            check=False)
        return {k:v for k,v in (line.split('=',1) for line in result.stdout.splitlines()
                if '=' in line) if k in keys} or {'status':'unavailable'}
    except (OSError,subprocess.TimeoutExpired):
        return {'status':'unavailable'}


def category(state):
    if state.get('failure_category'):
        return str(state['failure_category'])[:60]
    text=str(state.get('error') or '').lower()
    if not text:
        return None
    if '429' in text or 'rate limit' in text or 'exceeding access rate' in text:
        return 'rate_limited'
    if 'authentication' in text or 'token' in text or 'login' in text or '401' in text:
        return 'authentication_failed'
    if '403' in text:
        return 'access_denied'
    return 'transport_or_parse_failure'


def source_summary(payload):
    state=decode(payload)
    return {key:state.get(key) for key in ('source_status','last_attempt_at',
        'last_success_at','latency_seconds','next_poll_epoch')} | {'failure_category':category(state)}


def config_presence(root):
    """Inspect names/nonempty values only; never return or retain secret values."""
    path=root/'.env'
    present={}
    if path.is_file():
        try:
            for line in path.read_text(encoding='utf-8-sig').splitlines():
                match=re.match(r'^\s*(?:export\s+)?([A-Za-z_][A-Za-z_0-9]*)\s*=\s*(.*)$',line)
                if match:
                    value=match.group(2).split(' #',1)[0].strip().strip('"\'')
                    present[match.group(1)]=bool(value)
        except OSError:
            pass
    return {'env_file_present':path.is_file(),
            'broker_keys_in_env_file':{key:present.get(key,False) for key in BROKER_KEYS},
            'telegram_keys_in_env_file':{key:present.get(key,False) for key in ('TELEGRAM_BOT_TOKEN','TELEGRAM_CHAT_ID')},
            'gemini_key_present_in_env_file':any(present.get(key,False) for key in ('GEMINI_API_KEY','2nd_GEMINI_API','premium_api_key')),
            'instrument_master_present':(root/'runtime/angel-instrument-master.json').is_file(),
            'operating_focus_file_present':(root/'runtime/operating-focus.json').is_file()}


def process_identity(pid):
    try:
        text=(Path('/proc')/str(pid)/'status').read_text()
        uid=int(re.search(r'^Uid:\s+(\d+)',text,re.M).group(1))
        gid=int(re.search(r'^Gid:\s+(\d+)',text,re.M).group(1))
        groups=re.search(r'^Groups:\s*(.*)$',text,re.M)
        return uid,{gid}|({int(x) for x in groups.group(1).split()} if groups else set())
    except (OSError,ValueError,AttributeError):
        return None,None


def database_access(path,pid):
    """Read file modes as the service user; never open a writable connection."""
    uid,groups=process_identity(pid)
    if uid is None:
        return {'path':str(path.resolve()),'exists':path.is_file(),'service_writeable':None,
                'basis':'process_identity_unavailable'}
    def permits(target,mask):
        mode=target.stat().st_mode
        shift=6 if target.stat().st_uid==uid else 3 if target.stat().st_gid in groups else 0
        return bool((mode >> shift)&mask == mask)
    try:
        parent=path.parent
        traverse=all(permits(p,1) for p in (parent,*parent.parents) if p.exists())
        writable=traverse and permits(parent,3) and (not path.exists() or permits(path,2))
        return {'path':str(path.resolve()),'exists':path.is_file(),
                'service_writeable':writable,'basis':'unix_mode_bits_for_running_pid'}
    except OSError:
        return {'path':str(path.resolve()),'exists':path.is_file(),
                'service_writeable':None,'basis':'stat_unavailable'}


def _iso_epoch(value):
    try:
        return datetime.fromtimestamp(float(value),timezone.utc).isoformat() if value else None
    except (TypeError,ValueError,OverflowError):
        return None


def collector_diagnosis(root,service,workers,sources,live_rows,focus):
    controls=decode(live_rows.get('controls'))
    intent=decode(live_rows.get('operating_intent'))
    mode=intent.get('mode') or ('RUNNING' if any(controls.get(k) for k in ('collectors','research','historical','telegram')) else 'STOPPED' if controls else None)
    effective=bool(controls.get('collectors')) and mode=='RUNNING'
    focus_mode=focus.get('mode')
    pid=int(service.get('MainPID') or 0)
    db=root/'runtime/commodity.sqlite3'
    rows={}
    scheduled=dict(COLLECTORS)
    for key in sources:
        if key.startswith('bls_') and key not in scheduled:
            scheduled[key]=('commodity_context',60)
    for key,(worker,interval) in scheduled.items():
        state=sources.get(key,{})
        loop=workers.get(worker,{})
        next_poll=state.get('next_poll_epoch')
        try: next_poll=float(next_poll) if next_poll is not None else None
        except (TypeError,ValueError): next_poll=None
        last_loop=loop.get('heartbeat_at')
        try: next_loop=(datetime.fromisoformat(last_loop).timestamp()+interval) if last_loop else None
        except (TypeError,ValueError): next_loop=None
        if mode=='STOPPED': reason='saved_operating_intent_stopped'
        elif not controls.get('collectors',False): reason='saved_collectors_disabled' if controls else 'controls_unavailable'
        elif focus_mode not in ('commodities_only','unified'): reason='commodity_mode_not_selected'
        elif not last_loop: reason='worker_loop_heartbeat_unavailable'
        elif loop.get('status')=='error': reason='worker_exception_recorded'
        elif next_poll and next_poll>datetime.now(timezone.utc).timestamp(): reason='source_poll_not_due'
        else: reason='due_or_execution_unconfirmed_from_retained_state'
        rows[key]={'worker':worker,'effective_enabled':effective and focus_mode in ('commodities_only','unified'),
                   'last_loop_heartbeat':last_loop,'last_collection_attempt':state.get('last_attempt_at'),
                   'skip_reason':reason,'skip_reason_basis':'inferred_from_saved_state_and_scheduler',
                   'next_source_poll_utc':_iso_epoch(next_poll),
                   'next_worker_iteration_utc':_iso_epoch(next_loop),
                   'database':database_access(db,pid),'last_exception_category':(
                       loop.get('error') if loop.get('status')=='error' else state.get('failure_category')),
                   'last_successful_persistence':state.get('last_success_at')}
    return {'saved_intent':intent or {'mode':'unavailable'},
            'saved_component_collectors_enabled':controls.get('collectors') if controls else None,
            'effective_collectors_enabled':effective,'operating_focus':focus_mode or 'unavailable',
            'collector_rows':rows,
            'interpretation_note':'Heartbeat records a loop entry, not proof that acquisition was attempted.'}


def version_info(root):
    live=status_endpoint('/api/system/status')
    if live:
        ver=live.get('version') or {}
        return {'basis':'running_endpoint',
                **{key:ver.get(key) for key in ('backend_loaded_id','backend_disk_id',
                  'backend_loaded_at','backend_matches_disk','restart_required','frontend_served')}}
    frontend=decode((root/'dist/build-info.json').read_text(encoding='utf-8')) if (root/'dist/build-info.json').is_file() else {}
    digest=hashlib.sha256()
    files=sorted((root/'server').glob('*.py'))
    for file in files:
        digest.update(file.name.encode());digest.update(file.read_bytes())
    return {'basis':'disk_only_running_version_unavailable','backend_disk_sha256':digest.hexdigest() if files else None,
            'frontend_disk':frontend or None}


def main(root):
    root=root.resolve()
    service=service_state()
    commodity=root/'runtime/commodity.sqlite3'
    live=root/'runtime/live-paper.sqlite3'
    router=root/'runtime/inference/gemini/router.sqlite3'
    market=root/'runtime/market.sqlite3'
    quote_rows=query(commodity,"SELECT acquired_at,payload FROM commodity_context_versions WHERE series='mcx_benchmarks' ORDER BY acquired_at DESC LIMIT 1")
    batch=decode(quote_rows[0]['payload']) if quote_rows else {}
    quotes={}
    for asset in ASSETS:
        value=(batch.get('quotes') or {}).get(asset)
        if not value:
            quotes[asset]={'status':'unavailable','reason':'no_retained_quote'}
            continue
        feed=value.get('feed_time')
        try:
            age=round((datetime.now(timezone.utc)-datetime.fromisoformat(feed).astimezone(timezone.utc)).total_seconds())
        except (TypeError,ValueError):
            age=None
        quotes[asset]={key:value.get(key) for key in ('symbol','expiry','last_price',
            'feed_time','acquired_at')} | {'observed_age_seconds':age,
                'batch_acquired_at':quote_rows[0]['acquired_at'] if quote_rows else None}
    state_rows=query(commodity,'SELECT key,payload FROM commodity_source_state')
    sources={row['key']:source_summary(row['payload']) for row in state_rows or []}
    failures=[{'collector':name,**value} for name,value in sources.items()
              if value.get('failure_category') or value.get('source_status')=='unavailable']
    failures.sort(key=lambda row:row.get('last_attempt_at') or '',reverse=True)
    auth=[row for row in failures if row.get('failure_category')=='authentication_failed']
    worker_rows=query(live,"SELECT key,payload FROM live_state WHERE key LIKE 'worker:%'")
    worker_saved={row['key'][7:]:{key:decode(row['payload']).get(key)
                  for key in ('status','heartbeat_at','at','error')} for row in worker_rows or []}
    control_rows=query(live,"SELECT key,payload FROM live_state WHERE key IN ('controls','operating_intent')")
    saved={row['key']:row['payload'] for row in control_rows or []}
    try: focus=decode((root/'runtime/operating-focus.json').read_text(encoding='utf-8'))
    except OSError: focus={}
    health=status_endpoint('/api/health')
    receipts=query(live,'SELECT status,COUNT(*) AS count FROM live_delivery_log GROUP BY status')
    last_receipt=query(live,'SELECT at,status FROM live_delivery_log ORDER BY id DESC LIMIT 1')
    gas=query(commodity,'SELECT week_ending,acquired_at FROM commodity_storage_reports ORDER BY acquired_at DESC LIMIT 1')
    weather=query(commodity,'SELECT model,issued_at,acquired_at FROM commodity_forecast_runs ORDER BY acquired_at DESC LIMIT 2')
    outcome=query(commodity,'SELECT observed_at,status,horizon FROM commodity_outcome_horizons ORDER BY observed_at DESC LIMIT 1')
    legacy_outcome=query(commodity,'SELECT observed_at,status FROM commodity_ledger_outcomes ORDER BY observed_at DESC LIMIT 1')
    model_counts=query(router,'SELECT model,COUNT(*) AS count FROM calls GROUP BY model')
    databases=[{'path':str(p.relative_to(root)),'bytes':p.stat().st_size}
               for p in sorted((root/'runtime').rglob('*.sqlite3'))]
    if (root/'signaldesk.sqlite3').is_file():
        p=root/'signaldesk.sqlite3';databases.append({'path':p.name,'bytes':p.stat().st_size})
    pid=int(service.get('MainPID') or 0)
    product_table=query(market,"SELECT name FROM sqlite_master WHERE type='table' AND name='product_state'")
    database_dependencies={
        'commodity':{**database_access(commodity,pid),'required_in_commodity_only':True},
        'live_controls':{**database_access(live,pid),'required_in_commodity_only':True},
        'equity_product':{**database_access(market,pid),'required_in_commodity_only':False,
                          'product_state_table_present':bool(product_table)},
        'equity_research':{**database_access(root/'runtime/historical/epc.sqlite3',pid),
                           'required_in_commodity_only':False},
    }
    memory=cpu=uptime=None
    if pid>0:
        try:
            pages=(Path('/proc')/str(pid)/'statm').read_text().split()
            memory=round(int(pages[1])*os.sysconf('SC_PAGE_SIZE')/1024**2,1)
            cpu=subprocess.run(['ps','-p',str(pid),'-o','%cpu='],capture_output=True,
                               text=True,timeout=2).stdout.strip() or None
            uptime_text=subprocess.run(['ps','-p',str(pid),'-o','etimes='],capture_output=True,
                                       text=True,timeout=2).stdout.strip()
            uptime=int(uptime_text) if uptime_text.isdigit() else None
        except (OSError,ValueError,subprocess.TimeoutExpired):
            pass
    try:
        disk=os.statvfs(root)
        disk_info={'free_bytes':disk.f_bavail*disk.f_frsize,'total_bytes':disk.f_blocks*disk.f_frsize}
    except (OSError,AttributeError):
        disk_info={'status':'unavailable'}
    return {
        'observed_at_utc':datetime.now(timezone.utc).isoformat(),'application_root':str(root),
        'service':service,'version':version_info(root),'mcx_quotes':quotes,
        'quote_collector':sources.get('mcx_benchmarks',{'status':'unavailable'}),
        'last_broker_authentication_failure':auth[0] if auth else {'status':'not_observed_in_retained_state'},
        'latest_collector_failures':failures[:20], 'collector_state':sources,
        'workers':{'live_health':health or {'status':'endpoint_unavailable'},
                   'retained_status':worker_saved or {'status':'unavailable'}},
        'execution_diagnosis':collector_diagnosis(root,service,worker_saved,sources,saved,focus),
        'configuration_presence':config_presence(root),
        'databases':databases or [{'status':'none_found'}],
        'database_dependencies':database_dependencies,
        'eia':{'gas_latest':gas[0] if gas else {'status':'unavailable'},
               'gas_collector':sources.get('poll',{'status':'unavailable'}),
               'crude_collector':sources.get('crude_oil',{'status':'unavailable'})},
        'weather':{'latest_forecasts':weather or [{'status':'unavailable'}],
                   'gfs_collector':sources.get('weather_gfs_global',{'status':'unavailable'}),
                   'ecmwf_collector':sources.get('weather_ecmwf_ifs025',{'status':'unavailable'})},
        'latest_outcome':(outcome or legacy_outcome or [{'status':'unavailable'}])[0],
        'all_router_calls':model_counts if model_counts is not None else [{'status':'unavailable'}],
        'commodity_model_calls':{'status':'not_attributable_from_router_schema'},
        'telegram':{'counts':receipts if receipts is not None else [{'status':'unavailable'}],
                    'latest_receipt':(last_receipt or [{'status':'unavailable'}])[0]},
        'resources':{'process_rss_mib':memory,'process_cpu_percent':cpu,
                     'process_uptime_seconds':uptime,'disk':disk_info},
    }


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--root',type=Path,default=Path('/opt/signaldesk'))
    args=parser.parse_args()
    print(json.dumps(main(args.root),indent=2,sort_keys=True))
