"""Blind human chart-review pack generator for experimental Market Structure Intelligence.

Reuses DriftWatch's blind chart-review conventions (strictly causal charts showing ONLY
candles <= available_at, frozen dataset.json, localStorage autosave, downloadable labels.json)
so human traders can verify whether detected swing structures (HH/HL/LH/LL, BOS, CHoCH,
double top/bottom, head & shoulders, flags, contracting triangles, exhaustion) match reality.
"""
from __future__ import annotations

import hashlib
import html
import json
from collections import Counter
from pathlib import Path

from . import commodity_technical as ct, market_structure as ms

DW_ROOT = Path(__file__).resolve().parents[1]
RUNTIME = DW_ROOT / 'runtime'
BARS_DIR = RUNTIME / 'commodities-tech' / 'bars'
OUT_ROOT = RUNTIME / 'structure-review'


def render_blind_structure_chart(bars: list[dict], snap: dict, *, out_path: Path) -> Path:
    """Render a strictly blind OHLCV chart (ONLY candles <= cutoff) with confirmed causal swings."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    visible = bars[-65:] if len(bars) > 65 else bars
    offset = len(bars) - len(visible)
    fig, (ax_p, ax_v) = plt.subplots(
        2, 1, figsize=(12.5, 6.8), sharex=True,
        gridspec_kw={'height_ratios': [4.2, 1]}, layout='constrained',
    )
    try:
        fig.patch.set_facecolor('#0b1120')
        for ax in (ax_p, ax_v):
            ax.set_facecolor('#0f172a')
            ax.tick_params(colors='#cbd5e1', labelsize=8)
            for sp in ax.spines.values():
                sp.set_color('#334155')

        xs = list(range(len(visible)))
        for x, b in zip(xs, visible):
            col = '#10b981' if b['close'] >= b['open'] else '#f43f5e'
            ax_p.vlines(x, b['low'], b['high'], color=col, linewidth=1.1)
            body = abs(b['close'] - b['open'])
            if body < 1e-9:
                ax_p.hlines(b['open'], x - 0.32, x + 0.32, color=col, linewidth=1.3)
            else:
                ax_p.add_patch(Rectangle((x - 0.32, min(b['open'], b['close'])), 0.64, body, facecolor=col, edgecolor=col))
            ax_v.bar(x, b['volume'], width=0.64, color=col, alpha=0.72)

        # Plot ONLY causally confirmed swings whose confirm_idx < len(bars)
        vis_swings = []
        for s in (snap.get('recent_swings') or []):
            vx = s['idx'] - offset
            if 0 <= vx < len(visible):
                vis_swings.append((vx, s['price'], s['label'], s['kind']))
        if len(vis_swings) >= 2:
            ax_p.plot([p[0] for p in vis_swings], [p[1] for p in vis_swings], color='#38bdf8', linewidth=1.6, alpha=0.85, linestyle='-')
        for vx, pr, lbl, kind in vis_swings:
            dy = 10 if kind == 'high' else -14
            ax_p.scatter([vx], [pr], color='#facc15', s=36, zorder=8)
            ax_p.annotate(lbl, (vx, pr), xytext=(0, dy), textcoords='offset points', ha='center',
                          color='#fef08a', fontsize=8, fontweight='bold')

        # Key swing boundaries / necklines
        if snap.get('key_swing_high') is not None:
            ax_p.axhline(snap['key_swing_high'], color='#f59e0b', linestyle=':', linewidth=1.0, alpha=0.7, label=f"Swing High ({snap['key_swing_high']:,.2f})")
        if snap.get('key_swing_low') is not None:
            ax_p.axhline(snap['key_swing_low'], color='#38bdf8', linestyle=':', linewidth=1.0, alpha=0.7, label=f"Swing Low ({snap['key_swing_low']:,.2f})")
        for d in (snap.get('descriptive_structures') or [])[:1]:
            if d.get('neckline') is not None:
                ax_p.axhline(d['neckline'], color='#f43f5e', linestyle='--', linewidth=1.2, alpha=0.85, label=f"Neckline ({d['neckline']:,.2f})")

        ax_p.axvline(xs[-1], color='#818cf8', linestyle='--', linewidth=1.0, alpha=0.65)
        ax_p.legend(loc='upper left', facecolor='#1e293b', edgecolor='#475569', labelcolor='#f1f5f9', fontsize=8)
        ax_p.set_title(
            f"BLIND STRUCTURE REVIEW | {snap['contract_symbol']} ({snap['timeframe']}) | Available: {snap['available_at'][:16]} | NO FUTURE CANDLES",
            color='#f8fafc', fontsize=10.5, fontweight='bold',
        )
        step = max(1, len(visible) // 8)
        ticks = list(range(0, len(visible), step))
        if xs[-1] not in ticks:
            ticks.append(xs[-1])
        ax_v.set_xticks(ticks)
        ax_v.set_xticklabels([visible[i]['time'][5:16].replace('T', ' ') for i in ticks], rotation=22, fontsize=8)
        ax_p.grid(color='#1e293b', linestyle=':', alpha=0.7)
        ax_v.grid(color='#1e293b', linestyle=':', alpha=0.7)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(out_path, dpi=120)
    finally:
        plt.close(fig)
    return out_path


def build_structure_review_pack(pack_name: str = 'mcx-structure-v1', *, max_per_asset: int = 6) -> dict:
    """Build a blind human-review pack across NG, Crude Oil, Gold, and Silver from retained OHLCV bars."""
    pack_dir = OUT_ROOT / pack_name
    img_dir = pack_dir / 'charts'
    img_dir.mkdir(parents=True, exist_ok=True)
    contracts = ct.load_active_contracts_cached()
    cases = []
    state_counts = Counter()
    struct_counts = Counter()

    for asset, c in contracts.items():
        sym = c['symbol']
        f5 = BARS_DIR / f'{asset}_{sym}_5m.json'
        if not f5.exists():
            continue
        b5 = ct.parse_bars(json.loads(f5.read_text(encoding='utf-8'))['bars'])
        b15 = ct.resample_bars(b5, 15)
        if len(b15) < 40:
            continue

        picked = []
        prior_state = None
        for idx in range(32, len(b15) - 4):
            prefix = b15[:idx + 1]
            snap = ms.analyze_market_structure(prefix, asset=asset, contract_symbol=sym, tf_label='15m', prior_state=prior_state)
            prior_state = snap.get('structural_state')
            if snap.get('status') != 'ok':
                continue
            interesting = bool(snap['events'] or snap['descriptive_structures'])
            if not interesting:
                continue
            if picked and (idx - picked[-1][0]) < 6:
                continue
            picked.append((idx, prefix, snap))

        # Keep up to max_per_asset diverse cases (most recent + diverse structures)
        for idx, prefix, snap in picked[-max_per_asset:]:
            cid = hashlib.sha256(f"{asset}|{sym}|15m|{snap['available_at']}".encode('utf-8')).hexdigest()[:14]
            rel_img = f'charts/{asset}_{cid}.png'
            render_blind_structure_chart(prefix, snap, out_path=pack_dir / rel_img)
            state_counts[snap['structural_state']] += 1
            for d in snap['descriptive_structures']:
                struct_counts[d['structure']] += 1
            cases.append({
                'case_id': cid,
                'asset': asset,
                'symbol': sym,
                'timeframe': '15m',
                'available_at': snap['available_at'],
                'last_close': snap['last_close'],
                'atr_14': snap['atr_14'],
                'structural_state': snap['structural_state'],
                'swing_sequence': snap['swing_sequence'],
                'events': snap['events'],
                'descriptive_structures': snap['descriptive_structures'],
                'chart': rel_img,
            })

    dataset = {
        'pack_name': pack_name,
        'blind_guarantee': 'Every chart shows ONLY closed candles <= available_at; zero future bars.',
        'total_cases': len(cases),
        'state_counts': dict(state_counts),
        'descriptive_structure_counts': dict(struct_counts),
        'cases': cases,
    }
    (pack_dir / 'dataset.json').write_text(json.dumps(dataset, indent=2), encoding='utf-8')

    # Generate standalone interactive blind HTML review page with localStorage autosave + JSON export
    cards_html = []
    for i, c in enumerate(cases, 1):
        ev_str = ', '.join(e['event'] for e in c['events']) or 'none'
        ds_str = ', '.join(f"{d['structure']} ({d['stage']})" for d in c['descriptive_structures']) or 'none'
        cards_html.append(f"""
        <div class="card" data-id="{c['case_id']}">
          <div class="meta"><strong>#{i} · {html.escape(c['asset'].upper())} ({html.escape(c['symbol'])})</strong>
          <span>15m · Available: {html.escape(c['available_at'][:16])} · Close ₹{c['last_close']:,.2f} · ATR {c['atr_14']:.2f}</span></div>
          <img src="{c['chart']}" alt="Blind chart {c['case_id']}" />
          <div class="auto">Auto state: <b>{html.escape(c['structural_state'])}</b> | Swings: {html.escape(' -> '.join(c['swing_sequence']))} | Events: {html.escape(ev_str)} | Structures: {html.escape(ds_str)}</div>
          <div class="controls">
            <label>Matches human chart reading?
              <select class="agree" onchange="save('{c['case_id']}')">
                <option value="">-- select --</option>
                <option value="yes_accurate">YES — structural description matches chart</option>
                <option value="partial">PARTIAL — right bias, imperfect swings/label</option>
                <option value="no_wrong">NO — misread structure / chop</option>
              </select>
            </label>
            <label>Human label:
              <select class="hlabel" onchange="save('{c['case_id']}')">
                <option value="">-- optional --</option>
                <option value="uptrend_intact">Uptrend intact (HH/HL)</option>
                <option value="downtrend_intact">Downtrend intact (LH/LL)</option>
                <option value="trend_weakening">Trend weakening / exhaustion</option>
                <option value="bos_or_choch">BOS / Change of Character</option>
                <option value="failed_breakout">Failed breakout / trap</option>
                <option value="double_top_bottom">Double top / bottom</option>
                <option value="head_shoulders">Head &amp; shoulders</option>
                <option value="flag_or_compression">Flag / volatility compression</option>
                <option value="range_chop">Sideways / chop</option>
              </select>
            </label>
          </div>
        </div>""")

    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>DriftWatch Blind Structure Review · {html.escape(pack_name)}</title>
<style>body{{font-family:system-ui,sans-serif;background:#070b14;color:#e2e8f0;margin:0;padding:24px;}}
h1{{margin:0 0 8px}} .bar{{display:flex;gap:12px;align-items:center;margin-bottom:20px;flex-wrap:wrap}}
button{{background:#0284c7;color:#fff;border:none;padding:9px 16px;border-radius:10px;font-weight:700;cursor:pointer}}
.card{{background:#0f172a;border:1px solid #1e293b;border-radius:16px;padding:16px;margin-bottom:18px}}
.meta{{display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px;margin-bottom:10px;font-size:14px}}
img{{width:100%;max-width:1080px;border-radius:10px;border:1px solid #334155}}
.auto{{margin:10px 0;font-size:13px;color:#94a3b8}} .controls{{display:flex;gap:14px;flex-wrap:wrap}}
select{{background:#1e293b;color:#f8fafc;border:1px solid #475569;border-radius:8px;padding:6px 10px}}</style></head>
<body><h1>DriftWatch 2.0 — Blind Market Structure Review ({len(cases)} cases)</h1>
<div class="bar"><span>Strictly causal charts (NO future candles shown). Labels autosave locally.</span>
<button onclick="exportLabels()">Download labels.json</button></div>
{''.join(cards_html)}
<script>
const KEY='dw_struct_review_{pack_name}';
const data=JSON.parse(localStorage.getItem(KEY)||'{{}}');
for(const [id,v] of Object.entries(data)){{const el=document.querySelector(`[data-id="${{id}}"]`);if(el){{el.querySelector('.agree').value=v.agree||'';el.querySelector('.hlabel').value=v.hlabel||'';}}}}
function save(id){{const el=document.querySelector(`[data-id="${{id}}"]`);data[id]={{agree:el.querySelector('.agree').value,hlabel:el.querySelector('.hlabel').value,at:new Date().toISOString()}};localStorage.setItem(KEY,JSON.stringify(data));}}
function exportLabels(){{const b=new Blob([JSON.stringify(data,null,2)],{{type:'application/json'}});const a=document.createElement('a');a.href=URL.createObjectURL(b);a.download='structure_labels_{pack_name}.json';a.click();}}
</script></body></html>"""
    (pack_dir / 'index.html').write_text(page, encoding='utf-8')
    return dataset
