"""Read-only live measurements and explicitly isolated operational simulations."""
import hashlib
import json
import math
import os
import shutil
import sqlite3
import sys
import time
import unittest
from collections import Counter
from datetime import datetime,timedelta,timezone
from pathlib import Path
from statistics import median
from urllib.request import urlopen

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
from server import research_store as store

OUT=Path(__file__).resolve().parent
LIVE=ROOT/'runtime/live-paper.sqlite3'
RESEARCH=ROOT/'runtime/historical/epc.sqlite3'
EXPERIMENTS=['research/results/current/scorecard.json','research/results/current/experiments.json',
             'research/results/historical-expansion/scorecard.json','research/results/historical-expansion/experiments.json']


def write(name,value):
    (OUT/name).write_text(json.dumps(value,indent=2,ensure_ascii=False),encoding='utf-8')


def stats(values):
    ordered=sorted(values)
    return {'n':len(values),'median_seconds':median(ordered) if ordered else None,
            'p95_seconds_nearest_rank':ordered[math.ceil(.95*len(ordered))-1] if ordered else None}


def capture(tag):
    now=datetime.now(timezone.utc)
    report={'captured_at':now.isoformat(),'kind':'read_only_live_sample','api':{},'frozen_experiment_hashes':{}}
    for endpoint in ('/api/system/status','/api/product/overview','/api/product/news?limit=6&filter=important','/api/live/status'):
        started=time.perf_counter()
        try:
            with urlopen('http://127.0.0.1:3000'+endpoint,timeout=25) as response:
                raw=response.read()
            body=json.loads(raw)
            report['api'][endpoint]={'elapsed_seconds':time.perf_counter()-started,'bytes':len(raw),'status':200}
            if endpoint=='/api/system/status':
                report['runtime']=body
            if endpoint=='/api/live/status':
                report['controls']=body['controls']
                report['operating_intent']=body['operation']['intent']
                report['workers']=body['workers']
                report['worker_supervision']=body['worker_supervision']
                report['counts']=body['counts']
                report['source_status']=body['sources']
                report['last_news']=[{k:e.get(k) for k in ('id','title','provider','published_at','acquired_at','status')}
                                     for e in body['news'][:5]]
                report['outcome_state']=body.get('outcomes')
                report['daily_cap_state']=body.get('telegram_delivery_capacity')
                report['third_key_status']=body.get('third_gemini')
        except Exception as exc:
            report['api'][endpoint]={'elapsed_seconds':time.perf_counter()-started,'error':type(exc).__name__}
    for relative in EXPERIMENTS:
        path=ROOT/relative
        report['frozen_experiment_hashes'][relative]=hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None
    disk=shutil.disk_usage(ROOT)
    report['disk_free_bytes']=disk.free
    report['databases']={}
    for path in (LIVE,RESEARCH,ROOT/'runtime/commodity.sqlite3',ROOT/'runtime/product.sqlite3',
                 ROOT/'research/results/live-learning/general-catalysts.sqlite3'):
        if not path.exists():continue
        with store.connect(path,readonly=True) as db:
            checks=[row[0] for row in db.execute('PRAGMA quick_check')]
            pages=db.execute('PRAGMA page_count').fetchone()[0]
            size=db.execute('PRAGMA page_size').fetchone()[0]
        report['databases'][str(path.relative_to(ROOT))]={'main_file_bytes':path.stat().st_size,
            'wal_file_bytes':path.with_name(path.name+'-wal').stat().st_size if path.with_name(path.name+'-wal').exists() else 0,
            'allocated_page_bytes':pages*size,'quick_check':checks}
    with store.connect(LIVE,readonly=True) as db:
        report['delivery_status_counts']=[dict(r) for r in db.execute('SELECT status,COUNT(*) AS n FROM live_delivery_log GROUP BY status')]
        deliveries=[dict(r) for r in db.execute("""SELECT l.*,a.level,a.event_id FROM live_delivery_log l JOIN live_alerts a
            ON a.id=l.alert_id WHERE l.status='sent' ORDER BY l.id""")]
        samples=[]
        for row in deliveries:
            latency=json.loads(row['payload']).get('latency_seconds')
            if row['level'] and latency:
                samples.append({'at':row['at'],'event_id':row['event_id'],'level':row['level'],**latency})
        report['delivery_latency_samples']=samples
        report['delivery_latency']={key:stats([r[key] for r in samples if key in r])
            for key in ('publication_to_acquisition','acquisition_to_alert_ready','alert_ready_to_delivery','publication_to_delivery')}
        jobs=[dict(r) for r in db.execute('SELECT * FROM live_jobs')]
        news={r['id']:dict(r) for r in db.execute('SELECT id,published_at,acquired_at FROM live_news')}
        groups=Counter()
        for job in jobs:
            if job['state']!='pending':continue
            stamp=news.get(job['event_id'],{}).get('published_at')
            age=(now-datetime.fromisoformat(stamp)).total_seconds()/3600 if stamp else None
            bucket='unknown_publication' if age is None else 'under_1_hour' if age<=1 else '1_to_24_hours' if age<=24 else 'over_24_hours'
            groups[(job['stage'],bucket)]+=1
        report['pending_age_distribution']=[{'stage':stage,'age':age,'n':n} for (stage,age),n in sorted(groups.items())]
        report['pending_deep_reasons']=Counter()
        for job in jobs:
            if job['stage']=='deep' and job['state']=='pending':
                p=json.loads(job['payload'])
                report['pending_deep_reasons'][(p.get('failure') or {}).get('kind','no_failure_record')]+=1
        latest=[]
        for job in jobs:
            if job['stage']!='deep':continue
            p=json.loads(job['payload'])
            metrics=p.get('investigation_metrics')
            if metrics:
                latest.append({'event_id':job['event_id'],'state':job['state'],**metrics})
        report['deep_latest_attempts']=latest
        period=(now-timedelta(minutes=30)).isoformat()
        report['deep_attempts_completed_last_30_minutes']=sum(r.get('completed_at','')>=period for r in latest)
        report['model_request_note']='Per-job latest-attempt metrics can omit earlier retries and correction attempts.'
        report['delivery_duplicates']=[dict(r) for r in db.execute("""SELECT alert_id,COUNT(*) n FROM live_delivery_log
            WHERE status='sent' GROUP BY alert_id HAVING COUNT(*)>1""")]
    write(tag+'.json',report)
    print(json.dumps({'tag':tag,'at':report['captured_at'],'api':report['api'],'delivery_latency':report['delivery_latency'],
                      'deep_attempts_completed_last_30_minutes':report['deep_attempts_completed_last_30_minutes']},ensure_ascii=True),flush=True)
    return report


def isolated_checks():
    names=['test_model_router','test_operation_intent','test_priority_recovery','test_monitoring',
           'test_live_paper','test_live_timestamps','test_news_intake_recovery','test_continuous_commodity','test_smartapi']
    suite=unittest.TestSuite()
    for name in names:
        suite.addTests(unittest.defaultTestLoader.discover(str(ROOT/'tests'),pattern=name+'.py'))
    from unittest.mock import patch
    with (OUT/'isolated-checks.log').open('w',encoding='utf-8') as log,patch.dict(os.environ,
            {'TELEGRAM_BOT_TOKEN':'','TELEGRAM_CHAT_ID':'','premium_api_key':'','SIGNALDESK_PREMIUM_FREE_PROJECT':'0'}):
        result=unittest.TextTestRunner(stream=log,verbosity=2).run(suite)
    summary={'kind':'isolated_software_failures_and_lifecycle_not_financial_accuracy',
        'run':result.testsRun,'failures':[(str(t),text) for t,text in result.failures],
        'errors':[(str(t),text) for t,text in result.errors],'skipped':[(str(t),reason) for t,reason in result.skipped]}
    write('isolated-checks.json',summary)
    print(json.dumps({k:v for k,v in summary.items() if k!='kind'}),flush=True)


if __name__=='__main__':
    capture(sys.argv[1] if len(sys.argv)>1 else 'operational-start')
    if '--isolated' in sys.argv:
        isolated_checks()
