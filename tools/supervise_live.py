"""Hidden per-user supervisor; user intent, not process exit, controls recovery."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import time
from urllib.request import urlopen
from server import operation, research_store as store
from .process_guard import exclusive

ROOT=Path(__file__).resolve().parents[1]
RUNTIME=ROOT/'runtime'
WORKSPACE=hashlib.sha256(str(ROOT).casefold().encode()).hexdigest()[:20]

def state(value):
    target=RUNTIME/'supervisor.json';temporary=target.with_suffix('.tmp')
    temporary.write_text(json.dumps({'pid':os.getpid(),'root':str(ROOT),'at':store.stamp(),**value},indent=2),encoding='utf-8')
    temporary.replace(target)

def identity():
    try:
        with urlopen('http://127.0.0.1:3000/api/system/status',timeout=12) as response:value=json.load(response)
        return value if value.get('workspace_id')==WORKSPACE else {'foreign_service':True}
    except Exception:return None

def keep_awake(enabled):
    if os.name=='nt':ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if enabled else 0x80000000)

def terminate_owned(pid):
    """Check the actual current Windows command before terminating an adopted PID."""
    if os.name!='nt':return False
    result=subprocess.run(['powershell.exe','-NoProfile','-Command',
        f'Get-CimInstance Win32_Process -Filter "ProcessId={int(pid)}" | Select-Object CommandLine | ConvertTo-Json -Compress'],
        capture_output=True,text=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
    info=json.loads(result.stdout or '{}');command=(info.get('CommandLine') or '').replace('/','\\').casefold()
    if str(ROOT).replace('/','\\').casefold()+'\\' not in command or 'tools.run_live' not in command:return False
    os.kill(pid,signal.SIGTERM);return True

def supervise():
    RUNTIME.mkdir(exist_ok=True)
    with exclusive(RUNTIME/'supervisor.lock'):
        child=None;launches=[];retry_at=0;unhealthy=0;ready_until=0;adopted=None
        while True:
            try:
                if operation.snapshot(RUNTIME/'live-paper.sqlite3')['intent']['mode']!='RUNNING':
                    keep_awake(False);state({'state':'stopped_by_user_intent','mode':'STOPPED'});time.sleep(5);continue
                keep_awake(True)
                hold=RUNTIME/'restart-lease.json'
                if hold.exists() and json.loads(hold.read_text(encoding='utf-8-sig')).get('expires_at',0)>time.time():
                    state({'state':'controlled_restart','mode':'RUNNING'});time.sleep(2);continue
                live=identity()
                if live and live.get('foreign_service'):
                    state({'state':'blocked_foreign_service_on_port','mode':'RUNNING'});time.sleep(15);continue
                if live and live.get('running') and live.get('live_paper'):
                    adopted=live['pid'];unhealthy=0
                    state({'state':'running','mode':'RUNNING','backend_pid':adopted,
                        'backend_version':live.get('version',{}).get('backend_loaded_id'),
                        'frontend_version':live.get('version',{}).get('frontend_served',{}).get('id')})
                    time.sleep(10);continue
                now=time.time();unhealthy+=1
                if child is not None and child.poll() is None:
                    if unhealthy<6 or now<ready_until:
                        state({'state':'waiting_for_health','mode':'RUNNING','backend_pid':child.pid,'consecutive_failures':unhealthy});time.sleep(10);continue
                    child.terminate()
                    try:child.wait(timeout=15)
                    except subprocess.TimeoutExpired:child.kill();child.wait(timeout=10)
                elif adopted and unhealthy>=6:
                    terminate_owned(adopted);adopted=None
                if now<retry_at:
                    state({'state':'restart_backoff','mode':'RUNNING','retry_at':retry_at});time.sleep(5);continue
                launches=[t for t in launches if now-t<600]
                if len(launches)>=5:
                    retry_at=now+600;state({'state':'restart_cooldown','mode':'RUNNING','retry_at':retry_at});time.sleep(5);continue
                probe=socket.socket()
                try:probe.bind(('127.0.0.1',3000))
                except OSError:
                    state({'state':'waiting_existing_listener','mode':'RUNNING'});time.sleep(10);continue
                finally:probe.close()
                logs=RUNTIME/'logs';logs.mkdir(exist_ok=True)
                with (logs/'supervised-backend.out.log').open('a',encoding='utf-8') as stdout,(logs/'supervised-backend.err.log').open('a',encoding='utf-8') as stderr:
                    child=subprocess.Popen([str(ROOT/'.venv/Scripts/python.exe'),'-m','tools.run_live'],cwd=ROOT,
                        stdout=stdout,stderr=stderr,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                launches.append(now);retry_at=now+10;ready_until=now+120;unhealthy=0
                state({'state':'starting','mode':'RUNNING','backend_pid':child.pid});time.sleep(5)
            except Exception as exc:
                try:state({'state':'recovering','error':type(exc).__name__,'mode':'unchanged'})
                except Exception:pass
                time.sleep(10)

if __name__=='__main__':
    try:supervise()
    except RuntimeError:pass
