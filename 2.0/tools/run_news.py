"""Standalone scored news alerts. No broker login or orders. Default is dry-run."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time
import os

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from driftwatch.news import NewsStore,entity_aliases,fetch_feed,score_article
from driftwatch.locking import file_lock
from driftwatch.universe import save_json
from driftwatch.delivery import upload_text


def run():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--send',action='store_true')
    parser.add_argument('--watch',action='store_true')
    parser.add_argument('--input',type=Path,help='JSON article array with timezone-aware publication/observation times')
    args=parser.parse_args()
    if args.watch and args.input: parser.error('Use --input for a single archived run')
    from dotenv import load_dotenv
    load_dotenv(ROOT/'.env')
    if args.send and any(not os.getenv(k) for k in ('TELEGRAM_BOT_TOKEN','TELEGRAM_CHAT_ID')):
        raise RuntimeError('Missing local Telegram configuration')
    cfg=json.loads((ROOT/'news-config.json').read_text())
    if not 0<cfg['min_score']<=100 or cfg['poll_seconds']<60 or not 0<cfg['max_alerts_per_cycle']<=cfg['max_alerts_per_hour']:
        raise ValueError('Invalid news limits')
    directory=ROOT/'runtime'/'news';directory.mkdir(parents=True,exist_ok=True)
    with file_lock(directory/'worker.lock'):
        stop=directory/'STOP';stop.unlink(missing_ok=True)
        store=NewsStore(directory/'news.sqlite3')
        entities=entity_aliases(cfg,ROOT/'runtime')
        state=dict(pid=os.getpid(),status='starting',send_enabled=args.send,started_at=datetime.now(timezone.utc).isoformat(),entities=len(entities),settings=cfg)
        def save():
            state['heartbeat_at']=datetime.now(timezone.utc).isoformat();save_json(directory/'latest.json',state)
        save()
        if args.send and args.watch:
            try: state['startup_message_id']=upload_text('News filter ON | usefulness 80+ | max 5/hour\nMaterial headlines only; no trade recommendations.')
            except Exception: state['telegram_error']='Startup delivery unconfirmed'
        try:
            while not stop.exists():
                state.update(status='fetching',fetched=0,eligible=0,sent=0,feed_failures=0);save()
                articles=[]
                if args.input:
                    articles=json.loads(args.input.read_text(encoding='utf-8'))
                    if not isinstance(articles,list): raise ValueError('Expected article array')
                else:
                    for query in cfg['queries']:
                        try: articles.extend(fetch_feed(query))
                        except Exception as error:
                            state['feed_failures']+=1;state['last_feed_error']=type(error).__name__
                        save()
                now=datetime.now(timezone.utc)
                scored=[]
                for article in articles:
                    decision=score_article(article,cfg,entities,now)
                    store.archive(article,decision)
                    if decision['eligible']: scored.append((article,decision))
                state.update(fetched=len(articles),eligible=len(scored),last_cycle_at=now.isoformat())
                for article,decision in sorted(scored,key=lambda pair:pair[1]['score'],reverse=True):
                    if not args.send or state['sent']>=cfg['max_alerts_per_cycle']: break
                    # Re-score at delivery time: queued stories must still be fresh.
                    delivery_now=datetime.now(timezone.utc)
                    decision=score_article(article,cfg,entities,delivery_now)
                    if not decision['eligible']: continue
                    try:
                        mid=store.deliver(article,decision,delivery_now,cfg['max_alerts_per_hour'],upload_text)
                        if mid: state['sent']+=1;state['last_message_id']=mid
                    except Exception: state['telegram_error']='Delivery unconfirmed; reservation retained'
                state['status']='degraded' if state['feed_failures'] else 'waiting' if args.watch else 'completed';save()
                print(json.dumps({k:state[k] for k in ('status','fetched','eligible','sent','feed_failures')}),flush=True)
                if not args.watch: break
                deadline=time.monotonic()+cfg['poll_seconds']
                while time.monotonic()<deadline and not stop.exists():
                    time.sleep(min(5,max(0,deadline-time.monotonic())));save()
        finally:
            store.db.close()
            if stop.exists(): state['status']='stopped';save()

if __name__=='__main__':
    try: run()
    except Exception as error:
        print('News worker stopped: '+type(error).__name__+' (raw errors omitted)',file=sys.stderr)
        sys.exit(1)
