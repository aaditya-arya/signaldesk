"""Today's MCX metal/energy futures test. REST candles, no orders or web login."""
import json
import logging
import os
from pathlib import Path
import sys
import time
import queue
import threading
import argparse
from datetime import datetime, timedelta

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from driftwatch.market import Angel, HistoricalRateLimit, MASTER_URL, now_ist
from driftwatch.detector import detect
from driftwatch.delivery import AlertState, ChartBrowser, send_and_record, upload_text
from driftwatch.locking import file_lock, historical_lock
from driftwatch.universe import save_json

# Non-agricultural contracts share the evening session. Agriculture needs its own hours.
PRODUCTS = {'GOLD','GOLDM','GOLDGUINEA','GOLDPETAL','SILVER','SILVERM','SILVERMIC',
            'CRUDEOIL','CRUDEOILM','NATURALGAS','NATGASMINI','COPPER','ALUMINIUM',
            'ALUMINI','ZINC','ZINCMINI','LEAD','LEADMINI','NICKEL'}


class InstrumentMasterUnavailable(RuntimeError):
    pass


def chart_symbol(product, expiry):
    expiry=datetime.fromisoformat(str(expiry)).date()
    return f"MCX:{product}{'FGHJKMNQUVXZ'[expiry.month-1]}{expiry.year}"


def select_contracts(master, today):
    selected = {}
    for row in master:
        if row.get('exch_seg') != 'MCX' or row.get('instrumenttype') != 'FUTCOM' or row.get('name') not in PRODUCTS:
            continue
        try:
            expiry = datetime.strptime(row['expiry'], '%d%b%Y').date()
        except (KeyError, ValueError):
            continue
        if expiry <= today:
            continue
        name = row['name']
        if name not in selected or expiry < selected[name][0]:
            selected[name] = expiry, row
    return [dict(token=str(r['token']), symbol=r['symbol'], product=name, expiry=str(expiry),
                 chart_symbol=chart_symbol(name,expiry), tick_size=float(r['tick_size'])/100)
            for name,(expiry,r) in sorted(selected.items())]


def run(resume=None):
    import requests
    from dotenv import load_dotenv
    from main import load_config
    load_dotenv(ROOT/'.env')
    now = now_ist()
    # Explicitly bounded winter schedule; refuse to silently reuse after DST changes.
    if not datetime(2026,11,2).date() <= now.date() <= datetime(2027,3,12).date():
        raise RuntimeError('Refresh MCX trading-hours configuration for this date')
    root = ROOT/'runtime'/'commodities'
    root.mkdir(parents=True, exist_ok=True)
    with file_lock(root/'engine.lock'), historical_lock(ROOT/'runtime'), file_lock(ROOT/'runtime'/'live'/'scanner.lock'):
        session = root/now.strftime('%Y-%m-%d_%H%M%S')
        session.mkdir()
        record = dict(status='starting',pid=os.getpid(),started_at=now.isoformat(),confirmed=0,photos=0,text_alerts=0)
        save_json(root/'latest.json',dict(session=str(session),manifest=str(session/'session.json'),stop_file=str(session/'STOP'),pid=os.getpid()))
        def save():
            record['heartbeat_at'] = now_ist().isoformat()
            save_json(session/'session.json',record)
        def notify(text):
            mid = upload_text(text)
            with (session/'telegram.jsonl').open('a',encoding='utf-8') as f:
                f.write(json.dumps(dict(time=now_ist().isoformat(),message_id=mid,text=text))+'\n')
            return mid
        def wait(seconds):
            until = time.monotonic()+seconds
            while time.monotonic()<until and not (session/'STOP').exists():
                save();time.sleep(min(5,max(0,until-time.monotonic())))
        save()
        cfg = load_config()
        cfg.update(exchange='MCX',session_open='09:00',session_close='23:55',headless=True,
                   chart_source='tradingview',test_alerts=True,rest_spacing_seconds=3,
                   browser_profile=str(root/'browser-profile'))
        record['status']='waiting_for_instrument_master';save()
        instruments=None
        if resume:
            old=json.loads((resume/'session.json').read_text())
            if datetime.fromisoformat(old['started_at']).date()!=now.date():
                raise ValueError('Resume universe must be from today')
            instruments=json.loads((resume/'universe.json').read_text())
            if any(datetime.fromisoformat(r['expiry']).date()<=now.date() for r in instruments):
                raise ValueError('Resume contains expired contracts')
            for r in instruments: r['chart_symbol']=chart_symbol(r['product'],r['expiry'])
            record['resumed_from']=str(resume)
        results=queue.Queue()
        def fetch_master():
            try:
                response=requests.get(MASTER_URL,timeout=(10,20));response.raise_for_status()
                results.put((response.json(),None))
            except Exception as error:
                results.put((None,type(error).__name__))
        # DNS/address fallback may outlast requests' per-socket timeout. Keep a
        # visible heartbeat and a hard wall-clock deadline for startup as well.
        if instruments is None: threading.Thread(target=fetch_master,daemon=True).start()
        deadline=time.monotonic()+75
        while instruments is None and results.empty() and time.monotonic()<deadline and not (session/'STOP').exists():
            wait(5)
        if instruments is None and results.empty():
            record.update(status='startup_failed',last_error='InstrumentMasterTimeout');save()
            raise InstrumentMasterUnavailable('Instrument master unavailable within startup deadline')
        if instruments is None:
            master,error=results.get()
            if error:
                record.update(status='startup_failed',last_error=error);save()
                raise InstrumentMasterUnavailable('Instrument master unavailable')
            instruments = select_contracts(master,now.date())
        if not instruments: raise RuntimeError('No active MCX futures found')
        save_json(session/'universe.json',instruments)
        save_json(session/'settings.json',cfg)
        record['status']='authenticating_smartapi';save()
        angel = Angel(cfg)
        state = AlertState(root/'alerts.json',cfg['cooldown_minutes'])
        record.update(status='running',contracts=len(instruments),session_close='23:55',mode='REST confirmed MCX TEST',errors=0)
        save()
        notify(f'MCX TEST started | {len(instruments)} metal/energy futures | 5m\nDrift UP/DOWN is observed direction, not a forecast. Health every 15 min.')
        last_health=time.monotonic();last_cycle=None;browser=None
        try:
            while not (session/'STOP').exists():
                now=now_ist()
                if now.date()!=datetime.fromisoformat(record['started_at']).date() or now.strftime('%H:%M')>='23:55': break
                cycle=(now.hour,now.minute//5)
                if cycle==last_cycle or now.second<10: wait(5);continue
                last_cycle=cycle;success=0;fresh_count=0
                for instrument in instruments:
                    if (session/'STOP').exists(): break
                    try:
                        end=now_ist()
                        start=end.replace(hour=9,minute=0,second=0,microsecond=0)
                        rows=angel.candles(instrument['token'],end=end,start=start)
                        save_json(session/(instrument['token']+'.json'),[[c.time.isoformat(),c.open,c.high,c.low,c.close,c.volume] for c in rows])
                        if not rows:
                            record['last_empty_symbol']=instrument['symbol'];continue
                        success+=1
                        if (end-rows[-1].time-timedelta(minutes=5)).total_seconds()<=600:
                            fresh_count+=1
                        settings={**cfg,'tick_size':instrument['tick_size']}
                        signal=detect(rows,settings)
                        if not signal or not 0 <= (now_ist()-signal.end).total_seconds() <= cfg['max_alert_age_seconds'] or not state.eligible(instrument['token'],signal): continue
                        record['confirmed']+=1
                        with (session/'signals.jsonl').open('a',encoding='utf-8') as f:
                            f.write(json.dumps(dict(symbol=instrument['symbol'],end=signal.end.isoformat(),direction=signal.direction,score=signal.score,move_pct=signal.move_pct))+'\n')
                        try:
                            browser=browser or ChartBrowser(settings,session).open()
                            path=browser.capture(instrument,signal)
                        except Exception as error:
                            record['last_chart_error']=type(error).__name__
                            if browser: browser.close();browser=None
                            notify(f"MCX TEST | {instrument['symbol']} | Drift {signal.direction}\n{signal.end:%H:%M} IST | 5m | {signal.move_pct:+.2f}%\nChart unavailable; not a forecast.")
                            state.mark(instrument['token'],signal);record['text_alerts']+=1
                        else:
                            mid=send_and_record(path,instrument,signal,settings,state)
                            record['photos']+=1
                            with (session/'telegram.jsonl').open('a',encoding='utf-8') as f:
                                f.write(json.dumps(dict(message_id=mid,symbol=instrument['symbol'],photo=str(path)))+'\n')
                    except HistoricalRateLimit:
                        record['last_error']='HistoricalRateLimit';save();wait(60);break
                    except Exception as error:
                        record['errors']+=1;record['last_error']=type(error).__name__
                    save()
                record.update(last_cycle_at=now_ist().isoformat(),usable_contracts=success,fresh_contracts=fresh_count);save()
                if time.monotonic()-last_health>=900:
                    try:
                        notify(f"MCX {now_ist():%H:%M} IST | fresh candles {fresh_count}/{len(instruments)}\nSignals {record['confirmed']} | photos {record['photos']} | text {record['text_alerts']}")
                    except Exception as error:
                        record['last_telegram_error']=type(error).__name__;save()
                    last_health=time.monotonic()
                wait(5)
        finally:
            if browser: browser.close()
            record['status']='stopped';save()
            notify(f"MCX test stopped | signals {record['confirmed']} | photos {record['photos']} | text {record['text_alerts']}")

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--resume',type=Path,help='Reuse today\'s saved contract universe; cooldowns persist')
    args=parser.parse_args()
    while True:
        try:
            run(args.resume);break
        except InstrumentMasterUnavailable:
            pointer=json.loads((ROOT/'runtime'/'commodities'/'latest.json').read_text())
            manifest=Path(pointer['manifest']);record=json.loads(manifest.read_text())
            record.update(status='waiting_to_retry_master',next_retry_at=(now_ist()+timedelta(minutes=5)).isoformat())
            save_json(manifest,record)
            for _ in range(60):
                if Path(pointer['stop_file']).exists() or now_ist().strftime('%H:%M')>='23:55':
                    record['status']='stopped';save_json(manifest,record);sys.exit(0)
                time.sleep(5)
                record['heartbeat_at']=now_ist().isoformat();save_json(manifest,record)
        except Exception as error:
            logging.error('Commodity engine stopped (%s); credentials not logged.',type(error).__name__)
            sys.exit(1)
