"""Fresh official NSE report spot checks for selected real research outcomes.

Exact checks do not establish corporate-action adjustment or original dissemination time.
"""
import csv
import io
import json
import zipfile
import argparse
from datetime import date
from pathlib import Path

from server import research_store as store
from server.fundamental import ROOT,DB,workbench
from tools.epc_backfill import Acquisition


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--all-complete',action='store_true',help='Check every existing non-stale complete provisional primary outcome')
    args=parser.parse_args()
    value=workbench();rows=value['events']
    subject=next(r for r in rows if r['event']['company']=='KEC' and r['event']['pdf_date']=='2025-01-24')
    comparable=next((c for c in subject['comparables'] if c['company']=='KPIL'),None)
    selected=[subject]+[r for r in rows if comparable and r['id']==comparable['id']]
    if args.all_complete:selected=[r for r in rows if r['eligibility']=='provisional' and not r['features']['missing'] and not any(f.startswith('stale_') for f in r['flags']) and r['outcomes'].get('1D')]
    acq=Acquisition(DB);cache={};checks=[];errors=[]
    for row in selected:
        o=row['outcomes']['1D'];event=row['event']
        for leg,day in [('entry',o['entry_day']),('exit',o['exit_day'])]:
            try:
                compact=day.replace('-','');ddmmyyyy=compact[6:]+compact[4:6]+compact[:4]
                stock_url=f'https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{compact}_F_0000.csv.zip'
                legacy=day<'2024-07-08'
                if legacy:
                    stamp=date.fromisoformat(day).strftime('%d%b%Y').upper()
                    stock_url=f'https://nsearchives.nseindia.com/content/historical/EQUITIES/{day[:4]}/{stamp[2:5]}/cm{stamp}bhav.csv.zip'
                index_url=f'https://nsearchives.nseindia.com/content/indices/ind_close_all_{ddmmyyyy}.csv'
                for url in (stock_url,index_url):
                    if url not in cache:
                        body,ctype,_=acq.fetch(url,reuse=False)
                        sid='nse-check-'+store.fingerprint([url,store.fingerprint(body)])[:20]
                        sha=store.source(DB,sid,'official_market_check',url,body,{'day':day,'fresh':True},ctype)
                        cache[url]=(body,sha,sid)
                with zipfile.ZipFile(io.BytesIO(cache[stock_url][0])) as archive:
                    names=[n for n in archive.namelist() if n.lower().endswith('.csv')]
                    if len(names)!=1:raise ValueError('Unexpected official bhavcopy archive')
                    records=list(csv.DictReader(io.StringIO(archive.read(names[0]).decode('utf-8-sig'))))
                symbol=event['symbol'].removesuffix('-EQ')
                matched=[r for r in records if r.get('SYMBOL' if legacy else 'TckrSymb')==symbol and r.get('SERIES' if legacy else 'SctySrs')=='EQ']
                if len(matched)!=1:raise ValueError('Exact official equity identity not found')
                index=list(csv.DictReader(io.StringIO(cache[index_url][0].decode('utf-8-sig'))))
                index=[{k.strip():v.strip() for k,v in r.items()} for r in index]
                benchmark=[r for r in index if r.get('Index Name','').lower()=='nifty 50']
                if len(benchmark)!=1:raise ValueError('Exact official benchmark identity not found')
                stock=matched[0];b=benchmark[0]
                field='open' if leg=='entry' else 'close'
                observed_stock=float(stock[('OPEN' if leg=='entry' else 'CLOSE') if legacy else ('OpnPric' if leg=='entry' else 'ClsPric')])
                observed_index=float(b['Open Index Value' if leg=='entry' else 'Closing Index Value'])
                for instrument,expected,actual,url in [(symbol,o['stock_entry_open' if leg=='entry' else 'stock_exit_close'],observed_stock,stock_url),('Nifty 50',o['benchmark_entry_open' if leg=='entry' else 'benchmark_exit_close'],observed_index,index_url)]:
                    checks.append({'event_id':row['id'],'company':event['company'],'day':day,'instrument':instrument,'field':field,'smartapi':expected,'official_nse':actual,'matches':abs(actual-expected)<.011,'source_url':url,'source_sha256':cache[url][1],'source_id':cache[url][2]})
            except Exception as error:errors.append({'event_id':row['id'],'day':day,'reason':str(error)[:250]})
        print('checked',event['company'],event['pdf_date'],flush=True)
    result={'mode':'fresh_official_report_spot_checks','not_adjustment_verification':True,'checks':checks,'errors':errors,'checked_at':store.stamp()}
    result['selection']='all existing complete non-stale provisional primary outcomes' if args.all_complete else 'two explicitly selected examples'
    (ROOT/'runtime/historical/epc-price-checks.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps({'checks':len(checks),'matches':sum(c['matches'] for c in checks),'errors':errors}))


if __name__=='__main__':main()
