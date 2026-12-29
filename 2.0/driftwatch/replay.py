"""Walk forward through CSV candles; exercise real capture/delivery without Angel."""
import csv
import json
from datetime import datetime
from math import isfinite
from pathlib import Path

from .detector import Candle, detect
from .delivery import send_photo
from .charts import render_chart
from .market import IST, in_session


def load_candles(path):
    rows = []
    with Path(path).open(newline='', encoding='utf-8-sig') as source:
        reader = csv.DictReader(source)
        if reader.fieldnames is None:
            raise ValueError('Replay CSV is empty.')
        fields = {name.strip().lower(): name for name in reader.fieldnames}
        time_key = next((fields[key] for key in ('timestamp', 'datetime', 'date', 'time') if key in fields), None)
        if time_key is None or not all(name in fields for name in ('open', 'high', 'low', 'close', 'volume')):
            raise ValueError('CSV needs timestamp, open, high, low, close, volume columns.')
        for number, record in enumerate(reader, 2):
            try:
                stamp = datetime.fromisoformat(record[time_key].strip())
                stamp = stamp.replace(tzinfo=IST) if stamp.tzinfo is None else stamp.astimezone(IST)
                values = [float(record[fields[name]]) for name in ('open', 'high', 'low', 'close', 'volume')]
                o, h, low, c, v = values
                if (not all(isfinite(x) for x in values) or min(o, h, low, c) <= 0 or v < 0
                        or h < max(o, c) or low > min(o, c)):
                    raise ValueError('invalid OHLCV')
                if not in_session(stamp) or stamp.minute % 5 or stamp.second or stamp.microsecond:
                    raise ValueError('timestamp must be a regular NSE five-minute candle open')
                if rows and stamp <= rows[-1].time:
                    raise ValueError('timestamps must be strictly increasing and unique')
                rows.append(Candle(stamp, *values))
            except (ValueError, TypeError, AttributeError, KeyError) as error:
                raise ValueError(f'Invalid CSV row {number}: {error}') from None
    return rows


def first_signal(rows, cfg):
    size = cfg['baseline'] + cfg['window_min']
    if len(rows) < size:
        raise ValueError(f'Replay requires at least {size} rows including the baseline; got {len(rows)}.')
    for end in range(size, len(rows) + 1):
        signal = detect(rows[max(0,end-cfg['baseline']-cfg['window_max']):end], cfg)
        if signal:
            return signal
    return None


def replay(path, cfg, runtime, symbol='NSE:RELIANCE', dry_run=False, capture_only=False):
    rows = load_candles(path)
    signal = first_signal(rows, cfg)
    report = {'mode': 'replay', 'source': str(Path(path).resolve()), 'rows': len(rows),
              'status': 'no_signal' if signal is None else 'detected', 'telegram_sent': False}
    report_path = runtime / f'replay-{Path(path).stem}.json'
    report_path.write_text(json.dumps(report, indent=2), encoding='utf-8')
    if signal is None:
        print('REPLAY: no qualifying drift. No browser opened; no Telegram message sent.')
        return report
    report.update(direction=signal.direction, start=signal.start.isoformat(), end=signal.end.isoformat(),
                  move_pct=signal.move_pct, r_squared=signal.r_squared, chart_symbol=symbol)
    report_path.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(f'REPLAY: quiet {signal.direction} drift detected ({signal.move_pct:+.2f}%).')
    broker_chart = cfg.get('chart_source') == 'angel_browser'
    tradingview_chart = cfg.get('chart_source') == 'tradingview'
    print('Image: current Angel web chart (not the CSV candles).' if broker_chart else
          'Image: current TradingView chart (not the CSV candles).' if tradingview_chart else
          'Diagnostic image: locally rendered CSV candles through detection time.')
    if dry_run:
        print('Dry run: no browser opened; no Telegram message sent.')
        return report
    # No production freshness/cooldown: historical fixtures must be repeatable.
    from dotenv import load_dotenv
    import os
    load_dotenv(Path(__file__).resolve().parents[1] / '.env')
    missing = [name for name in ('TELEGRAM_BOT_TOKEN', 'TELEGRAM_CHAT_ID')
               if not capture_only and not os.getenv(name, '').strip()]
    if missing:
        raise ValueError('Fill 2.0/.env: ' + ', '.join(missing) + '. Or use --dry-run for detection only.')
    instrument = {'token': 'replay', 'symbol': symbol, 'chart_symbol': symbol,
                  'signal_source': 'replay', 'chart_source': cfg['chart_source'] if tradingview_chart else 'csv'}
    browser = None
    try:
        if broker_chart:
            from .angel_chart import AngelChartBrowser
            browser = AngelChartBrowser(cfg, runtime).open()
            image = browser.capture(instrument, signal)
        elif tradingview_chart:
            from .delivery import ChartBrowser
            browser = ChartBrowser(cfg, runtime).open()
            image = browser.capture(instrument, signal)
        else:
            image = runtime/'screenshots'/f'replay_{signal.end:%Y%m%d_%H%M}_{signal.direction}.png'
            render_chart(rows, instrument, signal, image, label='REPLAY TEST')
        report['screenshot'] = str(image)
        if capture_only:
            report['status'] = 'captured'
        else:
            report['message_id'] = send_photo(image, instrument, signal, cfg)
            report.update(status='delivered', telegram_sent=True)
    finally:
        if browser:
            browser.close()
        report_path.write_text(json.dumps(report, indent=2), encoding='utf-8')
    if capture_only:
        print(f'REPLAY: chart captured at {image}. No Telegram message sent.')
    else:
        print(f"REPLAY: Telegram acknowledged test photo (message {report['message_id']}).")
    return report
