"""Reveal fresh descriptive market outcomes only after all replay results freeze."""
from datetime import datetime, timedelta
import hashlib
import json
import math
from pathlib import Path
from zoneinfo import ZoneInfo

from server.smartapi import SmartAPI,load_env,sanitized
from server.product import resolve_identity
from server import research_store as store
from .evaluate_real_market import ROOT,OUT,save


def main():
    manifest=json.loads((OUT/'manifest.json').read_text(encoding='utf8'))
    results=[];hashes={}
    for c in manifest['cases']:
        p=OUT/'cases'/f"{c['id']}.json"
        if not p.exists():raise ValueError('Every case must freeze before revealing outcomes: '+c['id'])
        digest=hashlib.sha256(p.read_bytes()).hexdigest()
        if digest!=p.with_suffix('.sha256').read_text().strip():raise ValueError('Frozen assessment digest mismatch')
        hashes[c['id']]=digest;results.append(json.loads(p.read_text(encoding='utf8')))
    dest=OUT/'outcomes'
    if (dest/'reveal.json').exists():raise ValueError('Outcome reveal already exists; do not refetch successful requests')
    dest.mkdir(exist_ok=True)
    save(dest/'frozen-assessment-hashes.json',{'checked_at':store.stamp(),'hashes':hashes})
    load_env(ROOT/'.env');receipts=[];series={};failures=[];identities={}
    try:
        client=SmartAPI(observer=receipts.append)
    except Exception as exc:
        save(dest/'reveal.json',{'revealed_at':store.stamp(),'mode':'historical_replay_not_prospective','status':'price_authentication_blocked','error':sanitized(str(exc)),'provider_receipts':receipts,'assessment_hashes':hashes});return
    tickers=set()
    for r in results:
        if r['input'].get('publisher_symbol'):tickers.add(r['input']['publisher_symbol'])
        tickers.update(t for t in r.get('direct_company_ids',[]) if not t.startswith('DISCOVERED_'))
    requests=[('NIFTY50','99926000')]
    for ticker in sorted(tickers):
        identity=resolve_identity({'ticker':ticker,'title':ticker});identities[ticker]=identity
        if identity and identity.get('instrument_token'):requests.append((ticker,str(identity['instrument_token'])))
        else:failures.append({'symbol':ticker,'reason':'no exact current instrument mapping'})
    ist=ZoneInfo('Asia/Kolkata');start=datetime(2026,11,20,9,15,tzinfo=ist);end=datetime(2026,12,11,15,30,tzinfo=ist)
    for symbol,token in requests:
        try:
            rows=client.candles('NSE',token,'ONE_DAY',start,end)
            raw={'symbol':symbol,'token':token,'interval':'ONE_DAY','from':start.isoformat(),'to':end.isoformat(),'acquired_at':store.stamp(),'rows':rows,'fresh_acquisition':True}
            save(dest/(symbol+'-raw.json'),raw)
            daily={}
            for row in rows:
                if len(row)<6 or not all(isinstance(v,(int,float)) and math.isfinite(v) for v in row[1:6]):raise ValueError('Invalid source OHLCV row')
                if min(row[1:5])<=0 or row[2]<max(row[1],row[4]) or row[3]>min(row[1],row[4]):raise ValueError('Inconsistent source OHLC values')
                ts=datetime.fromisoformat(row[0]);day=ts.astimezone(ist).date().isoformat()
                if day in daily and daily[day]!=row:raise ValueError('Conflicting duplicate daily price')
                daily[day]=row
            series[symbol]=daily
        except Exception as exc:failures.append({'symbol':symbol,'error':sanitized(str(exc))})
    revealed=[];benchmark=series.get('NIFTY50',{})
    for r in results:
        c=r['input'];pub=datetime.fromisoformat(c['public_at']).astimezone(ist);day=pub.date().isoformat()
        symbols=[c['publisher_symbol']] if c.get('publisher_symbol') else r.get('direct_company_ids',[])
        for symbol in dict.fromkeys(symbols):
            prices=series.get(symbol,{})
            previous=[d for d in benchmark if (d<=day if (pub.hour,pub.minute)>=(15,30) else d<day)]
            after=sorted(d for d in benchmark if d>day)
            output={'case_id':c['id'],'symbol':symbol,'publication_bound':c['public_at'],'evidence_tier':'C','verified_training_eligible':False,
                'corporate_actions_verified':False,'price_source':'fresh SmartAPI ONE_DAY','assessment_sha256':hashes[c['id']],
                'limitation':'Descriptive historical replay; not prospective P&L, causality or model accuracy. Date-only bounds may miss intraday reaction. No silent cached substitution.'}
            if not previous or not after:output['status']='insufficient_fresh_benchmark_data';revealed.append(output);continue
            ref=max(previous);entry=after[0];windows={}
            for horizon in [1,3,5]:
                if len(after)<horizon:windows[str(horizon)]={'status':'not_matured_within_acquired_sessions'};continue
                exit=after[horizon-1]
                if any(d not in prices for d in [ref,entry,exit]):windows[str(horizon)]={'status':'missing_fresh_stock_data'};continue
                stock=100*(prices[exit][4]/prices[ref][4]-1);bench=100*(benchmark[exit][4]/benchmark[ref][4]-1)
                openstock=100*(prices[exit][4]/prices[entry][1]-1);openbench=100*(benchmark[exit][4]/benchmark[entry][1]-1)
                windows[str(horizon)]={'status':'observed_unadjusted_experimental','reference_close_day':ref,'entry_open_day':entry,'exit_close_day':exit,
                    'stock_reference_close':prices[ref][4],'stock_entry_open':prices[entry][1],'stock_exit_close':prices[exit][4],
                    'benchmark_reference_close':benchmark[ref][4],'benchmark_entry_open':benchmark[entry][1],'benchmark_exit_close':benchmark[exit][4],
                    'stock_return_pct':stock,'benchmark_return_pct':bench,'excess_return_pp':stock-bench,
                    'next_open_stock_return_pct':openstock,'next_open_benchmark_return_pct':openbench,'next_open_excess_return_pp':openstock-openbench,
                    'illustrative_roundtrip_cost_pp':0.3,'next_open_stock_return_after_illustrative_cost_pct':openstock-0.3}
            output.update(status='computed_where_available',windows=windows);revealed.append(output)
    # Ensure nothing in reasoning changed after the outcome query.
    if any(hashlib.sha256((OUT/'cases'/f'{i}.json').read_bytes()).hexdigest()!=h for i,h in hashes.items()):raise ValueError('Frozen assessment changed during reveal')
    save(dest/'reveal.json',{'revealed_at':store.stamp(),'status':'fresh_acquisition_completed_with_explicit_gaps','mode':'historical_replay_not_prospective',
        'provider_receipts':receipts,'failures':failures,'instrument_identities':identities,'assessment_hashes':hashes,'outcomes':revealed,
        'no_model_predictions_or_accuracy_claim':True,'external_delivery':False})
    print('Outcome reveal saved:',len(revealed),'company cases;',len(receipts),'provider requests;',len(failures),'acquisition/mapping failures',flush=True)


if __name__=='__main__':main()
