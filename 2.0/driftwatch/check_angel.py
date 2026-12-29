"""Read-only broker smoke test: login and real historical candles, no delivery."""
import csv
from math import isfinite

from .market import Angel, discover
from .sessions import session_coverage
from .universe import save_json


def check_angel(cfg, runtime, symbol):
    print('Checking Angel login (credentials and session tokens are never printed)...')
    angel = Angel(cfg)
    print('PASS: Angel login succeeded.')
    instruments = discover(cfg, runtime)
    matches = [row for row in instruments.values() if row['chart_symbol'] == symbol]
    if not matches:
        raise ValueError(f'{symbol} not found in the current configured NSE instrument universe.')
    if len(matches) > 1:
        raise ValueError(f'{symbol} has multiple series; choose an unambiguous symbol for this check.')
    instrument = matches[0]
    candles = angel.candles(instrument['token'])
    if not candles:
        raise RuntimeError('Login passed but no historical candles were returned. Check data access and the symbol.')
    for candle in candles:
        values = (candle.open, candle.high, candle.low, candle.close, candle.volume)
        if (not all(isfinite(v) for v in values) or min(values[:4]) <= 0 or candle.volume < 0
                or candle.high < max(candle.open, candle.close)
                or candle.low > min(candle.open, candle.close)):
            raise RuntimeError('Broker returned invalid OHLCV; history check failed.')
    folder = runtime / 'angel-history'
    folder.mkdir(exist_ok=True)
    path = folder / f"{instrument['symbol']}_5m.csv"
    with path.open('w', newline='', encoding='utf-8') as target:
        writer = csv.writer(target)
        writer.writerow(['timestamp', 'open', 'high', 'low', 'close', 'volume'])
        for candle in candles:
            writer.writerow([candle.time.isoformat(), candle.open, candle.high, candle.low,
                             candle.close, candle.volume])
    print(f"PASS: downloaded {len(candles)} actual Angel FIVE_MINUTE closed candles for {instrument['symbol']}.")
    print(f'First candle: {candles[0].time.isoformat()} | Last candle: {candles[-1].time.isoformat()}')
    print('Latest 5 candles (timestamp is candle OPEN time, IST):')
    for candle in candles[-5:]:
        print(f'{candle.time.isoformat()} O={candle.open:g} H={candle.high:g} '
              f'L={candle.low:g} C={candle.close:g} V={candle.volume:g}')
    print(f'Saved real historical data: {path}')
    coverage = session_coverage(candles, sorted({c.time.date() for c in candles}))
    quality_path = folder / f"{instrument['symbol']}_sessions.json"
    save_json(quality_path, coverage)
    print('Candle grid: 09:15, 09:20, ... 15:25 IST; final candle closes at 15:30.')
    for session in coverage:
        print(f"{session['day']}: {session['rows']}/75 bars; missing {session['missing_count']}; "
              f"zero-volume {session['zero_volume_count']}. Missing bars are never manufactured.")
    print(f'Session coverage details: {quality_path}')
    print('No stream, TradingView, Telegram or trading orders were started.')
    return path
