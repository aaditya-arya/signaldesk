"""Blind visual review and human-label evaluation. Detector predictions are not truth."""
import hashlib
import html
import json
import logging
from collections import Counter
from pathlib import Path

from .charts import render_chart
from .detector import detect
from .universe import save_json

LOG=logging.getLogger(__name__)


def stable(value):
    return hashlib.sha256(value.encode()).hexdigest()


def choose_cases(pool):
    ordered = sorted(pool,key=lambda r:stable(f"{r['token']}:{r['day']}:{r['end_index']}:{r['kind']}"))
    chosen,used = [],set()
    def take(kind,count,direction=None):
        found = 0
        for row in ordered:
            key = row['token'],row['day']
            if key in used or row['kind'] != kind or (direction and row['direction'] != direction):
                continue
            chosen.append(row)
            used.add(key)
            found += 1
            if found == count:
                break
    take('candidate',10,'UP')
    take('candidate',10,'DOWN')
    remaining = 20-sum(r['kind']=='candidate' for r in chosen)
    if remaining:
        take('candidate',remaining)
    take('borderline',10)
    take('guard_rejected',10)
    if len(chosen)<40:
        for kind in ('borderline','guard_rejected'):
            if len(chosen)<40:
                take(kind,40-len(chosen))
    return sorted(chosen,key=lambda r:stable(f"review:{r['token']}:{r['day']}"))


def build_review(cfg,folder,output,pool):
    from .week import unpacked,packed
    review = output/'visual-review'
    review.mkdir(exist_ok=True)
    # Freeze the first reviewed set; subsequent rescores must not replace labels' inputs.
    dataset = review/'dataset.json'
    if dataset.exists():
        return {'status':'existing_frozen_set','index':str(review/'index.html'),'dataset':str(dataset)}
    cases = []
    for i,row in enumerate(choose_cases(pool),1):
        raw = json.loads((folder/'candles'/f"{row['token']}.json").read_text())
        end = row['end_index']
        context = raw[max(0,end-cfg['baseline']-cfg['window_max']):end]
        rows = unpacked(context)
        case_id = f'case-{i:02d}-{stable(row["token"]+row["end"])[:8]}'
        path = review/'images'/f'{case_id}.png'
        visible = [c for c in rows if str(c.time.date()) == row['day']]
        render_chart(visible,{'symbol':row['symbol']},None,path,label='UNLABELLED REVIEW - does a quiet drift end here?')
        # All days/overlapping contexts of one stock stay in one evaluation split.
        split = 'holdout' if int(stable(row['symbol'].rsplit('-',1)[0])[:8],16)%5 == 0 else 'train'
        cases.append({'id':case_id,'symbol':row['symbol'],'day':row['day'],'cutoff':row['end'],
                      'context':context,'proposal_window':row['window'],'proposal_score':row['score'],
                      'selection_bucket':row['kind'],'split':split,'image':f'images/{case_id}.png'})
        if i%10==0:
            LOG.info('Prepared %d unlabelled visual review images.',i)
    payload = {'format_version':1,'settings':cfg,'cases':cases,
               'status':'awaiting_human_labels','image_source':'temporary local rendering of actual Angel cache',
               'question':'Does a quiet directional drift of 15-30 candles end at this cutoff?',
               'warning':'Candidate/control buckets are model suggestions, not ground truth. Curated-set metrics are not market-wide precision.'}
    payload['dataset_id'] = stable(json.dumps(payload,sort_keys=True,default=str))
    save_json(dataset,payload)
    cards = []
    for case in cases:
        case_id = case['id']
        cards.append(f'<article data-case="{case_id}"><h2>{html.escape(case["symbol"])} — {html.escape(case["cutoff"])}</h2>'
                     f'<img loading="lazy" src="{case["image"]}" alt="Unlabelled real candle chart">'
                     f'<label><input type="radio" name="{case_id}" value="match"> Quiet drift</label> '
                     f'<label><input type="radio" name="{case_id}" value="no_match"> No drift</label> '
                     f'<label><input type="radio" name="{case_id}" value="unsure"> Unsure</label>'
                     '<input class="notes" placeholder="Optional: chop, spike, sustained fast trend, etc."></article>')
    page = '''<!doctype html><html lang="en"><meta charset="utf-8"><title>DriftWatch visual labels</title>
<style>body{font:16px system-ui;margin:24px;max-width:1500px;background:#f4f6f8;color:#17212d}header{position:sticky;top:0;background:white;padding:16px;z-index:1;border-bottom:1px solid #bbb}article{background:white;margin:24px 0;padding:20px;border-radius:12px}h2{font-size:18px}img{display:block;width:100%}label{display:inline-block;padding:12px}.notes{display:block;width:90%;padding:8px}button{padding:12px;font-size:16px}</style>
<header><b>Human review — no labels have been assigned.</b><p>At the final visible candle, does a quiet UP or DOWN drift lasting 15–30 candles end here? Judge both directions. Mark chop, isolated spikes and fast trends “No drift”. The images are temporary local plots of real Angel data. Scores are hidden to reduce bias.</p><button id="export">Download labels.json</button> <span id="count"></span></header>
''' + ''.join(cards) + '''<script>
const datasetId=DATASET_ID;
function labels(){return [...document.querySelectorAll('article')].map(a=>({id:a.dataset.case,label:a.querySelector('input:checked')?.value??null,notes:a.querySelector('.notes').value}));}
function save(){const items=labels();try{localStorage.setItem(datasetId,JSON.stringify(items));}catch{}document.getElementById('count').textContent=items.filter(x=>x.label).length+' / '+items.length+' reviewed';}
try{for(const item of JSON.parse(localStorage.getItem(datasetId)||'[]')){const a=document.querySelector('[data-case="'+item.id+'"]');if(a&&item.label){const r=a.querySelector('input[value="'+item.label+'"]');if(r)r.checked=true;}if(a)a.querySelector('.notes').value=item.notes||'';}}catch{}
document.addEventListener('change',save);document.addEventListener('input',save);
document.getElementById('export').onclick=()=>{save();const u=URL.createObjectURL(new Blob([JSON.stringify({dataset_id:datasetId,labels:labels()},null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=u;a.download='labels.json';a.click();URL.revokeObjectURL(u);};save();
</script></html>'''
    (review/'index.html').write_text(page.replace('DATASET_ID',json.dumps(payload['dataset_id'])),encoding='utf-8')
    return {'status':'awaiting_human_labels','cases':len(cases),'buckets':dict(Counter(c['selection_bucket'] for c in cases)),
            'index':str(review/'index.html'),'dataset':str(dataset)}


def metrics(pairs):
    tp=sum(truth and pred for truth,pred in pairs)
    fp=sum(not truth and pred for truth,pred in pairs)
    fn=sum(truth and not pred for truth,pred in pairs)
    tn=sum(not truth and not pred for truth,pred in pairs)
    precision=tp/(tp+fp) if tp+fp else None
    recall=tp/(tp+fn) if tp+fn else None
    f1=2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None
    return dict(tp=tp,fp=fp,fn=fn,tn=tn,precision=precision,recall=recall,f1=f1,count=len(pairs))


def evaluate_labels(labels_path,runtime,dataset_path=None):
    labels = json.loads(Path(labels_path).read_text())
    datasets = sorted((runtime/'week').glob('*/scored-v*/visual-review/dataset.json'))
    if dataset_path is None:
        dataset_path = next((p for p in reversed(datasets) if json.loads(p.read_text())['dataset_id']==labels.get('dataset_id')),None)
    if dataset_path is None:
        raise ValueError('No frozen dataset matches these labels.')
    dataset = json.loads(Path(dataset_path).read_text())
    if labels.get('dataset_id') != dataset['dataset_id']:
        raise ValueError('Label/dataset fingerprint mismatch.')
    by_id = {c['id']:c for c in dataset['cases']}
    labelled,seen = [],set()
    for item in labels['labels']:
        if item['id'] not in by_id or item['id'] in seen:
            raise ValueError('Unknown or duplicate case ID in label file.')
        seen.add(item['id'])
        if item['label'] not in ('match','no_match','unsure',None):
            raise ValueError('Labels must be match, no_match, unsure or null.')
        if item['label'] in ('match','no_match'):
            labelled.append((by_id[item['id']],item['label']=='match'))
    positives = sum(truth for _,truth in labelled)
    negatives = len(labelled)-positives
    result = {'dataset_id':dataset['dataset_id'],'labelled':len(labelled),'positive_labels':positives,
              'negative_labels':negatives,'target_20_each_met':positives>=20 and negatives>=20,
              'status':'evaluated' if labelled else 'needs_labels',
              'warning':'Only human-labelled cases are evaluated. This curated sample is not an estimate of market-wide precision.',
              'grid':[]}
    from .detector import detector_fingerprint
    result['detector_fingerprint']=detector_fingerprint()
    current_settings = json.loads((Path(__file__).resolve().parents[1]/'config.json').read_text())
    result['evaluated_settings'] = current_settings
    from .week import unpacked
    for colour in (.55,.60,.65):
        for threshold in (70,75,80,85):
            cfg = {**current_settings,'colour_target':colour,'min_score':threshold}
            pairs = {'train':[],'holdout':[]}
            for case,truth in labelled:
                pairs[case['split']].append((truth,detect(unpacked(case['context']),cfg) is not None))
            result['grid'].append({'colour_target':colour,'min_score':threshold,
                                   **{split:metrics(values) for split,values in pairs.items()}})
    output = Path(dataset_path).parent/'evaluation.json'
    save_json(output,result)
    print(f"Human-labelled cases: {len(labelled)}. Evaluation: {output}. No parameters automatically changed.")
    return result
