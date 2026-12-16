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
    sys.path.append(str(DW_ROOT))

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

TF_MINUTES = {'5m': 5, '15m': 15, '1h': 60}

# Conservative estimated MCX round-trip transaction costs (% of notional):
# CTT (0.01% sell-side non-agri) + exchange/SEBI/stamp/brokerage + 1-2 tick slippage
MCX_ROUNDTRIP_COST_PCT = {
    'natural_gas': 0.08,
    'crude_oil': 0.05,
    'gold': 0.04,
    'silver': 0.05,
}


def split_closed_and_forming(bars: list[dict], tf_label: str, now: datetime | None = None) -> tuple[list[dict], dict | None]:
    """Strictly separate fully CLOSED candles from any currently FORMING candle (zero incomplete-bar leakage!)."""
    if not bars:
        return [], None
    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    now_ist = now_utc.astimezone(IST)
    closed = []
    forming = None
    for b in bars:
        dt = b['dt']
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=IST)
        if tf_label == '1d':
            # Daily MCX bar closes at 23:55 IST (or 23:30 IST in US DST); today's bar is NEVER closed mid-session!
            b_day = dt.astimezone(IST).date()
            if b_day < now_ist.date():
                closed.append(b)
            elif b_day == now_ist.date():
                if (now_ist.hour, now_ist.minute) >= (23, 55):
                    closed.append(b)
                else:
                    forming = b
        else:
            dur = timedelta(minutes=TF_MINUTES.get(tf_label, 5))
            bar_end_utc = dt.astimezone(timezone.utc) + dur
            if bar_end_utc <= now_utc:
                closed.append(b)
            else:
                forming = b
    return closed, forming


def detect_provisional_early_warning(asset: str, contract: dict, tf_results: dict[str, dict], *,
                                     live_ltp: float | None, feed_time: str | None = None,
                                     forming_5m: dict | None = None,
                                     prev_ltp: float | None = None) -> dict | None:
    """Stage 1 Early Warning: detect a GENUINE FRESH live-price crossing of an intact closed S/R level.

    Strict anti-repeat & anti-stale rules:
      - Support breakdown ('down'): prior closed 5m close MUST be strictly on/above support
        (last_closed_5m >= level) AND live_ltp <= level - buf AND live_ltp < last_closed_5m.
        If price was already below support at the previous close (e.g. 148,150 vs 148,266.78)
        or bounced upward from it (148,150 -> 148,185), this is NOT a fresh breakdown!
      - Resistance breakout ('up'): prior closed 5m close MUST be strictly on/below resistance
        (last_closed_5m <= level) AND live_ltp >= level + buf AND live_ltp > last_closed_5m.
      - Uses ONLY strictly closed S/R levels from closed prior candles.
    """
    if not live_ltp or not math.isfinite(live_ltp) or live_ltp <= 0 or contract.get('rollover_window'):
        return None
    tf15 = tf_results.get('15m') or {}
    tf1h = tf_results.get('1h') or {}
    tf5 = tf_results.get('5m') or {}
    if tf15.get('status') != 'ok' and tf5.get('status') != 'ok':
        return None

    atr = float(tf15.get('atr_14') or tf5.get('atr_14') or (live_ltp * 0.002))
    tick = float(contract.get('tick_size') or 0.1)
    buf = max(0.15 * atr, tick)
    last_closed_5m = float(tf5.get('last_close') or tf15.get('last_close') or live_ltp)
    obs_bar_time = tf5.get('last_bar_time') or tf15.get('last_bar_time')

    # Check closed 15m and 1h S/R zones first (higher structural significance), then >=3-touch 5m zones
    candidates = []
    for label, tf in (('15m', tf15), ('1h', tf1h), ('5m', tf5)):
        if tf.get('status') != 'ok':
            continue
        sr = tf.get('support_resistance') or {}
        res = sr.get('nearest_resistance')
        sup = sr.get('nearest_support')
        min_touches = 1 if label in ('15m', '1h') else 3
        if res and res.get('touches', 0) >= min_touches:
            lvl = float(res['level'])
            # Strictly intact prior closed bar (at/below resistance) + moving UP across resistance
            prev_ok = (prev_ltp is None) or (live_ltp > prev_ltp)
            if last_closed_5m <= lvl and live_ltp >= lvl + buf and live_ltp > last_closed_5m and prev_ok:
                candidates.append(('provisional_breakout_up', label, lvl, res.get('touches', 1)))
        if sup and sup.get('touches', 0) >= min_touches:
            lvl = float(sup['level'])
            # Strictly intact prior closed bar (at/above support) + moving DOWN across support
            prev_ok = (prev_ltp is None) or (live_ltp < prev_ltp)
            if last_closed_5m >= lvl and live_ltp <= lvl - buf and live_ltp < last_closed_5m and prev_ok:
                candidates.append(('provisional_breakdown_down', label, lvl, sup.get('touches', 1)))

    if not candidates:
        return None
    direction, tf_src, level, touches = candidates[0]
    forming_vol = float(forming_5m['volume']) if forming_5m else None
    return {
        'asset': asset,
        'symbol': contract['symbol'],
        'expiry': contract['expiry'],
        'stage': 'early_warning_provisional',
        'confirmed': False,
        'candle_closed': False,
        'direction': direction,
        'level_source_tf': tf_src,
        'crossed_level': round(level, 2),
        'level_touches': touches,
        'live_ltp': round(live_ltp, 2),
        'last_closed_5m': round(last_closed_5m, 2),
        'last_closed_5m_bar': obs_bar_time,
        'atr_ref': round(atr, 4),
        'distance_beyond_atr': round(abs(live_ltp - level) / max(atr, 1e-9), 2),
        'forming_5m_volume': forming_vol,
        'feed_time': feed_time,
        'detected_at': datetime.now(timezone.utc).isoformat(),
        'market_direction_probability': None,
        'note': f"Provisional fresh crossing: live price ₹{live_ltp:,.2f} crossed intact closed {tf_src} {'resistance' if 'up' in direction else 'support'} ₹{level:,.2f} from prior close ₹{last_closed_5m:,.2f} (candle still forming; awaiting close confirmation).",
    }


def _atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding='utf-8')
    tmp.replace(path)


def select_active_contracts(master: list[dict], now: datetime | None = None) -> dict[str, dict]:
    """Select active liquid MCX futures contract per commodity with rollover-safe transition.

    Rollover discipline:
      - NEVER stitch or compare prices across two different contracts.
      - When the front contract is within <= 3 calendar days of expiry AND a next-month contract exists,
        independently promote the next-month liquid contract as the active monitored series (monitoring
        its own pure price, volume, and S/R), while preserving expiring-contract metadata separately
        so Crude Oil (or any commodity) is NEVER blinded near expiry!
    """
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
        expiring_info = None
        active_exp, active_days, active_row = front_exp, front_days, front_row
        contract_role = 'front_month'
        if front_days <= 3 and len(cands) > 1:
            # Promote next liquid contract so the scanner continues cleanly on its own single-token OHLCV
            expiring_info = {
                'symbol': front_row['symbol'], 'token': str(front_row['token']),
                'expiry': front_exp.isoformat(), 'days_to_expiry': front_days,
            }
            active_exp, active_days, active_row = cands[1]
            contract_role = 'next_liquid_during_rollover'
            if len(cands) > 2:
                n_exp, n_days, n_row = cands[2]
                next_info = {'symbol': n_row['symbol'], 'token': str(n_row['token']), 'expiry': n_exp.isoformat(), 'days_to_expiry': n_days}
        elif len(cands) > 1:
            n_exp, n_days, n_row = cands[1]
            next_info = {'symbol': n_row['symbol'], 'token': str(n_row['token']), 'expiry': n_exp.isoformat(), 'days_to_expiry': n_days}
        selected[asset] = {
            'asset': asset,
            'root': root,
            'symbol': active_row['symbol'],
            'token': str(active_row['token']),
            'expiry': active_exp.isoformat(),
            'days_to_expiry': active_days,
            'tick_size': float(active_row.get('tick_size') or 100) / 100.0,
            'lot_size': int(float(active_row.get('lotsize') or 1)),
            'rollover_window': False if contract_role == 'next_liquid_during_rollover' else (active_days <= 3),
            'contract_role': contract_role,
            'expiring_contract': expiring_info,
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

    # Recent structural range (last 12 closed bars before latest) & 6-bar momentum to prevent dead-cat bounce mislabeling
    rec_slice = bars[max(0, n - 13):n - 1] if n >= 4 else bars[:-1]
    recent_12_high = float(max(b['high'] for b in rec_slice)) if rec_slice else float(highs[-1])
    recent_12_low = float(min(b['low'] for b in rec_slice)) if rec_slice else float(lows[-1])
    rec6_start = float(closes[max(0, n - 7)])
    recent_6_move_pct = round(float((closes[-1] / rec6_start - 1.0) * 100.0), 3) if rec6_start > 0 else 0.0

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
    atr_eff = float(atr_val or (last_close * 0.002))

    if not discontinuity_guard:
        res = sr_prior.get('nearest_resistance')
        sup = sr_prior.get('nearest_support')
        if res and last_close > res['level'] and prev_close <= res['level'] * 1.001:
            # Anti-dead-cat-bounce guard: reject if price just crashed FROM WAY ABOVE this level in the last 12 bars!
            crashed_from_above = (recent_12_high > float(res['level']) + 1.5 * atr_eff) and (last_close < recent_12_high - 1.5 * atr_eff)
            if not crashed_from_above:
                breakout = {
                    'type': 'breakout_up',
                    'level': res['level'],
                    'touches': res['touches'],
                    'volume_confirmed': bool((rvol_last or 0) >= 1.3 or (rvol_5 or 0) >= 1.25),
                }
        elif sup and last_close < sup['level'] and prev_close >= sup['level'] * 0.999:
            # Mirror guard: reject if price just rallied FROM WAY BELOW this level in the last 12 bars!
            rallied_from_below = (recent_12_low < float(sup['level']) - 1.5 * atr_eff) and (last_close > recent_12_low + 1.5 * atr_eff)
            if not rallied_from_below:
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
        'recent_12_high': round(recent_12_high, 2),
        'recent_12_low': round(recent_12_low, 2),
        'recent_6_move_pct': recent_6_move_pct,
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


def _timeframe_stance(tf: dict) -> dict:
    """Assess a single timeframe's independent directional structure without mixing across timeframes."""
    if not tf or tf.get('status') != 'ok':
        return {'stance': 'unavailable', 'label': 'Unavailable', 'detail': None}
    br = tf.get('breakout')
    rt = tf.get('retest')
    v4 = tf.get('driftwatch_v4')
    td = tf.get('trend_direction') or 'flat'
    tp = float(tf.get('trend_persistence') or 0.0)
    move = float(tf.get('net_move_20_pct') or 0.0)
    if br:
        if br['type'] == 'breakout_up':
            return {'stance': 'bullish', 'label': 'Bullish breakout', 'detail': f"above ₹{br['level']:,.2f} (rvol {tf.get('rvol_last')}x)"}
        return {'stance': 'bearish', 'label': 'Bearish breakdown', 'detail': f"below ₹{br['level']:,.2f} (rvol {tf.get('rvol_last')}x)"}
    if rt:
        if rt['type'].startswith('bullish'):
            return {'stance': 'bullish', 'label': 'Bullish rejection', 'detail': f"retest hold at ₹{rt['level']:,.2f}"}
        return {'stance': 'bearish', 'label': 'Bearish rejection', 'detail': f"retest rejection at ₹{rt['level']:,.2f}"}
    if v4:
        if v4['direction'] == 'up':
            return {'stance': 'bullish', 'label': 'Bullish drift', 'detail': f"{v4['move_pct']:+.2f}% (R²={v4['r_squared']})"}
        return {'stance': 'bearish', 'label': 'Bearish drift', 'detail': f"{v4['move_pct']:+.2f}% (R²={v4['r_squared']})"}
    if tp >= 0.45 and abs(move) >= 0.45:
        if td == 'up':
            return {'stance': 'bullish', 'label': 'Bullish structure', 'detail': f"{move:+.2f}% over 20 bars"}
        if td == 'down':
            return {'stance': 'bearish', 'label': 'Bearish structure', 'detail': f"{move:+.2f}% over 20 bars"}
    if tf.get('compression_state') == 'tight_compression':
        return {'stance': 'neutral', 'label': 'Tight compression', 'detail': f"range ratio {tf.get('compression_ratio')}"}
    return {'stance': 'neutral', 'label': 'Neutral / range', 'detail': None}


def build_mtf_structure(tf_results: dict[str, dict], primary_direction: str, signals: list[str]) -> dict:
    """Assess Daily, 1h, 15m, and 5m structures separately and produce honest multi-timeframe interpretation."""
    st = {k: _timeframe_stance(tf_results.get(k) or {}) for k in ('1d', '1h', '15m', '5m')}
    d_st, h_st, m15_st, m5_st = st['1d']['stance'], st['1h']['stance'], st['15m']['stance'], st['5m']['stance']

    # Intraday consensus from 1h + 15m
    intraday_votes = [x for x in (h_st, m15_st) if x in ('bullish', 'bearish')]
    if intraday_votes and all(x == 'bullish' for x in intraday_votes):
        intraday_trend = 'bullish'
    elif intraday_votes and all(x == 'bearish' for x in intraday_votes):
        intraday_trend = 'bearish'
    elif 'bullish' in intraday_votes and 'bearish' in intraday_votes:
        intraday_trend = 'mixed'
    else:
        intraday_trend = 'neutral'

    broader_trend = d_st if d_st in ('bullish', 'bearish') else 'neutral'
    win_side = 'bullish' if primary_direction in ('breakout_up', 'bullish_drift') else (
        'bearish' if primary_direction in ('breakout_down', 'bearish_drift') else 'neutral'
    )

    opposing_tfs = [k for k in ('1d', '1h', '15m', '5m') if win_side != 'neutral' and st[k]['stance'] in ('bullish', 'bearish') and st[k]['stance'] != win_side]
    aligned_tfs = [k for k in ('1d', '1h', '15m', '5m') if win_side != 'neutral' and st[k]['stance'] == win_side]

    # Classify honest regime + plain-English interpretation
    if win_side == 'bearish' and broader_trend == 'bullish':
        regime = 'intraday_weakness_in_bullish_daily'
        headline = 'Intraday weakness'
        agreement = 'divergent'
        interp = 'Short-term bearish movement within a previously bullish daily structure. Longer-term reversal is not established.'
    elif win_side == 'bullish' and broader_trend == 'bearish':
        regime = 'intraday_strength_in_bearish_daily'
        headline = 'Intraday rebound'
        agreement = 'divergent'
        interp = 'Short-term bullish movement within a previously bearish daily structure. Longer-term reversal is not established.'
    elif win_side == 'bullish' and intraday_trend == 'bearish':
        regime = 'countertrend_recovery'
        headline = 'Countertrend recovery'
        agreement = 'divergent'
        interp = 'Short-term upward bounce inside a bearish intraday structure. Directional reversal is not established.'
    elif win_side == 'bearish' and intraday_trend == 'bullish':
        regime = 'countertrend_pullback'
        headline = 'Countertrend pullback'
        agreement = 'divergent'
        interp = 'Short-term pullback inside a bullish intraday structure. Directional reversal is not established.'
    elif win_side != 'neutral' and opposing_tfs:
        regime = 'mixed_timeframe_signal'
        headline = 'Intraday bullish move (mixed TFs)' if win_side == 'bullish' else 'Intraday bearish move (mixed TFs)'
        agreement = 'mixed'
        interp = f"Intraday {win_side} trigger observed, but {', '.join(opposing_tfs)} show opposing structure; not a unanimous directional signal."
    elif win_side == 'bullish' and broader_trend == 'bullish':
        regime = 'aligned_bullish'
        headline = 'Aligned bullish breakout' if primary_direction == 'breakout_up' else 'Aligned bullish trend'
        agreement = 'aligned'
        interp = 'Intraday bullish trigger aligns with the broader daily bullish structure.'
    elif win_side == 'bearish' and broader_trend == 'bearish':
        regime = 'aligned_bearish'
        headline = 'Aligned bearish breakdown' if primary_direction == 'breakout_down' else 'Aligned bearish trend'
        agreement = 'aligned'
        interp = 'Intraday bearish trigger aligns with the broader daily bearish structure.'
    elif win_side == 'bullish':
        if not intraday_votes and m5_st == 'bullish':
            regime = 'short_term_5m_only'
            headline = 'Short-term 5m uptick'
            agreement = '5m_only_unconfirmed'
            interp = 'Observed on 5-minute candle only; 15m, 1h, and daily structures have not confirmed.'
        else:
            regime = 'intraday_bullish'
            headline = 'Intraday bullish breakout' if primary_direction == 'breakout_up' else 'Intraday bullish drift'
            agreement = 'intraday_aligned'
            interp = 'Intraday bullish structure confirmed on closed candles; broader daily trend is neutral.'
    elif win_side == 'bearish':
        if not intraday_votes and m5_st == 'bearish':
            regime = 'short_term_5m_only'
            headline = 'Short-term 5m pullback'
            agreement = '5m_only_unconfirmed'
            interp = 'Observed on 5-minute candle only; 15m, 1h, and daily structures have not confirmed.'
        else:
            regime = 'intraday_bearish'
            headline = 'Intraday bearish breakdown' if primary_direction == 'breakout_down' else 'Intraday bearish drift'
            agreement = 'intraday_aligned'
            interp = 'Intraday bearish structure confirmed on closed candles; broader daily trend is neutral.'
    else:
        regime = 'neutral_or_range'
        headline = 'Neutral / consolidation'
        agreement = 'neutral'
        interp = 'No decisive directional breakout established across closed candles.'

    return {
        'broader_trend': broader_trend,
        'intraday_trend': intraday_trend,
        'immediate_trigger': signals[0] if signals else None,
        'regime': regime,
        'headline': headline,
        'agreement': agreement,
        'aligned_timeframes': aligned_tfs,
        'opposing_timeframes': opposing_tfs,
        'interpretation': interp,
        'per_timeframe': st,
    }


def synthesize_commodity_technical(asset: str, contract: dict, tf_results: dict[str, dict],
                                   oi_info: dict | None = None) -> dict:
    """Combine multi-timeframe numerical evidence into one independent technical assessment (NOT a profit probability).

    Key discipline:
      - Opposing-timeframe evidence NEVER adds to the winning direction's strength score.
      - Correlated observations across overlapping intraday timeframes (5m/15m/1h) use diminishing weights
        instead of raw additive stacking.
      - When opposing higher-timeframe structure exists (e.g. bullish 1d vs bearish 15m/1h), strength is
        penalized and capped <= 0.78 so conflicting evidence is NEVER presented as 1.00 / 1.00.
    """
    tf15 = tf_results.get('15m') or {}
    tf1h = tf_results.get('1h') or {}
    tf1d = tf_results.get('1d') or {}
    tf5 = tf_results.get('5m') or {}

    bull_items: list[tuple[str, float, str]] = []
    bear_items: list[tuple[str, float, str]] = []
    all_signals: list[str] = []

    for label, weight, tf in (('15m', 0.30, tf15), ('1h', 0.35, tf1h), ('1d', 0.25, tf1d), ('5m', 0.10, tf5)):
        if tf.get('status') != 'ok':
            continue
        br = tf.get('breakout')
        rt = tf.get('retest')
        tp = float(tf.get('trend_persistence') or 0.0)
        rv = float(tf.get('rvol_5bar') or 1.0)
        if br:
            bonus = (0.38 if br.get('volume_confirmed') else 0.24) * (1.2 if label in ('15m', '1h') else 1.0)
            if br['type'] == 'breakout_up':
                txt = f"{label} breakout above {br['level']} (rvol={tf.get('rvol_last')}x)"
                bull_items.append((label, bonus, txt))
                all_signals.append(txt)
            else:
                txt = f"{label} breakdown below {br['level']} (rvol={tf.get('rvol_last')}x)"
                bear_items.append((label, bonus, txt))
                all_signals.append(txt)
        if rt:
            if rt['type'].startswith('bullish'):
                txt = f"{label} bullish retest hold at {rt['level']}"
                bull_items.append((label, 0.22, txt))
                all_signals.append(txt)
            else:
                txt = f"{label} bearish retest rejection at {rt['level']}"
                bear_items.append((label, 0.22, txt))
                all_signals.append(txt)
        if tp >= 0.48 and abs(float(tf.get('net_move_20_pct') or 0.0)) >= 0.5:
            pts = weight * tp * (1.2 if rv >= 1.25 else 1.0)
            if tf.get('trend_direction') == 'up':
                bull_items.append((label, pts, ''))
            elif tf.get('trend_direction') == 'down':
                bear_items.append((label, pts, ''))
        if tf.get('driftwatch_v4'):
            v4 = tf['driftwatch_v4']
            if v4['direction'] == 'up':
                txt = f"{label} DriftWatch v4 UP drift ({v4['move_pct']:+.2f}%, R²={v4['r_squared']})"
                bull_items.append((label, 0.22, txt))
                all_signals.append(txt)
            else:
                txt = f"{label} DriftWatch v4 DOWN drift ({v4['move_pct']:+.2f}%, R²={v4['r_squared']})"
                bear_items.append((label, 0.22, txt))
                all_signals.append(txt)

    # Fast closed-5m confirmation against closed 15m S/R: avoids waiting 10-15m for 15m close when
    # a strong volume-confirmed 5m candle already closed cleanly through an unbroken closed 15m level!
    # Strictly rejects dead-cat bounces inside a recent steep crash (e.g. NG 372 -> 363 -> 365).
    if tf5.get('status') == 'ok' and tf15.get('status') == 'ok' and not contract.get('rollover_window'):
        c5 = float(tf5.get('last_close') or 0)
        rv5 = float(tf5.get('rvol_last') or 0)
        atr15 = float(tf15.get('atr_14') or 0)
        r12_hi_5 = float(tf5.get('recent_12_high') or c5)
        r12_lo_5 = float(tf5.get('recent_12_low') or c5)
        r6_move_5 = float(tf5.get('recent_6_move_pct') or 0.0)
        sr15 = tf15.get('support_resistance') or {}
        res15 = sr15.get('nearest_resistance')
        sup15 = sr15.get('nearest_support')
        if res15 and c5 > float(res15['level']) + 0.10 * atr15 and rv5 >= 1.5 and not any('15m breakout' in s for s in all_signals):
            # Reject dead-cat bounce if price was JUST > 1.5*ATR above this resistance in the last hour or falling over 6 bars!
            crashed_from_above = (r12_hi_5 > float(res15['level']) + 1.5 * max(atr15, c5 * 0.002)) and (c5 < r12_hi_5 - 1.5 * max(atr15, c5 * 0.002))
            if not crashed_from_above and r6_move_5 >= -0.15:
                txt = f"5m closed breakout above closed 15m resistance {res15['level']} (5m rvol={rv5:.2f}x)"
                bull_items.append(('5m_vs_15m', 0.56, txt))
                all_signals.append(txt)
        elif sup15 and c5 < float(sup15['level']) - 0.10 * atr15 and rv5 >= 1.5 and not any('15m breakdown' in s for s in all_signals):
            rallied_from_below = (r12_lo_5 < float(sup15['level']) - 1.5 * max(atr15, c5 * 0.002)) and (c5 > r12_lo_5 + 1.5 * max(atr15, c5 * 0.002))
            if not rallied_from_below and r6_move_5 <= 0.15:
                txt = f"5m closed breakdown below closed 15m support {sup15['level']} (5m rvol={rv5:.2f}x)"
                bear_items.append(('5m_vs_15m', 0.56, txt))
                all_signals.append(txt)

    def _decorrelated_score(items: list[tuple[str, float, str]]) -> float:
        """Combine evidence with diminishing weights; NEVER double-count '5m' and '5m_vs_15m' on the same candle!"""
        if not items:
            return 0.0
        best_by_tf: dict[str, float] = {}
        for tf_k, pts, _ in items:
            bucket = '5m' if tf_k == '5m_vs_15m' else tf_k
            best_by_tf[bucket] = max(best_by_tf.get(bucket, 0.0), pts)
        vals = sorted(best_by_tf.values(), reverse=True)
        mults = (1.0, 0.55, 0.35, 0.25, 0.15)
        total = sum(v * mults[min(i, len(mults) - 1)] for i, v in enumerate(vals))
        return round(min(1.0, total), 3)

    # Suppress stale 1h breakout if subsequent closed 5m bars already reclaimed/invalidated that 1h level!
    if tf1h.get('status') == 'ok' and tf1h.get('breakout') and tf5.get('status') == 'ok':
        h_br = tf1h['breakout']
        h_lvl = float(h_br['level'])
        r12_hi_5 = float(tf5.get('recent_12_high') or tf5.get('last_close') or 0)
        r12_lo_5 = float(tf5.get('recent_12_low') or tf5.get('last_close') or 0)
        if h_br['type'] == 'breakout_down' and r12_hi_5 > h_lvl:
            # 5m price already rallied back above the 1h breakdown level -> stale chop, not fresh breakdown!
            bear_items = [x for x in bear_items if x[0] != '1h']
            all_signals = [s for s in all_signals if not s.startswith('1h breakdown')]
            tf1h = {**tf1h, 'breakout': None}
            tf_results = {**tf_results, '1h': tf1h}
        elif h_br['type'] == 'breakout_up' and r12_lo_5 < h_lvl:
            bull_items = [x for x in bull_items if x[0] != '1h']
            all_signals = [s for s in all_signals if not s.startswith('1h breakout')]
            tf1h = {**tf1h, 'breakout': None}
            tf_results = {**tf_results, '1h': tf1h}

    # Intraday-led direction (don't let a stale 1d breakout alone override fresh 15m/1h intraday weakness)
    bull_intraday = sum(p for k, p, _ in bull_items if k != '1d')
    bear_intraday = sum(p for k, p, _ in bear_items if k != '1d')
    bull_pts = bull_intraday + 0.5 * sum(p for k, p, _ in bull_items if k == '1d')
    bear_pts = bear_intraday + 0.5 * sum(p for k, p, _ in bear_items if k == '1d')

    if bull_pts >= 0.30 and bull_pts > bear_pts * 1.35:
        aligned_sigs = [t for _, _, t in bull_items if t]
        direction = 'breakout_up' if any('breakout above' in s for s in aligned_sigs) else 'bullish_drift'
        raw_strength = _decorrelated_score(bull_items)
        opposing_score = _decorrelated_score(bear_items)
    elif bear_pts >= 0.30 and bear_pts > bull_pts * 1.35:
        aligned_sigs = [t for _, _, t in bear_items if t]
        direction = 'breakout_down' if any('breakdown below' in s for s in aligned_sigs) else 'bearish_drift'
        raw_strength = _decorrelated_score(bear_items)
        opposing_score = _decorrelated_score(bull_items)
    elif tf1h.get('compression_state') == 'tight_compression' or tf15.get('compression_state') == 'tight_compression':
        aligned_sigs = []
        direction = 'range_compression'
        raw_strength = 0.0
        opposing_score = 0.0
    else:
        aligned_sigs = []
        direction = 'neutral'
        raw_strength = 0.0
        opposing_score = 0.0

    mtf = build_mtf_structure(tf_results, direction, aligned_sigs or all_signals)

    # Penalize and cap strength whenever an opposing timeframe exists (never claim 1.00 / 1.00 on conflicting TFs!)
    if mtf['opposing_timeframes']:
        htf_conflict = any(k in ('1d', '1h') for k in mtf['opposing_timeframes'])
        penalty = 0.16 if htf_conflict else 0.08
        cap = 0.74 if htf_conflict else 0.84
        strength = round(max(0.0, min(cap, raw_strength - min(penalty, opposing_score * 0.5))), 3)
    else:
        strength = raw_strength

    # A pure minor 5m signal (without breaking a closed 15m boundary) is NOT enough for a standalone confirmed alert;
    # and a live-price contradiction (live LTP already back on the wrong side of the broken level!) immediately blocks it.
    win_items = bull_items if direction in ('breakout_up', 'bullish_drift') else bear_items
    broke_15m_level_on_5m = any(k == '5m_vs_15m' for k, _, _ in win_items)
    is_countertrend_5m_only = mtf['regime'] in ('countertrend_recovery', 'countertrend_pullback') and not broke_15m_level_on_5m
    is_weak_5m_only = mtf['regime'] == 'short_term_5m_only' and not broke_15m_level_on_5m

    live_ltp = (oi_info or {}).get('ltp')
    live_price_contradicts = False
    if live_ltp and math.isfinite(float(live_ltp)):
        ltp_f = float(live_ltp)
        if direction == 'breakout_up':
            res15 = ((tf15.get('support_resistance') or {}).get('nearest_resistance') or {}).get('level')
            br_lvls = [float(tf_results[k]['breakout']['level']) for k in ('1h', '15m', '5m')
                       if (tf_results.get(k) or {}).get('breakout') and tf_results[k]['breakout']['type'] == 'breakout_up']
            if broke_15m_level_on_5m and res15 is not None:
                br_lvls.append(float(res15))
            if br_lvls and ltp_f < min(br_lvls):
                live_price_contradicts = True
        elif direction == 'breakout_down':
            sup15 = ((tf15.get('support_resistance') or {}).get('nearest_support') or {}).get('level')
            br_lvls = [float(tf_results[k]['breakout']['level']) for k in ('1h', '15m', '5m')
                       if (tf_results.get(k) or {}).get('breakout') and tf_results[k]['breakout']['type'] == 'breakout_down']
            if broke_15m_level_on_5m and sup15 is not None:
                br_lvls.append(float(sup15))
            if br_lvls and ltp_f > max(br_lvls):
                live_price_contradicts = True

    alert_worthy = bool(
        strength >= 0.55
        and direction in ('breakout_up', 'breakout_down', 'bullish_drift', 'bearish_drift')
        and not contract.get('rollover_window')
        and not is_countertrend_5m_only
        and not is_weak_5m_only
        and not live_price_contradicts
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

    obs_time = tf5.get('last_bar_time') or tf15.get('last_bar_time') or tf1h.get('last_bar_time')
    atr_ref = float(tf15.get('atr_14') or tf5.get('atr_14') or tf1h.get('atr_14') or 0.0)

    return {
        'asset': asset,
        'contract': contract,
        'as_of': datetime.now(timezone.utc).isoformat(),
        'observation_time': obs_time,
        'technical_direction': direction,
        'technical_strength': strength,
        'raw_aligned_strength': raw_strength,
        'alert_worthy': alert_worthy,
        'signals': all_signals,
        'aligned_signals': aligned_sigs,
        'mtf_structure': mtf,
        'atr_ref': round(atr_ref, 4),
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


_SHARED_SMARTAPI = None


def _get_shared_client():
    """Reuse one authenticated SmartAPI session across fast quote & 5m candle ticks (re-auth on failure)."""
    global _SHARED_SMARTAPI
    from server.smartapi import SmartAPI, load_env
    if _SHARED_SMARTAPI is None:
        load_env(REPO_ROOT / '.env')
        _SHARED_SMARTAPI = SmartAPI()
    return _SHARED_SMARTAPI


def _reset_shared_client():
    global _SHARED_SMARTAPI
    _SHARED_SMARTAPI = None


def load_active_contracts_cached(now: datetime | None = None) -> dict[str, dict]:
    """Load the 4 active MCX contracts from a tiny 1 KB daily cache (avoids loading 43 MB master into RAM!)."""
    now_dt = now or datetime.now(timezone.utc)
    today_ist = now_dt.astimezone(IST).date().isoformat()
    cache_path = OUT_DIR / 'contracts_cache.json'
    if cache_path.exists():
        try:
            cached = json.loads(cache_path.read_text(encoding='utf-8'))
            if cached.get('date_ist') == today_ist and cached.get('schema_v') == 2 and cached.get('contracts'):
                return cached['contracts']
        except Exception:
            pass
    from server.smartapi import load_master
    contracts = select_active_contracts(load_master(), now_dt)
    if contracts:
        _atomic_write_json(cache_path, {'date_ist': today_ist, 'schema_v': 2, 'contracts': contracts})
    return contracts


def scan_mcx_commodities(*, timeframes: tuple[str, ...] = ('5m', '15m', '1h', '1d'),
                         spacing_seconds: float = 0.85, save_bars: bool = True,
                         fast_5m_only: bool = False) -> dict:
    """Fetch contract-aware live MCX candles via shared SmartAPI master/session and analyze all 4 commodities.

    Strict closed-candle integrity:
      - Incomplete forming candles on 5m, 15m, 1h, and 1d are ALWAYS stripped before confirmed S/R & breakout checks.
      - Live SmartAPI FULL quotes + forming 5m bars drive Stage 1 provisional early warnings separately.
      - fast_5m_only=True fetches ONLY 5m bars (4 calls, ~4-5s total) and reuses cached closed 1h/1d bars!
    """
    t0 = time.perf_counter()
    now = datetime.now(timezone.utc)
    contracts = load_active_contracts_cached(now)
    client = _get_shared_client()

    # Fetch 1 batch FULL quote for Open Interest, feed_time, & live LTP across all 4 contracts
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
                ltp_val = float(row.get('ltp') or 0) or None
                feed_t = row.get('exchFeedTime')
                if tok:
                    cur_oi = float(oi_val) if (oi_val is not None and math.isfinite(float(oi_val)) and float(oi_val) > 0) else None
                    old_oi = prev_oi.get(tok)
                    oi_by_token[tok] = {
                        'available': cur_oi is not None,
                        'token': tok,
                        'value': cur_oi,
                        'previous': old_oi,
                        'delta_pct': round((cur_oi - old_oi) / old_oi * 100.0, 2) if (cur_oi and old_oi) else None,
                        'ltp': ltp_val,
                        'feed_time': feed_t,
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
                    time.sleep(2.5 * (attempt + 1))
                    continue
                raise

    results = {}
    errors = {}
    for asset, contract in contracts.items():
        tf_results = {}
        closed_by_tf = {}
        parsed_by_tf = {}
        forming_5m = None
        ordered_tfs = [t for t in ('1d', '1h', '5m', '15m') if t in timeframes]
        htf_parent = {'1h': '1d', '15m': '1h', '5m': '1h'}
        for tf_label in ordered_tfs:
            htf_bars = closed_by_tf.get(htf_parent.get(tf_label, ''))
            cache_file = bars_dir / f"{asset}_{contract['symbol']}_{tf_label}.json"

            # Fast 5m cycle reuses cached closed 1d/1h bars (saves 8 SmartAPI calls & ~30-60s!)
            if fast_5m_only and tf_label in ('1d', '1h') and cache_file.exists():
                try:
                    cached_raw = json.loads(cache_file.read_text(encoding='utf-8')).get('bars') or []
                    parsed_cached = parse_bars(cached_raw)
                    parsed_by_tf[tf_label] = parsed_cached
                    bars_closed, _ = split_closed_and_forming(parsed_cached, tf_label, now)
                    closed_by_tf[tf_label] = bars_closed
                    res = analyze_timeframe(bars_closed, contract_token=contract['token'],
                                            rollover_window=contract['rollover_window'],
                                            tf_label=tf_label, higher_tf_bars=htf_bars)
                    res['closed_bars_only'] = True
                    tf_results[tf_label] = res
                    continue
                except Exception:
                    pass

            # Derive strictly CLOSED 15m bars deterministically from closed 5m bars (0 extra SmartAPI calls!)
            if tf_label == '15m' and closed_by_tf.get('5m') and len(closed_by_tf['5m']) >= 60:
                bars_15_all = resample_bars(closed_by_tf['5m'], minutes=15)
                bars_15_closed, _ = split_closed_and_forming(bars_15_all, '15m', now)
                closed_by_tf['15m'] = bars_15_closed
                res = analyze_timeframe(
                    bars_15_closed,
                    contract_token=contract['token'],
                    rollover_window=contract['rollover_window'],
                    tf_label=tf_label,
                    higher_tf_bars=htf_bars,
                )
                res['closed_bars_only'] = True
                tf_results[tf_label] = res
                continue

            interval, lookback_days = TIMEFRAMES[tf_label]
            end = now
            start = now - timedelta(days=lookback_days)
            try:
                raw = _fetch_with_backoff(contract['token'], interval, start, end)
                parsed = parse_bars(raw)
                parsed_by_tf[tf_label] = parsed
                bars_closed, forming_bar = split_closed_and_forming(parsed, tf_label, now)
                if tf_label == '5m':
                    forming_5m = forming_bar
                closed_by_tf[tf_label] = bars_closed
                if save_bars and parsed:
                    _atomic_write_json(
                        cache_file,
                        {'asset': asset, 'symbol': contract['symbol'], 'token': contract['token'],
                         'expiry': contract['expiry'], 'timeframe': tf_label,
                         'bars': [[b['time'], b['open'], b['high'], b['low'], b['close'], b['volume']] for b in parsed]},
                    )
                res = analyze_timeframe(
                    bars_closed,
                    contract_token=contract['token'],
                    rollover_window=contract['rollover_window'],
                    tf_label=tf_label,
                    higher_tf_bars=htf_bars,
                )
                res['closed_bars_only'] = True
                res['forming_bar_stripped'] = forming_bar is not None
                tf_results[tf_label] = res
            except Exception as exc:
                tf_results[tf_label] = {'timeframe': tf_label, 'status': 'error', 'error': str(exc)[:160]}
                errors[f'{asset}:{tf_label}'] = str(exc)[:160]
            time.sleep(spacing_seconds)

        oi_info = oi_by_token.get(contract['token'])
        synth = synthesize_commodity_technical(asset, contract, tf_results, oi_info=oi_info)
        synth['closed_bars_only'] = True
        synth['stage'] = 'confirmed_closed_candle' if synth['alert_worthy'] else 'none'
        synth['early_warning'] = detect_provisional_early_warning(
            asset, contract, tf_results,
            live_ltp=(oi_info or {}).get('ltp'),
            feed_time=(oi_info or {}).get('feed_time'),
            forming_5m=forming_5m,
        )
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
        # Run all 3 frozen detector versions (v1 early forming, v2 closed baseline, v3 contextual production)
        # in parallel shadow mode on shared market data (0 extra SmartAPI calls, 0 duplicate Telegram alerts)
        try:
            from driftwatch import detector_versions as dv
            synth['parallel_versions'] = dv.run_parallel_versions(
                asset, contract,
                parsed_by_tf=parsed_by_tf,
                closed_by_tf=closed_by_tf,
                synth_v3=synth,
                oi_info=oi_info,
            )
        except Exception:
            pass
        results[asset] = synth

    # Evaluate matured (>= 35m old) prospective 3-version observations on saved bars (0 extra SmartAPI calls)
    comparison_eval = None
    try:
        from driftwatch import detector_versions as dv
        comparison_eval = dv.evaluate_prospective_outcomes()
    except Exception:
        comparison_eval = None

    payload = {
        'as_of': datetime.now(timezone.utc).isoformat(),
        'elapsed_seconds': round(time.perf_counter() - t0, 2),
        'scan_mode': 'fast_5m_closed_only' if fast_5m_only else 'full_4tf_closed_only',
        'closed_bars_guarantee': True,
        'engine': 'driftwatch_2.0_commodity_technical',
        'independent_of_fundamentals': True,
        'paper_research_only': True,
        'parallel_detector_comparison': comparison_eval,
        'assets': results,
        'errors': errors,
    }
    _atomic_write_json(OUT_DIR / 'latest.json', payload)
    return payload


def fast_quote_early_warning_pass(*, episode_db: Path | None = None) -> dict:
    """Ultra-fast (<1s, 1 single SmartAPI batch call) Stage 1 provisional check against cached closed S/R.

    Tracks consecutive timestamped quote observations via signal_episodes.level_watch_state so only
    genuine fresh crossings from the intact side (never stale already-broken levels) qualify.
    """
    from server.smartapi import SmartAPI, load_env
    from driftwatch import signal_episodes as se
    ep_db = episode_db or se.DEFAULT_DB
    latest_file = OUT_DIR / 'latest.json'
    if not latest_file.exists():
        return {'status': 'no_cached_levels', 'warnings': []}
    cached = json.loads(latest_file.read_text(encoding='utf-8'))
    assets = cached.get('assets') or {}
    tok_map = {}
    for asset, entry in assets.items():
        c = entry.get('contract') or {}
        if c.get('token'):
            tok_map[str(c['token'])] = (asset, entry)
    if not tok_map:
        return {'status': 'no_contracts', 'warnings': []}
    try:
        q = _get_shared_client().quotes({'MCX': list(tok_map)})
    except Exception:
        _reset_shared_client()
        q = _get_shared_client().quotes({'MCX': list(tok_map)})
    now_dt = datetime.now(timezone.utc)
    warnings = []
    quotes_seen = {}
    for row in q.get('fetched', []):
        tok = str(row.get('symbolToken') or '')
        if tok not in tok_map:
            continue
        asset, entry = tok_map[tok]
        ltp = float(row.get('ltp') or 0)
        if not math.isfinite(ltp) or ltp <= 0:
            continue
        quotes_seen[asset] = {'ltp': ltp, 'feed_time': row.get('exchFeedTime')}
        tfs = entry.get('timeframes') or {}
        atr = float(entry.get('atr_ref') or (tfs.get('15m') or {}).get('atr_14') or (tfs.get('5m') or {}).get('atr_14') or (ltp * 0.002))
        sym = entry['contract']['symbol']

        # Update consecutive level-watch observations for intact/reset tracking
        prev_obs_by_key = {}
        for label in ('15m', '1h', '5m'):
            sr = (tfs.get(label) or {}).get('support_resistance') or {}
            for side, key in (('up', 'nearest_resistance'), ('down', 'nearest_support')):
                node = sr.get(key)
                if node:
                    w = se.update_level_watch(
                        ep_db, asset=asset, contract_symbol=sym, timeframe=label,
                        direction=side, level=float(node['level']), price=ltp, atr=atr,
                        obs_dt=now_dt, is_closed_candle=False,
                    )
                    prev_obs_by_key[(label, side)] = w

        ew = detect_provisional_early_warning(
            asset, entry['contract'], tfs,
            live_ltp=ltp, feed_time=row.get('exchFeedTime'),
        )
        if ew:
            side = 'up' if 'up' in ew['direction'] else 'down'
            w = prev_obs_by_key.get((ew['level_source_tf'], side)) or {}
            # Reject if consecutive watch proves price was already broken without reset
            if w.get('prev_price') is not None and not w.get('fresh_transition'):
                continue
            ew['watch_prev_price'] = w.get('prev_price')
            warnings.append(ew)
    return {'status': 'ok', 'checked_at': now_dt.isoformat(), 'quotes': quotes_seen, 'warnings': warnings}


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
