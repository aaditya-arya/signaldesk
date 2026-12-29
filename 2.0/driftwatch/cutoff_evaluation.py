"""Evaluate human six-category cutoff labels without using future candles."""
import hashlib
import json
from datetime import datetime,timedelta
from .detector import Candle,detect

LABELS={'ongoing_up','ongoing_down','ended_or_reversed','sideways_or_chop','fast_or_spike','unsure'}


def prediction(rows,cutoff,cfg):
    end=datetime.fromisoformat(cutoff)
    selected=[Candle(datetime.fromisoformat(r[0]),*map(float,r[1:6])) for r in rows
              if datetime.fromisoformat(r[0])+timedelta(minutes=5)<=end]
    if not selected or selected[-1].time+timedelta(minutes=5)!=end:
        return dict(label='unavailable',reason='No actual final candle at decision cutoff')
    if len(selected)<cfg['baseline']+cfg['window_min']:
        return dict(label='unavailable',reason='Insufficient archived baseline/pattern history')
    result=detect(selected,cfg)
    return dict(label='ongoing_'+result.direction.lower() if result else 'no_signal',
                start=result.start.isoformat() if result else None,score=result.score if result else None)


def evaluate(dataset,answers):
    if answers.get('dataset_id')!=dataset['dataset_id']: raise ValueError('Answers belong to a different review set')
    if answers.get('format_version')!=2: raise ValueError('Expected six-category answers (format_version 2)')
    cases={c['id']:c for c in dataset['cases'] if c.get('split','train')=='train'}
    seen=set();counts=dict(tp=0,fp=0,fn=0,tn=0,direction_correct=0,direction_wrong=0,unsure=0,unlabelled=0,hindsight=0,unavailable=0)
    comparisons=[];excluded=[]
    for row in answers['labels']:
        key=row['id'];label=row.get('label')
        if key not in cases or key in seen: raise ValueError('Unknown or duplicate review case')
        seen.add(key)
        if label is not None and label not in LABELS: raise ValueError('Unknown label category')
        if not label: counts['unlabelled']+=1;continue
        if label=='unsure': counts['unsure']+=1;continue
        if row.get('hindsight'): counts['hindsight']+=1;continue
        case=cases[key]
        if 'context' in case and 'settings' in dataset and len(case['context'])<dataset['settings']['baseline']+dataset['settings']['window_min']:
            counts['insufficient_history']=counts.get('insufficient_history',0)+1
            excluded.append(dict(id=key,symbol=case['symbol'],human=label,reason='insufficient_archived_history'))
            continue
        pred=case.get('prediction') or prediction(case.get('context',[]),case['cutoff'],dataset['settings'])
        if pred['label']=='unavailable': counts['unavailable']+=1;continue
        actual=label.startswith('ongoing_');positive=pred['label'].startswith('ongoing_')
        outcome='tp' if actual and positive else 'fn' if actual else 'fp' if positive else 'tn'
        counts[outcome]+=1
        if actual and positive: counts['direction_correct' if label==pred['label'] else 'direction_wrong']+=1
        comparisons.append(dict(id=key,symbol=case['symbol'],cutoff=case['cutoff'],human=label,bot=pred['label'],outcome=outcome))
    counts['unlabelled']+=len(cases)-len(seen)
    ratio=lambda a,b:a/b if b else None
    result=dict(dataset_id=dataset['dataset_id'],counts=counts,comparisons=comparisons,excluded_cases=excluded,
                precision=ratio(counts['tp'],counts['tp']+counts['fp']),recall=ratio(counts['tp'],counts['tp']+counts['fn']),
                direction_accuracy=ratio(counts['direction_correct'],counts['tp']),
                note='Diagnostic sample; bot markers visible. Unsure/hindsight/unavailable excluded. Not a blinded or whole-market accuracy estimate.')
    if (dataset.get('review_type')=='diagnostic_marked' and not any(cases[c['id']].get('detected_at') is None for c in comparisons)) or (dataset.get('review_type')=='early_candidate_diagnostic'):
        result['recall']=None
        result['recall_note']='No independently sampled usable non-alert cutoffs; recall cannot be established from alert-selected examples.'
    return result
