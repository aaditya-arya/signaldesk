"""Observe only bars after frozen assessments. Offline reuse is explicit; no collector."""
import json
from datetime import datetime,timezone,timedelta
from zoneinfo import ZoneInfo
from server import business_intelligence as bi, research_store as store
from server.public_research import utc
from tools.complete_intelligence_cycles import price_series,company_symbols


def intraday_outcome(task,series,now,*,symbols=None):
    symbol=(company_symbols() if symbols is None else symbols).get(task['company_id'])
    if not symbol:return {'status':'pending_instrument_identity','reason':'No verified tradable symbol continuity.'}
    stock=series.get(symbol,{});market=series.get('Nifty 50',{})
    if not stock:return {'status':'pending_intraday_series','reason':f'Resolved symbol {symbol}, awaiting intraday five-minute bars.'}
    times=sorted(t for t in market if utc(t)>=utc(task['entry_not_before']))
    if len(times)<6:return {'status':'pending_intraday_series','reason':'Need six completed five-minute benchmark bars after entry eligibility.'}
    selected=times[:6]
    if any(utc(b)-utc(a)!=timedelta(minutes=5) for a,b in zip(selected,selected[1:])):
        return {'status':'pending_contiguous_intraday_window','reason':'First 30-minute window crosses a session gap or has missing bars.'}
    if any(t not in stock or len(stock[t])!=1 or len(market[t])!=1 for t in selected):
        return {'status':'pending_aligned_intraday_data','reason':'Stock/benchmark intraday evidence missing or conflicting.'}
    if utc(selected[-1])+timedelta(minutes=5)>now:return {'status':'pending_intraday_completion'}
    s0,s1=stock[selected[0]][0],stock[selected[-1]][0];b0,b1=market[selected[0]][0],market[selected[-1]][0]
    sr=(s1['bar']['close']/s0['bar']['open']-1)*100;br=(b1['bar']['close']/b0['bar']['open']-1)*100
    return {'status':'observed_provisional_unadjusted','entry_time':selected[0],
        'exit_time':(utc(selected[-1])+timedelta(minutes=5)).isoformat(),
        'stock_return_pct':sr,'benchmark_return_pct':br,'excess_return_pct':sr-br,
        'source_ids':sorted({r['source_id'] for t in selected for r in (stock[t][0],market[t][0])}),
        'long_return_after_cost_pct':{str(c):sr-c/100 for c in task['costs_bps']},
        'corporate_actions_verified':False,'independently_verified_label':False,'market_direction_prediction':None}


def read_intraday(path, *, symbols=None):
    series={};last_sid=None;last_digest=None;last_raw=None
    sym_set=set(symbols) if symbols is not None else None
    with store.connect(path,readonly=True) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='research_intraday_prices'").fetchone():return series
        if sym_set is not None:
            if not sym_set:return series
            ph=','.join('?' for _ in sym_set)
            cursor=db.execute(
                f"SELECT symbol,timestamp,payload FROM research_intraday_prices WHERE symbol IN ({ph}) ORDER BY json_extract(payload,'$.source_id')",
                tuple(sorted(sym_set)),
            )
        else:
            cursor=db.execute("SELECT symbol,timestamp,payload FROM research_intraday_prices ORDER BY json_extract(payload,'$.source_id')")
        for item in cursor:
            row=json.loads(item['payload']);sid=row['source_id']
            if sid!=last_sid:
                original=bi.read_source(path,sid)
                last_sid=sid;last_digest=original['sha256']
                last_raw={r[0]:r for r in json.loads(original['content'])['rows']}
            bar=row['bar']
            if last_digest!=row['source_sha256'] or last_raw.get(bar['timestamp'])!=[bar[k] for k in ('timestamp','open','high','low','close','volume')]:
                raise ValueError('Intraday bars do not match retained source evidence')
            variants=series.setdefault(item['symbol'],{}).setdefault(utc(bar['timestamp']).isoformat(),[])
            if not any(r['bar']==bar for r in variants):variants.append(row)
    last_raw=None
    return series


def outcome(task,series,now,intraday=None,*,symbols=None):
    if task['horizon']=='30_minutes':return intraday_outcome(task,intraday or {},now,symbols=symbols)
    symbol=(company_symbols() if symbols is None else symbols).get(task['company_id'])
    if not symbol:return {'status':'pending_instrument_identity','reason':'No verified tradable symbol continuity.'}
    if not series.get(symbol):
        awaiting_acq=utc(task['entry_not_before'])<=now
        return {'status':'pending_future_market_data',
            'detail_status':'pending_market_data_acquisition' if awaiting_acq else 'pending_future_sessions',
            'reason':f'Resolved symbol {symbol}, awaiting daily bars in research_prices.' if awaiting_acq else 'Insufficient aligned sessions strictly after the frozen assessment.'}
    def bar(symbol,day):
        rows=series.get(symbol,{}).get(day,[])
        distinct={store.fingerprint(r['bar']) for r in rows}
        return rows[0] if len(distinct)==1 else None
    sessions=[]
    for day in sorted(series.get('Nifty 50',{})):
        market=bar('Nifty 50',day)
        if not market:continue
        if utc(market['bar']['timestamp'])<utc(task['entry_not_before']):continue
        sessions.append(day)
    # Missing stock sessions cannot silently shorten a five-session horizon.
    eligible=[]
    for day in sessions:
        stock=bar(symbol,day)
        if not stock:return {'status':'pending_aligned_market_data','reason':'Missing or conflicting stock bar in benchmark session sequence.'}
        if not eligible and stock['bar']['volume']<=0:continue
        if utc(stock['bar']['timestamp'])<utc(task['entry_not_before']):return {'status':'pending_aligned_market_data','reason':'Stock and benchmark entry timestamps disagree.'}
        eligible.append(day)
        if len(eligible)==int(task['horizon'].split('_')[0]):break
    n=int(task['horizon'].split('_')[0])
    if len(eligible)<n:return {'status':'pending_future_market_data','reason':'Insufficient aligned sessions strictly after the frozen assessment.'}
    entry,exit=eligible[0],eligible[n-1]
    complete=datetime.fromisoformat(exit+'T15:35:00').replace(tzinfo=ZoneInfo('Asia/Kolkata'))
    if complete>now:return {'status':'pending_session_completion','reason':'Daily bar may still be partial.'}
    s0,s1=bar(symbol,entry),bar(symbol,exit);b0,b1=bar('Nifty 50',entry),bar('Nifty 50',exit)
    sr=(s1['bar']['close']/s0['bar']['open']-1)*100;br=(b1['bar']['close']/b0['bar']['open']-1)*100
    return {'status':'observed_provisional_unadjusted','entry_time':s0['bar']['timestamp'],'exit_day':exit,
        'stock_return_pct':sr,'benchmark_return_pct':br,'excess_return_pct':sr-br,
        'long_return_after_cost_pct':{str(c):sr-c/100 for c in task['costs_bps']},
        'source_ids':sorted({r['source_id'] for r in (s0,s1,b0,b1)}),'source_adjustments_verified':False,
        'sector_benchmark':'pending','independently_verified_label':False,'market_direction_prediction':None}


def run(path=None,*,limit=None,stop_event=None):
    path=path or bi.DB;now=datetime.now(timezone.utc);results=[]
    symbols=company_symbols()
    query="""SELECT * FROM research_prospective_outcomes WHERE state NOT LIKE 'observed%'
        ORDER BY COALESCE(json_extract(payload,'$.last_observation_check_at'),'') ASC,id"""
    with store.connect(path,readonly=True) as db:
        rows=[dict(r) for r in db.execute(query+(' LIMIT ?' if limit is not None else ''),(limit,) if limit is not None else ())]
        pending=db.execute("SELECT COUNT(*) FROM research_prospective_outcomes WHERE state NOT LIKE 'observed%'").fetchone()[0]
    tasks=[(row['id'],json.loads(row['payload'])) for row in rows]
    needed_symbols={'Nifty 50'}|{symbols[t['company_id']] for _,t in tasks if t.get('company_id') in symbols}
    if tasks and needed_symbols!={'Nifty 50'}:
        need_daily=any(t.get('horizon')!='30_minutes' and t.get('company_id') in symbols for _,t in tasks)
        need_intraday=any(t.get('horizon')=='30_minutes' and t.get('company_id') in symbols for _,t in tasks)
        series=price_series(path,symbols=needed_symbols) if need_daily else {}
        intraday=read_intraday(path,symbols=needed_symbols) if need_intraday else {}
    else:
        series={};intraday={}
    for row_id,task in tasks:
        if stop_event and stop_event.is_set():break
        result=outcome(task,series,now,intraday,symbols=symbols)
        with store.connect(path) as db:db.execute('UPDATE research_prospective_outcomes SET state=?,payload=? WHERE id=?',
            (result['status'],store.encode({**task,'last_observation_check_at':store.stamp(),'observation':result}),row_id))
        results.append({'task_id':row_id,**result})
    value={'checked_at':store.stamp(),'pending_before_batch':pending,'acquisition':'explicit_retained_price_reuse_no_fresh_broker_request','results':results}
    out=bi.ROOT/'research/results/prospective/outcomes.json';out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(value,indent=2),encoding='utf-8')
    print(json.dumps({'tasks_checked':len(results),'observed':sum(r['status'].startswith('observed') for r in results)}))
    return value


if __name__=='__main__':run()
