"""Offline chronological timing audit and early-cutoff visual examples."""
import argparse
from datetime import timedelta
import hashlib
import json
from pathlib import Path
from statistics import median
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from driftwatch.developing import configure,detect as early
from driftwatch.detector import WindowScorer
from driftwatch.week import unpacked,packed
from driftwatch.universe import save_json
from tools.build_drift_review import coverage


def run(cache,output,limit=100):
    if (output/'report.json').exists():raise ValueError('Frozen audit exists')
    cfg=json.loads((ROOT/'config.json').read_text());aggressive=configure(cfg)
    universe=sorted([r for r in json.loads((ROOT/'runtime/universe.json').read_text()) if r['symbol'].endswith('-EQ')],key=lambda r:r['symbol'])[:limit]
    events={'confirmed':{},'early':{}};cases=[];actual=0
    for instrument in universe:
        path=cache/'candles'/(instrument['token']+'.json')
        if not path.exists():continue
        actual+=1;rows=unpacked(json.loads(path.read_text()));scorer=WindowScorer(rows,cfg)
        for end in range(aggressive['baseline']+aggressive['window_min'],len(rows)+1):
            day=rows[end-1].time.date().isoformat();key=instrument['token']+':'+day
            if key not in events['confirmed']:
                signal=scorer.best_at(end)
                if signal:events['confirmed'][key]=dict(end=signal.end.isoformat(),direction=signal.direction,minutes=signal.window*5)
            if key in events['early']:continue
            signal=early(rows[:end],aggressive)
            if not signal:continue
            events['early'][key]=dict(end=signal.end.isoformat(),direction=signal.direction,minutes=signal.window*5)
            context=packed(rows[max(0,end-aggressive['baseline']-aggressive['window_max']):end])
            session=packed([c for c in rows if c.time.date().isoformat()==day])
            cutoff=signal.end.isoformat()
            cases.append(dict(id='early-'+hashlib.sha256(key.encode()).hexdigest()[:12],symbol=instrument['symbol'],token=instrument['token'],
                              cutoff=cutoff,detected_at=None,bot_direction=None,pattern_start=signal.start.isoformat(),
                              context=context,session=session,coverage=coverage(session,day,cutoff),split='train',
                              prediction=dict(label='ongoing_'+signal.direction.lower(),score=signal.score,start=signal.start.isoformat()),
                              experimental=True,candidate_direction=signal.direction))
    from datetime import datetime
    paired=[];opposite=0
    for key,a in events['early'].items():
        b=events['confirmed'].get(key)
        if b:
            if a['direction']==b['direction']:paired.append((datetime.fromisoformat(b['end'])-datetime.fromisoformat(a['end'])).total_seconds()/60)
            else:opposite+=1
    report=dict(actual_stocks=actual,confirmed_stock_days=len(events['confirmed']),early_stock_days=len(events['early']),
                paired_same_direction=len(paired),paired_opposite_direction=opposite,
                median_minutes_earlier=median(paired) if paired else None,
                earlier_count=sum(v>0 for v in paired),same_time_count=sum(v==0 for v in paired),later_count=sum(v<0 for v in paired),
                median_early_pattern_minutes=median(v['minutes'] for v in events['early'].values()) if events['early'] else None,
                settings=aggressive,events=events,note='Timing audit only. Earlier/more alerts do not establish better pattern precision or profitable entries. First available causal prefix, current-universe sample.')
    output.mkdir(parents=True,exist_ok=True);save_json(output/'report.json',report)
    cases=sorted(cases,key=lambda c:hashlib.sha256(c['id'].encode()).hexdigest())[:24]
    data=dict(format_version=2,settings=aggressive,cases=cases,review_type='early_candidate_diagnostic',volume_role='ignored_for_human_pattern_labels')
    data['dataset_id']=hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest();save_json(output/'dataset.json',data)
    public={**data,'cases':[{**{k:v for k,v in c.items() if k!='context'},'evaluation_ready':True} for c in cases]}
    page=(ROOT/'tools/drift_review_template.html').read_text(encoding='utf-8')
    page=page.replace('<header><h1>','<header><p class="gap"><b>EARLY WATCH EXPERIMENT</b> — 6–12-bar developing candidates, not recorded live entries. Judge whether a drift is forming at the blue boundary, not what happens afterward.</p><h1>',1)
    page=page.replace('Was the drift still moving when the bot detected it?','Is a drift forming at the blue marker?')
    (output/'index.html').write_text(page.replace('__DATA__',json.dumps(public).replace('<','\\u003c')),encoding='utf-8')
    return {k:v for k,v in report.items() if k not in ('events','settings')}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache',type=Path,default=ROOT/'runtime/week/2026-11-16_2026-11-20')
    parser.add_argument('--output',type=Path,default=ROOT/'runtime/early-watch/2026-12-06')
    parser.add_argument('--limit',type=int,default=100)
    a=parser.parse_args();print(json.dumps(run(a.cache,a.output,a.limit)))
