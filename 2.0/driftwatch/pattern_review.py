"""Extended blind human-review system for contextual chart pattern learning.

Reuses DriftWatch's existing human-review conventions (frozen dataset.json, blind
charts showing ONLY candles <= cutoff, localStorage autosave, downloadable labels.json)
and extends them with structured pattern & direction labels + difficult negatives.
Also imports existing human YES/NO/drift labels from 2.0/runtime/drift-review/.
"""
from __future__ import annotations

import hashlib
import html
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

from . import pattern_features as pf

DW_ROOT = Path(__file__).resolve().parents[1]
RUNTIME = DW_ROOT / 'runtime'
REVIEW_ROOT = RUNTIME / 'pattern-review'
LEGACY_DRIFT_REVIEW = RUNTIME / 'drift-review' / '2026-12-06'
COMMODITY_BARS_DIR = RUNTIME / 'commodities-tech' / 'bars'

LEGACY_LABEL_MAP = {
    'ongoing_up': ('drift', 'bullish'),
    'ongoing_down': ('drift', 'bearish'),
    'ended_or_reversed': ('trend_exhaustion', 'ambiguous'),
    'sideways_or_chop': ('non_pattern', 'non_pattern'),
    'fast_or_spike': ('non_pattern', 'non_pattern'),
}


def _stable_hash(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def render_blind_chart(bars: list[dict], *, symbol: str, timeframe: str, out_path: Path,
                       support: float | None = None, resistance: float | None = None) -> Path:
    """Render a strictly blind OHLCV chart containing ONLY candles <= observation cutoff."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    visible = bars[-60:] if len(bars) > 60 else bars
    if not visible:
        raise ValueError('No visible candles to render')
    fig, (ax_p, ax_v) = plt.subplots(2, 1, figsize=(12, 6.5), sharex=True,
                                     gridspec_kw={'height_ratios': [4, 1]}, layout='constrained')
    try:
        xs = list(range(len(visible)))
        for x, b in zip(xs, visible):
            col = '#16845b' if b['close'] >= b['open'] else '#c74444'
            ax_p.vlines(x, b['low'], b['high'], color=col, linewidth=1.1)
            body = abs(b['close'] - b['open'])
            if body < 1e-9:
                ax_p.hlines(b['open'], x - 0.32, x + 0.32, color=col, linewidth=1.3)
            else:
                ax_p.add_patch(Rectangle((x - 0.32, min(b['open'], b['close'])), 0.64, body,
                                         facecolor=col, edgecolor=col))
            ax_v.bar(x, b['volume'], width=0.64, color=col, alpha=0.72)

        # Highlight ONLY the observation cutoff bar on the right edge (no future bars exist!)
        ax_p.axvline(xs[-1], color='#2563eb', linestyle='--', linewidth=1.0, alpha=0.6)
        if support is not None:
            ax_p.axhline(support, color='#0ea5e9', linestyle=':', linewidth=1.1, alpha=0.75, label=f'Prior Support ({support:.2f})')
        if resistance is not None:
            ax_p.axhline(resistance, color='#f59e0b', linestyle=':', linewidth=1.1, alpha=0.75, label=f'Prior Resistance ({resistance:.2f})')
        if support is not None or resistance is not None:
            ax_p.legend(loc='upper left', fontsize=8, framealpha=0.85)

        ax_p.set_title(
            f"BLIND REVIEW | {symbol} ({timeframe}) | Cutoff: {visible[-1]['time']} | NO FUTURE CANDLES SHOWN",
            fontsize=11, fontweight='bold',
        )
        ax_p.set_ylabel('Price')
        ax_v.set_ylabel('Volume')
        step = max(1, len(visible) // 8)
        tick_idx = list(range(0, len(visible), step))
        if xs[-1] not in tick_idx:
            tick_idx.append(xs[-1])
        ax_v.set_xticks(tick_idx)
        ax_v.set_xticklabels([visible[i]['time'][5:16].replace('T', ' ') for i in tick_idx], rotation=20, fontsize=8)
        for ax in (ax_p, ax_v):
            ax.grid(alpha=0.2)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(out_path, dpi=120)
    finally:
        plt.close(fig)
    return out_path


def _parse_bar_rows(raw_rows: list) -> list[dict]:
    out = []
    for r in raw_rows:
        if isinstance(r, dict):
            dt = datetime.fromisoformat(str(r['time']))
            out.append({**r, 'dt': dt})
        elif len(r) >= 6:
            ts = str(r[0])
            out.append({
                'time': ts, 'dt': datetime.fromisoformat(ts),
                'open': float(r[1]), 'high': float(r[2]),
                'low': float(r[3]), 'close': float(r[4]), 'volume': float(r[5]),
            })
    out.sort(key=lambda x: x['dt'])
    return out


def build_commodity_review_pack(*, pack_name: str = 'mcx-contextual-v1',
                                bars_dir: Path = COMMODITY_BARS_DIR,
                                max_cases: int = 36) -> dict:
    """Create a blind human-review pack across MCX NG, Crude, Gold, Silver (patterns + hard negatives)."""
    pack_dir = REVIEW_ROOT / pack_name
    dataset_path = pack_dir / 'dataset.json'
    if dataset_path.exists():
        existing = json.loads(dataset_path.read_text(encoding='utf-8'))
        return {'status': 'existing_frozen_pack', 'pack_dir': str(pack_dir), 'cases': len(existing['cases']),
                'index': str(pack_dir / 'index.html'), 'dataset': str(dataset_path)}

    # Load 1h and 1d bars per asset for multi-timeframe causal features
    htf_by_asset = {}
    for f1d in sorted(bars_dir.glob('*_1d.json')):
        d = json.loads(f1d.read_text(encoding='utf-8'))
        htf_by_asset[d['asset']] = _parse_bar_rows(d.get('bars') or [])

    candidates = []
    for bf in sorted(bars_dir.glob('*_1h.json')):
        d = json.loads(bf.read_text(encoding='utf-8'))
        asset = d['asset']
        symbol = d['symbol']
        bars = _parse_bar_rows(d.get('bars') or [])
        htf = htf_by_asset.get(asset)
        if len(bars) < 40:
            continue
        # Step through chronologically leaving >=12 bars at the tail for outcome checking (never shown in chart!)
        for idx in range(30, len(bars) - 12, 3):
            ext = pf.extract_features(bars, idx, higher_tf_bars=htf)
            if not ext:
                continue
            det = pf.classify_deterministic(ext)
            f = ext['features']
            bucket = det['pattern']
            # Capture hard negatives explicitly: lone wick mid-range OR choppy sideways bar
            if bucket == 'non_pattern':
                if max(f['upper_wick_ratio'], f['lower_wick_ratio']) >= 0.48:
                    bucket = 'hard_neg_lone_wick'
                elif f['compression_ratio'] <= 0.45 or f['trend_r2'] <= 0.15:
                    bucket = 'hard_neg_sideways'
                else:
                    continue
            candidates.append({
                'asset': asset, 'symbol': symbol, 'timeframe': '1h',
                'bar_index': idx, 'cutoff': ext['bar_time'],
                'bucket': bucket, 'det_pattern': det['pattern'], 'det_direction': det['direction'],
                'det_stage': det['stage'], 'det_confidence': det['pattern_confidence'],
                'extracted': ext, 'bars_prefix': [[b['time'], b['open'], b['high'], b['low'], b['close'], b['volume']] for b in bars[max(0, idx - 65):idx + 1]],
            })

    # Balanced selection across assets and pattern + hard-negative buckets (deterministic hash order)
    by_bucket: dict[str, list[dict]] = {}
    for c in candidates:
        by_bucket.setdefault(c['bucket'], []).append(c)
    selected = []
    seen_cutoffs = set()
    bucket_order = [
        'resistance_rejection', 'support_rejection', 'breakout', 'breakdown',
        'retest', 'trend_exhaustion', 'drift', 'hard_neg_lone_wick', 'hard_neg_sideways',
    ]
    quota_per_bucket = max(3, max_cases // len(bucket_order))
    for bkt in bucket_order:
        pool = sorted(by_bucket.get(bkt, []), key=lambda x: _stable_hash(f"{x['symbol']}:{x['cutoff']}"))
        taken = 0
        for item in pool:
            key = (item['symbol'], item['bar_index'] // 6)
            if key in seen_cutoffs:
                continue
            seen_cutoffs.add(key)
            selected.append(item)
            taken += 1
            if taken >= quota_per_bucket or len(selected) >= max_cases:
                break
        if len(selected) >= max_cases:
            break

    # Chronological split: earliest 70% train, latest 30% holdout
    selected.sort(key=lambda x: x['cutoff'])
    split_cut = int(len(selected) * 0.70)
    cases = []
    for i, item in enumerate(selected, 1):
        cid = f"pat-{i:02d}-{_stable_hash(item['symbol'] + item['cutoff'])[:8]}"
        img_rel = f"images/{cid}.png"
        prefix_dicts = _parse_bar_rows(item['bars_prefix'])
        render_blind_chart(
            prefix_dicts, symbol=item['symbol'], timeframe=item['timeframe'],
            out_path=pack_dir / img_rel,
            support=item['extracted'].get('nearest_support'),
            resistance=item['extracted'].get('nearest_resistance'),
        )
        cases.append({
            'id': cid,
            'asset': item['asset'],
            'symbol': item['symbol'],
            'timeframe': item['timeframe'],
            'cutoff': item['cutoff'],
            'selection_bucket': item['bucket'],
            'split': 'train' if i <= split_cut else 'holdout',
            'image': img_rel,
            'features': item['extracted']['features'],
            'nearest_support': item['extracted'].get('nearest_support'),
            'nearest_resistance': item['extracted'].get('nearest_resistance'),
            'deterministic_suggestion': {
                'pattern': item['det_pattern'],
                'direction': item['det_direction'],
                'stage': item['det_stage'],
                'pattern_confidence': item['det_confidence'],
            },
        })

    payload = {
        'format_version': 2,
        'pack_name': pack_name,
        'created_at': datetime.utcnow().isoformat() + 'Z',
        'pattern_options': list(pf.PATTERN_TYPES),
        'direction_options': list(pf.DIRECTION_LABELS),
        'blind_guarantee': 'Charts show ONLY candles available up to cutoff. Detector suggestions are hidden in the HTML UI.',
        'cases': cases,
    }
    payload['dataset_id'] = _stable_hash(json.dumps(payload, sort_keys=True))
    pack_dir.mkdir(parents=True, exist_ok=True)
    dataset_path.write_text(json.dumps(payload, indent=2), encoding='utf-8')

    # Render clean blind HTML labeling page (hides deterministic_suggestion completely!)
    pat_opts = ''.join(f'<option value="{p}">{p.replace("_", " ")}</option>' for p in pf.PATTERN_TYPES)
    dir_opts = ''.join(f'<option value="{d}">{d.replace("_", " ")}</option>' for d in pf.DIRECTION_LABELS)
    cards = []
    for c in cases:
        cid = c['id']
        cards.append(
            f'<article data-case="{cid}">'
            f'<h3>{html.escape(c["symbol"])} ({c["timeframe"]}) — Cutoff: {html.escape(c["cutoff"])}</h3>'
            f'<img loading="lazy" src="{c["image"]}" alt="Blind chart at cutoff">'
            f'<div class="controls">'
            f'<label>Pattern: <select class="pat"><option value="">-- select --</option>{pat_opts}</select></label>'
            f'<label>Direction: <select class="dir"><option value="">-- select --</option>{dir_opts}</select></label>'
            f'<label><input type="checkbox" class="hardneg"> Difficult negative / failed setup</label>'
            f'<input class="notes" placeholder="Optional context: sideways chop, lone wick mid-range, failed breakout, etc.">'
            f'</div></article>'
        )

    page = f'''<!doctype html><html lang="en"><meta charset="utf-8"><title>DriftWatch 2.0 — Contextual Pattern Review</title>
<style>body{{font:15px system-ui;margin:20px;max-width:1400px;background:#0f172a;color:#e2e8f0}}
header{{position:sticky;top:0;background:#1e293b;padding:16px;border-bottom:1px solid #334155;z-index:2;border-radius:10px}}
article{{background:#1e293b;margin:20px 0;padding:18px;border-radius:12px;border:1px solid #334155}}
img{{display:block;width:100%;border-radius:8px;margin:10px 0;background:white}}
.controls{{display:flex;flex-wrap:wrap;gap:12px;align-items:center;margin-top:8px}}
select,input.notes{{background:#0f172a;color:#f8fafc;border:1px solid #475569;padding:8px 10px;border-radius:6px}}
input.notes{{flex:1;min-width:260px}}
button{{background:#2563eb;color:white;border:none;padding:10px 16px;border-radius:8px;font-weight:600;cursor:pointer}}</style>
<header><b>DriftWatch 2.0 Blind Contextual Chart Review</b>
<p>Only candles available at the cutoff are displayed. Judge the full structure (trend, S/R zone, rejection + confirmation, volume), not a single candle. Model suggestions are hidden.</p>
<button id="export">Download labels.json</button> <span id="count"></span></header>
{''.join(cards)}
<script>
const datasetId={json.dumps(payload['dataset_id'])};
function readAll(){{return [...document.querySelectorAll('article')].map(a=>({{id:a.dataset.case,pattern:a.querySelector('.pat').value||null,direction:a.querySelector('.dir').value||null,hard_negative:a.querySelector('.hardneg').checked,notes:a.querySelector('.notes').value}}));}}
function save(){{const items=readAll();try{{localStorage.setItem(datasetId,JSON.stringify(items));}}catch{{}}document.getElementById('count').textContent=items.filter(x=>x.pattern).length+' / '+items.length+' labelled';}}
try{{for(const it of JSON.parse(localStorage.getItem(datasetId)||'[]')){{const a=document.querySelector('[data-case="'+it.id+'"]');if(!a)continue;if(it.pattern)a.querySelector('.pat').value=it.pattern;if(it.direction)a.querySelector('.dir').value=it.direction;a.querySelector('.hardneg').checked=!!it.hard_negative;a.querySelector('.notes').value=it.notes||'';}}}}catch{{}}
document.addEventListener('change',save);document.addEventListener('input',save);
document.getElementById('export').onclick=()=>{{save();const u=URL.createObjectURL(new Blob([JSON.stringify({{dataset_id:datasetId,labels:readAll()}},null,2)],{{type:'application/json'}}));const a=document.createElement('a');a.href=u;a.download='labels.json';a.click();URL.revokeObjectURL(u);}};save();
</script></html>'''
    (pack_dir / 'index.html').write_text(page, encoding='utf-8')
    return {
        'status': 'created',
        'pack_dir': str(pack_dir),
        'dataset_id': payload['dataset_id'],
        'cases': len(cases),
        'buckets': dict(Counter(c['selection_bucket'] for c in cases)),
        'index': str(pack_dir / 'index.html'),
        'dataset': str(dataset_path),
    }


def load_human_labeled_examples(*, legacy_dir: Path = LEGACY_DRIFT_REVIEW,
                                review_root: Path = REVIEW_ROOT) -> list[dict]:
    """Load all verified human-labeled chart examples (both legacy DriftWatch YES/NO & new structured packs)."""
    examples = []
    # 1. Reuse existing 2.0/runtime/drift-review/2026-12-06/human-answers.json!
    ds_file = legacy_dir / 'dataset.json'
    ans_file = legacy_dir / 'human-answers.json'
    if ds_file.exists() and ans_file.exists():
        ds = json.loads(ds_file.read_text(encoding='utf-8'))
        ans = json.loads(ans_file.read_text(encoding='utf-8'))
        by_id = {c['id']: c for c in ds.get('cases', [])}
        for row in ans.get('labels', []):
            raw_lbl = row.get('label')
            if raw_lbl not in LEGACY_LABEL_MAP:
                continue
            case = by_id.get(row['id'])
            if not case:
                continue
            bars = _parse_bar_rows(case.get('context') or [])
            ext = pf.extract_features(bars)
            if not ext:
                continue
            pat, direction = LEGACY_LABEL_MAP[raw_lbl]
            examples.append({
                'id': case['id'],
                'source': 'legacy_human_review_2026_12_06',
                'asset_class': 'equity',
                'symbol': case.get('symbol'),
                'cutoff': case.get('cutoff'),
                'split': case.get('split') or 'train',
                'human_pattern': pat,
                'human_direction': direction,
                'raw_human_label': raw_lbl,
                'features': ext['features'],
                'extracted': ext,
            })

    # 2. Load any newly labeled structured pattern-review packs (labels.json alongside dataset.json)
    if review_root.exists():
        for lbl_path in sorted(review_root.glob('*/labels.json')):
            ds_path = lbl_path.parent / 'dataset.json'
            if not ds_path.exists():
                continue
            ds = json.loads(ds_path.read_text(encoding='utf-8'))
            lbl = json.loads(lbl_path.read_text(encoding='utf-8'))
            if lbl.get('dataset_id') != ds.get('dataset_id'):
                continue
            by_id = {c['id']: c for c in ds.get('cases', [])}
            for row in lbl.get('labels', []):
                pat = row.get('pattern')
                if pat not in pf.PATTERN_TYPES:
                    continue
                case = by_id.get(row['id'])
                if not case:
                    continue
                examples.append({
                    'id': case['id'],
                    'source': f"structured_review:{ds.get('pack_name')}",
                    'asset_class': 'commodity',
                    'symbol': case.get('symbol'),
                    'cutoff': case.get('cutoff'),
                    'split': case.get('split') or 'train',
                    'human_pattern': pat,
                    'human_direction': row.get('direction') or ('non_pattern' if pat == 'non_pattern' else 'ambiguous'),
                    'raw_human_label': pat,
                    'features': case['features'],
                    'extracted': {'features': case['features'], 'nearest_support': case.get('nearest_support'),
                                  'nearest_resistance': case.get('nearest_resistance')},
                })
    examples.sort(key=lambda x: str(x.get('cutoff') or ''))
    return examples
