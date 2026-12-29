"""Start authorized informational paper research, never predictive alerts/trading."""
import argparse
import json
import os
import secrets
from pathlib import Path
from server.config import load_environment


def main():
    root=Path(__file__).resolve().parents[1]
    p=argparse.ArgumentParser();p.add_argument('--port',type=int,default=3000)
    p.add_argument('--hold-delivery',action='store_true',help='Hold Telegram without changing saved preferences')
    a=p.parse_args();load_environment(root/'.env')
    runtime=root/'runtime';runtime.mkdir(exist_ok=True)
    token=runtime/'write-token.txt'
    if not os.getenv('SIGNALDESK_WRITE_TOKEN'):
        if not token.exists():token.write_text(secrets.token_urlsafe(40),encoding='utf-8')
        os.environ['SIGNALDESK_WRITE_TOKEN']=token.read_text(encoding='utf-8').strip()
    os.environ.update(SIGNALDESK_DEMO='0',SIGNALDESK_ENGINE='0',SIGNALDESK_PAPER_FIXTURES='0',SIGNALDESK_LIVE_PAPER='1')
    if a.hold_delivery:os.environ['SIGNALDESK_DELIVERY_HOLD']='1'
    os.environ.setdefault('SIGNALDESK_DB',str(root/'signaldesk.sqlite3'))
    from .process_guard import exclusive
    guard=exclusive(runtime/'live-runner.lock')
    try:guard.__enter__()
    except RuntimeError:
        print('SignalDesk is already running or starting; no duplicate was launched.',flush=True);return
    (runtime/'live-process.json').write_text(json.dumps({'root':str(root),'backend_pid':os.getpid(),'port':a.port,'command':'tools.run_live'}),encoding='utf-8')
    print(f'SignalDesk live paper research: http://127.0.0.1:{a.port}/#commodities',flush=True)
    print('Official news and provisional research delivery enabled. Predictions and trading disabled.',flush=True)
    import uvicorn
    try:uvicorn.run('server.app:app',host='127.0.0.1',port=a.port)
    finally:guard.__exit__(None,None,None)


if __name__=='__main__':main()
