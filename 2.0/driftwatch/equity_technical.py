"""DriftWatch 2.0 — Live Intraday & Multi-Timeframe Equity Technical Intelligence (> Rs 600 Cr NSE).

Operates completely independently of SignalDesk fundamental news and MCX commodities:
  - Stage 1 (Market-Wide Live Quote Sweep during NSE 09:20–15:25 IST):
    Uses SmartAPI batch FULL quotes (50 stocks per call) across the entire >600 Cr NSE universe
    (1,553 stocks up to Reliance/TCS) to measure real-time Intraday Pace RVOL against each stock's
    own 20-session NSE Bhavcopy median volume using an authentic NSE intraday volume U-curve.
    Average turnover is kept strictly as liquidity context, never as a primary ranking bias.
  - Stage 2 (Closed-Candle Multi-TF Analysis on Top Movers):
    Fetches strictly CLOSED 5m (resamples closed 15m locally) + 1h candles via SmartAPI, paired
    with cached Daily NSE Bhavcopy history (0 extra calls for 1d). Reuses DriftWatch's proven
    closed-candle S/R, breakout/retest, honest MTF interpretation (divergent cap <= 0.74,
    dead-cat-bounce & live-price contradiction guards), persistent Signal Episode Lifecycle
    (episodes.sqlite3 — zero repeat spam), and causal Market Structure shadow logging.
  - Scores are technical signal-strength measurements (0..1), NEVER profit probabilities.
"""
from __future__ import annotations

import json
import math
import statistics
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

DW_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = DW_ROOT.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(DW_ROOT) not in sys.path:
    sys.path.append(str(DW_ROOT))

from . import commodity_technical as ct
from . import market_structure as ms
from . import signal_episodes as se
from . import volume_surge as vs

IST = ZoneInfo('Asia/Kolkata')
OUT_DIR = DW_ROOT / 'runtime' / 'equities-tech'
EPISODES_DB = OUT_DIR / 'episodes.sqlite3'
STRUCTURE_DB = OUT_DIR / 'market_structure.sqlite3'
BARS_DIR = OUT_DIR / 'bars'

# NSE intraday cumulative volume U-curve knots: (minutes_since_0915, cumulative_fraction_of_daily_vol)
_NSE_VOL_CURVE = (
    (0.0, 0.00),
    (15.0, 0.11),   # 09:15–09:30 opening surge
    (45.0, 0.22),   # 09:30–10:00
    (105.0, 0.36),  # 10:00–11:00
    (165.0, 0.48),  # 11:00–12:00
    (225.0, 0.59),  # 12:00–13:00
    (285.0, 0.71),  # 13:00–14:00
    (330.0, 0.83),  # 14:00–14:45
    (375.0, 1.00),  # 14:45–15:30 closing surge
)

_BASELINE_CACHE: dict = {'day': None, 'data': None}


def nse_intraday_volume_fraction(now: datetime | None = None) -> float:
    """Return expected cumulative fraction of daily NSE volume traded by `now` (IST U-curve)."""
    local = (now or datetime.now(timezone.utc)).astimezone(IST)
    mins = (local.hour - 9) * 60.0 + (local.minute - 15) + local.second / 60.0
    if mins <= 0.0:
        return 0.04
    if mins >= 375.0:
        return 1.0
    for idx in range(1, len(_NSE_VOL_CURVE)):
        x0, y0 = _NSE_VOL_CURVE[idx - 1]
        x1, y1 = _NSE_VOL_CURVE[idx]
        if mins <= x1:
            t = (mins - x0) / max(1e-6, (x1 - x0))
            return max(0.04, y0 + t * (y1 - y0))
    return 1.0


def _atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding='utf-8')
    for attempt in range(5):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.05 * (attempt + 1))


def load_equity_baselines(*, runtime: Path = DW_ROOT / 'runtime', as_of: date | None = None) -> dict[str, dict]:
    """Load >600 Cr NSE universe with 20d median daily volume + cached Daily OHLCV bars from Bhavcopy."""
    local_day = as_of or datetime.now(IST).date()
    if _BASELINE_CACHE['day'] == local_day.isoformat() and _BASELINE_CACHE['data'] is not None:
        return _BASELINE_CACHE['data']

    universe, _ = vs.load_universe(runtime=runtime)
    sessions = vs.collect_sessions(
        target_sessions=30,
        bhav_dir=runtime / 'bhavcopy',
        as_of=local_day,
        allow_network=False,
    )
    series: dict[str, list[dict]] = {}
    for sess in sessions:
        parsed = vs.parse_bhavcopy_session(sess['path'], universe)
        for ticker, bar in parsed.items():
            if not bar['date']:
                bar['date'] = sess['date']
            series.setdefault(ticker, []).append(bar)

    # Load 5d Bhavcopy surge leaders as bonus context
    surge_by_ticker: dict[str, dict] = {}
    latest_vs = runtime / 'volume-surge' / 'latest.json'
    if latest_vs.exists():
        try:
            vs_doc = json.loads(latest_vs.read_text(encoding='utf-8'))
            for item in ((vs_doc.get('windows') or {}).get('5') or {}).get('items') or []:
                surge_by_ticker[item['ticker']] = item
        except Exception:
            pass

    baselines: dict[str, dict] = {}
    for ticker, meta in universe.items():
        if not meta.get('token'):
            continue
        bars = sorted(series.get(ticker) or [], key=lambda b: b['date'])
        vols = [float(b['volume']) for b in bars[-20:] if float(b.get('volume') or 0) > 0]
        med_vol = float(statistics.median(vols)) if len(vols) >= 5 else 0.0
        prev_close = float(bars[-1]['close']) if bars else 0.0
        isin = (bars[-1].get('isin') if bars else '') or ''
        name = (bars[-1].get('name') if bars else '') or ticker
        # Build SmartAPI-compatible closed daily bars from Bhavcopy (zero extra API calls!)
        daily_bars = []
        for b in bars:
            try:
                d_dt = datetime.fromisoformat(f"{b['date']}T09:15:00+05:30")
                daily_bars.append({
                    'dt': d_dt,
                    'time': d_dt.isoformat(),
                    'open': float(b['open']),
                    'high': float(b['high']),
                    'low': float(b['low']),
                    'close': float(b['close']),
                    'volume': float(b['volume']),
                })
            except Exception:
                continue
        sv = surge_by_ticker.get(ticker)
        baselines[ticker] = {
            **meta,
            'isin': isin,
            'name': name,
            'baseline_median_vol': med_vol,
            'prev_close': prev_close,
            'daily_bars': daily_bars,
            'bhav_5d_rvol': sv.get('rvol_5d') if sv else None,
            'bhav_5d_pattern': sv.get('pattern') if sv else None,
            'bhav_5d_score': sv.get('surge_score') if sv else None,
        }

    _BASELINE_CACHE['day'] = local_day.isoformat()
    _BASELINE_CACHE['data'] = baselines
    return baselines


def split_closed_equity_bars(bars: list[dict], tf_label: str, now: datetime | None = None) -> tuple[list[dict], dict | None]:
    """Strictly separate CLOSED NSE candles from any currently FORMING candle (zero lookahead!)."""
    if tf_label == '1d':
        now_ist = (now or datetime.now(timezone.utc)).astimezone(IST)
        closed, forming = [], None
        for b in bars:
            b_day = b['dt'].astimezone(IST).date()
            if b_day < now_ist.date():
                closed.append(b)
            elif b_day == now_ist.date():
                if (now_ist.hour, now_ist.minute) >= (15, 30):
                    closed.append(b)
                else:
                    forming = b
        return closed, forming
    return ct.split_closed_and_forming(bars, tf_label, now=now)


def sweep_nse_quotes(
    baselines: dict[str, dict],
    *,
    api=None,
    now: datetime | None = None,
    batch_size: int = 50,
    pause_seconds: float = 0.45,
    priority_tickers: set[str] | None = None,
) -> dict:
    """Stage 1: Sweep live NSE FULL quotes across the >600 Cr universe in 50-stock batches."""
    now = now or datetime.now(timezone.utc)
    if api is None:
        from server.smartapi import SmartAPI, load_env
        load_env(REPO_ROOT / '.env')
        api = SmartAPI()

    vol_frac = nse_intraday_volume_fraction(now)
    by_token = {str(info['token']): ticker for ticker, info in baselines.items() if info.get('token')}
    tokens = list(by_token.keys())
    t0 = time.perf_counter()

    quotes_ok = 0
    errors = 0
    movers: list[dict] = []
    priority_quotes: dict[str, dict] = {}
    prio = {t.upper() for t in (priority_tickers or set())}

    for start in range(0, len(tokens), batch_size):
        chunk = tokens[start:start + batch_size]
        try:
            resp = api.quotes({'NSE': chunk})
            fetched = resp.get('fetched') or []
        except Exception:
            errors += 1
            if errors >= 4:
                break
            time.sleep(min(2.0, pause_seconds * 2.5))
            continue

        for row in fetched:
            tok = str(row.get('symbolToken') or '')
            ticker = by_token.get(tok)
            if not ticker:
                continue
            base = baselines[ticker]
            ltp = float(row.get('ltp') or 0.0)
            if not math.isfinite(ltp) or ltp <= 0:
                continue
            prev_close = float(row.get('close') or base.get('prev_close') or 0.0)
            if not math.isfinite(prev_close) or prev_close <= 0:
                continue
            hi = float(row.get('high') or ltp)
            lo = float(row.get('low') or ltp)
            op = float(row.get('open') or ltp)
            vol = float(row.get('tradeVolume') or 0.0)
            if not math.isfinite(vol) or vol < 0:
                vol = 0.0
            quotes_ok += 1

            day_pct = round((ltp - prev_close) / prev_close * 100.0, 2)
            med_vol = float(base.get('baseline_median_vol') or 0.0)
            expected_vol = med_vol * vol_frac if med_vol > 0 else 0.0
            intraday_rvol = round(vol / expected_vol, 2) if expected_vol >= 1000.0 else None
            turnover_cr = round((vol * ltp) / 1e7, 2)
            rng = max(0.0, hi - lo)
            range_pos = round((ltp - lo) / rng, 3) if rng > 1e-6 else 0.5
            feed_time = row.get('exchFeedTime')

            rec = {
                'ticker': ticker,
                'symbol': base['symbol'],
                'token': tok,
                'isin': base.get('isin') or '',
                'name': base.get('name') or ticker,
                'market_cap_crore': base['market_cap_crore'],
                'cap_category': base['cap_category'],
                'ltp': round(ltp, 2),
                'open': round(op, 2),
                'high': round(hi, 2),
                'low': round(lo, 2),
                'prev_close': round(prev_close, 2),
                'day_pct': day_pct,
                'trade_volume': int(vol),
                'baseline_median_vol': int(med_vol),
                'intraday_rvol': intraday_rvol,
                'intraday_range_pos': range_pos,
                'today_turnover_cr': turnover_cr,  # Liquidity context ONLY, not ranking bias!
                'bhav_5d_rvol': base.get('bhav_5d_rvol'),
                'bhav_5d_pattern': base.get('bhav_5d_pattern'),
                'feed_time': feed_time,
                'is_priority': ticker in prio,
            }

            if ticker in prio:
                priority_quotes[ticker] = rec

            # Abnormal intraday activity filter (relative to stock's own 20d volume + directional move)
            rvol_ok = intraday_rvol is not None and intraday_rvol >= 1.8
            move_ok = abs(day_pct) >= 1.8
            liq_ok = turnover_cr >= 2.0 or (med_vol >= 25000 and vol >= 15000)
            if rvol_ok and move_ok and liq_ok:
                # Pure relative-behaviour score (no market-cap or turnover bias!)
                rvol_pts = min(55.0, math.log1p(max(0.0, intraday_rvol - 1.0)) * 34.0)
                move_pts = min(30.0, abs(day_pct) * 5.0)
                pos_conv = range_pos if day_pct > 0 else (1.0 - range_pos)
                conv_pts = max(0.0, (pos_conv - 0.35) * 23.0)
                rec['sweep_score'] = round(min(100.0, rvol_pts + move_pts + conv_pts), 1)
                rec['sweep_direction'] = 'bullish' if day_pct > 0 else 'bearish'
                movers.append(rec)

        if start + batch_size < len(tokens):
            time.sleep(pause_seconds)

    movers.sort(key=lambda r: (r['sweep_score'], r['intraday_rvol'] or 0.0, abs(r['day_pct'])), reverse=True)
    sweep = {
        'swept_at': now.isoformat(),
        'elapsed_seconds': round(time.perf_counter() - t0, 2),
        'universe_tokens': len(tokens),
        'quotes_acquired': quotes_ok,
        'batch_errors': errors,
        'expected_volume_fraction': round(vol_frac, 4),
        'abnormal_movers_count': len(movers),
        'top_movers': movers[:60],
        'priority_quotes': priority_quotes,
    }
    _atomic_write_json(OUT_DIR / 'latest_sweep.json', sweep)
    return sweep


def analyze_equity_candidate(
    rec: dict,
    base: dict,
    *,
    api,
    now: datetime,
    episodes_db: Path = EPISODES_DB,
    structure_db: Path = STRUCTURE_DB,
    pause_seconds: float = 0.40,
) -> dict | None:
    """Stage 2: Closed-candle 5m/15m/1h/1d technical analysis + episode lifecycle + shadow market structure."""
    ticker = rec['ticker']
    tok = str(rec['token'])
    now_ist = now.astimezone(IST)
    to_dt = now_ist

    raw_by_tf: dict[str, list[dict]] = {}
    for tf_label, interval, days in (('5m', 'FIVE_MINUTE', 5), ('1h', 'ONE_HOUR', 25)):
        rows = []
        for attempt in range(2):
            try:
                from_dt = to_dt - timedelta(days=days)
                rows = api.candles('NSE', tok, interval, from_dt, to_dt) or []
                time.sleep(pause_seconds)
                break
            except Exception:
                if attempt == 0:
                    time.sleep(2.5)
        raw_by_tf[tf_label] = ct.parse_bars(rows)

    closed_5m, _ = split_closed_equity_bars(raw_by_tf.get('5m') or [], '5m', now=now)
    closed_1h, _ = split_closed_equity_bars(raw_by_tf.get('1h') or [], '1h', now=now)
    closed_1d, _ = split_closed_equity_bars(base.get('daily_bars') or [], '1d', now=now)

    # Derive closed 15m bars cleanly from 5m bars (0 extra SmartAPI calls!)
    raw_15m = ct.resample_bars(raw_by_tf.get('5m') or [], minutes=15) if len(raw_by_tf.get('5m') or []) >= 45 else []
    closed_15m, _ = split_closed_equity_bars(raw_15m, '15m', now=now)

    if len(closed_5m) < 25:
        return None

    closed_by_tf = {'5m': closed_5m, '15m': closed_15m, '1h': closed_1h, '1d': closed_1d}
    tf_results = {
        tf: ct.analyze_timeframe(bars, tf_label=tf, contract_token=tok)
        for tf, bars in closed_by_tf.items()
    }

    contract_stub = {
        'asset': ticker,
        'symbol': rec['symbol'],
        'token': tok,
        'expiry': 'PERPETUAL',
        'rollover_window': False,
    }
    oi_stub = {'available': True, 'ltp': rec['ltp'], 'feed_time': rec.get('feed_time')}
    synth = ct.synthesize_commodity_technical(ticker, contract_stub, tf_results, oi_info=oi_stub)

    # Augment strength honestly with live intraday pace RVOL when closed-candle direction aligns with day move
    dir_raw = synth.get('technical_direction') or 'neutral'
    day_pct = float(rec.get('day_pct') or 0.0)
    irvol = float(rec.get('intraday_rvol') or 0.0)
    aligned_with_day = (
        (dir_raw in ('breakout_up', 'bullish_drift') and day_pct >= 1.8)
        or (dir_raw in ('breakout_down', 'bearish_drift') and day_pct <= -1.8)
    )
    strength = float(synth.get('technical_strength') or 0.0)
    if aligned_with_day and irvol >= 2.2:
        bonus = min(0.14, math.log1p(irvol - 1.5) * 0.08)
        mtf_ag = (synth.get('mtf_structure') or {}).get('agreement')
        cap = 0.74 if mtf_ag == 'divergent' else 1.0
        strength = round(min(cap, strength + bonus), 3)
        synth['technical_strength'] = strength

    # Persistent Signal Episode Lifecycle (zero repeat spam for same stock/level/direction!)
    se.initialize(episodes_db)
    ep_res = {'action': 'not_alert_worthy', 'should_deliver': False, 'reason': 'below_threshold'}
    if synth.get('alert_worthy'):
        ep_res = se.evaluate_confirmed(episodes_db, synth, now_dt=now)

    # Shadow causal Market Structure layer (zero extra calls, shadow-only!)
    ms_summary = {}
    try:
        snaps = ms.update_persistent_structure(
            closed_by_tf,
            asset=ticker,
            contract_symbol=rec['symbol'],
            db_path=structure_db,
        )
        for tf_k in ('1h', '15m', '5m'):
            sn = snaps.get(tf_k)
            if sn and sn.get('status') == 'ok':
                ms_summary[tf_k] = {
                    'state': sn.get('structural_state'),
                    'swings': sn.get('swing_sequence'),
                    'events': [e['event'] for e in (sn.get('events') or [])],
                    'descriptive': [d['structure'] for d in (sn.get('descriptive_structures') or [])],
                }
    except Exception:
        pass

    # Record ₹1,00,000 visual paper trade + point-in-time ENTRY screenshot whenever DriftWatch 2.0 flags alert_worthy
    paper_entry = None
    if synth.get('alert_worthy') and dir_raw in ('breakout_up', 'bullish_drift', 'breakout_down', 'bearish_drift'):
        try:
            from . import paper_journal as pj
            pj_headline = (synth.get('mtf_structure') or {}).get('headline') or dir_raw.replace('_', ' ').title()
            paper_entry = pj.record_entry(
                asset_class='equity',
                exchange='NSE',
                asset_key=ticker,
                symbol=rec['symbol'],
                token=tok,
                raw_direction=dir_raw,
                entry_price=float(rec['ltp']),
                closed_5m_bars=closed_5m,
                conclusion=f"{pj_headline} (Pace RVOL {rec.get('intraday_rvol') or 0:.2f}× · Day {day_pct:+.2f}%)",
                timeframe=ep_res.get('timeframe') or '5m',
                technical_strength=strength,
                trigger_level=ep_res.get('level'),
                signals=synth.get('signals') or [],
                entry_dt=now,
            )
        except Exception:
            pass

    qualifies_for_alert = bool(
        synth.get('alert_worthy')
        and ep_res.get('should_deliver')
        and aligned_with_day
        and strength >= 0.62
        and (irvol >= 2.2 or rec.get('is_priority'))
        and abs(day_pct) >= 2.0
    )

    return {
        'ticker': ticker,
        'symbol': rec['symbol'],
        'isin': rec.get('isin') or '',
        'name': rec.get('name') or ticker,
        'token': tok,
        'market_cap_crore': rec['market_cap_crore'],
        'cap_category': rec['cap_category'],
        'ltp': rec['ltp'],
        'day_pct': day_pct,
        'intraday_rvol': rec.get('intraday_rvol'),
        'intraday_range_pos': rec.get('intraday_range_pos'),
        'today_turnover_cr': rec.get('today_turnover_cr'),
        'bhav_5d_rvol': rec.get('bhav_5d_rvol'),
        'bhav_5d_pattern': rec.get('bhav_5d_pattern'),
        'technical_direction': dir_raw,
        'technical_strength': strength,
        'atr_14': (tf_results.get('15m') or {}).get('atr_14') or (tf_results.get('5m') or {}).get('atr_14'),
        'alert_worthy': bool(synth.get('alert_worthy')),
        'qualifies_for_alert': qualifies_for_alert,
        'observation_time': synth.get('observation_time'),
        'signals': synth.get('signals') or [],
        'mtf_structure': synth.get('mtf_structure') or {},
        'episode': {
            'action': ep_res.get('action'),
            'should_deliver': bool(ep_res.get('should_deliver')),
            'reason': ep_res.get('reason'),
            'episode_id': ep_res.get('episode_id'),
            'level': ep_res.get('level'),
            'timeframe': ep_res.get('timeframe'),
        },
        'market_structure_shadow': ms_summary,
        'paper_trade': paper_entry,
        'market_direction_probability': None,
        'score_disclaimer': 'Technical observation only; market prediction unvalidated.',
    }


def scan_nse_equities(
    *,
    max_deep: int = 10,
    priority_tickers: set[str] | None = None,
    now: datetime | None = None,
    api=None,
    runtime: Path = DW_ROOT / 'runtime',
) -> dict:
    """Full 2-stage live NSE equity DriftWatch scan (>600 Cr universe)."""
    now = now or datetime.now(timezone.utc)
    t0 = time.perf_counter()
    baselines = load_equity_baselines(runtime=runtime, as_of=now.astimezone(IST).date())
    if not baselines:
        return {'status': 'no_universe', 'scanned_at': now.isoformat(), 'items': []}

    if api is None:
        from server.smartapi import SmartAPI, load_env
        load_env(REPO_ROOT / '.env')
        api = SmartAPI()

    sweep = sweep_nse_quotes(
        baselines,
        api=api,
        now=now,
        priority_tickers=priority_tickers,
    )

    # Pick priority tickers (positions / active catalysts) + top abnormal intraday movers up to max_deep
    selected: list[dict] = []
    seen: set[str] = set()
    for t, rec in (sweep.get('priority_quotes') or {}).items():
        if t not in seen and len(selected) < max_deep:
            seen.add(t)
            selected.append(rec)
    for rec in (sweep.get('top_movers') or []):
        if rec['ticker'] not in seen and len(selected) < max_deep:
            seen.add(rec['ticker'])
            selected.append(rec)

    analyzed: list[dict] = []
    for rec in selected:
        base = baselines.get(rec['ticker'])
        if not base:
            continue
        res = analyze_equity_candidate(rec, base, api=api, now=now)
        if res is not None:
            analyzed.append(res)

    analyzed.sort(
        key=lambda x: (bool(x['qualifies_for_alert']), x['technical_strength'], x['intraday_rvol'] or 0.0),
        reverse=True,
    )
    report = {
        'status': 'ok',
        'scanned_at': now.isoformat(),
        'elapsed_seconds': round(time.perf_counter() - t0, 2),
        'engine': 'driftwatch_2.0_equity_intraday',
        'paper_research_only': True,
        'market_direction_probability': None,
        'score_disclaimer': 'Technical signal strength measures relative volume and closed-candle structure, not profit probability.',
        'sweep': {
            'universe_tokens': sweep['universe_tokens'],
            'quotes_acquired': sweep['quotes_acquired'],
            'batch_errors': sweep['batch_errors'],
            'expected_volume_fraction': sweep['expected_volume_fraction'],
            'abnormal_movers_count': sweep['abnormal_movers_count'],
            'elapsed_seconds': sweep['elapsed_seconds'],
        },
        'deep_analyzed_count': len(analyzed),
        'qualifying_alerts_count': sum(1 for x in analyzed if x['qualifies_for_alert']),
        'top_movers': (sweep.get('top_movers') or [])[:25],
        'items': analyzed,
    }
    _atomic_write_json(OUT_DIR / 'latest.json', report)
    return report
