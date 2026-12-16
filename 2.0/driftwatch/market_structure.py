"""DriftWatch 2.0 — Experimental Causal Market Structure Intelligence (Shadow Mode).

Purely causal, volatility-normalized (ATR) market-structure engine built on existing OHLCV data.
Zero repainting, zero hardcoded percentage thresholds across differing volatility regimes,
zero undocumented confidence weights, zero fabricated profitability probabilities.

Tracks continuously evolving structural state:
  - Causal confirmed swing pivots (HH, EH, LH, HL, EL, LL) with exact available_at timestamps.
  - Structural state progression:
      established_uptrend -> uptrend_weakening -> failed_bullish_continuation
      -> potential_bearish_reversal (CHoCH) -> established_downtrend (and symmetric mirror),
      plus range_consolidation and volatility_compression.
  - Structural events:
      bos_up / bos_down (Break of Structure),
      choch_bullish / choch_bearish (Change of Character),
      failed_breakout_up / failed_breakdown_down + reclaim,
      impulse vs corrective_pullback,
      volatility_compression / volatility_expansion.
  - Swing-derived descriptive multi-swing structures (never rigid pixel templates):
      double_top, double_bottom, head_and_shoulders, inverse_head_and_shoulders,
      contracting_triangle, bull_flag, bear_flag, trend_exhaustion.
  - Time-of-day normalized relative volume (same IST hour baseline).
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import math
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

DW_ROOT = Path(__file__).resolve().parents[1]
STRUCTURE_DB = DW_ROOT / 'runtime' / 'commodities-tech' / 'market_structure.sqlite3'
IST = ZoneInfo('Asia/Kolkata')
TF_MINUTES = {'5m': 5, '15m': 15, '1h': 60, '1d': 1440}


@contextlib.contextmanager
def _connect(db_path: Path = STRUCTURE_DB):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=20.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute('PRAGMA journal_mode=WAL')
        with conn:
            yield conn
    finally:
        conn.close()


def initialize(db_path: Path = STRUCTURE_DB) -> None:
    with _connect(db_path) as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS structure_state(
                state_key TEXT PRIMARY KEY,
                asset TEXT NOT NULL,
                contract_symbol TEXT NOT NULL,
                timeframe TEXT NOT NULL,
                structural_state TEXT NOT NULL,
                structural_bias TEXT NOT NULL,
                available_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                payload_json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS structure_observations(
                obs_id TEXT PRIMARY KEY,
                available_at TEXT NOT NULL,
                recorded_at TEXT NOT NULL,
                asset TEXT NOT NULL,
                contract_symbol TEXT NOT NULL,
                timeframe TEXT NOT NULL,
                structural_state TEXT NOT NULL,
                prev_structural_state TEXT,
                primary_event TEXT,
                descriptive_structures TEXT NOT NULL,
                last_close REAL NOT NULL,
                atr_14 REAL NOT NULL,
                payload_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS so_asset_tf ON structure_observations(asset, timeframe, available_at DESC);
        """)


def _atr_series(bars: list[dict], period: int = 14) -> list[float]:
    n = len(bars)
    if n < 2:
        return [0.0] * n
    trs = [bars[0]['high'] - bars[0]['low']]
    for i in range(1, n):
        b, p = bars[i], bars[i - 1]
        trs.append(max(b['high'] - b['low'], abs(b['high'] - p['close']), abs(b['low'] - p['close'])))
    out = []
    cur = trs[0]
    for i, tr in enumerate(trs):
        if i < period:
            cur = float(np.mean(trs[:i + 1]))
        else:
            cur = (cur * (period - 1) + tr) / period
        out.append(float(cur))
    return out


def time_of_day_rvol(bars: list[dict]) -> dict:
    """Compare latest closed bar volume against historical volume at the SAME IST hour-of-day."""
    if len(bars) < 5:
        return {'tod_rvol': None, 'same_hour_samples': 0, 'baseline_kind': 'insufficient'}
    cur = bars[-1]
    cur_hr = cur['dt'].astimezone(IST).hour
    same_hr = [b['volume'] for b in bars[:-1] if b['volume'] > 0 and b['dt'].astimezone(IST).hour == cur_hr]
    if len(same_hr) >= 5:
        med = float(np.median(same_hr[-25:]))
        return {
            'tod_rvol': round(cur['volume'] / med, 2) if med > 0 else None,
            'same_hour_samples': len(same_hr),
            'baseline_kind': 'same_ist_hour_median',
        }
    tail = [b['volume'] for b in bars[max(0, len(bars) - 25):max(1, len(bars) - 5)] if b['volume'] > 0]
    med = float(np.median(tail)) if tail else 0.0
    return {
        'tod_rvol': round(cur['volume'] / med, 2) if med > 0 else None,
        'same_hour_samples': len(same_hr),
        'baseline_kind': 'trailing_20bar_fallback',
    }


def extract_causal_swings(
    bars: list[dict],
    *,
    tf_label: str = '5m',
    confirm_bars: int = 2,
    min_swing_atr: float = 1.15,
    equal_tol_atr: float = 0.35,
) -> tuple[list[dict], list[float]]:
    """Extract strictly causal, ATR-filtered alternating swing highs and swing lows (ZERO repainting!).

    A pivot at index `i` is only known at `confirm_idx = i + confirm_bars` (when bar `confirm_idx` closes),
    and only accepted if its price displacement from the prior alternating swing is >= `min_swing_atr * ATR`.
    Every swing records both `pivot_time` and `available_at` (when it actually became causally observable).
    """
    n = len(bars)
    atrs = _atr_series(bars, period=14)
    if n < (2 * confirm_bars + 5):
        return [], atrs

    dur = timedelta(minutes=TF_MINUTES.get(tf_label, 5))
    raw_pivots: list[dict] = []

    # Strictly causal: we never inspect beyond index n-1; a pivot at i requires confirm_bars bars AFTER i
    for i in range(confirm_bars, n - confirm_bars):
        hi = bars[i]['high']
        lo = bars[i]['low']
        is_hi = all(hi >= bars[j]['high'] for j in range(i - confirm_bars, i + confirm_bars + 1) if j != i)
        is_lo = all(lo <= bars[j]['low'] for j in range(i - confirm_bars, i + confirm_bars + 1) if j != i)
        if not is_hi and not is_lo:
            continue
        confirm_idx = i + confirm_bars
        avail_dt = bars[confirm_idx]['dt'] + dur
        atr_here = max(atrs[i], bars[i]['close'] * 0.0005, 1e-6)
        if is_hi and not is_lo:
            raw_pivots.append({
                'kind': 'high', 'idx': i, 'confirm_idx': confirm_idx, 'price': float(hi),
                'pivot_time': bars[i]['time'], 'available_at': avail_dt.isoformat(), 'atr': round(atr_here, 4),
            })
        elif is_lo and not is_hi:
            raw_pivots.append({
                'kind': 'low', 'idx': i, 'confirm_idx': confirm_idx, 'price': float(lo),
                'pivot_time': bars[i]['time'], 'available_at': avail_dt.isoformat(), 'atr': round(atr_here, 4),
            })

    # Enforce alternating highs/lows with volatility-normalized minimum leg amplitude (>= min_swing_atr * ATR)
    swings: list[dict] = []
    for p in raw_pivots:
        if not swings:
            swings.append(dict(p))
            continue
        last = swings[-1]
        if p['kind'] == last['kind']:
            # Replace only with a more extreme pivot of the same kind (preserving causal availability of the stronger extreme)
            if (p['kind'] == 'high' and p['price'] > last['price']) or (p['kind'] == 'low' and p['price'] < last['price']):
                swings[-1] = dict(p)
        else:
            leg_atr = abs(p['price'] - last['price']) / max(p['atr'], last['atr'], 1e-6)
            if leg_atr >= min_swing_atr:
                p_copy = dict(p)
                p_copy['leg_atr'] = round(leg_atr, 2)
                swings.append(p_copy)

    # Label HH / EH / LH and HL / EL / LL strictly against prior confirmed swing of the same kind
    last_hi = None
    last_lo = None
    for s in swings:
        tol = equal_tol_atr * max(s['atr'], 1e-6)
        if s['kind'] == 'high':
            if last_hi is None:
                s['label'] = 'H0'
                s['delta_atr'] = 0.0
            else:
                diff = s['price'] - last_hi['price']
                s['delta_atr'] = round(diff / max(s['atr'], 1e-6), 2)
                s['label'] = 'EH' if abs(diff) <= tol else ('HH' if diff > 0 else 'LH')
            last_hi = s
        else:
            if last_lo is None:
                s['label'] = 'L0'
                s['delta_atr'] = 0.0
            else:
                diff = s['price'] - last_lo['price']
                s['delta_atr'] = round(diff / max(s['atr'], 1e-6), 2)
                s['label'] = 'EL' if abs(diff) <= tol else ('HL' if diff > 0 else 'LL')
            last_lo = s
    return swings, atrs


def _detect_descriptive_structures(swings: list[dict], bars: list[dict], atr: float) -> list[dict]:
    """Derive descriptive multi-swing structures from underlying swing relationships (not rigid templates)."""
    structures: list[dict] = []
    if len(swings) < 4 or atr <= 0:
        return structures

    highs = [s for s in swings if s['kind'] == 'high']
    lows = [s for s in swings if s['kind'] == 'low']
    last_close = float(bars[-1]['close'])

    # 1. Double Top / Double Bottom (two recent highs/lows within 0.60*ATR separated by an intervening trough/peak)
    if len(highs) >= 2:
        h1, h2 = highs[-2], highs[-1]
        between_lows = [s for s in lows if h1['idx'] < s['idx'] < h2['idx']]
        if between_lows and abs(h2['price'] - h1['price']) <= 0.60 * atr:
            neckline = min(x['price'] for x in between_lows)
            depth_atr = (max(h1['price'], h2['price']) - neckline) / atr
            if depth_atr >= 1.2:
                broken = last_close < neckline - 0.15 * atr
                structures.append({
                    'structure': 'double_top',
                    'bias': 'bearish',
                    'stage': 'neckline_broken' if broken else 'forming_near_neckline',
                    'neckline': round(neckline, 2),
                    'peaks': [round(h1['price'], 2), round(h2['price'], 2)],
                    'depth_atr': round(depth_atr, 2),
                    'available_at': h2['available_at'],
                    'description': f"Repeated failure near ₹{max(h1['price'], h2['price']):,.2f} with neckline at ₹{neckline:,.2f} ({'broken' if broken else 'intact'}).",
                })

    if len(lows) >= 2:
        l1, l2 = lows[-2], lows[-1]
        between_highs = [s for s in highs if l1['idx'] < s['idx'] < l2['idx']]
        if between_highs and abs(l2['price'] - l1['price']) <= 0.60 * atr:
            neckline = max(x['price'] for x in between_highs)
            depth_atr = (neckline - min(l1['price'], l2['price'])) / atr
            if depth_atr >= 1.2:
                broken = last_close > neckline + 0.15 * atr
                structures.append({
                    'structure': 'double_bottom',
                    'bias': 'bullish',
                    'stage': 'neckline_broken' if broken else 'forming_near_neckline',
                    'neckline': round(neckline, 2),
                    'troughs': [round(l1['price'], 2), round(l2['price'], 2)],
                    'depth_atr': round(depth_atr, 2),
                    'available_at': l2['available_at'],
                    'description': f"Repeated support defense near ₹{min(l1['price'], l2['price']):,.2f} with neckline at ₹{neckline:,.2f} ({'broken' if broken else 'intact'}).",
                })

    # 2. Head and Shoulders / Inverse Head and Shoulders (3 swing highs/lows: central extreme + failed recovery shoulder)
    if len(highs) >= 3:
        ls, hd, rs = highs[-3], highs[-2], highs[-1]
        t1 = [s for s in lows if ls['idx'] < s['idx'] < hd['idx']]
        t2 = [s for s in lows if hd['idx'] < s['idx'] < rs['idx']]
        if t1 and t2 and hd['price'] > ls['price'] + 0.45 * atr and hd['price'] > rs['price'] + 0.45 * atr:
            if abs(ls['price'] - rs['price']) <= 1.0 * atr:
                neckline = round((min(x['price'] for x in t1) + min(x['price'] for x in t2)) / 2.0, 2)
                broken = last_close < neckline - 0.15 * atr
                structures.append({
                    'structure': 'head_and_shoulders',
                    'bias': 'bearish',
                    'stage': 'neckline_broken' if broken else 'right_shoulder_failed_recovery',
                    'neckline': neckline,
                    'head': round(hd['price'], 2),
                    'shoulders': [round(ls['price'], 2), round(rs['price'], 2)],
                    'available_at': rs['available_at'],
                    'description': f"Failed recovery shoulder (₹{rs['price']:,.2f}) after exhaustion peak (₹{hd['price']:,.2f}); neckline ₹{neckline:,.2f}.",
                })

    if len(lows) >= 3:
        ls, hd, rs = lows[-3], lows[-2], lows[-1]
        p1 = [s for s in highs if ls['idx'] < s['idx'] < hd['idx']]
        p2 = [s for s in highs if hd['idx'] < s['idx'] < rs['idx']]
        if p1 and p2 and hd['price'] < ls['price'] - 0.45 * atr and hd['price'] < rs['price'] - 0.45 * atr:
            if abs(ls['price'] - rs['price']) <= 1.0 * atr:
                neckline = round((max(x['price'] for x in p1) + max(x['price'] for x in p2)) / 2.0, 2)
                broken = last_close > neckline + 0.15 * atr
                structures.append({
                    'structure': 'inverse_head_and_shoulders',
                    'bias': 'bullish',
                    'stage': 'neckline_broken' if broken else 'right_shoulder_higher_low',
                    'neckline': neckline,
                    'head': round(hd['price'], 2),
                    'shoulders': [round(ls['price'], 2), round(rs['price'], 2)],
                    'available_at': rs['available_at'],
                    'description': f"Higher low right shoulder (₹{rs['price']:,.2f}) after exhaustion trough (₹{hd['price']:,.2f}); neckline ₹{neckline:,.2f}.",
                })

    # 3. Contracting Triangle / Volatility Compression Coil (LH + HL with shrinking swing amplitude)
    if len(highs) >= 2 and len(lows) >= 2 and len(swings) >= 4:
        h_prev, h_cur = highs[-2], highs[-1]
        l_prev, l_cur = lows[-2], lows[-1]
        span_prev = h_prev['price'] - l_prev['price']
        span_cur = h_cur['price'] - l_cur['price']
        if h_cur['price'] < h_prev['price'] - 0.15 * atr and l_cur['price'] > l_prev['price'] + 0.15 * atr and span_prev > 0 and (span_cur / span_prev) <= 0.78:
            structures.append({
                'structure': 'contracting_triangle',
                'bias': 'neutral_compression',
                'stage': 'coiling',
                'upper_bound': round(h_cur['price'], 2),
                'lower_bound': round(l_cur['price'], 2),
                'compression_ratio': round(span_cur / span_prev, 2),
                'available_at': swings[-1]['available_at'],
                'description': f"Contracting swings (LH ₹{h_cur['price']:,.2f} & HL ₹{l_cur['price']:,.2f}, width {span_cur / span_prev:.0%} of prior).",
            })

    # 4. Bull Flag / Bear Flag (strong directional impulse >= 2.0*ATR followed by controlled shallow pullback 0.20..0.62)
    if len(swings) >= 3:
        s0, s1, s2 = swings[-3], swings[-2], swings[-1]
        imp = abs(s1['price'] - s0['price'])
        pb = abs(s2['price'] - s1['price'])
        imp_atr = imp / atr
        retrace = pb / imp if imp > 0 else 9.0
        if s0['kind'] == 'low' and s1['kind'] == 'high' and s2['kind'] == 'low' and imp_atr >= 2.0 and 0.18 <= retrace <= 0.62:
            if last_close >= s2['price'] and last_close <= s1['price'] + 0.5 * atr:
                structures.append({
                    'structure': 'bull_flag',
                    'bias': 'bullish',
                    'stage': 'breakout_attempt' if last_close > s1['price'] else 'controlled_pullback',
                    'impulse_atr': round(imp_atr, 2),
                    'retracement_ratio': round(retrace, 2),
                    'flag_high': round(s1['price'], 2),
                    'flag_low': round(s2['price'], 2),
                    'available_at': s2['available_at'],
                    'description': f"Bullish impulse ({imp_atr:.1f}× ATR) followed by controlled {retrace:.0%} pullback holding ₹{s2['price']:,.2f}.",
                })
        elif s0['kind'] == 'high' and s1['kind'] == 'low' and s2['kind'] == 'high' and imp_atr >= 2.0 and 0.18 <= retrace <= 0.62:
            if last_close <= s2['price'] and last_close >= s1['price'] - 0.5 * atr:
                structures.append({
                    'structure': 'bear_flag',
                    'bias': 'bearish',
                    'stage': 'breakdown_attempt' if last_close < s1['price'] else 'controlled_pullback',
                    'impulse_atr': round(imp_atr, 2),
                    'retracement_ratio': round(retrace, 2),
                    'flag_low': round(s1['price'], 2),
                    'flag_high': round(s2['price'], 2),
                    'available_at': s2['available_at'],
                    'description': f"Bearish impulse ({imp_atr:.1f}× ATR) followed by controlled {retrace:.0%} bounce capped near ₹{s2['price']:,.2f}.",
                })

    # 5. Trend Exhaustion (consecutive same-direction impulses shrinking by >= 30%)
    up_legs = [
        (swings[i]['price'] - swings[i - 1]['price']) / atr
        for i in range(1, len(swings))
        if swings[i]['kind'] == 'high' and swings[i - 1]['kind'] == 'low' and swings[i]['price'] > swings[i - 1]['price']
    ]
    dn_legs = [
        (swings[i - 1]['price'] - swings[i]['price']) / atr
        for i in range(1, len(swings))
        if swings[i]['kind'] == 'low' and swings[i - 1]['kind'] == 'high' and swings[i]['price'] < swings[i - 1]['price']
    ]
    if len(up_legs) >= 2 and up_legs[-2] >= 1.5 and up_legs[-1] < 0.70 * up_legs[-2] and highs and highs[-1]['label'] in ('HH', 'EH', 'LH'):
        structures.append({
            'structure': 'bullish_trend_exhaustion',
            'bias': 'deteriorating_bullish',
            'stage': 'momentum_shrinking',
            'prev_impulse_atr': round(up_legs[-2], 2),
            'latest_impulse_atr': round(up_legs[-1], 2),
            'available_at': swings[-1]['available_at'],
            'description': f"Smaller bullish advance ({up_legs[-1]:.1f}× ATR vs prior {up_legs[-2]:.1f}× ATR); buying momentum fading.",
        })
    if len(dn_legs) >= 2 and dn_legs[-2] >= 1.5 and dn_legs[-1] < 0.70 * dn_legs[-2] and lows and lows[-1]['label'] in ('LL', 'EL', 'HL'):
        structures.append({
            'structure': 'bearish_trend_exhaustion',
            'bias': 'deteriorating_bearish',
            'stage': 'momentum_shrinking',
            'prev_impulse_atr': round(dn_legs[-2], 2),
            'latest_impulse_atr': round(dn_legs[-1], 2),
            'available_at': swings[-1]['available_at'],
            'description': f"Smaller bearish leg ({dn_legs[-1]:.1f}× ATR vs prior {dn_legs[-2]:.1f}× ATR); selling momentum fading.",
        })

    return structures


def analyze_market_structure(
    bars: list[dict],
    *,
    asset: str,
    contract_symbol: str,
    tf_label: str = '5m',
    prior_state: str | None = None,
) -> dict:
    """Compute complete causal market-structure snapshot for a single contract timeframe.

    Strictly uses closed bars passed in; never repaints earlier observations; normalizes all
    displacements, pullbacks, and structural breaks by instrument-specific ATR_14.
    """
    n = len(bars)
    if n < 25:
        return {'status': 'insufficient_bars', 'asset': asset, 'contract_symbol': contract_symbol, 'timeframe': tf_label}

    swings, atrs = extract_causal_swings(bars, tf_label=tf_label)
    atr = max(atrs[-1], bars[-1]['close'] * 0.0005, 1e-6)
    atr_pct = round(atr / bars[-1]['close'] * 100.0, 4)
    dur = timedelta(minutes=TF_MINUTES.get(tf_label, 5))
    available_at = (bars[-1]['dt'] + dur).isoformat()
    last_close = float(bars[-1]['close'])
    prev_close = float(bars[-2]['close'])

    # Volatility regime (ATR percentile rank over trailing 50 bars)
    atr_tail = atrs[-50:]
    atr_rank = sum(1 for x in atr_tail if x <= atr) / len(atr_tail)
    vol_state = 'volatility_expansion' if atr_rank >= 0.75 else ('volatility_compression' if atr_rank <= 0.25 else 'normal_volatility')

    tod_vol = time_of_day_rvol(bars)
    highs = [s for s in swings if s['kind'] == 'high']
    lows = [s for s in swings if s['kind'] == 'low']
    recent_labels = [s['label'] for s in swings[-6:]]

    # Determine base swing regime (strictly multi-swing — never a single candle/wick!)
    hh_cnt = sum(1 for s in highs[-3:] if s['label'] == 'HH')
    hl_cnt = sum(1 for s in lows[-3:] if s['label'] == 'HL')
    lh_cnt = sum(1 for s in highs[-3:] if s['label'] == 'LH')
    ll_cnt = sum(1 for s in lows[-3:] if s['label'] == 'LL')

    last_hi = highs[-1] if highs else None
    last_lo = lows[-1] if lows else None
    prev_hi = highs[-2] if len(highs) >= 2 else None
    prev_lo = lows[-2] if len(lows) >= 2 else None

    # Key structural boundaries
    key_swing_high = last_hi['price'] if last_hi else None
    key_swing_low = last_lo['price'] if last_lo else None

    # Causal Structural Events (BOS, CHoCH, Failed Breakout + Reclaim, Impulse vs Corrective Pullback)
    events: list[dict] = []

    bullish_base = (hh_cnt >= 1 and hl_cnt >= 1 and ll_cnt == 0) or (hh_cnt >= 2 and hl_cnt >= 1)
    bearish_base = (lh_cnt >= 1 and ll_cnt >= 1 and hh_cnt == 0) or (lh_cnt >= 2 and ll_cnt >= 1)

    # 1. BOS & CHoCH on closed-candle break (>= 0.15*ATR beyond confirmed structural swing)
    bos_buf = 0.15 * atr
    if key_swing_high is not None and last_close > key_swing_high + bos_buf and prev_close <= key_swing_high + bos_buf:
        if bearish_base or (prior_state and 'downtrend' in prior_state):
            events.append({'event': 'choch_bullish', 'level': round(key_swing_high, 2), 'available_at': available_at,
                           'detail': f"Closed above prior lower high ₹{key_swing_high:,.2f} (change of character)."})
        else:
            events.append({'event': 'bos_up', 'level': round(key_swing_high, 2), 'available_at': available_at,
                           'detail': f"Break of structure above confirmed swing high ₹{key_swing_high:,.2f}."})

    if key_swing_low is not None and last_close < key_swing_low - bos_buf and prev_close >= key_swing_low - bos_buf:
        if bullish_base or (prior_state and 'uptrend' in prior_state):
            events.append({'event': 'choch_bearish', 'level': round(key_swing_low, 2), 'available_at': available_at,
                           'detail': f"Closed below prior higher low ₹{key_swing_low:,.2f} (change of character)."})
        else:
            events.append({'event': 'bos_down', 'level': round(key_swing_low, 2), 'available_at': available_at,
                           'detail': f"Break of structure below confirmed swing low ₹{key_swing_low:,.2f}."})

    # 2. Failed Breakout / Failed Breakdown & Reclaim (pushed past swing in last 2-8 bars, now closed back inside >= 0.25*ATR)
    reclaim_buf = 0.25 * atr
    look_bars = bars[-8:-1]
    if key_swing_high is not None and any(b['high'] > key_swing_high + 0.20 * atr for b in look_bars) and last_close < key_swing_high - reclaim_buf:
        events.append({'event': 'failed_breakout_up_reclaim', 'level': round(key_swing_high, 2), 'available_at': available_at,
                       'detail': f"Failed to sustain above ₹{key_swing_high:,.2f} and reclaimed back inside range."})
    if key_swing_low is not None and any(b['low'] < key_swing_low - 0.20 * atr for b in look_bars) and last_close > key_swing_low + reclaim_buf:
        events.append({'event': 'failed_breakdown_down_reclaim', 'level': round(key_swing_low, 2), 'available_at': available_at,
                       'detail': f"Failed to sustain below ₹{key_swing_low:,.2f} and reclaimed back above support."})

    # 3. Descriptive multi-swing structures
    desc_structures = _detect_descriptive_structures(swings, bars, atr)
    desc_names = [d['structure'] for d in desc_structures]

    # 4. Current leg classification: Impulse vs Corrective Pullback
    leg_type = 'consolidation'
    current_leg_atr = 0.0
    retracement_ratio = None
    if len(swings) >= 2:
        last_sw = swings[-1]
        prev_sw = swings[-2]
        prev_leg = abs(last_sw['price'] - prev_sw['price'])
        cur_move = last_close - last_sw['price']
        current_leg_atr = round(abs(cur_move) / atr, 2)
        if prev_leg > 0:
            retracement_ratio = round(abs(cur_move) / prev_leg, 2)
        if bullish_base:
            if cur_move > 0 and current_leg_atr >= 1.4:
                leg_type = 'bullish_impulse'
            elif cur_move < 0 and (retracement_ratio or 0) <= 0.68:
                leg_type = 'corrective_pullback'
            elif cur_move < 0:
                leg_type = 'deep_pullback_threatening_structure'
        elif bearish_base:
            if cur_move < 0 and current_leg_atr >= 1.4:
                leg_type = 'bearish_impulse'
            elif cur_move > 0 and (retracement_ratio or 0) <= 0.68:
                leg_type = 'corrective_pullback'
            elif cur_move > 0:
                leg_type = 'deep_bounce_threatening_structure'

    # 5. Evolving Structural State Progression (Image #5 state machine!)
    ev_names = {e['event'] for e in events}
    if 'choch_bearish' in ev_names or (bullish_base and key_swing_low is not None and last_close < key_swing_low - bos_buf):
        structural_state = 'potential_bearish_reversal'
        structural_bias = 'bearish_transition'
    elif 'choch_bullish' in ev_names or (bearish_base and key_swing_high is not None and last_close > key_swing_high + bos_buf):
        structural_state = 'potential_bullish_reversal'
        structural_bias = 'bullish_transition'
    elif bullish_base:
        if 'failed_breakout_up_reclaim' in ev_names or (last_hi and last_hi['label'] in ('EH', 'LH')):
            structural_state = 'failed_bullish_continuation'
            structural_bias = 'deteriorating_bullish'
        elif 'bullish_trend_exhaustion' in desc_names or leg_type == 'deep_pullback_threatening_structure':
            structural_state = 'uptrend_weakening'
            structural_bias = 'bullish_weakening'
        else:
            structural_state = 'established_uptrend'
            structural_bias = 'bullish'
    elif bearish_base:
        if 'failed_breakdown_down_reclaim' in ev_names or (last_lo and last_lo['label'] in ('EL', 'HL')):
            structural_state = 'failed_bearish_continuation'
            structural_bias = 'deteriorating_bearish'
        elif 'bearish_trend_exhaustion' in desc_names or leg_type == 'deep_bounce_threatening_structure':
            structural_state = 'downtrend_weakening'
            structural_bias = 'bearish_weakening'
        else:
            structural_state = 'established_downtrend'
            structural_bias = 'bearish'
    elif 'contracting_triangle' in desc_names or vol_state == 'volatility_compression':
        structural_state = 'volatility_compression'
        structural_bias = 'neutral'
    else:
        structural_state = 'range_consolidation'
        structural_bias = 'neutral'

    # Derive an experimental shadow directional observation (for prospective comparison ONLY — no arbitrary weights!)
    shadow_direction = 'neutral'
    shadow_trigger = None
    if 'bos_up' in ev_names or 'choch_bullish' in ev_names:
        shadow_direction = 'breakout_up'
        shadow_trigger = 'choch_bullish' if 'choch_bullish' in ev_names else 'bos_up'
    elif 'bos_down' in ev_names or 'choch_bearish' in ev_names:
        shadow_direction = 'breakout_down'
        shadow_trigger = 'choch_bearish' if 'choch_bearish' in ev_names else 'bos_down'
    elif 'failed_breakout_up_reclaim' in ev_names:
        shadow_direction = 'breakout_down'
        shadow_trigger = 'failed_breakout_up_reclaim'
    elif 'failed_breakdown_down_reclaim' in ev_names:
        shadow_direction = 'breakout_up'
        shadow_trigger = 'failed_breakdown_down_reclaim'
    elif any(d['stage'] == 'neckline_broken' for d in desc_structures):
        broken_d = next(d for d in desc_structures if d['stage'] == 'neckline_broken')
        shadow_direction = 'breakout_up' if broken_d['bias'] == 'bullish' else 'breakout_down'
        shadow_trigger = f"{broken_d['structure']}_neckline_broken"

    return {
        'status': 'ok',
        'asset': asset,
        'contract_symbol': contract_symbol,
        'timeframe': tf_label,
        'available_at': available_at,
        'last_bar_time': bars[-1]['time'],
        'last_close': round(last_close, 2),
        'atr_14': round(atr, 4),
        'atr_pct': atr_pct,
        'volatility_state': vol_state,
        'atr_percentile': round(atr_rank, 3),
        'tod_rvol': tod_vol,
        'structural_state': structural_state,
        'structural_bias': structural_bias,
        'swing_sequence': recent_labels,
        'confirmed_swings_count': len(swings),
        'recent_swings': swings[-6:],
        'key_swing_high': round(key_swing_high, 2) if key_swing_high is not None else None,
        'key_swing_low': round(key_swing_low, 2) if key_swing_low is not None else None,
        'leg_type': leg_type,
        'current_leg_atr': current_leg_atr,
        'retracement_ratio': retracement_ratio,
        'events': events,
        'descriptive_structures': desc_structures,
        'shadow_direction': shadow_direction,
        'shadow_trigger': shadow_trigger,
        'shadow_only': True,
        'market_direction_probability': None,
    }


def update_persistent_structure(
    bars_by_tf: dict[str, list[dict]],
    *,
    asset: str,
    contract_symbol: str,
    db_path: Path = STRUCTURE_DB,
) -> dict:
    """Update persistent causal market structure across 15m, 1h, and 5m without repainting history."""
    initialize(db_path)
    now_iso = datetime.now(timezone.utc).isoformat()
    out = {}

    with _connect(db_path) as conn:
        for tf_label in ('1h', '15m', '5m'):
            bars = bars_by_tf.get(tf_label) or []
            if len(bars) < 25:
                continue
            skey = f'{asset}:{contract_symbol}:{tf_label}'
            prev_row = conn.execute('SELECT structural_state FROM structure_state WHERE state_key=?', (skey,)).fetchone()
            prev_state = prev_row['structural_state'] if prev_row else None

            snap = analyze_market_structure(
                bars, asset=asset, contract_symbol=contract_symbol, tf_label=tf_label, prior_state=prev_state,
            )
            if snap.get('status') != 'ok':
                continue
            out[tf_label] = snap

            conn.execute(
                """INSERT INTO structure_state VALUES(?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(state_key) DO UPDATE SET
                     structural_state=excluded.structural_state,
                     structural_bias=excluded.structural_bias,
                     available_at=excluded.available_at,
                     updated_at=excluded.updated_at,
                     payload_json=excluded.payload_json""",
                (skey, asset, contract_symbol, tf_label, snap['structural_state'], snap['structural_bias'],
                 snap['available_at'], now_iso, json.dumps(snap)),
            )

            # Log append-only immutable observation on any state change, structural event, or descriptive structure
            primary_ev = snap['events'][0]['event'] if snap['events'] else None
            if prev_state != snap['structural_state'] or primary_ev or snap['descriptive_structures']:
                oid = hashlib.sha256(
                    f"{skey}|{snap['available_at']}|{snap['structural_state']}|{primary_ev}".encode('utf-8')
                ).hexdigest()[:24]
                conn.execute(
                    'INSERT OR IGNORE INTO structure_observations VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (oid, snap['available_at'], now_iso, asset, contract_symbol, tf_label,
                     snap['structural_state'], prev_state, primary_ev,
                     json.dumps([d['structure'] for d in snap['descriptive_structures']]),
                     snap['last_close'], snap['atr_14'], json.dumps(snap)),
                )
    return out
