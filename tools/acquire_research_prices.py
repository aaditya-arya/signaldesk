"""Bounded fresh broker acquisition. No fallback to cached prices or trading APIs."""
import argparse
import json
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from server import research_store as store
from server.smartapi import SmartAPI, resolve, load_env, MASTER, read_json

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--base', default='https://apiconnect-v2.angelone.in', choices=['https://apiconnect.angelone.in', 'https://apiconnect-v2.angelone.in'])
    parser.add_argument('--db', type=Path, default=ROOT/'runtime/historical/epc.sqlite3')
    parser.add_argument('--start', default='2021-12-09')
    parser.add_argument('--end', default='2026-12-08')
    parser.add_argument('--pace', type=float, default=6)
    parser.add_argument('--symbols', nargs='+')
    parser.add_argument('--resume', action='store_true', help='Preserve previous acquired series and explicitly append new requests')
    args = parser.parse_args()
    if args.pace < 3:
        parser.error('Research acquisition uses at least three seconds between requests')
    load_env(ROOT/'.env')
    store.initialize(args.db)
    out = ROOT/'runtime/historical/epc-prices.json'
    report = json.loads(out.read_text()) if args.resume and out.exists() else {'fresh_acquisition': True, 'cache_fallback': False, 'attempts': [], 'series': {}, 'errors': []}
    records = report['attempts']
    def save():
        out.write_text(json.dumps(report, indent=2), encoding='utf-8')
    def observe(record):
        records.append(record)
        save()
    try:
        # Explicit master reuse is allowed; historical price requests always go to the provider.
        master = json.loads((ROOT/'runtime/angel-instrument-master.json').read_text()) if args.resume else read_json(MASTER)
        report['instrument_master_reused_explicitly'] = args.resume
        master_sha = store.artifact(args.db, MASTER, store.encode(master).encode(), 'application/json')
        report['instrument_master_sha256'] = master_sha
        api = SmartAPI(base=args.base, observer=observe)
    except RuntimeError as error:
        report['errors'].append({'stage':'master_or_auth','error':str(error)})
        save()
        return
    universe = json.loads((ROOT/'research/universe.json').read_text())['companies']
    instruments = [(r['symbol'], 'NSE') for r in universe] + [('Nifty 50','NSE'),('Nifty Infra','NSE')]
    if args.symbols:
        available = dict(instruments)
        instruments = [(s,available[s]) for s in args.symbols if s in available]
    ist = ZoneInfo('Asia/Kolkata')
    for symbol, exchange in instruments:
        try:
            identity = resolve(master, exchange, symbol)
            time.sleep(args.pace)
            rows = api.candles(exchange, identity['token'], 'ONE_DAY', datetime.fromisoformat(args.start).replace(tzinfo=ist), datetime.fromisoformat(args.end+'T23:59:00').replace(tzinfo=ist))
            batch = store.fingerprint({'identity':identity,'rows':rows,'acquired_at':records[-1]['at']})
            payload = {'identity':identity,'rows':rows,'diagnostic':records[-1], 'fresh_acquisition':True,'adjustment':'unknown'}
            source_id = 'fresh-prices-'+symbol+'-'+batch[:16]
            sha = store.source(args.db,source_id,'fresh_market',args.base+'/rest/secure/angelbroking/historical/v1/getCandleData',store.encode(payload).encode(),{'symbol':symbol,'batch':batch,'fresh':True},'application/json')
            with store.connect(args.db) as db:
                for row in rows:
                    day = datetime.fromisoformat(row[0]).astimezone(ist).date().isoformat()
                    bar = dict(zip(['timestamp','open','high','low','close','volume'],row))
                    if not all(isinstance(bar[k],(int,float)) and bar[k]>0 for k in ('open','high','low','close')):
                        raise ValueError('Nonpositive or invalid price')
                    normalized={'symbol':symbol,'day':day,'bar':bar,'source_id':source_id,'source_sha256':sha,'adjustment':'unknown'}
                    db.execute('INSERT INTO research_prices VALUES(?,?,?,?)',(batch,symbol,day,store.encode(normalized)))
            report['series'][symbol] = {'rows':len(rows),'first':rows[0][0] if rows else None,'last':rows[-1][0] if rows else None,'batch':batch,'source_id':source_id,'source_sha256':sha,'identity':identity}
            print(symbol, len(rows), flush=True)
        except (RuntimeError,ValueError) as error:
            report['errors'].append({'symbol':symbol,'error':str(error)})
            print(symbol, type(error).__name__, flush=True)
            # Stop on rate denial; do not hammer or rotate hosts to evade throttling.
            if '403' in str(error) or 'rate' in str(error).lower():
                break
        save()
    report['completed_at'] = store.stamp()
    save()


if __name__ == '__main__':
    main()
