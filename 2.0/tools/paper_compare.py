"""Offline chronological paired paper replay. No credentials, APIs or orders."""
import argparse
from datetime import datetime,timedelta
import json
from pathlib import Path
import sys
from collections import Counter
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from driftwatch.detector import WindowScorer
from driftwatch.paper import wick_setup,simulate
from driftwatch.week import unpacked
from driftwatch.universe import save_json


def run(cache,output,limit=20,developing=False,early_watch=False,independent=False):
    if (output/'report.json').exists():raise ValueError('Frozen paper result exists; choose new output')
    cfg=json.loads((ROOT/'config.json').read_text());paper=json.loads((ROOT/'paper-config.json').read_text())
    if developing:
        cfg={**cfg,'window_min':8,'window_max':14}
    if early_watch:
        from driftwatch.developing import configure,detect as detect_early
        cfg=configure(cfg)
    universe_path=cache/'universe.json' if (cache/'universe.json').exists() else ROOT/'runtime'/'universe.json'
    universe=sorted([r for r in json.loads(universe_path.read_text()) if r['symbol'].endswith('-EQ')],key=lambda r:r['symbol'])[:limit]
    events=[]
    for instrument in universe:
        path=cache/'candles'/(instrument['token']+'.json')
        if not path.exists():continue
        rows=unpacked(json.loads(path.read_text()));scorer=WindowScorer(rows,cfg);seen=set()
        for end in range(cfg['baseline']+cfg['window_min'],len(rows)+1):
            day=rows[end-1].time.date()
            if day in seen:continue
            signal=detect_early(rows[:end],cfg) if early_watch else scorer.best_at(end)
            if not signal:continue
            seen.add(day)
            # First chronological passing window; never retrospective best-of-day.
            setup=wick_setup(rows[:end],signal.direction,paper)
            events.append(dict(available=signal.end+timedelta(seconds=8),symbol=instrument['symbol'],rows=rows,setup=setup,signal=signal))
    events.sort(key=lambda e:(e['available'],e['symbol']))
    results={}
    for mode in ('immediate','wick_pullback'):
        cash=paper['starting_cash'];busy_until=None;blocked_day=None;per_day=Counter();pnl_day=Counter();ledger=[]
        for event in events:
            t=event['available'];day=str(t.date())
            common=dict(symbol=event['symbol'],available_at=t.isoformat(),direction=event['signal'].direction,setup=event['setup'])
            if not independent and (blocked_day==day or busy_until and t<busy_until):
                ledger.append({**common,'status':'account_busy'});continue
            if not independent and (per_day[day]>=paper['max_trades_per_day'] or pnl_day[day]<=-paper['max_daily_loss']):
                ledger.append({**common,'status':'daily_limit'});continue
            if not event['setup']:
                ledger.append({**common,'status':'no_confirmed_wick_setup'});continue
            outcome=simulate(event['rows'],t,event['setup'],mode,paper,paper['starting_cash'] if independent else cash)
            ledger.append({**common,**outcome})
            if outcome['status']=='closed':
                busy_until=datetime.fromisoformat(outcome['exit_time'])+timedelta(minutes=5)
                cash+=outcome['net'];pnl_day[day]+=outcome['net'];per_day[day]+=1
            elif outcome['status']=='no_fill' and mode=='wick_pullback':
                busy_until=min(t+timedelta(minutes=paper['pending_expiry_minutes']),t.replace(hour=15,minute=0,second=0,microsecond=0))
            elif outcome['status'] in ('unresolved_missing_bar','open_unresolved_archive_end','ambiguous_entry_bar','missing_bar_before_fill'):
                # Unknown exposure cannot be silently replaced by another trade.
                blocked_day=day
        results[mode]=dict(starting_cash=paper['starting_cash'],ending_realized_cash=round(cash,2),
                           net_realized=round(cash-paper['starting_cash'],2),
                           statuses=dict(Counter(r['status'] for r in ledger)),ledger=ledger)
        if independent:
            results[mode].pop('ending_realized_cash')
            results[mode]['interpretation']='Summed results of independent setups, not a deployable portfolio return; capital is reused independently for each setup.'
    output.mkdir(parents=True,exist_ok=True)
    report=dict(mode='offline_paper_replay_not_live',developing_candidate=developing,early_watch=early_watch,independent_setups=independent,cache=str(cache),selected=len(universe),candidate_events=len(events),
                detector_settings=cfg,paper_settings=paper,results=results,
                note='Pilot selected from saved current-universe data, not out-of-sample validation. Unresolved/ambiguous trades have no invented P&L; ending realized cash is not final equity if exposure is unresolved. Same pivot-qualified signals used for both modes. No live forward paper engine started.')
    save_json(output/'report.json',report)
    return {mode:{k:v for k,v in r.items() if k!='ledger'} for mode,r in results.items()}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--limit',type=int,default=20)
    parser.add_argument('--developing',action='store_true',help='Unvalidated 8–14-bar timing candidate; never changes live detector')
    parser.add_argument('--early-watch',action='store_true',help='Actual 6–12-bar early profile including recent-motion checks')
    parser.add_argument('--independent',action='store_true',help='Test each first-daily setup independently; not a shared-capital portfolio')
    args=parser.parse_args()
    if args.developing and args.early_watch:parser.error('Choose one detector candidate')
    print(json.dumps(run(args.cache,args.output,args.limit,args.developing,args.early_watch,args.independent)))
