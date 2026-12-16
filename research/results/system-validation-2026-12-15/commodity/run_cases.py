"""Replay frozen original bytes through existing commodity paths, dry delivery."""
import hashlib,json,sqlite3,sys,time
from datetime import datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parents[3]))
from server import commodity,commodity_alerts as alerts,commodity_news as news,commodity_sources as sources
from server import commodity_outlook as outlook,research_store as store
from server.public_research import utc

PRODUCTION=Path('runtime/commodity.sqlite3')
frozen_raw=(ROOT/'FROZEN_REFERENCES.json').read_bytes()
assert hashlib.sha256(frozen_raw).hexdigest()==(ROOT/'REFERENCE_SHA256.txt').read_text().strip()
references=json.loads(frozen_raw)
inputs=json.loads((ROOT/'inputs.json').read_text())['cases']
started=store.stamp()
assert started>references['frozen_at']

class ReplayAcquisition:
    def __init__(self,path,max_requests=5):
        self.path=path;self.requests=0;self.max_requests=max_requests
        self.attempts=[]
    def fetch(self,url):
        self.requests+=1
        if self.requests>self.max_requests:raise ValueError('Original request budget')
        custom=next((c for c in inputs if c['url']==url and c.get('sha256')),None)
        with sqlite3.connect('file:'+str(PRODUCTION)+'?mode=ro',uri=True) as db:
            original=db.execute('SELECT a.content,a.content_type,r.collected_at FROM research_receipts r JOIN research_artifacts a USING(sha256) WHERE url=? ORDER BY collected_at DESC LIMIT 1',(url,)).fetchone()
        if custom:
            data=(ROOT/'sources'/custom['sha256']).read_bytes();ctype=custom['content_type']
        elif original:
            data,ctype,_=original
        else:raise OSError('Original source absent from frozen replay pack: '+url)
        self.attempts.append({'url':url,'sha256':store.fingerprint(data),'acquisition':'explicit_original_byte_replay'})
        return data,ctype

def inspect_news(c,path):
    publisher=c['publisher']
    if publisher not in news.FEEDS:
        return {'classification':'BLOCKED','runtime_output':None,'blocker':'No installed commodity collector/interpretation adapter for '+publisher,'model_requests':0}
    with patch.object(news,'PublicResearch',ReplayAcquisition):
        ok=news.refresh_source(path,publisher,force=True)
    with store.connect(path,readonly=True) as db:
        row=db.execute('SELECT payload FROM commodity_developments WHERE source_url=?',(c['url'],)).fetchone()
    entry=json.loads(row[0]) if row else None
    if not entry:return {'classification':'BLOCKED','runtime_output':None,'blocker':'Normal collector did not retain selected input','source_state':sources.source_state(path,'news_'+publisher)}
    interpretation=entry.get('interpretation')
    rendered=list(alerts.news_decisions([entry])) if interpretation else []
    return {'runtime_output':interpretation,'collected_entry':entry,
            'decisions':rendered,'previews':[alerts.render(item) for item in rendered],
            'source_state':sources.source_state(path,'news_'+publisher),
            'alert_decision':'suppressed_historical_or_insufficient_importance',
            'source_input_limitation':'Replay preserves feed assertions. Document detail is acquired only when the installed collector selects it.'}

results=[]
for c in inputs:
    t=time.perf_counter()
    path=ROOT/(c['id']+'.sqlite3')
    if path.exists():raise RuntimeError('Successful cases must not be silently rerun')
    news.initialize(path)
    value={'id':c['id'],'source_url':c['url'],'publication_at':c.get('published_at'),'publication_date':c['public_date'],
           'publication_basis':'publisher timestamp' if c.get('published_at') else 'date_only',
           'prior_engine_exposure':c['prior_engine_receipt'],'reference_sha256':hashlib.sha256(frozen_raw).hexdigest(),
           'model_requests':0,'models':[],'historical_comparables':[],'observed_returns_revealed_to_runtime':False,
           'delivery':'dry_run_no_send','assessment_kind':'retrospective_original_byte_replay_not_prospective'}
    if c['acquisition']=='blocked':
        value.update(classification='BLOCKED',runtime_output=None,blocker='Original public source access failed',
                     source_failure={'http_status':c.get('http_status'),'error_type':c.get('error_type')})
    elif c['id']=='NG04':
        raw=(ROOT/'sources'/c['sha256']).read_bytes()
        report=commodity.parse_storage(raw)
        report['acquired_at']=c['report']['acquired_at']
        report['surprise']=commodity.storage_surprise(report,[])
        items=list(alerts.inventory_decisions({'latest_release':report},None))
        value.update(runtime_output=report,decisions=items,previews=[alerts.render(i) for i in items],
            alert_decision='context_only_no_captured_pre_release_consensus',
            historical_comparables={'status':'No comparable retrieval invoked by inventory path'})
    elif c['id'] in ('NG05','NG06'):
        runs=c['runs'];p,n=runs[1],runs[0]
        comparison=sources.compare_runs(p,n)
        at=max(utc(p['acquired_at']),utc(n['acquired_at']))
        rows=list(alerts.weather_decisions({n['model']:comparison},at))
        value.update(runtime_output=comparison,decisions=rows,previews=[alerts.render(i) for i in rows],
                     alert_decision='watch_or_no_change' if not any(i['importance']=='high' for i in rows) else 'high_importance_in_retrospective_window',
                     source_timing_limitation='Runs were received after issue. Replay never claims an issue-time prospective forecast observation.')
    elif c['id']=='CL01':
        items=list(alerts.inventory_decisions({},c['oil']))
        value.update(runtime_output=c['oil'],decisions=items,previews=[alerts.render(i) for i in items],
                     alert_decision='watch_no_captured_consensus_and_missing_prior_product_comparisons')
    else:
        value.update(inspect_news(c,path))
    value['processing_seconds']=round(time.perf_counter()-t,6)
    results.append(value)
    (ROOT/'RUNTIME_OUTPUTS.json').write_text(json.dumps({'started_at':started,'reference_frozen_at':references['frozen_at'],'cases':results},indent=2,ensure_ascii=False),encoding='utf-8')
    print(c['id'],value.get('classification'),value.get('alert_decision'),value['processing_seconds'],flush=True)

assert (ROOT/'FROZEN_REFERENCES.json').read_bytes()==frozen_raw
