"""One bounded, read-only broker probe using an explicitly retained master."""
import json,sqlite3,sys,time
from datetime import datetime,timedelta,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parents[3]))
from server import commodity_market as market,research_store as store
from server.smartapi import SmartAPI,load_env,ProviderError

out={'started_at':store.stamp(),'calls':[],'external_delivery':False,'trading':False,'quotes':[],'history':[]}
destination=ROOT/'MCX_ACCESS.json'
def save():destination.write_text(json.dumps(out,indent=2),encoding='utf-8')
def observe(record):out['calls'].append(record);save()
load_env(Path('.env'))
with sqlite3.connect('file:runtime/market.sqlite3?mode=ro',uri=True) as db:
    row=db.execute("SELECT a.content,s.sha256,s.acquired_at FROM product_sources s JOIN product_artifacts a USING(sha256) WHERE s.kind='master_fresh'").fetchone()
try:
    if not row:raise ValueError('Retained instrument master absent')
    master=json.loads(row[0]);now=datetime.now(timezone.utc)
    out['instrument_master']={'acquisition':'explicit_retained_original_no_fresh_fallback','source_sha256':row[1],'acquired_at':row[2]}
    contracts={asset:market.contract_at(master,asset,now) for asset in market.ROOTS}
    out['contracts']=contracts
    client=SmartAPI(observer=observe)
    quote=client.quotes({'MCX':[c['token'] for c in contracts.values()]})
    out['quotes']=[{k:r.get(k) for k in ('exchange','tradingSymbol','symbolToken','ltp','exchFeedTime','exchTradeTime','tradeVolume','opnInterest')}
                   for r in quote.get('fetched',[])]
    out['unfetched']=quote.get('unfetched',[])
    save()
    for asset in ('natural_gas','crude_oil'):
        contract=contracts[asset]
        before=datetime.now(timezone.utc);bars=client.candles('MCX',contract['token'],'FIVE_MINUTE',before-timedelta(minutes=40),before-timedelta(minutes=5))
        out['history'].append({'asset':asset,'contract':contract,'bars':bars,'returned_rows':len(bars)})
        save()
    out['status']='broker_calls_completed'
except Exception as exc:
    out['status']='blocked';out['error']={'type':type(exc).__name__,'message':str(exc)[:500]}
finally:
    out['completed_at']=store.stamp();save()
    print(json.dumps({'status':out['status'],'quotes_returned':len(out['quotes']),'histories':len(out['history']),'calls':len(out['calls'])}))
