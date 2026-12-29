"""Resumable bulk five-minute data acquisition. No detector, browser or Telegram."""
from datetime import datetime, timedelta, time as clock
import json
import logging
from math import isfinite
import os
from pathlib import Path
import time

from .backtest import cached_universe
from .locking import file_lock, historical_lock
from .market import Angel, HistoricalRateLimit, now_ist
from .sessions import IST, session_coverage
from .universe import save_json
from .week import packed, unpacked

LOG = logging.getLogger(__name__)


def completed_sessions(rows, anchor, count=10):
    dates = sorted({c.time.astimezone(IST).date() for c in rows if c.volume > 0 and
                    datetime.combine(c.time.date(), clock(15,30), IST)+timedelta(seconds=10) <= anchor})
    if len(dates) < count:
        raise ValueError(f'Reference returned only {len(dates)} completed sessions; need {count}.')
    selected = dates[-count:]
    previous = [d for d in dates if d < selected[0]]
    return selected, previous[-1] if previous else None


def audit(rows, days):
    for c in rows:
        if not all(isfinite(v) for v in (c.open,c.high,c.low,c.close,c.volume)):
            raise ValueError('Nonfinite candle received')
        if min(c.open,c.high,c.low,c.close) <= 0 or c.volume < 0 or c.high < max(c.open,c.close) or c.low > min(c.open,c.close):
            raise ValueError('Invalid OHLCV received')
    coverage = session_coverage(rows, days)
    return dict(rows=len(rows), target_rows=sum(r['rows'] for r in coverage),
                expected_target_rows=75*len(days),
                missing_bars=sum(r['missing_count'] for r in coverage),
                complete=all(r['complete_grid'] for r in coverage),
                sessions=coverage,
                note='Audits adapter-returned candles; no missing bars are filled. Zero-volume bars are retained and flagged.')


def download(cfg, runtime, job, resume=False):
    runtime, job = Path(runtime), Path(job)
    job.mkdir(parents=True, exist_ok=True)
    status_file = job/'job.json'
    old = json.loads(status_file.read_text(encoding='utf-8')) if resume and status_file.exists() else {}
    anchor = datetime.fromisoformat(old['anchor']) if old else now_ist()
    instruments = (json.loads((job/'universe.json').read_text(encoding='utf-8')) if old
                   else cached_universe(cfg,runtime))
    reference = next(r for r in instruments if r['symbol']=='RELIANCE-EQ')
    instruments = [reference]+[r for r in instruments if r['token']!=reference['token']]
    save_json(job/'universe.json',instruments)
    report = dict(status='starting', pid=os.getpid(), anchor=anchor.isoformat(),
                  started_at=now_ist().isoformat(), selected=len(instruments), processed=0,
                  downloaded=0, cache_hits=0, rows=0, target_rows=0, complete_securities=0,
                  securities_with_gaps=0, empty=[], failures=[], rate_limit_retries=0,
                  mode='historical_download_only', telegram_enabled=False,
                  stop_file=str((job/'STOP').resolve()), job_file=str(status_file.resolve()),
                  universe_note='Existing configured market-cap-filtered snapshot; not a reconstructed historical universe.',
                  session_source='Completed traded dates observed in RELIANCE reference; missing reference dates are not independently certified exchange holidays.')
    dataset = None

    def save():
        report['heartbeat_at'] = now_ist().isoformat()
        save_json(status_file,report)
        if dataset is not None:
            save_json(dataset/'summary.json',report)

    def check_stop():
        if (job/'STOP').exists():
            raise InterruptedError('Requested stop')

    def wait(seconds):
        until = time.monotonic()+seconds
        while time.monotonic() < until:
            check_stop()
            save()
            time.sleep(min(10,max(0,until-time.monotonic())))

    def fetch(broker, token, end, start):
        attempt = 0
        while True:
            check_stop()
            try:
                return broker.candles(token,end,start=start)
            except HistoricalRateLimit:
                delay = min(300,60*(2**min(attempt,3)))
                attempt += 1
                report.update(status='waiting_rate_limit',current_token=token,
                              rate_limit_retries=report['rate_limit_retries']+1,
                              retry_after_seconds=delay)
                save()
                LOG.warning('Historical throttling; wait %ds then retry the same stock. No remaining stocks marked downloaded.',delay)
                wait(delay)
                report['status']='downloading'

    save()
    (runtime/'history').mkdir(exist_ok=True)
    save_json(runtime/'history'/'latest-download.json',dict(job=str(job.resolve()),job_file=str(status_file.resolve()),stop_file=report['stop_file']))
    try:
        # The collector uses scanner.lock; hold it as well to avoid a second local
        # live/history client consuming the account's shared request allowance.
        with historical_lock(runtime), file_lock(runtime/'live'/'scanner.lock'):
            if resume:
                (job/'STOP').unlink(missing_ok=True)
            report['status']='authenticating';save()
            broker=Angel({**cfg,'rest_spacing_seconds':max(2.1,cfg['rest_spacing_seconds'])})
            reference_cache=job/'reference.json'
            if reference_cache.exists():
                reference_rows=unpacked(json.loads(reference_cache.read_text(encoding='utf-8')))
            else:
                reference_rows=fetch(broker,reference['token'],anchor,anchor-timedelta(days=21))
                save_json(reference_cache,packed(reference_rows))
            days,baseline=completed_sessions(reference_rows,anchor)
            start=datetime.combine(baseline or days[0],clock(9,15),IST)
            end=datetime.combine(days[-1],clock(15,30,10),IST)
            dataset=runtime/'history'/'5m'/f'{days[0]}_{days[-1]}'
            (dataset/'candles').mkdir(parents=True,exist_ok=True)
            (dataset/'quality').mkdir(exist_ok=True)
            save_json(dataset/'universe.json',instruments)
            report.update(status='downloading',days=list(map(str,days)),baseline_day=str(baseline) if baseline else None,
                          request_start=start.isoformat(),request_end=end.isoformat(),dataset=str(dataset.resolve()),
                          expected_target_rows=75*len(days)*len(instruments))
            save()
            consecutive_failures=0
            for item in instruments:
                check_stop()
                token=item['token'];report.update(current_symbol=item['symbol'],current_token=token);save()
                path=dataset/'candles'/f'{token}.json'
                try:
                    if path.exists():
                        rows=unpacked(json.loads(path.read_text(encoding='utf-8')))
                        report['cache_hits']+=1
                    elif token==reference['token']:
                        rows=[c for c in reference_rows if start<=c.time<end]
                        report['downloaded']+=1
                    else:
                        rows=fetch(broker,token,end,start)
                        report['downloaded']+=1
                    rows=[c for c in rows if start<=c.time<end]
                    quality=audit(rows,days)
                    save_json(dataset/'quality'/f'{token}.json',dict(symbol=item['symbol'],**quality))
                    if not rows:
                        report['empty'].append(item['symbol'])
                    else:
                        save_json(path,packed(rows))
                        report['rows']+=len(rows);report['target_rows']+=quality['target_rows']
                        report['complete_securities' if quality['complete'] else 'securities_with_gaps']+=1
                    consecutive_failures=0
                except (InterruptedError,KeyboardInterrupt):
                    raise
                except Exception as e:
                    report['failures'].append(dict(symbol=item['symbol'],error_type=type(e).__name__))
                    consecutive_failures+=1
                    LOG.warning('Download failed for %s (%s); raw responses and credentials omitted.',item['symbol'],type(e).__name__)
                report['processed']+=1;report['status']='downloading';save()
                if report['processed']%25==0:
                    LOG.info('Saved/checked %d/%d securities; target candles=%d; gaps=%d; failures=%d.',report['processed'],report['selected'],report['target_rows'],report['securities_with_gaps'],len(report['failures']))
                if consecutive_failures>=5:
                    report['status']='stopped_repeated_errors';break
            else:
                report['status']=('completed_with_gaps' if report['securities_with_gaps'] or report['empty'] or report['failures'] else 'completed')
    except (InterruptedError,KeyboardInterrupt):
        report['status']='stopped_by_request'
    except Exception as e:
        report.update(status='failed',error_type=type(e).__name__)
        LOG.error('Historical downloader failed (%s); credentials and raw errors omitted.',type(e).__name__)
    finally:
        report['ended_at']=now_ist().isoformat();save()
    return report
