"""Checkpointed, compressed long-range NSE history; read-only broker operations."""
import gzip
import hashlib
import json
import logging
import os
from pathlib import Path
import shutil
import time
from datetime import datetime,timedelta,time as clock
from collections import defaultdict

from .market import Angel,HistoricalRateLimit,now_ist
from .backtest import cached_universe
from .history import audit
from .sessions import IST
from .week import packed
from .universe import save_json
from .locking import historical_lock,file_lock

LOG=logging.getLogger(__name__)


def chunks(start,end,days=90):
    if not 1<=days<=90 or start>=end: raise ValueError('Invalid history range/chunk size')
    result=[]
    while start<end:
        following=min(start+timedelta(days=days),end)
        result.append((start,following));start=following
    return result


def write_shard(path,payload):
    tmp=path.with_suffix('.tmp')
    with gzip.open(tmp,'wt',encoding='utf-8',compresslevel=6) as stream:
        json.dump(payload,stream,separators=(',',':'))
    tmp.replace(path)
    digest=hashlib.sha256(path.read_bytes()).hexdigest()
    save_json(path.with_suffix('.meta.json'),dict(sha256=digest,rows=len(payload['candles']),
              token=payload['token'],start=payload['start'],end=payload['end'],
              missing_bars=payload['quality']['missing_bars']))


def read_shard(path,token,start,end):
    if not path.exists(): return None
    try:
        meta=json.loads(path.with_suffix('.meta.json').read_text())
        if (meta['token']!=token or meta['start']!=start.isoformat() or meta['end']!=end.isoformat()
                or meta['sha256']!=hashlib.sha256(path.read_bytes()).hexdigest()): return None
        with gzip.open(path,'rt',encoding='utf-8') as stream: payload=json.load(stream)
        if len(payload['candles'])!=meta['rows']: return None
        return payload
    except (OSError,ValueError,KeyError,EOFError): return None


def quality(rows,days):
    grouped=defaultdict(list)
    for row in rows: grouped[row.time.date()].append(row)
    sessions=[]
    for day in days: sessions.extend(audit(grouped[day],[day])['sessions'])
    # Validate any rows on days absent from the reference too.
    for day in set(grouped)-set(days): audit(grouped[day],[day])
    return dict(missing_bars=sum(r['missing_count'] for r in sessions),sessions=sessions,
                zero_volume=sum(c.volume<=0 for c in rows),
                extra_dates=sorted(map(str,set(grouped)-set(days))),
                note='Expected sessions observed in RELIANCE; missing reference dates are not independently verified holidays. No fabricated bars.')


def download(cfg,runtime,job,resume=False):
    runtime,job=Path(runtime),Path(job)
    job.mkdir(parents=True,exist_ok=True)
    old=json.loads((job/'job.json').read_text()) if resume else None
    now=now_ist()
    if old:
        start,end=datetime.fromisoformat(old['start']),datetime.fromisoformat(old['end'])
        instruments=json.loads((job/'universe.json').read_text())
    else:
        # Last two calendar years through yesterday; complete sessions only.
        end=now.replace(hour=0,minute=0,second=0,microsecond=0)
        start=end.replace(year=end.year-2)
        instruments=cached_universe(cfg,runtime)
    reference=next(r for r in instruments if r['symbol']=='RELIANCE-EQ')
    instruments=[reference]+[r for r in instruments if r['token']!=reference['token']]
    intervals=chunks(start,end)
    dataset=runtime/'history'/'5m-long'/f'{start:%Y-%m-%d}_{end-timedelta(days=1):%Y-%m-%d}'
    record=dict(status='starting',pid=os.getpid(),start=start.isoformat(),end=end.isoformat(),
                started_at=now.isoformat(),universe_size=len(instruments),chunk_days=90,
                chunks_per_stock=len(intervals),total_parts=len(intervals)*len(instruments),
                processed_parts=0,downloaded_parts=0,cache_hits=0,rows=0,empty_parts=0,parts_with_gaps=0,
                failures=[],rate_limit_retries=0,dataset=str(dataset.resolve()),stop_file=str((job/'STOP').resolve()),
                mode='NSE_FIVE_MINUTE_two_year_download_only',
                universe_note='Frozen current market-cap universe, not historical membership. NSE only, no expired MCX futures reconstruction.',
                adjustment_note='Raw Angel OHLCV; split/dividend adjustments and historical token continuity are not assumed verified.')
    def save():
        record['heartbeat_at']=now_ist().isoformat();save_json(job/'job.json',record)
    def check():
        if (job/'STOP').exists(): raise InterruptedError
        if shutil.disk_usage(runtime).free<3*1024**3: raise OSError('Insufficient free storage')
    def wait(seconds):
        until=time.monotonic()+seconds
        while time.monotonic()<until:
            check();save();time.sleep(min(5,max(0,until-time.monotonic())))
    settings={**cfg,'exchange':'NSE','historical_max_days':100,'rest_spacing_seconds':max(3,cfg['rest_spacing_seconds'])}
    save()
    try:
        with historical_lock(runtime),file_lock(runtime/'live'/'scanner.lock'):
            if resume: (job/'STOP').unlink(missing_ok=True)
            save_json(job/'universe.json',instruments)
            save_json(job/'settings.json',settings)
            (runtime/'history').mkdir(exist_ok=True)
            save_json(runtime/'history'/'latest-long-download.json',dict(job=str(job.resolve()),job_file=str((job/'job.json').resolve()),stop_file=record['stop_file']))
            dataset.mkdir(parents=True,exist_ok=True);save_json(dataset/'universe.json',instruments)
            record['status']='authenticating';save()
            broker=Angel(settings);authenticated=now_ist()
            def fetch(token,a,b):
                nonlocal broker,authenticated
                attempt=0
                while True:
                    check()
                    current=now_ist()
                    if current.date()!=authenticated.date() or current-authenticated>timedelta(hours=6):
                        record['status']='refreshing_session';save()
                        broker=Angel(settings);authenticated=current
                    try: return broker.candles(token,end=b,start=a)
                    except (KeyboardInterrupt,InterruptedError): raise
                    except HistoricalRateLimit:
                        delay=min(300,60*2**min(attempt,3));attempt+=1
                        record.update(status='waiting_rate_limit',rate_limit_retries=record['rate_limit_retries']+1,retry_seconds=delay);save();wait(delay)
                    except Exception:
                        attempt+=1
                        if attempt>=3: raise
                        record['status']='waiting_request_retry';save();wait(30*attempt)
            consecutive=0
            for a,b in intervals:
                chunk_dir=dataset/f'{a:%Y%m%d}_{b:%Y%m%d}';chunk_dir.mkdir(exist_ok=True)
                days=None
                for instrument in instruments:
                    check();token=instrument['token']
                    record.update(status='downloading',current_symbol=instrument['symbol'],current_chunk=[a.isoformat(),b.isoformat()]);save()
                    path=chunk_dir/f'{token}.json.gz'
                    try:
                        payload=read_shard(path,token,a,b)
                        if payload is None:
                            rows=[c for c in fetch(token,a,b) if a<=c.time<b]
                            if days is None:
                                days=sorted({c.time.date() for c in rows if c.volume>0})
                                if not days: raise ValueError('Reference chunk empty; cannot establish session coverage')
                            payload=dict(token=token,symbol=instrument['symbol'],start=a.isoformat(),end=b.isoformat(),
                                         fetched_at=now_ist().isoformat(),candles=packed(rows),quality=quality(rows,days))
                            write_shard(path,payload);record['downloaded_parts']+=1
                        else:
                            record['cache_hits']+=1
                            if days is None:
                                days=sorted({datetime.fromisoformat(c[0]).date() for c in payload['candles'] if c[5]>0})
                                if not days: raise ValueError('Cached reference chunk empty')
                        record['rows']+=len(payload['candles'])
                        record['empty_parts']+=not bool(payload['candles'])
                        record['parts_with_gaps']+=bool(payload['quality']['missing_bars'] or payload['quality']['extra_dates'])
                        consecutive=0
                    except (KeyboardInterrupt,InterruptedError,OSError): raise
                    except Exception as error:
                        record['failures'].append(dict(token=token,symbol=instrument['symbol'],start=a.isoformat(),error_type=type(error).__name__))
                        consecutive+=1
                        if token==reference['token']: raise
                    record['processed_parts']+=1;save()
                    if record['processed_parts']%25==0:
                        LOG.info('Parts %d/%d | rows %d | empty %d | errors %d',record['processed_parts'],record['total_parts'],record['rows'],record['empty_parts'],len(record['failures']))
                    if consecutive>=5: raise RuntimeError('Repeated request failures')
            record['status']='completed_with_gaps' if record['empty_parts'] or record['parts_with_gaps'] or record['failures'] else 'completed'
    except (KeyboardInterrupt,InterruptedError): record['status']='stopped_by_request'
    except Exception as error:
        record.update(status='failed',error_type=type(error).__name__)
        LOG.error('Long download stopped (%s); raw errors and credentials omitted.',type(error).__name__)
    finally:
        record['ended_at']=now_ist().isoformat();save()
    return record
