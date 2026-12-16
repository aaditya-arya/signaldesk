"""DriftWatch 2.0 — Frozen 3-Version Parallel Shadow Detector Evaluator.

Preserves and runs all three frozen detector specifications side by side on shared
incoming MCX market data (ZERO extra SmartAPI calls, ZERO duplicate Telegram alerts):

  1. v1_early_forming        (spec v1.0-frozen-2026-12-16):
     Original forming-candle early detector (includes currently forming 5m/15m/1h/1d bars,
     original additive strength formula). Shadow-only; records exact point-in-time
     observations BEFORE future candles occur.
  2. v2_closed_baseline      (spec v2.0-frozen-2026-12-16):
     Intermediate strictly closed-candle detector (closed bars only + fast closed 5m_vs_15m,
     without latest anti-dead-cat-bounce / reclaimed-1h / live-price contradiction guards).
     Shadow-only comparison baseline.
  3. v3_contextual_production (spec v3.0-frozen-2026-12-16):
     Latest contextual production detector (closed bars + anti-dead-cat-bounce + reclaimed-1h
     expiry + de-correlated MTF conflict cap + live-price contradiction guard).

All observations are frozen immutably into detector_comparison.sqlite3 BEFORE subsequent
price movement occurs and evaluated prospectively per (detector_version, asset) across
+15m, +30m, +60m, +120m horizons with MFE, MAE, matched trend-continuation baselines,
and estimated MCX round-trip costs.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import math
import sqlite3
import statistics
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

DW_ROOT = Path(__file__).resolve().parents[1]
COMPARISON_DB = DW_ROOT / 'runtime' / 'commodities-tech' / 'detector_comparison.sqlite3'
IST = ZoneInfo('Asia/Kolkata')

FROZEN_SPECS = {
    'v1_early_forming': {
        'spec_version': 'v1.0-frozen-2026-12-16',
        'role': 'experimental_shadow_early_forming',
        'uses_forming_candles': True,
        'sends_telegram': False,
        'description': 'Original forming-candle detector (additive multi-TF score, no dead-cat-bounce or reclaimed-1h filter).',
    },
    'v2_closed_baseline': {
        'spec_version': 'v2.0-frozen-2026-12-16',
        'role': 'shadow_comparison_closed_baseline',
        'uses_forming_candles': False,
        'sends_telegram': False,
        'description': 'Intermediate strictly closed-candle detector (includes 5m_vs_15m, without latest contextual restrictions).',
    },
    'v3_contextual_production': {
        'spec_version': 'v3.0-frozen-2026-12-16',
        'role': 'production_contextual_detector',
        'uses_forming_candles': False,
        'sends_telegram': True,
        'description': 'Latest contextual detector (strict closed bars + dead-cat-bounce guard + reclaimed-1h expiry + MTF conflict cap + live-price check).',
    },
    'v4_market_structure_shadow': {
        'spec_version': 'v4.0-structure-shadow-2026-12-16',
        'role': 'experimental_shadow_market_structure',
        'uses_forming_candles': False,
        'sends_telegram': False,
        'description': 'Causal ATR-normalized market-structure state & swing-event detector (BOS, CHoCH, failed breakout reclaim, neckline breaks). Shadow-only.',
    },
    'baseline_trend_follow': {
        'spec_version': 'baseline-trend-2026-12-16',
        'role': 'shadow_simple_trend_baseline',
        'uses_forming_candles': False,
        'sends_telegram': False,
        'description': 'Simple ATR-normalized trend continuation baseline (20-bar net move >= 1.5*ATR + close on trend side of 20-bar SMA). Shadow benchmark.',
    },
}


@contextlib.contextmanager
def _connect(db_path: Path = COMPARISON_DB):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=20.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute('PRAGMA journal_mode=WAL')
        with conn:
            yield conn
    finally:
        conn.close()


def initialize(db_path: Path = COMPARISON_DB) -> None:
    with _connect(db_path) as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS detector_observations(
                obs_id TEXT PRIMARY KEY,
                observed_at TEXT NOT NULL,
                detector_version TEXT NOT NULL,
                spec_version TEXT NOT NULL,
                asset TEXT NOT NULL,
                contract_symbol TEXT NOT NULL,
                direction TEXT NOT NULL,
                strength REAL NOT NULL,
                alert_worthy INTEGER NOT NULL,
                entry_price REAL,
                obs_bar_time TEXT,
                prior_30m_ret_pct REAL,
                atr_pct REAL,
                signals_json TEXT NOT NULL,
                outcome_status TEXT NOT NULL DEFAULT 'pending',
                payload_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS do_ver_asset ON detector_observations(detector_version, asset, observed_at DESC);
            CREATE INDEX IF NOT EXISTS do_status ON detector_observations(outcome_status, observed_at ASC);

            CREATE TABLE IF NOT EXISTS detector_outcomes(
                obs_id TEXT PRIMARY KEY,
                evaluated_at TEXT NOT NULL,
                detector_version TEXT NOT NULL,
                asset TEXT NOT NULL,
                contract_symbol TEXT NOT NULL,
                direction TEXT NOT NULL,
                entry_price REAL NOT NULL,
                ret_15m_signed_pct REAL,
                ret_30m_signed_pct REAL,
                ret_60m_signed_pct REAL,
                ret_120m_signed_pct REAL,
                mfe_60m_pct REAL,
                mae_60m_pct REAL,
                cost_pct REAL NOT NULL,
                net_30m_after_cost_pct REAL,
                net_60m_after_cost_pct REAL,
                matched_baseline_30m_pct REAL,
                status TEXT NOT NULL,
                payload_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS dout_ver_asset ON detector_outcomes(detector_version, asset);
        """)


def _analyze_tf_raw_legacy(bars: list[dict], tf_label: str) -> dict:
    """Frozen legacy per-TF numerical breakout/retest/trend check (without anti-dead-cat-bounce filter)."""
    from driftwatch import commodity_technical as ct
    import numpy as np
    n = len(bars)
    if n < 10:
        return {'status': 'insufficient_bars', 'timeframe': tf_label}
    closes = np.array([b['close'] for b in bars], dtype=float)
    vols = np.array([b['volume'] for b in bars], dtype=float)
    _, atr_val, atr_pct = ct.compute_atr(bars, period=14)
    base_vols = vols[max(0, n - 25):max(1, n - 5)] if n > 10 else vols[:-1]
    med_vol = float(np.median(base_vols[base_vols > 0])) if np.any(base_vols > 0) else 0.0
    rvol_last = round(float(vols[-1] / med_vol), 2) if med_vol > 0 else None
    rvol_5 = round(float(np.mean(vols[-5:]) / med_vol), 2) if med_vol > 0 else None
    w = min(20, n)
    w_closes = closes[-w:]
    net_move = round(float((w_closes[-1] / w_closes[0] - 1.0) * 100.0), 3)
    diffs = np.diff(w_closes)
    travelled = float(np.sum(np.abs(diffs)))
    eff = abs(w_closes[-1] - w_closes[0]) / travelled if travelled > 0 else 0.0
    x = np.arange(w, dtype=float)
    corr = float(np.corrcoef(x, w_closes)[0, 1]) if np.std(w_closes) > 0 else 0.0
    tp = round(min(1.0, 0.5 * eff + 0.5 * (corr * corr if math.isfinite(corr) else 0.0)), 3)
    tdir = 'up' if net_move > 0.25 else ('down' if net_move < -0.25 else 'flat')

    sr_prior = ct.detect_support_resistance(bars[:-1], atr_val, lookback=80, swing=2)
    sr_now = ct.detect_support_resistance(bars, atr_val, lookback=80, swing=2)
    lc, pc = float(closes[-1]), float(closes[-2])
    br = None
    rt = None
    res, sup = sr_prior.get('nearest_resistance'), sr_prior.get('nearest_support')
    if res and lc > res['level'] and pc <= res['level'] * 1.001:
        br = {'type': 'breakout_up', 'level': res['level'], 'volume_confirmed': bool((rvol_last or 0) >= 1.3 or (rvol_5 or 0) >= 1.25)}
    elif sup and lc < sup['level'] and pc >= sup['level'] * 0.999:
        br = {'type': 'breakout_down', 'level': sup['level'], 'volume_confirmed': bool((rvol_last or 0) >= 1.3 or (rvol_5 or 0) >= 1.25)}
    if not br and atr_val and n >= 8:
        if res and any(b['close'] > res['level'] for b in bars[-6:-1]) and abs(bars[-1]['low'] - res['level']) <= 0.5 * atr_val and lc >= res['level']:
            rt = {'type': 'bullish_retest_hold', 'level': res['level']}
        elif sup and any(b['close'] < sup['level'] for b in bars[-6:-1]) and abs(bars[-1]['high'] - sup['level']) <= 0.5 * atr_val and lc <= sup['level']:
            rt = {'type': 'bearish_retest_hold', 'level': sup['level']}
    return {
        'status': 'ok', 'timeframe': tf_label, 'last_bar_time': bars[-1]['time'], 'last_close': round(lc, 2),
        'atr_14': atr_val, 'atr_pct': atr_pct, 'rvol_last': rvol_last, 'rvol_5bar': rvol_5,
        'trend_direction': tdir, 'trend_persistence': tp, 'net_move_20_pct': net_move,
        'support_resistance': sr_now, 'breakout': br, 'retest': rt,
    }


def _synthesize_legacy(tf_results: dict[str, dict], *, allow_5m_vs_15m: bool) -> dict:
    """Frozen v1/v2 synthesis rule (additive multi-TF scoring)."""
    tf15, tf1h, tf1d, tf5 = (tf_results.get(k) or {} for k in ('15m', '1h', '1d', '5m'))
    signals = []
    strength = 0.0
    bull_pts, bear_pts = 0.0, 0.0
    for label, weight, tf in (('15m', 0.30, tf15), ('1h', 0.35, tf1h), ('1d', 0.25, tf1d), ('5m', 0.10, tf5)):
        if tf.get('status') != 'ok':
            continue
        br, rt = tf.get('breakout'), tf.get('retest')
        tp, rv = float(tf.get('trend_persistence') or 0.0), float(tf.get('rvol_5bar') or 1.0)
        if br:
            bonus = 0.38 if br.get('volume_confirmed') else 0.24
            strength += bonus * (1.2 if label in ('15m', '1h') else 1.0)
            if br['type'] == 'breakout_up':
                bull_pts += bonus
                signals.append(f"{label} breakout above {br['level']} (rvol={tf.get('rvol_last')}x)")
            else:
                bear_pts += bonus
                signals.append(f"{label} breakdown below {br['level']} (rvol={tf.get('rvol_last')}x)")
        if rt:
            strength += 0.20
            if rt['type'].startswith('bullish'):
                bull_pts += 0.20
                signals.append(f"{label} bullish retest hold at {rt['level']}")
            else:
                bear_pts += 0.20
                signals.append(f"{label} bearish retest rejection at {rt['level']}")
        if tp >= 0.48 and abs(float(tf.get('net_move_20_pct') or 0.0)) >= 0.5:
            pts = weight * tp * (1.2 if rv >= 1.25 else 1.0)
            strength += pts
            if tf.get('trend_direction') == 'up':
                bull_pts += pts
            elif tf.get('trend_direction') == 'down':
                bear_pts += pts

    if allow_5m_vs_15m and tf5.get('status') == 'ok' and tf15.get('status') == 'ok':
        c5, rv5, atr15 = float(tf5.get('last_close') or 0), float(tf5.get('rvol_last') or 0), float(tf15.get('atr_14') or 0)
        sr15 = tf15.get('support_resistance') or {}
        res15, sup15 = sr15.get('nearest_resistance'), sr15.get('nearest_support')
        if res15 and c5 > float(res15['level']) + 0.10 * atr15 and rv5 >= 1.5 and not any('15m breakout' in s for s in signals):
            bull_pts += 0.42
            strength += 0.56
            signals.append(f"5m closed breakout above closed 15m resistance {res15['level']} (5m rvol={rv5:.2f}x)")
        elif sup15 and c5 < float(sup15['level']) - 0.10 * atr15 and rv5 >= 1.5 and not any('15m breakdown' in s for s in signals):
            bear_pts += 0.42
            strength += 0.56
            signals.append(f"5m closed breakdown below closed 15m support {sup15['level']} (5m rvol={rv5:.2f}x)")

    strength = round(min(1.0, strength), 3)
    if bull_pts >= 0.30 and bull_pts > bear_pts * 1.4:
        direction = 'breakout_up' if any('breakout above' in s for s in signals) else 'bullish_drift'
    elif bear_pts >= 0.30 and bear_pts > bull_pts * 1.4:
        direction = 'breakout_down' if any('breakdown below' in s for s in signals) else 'bearish_drift'
    else:
        direction = 'neutral'
    alert_worthy = bool(strength >= 0.55 and direction in ('breakout_up', 'breakout_down', 'bullish_drift', 'bearish_drift'))
    return {
        'technical_direction': direction, 'technical_strength': strength, 'alert_worthy': alert_worthy,
        'signals': signals, 'observation_time': tf5.get('last_bar_time') or tf15.get('last_bar_time'),
    }


def run_parallel_versions(
    asset: str,
    contract: dict,
    *,
    parsed_by_tf: dict[str, list[dict]],
    closed_by_tf: dict[str, list[dict]],
    synth_v3: dict,
    oi_info: dict | None = None,
    db_path: Path = COMPARISON_DB,
) -> dict:
    """Execute v1_early_forming and v2_closed_baseline alongside v3_contextual_production on shared data.

    Records every qualifying observation immutably BEFORE future bars occur. Zero extra API calls,
    zero Telegram messages from shadow versions.
    """
    from driftwatch import commodity_technical as ct
    initialize(db_path)

    # 1. v1_early_forming (exact forming + closed bars available right now)
    v1_bars = dict(parsed_by_tf)
    if v1_bars.get('5m') and len(v1_bars['5m']) >= 60:
        v1_bars['15m'] = ct.resample_bars(v1_bars['5m'], minutes=15)
    v1_tfs = {k: _analyze_tf_raw_legacy(v1_bars.get(k) or [], k) for k in ('1d', '1h', '15m', '5m')}
    v1_res = _synthesize_legacy(v1_tfs, allow_5m_vs_15m=False)

    # 2. v2_closed_baseline (strictly closed bars only, intermediate baseline)
    v2_tfs = {k: _analyze_tf_raw_legacy(closed_by_tf.get(k) or [], k) for k in ('1d', '1h', '15m', '5m')}
    v2_res = _synthesize_legacy(v2_tfs, allow_5m_vs_15m=True)

    # 3. v3_contextual_production (already computed in scan_mcx_commodities — FROZEN)
    v3_res = {
        'technical_direction': synth_v3.get('technical_direction') or 'neutral',
        'technical_strength': float(synth_v3.get('technical_strength') or 0.0),
        'alert_worthy': bool(synth_v3.get('alert_worthy')),
        'signals': synth_v3.get('signals') or [],
        'observation_time': synth_v3.get('observation_time'),
    }

    # 4. v4_market_structure_shadow (experimental causal market-structure layer — shadow-only, no arbitrary weights!)
    v4_res = {'technical_direction': 'neutral', 'technical_strength': 0.0, 'alert_worthy': False, 'signals': [], 'observation_time': None}
    try:
        from driftwatch import market_structure as ms
        struct_snaps = ms.update_persistent_structure(closed_by_tf, asset=asset, contract_symbol=contract['symbol'])
        s15 = struct_snaps.get('15m') or {}
        s5 = struct_snaps.get('5m') or {}
        s1h = struct_snaps.get('1h') or {}
        chosen = s15 if s15.get('shadow_trigger') else (s1h if s1h.get('shadow_trigger') else (s5 if s5.get('shadow_trigger') else None))
        if chosen and chosen.get('shadow_direction') in ('breakout_up', 'breakout_down'):
            sigs = [
                f"{chosen['timeframe']} {chosen['shadow_trigger']} (state={chosen['structural_state']}, swings={'->'.join(chosen.get('swing_sequence') or [])})"
            ]
            for d in (chosen.get('descriptive_structures') or [])[:2]:
                sigs.append(f"{chosen['timeframe']} {d['structure']} ({d['stage']})")
            v4_res = {
                'technical_direction': chosen['shadow_direction'],
                'technical_strength': 1.0,  # Unweighted binary event indicator (no arbitrary manual weights)
                'alert_worthy': True,
                'signals': sigs,
                'observation_time': chosen.get('available_at'),
                'structural_state': chosen.get('structural_state'),
            }
    except Exception:
        pass

    # 5. baseline_trend_follow (simple ATR-normalized trend continuation benchmark — shadow-only)
    tf_base_res = {'technical_direction': 'neutral', 'technical_strength': 0.0, 'alert_worthy': False, 'signals': [], 'observation_time': None}
    b15 = closed_by_tf.get('15m') or []
    b5 = closed_by_tf.get('5m') or []
    ref_bars = b15 if len(b15) >= 22 else b5
    if len(ref_bars) >= 22:
        _, atr_b, _ = ct.compute_atr(ref_bars, period=14)
        atr_b = max(float(atr_b or 0.0), ref_bars[-1]['close'] * 0.0005, 1e-6)
        sma20 = sum(b['close'] for b in ref_bars[-20:]) / 20.0
        move_atr = (ref_bars[-1]['close'] - ref_bars[-20]['close']) / atr_b
        if move_atr >= 1.75 and ref_bars[-1]['close'] > sma20 and ref_bars[-1]['close'] > ref_bars[-4]['close']:
            tf_base_res = {
                'technical_direction': 'bullish_drift', 'technical_strength': 1.0, 'alert_worthy': True,
                'signals': [f"Simple trend baseline UP ({move_atr:+.2f}× ATR over 20 bars, above 20-SMA)"],
                'observation_time': ref_bars[-1]['time'],
            }
        elif move_atr <= -1.75 and ref_bars[-1]['close'] < sma20 and ref_bars[-1]['close'] < ref_bars[-4]['close']:
            tf_base_res = {
                'technical_direction': 'bearish_drift', 'technical_strength': 1.0, 'alert_worthy': True,
                'signals': [f"Simple trend baseline DOWN ({move_atr:+.2f}× ATR over 20 bars, below 20-SMA)"],
                'observation_time': ref_bars[-1]['time'],
            }

    # Shared context at observation time (for matched trend-continuation evaluation later)
    c5_bars = closed_by_tf.get('5m') or []
    entry_price = float((oi_info or {}).get('ltp') or (c5_bars[-1]['close'] if c5_bars else 0.0)) or None
    prior_30m_ret = None
    if len(c5_bars) >= 7 and c5_bars[-7]['close'] > 0:
        prior_30m_ret = round((c5_bars[-1]['close'] / c5_bars[-7]['close'] - 1.0) * 100.0, 4)
    atr_pct = (synth_v3.get('timeframes') or {}).get('5m', {}).get('atr_pct')

    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()
    # Deduplicate per (version, asset, contract, direction, 30-min bucket) so shadow log doesn't spam identical 5m ticks
    bucket_30m = f"{now_dt.strftime('%Y-%m-%dT%H')}:{(now_dt.minute // 30) * 30:02d}"
    sym = contract['symbol']
    summary = {}

    with _connect(db_path) as conn:
        for ver, res in (
            ('v1_early_forming', v1_res),
            ('v2_closed_baseline', v2_res),
            ('v3_contextual_production', v3_res),
            ('v4_market_structure_shadow', v4_res),
            ('baseline_trend_follow', tf_base_res),
        ):
            summary[ver] = {
                'direction': res['technical_direction'],
                'strength': res['technical_strength'],
                'alert_worthy': res['alert_worthy'],
                'signal_count': len(res['signals']),
            }
            if not res['alert_worthy']:
                continue
            oid = hashlib.sha256(f"{ver}|{asset}|{sym}|{res['technical_direction']}|{bucket_30m}".encode('utf-8')).hexdigest()[:24]
            conn.execute(
                "INSERT OR IGNORE INTO detector_observations VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    oid, now_iso, ver, FROZEN_SPECS[ver]['spec_version'], asset, sym,
                    res['technical_direction'], res['technical_strength'], 1,
                    entry_price, res.get('observation_time'), prior_30m_ret, atr_pct,
                    json.dumps(res['signals']), 'pending',
                    json.dumps({'contract': contract, 'spec': FROZEN_SPECS[ver], 'result': res}),
                ),
            )
    return summary


def evaluate_prospective_outcomes(db_path: Path = COMPARISON_DB) -> dict:
    """Evaluate matured (>= 35m old) prospective observations across all 3 frozen versions from saved 5m bars."""
    from driftwatch import commodity_technical as ct
    if not db_path.exists():
        return {'evaluated': 0, 'by_version_asset': {}}
    initialize(db_path)
    now_utc = datetime.now(timezone.utc)
    bars_dir = DW_ROOT / 'runtime' / 'commodities-tech' / 'bars'
    bars_cache: dict[tuple[str, str], list[dict]] = {}

    def _get_bars(asset: str, sym: str) -> list[dict]:
        k = (asset, sym)
        if k not in bars_cache:
            f = bars_dir / f'{asset}_{sym}_5m.json'
            bars_cache[k] = ct.parse_bars(json.loads(f.read_text(encoding='utf-8'))['bars']) if f.exists() else []
        return bars_cache[k]

    evaluated = 0
    with _connect(db_path) as conn:
        pending = conn.execute(
            "SELECT * FROM detector_observations WHERE outcome_status='pending' ORDER BY observed_at ASC LIMIT 80"
        ).fetchall()
        for r in pending:
            obs_dt = datetime.fromisoformat(r['observed_at']).astimezone(timezone.utc)
            age_min = (now_utc - obs_dt).total_seconds() / 60.0
            if age_min < 35.0:
                continue
            entry = float(r['entry_price'] or 0.0)
            if entry <= 0:
                continue
            bars = _get_bars(r['asset'], r['contract_symbol'])
            post = [b for b in bars if b['dt'].astimezone(timezone.utc) > obs_dt]
            if not post:
                continue
            sign = 1 if r['direction'] in ('breakout_up', 'bullish_drift') else -1
            cost = ct.MCX_ROUNDTRIP_COST_PCT.get(r['asset'], 0.05)

            def _ret_h(mins: int):
                target = obs_dt + timedelta(minutes=mins)
                cands = [b for b in post if b['dt'].astimezone(timezone.utc) + timedelta(minutes=5) >= target]
                if not cands:
                    return None
                return round(((cands[0]['close'] / entry - 1.0) * 100.0) * sign, 4)

            r15, r30, r60, r120 = _ret_h(15), _ret_h(30), _ret_h(60), _ret_h(120)
            win60 = [b for b in post if (b['dt'].astimezone(timezone.utc) - obs_dt).total_seconds() <= 65 * 60]
            mfe60 = mae60 = None
            if win60:
                up = max((b['high'] / entry - 1.0) * 100.0 for b in win60)
                dn = max((entry - b['low']) / entry * 100.0 for b in win60)
                mfe60 = round(max(0.0, up if sign > 0 else dn), 4)
                mae60 = round(max(0.0, dn if sign > 0 else up), 4)

            # Matched trend-continuation baseline on same contract (same direction prior 30m move, evening/day)
            prior_ret = r['prior_30m_ret_pct']
            matched = []
            for idx in range(6, len(bars) - 6):
                if (bars[idx]['dt'] - bars[idx - 6]['dt']).total_seconds() != 30 * 60:
                    continue
                if (bars[idx + 6]['dt'] - bars[idx]['dt']).total_seconds() != 30 * 60:
                    continue
                pr = (bars[idx]['close'] / bars[idx - 6]['close'] - 1.0) * 100.0
                if prior_ret is None or (abs(pr - prior_ret) <= 0.25 and (pr * sign >= 0 if abs(prior_ret) > 0.05 else True)):
                    matched.append(((bars[idx + 6]['close'] / bars[idx]['close'] - 1.0) * 100.0) * sign)
            base30 = round(statistics.median(matched), 4) if matched else None

            net30 = round(r30 - cost, 4) if r30 is not None else None
            net60 = round(r60 - cost, 4) if r60 is not None else None
            status = 'observed_120m' if r120 is not None else ('observed_60m' if r60 is not None else 'observed_30m')
            conn.execute(
                "INSERT OR REPLACE INTO detector_outcomes VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (r['obs_id'], now_utc.isoformat(), r['detector_version'], r['asset'], r['contract_symbol'],
                 r['direction'], entry, r15, r30, r60, r120, mfe60, mae60, cost, net30, net60, base30,
                 status, json.dumps({'age_min': round(age_min, 1), 'matched_n': len(matched)})),
            )
            if status == 'observed_120m':
                conn.execute("UPDATE detector_observations SET outcome_status='observed_120m' WHERE obs_id=?", (r['obs_id'],))
            evaluated += 1

        # Aggregate report per (detector_version, asset)
        counts = {}
        for row in conn.execute("SELECT detector_version, asset, COUNT(*) AS n FROM detector_observations GROUP BY 1, 2"):
            counts.setdefault(row['detector_version'], {})[row['asset']] = {'observations': row['n']}
        for row in conn.execute("SELECT detector_version, asset, AVG(ret_30m_signed_pct) AS r30, AVG(net_30m_after_cost_pct) AS n30, AVG(mfe_60m_pct) AS mfe, AVG(mae_60m_pct) AS mae, AVG(matched_baseline_30m_pct) AS b30, COUNT(*) AS n FROM detector_outcomes GROUP BY 1, 2"):
            counts.setdefault(row['detector_version'], {}).setdefault(row['asset'], {}).update({
                'evaluated': row['n'],
                'mean_30m_signed_pct': round(row['r30'], 4) if row['r30'] is not None else None,
                'mean_30m_net_after_cost_pct': round(row['n30'], 4) if row['n30'] is not None else None,
                'mean_mfe_60m_pct': round(row['mfe'], 4) if row['mfe'] is not None else None,
                'mean_mae_60m_pct': round(row['mae'], 4) if row['mae'] is not None else None,
                'mean_matched_baseline_30m_pct': round(row['b30'], 4) if row['b30'] is not None else None,
            })
    return {'evaluated': evaluated, 'specs': FROZEN_SPECS, 'by_version_asset': counts}
