"""Run a frozen detector against live SmartAPI data, recording confirmed cases.

Default: no browser or Telegram. --telegram enables TradingView test photos.
No Angel web login or orders. Stop by creating the session STOP file.
"""
import hashlib
import importlib.util
import json
import logging
import os
from pathlib import Path
import sys
import threading
import _thread
import argparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def start():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('frozen_session', nargs='?', type=Path)
    parser.add_argument('--telegram', action='store_true', help='Send confirmed LIVE TEST photos using TradingView.')
    parser.add_argument('--resume', type=Path, help='Seed saved candle context from an earlier live session.')
    parser.add_argument('--profile',choices=['developing','confirmed'],help='Default for new sessions: developing early watch; frozen resumes retain their profile')
    args = parser.parse_args()
    import main
    from dotenv import load_dotenv
    from driftwatch.backtest import cached_universe
    from driftwatch.market import now_ist
    from driftwatch.universe import save_json
    from driftwatch.week import packed
    from dataclasses import asdict

    live = ROOT/'runtime'/'live'
    live.mkdir(parents=True, exist_ok=True)
    lock = (live/'scanner.lock').open('a+b')
    if lock.seek(0, 2) == 0:
        lock.write(b'0'); lock.flush()
    lock.seek(0)
    import msvcrt
    try:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        raise SystemExit('A live dry-run collector is already running.') from None

    frozen_session = args.frozen_session
    cfg = (json.loads((frozen_session/'session.json').read_text())['settings']
           if frozen_session else main.load_config())
    from driftwatch.developing import configure
    profile=args.profile or (cfg.get('detector_profile','confirmed') if frozen_session else 'developing')
    if not frozen_session or args.profile is not None:cfg=configure(cfg,profile)
    if args.telegram:
        cfg.update(chart_source='tradingview', headless=True, test_alerts=True, fast_text_alerts=True,
                   browser_profile=str(ROOT/'runtime'/'browser-profile'),
                   alert_state_path=str(live/'telegram-alerts.json'))
    session = live/now_ist().strftime('%Y-%m-%d_%H%M%S')
    session.mkdir()
    source = session/'detector.py'
    source.write_bytes((frozen_session/'detector.py' if frozen_session else ROOT/'driftwatch'/'detector.py').read_bytes())
    if profile=='developing':
        early_source=frozen_session/'developing.py' if frozen_session and (frozen_session/'developing.py').exists() else ROOT/'driftwatch'/'developing.py'
        (session/'developing.py').write_bytes(early_source.read_bytes())
        (session/'developing-profile.json').write_text(json.dumps(cfg,indent=2))
    spec = importlib.util.spec_from_file_location('frozen_live_detector', source)
    detector = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = detector
    spec.loader.exec_module(detector)
    main.detect = detector.detect
    if profile=='developing':
        early_spec=importlib.util.spec_from_file_location('driftwatch.frozen_developing',session/'developing.py')
        early=importlib.util.module_from_spec(early_spec);early_spec.loader.exec_module(early)
        early.WindowScorer=detector.WindowScorer;early.rank=detector.rank
        main.developing_detect=early.detect
    if frozen_session:
        instruments = {r['token']:r for r in cached_universe(cfg, ROOT/'runtime')}
    else:
        from driftwatch.market import load_universe
        instruments = load_universe(cfg, ROOT/'runtime')
    # Check a liquid reference first; this changes fetch order, not the universe.
    if '2885' in instruments:
        instruments = {'2885': instruments['2885'], **instruments}
    if not instruments:
        raise SystemExit('Saved universe is empty; no live scanner started.')
    manifest = dict(status='starting', pid=os.getpid(), started_at=now_ist().isoformat(),
                    mode='live_telegram_test' if args.telegram else 'live_dry_run',
                    telegram_enabled=args.telegram, delivered_photos=0,
                    detector_version=detector.DETECTOR_VERSION,
                    detector_fingerprint=hashlib.sha256(source.read_bytes()).hexdigest(),
                    developing_fingerprint=hashlib.sha256((session/'developing.py').read_bytes()).hexdigest() if profile=='developing' else None,
                    settings=cfg, universe_size=len(instruments), confirmed_cases=0,
                    session=str(session), stop_file=str(session/'STOP'))
    manifest_path = session/'session.json'
    save_json(manifest_path, manifest)
    save_json(live/'latest.json', dict(session=str(session), manifest=str(manifest_path),
                                      pid=os.getpid(), stop_file=str(session/'STOP')))
    manifest_lock = threading.RLock()
    from driftwatch.live_archive import LiveArchive
    archive = LiveArchive(session, now_ist().date(), instruments)
    preliminary_keys = set()
    real_angel = main.Angel

    class CapturingAngel(real_angel):
        def candles(self, token, *args, **kwargs):
            try:
                rows = super().candles(token, *args, **kwargs)
            except Exception as error:
                # Only the adapter's own provider code is safe to include.
                import re
                code = re.fullmatch(r'Historical request failed \(([A-Za-z0-9_-]+)\)',str(error))
                kind = code.group(1) if code else type(error).__name__
                with manifest_lock:
                    manifest['last_history_failure'] = kind
                    save_json(manifest_path,manifest)
                logging.warning('History adapter failure: %s',kind)
                raise
            archive.record('broker', token, rows)
            with manifest_lock:
                manifest['successful_history_requests'] = manifest.get('successful_history_requests',0)+1
                save_json(manifest_path,manifest)
            return rows

    def capture_screen(token,signal,rows):
        key=f'{token}_{signal.end:%Y%m%d_%H%M}_{signal.direction}'
        if key in preliminary_keys:
            return
        record=dict(symbol=instruments[str(token)]['symbol'],token=str(token),
                    detected_at=now_ist().isoformat(),signal=asdict(signal),
                    candles=packed(rows[-(cfg['baseline']+signal.window):]),
                    stage='screened_unconfirmed',
                    warning='Screen may contain sampled quote bars; broker OHLCV confirmation still required.',
                    detector_version=manifest['detector_version'],
                    detector_fingerprint=manifest['detector_fingerprint'])
        path=session/'screened'/f'{key}.json'
        path.parent.mkdir(exist_ok=True)
        save_json(path,record)
        preliminary_keys.add(key)
        with manifest_lock:
            manifest['screened_cases']=len(preliminary_keys)
            save_json(manifest_path,manifest)

    def capture_confirmed(token, signal, rows):
        rows = [c for c in rows if c.time < signal.end][-(cfg['baseline']+signal.window):]
        if len(rows) < cfg['baseline']+signal.window:
            raise RuntimeError('Confirmed case has insufficient candle context; not recorded.')
        case = dict(symbol=instruments[str(token)]['symbol'], token=str(token),
                    detected_at=now_ist().isoformat(), signal=asdict(signal), candles=packed(rows),
                    detector_version=manifest['detector_version'],
                    detector_fingerprint=manifest['detector_fingerprint'])
        key = f'{token}_{signal.end:%Y%m%d_%H%M}_{signal.direction}'
        path = session/'cases'/f'{key}.json'
        path.parent.mkdir(exist_ok=True)
        if not path.exists():
            save_json(path, case)
            with (session/'confirmed.jsonl').open('a', encoding='utf-8') as stream:
                stream.write(json.dumps(case, default=str)+'\n')
            with manifest_lock:
                manifest['confirmed_cases'] += 1
                save_json(manifest_path, manifest)

    def capture_delivery(token, signal, message_id):
        record = dict(symbol=instruments[str(token)]['symbol'], token=str(token),
                      signal_end=signal.end.isoformat(), sent_at=now_ist().isoformat(),
                      message_id=message_id, chart_source='tradingview')
        with manifest_lock:
            with (session/'delivered.jsonl').open('a', encoding='utf-8') as stream:
                stream.write(json.dumps(record)+'\n')
            manifest['delivered_photos'] += 1
            manifest['last_delivery'] = record
            save_json(manifest_path, manifest)

    main.Angel = CapturingAngel
    seed_rows={}
    from driftwatch.week import unpacked
    folders=sorted((ROOT/'runtime'/'week').glob('*_*'))
    if folders:
        for token in instruments:
            path=folders[-1]/'candles'/f'{token}.json'
            if path.exists():
                seed_rows[token]=[c for c in unpacked(json.loads(path.read_text()))
                                  if c.time.date()<now_ist().date()][-60:]
    manifest['prior_cache_seeded']=sum(bool(rows) for rows in seed_rows.values())
    # Prefer the newer historical bank where it has already downloaded a stock.
    historical = ROOT/'runtime'/'history'/'latest-download.json'
    if historical.exists():
        pointer = json.loads(historical.read_text(encoding='utf-8'))
        progress = json.loads(Path(pointer['job_file']).read_text(encoding='utf-8'))
        dataset = progress.get('dataset')
        if dataset:
            newer = 0
            for token in instruments:
                path = Path(dataset)/'candles'/f'{token}.json'
                if path.exists():
                    bars = [c for c in unpacked(json.loads(path.read_text(encoding='utf-8')))
                            if c.time.date()<now_ist().date()]
                    combined = {c.time:c for c in seed_rows.get(token, [])}
                    combined.update({c.time:c for c in bars})
                    seed_rows[token] = [combined[t] for t in sorted(combined)][-60:]
                    newer += 1
            manifest['newer_history_seeded'] = newer
    if args.resume:
        snapshot = args.resume/'latest-screen-bars.json'
        if not snapshot.is_file():
            raise SystemExit('Resume session has no saved candle context.')
        saved = json.loads(snapshot.read_text())
        for token, packed_rows in saved.items():
            if token in instruments:
                combined = {c.time:c for c in seed_rows.get(token, [])}
                combined.update({c.time:c for c in unpacked(packed_rows)})
                seed_rows[token] = [combined[t] for t in sorted(combined)][-60:]
        manifest['resumed_from'] = str(args.resume.resolve())
        manifest['resumed_tokens'] = len(saved)
    save_json(manifest_path,manifest)
    real_book = main.CandleBook
    book_ref=[]
    class MonitoredBook(real_book):
        def __init__(self,*args,**kwargs):
            super().__init__(*args,**kwargs)
            book_ref.append(self)
        def completed(self,now):
            rows=super().completed(now)
            slot=(now.hour,now.minute//5)
            if getattr(self,'saved_slot',None)!=slot:
                for token, bars in rows.items():
                    archive.record('screening', token, bars)
                coverage = archive.coverage(now)
                with manifest_lock:
                    manifest['data_coverage'] = coverage
                    save_json(manifest_path, manifest)
                save_json(session/'latest-screen-bars.json',
                          {token:packed(bars) for token,bars in rows.items()})
                self.saved_slot=slot
            return rows
    main.CandleBook=MonitoredBook
    class StatusHandler(logging.Handler):
        def emit(self, record):
            if record.name == 'driftwatch' and str(record.msg).startswith('Watching '):
                with manifest_lock:
                    manifest['status'] = 'running'
                    save_json(manifest_path, manifest)
            if record.name == 'driftwatch' and str(record.msg).startswith('Health:') and book_ref:
                now=now_ist()
                with book_ref[0].lock:
                    fresh=sum(0<=(now-stamp).total_seconds()<=60
                              for stamp,_ in book_ref[0].previous.values())
                with manifest_lock:
                    manifest.update(fresh_quote_tokens=fresh,health_at=now.isoformat())
                    save_json(manifest_path,manifest)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s',
                        handlers=[logging.FileHandler(session/'scanner.log', encoding='utf-8'),
                                  logging.StreamHandler()])
    logging.getLogger().addHandler(StatusHandler())
    load_dotenv(ROOT/'.env')
    required = ['ANGEL_API_KEY','ANGEL_CLIENT_CODE','ANGEL_PIN','ANGEL_TOTP_SECRET']
    if args.telegram:
        required += ['TELEGRAM_BOT_TOKEN','TELEGRAM_CHAT_ID']
    missing = [k for k in required
               if not os.getenv(k, '').strip()]
    if missing:
        manifest.update(status='failed', reason='Missing local SmartAPI configuration')
        save_json(manifest_path, manifest)
        return
    finished = threading.Event()
    def watch_stop():
        while not finished.wait(1):
            if (session/'STOP').exists():
                _thread.interrupt_main()
                return
    threading.Thread(target=watch_stop, daemon=True).start()
    try:
        logging.info('%s v%s: frozen detector; session=%s', manifest['mode'], manifest['detector_version'], session)
        main.run(cfg, instruments, session, dry_run=not args.telegram, seed_rows=seed_rows,
                 on_candidate=capture_screen, on_confirmed=capture_confirmed,
                 on_delivered=capture_delivery)
        manifest['status'] = 'stopped'
    except KeyboardInterrupt:
        manifest['status'] = 'stopped'
    except Exception as error:
        manifest.update(status='failed', error_type=type(error).__name__)
        logging.error('Live collector stopped (%s); credentials and raw errors omitted.', type(error).__name__)
    finally:
        finished.set()
        manifest['ended_at'] = now_ist().isoformat()
        save_json(manifest_path, manifest)
        lock.close()


if __name__ == '__main__':
    start()
