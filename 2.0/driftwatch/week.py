"""Resumable five-session historical scan. Counting never sends Telegram photos."""
import csv
import hashlib
import json
import logging
import time
from collections import Counter, defaultdict
from dataclasses import asdict, fields
from datetime import datetime, timedelta, time as clock_time

from .charts import render_chart
from .detector import Candle, Signal, scan_sessions, DETECTOR_VERSION,detector_fingerprint
from .market import Angel, IST, discover, load_universe, now_ist, HistoricalRateLimit
from .audit import candle_quality

LOG = logging.getLogger(__name__)


def atomic_json(path, value):
    from .universe import save_json
    save_json(path, value)


def session_days(rows, anchor):
    # Dates come from actual traded reference candles, not weekday arithmetic.
    days = sorted({c.time.date() for c in rows if c.volume > 0 and
                   datetime.combine(c.time.date(), clock_time(15, 30), IST) + timedelta(seconds=10) <= anchor})
    if len(days) < 5:
        raise RuntimeError(f'Only {len(days)} completed reference sessions returned; need five. No scan started.')
    return days[-5:]


def daily_signals(rows, days, cfg, diagnostics=None):
    return scan_sessions(rows,days,cfg,diagnostics)


def packed(rows):
    return [[c.time.isoformat(), c.open, c.high, c.low, c.close, c.volume] for c in rows]


def unpacked(rows):
    return [Candle(datetime.fromisoformat(row[0]).astimezone(IST), *map(float, row[1:])) for row in rows]


def run_week(cfg, runtime, *, dry_run=True, limit=None, max_photos=10):
    from .locking import historical_lock
    with historical_lock(runtime):
        return _run_week(cfg, runtime, dry_run=dry_run, limit=limit, max_photos=max_photos)


def _run_week(cfg, runtime, *, dry_run=True, limit=None, max_photos=10):
    instruments = load_universe(cfg, runtime)
    if not instruments:
        raise ValueError('Universe is empty.')
    # A separate conservative schedule for the historical batch (no weekend exception).
    angel = Angel({**cfg, 'rest_spacing_seconds': max(2.1, cfg['rest_spacing_seconds'])})
    anchor = now_ist()
    reference = next((row for row in instruments.values() if row['symbol'] == 'RELIANCE-EQ'), None)
    if not reference:
        raise ValueError('Universe must contain RELIANCE-EQ to resolve the last five trading sessions.')
    def fetch(token, end, start, report=None):
        for attempt in range(4):
            try:
                return angel.candles(token, end, start=start)
            except HistoricalRateLimit:
                if attempt == 3:
                    raise
                delay = 60 * (2 ** attempt)
                if report is not None:
                    report['rate_limit_retries'] += 1
                    atomic_json(report_path, report)
                LOG.warning('Angel rate limit: backing off %ds, then retrying the SAME security (%d/3).', delay, attempt+1)
                time.sleep(delay)
    reference_rows = fetch(reference['token'], anchor, start=anchor-timedelta(days=21))
    days = session_days(reference_rows, anchor)
    # New fetches include prior sessions for first-day morning baseline warm-up.
    start = datetime.combine(days[0]-timedelta(days=7), clock_time(9, 15), IST)
    end = datetime.combine(days[-1], clock_time(15, 30, 10), IST)
    key = f'{days[0]}_{days[-1]}'
    folder = runtime/'week'/key
    cache = folder/'candles'
    cache.mkdir(parents=True, exist_ok=True)
    settings = {k: cfg[k] for k in cfg if k not in ('chart_url', 'headless', 'browser_channel')}
    fingerprint = hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()
    selected = list(instruments.values())[:limit] if limit else list(instruments.values())
    report = {'status': 'running', 'source': 'Angel One SmartAPI', 'days': list(map(str, days)),
              'dry_run': dry_run, 'settings_hash': fingerprint, 'settings': settings,
              'universe_size': len(instruments), 'selected': len(selected), 'processed': 0,
              'cache_hits': 0, 'rate_limit_retries': 0, 'failures': [], 'empty': [], 'signals': [],
              'counts_per_day': {str(day): 0 for day in days}, 'sample_charts': [],
              'candle_quality': [], 'detector_version': DETECTOR_VERSION,
              'detector_fingerprint':detector_fingerprint(),
              'selection_policy': 'retrospective best score per stock/day; live uses first passing latest endpoint',
              'baseline_policy': 'prior candles may come from previous sessions; no future candles',
              'first_rejections': {},
              'universe_tokens': sorted(instruments)}
    report_path = folder/('summary.json' if limit is None else f'summary-limit-{limit}.json')
    if not dry_run:
        if not report_path.exists():
            raise ValueError('Run --replay-week --dry-run to completion and review counts before sending.')
        previous = json.loads(report_path.read_text())
        if (previous.get('status') != 'completed' or not previous.get('dry_run')
                or previous.get('settings_hash') != fingerprint
                or previous.get('detector_version') != DETECTOR_VERSION
                or previous.get('detector_fingerprint') != detector_fingerprint()
                or previous.get('universe_tokens') != sorted(instruments)):
            raise ValueError('A completed dry-run with the same settings is required before sending.')
        return send_reviewed(previous, folder, cfg, max_photos)
    atomic_json(report_path, report)
    LOG.info('Historical dry-run: %d securities, sessions %s. No Telegram delivery.', len(selected), key)
    try:
        for instrument in selected:
            token = instrument['token']
            path = cache/f'{token}.json'
            try:
                if path.exists():
                    rows = unpacked(json.loads(path.read_text()))
                    report['cache_hits'] += 1
                else:
                    if token == reference['token']:
                        rows = [c for c in reference_rows if start <= c.time < end]
                    else:
                        rows = fetch(token, end, start=start, report=report)
                    atomic_json(path, packed(rows))
                if not rows:
                    report['empty'].append(instrument['symbol'])
                    LOG.warning('No candles returned for %s; recorded as missing coverage, not a successful scan.', instrument['symbol'])
                report['candle_quality'].append({'symbol': instrument['symbol'], **candle_quality(rows, days)})
                for signal in daily_signals(rows, days, cfg, report['first_rejections']):
                    record = {**asdict(signal), 'token': token, 'symbol': instrument['symbol']}
                    report['signals'].append(record)
                    report['counts_per_day'][str(signal.start.date())] += 1
                    LOG.info('BACKTEST %s %s %s %+.2f%%', instrument['symbol'], signal.start.date(),
                             signal.direction, signal.move_pct)
                    if cfg.get('chart_source') in ('angel', 'local_diagnostic') and len(report['sample_charts']) < 6:
                        image = folder/'charts'/f'{token}_{signal.end:%Y%m%d_%H%M}.png'
                        render_chart(rows, instrument, signal, image, label='BACKTEST')
                        report['sample_charts'].append(str(image))
            except KeyboardInterrupt:
                raise
            except HistoricalRateLimit:
                report['status'] = 'stopped_rate_limit'
                LOG.error('Persistent Angel throttling. Stopping without marking the remaining universe as scanned.')
                break
            except Exception as error:
                # Never stringify SDK/network exceptions which can include credentials.
                report['failures'].append({'symbol': instrument['symbol'], 'type': type(error).__name__})
                LOG.warning('Historical fetch/scan failed: %s (%s)', instrument['symbol'], type(error).__name__)
                time.sleep(2)
                if len(report['failures']) >= 10 and report['processed'] < 20:
                    raise RuntimeError('Too many early failures. Scan stopped; check broker access before resuming.')
            report['processed'] += 1
            if report['processed'] % 20 == 0 or report['processed'] == len(selected):
                atomic_json(report_path, report)
                LOG.info('Progress %d/%d | signals=%d | empty=%d | failures=%d | cache=%d',
                         report['processed'], len(selected), len(report['signals']), len(report['empty']),
                         len(report['failures']), report['cache_hits'])
        if report['status'] == 'running':
            report['status'] = 'completed' if not report['failures'] else 'completed_with_failures'
    except KeyboardInterrupt:
        report['status'] = 'interrupted'
        LOG.info('Stopped. Rerun the same command to reuse cached candles.')
    finally:
        atomic_json(report_path, report)
        with (folder/'signals.csv').open('w', newline='', encoding='utf-8') as target:
            columns = ['symbol','token']+[f.name for f in fields(Signal)]
            writer = csv.DictWriter(target, fieldnames=columns)
            writer.writeheader()
            writer.writerows(report['signals'])
    LOG.info('Historical report: %s | counts per day: %s', report_path, report['counts_per_day'])
    return report


def send_reviewed(report, folder, cfg, max_photos):
    sent_path = folder/'sent.json'
    sent = json.loads(sent_path.read_text()) if sent_path.exists() else {}
    browser = None
    if cfg.get('chart_source') == 'angel_browser':
        from .angel_chart import AngelChartBrowser
        browser = AngelChartBrowser(cfg, folder.parents[1]).open()
    try:
        return _send_reviewed(report, folder, cfg, max_photos, sent, sent_path, browser)
    finally:
        if browser:
            browser.close()


def _send_reviewed(report, folder, cfg, max_photos, sent, sent_path, browser):
    from .delivery import upload_photo
    from .detector import Signal
    total = 0
    for record in report['signals']:
        day_key = f"{record['token']}:{record['start'][:10]}"
        if day_key in sent:
            continue
        if total >= max_photos:
            break
        rows = unpacked(json.loads((folder/'candles'/f"{record['token']}.json").read_text()))
        signal = Signal(**{**{f.name:record[f.name] for f in fields(Signal) if f.name in record},
                           'start':datetime.fromisoformat(record['start']), 'end':datetime.fromisoformat(record['end'])})
        image = folder/'charts'/f"{record['token']}_{signal.end:%Y%m%d_%H%M}.png"
        if browser:
            instrument = {**record, 'chart_symbol': 'NSE:'+record['symbol'].rsplit('-', 1)[0]}
            image = browser.capture(instrument, signal)
        else:
            render_chart(rows, record, signal, image, label='BACKTEST')
        caption = (f"BACKTEST - not a live signal | {record['symbol']} | quiet {signal.direction} drift "
                   f"{signal.move_pct:+.2f}% | score {signal.score:.1f}/100 | {signal.window} candles\nFormed {signal.start:%a %d %b %Y, %H:%M}-{signal.end:%H:%M} IST\n"
                   f"Wick pressure: {signal.wick_pressure:+.2f} | Rejection-wick flags: {len(signal.wick_flags)} (soft)\n"
                   + ('Image: actual Angel One web chart CURRENT VIEW; it may include later candles. '
                      'Signal time above is historical.' if browser else
                      'Chart: locally rendered Angel 5-minute candles through the signal; no future candles.'))
        message = upload_photo(image, caption)
        sent[day_key] = message
        atomic_json(sent_path, sent)
        total += 1
        time.sleep(1)
    LOG.info('Sent %d reviewed BACKTEST photos (limit %d).', total, max_photos)
    return {'sent': total}
