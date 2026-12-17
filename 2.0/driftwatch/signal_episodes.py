"""DriftWatch 2.0 — Persistent Commodity Signal Episode Lifecycle Manager.

Manages the full lifecycle of commodity technical signals across restarts:
  watching -> provisional -> confirmed -> invalidated / reversed / expired

Enforces strict invariants:
  1. A fresh provisional crossing requires consecutive observations transitioning from the intact
     side of a previously known level to the broken side (never re-firing just because price stays
     below support, and never firing after a bounce on an already-broken level).
  2. A confirmed episode NEVER reverts to a provisional warning for the same asset/direction/zone.
  3. Nearby levels within 0.6 * ATR are clustered into the same episode zone (deduplicated).
  4. Once broken, a level zone requires a meaningful closed-candle reclaim/reset (>= 0.35 * ATR)
     back to the intact side before another fresh crossing can trigger.
  5. Short-term countertrend bounces (5m against an active 15m/1h confirmed episode) are classified
     as countertrend recoveries, never standalone bullish/bearish reversals.
  6. Shadow mode allows recording every provisional signal in SQLite + outcome ledger while
     suppressing individual provisional Telegram notifications until verified.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import math
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

DW_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = DW_ROOT / 'runtime' / 'commodities-tech' / 'episodes.sqlite3'

TF_RANK = {'5m': 1, '15m': 2, '1h': 3, '1d': 4}


def classify_signal_timing(
    price: float | None,
    trigger_level: float | None,
    direction: str,
    atr: float | None,
) -> dict:
    """Classify technical signal timing relative to trigger level and instrument volatility (ATR).

    Stages:
      - invalidated_setup : price crossed back across the trigger level by > 0.15 * ATR
      - developing_setup  : <= 0.65 * ATR AND <= 0.50% beyond trigger level
      - move_underway     : <= 1.60 * ATR AND < 1.25% beyond trigger level
      - extended_move     : > 1.60 * ATR OR >= 1.25% beyond trigger level (move already largely occurred!)
    """
    if price is None or trigger_level is None or trigger_level <= 0:
        return {
            'stage': 'developing_setup',
            'label': 'Developing setup',
            'distance_pct': 0.0,
            'distance_atr': 0.0,
            'summary': 'Trigger distance unavailable',
        }
    is_up = direction in ('up', 'bullish', 'breakout_up', 'bullish_drift')
    signed_diff = (float(price) - float(trigger_level)) if is_up else (float(trigger_level) - float(price))
    dist_pct = round(signed_diff / float(trigger_level) * 100.0, 2)
    eff_atr = max(float(atr or 0.0), float(trigger_level) * 0.001, 1e-6)
    dist_atr = round(signed_diff / eff_atr, 2)
    side_word = 'above' if is_up else 'below'
    if signed_diff < -0.15 * eff_atr:
        stage, label = 'invalidated_setup', 'Invalidated setup'
    elif dist_atr <= 0.65 and dist_pct <= 0.50:
        stage, label = 'developing_setup', 'Developing setup'
    elif dist_atr <= 1.60 and dist_pct < 1.25:
        stage, label = 'move_underway', 'Move underway'
    else:
        stage, label = 'extended_move', 'Extended move (already occurred)'
    summary = f"{dist_pct:+.2f}% ({dist_atr:+.1f}× ATR) {side_word} trigger ₹{float(trigger_level):,.2f}"
    return {
        'stage': stage,
        'label': label,
        'distance_pct': dist_pct,
        'distance_atr': dist_atr,
        'summary': summary,
    }


@contextlib.contextmanager
def _connect(db_path: Path):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=20.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute('PRAGMA journal_mode=WAL')
        with conn:
            yield conn
    finally:
        conn.close()


def initialize(db_path: Path = DEFAULT_DB) -> None:
    with _connect(db_path) as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS signal_episodes(
                episode_id TEXT PRIMARY KEY,
                asset TEXT NOT NULL,
                contract_symbol TEXT NOT NULL,
                timeframe TEXT NOT NULL,
                level REAL NOT NULL,
                level_id TEXT NOT NULL,
                direction TEXT NOT NULL,
                state TEXT NOT NULL,
                first_detected_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                provisional_at TEXT,
                confirmed_at TEXT,
                invalidated_at TEXT,
                provisional_alert_id TEXT,
                confirmed_alert_id TEXT,
                entry_price REAL,
                last_price REAL,
                max_strength REAL NOT NULL DEFAULT 0.0,
                atr_ref REAL NOT NULL DEFAULT 0.0,
                reclaimed_since_break INTEGER NOT NULL DEFAULT 0,
                payload TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS se_asset_state ON signal_episodes(asset, contract_symbol, state, updated_at DESC);

            CREATE TABLE IF NOT EXISTS level_watch_state(
                watch_key TEXT PRIMARY KEY,
                asset TEXT NOT NULL,
                contract_symbol TEXT NOT NULL,
                timeframe TEXT NOT NULL,
                direction TEXT NOT NULL,
                level REAL NOT NULL,
                last_price REAL NOT NULL,
                last_obs_at TEXT NOT NULL,
                was_intact INTEGER NOT NULL,
                broken_without_reset INTEGER NOT NULL DEFAULT 0,
                last_reset_at TEXT
            );
        """)


def _level_zone_id(asset: str, contract: str, tf: str, direction: str, level: float, atr: float) -> str:
    tol = max(atr * 0.6, level * 0.002, 1e-6)
    bucket = int(round(level / tol))
    raw = f'{asset}|{contract}|{tf}|{direction}|{bucket}'
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16]


def _same_zone(lvl_a: float, lvl_b: float, atr: float) -> bool:
    tol = max(atr * 0.6, max(lvl_a, lvl_b) * 0.0025, 1e-6)
    return abs(lvl_a - lvl_b) <= tol


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _dir_sign(direction: str) -> int:
    d = (direction or '').lower()
    if d in ('up', 'bullish', 'breakout_up', 'bullish_drift', 'provisional_breakout_up'):
        return 1
    if d in ('down', 'bearish', 'breakout_down', 'bearish_drift', 'provisional_breakdown_down'):
        return -1
    return 0


def _norm_dir(direction: str) -> str:
    s = _dir_sign(direction)
    return 'up' if s > 0 else ('down' if s < 0 else 'neutral')


def update_level_watch(
    db_path: Path,
    *,
    asset: str,
    contract_symbol: str,
    timeframe: str,
    direction: str,
    level: float,
    price: float,
    atr: float,
    obs_dt: datetime,
    is_closed_candle: bool = False,
) -> dict:
    """Track consecutive observations around a level to enforce genuine fresh crossings + reset latch."""
    initialize(db_path)
    norm_d = _norm_dir(direction)
    lid = _level_zone_id(asset, contract_symbol, timeframe, norm_d, level, atr)
    obs_iso = obs_dt.astimezone(timezone.utc).isoformat()
    reset_buf = max(0.35 * atr, level * 0.001)
    # Intact side: for support breakdown ('down'), intact means price >= level; for resistance breakout ('up'), price <= level
    currently_intact = (price >= level) if norm_d == 'down' else (price <= level)
    meaningful_reset = ((price >= level + reset_buf) if norm_d == 'down' else (price <= level - reset_buf))

    with _connect(db_path) as conn:
        row = conn.execute('SELECT * FROM level_watch_state WHERE watch_key=?', (lid,)).fetchone()
        if not row:
            conn.execute(
                'INSERT INTO level_watch_state VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                (lid, asset, contract_symbol, timeframe, norm_d, level, price, obs_iso,
                 1 if currently_intact else 0, 0 if currently_intact else 1, obs_iso if currently_intact else None),
            )
            return {
                'watch_key': lid, 'prev_price': None, 'was_intact': currently_intact,
                'broken_without_reset': not currently_intact, 'fresh_transition': False,
            }

        prev_price = float(row['last_price'])
        was_intact = bool(row['was_intact'])
        broken_no_reset = bool(row['broken_without_reset'])
        last_reset_at = row['last_reset_at']

        # A meaningful reset on a closed candle (or deep reclaim >= 0.5*ATR live) clears the broken_without_reset latch
        deep_reclaim = ((price >= level + 0.55 * atr) if norm_d == 'down' else (price <= level - 0.55 * atr))
        if broken_no_reset and ((is_closed_candle and meaningful_reset) or deep_reclaim):
            broken_no_reset = False
            last_reset_at = obs_iso

        # Fresh crossing transition: previously intact (and not locked by unreset break) -> now moving across level
        moving_across = (price < prev_price and price < level) if norm_d == 'down' else (price > prev_price and price > level)
        fresh_transition = bool(was_intact and not broken_no_reset and moving_across)
        if not currently_intact:
            broken_no_reset = True

        conn.execute(
            """UPDATE level_watch_state
               SET level=?, last_price=?, last_obs_at=?, was_intact=?, broken_without_reset=?, last_reset_at=?
               WHERE watch_key=?""",
            (level, price, obs_iso, 1 if currently_intact else 0, 1 if broken_no_reset else 0, last_reset_at, lid),
        )
        return {
            'watch_key': lid,
            'prev_price': prev_price,
            'was_intact': was_intact,
            'broken_without_reset': broken_no_reset,
            'fresh_transition': fresh_transition,
        }


def expire_and_check_invalidations(
    db_path: Path,
    *,
    asset: str,
    contract_symbol: str,
    closed_5m_close: float | None,
    closed_15m_close: float | None,
    atr: float,
    now_dt: datetime,
) -> list[dict]:
    """Expire stale episodes, update reset latches, and detect confirmed-episode invalidations."""
    initialize(db_path)
    now_utc = now_dt.astimezone(timezone.utc)
    now_iso = now_utc.isoformat()
    invalidation_actions = []

    with _connect(db_path) as conn:
        rows = conn.execute(
            """SELECT * FROM signal_episodes
               WHERE asset=? AND contract_symbol=? AND state IN ('provisional','confirmed')
               ORDER BY first_detected_at ASC""",
            (asset, contract_symbol),
        ).fetchall()

        for row in rows:
            ep = dict(row)
            payload = json.loads(ep['payload'])
            exp_dt = _parse_iso(ep['expires_at'])
            if exp_dt and now_utc >= exp_dt:
                payload.setdefault('transitions', []).append({'at': now_iso, 'from': ep['state'], 'to': 'expired', 'reason': 'ttl_expired'})
                conn.execute(
                    "UPDATE signal_episodes SET state='expired', updated_at=?, payload=? WHERE episode_id=?",
                    (now_iso, json.dumps(payload), ep['episode_id']),
                )
                continue

            lvl = float(ep['level'])
            ep_atr = max(float(ep['atr_ref'] or 0.0), atr, lvl * 0.002)
            tf = ep['timeframe']
            direction = ep['direction']
            ref_close = closed_15m_close if (tf == '1h' and closed_15m_close) else closed_5m_close
            if not ref_close or not math.isfinite(ref_close):
                continue

            # Check meaningful reset latch (>= 0.35*ATR back on intact side)
            reclaimed = (ref_close >= lvl + 0.35 * ep_atr) if direction == 'down' else (ref_close <= lvl - 0.35 * ep_atr)
            if reclaimed and not ep['reclaimed_since_break']:
                conn.execute(
                    'UPDATE signal_episodes SET reclaimed_since_break=1, updated_at=? WHERE episode_id=?',
                    (now_iso, ep['episode_id']),
                )

            # Check invalidation (>= 0.55*ATR closed back across the broken level)
            inv_buf = max(0.55 * ep_atr, lvl * 0.0025)
            invalidated = (ref_close >= lvl + inv_buf) if direction == 'down' else (ref_close <= lvl - inv_buf)
            if invalidated:
                prev_state = ep['state']
                payload.setdefault('transitions', []).append({
                    'at': now_iso, 'from': prev_state, 'to': 'invalidated',
                    'ref_close': round(ref_close, 2), 'level': round(lvl, 2),
                })
                conn.execute(
                    """UPDATE signal_episodes
                       SET state='invalidated', invalidated_at=?, updated_at=?, last_price=?, reclaimed_since_break=1, payload=?
                       WHERE episode_id=?""",
                    (now_iso, now_iso, ref_close, json.dumps(payload), ep['episode_id']),
                )
                # Emit an invalidation alert ONLY for previously confirmed structural episodes (avoid minor 5m noise)
                if prev_state == 'confirmed' and (tf in ('15m', '1h') or float(ep['max_strength'] or 0) >= 0.65):
                    invalidation_actions.append({
                        'action': 'invalidation',
                        'should_deliver': True,
                        'episode_id': ep['episode_id'],
                        'asset': asset,
                        'contract_symbol': contract_symbol,
                        'timeframe': tf,
                        'direction': direction,
                        'level': lvl,
                        'first_detected_at': ep['first_detected_at'],
                        'confirmed_at': ep['confirmed_at'],
                        'invalidated_at': now_iso,
                        'ref_close': round(ref_close, 2),
                        'reason': f"Closed price ₹{ref_close:,.2f} reclaimed {'above' if direction == 'down' else 'below'} prior broken {tf} level ₹{lvl:,.2f}",
                    })
    return invalidation_actions


def evaluate_provisional(
    db_path: Path,
    ew: dict,
    *,
    atr: float,
    now_dt: datetime,
    shadow_mode: bool = True,
) -> dict:
    """Process a Stage 1 provisional crossing through the persistent episode state machine."""
    initialize(db_path)
    now_utc = now_dt.astimezone(timezone.utc)
    now_iso = now_utc.isoformat()
    asset = ew['asset']
    sym = ew['symbol']
    tf = ew.get('level_source_tf') or '5m'
    lvl = float(ew['crossed_level'])
    ltp = float(ew['live_ltp'])
    direction = _norm_dir(ew['direction'])
    ep_atr = max(atr, lvl * 0.002)

    with _connect(db_path) as conn:
        active = [dict(r) for r in conn.execute(
            """SELECT * FROM signal_episodes
               WHERE asset=? AND contract_symbol=? AND state IN ('provisional','confirmed')
               ORDER BY first_detected_at DESC""",
            (asset, sym),
        ).fetchall()]

        # Rule 1: NEVER revert to a provisional warning when a confirmed same-direction episode is already active!
        for ep in active:
            if ep['direction'] == direction and ep['state'] == 'confirmed':
                if _same_zone(lvl, float(ep['level']), ep_atr) or TF_RANK.get(ep['timeframe'], 1) >= TF_RANK.get(tf, 1):
                    return {
                        'action': 'suppressed_already_confirmed',
                        'should_deliver': False,
                        'episode_id': ep['episode_id'],
                        'reason': f"Confirmed {ep['timeframe']} {direction} episode already active at ₹{ep['level']:,.2f}; Stage 1 never fires after Stage 2.",
                    }

        # Rule 2: Deduplicate same-direction active provisional episode in the same zone (or higher-TF provisional)
        for ep in active:
            if ep['direction'] == direction and ep['state'] == 'provisional':
                if _same_zone(lvl, float(ep['level']), ep_atr) or TF_RANK.get(ep['timeframe'], 1) >= TF_RANK.get(tf, 1):
                    conn.execute(
                        'UPDATE signal_episodes SET last_price=?, updated_at=? WHERE episode_id=?',
                        (ltp, now_iso, ep['episode_id']),
                    )
                    return {
                        'action': 'suppressed_duplicate_provisional',
                        'should_deliver': False,
                        'episode_id': ep['episode_id'],
                        'reason': f"Active provisional {ep['timeframe']} {direction} episode already tracked at ₹{ep['level']:,.2f}.",
                    }

        # Rule 3: Require meaningful reset before re-alerting a recently broken level in the same zone (last 4h)
        recent_cutoff = (now_utc - timedelta(hours=4)).isoformat()
        recent = [dict(r) for r in conn.execute(
            """SELECT * FROM signal_episodes
               WHERE asset=? AND contract_symbol=? AND direction=? AND updated_at>=?
               ORDER BY updated_at DESC LIMIT 6""",
            (asset, sym, direction, recent_cutoff),
        ).fetchall()]
        for ep in recent:
            if _same_zone(lvl, float(ep['level']), ep_atr) and not ep['reclaimed_since_break']:
                return {
                    'action': 'suppressed_unreset_level',
                    'should_deliver': False,
                    'episode_id': ep['episode_id'],
                    'reason': f"Level zone ₹{lvl:,.2f} already triggered without an intervening meaningful reclaim/reset.",
                }

        # Rule 4: Tag short-term opposite-direction crossing against active confirmed 15m/1h episode as countertrend recovery
        opp_confirmed = [
            ep for ep in active
            if ep['direction'] != direction and ep['state'] == 'confirmed' and TF_RANK.get(ep['timeframe'], 1) >= 2
        ]
        context = 'countertrend_recovery' if (opp_confirmed and tf == '5m') else 'fresh_provisional_crossing'

        lid = _level_zone_id(asset, sym, tf, direction, lvl, ep_atr)
        ep_id = hashlib.sha256(f'ep|{asset}|{sym}|{tf}|{direction}|{lid}|{now_iso[:16]}'.encode('utf-8')).hexdigest()[:20]
        ttl_hours = 4 if tf in ('5m', '15m') else 8
        exp_iso = (now_utc + timedelta(hours=ttl_hours)).isoformat()
        payload = {
            'context': context,
            'early_warning': ew,
            'opposing_confirmed_episode_id': opp_confirmed[0]['episode_id'] if opp_confirmed else None,
            'transitions': [{'at': now_iso, 'from': 'watching', 'to': 'provisional', 'price': ltp, 'level': lvl}],
        }
        conn.execute(
            """INSERT OR IGNORE INTO signal_episodes VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (ep_id, asset, sym, tf, lvl, lid, direction, 'provisional',
             now_iso, now_iso, exp_iso, now_iso, None, None, None, None,
             ltp, ltp, 0.35, ep_atr, 0, json.dumps(payload)),
        )

    if shadow_mode or context == 'countertrend_recovery':
        return {
            'action': 'shadow_countertrend_recovery' if context == 'countertrend_recovery' else 'shadow_provisional_recorded',
            'should_deliver': False,
            'episode_id': ep_id,
            'context': context,
            'reason': (
                'Short-term 5m countertrend recovery inside an active opposite intraday episode; suppressed.'
                if context == 'countertrend_recovery'
                else 'Provisional crossing stored in episode state + outcome ledger (Telegram shadow mode active).'
            ),
        }
    return {
        'action': 'deliver_provisional',
        'should_deliver': True,
        'episode_id': ep_id,
        'context': context,
        'reason': 'Fresh provisional crossing of intact level.',
    }


def _extract_primary_level_and_tf(synth: dict) -> tuple[str, float, float]:
    """Pick the highest-ranking aligned timeframe, its key price level, and ATR reference."""
    tfs = synth.get('timeframes') or {}
    direction = _norm_dir(synth.get('technical_direction') or 'neutral')
    atr_fallback = 0.0
    for k in ('15m', '1h', '5m'):
        if (tfs.get(k) or {}).get('atr_14'):
            atr_fallback = float(tfs[k]['atr_14'])
            break

    # Prefer explicit breakout/retest on highest intraday timeframe (1h > 15m > 5m)
    for label in ('1h', '15m', '5m'):
        tf = tfs.get(label) or {}
        if tf.get('status') != 'ok':
            continue
        br = tf.get('breakout')
        if br and _norm_dir(br['type']) == direction:
            return label, float(br['level']), float(tf.get('atr_14') or atr_fallback or 1.0)
        rt = tf.get('retest')
        if rt and _norm_dir('up' if rt['type'].startswith('bullish') else 'down') == direction:
            return label, float(rt['level']), float(tf.get('atr_14') or atr_fallback or 1.0)

    # Check fast 5m-vs-15m closed breakout
    if any('closed 15m' in s for s in (synth.get('signals') or [])):
        sr15 = (tfs.get('15m') or {}).get('support_resistance') or {}
        node = sr15.get('nearest_resistance') if direction == 'up' else sr15.get('nearest_support')
        if node:
            return '15m', float(node['level']), float((tfs.get('15m') or {}).get('atr_14') or atr_fallback or 1.0)

    # Fallback to last close on 15m or 5m
    for label in ('15m', '5m', '1h'):
        tf = tfs.get(label) or {}
        if tf.get('last_close'):
            return label, float(tf['last_close']), float(tf.get('atr_14') or atr_fallback or 1.0)
    return '5m', 0.0, max(atr_fallback, 1.0)


def evaluate_confirmed(
    db_path: Path,
    synth: dict,
    *,
    now_dt: datetime,
) -> dict:
    """Evaluate a Stage 2 closed-candle signal against persistent episodes; return exact lifecycle decision."""
    initialize(db_path)
    now_utc = now_dt.astimezone(timezone.utc)
    now_iso = now_utc.isoformat()
    asset = synth['asset']
    sym = (synth.get('contract') or {}).get('symbol') or asset
    direction = _norm_dir(synth.get('technical_direction') or 'neutral')
    strength = float(synth.get('technical_strength') or 0.0)
    ltp = float((synth.get('open_interest') or {}).get('ltp') or (synth.get('timeframes') or {}).get('5m', {}).get('last_close') or 0.0)
    mtf = synth.get('mtf_structure') or {}

    if not synth.get('alert_worthy') or direction == 'neutral':
        return {'action': 'no_signal', 'should_deliver': False, 'reason': 'Below confirmation threshold or neutral.'}

    tf, lvl, ep_atr = _extract_primary_level_and_tf(synth)
    ep_atr = max(ep_atr, lvl * 0.002, 1e-6)
    lid = _level_zone_id(asset, sym, tf, direction, lvl, ep_atr)

    with _connect(db_path) as conn:
        active = [dict(r) for r in conn.execute(
            """SELECT * FROM signal_episodes
               WHERE asset=? AND contract_symbol=? AND state IN ('provisional','confirmed')
               ORDER BY first_detected_at ASC""",
            (asset, sym),
        ).fetchall()]

        # 1. Check same-direction active CONFIRMED episode first (prevent duplicate spam!)
        same_confirmed = [ep for ep in active if ep['direction'] == direction and ep['state'] == 'confirmed']
        if same_confirmed:
            ep = same_confirmed[-1]
            payload = json.loads(ep['payload'])
            prev_rank = TF_RANK.get(ep['timeframe'], 1)
            new_rank = TF_RANK.get(tf, 1)
            prev_str = float(ep['max_strength'] or 0.0)
            same_z = _same_zone(lvl, float(ep['level']), ep_atr)
            # Only emit an update if timeframe promoted (e.g. 5m -> 15m/1h) OR strength jumped >= +0.18 on a distinct new level
            material_upgrade = (new_rank > prev_rank and strength >= prev_str + 0.08) or (not same_z and strength >= prev_str + 0.18)
            if not material_upgrade:
                conn.execute(
                    'UPDATE signal_episodes SET last_price=?, updated_at=? WHERE episode_id=?',
                    (ltp, now_iso, ep['episode_id']),
                )
                return {
                    'action': 'suppressed_active_confirmed',
                    'should_deliver': False,
                    'episode_id': ep['episode_id'],
                    'reason': f"Confirmed {ep['timeframe']} {direction} episode already active at ₹{ep['level']:,.2f} (no material upgrade).",
                }
            # Material strengthening of existing confirmed episode
            payload.setdefault('transitions', []).append({
                'at': now_iso, 'from': 'confirmed', 'to': 'confirmed_strengthened',
                'prev_tf': ep['timeframe'], 'new_tf': tf, 'level': lvl, 'strength': strength,
            })
            payload['mtf_structure'] = mtf
            payload['signals'] = synth.get('signals') or []
            conn.execute(
                """UPDATE signal_episodes
                   SET timeframe=?, level=?, level_id=?, updated_at=?, last_price=?, max_strength=?, payload=?
                   WHERE episode_id=?""",
                (tf if new_rank >= prev_rank else ep['timeframe'], lvl, lid, now_iso, ltp,
                 max(prev_str, strength), json.dumps(payload), ep['episode_id']),
            )
            return {
                'action': 'material_strengthening',
                'should_deliver': True,
                'episode_id': ep['episode_id'],
                'first_detected_at': ep['first_detected_at'],
                'provisional_at': ep['provisional_at'],
                'level': lvl,
                'timeframe': tf,
                'direction': direction,
                'reason': f"Existing {ep['timeframe']} {direction} episode strengthened to {tf} (strength {prev_str:.2f} -> {strength:.2f}).",
            }

        # 2. Check opposite-direction active CONFIRMED episode (distinguish countertrend recovery vs genuine reversal!)
        opp_confirmed = [ep for ep in active if ep['direction'] != direction and ep['state'] == 'confirmed']
        if opp_confirmed:
            top_opp = max(opp_confirmed, key=lambda x: TF_RANK.get(x['timeframe'], 1))
            opp_rank = TF_RANK.get(top_opp['timeframe'], 1)
            new_rank = TF_RANK.get(tf, 1)
            # A 5m bounce against an active un-invalidated 15m/1h confirmed episode is a countertrend recovery, NOT a reversal!
            if new_rank < opp_rank and new_rank <= 1:
                return {
                    'action': 'suppressed_countertrend_recovery',
                    'should_deliver': False,
                    'episode_id': top_opp['episode_id'],
                    'reason': f"5m {direction} move against active confirmed {top_opp['timeframe']} {top_opp['direction']} episode at ₹{top_opp['level']:,.2f} — countertrend recovery only, reversal not established.",
                }
            # Higher/equal intraday timeframe flipped -> mark prior episode reversed and emit confirmed_reversal!
            for old_ep in opp_confirmed:
                old_p = json.loads(old_ep['payload'])
                old_p.setdefault('transitions', []).append({'at': now_iso, 'from': 'confirmed', 'to': 'reversed', 'by_tf': tf, 'price': ltp})
                conn.execute(
                    "UPDATE signal_episodes SET state='reversed', updated_at=?, last_price=?, payload=? WHERE episode_id=?",
                    (now_iso, ltp, json.dumps(old_p), old_ep['episode_id']),
                )
            transition_kind = 'confirmed_reversal'
        else:
            transition_kind = None

        # 3. Check same-direction active PROVISIONAL episode -> promote it cleanly to CONFIRMED (preserve lineage!)
        same_prov = [ep for ep in active if ep['direction'] == direction and ep['state'] == 'provisional']
        if same_prov:
            ep = same_prov[0]
            payload = json.loads(ep['payload'])
            payload.setdefault('transitions', []).append({
                'at': now_iso, 'from': 'provisional', 'to': 'confirmed',
                'tf': tf, 'level': lvl, 'price': ltp, 'strength': strength,
            })
            payload['mtf_structure'] = mtf
            payload['signals'] = synth.get('signals') or []
            ttl_hours = 4 if tf in ('5m', '15m') else 8
            exp_iso = (now_utc + timedelta(hours=ttl_hours)).isoformat()
            conn.execute(
                """UPDATE signal_episodes
                   SET state='confirmed', timeframe=?, level=?, level_id=?, confirmed_at=?, updated_at=?,
                       expires_at=?, last_price=?, max_strength=?, atr_ref=?, payload=?
                   WHERE episode_id=?""",
                (tf, lvl, lid, now_iso, now_iso, exp_iso, ltp, max(float(ep['max_strength'] or 0), strength),
                 ep_atr, json.dumps(payload), ep['episode_id']),
            )
            return {
                'action': transition_kind or 'confirmed_update',
                'should_deliver': True,
                'episode_id': ep['episode_id'],
                'first_detected_at': ep['first_detected_at'],
                'provisional_at': ep['provisional_at'],
                'level': lvl,
                'timeframe': tf,
                'direction': direction,
                'reason': f"Provisional episode from {ep['provisional_at']} confirmed on closed {tf} candle at ₹{lvl:,.2f}.",
            }

        # 4. Brand-new confirmed episode
        ep_id = hashlib.sha256(f'ep|{asset}|{sym}|{tf}|{direction}|{lid}|{now_iso[:16]}'.encode('utf-8')).hexdigest()[:20]
        ttl_hours = 4 if tf in ('5m', '15m') else 8
        exp_iso = (now_utc + timedelta(hours=ttl_hours)).isoformat()
        payload = {
            'mtf_structure': mtf,
            'signals': synth.get('signals') or [],
            'transitions': [{'at': now_iso, 'from': 'watching', 'to': 'confirmed', 'tf': tf, 'level': lvl, 'price': ltp, 'strength': strength}],
        }
        conn.execute(
            """INSERT OR IGNORE INTO signal_episodes VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (ep_id, asset, sym, tf, lvl, lid, direction, 'confirmed',
             now_iso, now_iso, exp_iso, None, now_iso, None, None, None,
             ltp, ltp, strength, ep_atr, 0, json.dumps(payload)),
        )
        return {
            'action': transition_kind or 'new_confirmed_signal',
            'should_deliver': True,
            'episode_id': ep_id,
            'first_detected_at': now_iso,
            'provisional_at': None,
            'level': lvl,
            'timeframe': tf,
            'direction': direction,
            'reason': f"New confirmed {tf} {direction} episode at ₹{lvl:,.2f}.",
        }


def active_episodes(db_path: Path = DEFAULT_DB, asset: str | None = None) -> list[dict]:
    if not db_path.exists():
        return []
    with _connect(db_path) as conn:
        if asset:
            rows = conn.execute(
                "SELECT * FROM signal_episodes WHERE asset=? AND state IN ('provisional','confirmed') ORDER BY updated_at DESC",
                (asset,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM signal_episodes WHERE state IN ('provisional','confirmed') ORDER BY updated_at DESC"
            ).fetchall()
    return [dict(r) for r in rows]
