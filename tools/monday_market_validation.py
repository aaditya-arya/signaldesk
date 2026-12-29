"""One-day read-only market-open diagnostic; never sends alerts or orders.

The systemd timer fires four times on 28 Dec 2026. This tool records sanitized
provider results and the ordinary workers' persisted observations separately.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import urlopen
from zoneinfo import ZoneInfo

from server.config import load_environment
from server import commodity_market, commodity
from server.smartapi import SmartAPI

ROOT = Path(__file__).resolve().parents[1]
IST = ZoneInfo('Asia/Kolkata')
DAY = '2026-12-28'
PHASES = {'0845': (8, 45), '0905': (9, 5), '0920': (9, 20), '1000': (10, 0)}
OUT = ROOT/'runtime/validation-2026-12-28'


def _query(path: Path, sql: str, params=()):
    try:
        with sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True, timeout=3) as db:
            return db.execute(sql, params).fetchall()
    except (sqlite3.Error, OSError):
        return []


def _endpoint(path: str):
    try:
        with urlopen('http://127.0.0.1:3000'+path, timeout=5) as response:
            return json.load(response)
    except (OSError, ValueError):
        return {'status': 'unavailable'}


def _error(exc: Exception):
    detail = getattr(exc, 'detail', None)
    status = detail.get('http_status') if isinstance(detail, dict) else None
    category = (getattr(exc, 'failure_category', None) or
                ('rate_limited' if status == 429 else
                 'authentication_failed' if status == 401 else
                 'provider_error' if status else type(exc).__name__))
    return {'status': 'failed', 'category': category, 'http_status': status}


def _broker(phase: str, now: datetime):
    load_environment(ROOT/'.env')
    observations = []
    try:
        client = SmartAPI(base='https://apiconnect-v2.angelone.in', observer=lambda row: observations.append({
            'stage': row.get('stage'), 'http_status': row.get('http_status'),
            'provider_status': row.get('provider_status'), 'errorcode': row.get('errorcode')}))
    except Exception as exc:
        return {'authentication': _error(exc), 'requests': observations}
    result = {'authentication': {'status': 'authenticated_session'}, 'requests': observations}
    if phase == '0845':
        return result
    master_path = ROOT/'runtime/angel-instrument-master.json'
    result['master_age_hours'] = round((now.timestamp()-master_path.stat().st_mtime)/3600, 2) if master_path.is_file() else None
    try:
        master = json.loads(master_path.read_text(encoding='utf-8'))
        if not isinstance(master,list) or not master:
            raise ValueError('Instrument master unavailable or invalid')
    except Exception as exc:
        result['instruments'] = _error(exc)
        return result
    if phase == '0905':
        selected = {}
        for asset in ('natural_gas','crude_oil','gold','silver'):
            try:
                selected[asset] = commodity_market.contract_at(master, asset, now)
            except ValueError:
                selected[asset] = None
        result['contracts'] = {a: {k:c.get(k) for k in ('symbol','token','expiry')} if c else None
                               for a,c in selected.items()}
        tokens = [str(c['token']) for c in selected.values() if c]
        if tokens:
            try:
                rows = client.quotes({'MCX': tokens}).get('fetched', [])
                allowed = {(c['symbol'], str(c['token'])) for c in selected.values() if c}
                result['quotes'] = [{'symbol':r.get('tradingSymbol'), 'token':str(r.get('symbolToken')),
                                     'feed_time':r.get('exchFeedTime'), 'ltp':r.get('ltp'),
                                     'exact_contract': (r.get('tradingSymbol'),str(r.get('symbolToken'))) in allowed}
                                    for r in rows[:4]]
                first = next((c for c in selected.values() if c), None)
                if first:
                    result['diagnostic_candles'] = _candles(client, 'MCX', first['token'], now)
            except Exception as exc:
                result['quotes'] = _error(exc)
        return result
    if phase == '0920':
        market = ROOT/'runtime/market.sqlite3'
        selected = {}
        for exchange in ('NSE','BSE'):
            rows = _query(market, "SELECT ticker,token FROM securities WHERE exchange=? AND status='current' AND token IS NOT NULL AND token!='' ORDER BY ticker LIMIT 2", (exchange,))
            selected[exchange] = rows
        result['sample_identity_counts'] = {exchange:len(rows) for exchange,rows in selected.items()}
        tokens = {exchange:[str(token) for _,token in rows] for exchange,rows in selected.items() if rows}
        if tokens:
            try:
                response = client.quotes(tokens).get('fetched', [])
                result['quotes'] = [{'exchange':r.get('exchange'), 'symbol':r.get('tradingSymbol'),
                                     'token':str(r.get('symbolToken')), 'feed_time':r.get('exchFeedTime')}
                                    for r in response[:4]]
                for exchange in ('NSE','BSE'):
                    if selected[exchange]:
                        result[exchange.lower()+'_diagnostic_candles'] = _candles(client, exchange,
                            selected[exchange][0][1], now)
            except Exception as exc:
                result['quotes'] = _error(exc)
        return result
    return result


def _candles(client: SmartAPI, exchange: str, token: str, now: datetime):
    start = now.astimezone(IST).replace(hour=9,minute=0,second=0,microsecond=0)
    try:
        rows = client.candles(exchange, str(token), 'ONE_MINUTE', start, now)
        return {'status': 'received' if rows else 'empty', 'count':len(rows),
                'first_bar_time':rows[0][0] if rows else None,
                'last_bar_time':rows[-1][0] if rows else None}
    except Exception as exc:
        return _error(exc)


def _persisted(now: datetime):
    commodity_db = ROOT/'runtime/commodity.sqlite3'
    market_db = ROOT/'runtime/market.sqlite3'
    research_db = ROOT/'runtime/historical/epc.sqlite3'
    quotes = _query(commodity_db, "SELECT acquired_at,payload FROM commodity_context_versions WHERE series='mcx_benchmarks' ORDER BY acquired_at DESC LIMIT 1")
    latest = json.loads(quotes[0][1]) if quotes else {}
    mcx = {asset: {'symbol':row.get('symbol'), 'expiry':row.get('expiry'),
                   'feed_time':row.get('feed_time'), 'acquired_at':row.get('acquired_at')}
           for asset,row in (latest.get('quotes') or {}).items()}
    equity = _query(market_db, 'SELECT MAX(acquired_at),COUNT(*) FROM market_quotes')
    candles = _query(research_db, 'SELECT MAX(timestamp),COUNT(*) FROM research_intraday_prices')
    return {'mcx_quote_batch_at':latest.get('acquired_at'), 'mcx':mcx,
            'equity_quote_latest':equity[0] if equity else None,
            'research_intraday_candle_latest':candles[0] if candles else None}


def run(now=None):
    now = now or datetime.now(timezone.utc)
    local = now.astimezone(IST)
    if local.date().isoformat() != DAY:
        raise RuntimeError('One-time diagnostic is restricted to 28 Dec 2026 IST')
    phase = max((name for name,(h,m) in PHASES.items() if (local.hour,local.minute)>=(h,m)), default=None)
    if not phase:
        raise RuntimeError('Before first scheduled diagnostic')
    target = local.replace(hour=PHASES[phase][0],minute=PHASES[phase][1],second=0,microsecond=0)
    if local-target > timedelta(minutes=12):
        raise RuntimeError('Scheduled diagnostic window missed; no late broker request')
    OUT.mkdir(parents=True,exist_ok=True)
    health = _endpoint('/api/health')
    system = _endpoint('/api/system/status')
    live = _endpoint('/api/live/status?compact=1')
    observation = {'phase':phase,'at':now.isoformat(),
                   'health':{'status':health.get('status'),'mode':health.get('mode'),
                             'workers':health.get('workers')},
                   'version':system.get('version'),
                   'controls': {'intent':(live.get('operation') or {}).get('intent',{}).get('mode'),
                                'mode':live.get('operating_focus')},
                   'persisted':_persisted(now),
                   'broker':_broker(phase,now) if phase != '1000' else {'status':'not_requested_at_final_check'},
                   'storage':{'disk':(live.get('storage_housekeeping') or {}).get('disk_free_bytes'),
                              'database_bytes':(live.get('storage_housekeeping') or {}).get('database_bytes')},
                   'model_capacity':{name:{'reserved_today':row.get('local_reserved_requests_today'),
                                           'failures_today':row.get('local_failed_requests_today'),
                                           'reasons':row.get('reasons')}
                                     for name,row in (live.get('model_availability') or {}).items()},
                   'learning':live.get('compact_memory')}
    (OUT/f'{phase}.json').write_text(json.dumps(observation,indent=2,sort_keys=True)+'\n',encoding='utf-8')
    if phase == '1000':
        phases={name:json.loads((OUT/f'{name}.json').read_text(encoding='utf-8'))
                for name in PHASES if (OUT/f'{name}.json').is_file()}
        report={'date_ist':DAY,'captured_phases':list(phases),
                'missing_phases':[name for name in PHASES if name not in phases],
                'observations':phases,
                'limits':['Provider quotes and diagnostic candles do not prove ordinary worker persistence.',
                          'A worker heartbeat or HTTP 200 is not a fresh market observation.',
                          'No orders or test alerts were sent by this diagnostic.']}
        (OUT/'CONSOLIDATED.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n',encoding='utf-8')
    return {'phase':phase,'report':str(OUT/f'{phase}.json'),'status':'recorded'}


if __name__ == '__main__':
    print(json.dumps(run(),sort_keys=True))
