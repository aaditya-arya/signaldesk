"""Prepare blind, price-only labels from saved Angel data. No API or detector tuning."""
import argparse
from collections import Counter
from datetime import datetime, timedelta
import hashlib
import json
from math import isfinite
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
IST = ZoneInfo('Asia/Kolkata')
DEFINITION = (
    'A sustained upward or downward staircase over 15–30 completed five-minute '
    'candles, allowing small pullbacks and mixed colours, with progress spread '
    'across the window. It must still be moving in that direction at the cutoff. '
    'Short pauses are allowed; a sustained reversal, longer stall, or move '
    'dominated by one or two candles does not count. Ignore volume entirely.'
)
LABELS = ('ongoing_up', 'ongoing_down', 'ended_or_reversed', 'sideways_or_chop',
          'fast_or_spike', 'unsure')


def digest(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding='utf-8')


def trim(rows, cutoff):
    """Only real, completed, ordered five-minute candles; never fill missing bars."""
    end = datetime.fromisoformat(cutoff)
    result = []
    previous = None
    for row in rows:
        stamp = datetime.fromisoformat(row[0])
        if stamp.tzinfo is None or stamp.utcoffset() is None:
            raise ValueError('Naive candle timestamp')
        if stamp + timedelta(minutes=5) > end:
            continue
        if previous is not None and stamp <= previous:
            raise ValueError('Unordered or duplicate candles')
        if stamp.second or stamp.microsecond or stamp.minute % 5:
            raise ValueError('Off-grid candle')
        local = stamp.astimezone(IST)
        if local.weekday() > 4 or not '09:15' <= local.strftime('%H:%M') < '15:30':
            raise ValueError('Candle outside regular cash session')
        if not all(isfinite(float(v)) for v in row[1:6]):
            raise ValueError('Non-finite candle')
        o, h, l, c = map(float, row[1:5])
        if min(o, h, l, c) <= 0 or h < max(o, c) or l > min(o, c):
            raise ValueError('Invalid OHLC')
        result.append(row)
        previous = stamp
    if not result or datetime.fromisoformat(result[-1][0]) + timedelta(minutes=5) != end:
        raise ValueError('No actual candle closes at cutoff')
    return result[-50:]


def case(symbol, token, cutoff, rows, source, bucket, split):
    cutoff = datetime.fromisoformat(cutoff).isoformat()
    context = trim(rows, cutoff)
    key = f'{symbol}:{cutoff}'
    return dict(id='cutoff-' + digest(key)[:12], symbol=symbol, token=str(token),
                cutoff=cutoff, context=context, source=source,
                selection_bucket=bucket, split=split)


def strata(rows):
    """Past-only sampling proxies, never human truth or detector predictions."""
    bars = rows[-24:]
    closes = [float(c[4]) for c in bars]
    changes = [b-a for a, b in zip([float(bars[0][1])] + closes[:-1], closes)]
    net = closes[-1] - float(bars[0][1])
    before = closes[-7] - float(bars[0][1])
    tail = closes[-1] - closes[-7]
    pct = 100 * net / float(bars[0][1])
    efficiency = abs(net) / max(sum(map(abs, changes)), 1e-12)
    top_two = sum(sorted(map(abs, changes))[-2:]) / max(abs(net), 1e-12)
    found = []
    if abs(pct) < .4 and efficiency < .18:
        found.append('sideways_proxy')
    if abs(before) / float(bars[0][1]) > .004:
        if abs(tail) < .15 * abs(before):
            found.append('stalled_tail_proxy')
        if before * tail < 0 and abs(tail) > .3 * abs(before):
            found.append('reversed_tail_proxy')
    if .5 < abs(pct) < 4 and efficiency > .5 and top_two < .5 and net * tail > 0:
        found.append('distributed_up_proxy' if net > 0 else 'distributed_down_proxy')
    if abs(pct) > .4 and top_two > .65:
        found.append('large_steps_proxy')
    return found + ['ordinary_sample']


def build(runtime, output):
    if (output/'dataset.json').exists():
        raise ValueError('Frozen pack already exists; choose a new output directory.')
    output.mkdir(parents=True, exist_ok=True)
    cases, used_symbols, keys = [], set(), set()
    for path in sorted((runtime/'live').glob('*/cases/*.json')):
        record = read(path)
        row = case(record['symbol'], record['token'], record['signal']['end'],
                   record['candles'], str(path.relative_to(runtime)),
                   'recorded_broker_confirmation', 'train')
        if row['id'] in keys:
            continue
        keys.add(row['id'])
        used_symbols.add(row['symbol'].rsplit('-', 1)[0])
        cases.append(row)

    # Prior visible review symbols cannot become purportedly untouched holdout.
    previously_visible = set(used_symbols)
    for path in (runtime/'week').glob('*/scored-v*/visual-review/dataset.json'):
        previously_visible.update(c['symbol'].rsplit('-', 1)[0] for c in read(path)['cases'])
    buckets = ['sideways_proxy', 'stalled_tail_proxy', 'reversed_tail_proxy',
               'distributed_up_proxy', 'distributed_down_proxy', 'large_steps_proxy']
    quotas = {'train': Counter({**dict.fromkeys(buckets, 2), 'ordinary_sample': 2}),
              'holdout': Counter({**dict.fromkeys(buckets, 3), 'ordinary_sample': 2})}
    counts = {split: Counter() for split in quotas}
    instruments = sorted(read(runtime/'universe.json'), key=lambda r:digest('cutoff-pack:' + r['token']))
    folders = sorted((runtime/'week').glob('*_*'))
    if not folders:
        raise ValueError('No weekly broker cache for controls.')
    folder = folders[-1]
    days = read(folder/'summary.json')['days']
    for instrument in instruments:
        symbol = instrument['symbol'].rsplit('-', 1)[0]
        if symbol in used_symbols:
            continue
        path = folder/'candles'/f"{instrument['token']}.json"
        if not path.exists():
            continue
        raw = read(path)
        slots = [(day, clock) for day in days for clock in ('11:15', '12:00', '13:00', '14:00', '15:00')]
        slots.sort(key=lambda item:digest(f'{symbol}:{item}'))
        selected = False
        for day, clock in slots:
            cutoff = f'{day}T{clock}:00+05:30'
            try:
                context = trim(raw, cutoff)
            except ValueError:
                continue
            recent = [r for r in context if r[0][:10] == day][-24:]
            if len(context) < 44 or len(recent) < 24:
                continue
            # Controls require a full current-session pattern, without hidden fills.
            if any(datetime.fromisoformat(b[0])-datetime.fromisoformat(a[0]) != timedelta(minutes=5)
                   for a, b in zip(recent, recent[1:])):
                continue
            possible = strata(recent)
            for split in ('holdout', 'train'):
                if split == 'holdout' and symbol in previously_visible:
                    continue
                bucket = next((b for b in possible if counts[split][b] < quotas[split][b]), None)
                if bucket:
                    cases.append(case(instrument['symbol'], instrument['token'], cutoff, context,
                                      str(path.relative_to(runtime)), bucket, split))
                    counts[split][bucket] += 1
                    used_symbols.add(symbol)
                    selected = True
                    break
            if selected:
                break
        if all(counts[s] == quotas[s] for s in quotas):
            break

    if any(counts[s] != quotas[s] for s in quotas):
        raise ValueError('Insufficient real controls for the predefined sampling quotas.')
    cases.sort(key=lambda c:digest('display:' + c['id']))
    dataset = dict(format_version=2, question='Is the drift ongoing at this exact cutoff?',
                   definition=DEFINITION, volume_role='ignored_for_human_pattern_labels',
                   recency_hypothesis=dict(last_candles=6, fresh_extreme_within=3,
                                           status='unvalidated; not an annotation requirement'),
                   labels=list(LABELS), cases=cases,
                   note='No model suggestions are ground truth. No future candles or returns are supplied.')
    dataset['dataset_id'] = digest(json.dumps(dataset, sort_keys=True, ensure_ascii=False))
    save(output/'dataset.json', dataset)
    train = [c for c in cases if c['split'] == 'train']
    holdout = [c for c in cases if c['split'] == 'holdout']
    save(output/'holdout'/'reserved.json', dict(dataset_id=dataset['dataset_id'], cases=holdout,
                                              status='reserved; no evaluation page or metrics'))
    public = [dict(id=c['id'], symbol=c['symbol'], cutoff=c['cutoff'],
                   # Do not send volumes, source buckets, predictions or holdout to the UI.
                   candles=[r[:5] for r in c['context']]) for c in train]
    page = PAGE.replace('__PAYLOAD__', json.dumps(dict(dataset_id=dataset['dataset_id'], cases=public,
                                                      definition=DEFINITION), ensure_ascii=False).replace('<', '\\u003c'))
    (output/'index.html').write_text(page, encoding='utf-8')
    manifest = dict(status='awaiting_human_labels', dataset_id=dataset['dataset_id'],
                    train_cases=len(train), reserved_holdout_cases=len(holdout),
                    recorded_live_cases=sum(c['selection_bucket']=='recorded_broker_confirmation' for c in train),
                    controls={s:dict(v) for s,v in counts.items()},
                    detector_sha256=hashlib.sha256((ROOT/'driftwatch/detector.py').read_bytes()).hexdigest(),
                    config_sha256=hashlib.sha256((ROOT/'config.json').read_bytes()).hexdigest(),
                    volume_role='ignored_for_human_pattern_labels', metrics=None)
    save(output/'manifest.json', manifest)
    (output/'READ_ME.txt').write_text(PROTOCOL, encoding='utf-8')
    return manifest


PAGE = r'''<!doctype html><html lang="en"><meta charset="utf-8"><title>Label ongoing drifts at the cutoff</title>
<style>body{font:16px system-ui;background:#f3f5f7;color:#152333;margin:24px auto;max-width:1250px;padding:0 16px}header,article{background:white;padding:20px;border-radius:12px;margin-bottom:24px}header{position:sticky;top:0;z-index:2;border-bottom:2px solid #b8c8d4}h1{font-size:22px}h2{font-size:18px}canvas{width:100%;height:360px}label{display:inline-block;padding:10px}textarea{display:block;box-sizing:border-box;width:100%;margin-top:10px;padding:10px}button{padding:10px;font-size:16px}p{line-height:1.45}.muted{color:#536879}#progress{margin-left:18px}</style>
<header><h1>Is a slow drift still moving at the right edge?</h1><p id="definition"></p><p class="muted">Historical decision windows, not a live full-day chart. Each chart ends at its own cutoff; a cutoff of 11:55 includes candles opening through 11:50. The time axis shows candle OPEN times in IST. Future candles, volume, scores and sampling categories are hidden. Local drawings of saved Angel data; not TradingView screenshots. Judge the shape without mechanically applying six/three-bar rules.</p><button id="export">Download training labels</button><span id="progress"></span></header><main></main>
<script>
const data=__PAYLOAD__;
document.getElementById('definition').textContent=data.definition;
const options=[['ongoing_up','Ongoing UP'],['ongoing_down','Ongoing DOWN'],['ended_or_reversed','Drift ended / reversed'],['sideways_or_chop','Sideways / chop'],['fast_or_spike','Fast move / spike'],['unsure','Unsure']];
let stored={};try{stored=JSON.parse(localStorage.getItem(data.dataset_id)||'{}')}catch{}
for(const item of data.cases){const a=document.createElement('article');a.dataset.id=item.id;
const h=document.createElement('h2');h.textContent=item.symbol+' | decision cutoff '+item.cutoff.replace('T',' ').replace('+05:30',' IST');a.append(h);
const p=document.createElement('p');p.className='muted';const sessionBars=item.candles.filter(b=>b[0].slice(0,10)===item.cutoff.slice(0,10));const openingVisible=sessionBars.some(b=>b[0].slice(11,16)==='09:15');p.textContent=item.candles.length+' saved candles shown. Current-session context starts '+sessionBars[0][0].slice(11,16)+' IST. 09:15 opening candle: '+(openingVisible?'included and labelled.':'outside this saved window; not evidence that Angel omitted it.')+' Final bar opens '+item.candles.at(-1)[0].slice(11,16)+' IST. No future candles or filled gaps.';a.append(p);
const canvas=document.createElement('canvas');canvas.width=1200;canvas.height=360;a.append(canvas);
for(const [value,text] of options){const label=document.createElement('label'),input=document.createElement('input');input.type='radio';input.name=item.id;input.value=value;input.checked=stored[item.id]?.label===value;label.append(input,document.createTextNode(text));a.append(label)}
const notes=document.createElement('textarea');notes.placeholder='Optional: where does the drift start, and what happens near the cutoff?';notes.value=stored[item.id]?.notes||'';a.append(notes);document.querySelector('main').append(a);
const ctx=canvas.getContext('2d'),bars=item.candles,min=Math.min(...bars.map(b=>b[3])),max=Math.max(...bars.map(b=>b[2])),span=Math.max(max-min,.01),L=70,R=1110,T=22,B=300;
const time=bars.map(b=>Date.parse(b[0]));const xs=[0];for(let i=1;i<bars.length;i++){const dayChanged=bars[i][0].slice(0,10)!==bars[i-1][0].slice(0,10);xs.push(xs.at(-1)+(dayChanged?2:(time[i]-time[i-1])/300000))}
const x=i=>L+(xs[i]+.5)/(xs.at(-1)+1)*(R-L),y=v=>B-(v-min+span*.08)/(span*1.16)*(B-T),w=Math.min(13,(R-L)/(xs.at(-1)+1)*.65);
ctx.font='13px system-ui';for(let i=0;i<5;i++){const v=min+span*i/4;ctx.strokeStyle='#dde4eb';ctx.beginPath();ctx.moveTo(L,y(v));ctx.lineTo(R,y(v));ctx.stroke();ctx.fillStyle='#536879';ctx.fillText(v.toFixed(2),4,y(v)+4)}
for(let i=0;i<bars.length;i++){const [stamp,o,h,l,c]=bars[i];ctx.strokeStyle=ctx.fillStyle=c>=o?'#087f5b':'#c63e48';ctx.beginPath();ctx.moveTo(x(i),y(h));ctx.lineTo(x(i),y(l));ctx.stroke();ctx.fillRect(x(i)-w/2,Math.min(y(o),y(c)),w,Math.max(1,Math.abs(y(o)-y(c))));
const firstOfDay=i===0||stamp.slice(0,10)!==bars[i-1][0].slice(0,10);const clock=stamp.slice(11,16);const regular=(clock.endsWith(':00')||clock.endsWith(':30'))&&bars.length-1-i>=3;
if(firstOfDay||clock==='09:15'||i===bars.length-1||regular){ctx.fillStyle=clock==='09:15'?'#0f406b':'#536879';ctx.fillText(clock,x(i)-16,323)}
if(firstOfDay){ctx.fillStyle='#536879';ctx.fillText(stamp.slice(5,10),x(i)-15,345);if(i>0){ctx.save();ctx.setLineDash([3,4]);ctx.strokeStyle='#9bb3c7';ctx.beginPath();ctx.moveTo((x(i)+x(i-1))/2,T);ctx.lineTo((x(i)+x(i-1))/2,B);ctx.stroke();ctx.restore()}}}
ctx.strokeStyle='#0f406b';ctx.setLineDash([4,4]);ctx.beginPath();ctx.moveTo(R+15,T);ctx.lineTo(R+15,B);ctx.stroke();ctx.setLineDash([]);ctx.fillStyle='#0f406b';ctx.fillText('cutoff',R+22,T+8);
}
function values(){return [...document.querySelectorAll('article')].map(a=>({id:a.dataset.id,label:a.querySelector('input:checked')?.value??null,notes:a.querySelector('textarea').value}))}
function save(){const labels=values();try{localStorage.setItem(data.dataset_id,JSON.stringify(Object.fromEntries(labels.map(x=>[x.id,x]))))}catch{}document.getElementById('progress').textContent=labels.filter(x=>x.label).length+' / '+labels.length+' labelled'}
document.addEventListener('change',save);document.addEventListener('input',save);save();
document.getElementById('export').onclick=()=>{save();const result={format_version:2,dataset_id:data.dataset_id,split:'train',volume_role:'ignored_for_human_pattern_labels',labels:values()};const url=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='cutoff-training-labels.json';a.click();URL.revokeObjectURL(url)};
</script></html>'''

PROTOCOL = '''Open index.html and label price shape at each exact cutoff. Ignore volume.
The holdout is reserved; do not inspect its cases while choosing rules.
Export cutoff-training-labels.json when finished. Unsure and unlabelled are not negatives.
No labels, precision/recall, profitability claims or recency thresholds are inferred.

Next, after human training labels exist:
1. Fix the meaning of positive: ongoing_up / ongoing_down, with direction checked.
2. Compare frozen v5 against a separate offline six-candle / three-candle hypothesis.
   Define tail progress from close[t-6] to close[t], and a new directional closing
   extreme within the last three completed bars relative to earlier bars in the
   candidate window. Specify ties and short pauses before evaluating.
3. Report training confusion counts, false positives and false negatives with times.
   Volume is ignored by labels. Frozen v5 still uses volume; report those mismatches
   separately rather than silently changing its rules.
4. Lock the candidate before revealing and labelling the symbol-disjoint holdout.
   Evaluate holdout once; do not run a threshold grid on it.
5. For first-eligible-alert replay, walk each stock/session chronologically with
   only then-available candles and actual cooldown/freshness settings. Do not pick
   the highest-scoring window later in the day. Live case snapshots are truncated
   at their recorded cutoffs and cannot establish when a signal first became eligible.
   Use full cached sessions for that replay and show first-alert cutoffs for labelling.
6. Data completeness, visual recognition and trading outcomes are separate reports.
   Earliest eligibility depends on available current-session candles, not a fixed clock.

Controls are sampled by past-only price proxies for variety, not known YES/NO.
This enriched sample cannot estimate market-wide precision or alert frequency.
Holdout symbols exclude the earlier visible review pool and this pack's training
symbols; there is no claim that the user has never seen these stocks elsewhere.
Source files are saved broker data, not sampled quote bars. No API or messages used.
'''


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime', type=Path, default=ROOT/'runtime')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.runtime, args.output), indent=2))
