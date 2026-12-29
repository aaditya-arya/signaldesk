"""Reproduce timestamp-safe replay over acquired histories, never deliver messages."""
import json
from datetime import datetime,timezone
from pathlib import Path
from server import volume_shockers as v

out=Path('research/results/volume-shockers-2026-12-18');out.mkdir(parents=True,exist_ok=True)
state=v.snapshot();date=state['session'];by={r['ticker']:r for r in state['rows']}
caches=[json.loads(p.read_text(encoding='utf-8')) for p in (v.CACHE/'candles').glob(f'*-{date}.json')]
replays=[]
for hm in ['09:45','10:15','11:30','13:30','15:30']:
 cutoff=datetime.fromisoformat(date+'T'+hm+':00+05:30');left=[];right=[];eligible=0
 for cache in caches:
  row=by.get(cache['ticker'])
  if not row:continue
  a=v.analyse_intraday(cache['candles'],date,cutoff=cutoff)
  groups,_=v.candle_groups(cache['candles'],cutoff=cutoff)
  bars=sorted(groups.get(cutoff.date(),{}).values(),key=lambda b:b[0])
  if not bars or a['missing_bars']:continue
  eligible+=1;price=bars[-1][4];change=(price/row['previous_close']-1)*100;ratio=a['relative_volume']
  record={'ticker':row['ticker'],'price_change_pct':change,'compared_volume':a.get('volume'),'historical_equivalent_volume':a['baseline_volume'],'relative_volume':ratio,'baseline_sessions':a['baseline_sessions'],'observation_cutoff':cutoff.isoformat()}
  if change>=3 and ratio is not None and ratio>=2:left.append(record)
  elif change>0 and a['sustained']:right.append(record)
 replays.append({'cutoff':cutoff.isoformat(),'acquired_subset':len(caches),'usable_candle_grids':eligible,'left':left,'right':right})
checks={'daily_baseline_future_dates':[(r['ticker'],d) for r in state['rows'] for d in r.get('baseline_dates',[]) if d>=date],
        'replay_telegram_allowed':v.selection_predicate(delivery=True,state=state)({'ticker':state['rows'][0]['ticker']}),
        'publication_future_documents':[]}
briefs=[]
for p in (v.CACHE/'briefs').glob(f'*-{date}.json'):
 b=json.loads(p.read_text(encoding='utf-8'));briefs.append(b)
 for d in b.get('available_documents',[]):
  if d['published_at']>b['cutoff']:checks['publication_future_documents'].append(d)
v.atomic(out/'daily-snapshot.json',state)
v.atomic(out/'intraday-replay.json',{'session':date,'replays':replays,'limitation':'Acquisition prioritised end-of-day positive/shock stocks. This is a partial-coverage timestamp-safe per-security replay, not an unbiased market-wide intraday backtest. No predictive accuracy or causal attribution is claimed.'})
v.atomic(out/'leakage-checks.json',checks)
v.atomic(out/'research-briefs.json',briefs)
print(json.dumps({'coverage':state['coverage'],'replay_counts':[(r['cutoff'],len(r['left']),len(r['right'])) for r in replays],'leakage':checks,'briefs':len(briefs)},indent=2))
