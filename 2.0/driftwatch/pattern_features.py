"""Point-in-time contextual chart feature extraction & deterministic pattern recognition.

Shared across MCX commodities (Natural Gas, Crude Oil, Gold, Silver) and NSE equities.
Strict causal guarantees:
  - Features at index t use ONLY bars[:t+1] and higher-TF bars with timestamp <= bars[t].dt.
  - Support/resistance zones use ONLY swings confirmed strictly prior to bar t.
  - A single candlestick alone is NEVER sufficient evidence of a reversal; structural
    zone context, multi-bar trend context, or follow-through confirmation is required.
  - Initial rejection/setup signals and follow-through confirmation are emitted as
    distinct timestamped observations (never retroactively modifying earlier signals).
"""
from __future__ import annotations

import math
from datetime import datetime
from typing import Sequence

import numpy as np

PATTERN_TYPES = (
    'non_pattern',
    'resistance_rejection',
    'support_rejection',
    'breakout',
    'breakdown',
    'retest',
    'trend_exhaustion',
    'drift',
)

DIRECTION_LABELS = ('bullish', 'bearish', 'ambiguous', 'non_pattern')

FEATURE_NAMES = (
    'upper_wick_ratio',
    'lower_wick_ratio',
    'body_ratio',
    'body_signed_ratio',
    'close_pos_in_range',
    'bar_range_atr',
    'prev_upper_wick_ratio',
    'prev_lower_wick_ratio',
    'prev_close_pos',
    'two_bar_reversal_confirm',
    'trend_slope_atr',
    'trend_r2',
    'path_efficiency',
    'net_move_20_pct',
    'hh_hl_score',
    'lh_ll_score',
    'dist_from_20_high_atr',
    'dist_from_20_low_atr',
    'dist_to_resistance_atr',
    'dist_to_support_atr',
    'resistance_touches',
    'support_touches',
    'zone_position',
    'failed_breakout_flag',
    'failed_breakdown_flag',
    'breakout_up_flag',
    'breakdown_down_flag',
    'retest_hold_flag',
    'rvol_last',
    'rvol_5bar',
    'atr_pct',
    'atr_percentile',
    'compression_ratio',
    'vol_expansion_ratio',
    'htf_trend_slope_atr',
    'htf_r2',
    'htf_alignment',
)


def _bar_dict(b) -> dict:
    if isinstance(b, dict):
        return b
    return {
        'time': b.time.isoformat() if hasattr(b.time, 'isoformat') else str(b.time),
        'dt': b.time if isinstance(b.time, datetime) else datetime.fromisoformat(str(b.time)),
        'open': float(b.open), 'high': float(b.high), 'low': float(b.low),
        'close': float(b.close), 'volume': float(b.volume),
    }


def _atr_series(highs: np.ndarray, lows: np.ndarray, closes: np.ndarray, period: int = 14) -> np.ndarray:
    n = len(closes)
    if n < 2:
        return np.array([max(highs[0] - lows[0], 1e-6)], dtype=float)
    trs = np.maximum(
        highs[1:] - lows[1:],
        np.maximum(np.abs(highs[1:] - closes[:-1]), np.abs(lows[1:] - closes[:-1])),
    )
    out = np.empty(len(trs), dtype=float)
    if len(trs) < period:
        out[:] = np.maximum(np.cumsum(trs) / np.arange(1, len(trs) + 1), 1e-6)
        return out
    cur = float(np.mean(trs[:period]))
    out[:period] = max(cur, 1e-6)
    for i in range(period, len(trs)):
        cur = (cur * (period - 1) + float(trs[i])) / period
        out[i] = max(cur, 1e-6)
    return out


def _causal_sr_zones(highs: np.ndarray, lows: np.ndarray, closes: np.ndarray, atr: float,
                     lookback: int = 80, swing: int = 2) -> tuple[dict | None, dict | None]:
    """Build support/resistance zones strictly from closed bars strictly BEFORE current bar."""
    n = len(closes)
    if n < 2 * swing + 3:
        return None, None
    start = max(0, n - lookback)
    h = highs[start:]
    l = lows[start:]
    c_ref = float(closes[-1])
    tol = max(atr * 0.65, c_ref * 0.002)
    m = len(h)
    raw_hi, raw_lo = [], []
    # Confirmed pivots: right side up to i+swing must lie strictly within historical prefix
    for i in range(swing, m - swing):
        hi = float(h[i])
        lo = float(l[i])
        if hi >= float(np.max(h[i - swing:i + swing + 1])):
            raw_hi.append(hi)
        if lo <= float(np.min(l[i - swing:i + swing + 1])):
            raw_lo.append(lo)

    def _cluster(vals: list[float]) -> list[dict]:
        clusters = []
        for v in sorted(vals):
            for cl in clusters:
                if abs(v - cl['level']) <= tol:
                    cl['vals'].append(v)
                    cl['level'] = float(np.mean(cl['vals']))
                    cl['touches'] = len(cl['vals'])
                    break
            else:
                clusters.append({'level': v, 'touches': 1, 'vals': [v]})
        return [{'level': cl['level'], 'touches': cl['touches']} for cl in clusters]

    res_list = [z for z in _cluster(raw_hi) if z['level'] >= c_ref - 0.5 * atr]
    sup_list = [z for z in _cluster(raw_lo) if z['level'] <= c_ref + 0.5 * atr]
    nearest_res = min(res_list, key=lambda z: abs(z['level'] - c_ref)) if res_list else None
    nearest_sup = min(sup_list, key=lambda z: abs(z['level'] - c_ref)) if sup_list else None
    return nearest_sup, nearest_res


def _candle_anatomy(o: float, h: float, l: float, c: float) -> tuple[float, float, float, float, float]:
    span = max(h - l, 1e-9)
    body = abs(c - o)
    upper = max(0.0, h - max(o, c))
    lower = max(0.0, min(o, c) - l)
    return (
        upper / span,
        lower / span,
        body / span,
        (c - o) / span,
        (c - l) / span,
    )


def _hh_hl_structure(highs: np.ndarray, lows: np.ndarray, window: int = 20) -> tuple[float, float]:
    """Quantify higher-high/higher-low vs lower-high/lower-low structure over 4 consecutive sub-blocks."""
    h = highs[-window:]
    l = lows[-window:]
    m = len(h)
    if m < 8:
        return 0.0, 0.0
    step = max(2, m // 4)
    blk_hi = [float(np.max(h[i:i + step])) for i in range(0, m - step + 1, step)][:4]
    blk_lo = [float(np.min(l[i:i + step])) for i in range(0, m - step + 1, step)][:4]
    if len(blk_hi) < 2:
        return 0.0, 0.0
    pairs = len(blk_hi) - 1
    hh = sum(1 for i in range(pairs) if blk_hi[i + 1] > blk_hi[i])
    hl = sum(1 for i in range(pairs) if blk_lo[i + 1] > blk_lo[i])
    lh = sum(1 for i in range(pairs) if blk_hi[i + 1] < blk_hi[i])
    ll = sum(1 for i in range(pairs) if blk_lo[i + 1] < blk_lo[i])
    return round((hh + hl) / (2.0 * pairs), 3), round((lh + ll) / (2.0 * pairs), 3)


def extract_features(bars: Sequence, idx: int | None = None, *,
                     higher_tf_bars: Sequence | None = None,
                     rollover_window: bool = False) -> dict | None:
    """Extract all 37 point-in-time contextual OHLCV features strictly using bars[:idx+1]."""
    if not bars:
        return None
    end = len(bars) - 1 if idx is None else int(idx)
    if end < 15 or end >= len(bars):
        return None

    prefix = [_bar_dict(b) for b in bars[:end + 1]]
    opens = np.array([b['open'] for b in prefix], dtype=float)
    highs = np.array([b['high'] for b in prefix], dtype=float)
    lows = np.array([b['low'] for b in prefix], dtype=float)
    closes = np.array([b['close'] for b in prefix], dtype=float)
    vols = np.array([b['volume'] for b in prefix], dtype=float)

    atr_s = _atr_series(highs, lows, closes, period=14)
    atr = float(atr_s[-1])
    last_c = float(closes[-1])
    prev_c = float(closes[-2])
    atr_pct = (atr / last_c * 100.0) if last_c > 0 else 0.0
    tail_atr = atr_s[-50:]
    atr_pctile = float(np.mean(tail_atr <= atr)) if len(tail_atr) >= 5 else 0.5
    prior_atr = float(np.mean(atr_s[-17:-3])) if len(atr_s) >= 17 else atr
    recent_atr = float(np.mean(atr_s[-3:])) if len(atr_s) >= 3 else atr
    vol_expansion = recent_atr / max(prior_atr, 1e-9)

    # Candle anatomy (current and previous)
    up_w, lo_w, body_r, body_signed, close_pos = _candle_anatomy(opens[-1], highs[-1], lows[-1], closes[-1])
    p_up_w, p_lo_w, _, p_body_signed, p_close_pos = _candle_anatomy(opens[-2], highs[-2], lows[-2], closes[-2])
    bar_range_atr = float(highs[-1] - lows[-1]) / max(atr, 1e-9)

    # Multi-candle rejection + follow-through confirmation (NEVER single candle alone!)
    # +1 = prior bar rejected lower wick & current bar confirmed bullish close above prior midpoint/high
    # -1 = prior bar rejected upper wick & current bar confirmed bearish close below prior midpoint/low
    prev_mid = 0.5 * (highs[-2] + lows[-2])
    two_bar_confirm = 0.0
    if p_lo_w >= 0.40 and p_close_pos >= 0.50 and closes[-1] > max(opens[-1], prev_mid) and closes[-1] > closes[-2]:
        two_bar_confirm = 1.0
    elif p_up_w >= 0.40 and p_close_pos <= 0.50 and closes[-1] < min(opens[-1], prev_mid) and closes[-1] < closes[-2]:
        two_bar_confirm = -1.0

    # Trend context (trailing 20 bars)
    w = min(20, len(closes))
    wc = closes[-w:]
    x = np.arange(w, dtype=float)
    slope = float(np.polyfit(x, wc, 1)[0]) if w >= 3 else 0.0
    trend_slope_atr = slope / max(atr, 1e-9)
    corr = float(np.corrcoef(x, wc)[0, 1]) if np.std(wc) > 0 else 0.0
    trend_r2 = corr * corr if math.isfinite(corr) else 0.0
    diffs = np.diff(wc)
    travelled = float(np.sum(np.abs(diffs)))
    efficiency = abs(float(wc[-1] - wc[0])) / travelled if travelled > 0 else 0.0
    net_move_20_pct = (float(wc[-1]) / float(wc[0]) - 1.0) * 100.0 if wc[0] > 0 else 0.0
    hh_hl, lh_ll = _hh_hl_structure(highs, lows, window=w)

    hi20 = float(np.max(highs[-w:]))
    lo20 = float(np.min(lows[-w:]))
    dist_hi20_atr = (hi20 - last_c) / max(atr, 1e-9)
    dist_lo20_atr = (last_c - lo20) / max(atr, 1e-9)

    # Causal S/R built strictly from bars BEFORE current bar (prefix[:-1])
    sup, res = _causal_sr_zones(highs[:-1], lows[:-1], closes[:-1], atr, lookback=80, swing=2)
    dist_res_atr = ((res['level'] - last_c) / atr) if res else 4.0
    dist_sup_atr = ((last_c - sup['level']) / atr) if sup else 4.0
    res_touches = float(res['touches']) if res else 0.0
    sup_touches = float(sup['touches']) if sup else 0.0
    if res and sup and res['level'] > sup['level']:
        zone_pos = float(np.clip((last_c - sup['level']) / (res['level'] - sup['level']), -0.5, 1.5))
    else:
        zone_pos = float(np.clip((last_c - lo20) / max(hi20 - lo20, 1e-9), 0.0, 1.0))

    # Failed breakouts/breakdowns, confirmed breakouts/breakdowns, and retests (rollover-safe!)
    discontinuity = bool(rollover_window and abs(last_c - prev_c) / max(atr, 1e-9) > 6.0)
    failed_bo, failed_bd, bo_up, bd_down, retest_flag = 0.0, 0.0, 0.0, 0.0, 0.0
    if not discontinuity:
        if res:
            rlvl = res['level']
            # Failed breakout: pierced above resistance on current or previous bar, then closed back below resistance
            if (highs[-1] > rlvl + 0.1 * atr and last_c < rlvl) or (closes[-2] > rlvl and last_c < rlvl - 0.1 * atr):
                failed_bo = 1.0
            elif last_c > rlvl + 0.1 * atr and prev_c <= rlvl + 0.1 * atr:
                bo_up = 1.0
            elif len(closes) >= 8 and any(closes[-6:-1] > rlvl) and abs(lows[-1] - rlvl) <= 0.55 * atr and last_c >= rlvl:
                retest_flag = 1.0
        if sup:
            slvl = sup['level']
            if (lows[-1] < slvl - 0.1 * atr and last_c > slvl) or (closes[-2] < slvl and last_c > slvl + 0.1 * atr):
                failed_bd = 1.0
            elif last_c < slvl - 0.1 * atr and prev_c >= slvl - 0.1 * atr:
                bd_down = 1.0
            elif len(closes) >= 8 and any(closes[-6:-1] < slvl) and abs(highs[-1] - slvl) <= 0.55 * atr and last_c <= slvl:
                retest_flag = -1.0

    # Relative volume & range compression
    base_v = vols[max(0, len(vols) - 25):max(1, len(vols) - 5)] if len(vols) > 10 else vols[:-1]
    pos_v = base_v[base_v > 0]
    med_v = float(np.median(pos_v)) if len(pos_v) else 0.0
    rvol_last = float(vols[-1] / med_v) if med_v > 0 else 1.0
    rvol_5 = float(np.mean(vols[-5:]) / med_v) if med_v > 0 else 1.0
    short_rng = float(np.max(highs[-5:]) - np.min(lows[-5:]))
    long_rng = max(hi20 - lo20, 1e-9)
    comp_ratio = short_rng / long_rng

    # Multi-timeframe causal trend context (strictly higher_tf.dt <= current bar dt!)
    htf_slope_atr, htf_r2, htf_align = 0.0, 0.0, 0.0
    if higher_tf_bars:
        cur_dt = prefix[-1]['dt']
        htf = [_bar_dict(b) for b in higher_tf_bars]
        htf_causal = [b for b in htf if b['dt'] <= cur_dt]
        if len(htf_causal) >= 12:
            hc = np.array([b['close'] for b in htf_causal[-20:]], dtype=float)
            hh = np.array([b['high'] for b in htf_causal[-20:]], dtype=float)
            hl = np.array([b['low'] for b in htf_causal[-20:]], dtype=float)
            hatr = float(_atr_series(hh, hl, hc, period=14)[-1])
            hx = np.arange(len(hc), dtype=float)
            htf_slope_atr = float(np.polyfit(hx, hc, 1)[0]) / max(hatr, 1e-9)
            hcorr = float(np.corrcoef(hx, hc)[0, 1]) if np.std(hc) > 0 else 0.0
            htf_r2 = hcorr * hcorr if math.isfinite(hcorr) else 0.0
            if abs(htf_slope_atr) >= 0.05 and abs(trend_slope_atr) >= 0.05:
                htf_align = 1.0 if (htf_slope_atr * trend_slope_atr > 0) else -1.0

    feats = {
        'upper_wick_ratio': round(up_w, 4),
        'lower_wick_ratio': round(lo_w, 4),
        'body_ratio': round(body_r, 4),
        'body_signed_ratio': round(body_signed, 4),
        'close_pos_in_range': round(close_pos, 4),
        'bar_range_atr': round(bar_range_atr, 4),
        'prev_upper_wick_ratio': round(p_up_w, 4),
        'prev_lower_wick_ratio': round(p_lo_w, 4),
        'prev_close_pos': round(p_close_pos, 4),
        'two_bar_reversal_confirm': round(two_bar_confirm, 4),
        'trend_slope_atr': round(trend_slope_atr, 4),
        'trend_r2': round(trend_r2, 4),
        'path_efficiency': round(efficiency, 4),
        'net_move_20_pct': round(net_move_20_pct, 4),
        'hh_hl_score': round(hh_hl, 4),
        'lh_ll_score': round(lh_ll, 4),
        'dist_from_20_high_atr': round(dist_hi20_atr, 4),
        'dist_from_20_low_atr': round(dist_lo20_atr, 4),
        'dist_to_resistance_atr': round(float(np.clip(dist_res_atr, -5.0, 5.0)), 4),
        'dist_to_support_atr': round(float(np.clip(dist_sup_atr, -5.0, 5.0)), 4),
        'resistance_touches': round(res_touches, 2),
        'support_touches': round(sup_touches, 2),
        'zone_position': round(zone_pos, 4),
        'failed_breakout_flag': failed_bo,
        'failed_breakdown_flag': failed_bd,
        'breakout_up_flag': bo_up,
        'breakdown_down_flag': bd_down,
        'retest_hold_flag': retest_flag,
        'rvol_last': round(float(np.clip(rvol_last, 0.0, 10.0)), 4),
        'rvol_5bar': round(float(np.clip(rvol_5, 0.0, 10.0)), 4),
        'atr_pct': round(atr_pct, 4),
        'atr_percentile': round(atr_pctile, 4),
        'compression_ratio': round(comp_ratio, 4),
        'vol_expansion_ratio': round(float(np.clip(vol_expansion, 0.0, 5.0)), 4),
        'htf_trend_slope_atr': round(htf_slope_atr, 4),
        'htf_r2': round(htf_r2, 4),
        'htf_alignment': htf_align,
    }
    return {
        'bar_time': prefix[-1]['time'],
        'close': round(last_c, 4),
        'atr': round(atr, 4),
        'nearest_support': round(sup['level'], 4) if sup else None,
        'nearest_resistance': round(res['level'], 4) if res else None,
        'discontinuity_guard': discontinuity,
        'features': feats,
    }


def feature_vector(feat_dict: dict) -> np.ndarray:
    f = feat_dict['features'] if 'features' in feat_dict else feat_dict
    return np.array([float(f.get(k, 0.0)) for k in FEATURE_NAMES], dtype=np.float32)


def classify_deterministic(extracted: dict) -> dict:
    """Contextual multi-bar deterministic pattern recognizer (single candle alone NEVER triggers reversal).

    Returns:
      pattern: one of PATTERN_TYPES
      direction: 'bullish' | 'bearish' | 'ambiguous' | 'non_pattern'
      stage: 'initial_signal' | 'confirmed_followthrough' | 'none'
      pattern_confidence: float in [0, 1] (recognition confidence, NOT market-direction probability!)
      market_direction_probability: always None
      reasons: list[str]
    """
    f = extracted['features']
    if extracted.get('discontinuity_guard'):
        return {
            'pattern': 'non_pattern', 'direction': 'non_pattern', 'stage': 'none',
            'pattern_confidence': 0.0, 'market_direction_probability': None,
            'reasons': ['Rollover discontinuity guard active'],
        }

    reasons = []
    # 1. Breakout / Breakdown with contextual volume & trend/range support
    if f['breakout_up_flag'] >= 1.0 and f['close_pos_in_range'] >= 0.55 and (f['rvol_last'] >= 1.25 or f['rvol_5bar'] >= 1.2):
        conf = min(0.95, 0.55 + 0.12 * min(f['resistance_touches'], 3) + 0.10 * min(f['rvol_last'] - 1.0, 1.5))
        reasons.append(f"Close broke prior resistance ({extracted.get('nearest_resistance')}) on rvol {f['rvol_last']:.2f}x")
        return {'pattern': 'breakout', 'direction': 'bullish', 'stage': 'initial_signal',
                'pattern_confidence': round(conf, 3), 'market_direction_probability': None, 'reasons': reasons}

    if f['breakdown_down_flag'] >= 1.0 and f['close_pos_in_range'] <= 0.45 and (f['rvol_last'] >= 1.25 or f['rvol_5bar'] >= 1.2):
        conf = min(0.95, 0.55 + 0.12 * min(f['support_touches'], 3) + 0.10 * min(f['rvol_last'] - 1.0, 1.5))
        reasons.append(f"Close broke prior support ({extracted.get('nearest_support')}) on rvol {f['rvol_last']:.2f}x")
        return {'pattern': 'breakdown', 'direction': 'bearish', 'stage': 'initial_signal',
                'pattern_confidence': round(conf, 3), 'market_direction_probability': None, 'reasons': reasons}

    # 2. Contextual Retest Hold (bullish or bearish)
    if f['retest_hold_flag'] == 1.0 and f['close_pos_in_range'] >= 0.50:
        conf = min(0.90, 0.58 + 0.10 * min(f['resistance_touches'], 3))
        reasons.append(f"Bullish retest hold at broken resistance ({extracted.get('nearest_resistance')})")
        return {'pattern': 'retest', 'direction': 'bullish', 'stage': 'confirmed_followthrough',
                'pattern_confidence': round(conf, 3), 'market_direction_probability': None, 'reasons': reasons}
    if f['retest_hold_flag'] == -1.0 and f['close_pos_in_range'] <= 0.50:
        conf = min(0.90, 0.58 + 0.10 * min(f['support_touches'], 3))
        reasons.append(f"Bearish retest hold at broken support ({extracted.get('nearest_support')})")
        return {'pattern': 'retest', 'direction': 'bearish', 'stage': 'confirmed_followthrough',
                'pattern_confidence': round(conf, 3), 'market_direction_probability': None, 'reasons': reasons}

    # 3. Contextual Resistance Rejection (requires zone proximity + prior approach OR two-bar confirmation; NEVER a lone candle in flat chop!)
    at_resistance = (abs(f['dist_to_resistance_atr']) <= 0.65 and f['resistance_touches'] >= 1) or f['failed_breakout_flag'] >= 1.0
    approached_up = (f['trend_slope_atr'] >= 0.05 and f['net_move_20_pct'] >= 0.35) or f['two_bar_reversal_confirm'] == -1.0
    if at_resistance and approached_up and (f['failed_breakout_flag'] >= 1.0 or f['two_bar_reversal_confirm'] == -1.0 or (f['upper_wick_ratio'] >= 0.45 and f['close_pos_in_range'] <= 0.40)):
        stage = 'confirmed_followthrough' if f['two_bar_reversal_confirm'] == -1.0 else 'initial_signal'
        conf = min(0.92, 0.50 + 0.15 * f['failed_breakout_flag'] + 0.15 * (stage == 'confirmed_followthrough') + 0.10 * min(f['resistance_touches'], 2))
        reasons.append('Contextual resistance rejection' + (' with failed breakout' if f['failed_breakout_flag'] else '') + (' + follow-through candle' if stage == 'confirmed_followthrough' else ''))
        return {'pattern': 'resistance_rejection', 'direction': 'bearish', 'stage': stage,
                'pattern_confidence': round(conf, 3), 'market_direction_probability': None, 'reasons': reasons}

    # 4. Contextual Support Rejection (requires zone proximity + prior downward approach OR two-bar confirmation; NEVER a lone candle in flat chop!)
    at_support = (abs(f['dist_to_support_atr']) <= 0.65 and f['support_touches'] >= 1) or f['failed_breakdown_flag'] >= 1.0
    approached_down = (f['trend_slope_atr'] <= -0.05 and f['net_move_20_pct'] <= -0.35) or f['two_bar_reversal_confirm'] == 1.0
    if at_support and approached_down and (f['failed_breakdown_flag'] >= 1.0 or f['two_bar_reversal_confirm'] == 1.0 or (f['lower_wick_ratio'] >= 0.45 and f['close_pos_in_range'] >= 0.60)):
        stage = 'confirmed_followthrough' if f['two_bar_reversal_confirm'] == 1.0 else 'initial_signal'
        conf = min(0.92, 0.50 + 0.15 * f['failed_breakdown_flag'] + 0.15 * (stage == 'confirmed_followthrough') + 0.10 * min(f['support_touches'], 2))
        reasons.append('Contextual support rejection' + (' with failed breakdown' if f['failed_breakdown_flag'] else '') + (' + follow-through candle' if stage == 'confirmed_followthrough' else ''))
        return {'pattern': 'support_rejection', 'direction': 'bullish', 'stage': stage,
                'pattern_confidence': round(conf, 3), 'market_direction_probability': None, 'reasons': reasons}

    # 5. Trend Exhaustion (extended trend + losing efficiency + opposing two-bar confirmation OR climax vol wick)
    if abs(f['trend_slope_atr']) >= 0.14 and f['trend_r2'] >= 0.45:
        if f['trend_slope_atr'] > 0 and (f['two_bar_reversal_confirm'] == -1.0 or (f['upper_wick_ratio'] >= 0.45 and f['rvol_last'] >= 1.6 and f['body_signed_ratio'] < 0)):
            stage = 'confirmed_followthrough' if f['two_bar_reversal_confirm'] == -1.0 else 'initial_signal'
            reasons.append(f"Uptrend exhaustion (slope={f['trend_slope_atr']:+.2f} ATR/bar, R²={f['trend_r2']:.2f}) with reversal pressure")
            return {'pattern': 'trend_exhaustion', 'direction': 'bearish', 'stage': stage,
                    'pattern_confidence': round(min(0.88, 0.52 + 0.18 * (stage == 'confirmed_followthrough') + 0.12 * f['trend_r2']), 3),
                    'market_direction_probability': None, 'reasons': reasons}
        if f['trend_slope_atr'] < 0 and (f['two_bar_reversal_confirm'] == 1.0 or (f['lower_wick_ratio'] >= 0.45 and f['rvol_last'] >= 1.6 and f['body_signed_ratio'] > 0)):
            stage = 'confirmed_followthrough' if f['two_bar_reversal_confirm'] == 1.0 else 'initial_signal'
            reasons.append(f"Downtrend exhaustion (slope={f['trend_slope_atr']:+.2f} ATR/bar, R²={f['trend_r2']:.2f}) with reversal pressure")
            return {'pattern': 'trend_exhaustion', 'direction': 'bullish', 'stage': stage,
                    'pattern_confidence': round(min(0.88, 0.52 + 0.18 * (stage == 'confirmed_followthrough') + 0.12 * f['trend_r2']), 3),
                    'market_direction_probability': None, 'reasons': reasons}

    # 6. Sustained Directional Drift (consistent HH/HL or LH/LL + high R² + path efficiency)
    if f['trend_r2'] >= 0.62 and f['path_efficiency'] >= 0.35 and abs(f['net_move_20_pct']) >= 0.35:
        if f['trend_slope_atr'] > 0.08 and f['hh_hl_score'] >= 0.5:
            conf = min(0.92, 0.45 + 0.30 * f['trend_r2'] + 0.20 * f['path_efficiency'])
            reasons.append(f"Bullish drift (R²={f['trend_r2']:.2f}, eff={f['path_efficiency']:.2f}, HH/HL={f['hh_hl_score']:.2f})")
            return {'pattern': 'drift', 'direction': 'bullish', 'stage': 'initial_signal',
                    'pattern_confidence': round(conf, 3), 'market_direction_probability': None, 'reasons': reasons}
        if f['trend_slope_atr'] < -0.08 and f['lh_ll_score'] >= 0.5:
            conf = min(0.92, 0.45 + 0.30 * f['trend_r2'] + 0.20 * f['path_efficiency'])
            reasons.append(f"Bearish drift (R²={f['trend_r2']:.2f}, eff={f['path_efficiency']:.2f}, LH/LL={f['lh_ll_score']:.2f})")
            return {'pattern': 'drift', 'direction': 'bearish', 'stage': 'initial_signal',
                    'pattern_confidence': round(conf, 3), 'market_direction_probability': None, 'reasons': reasons}

    return {
        'pattern': 'non_pattern', 'direction': 'non_pattern', 'stage': 'none',
        'pattern_confidence': 0.0, 'market_direction_probability': None,
        'reasons': ['No contextual multi-bar chart structure confirmed'],
    }
