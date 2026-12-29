"""Full-session diagnostic review with exact signal cutoffs and visible gaps."""
import argparse
from datetime import datetime,timedelta
import hashlib
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from driftwatch.market import Angel,HistoricalRateLimit,now_ist
from driftwatch.locking import historical_lock,file_lock
from driftwatch.week import packed
from driftwatch.universe import save_json
from driftwatch.cutoff_evaluation import prediction,evaluate


def merge_rows(*sources):
    result={}
    for source in sources:
        for row in source: result[row[0]]=row
    return [result[t] for t in sorted(result)]


def coverage(rows,day,cutoff):
    start=datetime.fromisoformat(day+'T09:15:00+05:30');end=datetime.fromisoformat(cutoff)
    stamps={r[0] for r in rows}
    missing=[];future=[]
    for i in range(75):
        stamp=start+timedelta(minutes=5*i)
        if stamp.isoformat() not in stamps:
            (missing if stamp+timedelta(minutes=5)<=end else future).append(stamp.isoformat())
    return dict(missing_before_cutoff=missing,unavailable_later=future)


def build(session,output,fetch=False):
    from main import load_config
    from dotenv import load_dotenv
    output.mkdir(parents=True,exist_ok=True)
    if (output/'dataset.json').exists(): raise ValueError('Review set frozen; use a new output folder')
    cfg=load_config();records=[json.loads(p.read_text()) for p in sorted((session/'cases').glob('*.json'))]
    if not records: raise ValueError('No confirmed cases')
    raw={};fetch_status=[]
    cache=output/'session-candles';cache.mkdir(exist_ok=True)
    for record in records:
        token=record['token'];day=datetime.fromisoformat(record['signal']['end']).date().isoformat();key=(token,day)
        if key not in raw:
            full=session/'broker-candles'/f'{token}.json'
            saved=json.loads(full.read_text()) if full.exists() else []
            raw[key]=merge_rows(saved,record['candles'])
        else: raw[key]=merge_rows(raw[key],record['candles'])
    if fetch:
        load_dotenv(ROOT/'.env')
        with historical_lock(ROOT/'runtime'),file_lock(ROOT/'runtime'/'live'/'scanner.lock'):
            try:
                broker=Angel({**cfg,'rest_spacing_seconds':3})
            except RuntimeError:
                broker=None
                save_json(output/'preparation.json',dict(status='broker_login_unavailable',note='Using archived candles; missing slots remain explicitly marked. No invented candles.'))
            for (token,day),rows in raw.items():
                if broker is None: break
                target=cache/f'{token}_{day}.json'
                if target.exists(): continue
                start=datetime.fromisoformat(day+'T09:15:00+05:30');end=start.replace(hour=15,minute=30,second=10)
                try:
                    fetched=broker.candles(token,end=end,start=start)
                    save_json(target,packed(fetched))
                    fetch_status.append(dict(token=token,day=day,rows=len(fetched),status='fetched' if fetched else 'empty'))
                except Exception as error:
                    fetch_status.append(dict(token=token,day=day,status='failed',error_type=type(error).__name__))
                save_json(output/'preparation.json',dict(processed=len(fetch_status),total=len(raw),requests=fetch_status))
                print('Chart sessions',len(fetch_status),'/',len(raw),flush=True)
    cases=[]
    for record in records:
        token=record['token'];cutoff=datetime.fromisoformat(record['signal']['end']).isoformat();day=cutoff[:10]
        cached=cache/f'{token}_{day}.json'
        rows=merge_rows(raw[(token,day)],json.loads(cached.read_text()) if cached.exists() else [])
        current=[r for r in rows if r[0][:10]==day]
        context=[r for r in rows if datetime.fromisoformat(r[0])+timedelta(minutes=5)<=datetime.fromisoformat(cutoff)]
        key='diagnostic-'+hashlib.sha256((token+cutoff).encode()).hexdigest()[:12]
        cases.append(dict(id=key,symbol=record['symbol'],token=token,cutoff=cutoff,detected_at=record['detected_at'],
                          bot_direction=record['signal']['direction'],pattern_start=datetime.fromisoformat(record['signal']['start']).isoformat(),
                          context=context,session=current,coverage=coverage(current,day,cutoff),split='train',
                          prediction=prediction(context,cutoff,cfg)))
    # Negative/ordinary cutoffs from the same sessions reveal false positives and missed drifts.
    existing={(c['token'],c['cutoff']) for c in cases}
    for token,day in list(raw)[:10]:
        cached=cache/f'{token}_{day}.json'
        rows=merge_rows(raw[(token,day)],json.loads(cached.read_text()) if cached.exists() else [])
        for clock in ('10:45','13:00','14:30'):
            cutoff=day+'T'+clock+':00+05:30'
            if (token,cutoff) in existing: continue
            context=[r for r in rows if datetime.fromisoformat(r[0])+timedelta(minutes=5)<=datetime.fromisoformat(cutoff)]
            pred=prediction(context,cutoff,cfg)
            if pred['label']=='unavailable': continue
            symbol=next(r['symbol'] for r in records if r['token']==token)
            current=[r for r in rows if r[0][:10]==day]
            cases.append(dict(id='control-'+hashlib.sha256((token+cutoff).encode()).hexdigest()[:12],symbol=symbol,token=token,
                              cutoff=cutoff,detected_at=None,bot_direction=None,pattern_start=pred['start'],context=context,
                              session=current,coverage=coverage(current,day,cutoff),split='train',prediction=pred))
            break
    data=dict(format_version=2,settings=cfg,cases=cases,source_session=str(session),review_type='diagnostic_marked',
              volume_role='ignored_for_human_pattern_labels',created_at=now_ist().isoformat())
    data['dataset_id']=hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()
    save_json(output/'dataset.json',data)
    public={**data,'cases':[{**{k:v for k,v in c.items() if k!='context'},'evaluation_ready':len(c['context'])>=cfg['baseline']+cfg['window_min']} for c in cases]}
    page=(ROOT/'tools'/'drift_review_template.html').read_text(encoding='utf-8')
    (output/'index.html').write_text(page.replace('__DATA__',json.dumps(public).replace('<','\\u003c')),encoding='utf-8')
    return dict(page=str(output/'index.html'),cases=len(cases),alerts=len(records),dataset_id=data['dataset_id'])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--session',type=Path,default=ROOT/'runtime/live/2026-12-03_091732')
    parser.add_argument('--output',type=Path,default=ROOT/'runtime/drift-review/2026-12-06')
    parser.add_argument('--fetch-session',action='store_true')
    parser.add_argument('--labels',type=Path,help='Compare an exported answers JSON against --output/dataset.json')
    args=parser.parse_args()
    if args.labels:
        result=evaluate(json.loads((args.output/'dataset.json').read_text()),json.loads(args.labels.read_text()))
        save_json(args.output/'evaluation.json',result);print(json.dumps(result['counts']))
    else: print(json.dumps(build(args.session,args.output,args.fetch_session)))
