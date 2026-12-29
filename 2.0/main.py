"""Market-wide quiet-drift notifications. Run `python main.py --help`."""
import argparse
import json
import logging
import os
import queue
import threading
import time
from pathlib import Path
from types import SimpleNamespace

from driftwatch.detector import detect, DETECTOR_VERSION
from driftwatch.market import Angel, CandleBook, Streams, discover, load_universe, in_session, now_ist, HistoricalRateLimit
from driftwatch.delivery import AlertState, ChartBrowser, send_and_record, upload_photo, upload_text, photo_caption

ROOT = Path(__file__).resolve().parent
LOG = logging.getLogger('driftwatch')


def load_config():
    cfg = json.loads((ROOT / 'config.json').read_text())
    from math import isfinite
    if any(isinstance(v,(int,float)) and not isfinite(v) for v in cfg.values()):
        raise ValueError('Configuration numbers must be finite.')
    if any(not isinstance(cfg[k],int) for k in ('window_min','window_max','baseline','max_outliers','max_missing_bars','max_adjacent_outlier_pairs')):
        raise ValueError('Window, baseline, outlier and missing-bar counts must be integers.')
    if not 15 <= cfg['window_min'] <= cfg['window_max'] <= 30 or not 5 <= cfg['baseline'] <= 75:
        raise ValueError('Window range must be within 15–30; baseline must be 5–75.')
    if cfg['detector_version'] != DETECTOR_VERSION or not 0 < cfg['min_score'] <= 100:
        raise ValueError('Invalid detector version or score threshold.')
    if not .5 <= cfg['colour_target'] <= 1 or not 0 < cfg['min_drift_rate_pct'] <= cfg['max_drift_rate_pct']:
        raise ValueError('Invalid colour target or drift rates.')
    if set(cfg['score_weights']) != {'colour','slope','smallness','volume','gentleness'} or abs(sum(cfg['score_weights'].values())-100) > 1e-8:
        raise ValueError('The five score weights must sum to 100.')
    if any(not isfinite(v) or v < 0 for v in cfg['score_weights'].values()):
        raise ValueError('Score weights cannot be negative.')
    if any(cfg[k]<0 for k in ('outlier_penalty','missing_bar_penalty','gentle_penalty','doji_body_pct')):
        raise ValueError('Penalties and doji tolerance cannot be negative.')
    if cfg['max_missing_bars'] not in (0,1) or cfg['max_outliers'] not in (1,2,3):
        raise ValueError('Allow at most one missing bar and one to three isolated body/range outliers.')
    if cfg['max_adjacent_outlier_pairs'] not in (0,1):
        raise ValueError('Allow at most one adjacent pair of body/range exceptions.')
    if not isinstance(cfg['max_volume_outliers'],int) or cfg['max_volume_outliers'] < 0:
        raise ValueError('Volume exception allowance must be a nonnegative integer.')
    if not 0 < cfg['rejection_wick_fraction'] < 1 or cfg['drift_rate_decay_multiple'] <= 1:
        raise ValueError('Invalid rejection-wick fraction or drift-rate decay multiple.')
    if not 0 <= cfg['volume_trend_min_r2'] <= 1:
        raise ValueError('Volume trend R2 must be within 0–1.')
    if any(cfg[k] < 0 for k in ('wick_pressure_weight','rejection_wick_penalty',
                               'max_rejection_wick_penalty','volume_outlier_penalty','volume_trend_bonus')):
        raise ValueError('Wick/volume scores and penalties cannot be negative.')
    if cfg['rest_spacing_seconds'] < 0.35:
        raise ValueError('REST spacing must be >= 0.35 seconds.')
    for name in ('max_body_pattern_multiple', 'max_range_pattern_multiple',
                 'max_body_baseline_multiple','max_range_baseline_multiple',
                 'max_volume_baseline_multiple', 'max_mean_volume_baseline_multiple',
                 'cooldown_minutes', 'max_alert_age_seconds', 'overflow_poll_minutes',
                 'tick_size','body_floor_ticks','range_floor_ticks','body_floor_pct','range_floor_pct',
                 'body_atr_floor','range_atr_floor','explosion_multiple','net_closes_target_per_24',
                 'volume_trend_max_growth'):
        if cfg[name] <= 0:
            raise ValueError(f'{name} must be positive.')
    if not 0 < cfg['hard_max_step_share'] <= 1:
        raise ValueError('Invalid single-step safety threshold.')
    if cfg.get('min_market_cap_crore', 0) < 0:
        raise ValueError('Market-cap floor cannot be negative.')
    if cfg.get('chart_source') not in ('angel_browser', 'tradingview', 'angel', 'local_diagnostic'):
        raise ValueError('Unknown chart_source; use angel_browser for actual Angel screenshots.')
    return cfg


def fresh(signal, cfg):
    age = (now_ist() - signal.end).total_seconds()
    return signal.end.date() == now_ist().date() and 0 <= age <= cfg['max_alert_age_seconds']


def run(cfg, instruments, runtime, dry_run, *, seed_rows=None, on_candidate=None,
        on_confirmed=None, on_delivered=None):
    detect_signal=detect
    if cfg.get('detector_profile')=='developing':
        from driftwatch.developing import detect as early_detect
        detect_signal=globals().get('developing_detect') or early_detect
    angel = Angel(cfg)
    book = CandleBook(cfg['window_max'] + cfg['baseline'] + 10)
    for token,rows in (seed_rows or {}).items():
        book.seed(token,rows)
    stop = threading.Event()
    streamed = {k: v for k, v in instruments.items() if v['coverage'] == 'stream'}
    overflow = {k: v for k, v in instruments.items() if v['coverage'] == 'historical_poll'}
    streams = Streams(angel, streamed, book, stop)
    jobs = queue.Queue(maxsize=1000)
    photos = queue.Queue(maxsize=20)
    pending = set()
    pending_lock = threading.Lock()
    screen_cache = {}
    state = AlertState(Path(cfg.get('alert_state_path', runtime / 'alerts.json')), cfg['cooldown_minutes'])
    fast_outbox = None
    if cfg.get('fast_text_alerts') and not dry_run:
        from driftwatch.fast_alerts import FastOutbox
        fast_outbox = FastOutbox(runtime/'fast-text.sqlite3')

    def photo_worker():
        browser = None
        try:
            while not stop.is_set():
                try: instrument, signal = photos.get(timeout=1)
                except queue.Empty: continue
                try:
                    if not fresh(signal,cfg): continue
                    browser = browser or ChartBrowser(cfg,runtime).open()
                    path = browser.capture(instrument,signal)
                    if not fresh(signal,cfg): continue
                    message_id = upload_photo(path,photo_caption(instrument,signal,cfg))
                    if on_delivered is not None: on_delivered(instrument['token'],signal,message_id)
                except Exception as error:
                    LOG.warning('Follow-up chart failed (%s); confirmed text alert was already sent.',type(error).__name__)
                    if browser:
                        try: browser.close()
                        except Exception: pass
                    browser=None
                finally: photos.task_done()
        finally:
            if browser: browser.close()

    def offer(token, rows):
        signature=tuple(rows)
        cached=screen_cache.get(token)
        if cached is not None and cached[0]==signature:
            signal=cached[1]
        else:
            signal=detect_signal(rows,cfg)
            screen_cache[token]=(signature,signal)
        if not signal or not fresh(signal, cfg) or not state.eligible(token, signal):
            return
        if on_candidate is not None:
            on_candidate(token,signal,rows)
        with pending_lock:
            if token in pending:
                return
            pending.add(token)
        try:
            jobs.put_nowait((token, signal.end))
        except queue.Full:
            with pending_lock:
                pending.discard(token)
            LOG.warning('Alert queue full; candidate skipped. Consider additional chart workers.')

    def warm_up():
        failures = 0
        for i, token in enumerate(instruments, 1):
            if stop.is_set():
                break
            try:
                # Confirmation has priority over background history warm-up.
                while not stop.is_set():
                    with pending_lock: busy=bool(pending)
                    if not busy: break
                    stop.wait(.2)
                if stop.is_set(): break
                rows = None
                for attempt in range(4):
                    try:
                        rows = angel.candles(token)
                        break
                    except HistoricalRateLimit:
                        if attempt == 3:
                            LOG.warning('Historical warm-up paused after repeated rate limits. Streaming remains active.')
                            return
                        delay=60*(2**attempt)
                        LOG.warning('Historical rate limit: wait %ds, retry SAME security %s.',delay,instruments[token]['symbol'])
                        if stop.wait(delay):
                            return
                if not rows:
                    failures += 1
                    LOG.warning('No warm-up candles for %s; not treated as usable history.', instruments[token]['symbol'])
                    continue
                book.seed(token, rows)
                offer(token, rows)
            except Exception:
                failures += 1
                LOG.warning('Historical warm-up failed: %s; live bars can still warm it.',
                            instruments[token]['symbol'])
            if i % 100 == 0 or i == len(instruments):
                LOG.info('Historical warm-up: %d/%d, failures=%d', i, len(instruments), failures)
        LOG.info('Warm-up completed. Streaming continues.')
        # More than 3000 securities cannot all be streamed on one client code.
        # Overflow remains covered by slower authoritative historical scans.
        interval = max(cfg['overflow_poll_minutes'] * 60, len(overflow) * 1.2)
        while overflow and not stop.wait(interval):
            started = time.monotonic()
            if not in_session(now_ist()):
                continue
            successes = 0
            for token in overflow:
                if stop.is_set():
                    return
                try:
                    rows = angel.candles(token)
                    book.seed(token, rows)
                    offer(token, rows)
                    successes += 1
                except Exception:
                    LOG.warning('Overflow history unavailable: %s', instruments[token]['symbol'])
            LOG.info('Overflow scan: %d/%d fetched in %.0fs. Polling is slower than streaming.',
                     successes, len(overflow), time.monotonic() - started)

    def deliver():
        browser = None
        try:
            while not stop.is_set():
                try:
                    token, candidate_end = jobs.get(timeout=1)
                except queue.Empty:
                    continue
                try:
                    if (now_ist() - candidate_end).total_seconds() > cfg['max_alert_age_seconds']:
                        continue
                    # Quote samples can miss intra-bar extremes. Confirm actual broker OHLCV.
                    rows = angel.candles(token)
                    book.seed(token, rows)
                    signal = detect_signal(rows, cfg)
                    if not signal or not fresh(signal, cfg) or not state.eligible(token, signal):
                        continue
                    instrument = {**instruments[token],'signal_stage':cfg.get('detector_profile','confirmed')}
                    LOG.info('Confirmed %s quiet %s drift (%+.2f%%)', instrument['symbol'],
                             signal.direction, signal.move_pct)
                    if on_confirmed is not None:
                        on_confirmed(token, signal, rows)
                    if dry_run:
                        state.mark(token, signal)
                        continue
                    if fast_outbox is not None:
                        message_id=fast_outbox.send(instrument,signal,upload_text)
                        if message_id is None: continue
                        state.mark(token,signal)
                        LOG.info('Confirmed text delivered %s (message %s); chart queued separately.',instrument['symbol'],message_id)
                        try: photos.put_nowait((dict(instrument),signal))
                        except queue.Full: LOG.warning('Follow-up image queue full; text alert was delivered.')
                        continue
                    if cfg.get('chart_source') in ('angel', 'local_diagnostic'):
                        from driftwatch.charts import render_chart
                        path = runtime/'screenshots'/f'{token}_{signal.end:%Y%m%d_%H%M}.png'
                        render_chart(rows, instrument, signal, path)
                        instrument['chart_source'] = 'angel'
                    else:
                        if browser is None:
                            if cfg.get('chart_source') == 'angel_browser':
                                from driftwatch.angel_chart import AngelChartBrowser
                                browser = AngelChartBrowser(cfg, runtime).open()
                            else:
                                browser = ChartBrowser(cfg, runtime).open()
                        path = browser.capture(instrument, signal)
                    if not fresh(signal, cfg):
                        LOG.warning('Chart capture too late; stale alert skipped.')
                        continue
                    message_id = send_and_record(path, instrument, signal, cfg, state)
                    LOG.info('Delivered %s (message %s)', instrument['symbol'], message_id)
                    if on_delivered is not None:
                        on_delivered(token, signal, message_id)
                except Exception as exc:
                    # Browser errors may expose profile paths, SDK errors may contain credentials.
                    LOG.warning('Candidate failed for %s (%s). Will reconsider while fresh.',
                                instruments[token]['symbol'], type(exc).__name__)
                    if browser:
                        try:
                            browser.close()
                        except Exception:
                            pass
                        browser = None
                    stop.wait(5)
                finally:
                    with pending_lock:
                        pending.discard(token)
                    jobs.task_done()
        finally:
            if browser:
                browser.close()

    # Dry-run has its own state so it never suppresses future real Telegram alerts.
    if dry_run:
        state = AlertState(runtime / 'dry-run-alerts.json', cfg['cooldown_minutes'])
    worker = threading.Thread(target=deliver, daemon=True)
    image_worker = threading.Thread(target=photo_worker,daemon=True) if fast_outbox is not None else None
    warm = threading.Thread(target=warm_up, daemon=True)
    streams.start()
    worker.start()
    if image_worker: image_worker.start()
    warm.start()
    LOG.info('Watching %d NSE securities: %d streaming on %d connections; %d historical overflow. '
             'Market-cap floor %.0f crore (dated source).', len(instruments), len(streamed), len(streams.threads), len(overflow), cfg['min_market_cap_crore'])
    if overflow:
        LOG.warning('Overflow is checked every >= %.0f minutes plus scan time after warm-up; '
                    'it cannot provide streaming-speed coverage on this account.',
                    max(cfg['overflow_poll_minutes'], len(overflow) * 1.2 / 60))
    last_health = 0
    session_date = now_ist().date()
    try:
        while not stop.wait(2):
            now = now_ist()
            if now.date() != session_date or now.hour >= 16:
                LOG.info('Session finished. Restart next trading day for fresh authentication/universe.')
                break
            # Ticks are session-filtered. Continue flushing completed bars after
            # 15:30 so the final 15:25 candle gets its normal closing buffer.
            if now.weekday() < 5:
                for token, rows in book.completed(now).items():
                    offer(token, rows)
            if time.monotonic() - last_health >= 60:
                LOG.info('Health: %d/%d stream tokens have produced quotes; overflow=%d; '
                         'pending images=%d; warmed=%d', len(streams.seen), len(streamed),
                         len(overflow), jobs.qsize(), len(book.history))
                last_health = time.monotonic()
    except KeyboardInterrupt:
        LOG.info('Stopping scanner.')
    finally:
        stop.set()
        streams.close()
        worker.join(timeout=55)
        if image_worker: image_worker.join(timeout=55)
        warm.join(timeout=30)


def main():
    parser = argparse.ArgumentParser(description='NSE market-wide 5-minute quiet-drift photo alerts.')
    parser.add_argument('--profile',choices=['developing','confirmed'],default='developing',help='Live mode: early developing watch by default, or legacy confirmed drift')
    parser.add_argument('--universe-only', action='store_true', help='Download security list without login or messaging.')
    parser.add_argument('--audit-cache', action='store_true', help='Explain detector rejections from cached candles. No API or Telegram.')
    parser.add_argument('--rescore-cache', action='store_true', help='Compare scored and strict detectors on cached history; build an unlabelled visual review set. No API or Telegram.')
    parser.add_argument('--evaluate-labels', type=Path, metavar='JSON', help='Evaluate threshold candidates against exported human labels; no API or Telegram.')
    parser.add_argument('--verify-angel-charts', action='store_true', help='Send at most three labelled actual Angel chart verification photos; no drift claim.')
    parser.add_argument('--test-cycle', nargs='?', const='NSE:AEROFLEX', metavar='NSE:TICKER',
                        help='One real cached Angel signal -> actual Angel screenshot -> labelled Telegram test photo.')
    parser.add_argument('--temporary-chart', action='store_true',
                        help='With --test-cycle only: explicitly use a labelled local chart while Angel browser setup is pending.')
    parser.add_argument('--dry-run', action='store_true', help='Use live Angel data, log signals, no browser or Telegram.')
    parser.add_argument('--setup-chart', action='store_true', help='Open dedicated browser for chart/login setup; no messages.')
    parser.add_argument('--preview-chart', metavar='NSE:TICKER', help='Save a real chart screenshot without Angel login or Telegram.')
    parser.add_argument('--headless', action='store_true', help='Hide the chart browser (use setup first).')
    parser.add_argument('--replay', metavar='CSV', type=Path, help='Replay CSV candles; send one REPLAY TEST photo on the first match. No Angel login.')
    parser.add_argument('--symbol', default='NSE:RELIANCE', help='Broker chart ticker for replay (default NSE:RELIANCE).')
    parser.add_argument('--capture-only', action='store_true', help='With --replay: detect and screenshot, without Telegram credentials or sending.')
    parser.add_argument('--test-telegram', metavar='IMAGE', type=Path, help='Send one explicitly labelled Telegram test photo; no Angel login.')
    parser.add_argument('--check-angel', nargs='?', const='NSE:RELIANCE', metavar='NSE:TICKER',
                        help='Test Angel login and export the past 7 calendar days of real 5-minute candles; no Telegram.')
    parser.add_argument('--replay-week', action='store_true', help='Scan last five completed Angel trading sessions; use --dry-run first.')
    parser.add_argument('--limit', type=int, help='With --replay-week: smoke-test the first N universe entries, keeping a separate report.')
    parser.add_argument('--send-backtest', action='store_true', help='With --replay-week: send only after a completed dry-run with matching settings.')
    parser.add_argument('--max-photos', type=int, default=10, help='Maximum reviewed historical photos per send run (1-25; default 10).')
    args = parser.parse_args()
    if sum(bool(value) for value in (args.preview_chart, args.setup_chart, args.universe_only,
                                     args.replay, args.test_telegram, args.check_angel, args.replay_week,
                                     args.audit_cache, args.verify_angel_charts, args.test_cycle,
                                     args.rescore_cache,args.evaluate_labels)) > 1:
        parser.error('Choose one mode: preview-chart, setup-chart, universe-only, replay, test-telegram, or check-angel.')
    if args.dry_run and (args.preview_chart or args.setup_chart or args.universe_only or args.test_telegram or args.check_angel or args.test_cycle):
        parser.error('--dry-run is supported for live scanning and replay only.')
    if args.capture_only and (not args.replay or args.dry_run):
        parser.error('--capture-only requires --replay and cannot be combined with --dry-run.')
    if args.temporary_chart and not args.test_cycle:
        parser.error('--temporary-chart requires --test-cycle; it never changes production image settings.')
    if args.limit is not None and not (args.replay_week or args.rescore_cache):
        parser.error('--limit requires --replay-week or --rescore-cache.')
    if args.send_backtest and not args.replay_week:
        parser.error('--send-backtest requires --replay-week.')
    if args.limit is not None and args.limit < 1:
        parser.error('--limit must be positive.')
    if not 1 <= args.max_photos <= 25:
        parser.error('--max-photos must be 1-25.')
    if args.replay_week and args.dry_run == args.send_backtest:
        parser.error('Use --replay-week --dry-run first, or --replay-week --send-backtest after reviewing counts.')
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    cfg = load_config()
    if args.headless:
        cfg['headless'] = True
    runtime = ROOT / 'runtime'
    runtime.mkdir(exist_ok=True)
    if args.rescore_cache:
        from driftwatch.backtest import rescore_cache
        rescore_cache(cfg,runtime,args.limit)
        return
    if args.evaluate_labels:
        from driftwatch.review import evaluate_labels
        evaluate_labels(args.evaluate_labels,runtime)
        return
    if args.test_cycle:
        import re
        if not re.fullmatch(r'NSE:[A-Z0-9_&.-]+', args.test_cycle):
            raise ValueError('Use --test-cycle NSE:TICKER.')
        from driftwatch.cycle import run_cycle
        run_cycle(cfg, runtime, args.test_cycle, temporary_chart=args.temporary_chart)
        return
    if args.audit_cache:
        from driftwatch.audit import audit_cache
        audit_cache(cfg, runtime)
        return
    if args.verify_angel_charts:
        from driftwatch.verification import verify_charts
        verify_charts(cfg, runtime)
        return
    if args.replay_week:
        logging.getLogger().addHandler(logging.FileHandler(runtime/'week-scan.log', encoding='utf-8'))
        logging.getLogger().handlers[-1].setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
        from dotenv import load_dotenv
        load_dotenv(ROOT/'.env')
        required = ['ANGEL_API_KEY', 'ANGEL_CLIENT_CODE', 'ANGEL_PIN', 'ANGEL_TOTP_SECRET']
        if args.send_backtest:
            required += ['TELEGRAM_BOT_TOKEN', 'TELEGRAM_CHAT_ID']
        missing = [key for key in required if not os.getenv(key, '').strip()]
        if missing:
            raise ValueError('Fill 2.0/.env: '+', '.join(missing))
        from driftwatch.week import run_week
        run_week(cfg, runtime, dry_run=args.dry_run, limit=args.limit, max_photos=args.max_photos)
        return
    if args.check_angel:
        from dotenv import load_dotenv
        load_dotenv(ROOT / '.env')
        required = ['ANGEL_API_KEY', 'ANGEL_CLIENT_CODE', 'ANGEL_PIN', 'ANGEL_TOTP_SECRET']
        missing = [name for name in required if not os.getenv(name, '').strip()]
        if missing:
            raise ValueError('Fill 2.0/.env: ' + ', '.join(missing))
        import re
        if not re.fullmatch(r'NSE:[A-Z0-9_&.-]+', args.check_angel):
            raise ValueError('Use --check-angel NSE:TICKER, e.g. NSE:RELIANCE.')
        from driftwatch.check_angel import check_angel
        check_angel(cfg, runtime, args.check_angel)
        return
    if args.replay:
        import re
        if not re.fullmatch(r'NSE:[A-Z0-9_&.-]+', args.symbol):
            raise ValueError('Replay --symbol must be NSE:TICKER, e.g. NSE:RELIANCE.')
        from driftwatch.replay import replay
        replay(args.replay, cfg, runtime, args.symbol, args.dry_run, args.capture_only)
        return
    if args.test_telegram:
        if not args.test_telegram.is_file():
            raise ValueError('Test image does not exist: ' + str(args.test_telegram))
        from dotenv import load_dotenv
        load_dotenv(ROOT / '.env')
        missing = [name for name in ('TELEGRAM_BOT_TOKEN', 'TELEGRAM_CHAT_ID') if not os.getenv(name, '').strip()]
        if missing:
            raise ValueError('Fill 2.0/.env: ' + ', '.join(missing))
        message_id = upload_photo(args.test_telegram,
                                  'DRIFTWATCH TEST - Telegram photo delivery only. Not a trading signal.')
        print(f'Telegram acknowledged test photo (message {message_id}).')
        return
    if args.preview_chart:
        if not args.preview_chart.startswith('NSE:'):
            raise ValueError('Preview symbol must be NSE:TICKER, e.g. NSE:RELIANCE.')
        if cfg.get('chart_source') == 'angel_browser':
            from driftwatch.angel_chart import AngelChartBrowser
            browser = AngelChartBrowser(cfg, runtime).open()
        else:
            browser = ChartBrowser(cfg, runtime).open()
        try:
            instrument = next((r for r in load_universe(cfg, runtime).values()
                               if r['chart_symbol'] == args.preview_chart), None)
            if instrument is None:
                raise ValueError('Preview symbol is absent from the filtered universe.')
            path = browser.capture(instrument,
                                   SimpleNamespace(end=now_ist(), direction='PREVIEW'))
            print(f'Chart preview saved: {path}. No Telegram message sent.')
            print('Chart feed:', instrument['chart_delay'])
        except Exception as error:
            (runtime / 'preview-error.txt').write_text(str(error), encoding='utf-8')
            # Diagnostic capture must not hide the actual failure if the user
            # closed the browser or navigation already destroyed the page.
            try:
                if not browser.page.is_closed():
                    browser.page.screenshot(path=str(runtime / 'preview-error.png'), timeout=5000)
            except Exception:
                pass
            raise RuntimeError('Chart preview failed. Inspect runtime/preview-error.png and run --setup-chart.') from None
        finally:
            try:
                browser.close()
            except Exception:
                pass
        return
    if args.setup_chart:
        if cfg.get('chart_source') == 'angel_browser':
            from driftwatch.angel_chart import AngelChartBrowser
            browser = AngelChartBrowser({**cfg, 'headless': False}, runtime).open()
            try:
                print('Validated Angel chart preview:', browser.setup())
            finally:
                browser.close()
            return
        browser = ChartBrowser({**cfg, 'headless': False}, runtime).open()
        try:
            browser.page.goto(browser.url('NSE:RELIANCE'))
            input('In the browser, dismiss dialogs, select 5m candlesticks and add Volume. '
                  'Sign in if needed. Press Enter here when ready: ')
        finally:
            browser.close()
        return
    instruments = discover(cfg, runtime)
    LOG.info('Saved full universe: %d NSE securities to %s', len(instruments), runtime / 'universe.json')
    if args.universe_only:
        return
    from dotenv import load_dotenv
    load_dotenv(ROOT / '.env')
    required = ['ANGEL_API_KEY', 'ANGEL_CLIENT_CODE', 'ANGEL_PIN', 'ANGEL_TOTP_SECRET']
    if not args.dry_run:
        required += ['TELEGRAM_BOT_TOKEN', 'TELEGRAM_CHAT_ID']
    missing = [name for name in required if not os.getenv(name)]
    if missing:
        raise ValueError('Fill 2.0/.env: ' + ', '.join(missing))
    from driftwatch.developing import configure
    run(configure(cfg,args.profile), instruments, runtime, args.dry_run)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, RuntimeError, OSError) as error:
        raise SystemExit(str(error)) from None
