"""Supervise today's live Telegram session, then resume the paused history job."""
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
import time
from datetime import datetime

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

from driftwatch.locking import file_lock
from driftwatch.market import now_ist
from driftwatch.delivery import upload_text
from driftwatch.universe import save_json


def health_message(state, now):
    stamp=state.get('health_at')
    age=(now-datetime.fromisoformat(stamp)).total_seconds() if stamp else None
    freshness='feed status stale' if age is None or age>150 else f"fresh quotes {state.get('fresh_quote_tokens',0)}/{state.get('universe_size',0)}"
    if (now.hour,now.minute)>=(15,30):
        freshness='market closed; finalizing session'
    return (f"DriftWatch {now:%H:%M} IST | {freshness}\n"
            f"Confirmed {state.get('confirmed_cases',0)} | photos sent {state.get('delivered_photos',0)}")


def run(resume_history=False):
    from dotenv import load_dotenv
    load_dotenv(ROOT/'.env')
    if any(not os.getenv(k,'').strip() for k in ('TELEGRAM_BOT_TOKEN','TELEGRAM_CHAT_ID')):
        raise RuntimeError('Missing local Telegram configuration')
    runtime=ROOT/'runtime';directory=runtime/'engine'/now_ist().strftime('%Y-%m-%d_%H%M%S')
    directory.mkdir(parents=True,exist_ok=True)
    record=dict(pid=os.getpid(),status='starting',started_at=now_ist().isoformat(),
                telegram_health_minutes=15,stop_file=str(directory/'STOP'))
    save_json(runtime/'engine'/'latest.json',dict(session=str(directory),manifest=str(directory/'engine.json'),pid=os.getpid(),stop_file=record['stop_file']))
    def save():
        record['heartbeat_at']=now_ist().isoformat();save_json(directory/'engine.json',record)
    def notify(message):
        try:
            message_id=upload_text(message)
            with (directory/'telegram-status.jsonl').open('a',encoding='utf-8') as stream:
                stream.write(json.dumps(dict(time=now_ist().isoformat(),message_id=message_id,text=message))+'\n')
            return True
        except Exception as e:
            record['last_telegram_error']=type(e).__name__;save()
            return False
    flags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0
    history_pointer=runtime/'history'/'latest-download.json'
    history=json.loads(history_pointer.read_text(encoding='utf-8')) if resume_history and history_pointer.exists() else None
    record['history_job']=history['job'] if history else None;save()
    # A previous downloader must release its scanner lock before live startup.
    with file_lock(runtime/'live'/'scanner.lock'):
        pass
    before=json.loads((runtime/'live'/'latest.json').read_text(encoding='utf-8')) if (runtime/'live'/'latest.json').exists() else {}
    with (directory/'live.stdout.log').open('w',encoding='utf-8') as stdout, (directory/'live.stderr.log').open('w',encoding='utf-8') as stderr:
        child=subprocess.Popen([sys.executable,'-u','tools/live_dry_run.py','--telegram'],cwd=ROOT,stdout=stdout,stderr=stderr,creationflags=flags)
        record.update(status='live_starting',live_launcher_pid=child.pid);save()
        session=None;started_notice=False;last_notice=time.monotonic();last_fault=None
        while child.poll() is None:
            if (directory/'STOP').exists():
                if session:(session/'STOP').write_text('Engine stop requested',encoding='utf-8')
                record['status']='stopping';save()
            pointer=runtime/'live'/'latest.json'
            if pointer.exists():
                current=json.loads(pointer.read_text(encoding='utf-8'))
                if current.get('session')!=before.get('session'):
                    session=Path(current['session'])
                    state=json.loads(Path(current['manifest']).read_text(encoding='utf-8'))
                    record.update(live_session=str(session),live_status=state.get('status'),
                                  fresh_quote_tokens=state.get('fresh_quote_tokens',0),
                                  confirmed_cases=state.get('confirmed_cases',0),
                                  delivered_photos=state.get('delivered_photos',0))
                    if state.get('status')=='running':
                        record['status']='live_running'
                        if not started_notice:
                            notify(f"DriftWatch LIVE TEST started | {state.get('universe_size',0)} stocks | 5m\nPattern photos + health every 15 min. History resume: {'enabled' if history else 'disabled'}.")
                            started_notice=True;last_notice=time.monotonic()
                        if time.monotonic()-last_notice>=900:
                            notify(health_message(state,now_ist()));last_notice=time.monotonic()
                        stamp=state.get('health_at')
                        stale=bool(stamp and (now_ist()-datetime.fromisoformat(stamp)).total_seconds()>180)
                        if stale and last_fault!='stale':
                            notify('DriftWatch: live health is stale. Check computer, feed and network.');last_fault='stale'
                        if not stale:last_fault=None
            save();time.sleep(10)
        record.update(status='live_ended',live_exit_code=child.returncode);save()
    final=json.loads((session/'session.json').read_text(encoding='utf-8')) if session and (session/'session.json').exists() else {}
    notify(f"DriftWatch live session ended | confirmed {final.get('confirmed_cases',0)} | photos {final.get('delivered_photos',0)}")
    if (directory/'STOP').exists():
        record['status']='stopped_by_request';save();return
    if not session or final.get('status')=='failed' or now_ist().hour<16:
        record['status']='live_interrupted';save()
        notify('DriftWatch stopped early; history remains paused. Check the engine log.')
        return
    if history:
        record['status']='history_resuming';save()
        notify('DriftWatch: live session finished. Resuming the two-week candle download.')
        with (directory/'history.stdout.log').open('w',encoding='utf-8') as stdout,(directory/'history.stderr.log').open('w',encoding='utf-8') as stderr:
            child=subprocess.Popen([sys.executable,'-u','tools/download_history.py','--resume',history['job']],cwd=ROOT,stdout=stdout,stderr=stderr,creationflags=flags)
            record['history_launcher_pid']=child.pid;save();last_notice=time.monotonic()
            while child.poll() is None:
                if (directory/'STOP').exists():Path(history['stop_file']).write_text('Engine stop requested',encoding='utf-8')
                if time.monotonic()-last_notice>=900:
                    progress=json.loads(Path(history['job_file']).read_text(encoding='utf-8'))
                    notify(f"History: {progress.get('processed',0)}/{progress.get('selected',0)} stocks | {progress.get('target_rows',0):,} candles | {progress.get('status')}")
                    last_notice=time.monotonic()
                save();time.sleep(10)
        progress=json.loads(Path(history['job_file']).read_text(encoding='utf-8'))
        record.update(status='finished',history_status=progress.get('status'));save()
        notify(f"History {progress.get('status')}: {progress.get('processed',0)}/{progress.get('selected',0)} stocks, {progress.get('target_rows',0):,} candles.")


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--resume-history',action='store_true',help='Explicitly resume a saved history download after market close')
    args=parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    try:
        with file_lock(ROOT/'runtime'/'engine.lock'):
            run(args.resume_history)
    except Exception as e:
        logging.error('Engine stopped (%s). Credentials and raw errors omitted.',type(e).__name__)
        raise SystemExit(1)
