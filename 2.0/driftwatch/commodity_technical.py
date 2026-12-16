"""DriftWatch 2.0 — Contract-Aware Commodity Technical Intelligence (MCX NG, Crude, Gold, Silver).

Operates independently of SignalDesk fundamental commodity intelligence and AI availability.
Features:
  - Contract-aware 5m, 15m, 1h, and daily OHLCV candles from SmartAPI (never stitching across rollovers).
  - Reuses DriftWatch v4 causal drift scoring alongside numerical S/R, breakout/retest,
    trend persistence, relative volume, ATR volatility regimes, and compression/expansion.
  - Captures MCX Open Interest deltas when reliably available from SmartAPI FULL quotes.
  - Explicitly rejects artificial price discontinuities from contract rollovers.
  - Scores are technical signal-strength measurements (0..1), NEVER profit probabilities.
"""
from __future__ import annotations

import json
import math
import statistics
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

DW_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = DW_ROOT.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(DW_ROOT) not in sys.path:
    sys.path.insert(0, str(DW_ROOT))

IST = ZoneInfo('Asia/Kolkata')
OUT_DIR = DW_ROOT / 'runtime' / 'commodities-tech'

COMMODITY_ROOTS = {
    'natural_gas': 'NATURALGAS',
    'crude_oil': 'CRUDEOIL',
    'gold': 'GOLD',
    'silver': 'SILVER',
}

TIMEFRAMES = {
    '5m': ('FIVE_MINUTE', 5),       # 5 days lookback
    '15m': ('FIFTEEN_MINUTE', 12),  # 12 days lookback
    '1h': ('ONE_HOUR', 30),         # 30 days lookback
    '1d': ('ONE_DAY', 180),         # 180 days lookback
}


def _atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding='utf-8')
    tmp.replace(path)


def select_active_contracts(master: list[dict], now: datetime | None = None) -> dict[str, dict]:
    """Select nearest unexpired MCX futures contract per commodity, plus next-month rollover metadata."""
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(IST).date()
    selected = {}
    for asset, root in COMMODITY_ROOTS.items():
        cands = []
        for row in master:
            if row.get('exch_seg') != 'MCX' or row.get('instrumenttype') != 'FUTCOM' or row.get('name') != root:
                continue
            try:
                exp = datetime.strptime(row['expiry'], '%d%b%Y').date()
            except (KeyError, ValueError):
                continue
            days_left = (exp - today).days
            if 0 < days_left <= 180:
                cands.append((exp, days_left, row))
        cands.sort(key=lambda x: x[0])
        if not cands:
            continue
        front_exp, front_days, front_row = cands[0]
        next_info = None
        if len(cands) > 1:
            n_exp, n_days, n_row = cands[1]
            next_info = {'symbol': n_row['symbol'], 'token': str(n_row['token']), 'expiry': n_exp.isoformat(), 'days_to_expiry': n_days}
        selected[asset] = {
            'asset': asset,
            'root': root,
            'symbol': front_row['symbol'],
            'token': str(front_row['token']),
            'expiry': front_exp.isoformat(),
            'days_to_expiry': front_days,
            'tick_size': float(front_row.get('tick_size') or 100) / 100.0,
            'lot_size': int(float(front_row.get('lotsize') or 1)),
            'rollover_window': front_days <= 3,
            'next_contract': next_info,
        }
    return selected


def parse_bars(raw_bars: list) -> list[dict]:
    """Parse and validate OHLCV bars for a single contract token (drops non-finite or zero-price bars)."""
    out = []
    seen = set()
    for row in raw_bars or []:
        if len(row) < 6:
            continue
        ts_raw = str(row[0])
        if ts_raw in seen:
            continue
        try:
            o, h, l, c, v = float(row[1]), float(row[2]), float(row[3]), float(row[4]), float(row[5])
            dt = datetime.fromisoformat(ts_raw)
        except (TypeError, ValueError):
            continue
        if not all(math.isfinite(x) for x in (o, h, l, c, v)) or min(o, h, l, c) <= 0 or h < l or v < 0:
            continue
        seen.add(ts_raw)
        out.append({'time': ts_raw, 'dt': dt, 'open': o, 'high': h, 'low': l, 'close': c, 'volume': v})
    out.sort(key=lambda x: x['dt'])
    return out


def compute_atr(bars: list[dict], period: int = 14) -> tuple[list[float], float | None, float | None]:
    """Wilder-style ATR series, latest ATR, and latest ATR % of close."""
    if len(bars) < 2:
        return [], None, None
    trs = []
    for i in range(1, len(bars)):
        b, prev = bars[i], bars[i - 1]
        tr = max(b['high'] - b['low'], abs(b['high'] - prev['close']), abs(b['low'] - prev['close']))
        trs.append(tr)
    if len(trs) < period:
        atr_val = float(np.mean(trs)) if trs else None
        pct = (atr_val / bars[-1]['close'] * 100.0) if (atr_val and bars[-1]['close']) else None
        return [atr_val] if atr_val is not None else [], atr_val, pct
    series = []
    cur = float(np.mean(trs[:period]))
    series.append(cur)
    for tr in trs[period:]:
        cur = (cur * (period - 1) + tr) / period
        series.append(cur)
    latest = series[-1]
    pct = latest / bars[-1]['close'] * 100.0 if bars[-1]['close'] else None
    return series, round(latest, 4), round(pct, 3) if pct is not None else None


def detect_support_resistance(bars: list[dict], atr: float | None, lookback: int = 80, swing: int = 2) -> dict:
    """Causal swing-high/swing-low clustering within 0.6*ATR tolerance (no future leakage)."""
    sample = bars[-lookback:] if len(bars) > lookback else bars
    if len(sample) < (2 * swing + 3):
        return {'supports': [], 'resistances': [], 'nearest_support': None, 'nearest_resistance': None}
    tol = max((atr or 0.0) * 0.6, sample[-1]['close'] * 0.002)
    raw_highs, raw_lows = [], []
    # Only use confirmed swings where right side is already closed before the latest bar
    for i in range(swing, len(sample) - swing):
        hi = sample[i]['high']
        lo = sample[i]['low']
        if all(hi >= sample[j]['high'] for j in range(i - swing, i + swing + 1) if j != i):
            raw_highs.append(hi)
        if all(lo <= sample[j]['low'] for j in range(i - swing, i + swing + 1) if j != i):
            raw_lows.append(lo)

    def _cluster(levels: list[float]) -> list[dict]:
        clusters = []
        for lvl in sorted(levels):
            placed = False
            for cl in clusters:
                if abs(lvl - cl['level']) <= tol:
                    cl['values'].append(lvl)
                    cl['level'] = float(np.mean(cl['values']))
                    cl['touches'] = len(cl['values'])
                    placed = True
                    break
            if not placed:
                clusters.append({'level': float(lvl), 'touches': 1, 'values': [float(lvl)]})
        return [{'level': round(c['level'], 2), 'touches': c['touches']} for c in sorted(clusters, key=lambda x: (-x['touches'], x['level']))]

    last_close = sample[-1]['close']
    all_sup = [c for c in _cluster(raw_lows) if c['level'] <= last_close * 1.002]
    all_res = [c for c in _cluster(raw_highs) if c['level'] >= last_close * 0.998]
    nearest_sup = max(all_sup, key=lambda c: c['level']) if all_sup else None
    nearest_res = min(all_res, key=lambda c: c['level']) if all_res else None
    return {
        'supports': all_sup[:4],
        'resistances': all_res[:4],
        'nearest_support': nearest_sup,
        'nearest_resistance': nearest_res,
    }


def analyze_timeframe(bars: list[dict], *, contract_token: str, rollover_window: bool = False,
                      tf_label: str = '15m', higher_tf_bars: list[dict] | None = None) -> dict:
    """Compute complete numerical technical state for one contract timeframe (rollover-safe)."""
    n = len(bars)
    if n < 10:
        return {'timeframe': tf_label, 'bars': n, 'status': 'insufficient_bars', 'contract_token': contract_token}

    closes = np.array([b['close'] for b in bars], dtype=float)
    highs = np.array([b['high'] for b in bars], dtype=float)
    lows = np.array([b['low'] for b in bars], dtype=float)
    vols = np.array([b['volume'] for b in bars], dtype=float)

    atr_series, atr_val, atr_pct = compute_atr(bars, period=14)
    # Volatility regime via ATR percentile rank over trailing 50 bars
    if len(atr_series) >= 10:
        tail = atr_series[-50:]
        atr_rank = sum(1 for x in tail if x <= atr_series[-1]) / len(tail)
        vol_regime = 'expanding' if atr_rank >= 0.75 else ('compressed' if atr_rank <= 0.25 else 'normal')
    else:
        atr_rank = None
        vol_regime = 'normal'

    # Price compression / expansion: recent 5-bar range vs trailing 20-bar range
    win_short = min(5, n)
    win_long = min(20, n)
    short_range = float(np.max(highs[-win_short:]) - np.min(lows[-win_short:]))
    long_range = float(np.max(highs[-win_long:]) - np.min(lows[-win_long:]))
    compression_ratio = round(short_range / long_range, 3) if long_range > 0 else 1.0
    compression_state = (
        'tight_compression' if compression_ratio <= 0.35
        else 'range_expansion' if compression_ratio >= 0.80
        else 'balanced'
    )

    # Relative volume on SAME contract (latest bar + recent 5 bars vs trailing 20-bar median)
    base_vols = vols[max(0, n - 25):max(1, n - 5)] if n > 10 else vols[:-1]
    med_vol = float(np.median(base_vols[base_vols > 0])) if np.any(base_vols > 0) else 0.0
    rvol_last = round(float(vols[-1] / med_vol), 2) if med_vol > 0 else None
    rvol_5 = round(float(np.mean(vols[-5:]) / med_vol), 2) if med_vol > 0 else None

    # Trend persistence (over trailing 20 bars): net move, path efficiency, linear R^2, directional close fraction
    w = min(20, n)
    w_closes = closes[-w:]
    net_move_pct = round(float((w_closes[-1] / w_closes[0] - 1.0) * 100.0), 3)
    diffs = np.diff(w_closes)
    travelled = float(np.sum(np.abs(diffs)))
    efficiency = round(float(abs(w_closes[-1] - w_closes[0]) / travelled), 3) if travelled > 0 else 0.0
    x = np.arange(w, dtype=float)
    corr = float(np.corrcoef(x, w_closes)[0, 1]) if np.std(w_closes) > 0 else 0.0
    r_squared = round(corr * corr, 3) if math.isfinite(corr) else 0.0
    pos_frac = float(np.mean(diffs > 0)) if len(diffs) else 0.5
    trend_dir = 'up' if net_move_pct > 0.25 else ('down' if net_move_pct < -0.25 else 'flat')
    trend_persistence = round(min(1.0, 0.5 * efficiency + 0.5 * r_squared), 3)

    # Support/Resistance + Breakout & Retest (strictly excluding artificial rollover discontinuities)
    # Build S/R using bars up to -2 so latest close can confirm breakout against prior S/R cleanly
    sr_prior = detect_support_resistance(bars[:-1], atr_val, lookback=80, swing=2)
    sr_now = detect_support_resistance(bars, atr_val, lookback=80, swing=2)
    last_close = float(closes[-1])
    prev_close = float(closes[-2])
    breakout = None
    retest = None
    # Single-bar jump > 8*ATR in rollover window is flagged as discontinuity guard, never breakout
    bar_jump_atr = abs(last_close - prev_close) / atr_val if (atr_val and atr_val > 0) else 0.0
    discontinuity_guard = bool(rollover_window and bar_jump_atr > 6.0)

    if not discontinuity_guard:
        res = sr_prior.get('nearest_resistance')
        sup = sr_prior.get('nearest_support')
        if res and last_close > res['level'] and prev_close <= res['level'] * 1.001:
            breakout = {
                'type': 'breakout_up',
                'level': res['level'],
                'touches': res['touches'],
                'volume_confirmed': bool((rvol_last or 0) >= 1.3 or (rvol_5 or 0) >= 1.25),
            }
        elif sup and last_close < sup['level'] and prev_close >= sup['level'] * 0.999:
            breakout = {
                'type': 'breakout_down',
                'level': sup['level'],
                'touches': sup['touches'],
                'volume_confirmed': bool((rvol_last or 0) >= 1.3 or (rvol_5 or 0) >= 1.25),
            }
        # Retest check: price broke above prior resistance 2-6 bars ago and just dipped within 0.5*ATR and held above it
        if not breakout and atr_val and n >= 8:
            if res and any(b['close'] > res['level'] for b in bars[-6:-1]) and abs(bars[-1]['low'] - res['level']) <= 0.5 * atr_val and last_close >= res['level']:
                retest = {'type': 'bullish_retest_hold', 'level': res['level']}
            elif sup and any(b['close'] < sup['level'] for b in bars[-6:-1]) and abs(bars[-1]['high'] - sup['level']) <= 0.5 * atr_val and last_close <= sup['level']:
                retest = {'type': 'bearish_retest_hold', 'level': sup['level']}

    # Reuse DriftWatch v4 causal candle detector on intraday bars when enough bars exist
    dw_v4_signal = None
    if tf_label in ('5m', '15m') and n >= 35:
        try:
            from driftwatch.detector_v4 import Candle, detect as v4_detect
            dw_candles = [Candle(b['dt'], b['open'], b['high'], b['low'], b['close'], b['volume']) for b in bars[-120:]]
            v4_cfg = {
                'min_window': 15, 'max_window': 30, 'baseline_candles': 24,
                'min_move_pct': 0.35, 'min_dominant_fraction': 0.60, 'min_r_squared': 0.65,
                'min_volume_ratio': 1.10, 'max_missing_bars': 3, 'outlier_sigma': 4.0,
                'max_outliers': 2, 'volume_trend_min_r2': 0.35, 'volume_trend_max_growth': 2.0,
                'volume_trend_bonus': 0.08, 'wick_rejection_threshold': 0.55,
            }
            sig = v4_detect(dw_candles, v4_cfg)
            if sig:
                dw_v4_signal = {
                    'direction': sig.direction, 'score': round(float(sig.score), 3),
                    'move_pct': round(float(sig.move_pct), 3), 'r_squared': round(float(sig.r_squared), 3),
                    'volume_ratio': round(float(sig.volume_ratio), 2), 'end': sig.end.isoformat(),
                }
        except Exception:
            dw_v4_signal = None

    # Contextual multi-bar chart pattern recognition (point-in-time, rollover-safe, never single-candle alone)
    contextual = None
    try:
        from driftwatch import pattern_classifier as pc, pattern_features as pf
        ext = pf.extract_features(bars, higher_tf_bars=higher_tf_bars, rollover_window=rollover_window)
        if ext:
            pred = pc.predict_contextual_pattern(ext)
            contextual = {
                **pred,
                'bar_time': ext['bar_time'],
                'close': ext['close'],
                'atr': ext['atr'],
                'nearest_support': ext['nearest_support'],
                'nearest_resistance': ext['nearest_resistance'],
                'key_features': {
                    k: ext['features'][k] for k in (
                        'upper_wick_ratio', 'lower_wick_ratio', 'close_pos_in_range',
                        'two_bar_reversal_confirm', 'trend_slope_atr', 'hh_hl_score',
                        'dist_to_resistance_atr', 'dist_to_support_atr',
                        'failed_breakout_flag', 'failed_breakdown_flag', 'htf_alignment',
                    )
                },
            }
    except Exception:
        contextual = None

    return {
        'timeframe': tf_label,
        'status': 'ok',
        'contract_token': contract_token,
        'bars': n,
        'last_bar_time': bars[-1]['time'],
        'last_close': round(last_close, 2),
        'net_move_20_pct': net_move_pct,
        'trend_direction': trend_dir,
        'trend_persistence': trend_persistence,
        'r_squared': r_squared,
        'path_efficiency': efficiency,
        'dominant_close_fraction': round(max(pos_frac, 1.0 - pos_frac), 3),
        'atr_14': atr_val,
        'atr_pct': atr_pct,
        'atr_percentile': round(atr_rank, 3) if atr_rank is not None else None,
        'volatility_regime': vol_regime,
        'compression_ratio': compression_ratio,
        'compression_state': compression_state,
        'rvol_last': rvol_last,
        'rvol_5bar': rvol_5,
        'support_resistance': sr_now,
        'breakout': breakout,
        'retest': retest,
        'discontinuity_guard_triggered': discontinuity_guard,
        'driftwatch_v4': dw_v4_signal,
        'contextual_pattern': contextual,
    }


def synthesize_commodity_technical(asset: str, contract: dict, tf_results: dict[str, dict],
                                   oi_info: dict | None = None) -> dict:
    """Combine multi-timeframe numerical evidence into one independent technical assessment (NOT a profit probability)."""
    tf15 = tf_results.get('15m') or {}
    tf1h = tf_results.get('1h') or {}
    tf1d = tf_results.get('1d') or {}
    tf5 = tf_results.get('5m') or {}

    signals = []
    strength = 0.0
    bull_pts, bear_pts = 0.0, 0.0

    for label, weight, tf in (('15m', 0.30, tf15), ('1h', 0.35, tf1h), ('1d', 0.25, tf1d), ('5m', 0.10, tf5)):
        if tf.get('status') != 'ok':
            continue
        br = tf.get('breakout')
        rt = tf.get('retest')
        tp = float(tf.get('trend_persistence') or 0.0)
        rv = float(tf.get('rvol_5bar') or 1.0)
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
        if tf.get('driftwatch_v4'):
            v4 = tf['driftwatch_v4']
            strength += 0.22
            if v4['direction'] == 'up':
                bull_pts += 0.22
                signals.append(f"{label} DriftWatch v4 UP drift ({v4['move_pct']:+.2f}%, R²={v4['r_squared']})")
            else:
                bear_pts += 0.22
                signals.append(f"{label} DriftWatch v4 DOWN drift ({v4['move_pct']:+.2f}%, R²={v4['r_squared']})")

    strength = round(min(1.0, strength), 3)
    if bull_pts >= 0.30 and bull_pts > bear_pts * 1.4:
        direction = 'breakout_up' if any('breakout above' in s for s in signals) else 'bullish_drift'
    elif bear_pts >= 0.30 and bear_pts > bull_pts * 1.4:
        direction = 'breakout_down' if any('breakdown below' in s for s in signals) else 'bearish_drift'
    elif tf1h.get('compression_state') == 'tight_compression' or tf15.get('compression_state') == 'tight_compression':
        direction = 'range_compression'
    else:
        direction = 'neutral'

    alert_worthy = bool(
        strength >= 0.55
        and direction in ('breakout_up', 'breakout_down', 'bullish_drift', 'bearish_drift')
        and not contract.get('rollover_window')
    )
    contextual_summary = {}
    for label, tf in (('5m', tf5), ('15m', tf15), ('1h', tf1h), ('1d', tf1d)):
        cp = tf.get('contextual_pattern')
        if cp and cp.get('pattern') and cp['pattern'] != 'non_pattern':
            contextual_summary[label] = {
                'pattern': cp['pattern'], 'direction': cp['direction'], 'stage': cp['stage'],
                'pattern_confidence': cp['pattern_confidence'],
                'market_direction_probability': None,
                'recognizer': cp.get('recognizer'),
            }

    return {
        'asset': asset,
        'contract': contract,
        'as_of': datetime.now(timezone.utc).isoformat(),
        'technical_direction': direction,
        'technical_strength': strength,
        'alert_worthy': alert_worthy,
        'signals': signals,
        'contextual_patterns': contextual_summary,
        'open_interest': oi_info or {'available': False},
        'timeframes': tf_results,
        'rollover_safe': True,
        'disclaimer': 'Observed technical signal strength & pattern-recognition confidence; not a market-direction probability or trade recommendation.',
    }


def resample_bars(bars: list[dict], minutes: int = 15) -> list[dict]:
    """Deterministically resample 5m contract bars into 15m/60m bars without extra SmartAPI calls."""
    if not bars:
        return []
    buckets: dict[datetime, list[dict]] = {}
    for b in bars:
        dt = b['dt']
        floored_min = (dt.minute // minutes) * minutes
        key = dt.replace(minute=floored_min, second=0, microsecond=0)
        buckets.setdefault(key, []).append(b)
    out = []
    for key in sorted(buckets):
        grp = buckets[key]
        out.append({
            'time': key.isoformat(),
            'dt': key,
            'open': grp[0]['open'],
            'high': max(x['high'] for x in grp),
            'low': min(x['low'] for x in grp),
            'close': grp[-1]['close'],
            'volume': sum(x['volume'] for x in grp),
        })
    return out


def scan_mcx_commodities(*, timeframes: tuple[str, ...] = ('5m', '15m', '1h', '1d'),
                         spacing_seconds: float = 1.2, save_bars: bool = True) -> dict:
    """Fetch contract-aware live MCX candles via shared SmartAPI master/session and analyze all 4 commodities."""
    from server.smartapi import SmartAPI, load_env, load_master
    t0 = time.perf_counter()
    load_env(REPO_ROOT / '.env')
    master = load_master()
    now = datetime.now(timezone.utc)
    contracts = select_active_contracts(master, now)
    client = SmartAPI()

    # Fetch 1 batch FULL quote for Open Interest & live LTP across all 4 contracts
    oi_by_token = {}
    try:
        tokens = [c['token'] for c in contracts.values()]
        if tokens:
            q = client.quotes({'MCX': tokens})
            prev_path = OUT_DIR / 'latest.json'
            prev_oi = {}
            if prev_path.exists():
                try:
                    prev_data = json.loads(prev_path.read_text(encoding='utf-8'))
                    for a, entry in (prev_data.get('assets') or {}).items():
                        oi_e = entry.get('open_interest') or {}
                        if oi_e.get('token') and oi_e.get('value') is not None:
                            prev_oi[str(oi_e['token'])] = float(oi_e['value'])
                except Exception:
                    pass
            for row in q.get('fetched', []):
                tok = str(row.get('symbolToken') or '')
                oi_val = row.get('opnInterest')
                if tok and oi_val is not None and math.isfinite(float(oi_val)) and float(oi_val) > 0:
                    cur_oi = float(oi_val)
                    old_oi = prev_oi.get(tok)
                    oi_by_token[tok] = {
                        'available': True,
                        'token': tok,
                        'value': cur_oi,
                        'previous': old_oi,
                        'delta_pct': round((cur_oi - old_oi) / old_oi * 100.0, 2) if old_oi else None,
                        'ltp': float(row.get('ltp') or 0) or None,
                    }
    except Exception:
        pass

    bars_dir = OUT_DIR / 'bars'
    if save_bars:
        bars_dir.mkdir(parents=True, exist_ok=True)

    def _fetch_with_backoff(token: str, interval: str, start: datetime, end: datetime):
        for attempt in range(3):
            try:
                return client.candles('MCX', token, interval, start, end)
            except Exception as exc:
                if 'access rate' in str(exc).lower() and attempt < 2:
                    time.sleep(3.5 * (attempt + 1))
                    continue
                raise

    results = {}
    errors = {}
    for asset, contract in contracts.items():
        tf_results = {}
        bars_by_tf = {}
        # Fetch higher timeframes first so lower timeframes receive causal multi-timeframe context
        ordered_tfs = [t for t in ('1d', '1h', '5m', '15m') if t in timeframes]
        htf_parent = {'1h': '1d', '15m': '1h', '5m': '1h'}
        for tf_label in ordered_tfs:
            htf_bars = bars_by_tf.get(htf_parent.get(tf_label, ''))
            # Derive 15m deterministically from 5m when 5m succeeded (saves 25% of SmartAPI historical calls!)
            if tf_label == '15m' and bars_by_tf.get('5m') and len(bars_by_tf['5m']) >= 60:
                bars = resample_bars(bars_by_tf['5m'], minutes=15)
                bars_by_tf['15m'] = bars
                tf_results[tf_label] = analyze_timeframe(
                    bars,
                    contract_token=contract['token'],
                    rollover_window=contract['rollover_window'],
                    tf_label=tf_label,
                    higher_tf_bars=htf_bars,
                )
                continue
            interval, lookback_days = TIMEFRAMES[tf_label]
            end = now
            start = now - timedelta(days=lookback_days)
            try:
                raw = _fetch_with_backoff(contract['token'], interval, start, end)
                bars = parse_bars(raw)
                bars_by_tf[tf_label] = bars
                if save_bars and bars:
                    _atomic_write_json(
                        bars_dir / f"{asset}_{contract['symbol']}_{tf_label}.json",
                        {'asset': asset, 'symbol': contract['symbol'], 'token': contract['token'],
                         'expiry': contract['expiry'], 'timeframe': tf_label,
                         'bars': [[b['time'], b['open'], b['high'], b['low'], b['close'], b['volume']] for b in bars]},
                    )
                tf_results[tf_label] = analyze_timeframe(
                    bars,
                    contract_token=contract['token'],
                    rollover_window=contract['rollover_window'],
                    tf_label=tf_label,
                    higher_tf_bars=htf_bars,
                )
            except Exception as exc:
                tf_results[tf_label] = {'timeframe': tf_label, 'status': 'error', 'error': str(exc)[:160]}
                errors[f'{asset}:{tf_label}'] = str(exc)[:160]
            time.sleep(spacing_seconds)
        # Persist immutable contextual pattern observations (never retroactively editing prior bars)
        try:
            from driftwatch import pattern_outcomes as po
            for tf_label, tf_res in tf_results.items():
                cp = tf_res.get('contextual_pattern')
                if cp and cp.get('pattern') and cp['pattern'] != 'non_pattern':
                    po.record_observation(
                        po.OUTCOMES_DB, asset=asset, symbol=contract['symbol'], timeframe=tf_label,
                        extracted={'bar_time': cp['bar_time'], 'close': cp['close'], 'atr': cp['atr'], 'features': cp.get('key_features', {})},
                        pred=cp,
                    )
        except Exception:
            pass
        results[asset] = synthesize_commodity_technical(
            asset, contract, tf_results, oi_info=oi_by_token.get(contract['token'])
        )

    payload = {
        'as_of': datetime.now(timezone.utc).isoformat(),
        'elapsed_seconds': round(time.perf_counter() - t0, 2),
        'engine': 'driftwatch_2.0_commodity_technical',
        'independent_of_fundamentals': True,
        'paper_research_only': True,
        'assets': results,
        'errors': errors,
    }
    _atomic_write_json(OUT_DIR / 'latest.json', payload)
    return payload


if __name__ == '__main__':
    out = scan_mcx_commodities()
    print(json.dumps({
        'elapsed_seconds': out['elapsed_seconds'],
        'assets': {
            k: {
                'symbol': v['contract']['symbol'],
                'expiry': v['contract']['expiry'],
                'direction': v['technical_direction'],
                'strength': v['technical_strength'],
                'alert_worthy': v['alert_worthy'],
                'oi': v['open_interest'],
                'signals': v['signals'],
                'tfs': {tf: {'bars': d.get('bars'), 'close': d.get('last_close'), 'atr_pct': d.get('atr_pct'), 'vol_regime': d.get('volatility_regime'), 'rvol_5': d.get('rvol_5bar'), 'comp': d.get('compression_state')}
                        for tf, d in v['timeframes'].items()},
            }
            for k, v in out['assets'].items()
        },
        'errors': out['errors'],
    }, indent=2))
