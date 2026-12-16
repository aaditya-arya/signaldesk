"""Independent pre-outcome pattern observation & intraday excursion learner.

Guarantees:
  1. Initial rejection/pattern signals and subsequent follow-through confirmations are
     recorded as SEPARATE immutable timestamped observations.
  2. Subsequent candles NEVER retroactively modify or strengthen an earlier signal
     (enforced by SQLite BEFORE UPDATE trigger).
  3. Measures forward returns, Maximum Favourable Excursion (MFE), and Maximum Adverse
     Excursion (MAE) at +3, +6, +12, +24 bar horizons.
  4. Benchmarks pattern outcomes directly against ordinary non-pattern bars from the
     same asset & timeframe so we know honestly whether a pattern adds edge or not.
  5. Pattern-recognition confidence stays strictly separate from market-direction
     probability (which remains None until independently validated).
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import pattern_classifier as pc, pattern_features as pf

DW_ROOT = Path(__file__).resolve().parents[1]
OUTCOMES_DB = DW_ROOT / 'runtime' / 'pattern-outcomes.sqlite3'
HORIZONS = (3, 6, 12, 24)


@contextlib.contextmanager
def _connect(path: Path):
    conn = sqlite3.connect(path)
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def initialize(path: Path = OUTCOMES_DB) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with _connect(path) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS pattern_observations(
                id TEXT PRIMARY KEY,
                recorded_at TEXT NOT NULL,
                asset TEXT NOT NULL,
                symbol TEXT NOT NULL,
                timeframe TEXT NOT NULL,
                bar_time TEXT NOT NULL,
                pattern TEXT NOT NULL,
                direction TEXT NOT NULL,
                stage TEXT NOT NULL,
                recognizer TEXT NOT NULL,
                pattern_confidence REAL NOT NULL,
                market_direction_probability REAL,
                entry_price REAL NOT NULL,
                atr REAL,
                payload TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS po_asset_time ON pattern_observations(asset, timeframe, bar_time DESC);
            CREATE TRIGGER IF NOT EXISTS po_no_retroactive_edit BEFORE UPDATE ON pattern_observations
            BEGIN
                SELECT RAISE(ABORT, 'Pattern observations are immutable; subsequent candles cannot alter earlier signals');
            END;

            CREATE TABLE IF NOT EXISTS pattern_excursions(
                obs_id TEXT NOT NULL,
                horizon_bars INTEGER NOT NULL,
                forward_return_pct REAL NOT NULL,
                signed_return_pct REAL,
                mfe_pct REAL,
                mae_pct REAL,
                exit_bar_time TEXT NOT NULL,
                PRIMARY KEY (obs_id, horizon_bars)
            );
        """)


def _obs_id(asset: str, symbol: str, timeframe: str, bar_time: str, stage: str) -> str:
    raw = f"{asset}|{symbol}|{timeframe}|{bar_time}|{stage}"
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:24]


def record_observation(path: Path, *, asset: str, symbol: str, timeframe: str,
                       extracted: dict, pred: dict) -> str:
    """Persist one immutable timestamped observation (initial_signal OR confirmed_followthrough)."""
    initialize(path)
    oid = _obs_id(asset, symbol, timeframe, extracted['bar_time'], pred['stage'])
    with _connect(path) as db:
        db.execute(
            """INSERT OR IGNORE INTO pattern_observations
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                oid,
                datetime.now(timezone.utc).isoformat(),
                asset, symbol, timeframe, extracted['bar_time'],
                pred['pattern'], pred['direction'], pred['stage'],
                pred.get('recognizer', 'deterministic_only'),
                float(pred['pattern_confidence']),
                None,  # market_direction_probability is NEVER fabricated!
                float(extracted['close']),
                float(extracted['atr']),
                json.dumps({'features': extracted['features'], 'reasons': pred.get('reasons', [])}),
            ),
        )
    return oid


def compute_excursions(bars: list[dict], entry_idx: int, direction: str, horizon: int) -> dict | None:
    """Compute forward return, MFE, and MAE strictly over future bars [entry_idx+1 .. entry_idx+horizon]."""
    if entry_idx + horizon >= len(bars):
        return None
    entry_close = float(bars[entry_idx]['close'])
    if entry_close <= 0:
        return None
    fut = bars[entry_idx + 1:entry_idx + horizon + 1]
    exit_close = float(fut[-1]['close'])
    raw_ret = (exit_close / entry_close - 1.0) * 100.0
    max_hi = max(float(b['high']) for b in fut)
    min_lo = min(float(b['low']) for b in fut)
    up_exc = (max_hi / entry_close - 1.0) * 100.0
    dn_exc = (entry_close / min_lo - 1.0) * 100.0 if min_lo > 0 else 0.0

    if direction == 'bullish':
        signed_ret = raw_ret
        mfe = max(0.0, up_exc)
        mae = max(0.0, (entry_close - min_lo) / entry_close * 100.0)
    elif direction == 'bearish':
        signed_ret = -raw_ret
        mfe = max(0.0, (entry_close - min_lo) / entry_close * 100.0)
        mae = max(0.0, up_exc)
    else:
        signed_ret = None
        mfe = max(up_exc, (entry_close - min_lo) / entry_close * 100.0)
        mae = min(up_exc, (entry_close - min_lo) / entry_close * 100.0)
    return {
        'forward_return_pct': round(raw_ret, 4),
        'signed_return_pct': round(signed_ret, 4) if signed_ret is not None else None,
        'mfe_pct': round(mfe, 4),
        'mae_pct': round(mae, 4),
        'exit_bar_time': fut[-1]['time'],
    }


def evaluate_historical_bars(bars_dir: Path, *, db_path: Path = OUTCOMES_DB,
                             timeframe: str = '1h', horizons: tuple[int, ...] = HORIZONS) -> dict:
    """Walk chronologically across saved MCX commodity bars, log immutable signals & benchmark vs ordinary bars."""
    initialize(db_path)
    from .pattern_review import _parse_bar_rows

    htf_map = {}
    for f1d in sorted(bars_dir.glob('*_1d.json')):
        d = json.loads(f1d.read_text(encoding='utf-8'))
        htf_map[d['asset']] = _parse_bar_rows(d.get('bars') or [])

    pattern_records = []
    ordinary_records = []

    for bf in sorted(bars_dir.glob(f'*_{timeframe}.json')):
        d = json.loads(bf.read_text(encoding='utf-8'))
        asset, symbol = d['asset'], d['symbol']
        bars = _parse_bar_rows(d.get('bars') or [])
        htf = htf_map.get(asset)
        if len(bars) < 40:
            continue
        max_h = max(horizons)
        for idx in range(25, len(bars) - max_h):
            ext = pf.extract_features(bars, idx, higher_tf_bars=htf)
            if not ext:
                continue
            pred = pc.predict_contextual_pattern(ext)
            if pred['pattern'] == 'non_pattern':
                # Ordinary market bar baseline (compare bullish & bearish neutral moves)
                ex6 = compute_excursions(bars, idx, 'bullish', 6)
                if ex6:
                    ordinary_records.append({'asset': asset, 'abs_ret_6': abs(ex6['forward_return_pct']),
                                             'mfe_6': ex6['mfe_pct'], 'mae_6': ex6['mae_pct'], 'ret_6': ex6['forward_return_pct']})
                continue
            oid = record_observation(db_path, asset=asset, symbol=symbol, timeframe=timeframe, extracted=ext, pred=pred)
            ex_map = {}
            with _connect(db_path) as db:
                for h in horizons:
                    ex = compute_excursions(bars, idx, pred['direction'], h)
                    if ex:
                        ex_map[h] = ex
                        db.execute(
                            'INSERT OR IGNORE INTO pattern_excursions VALUES(?,?,?,?,?,?,?)',
                            (oid, h, ex['forward_return_pct'], ex['signed_return_pct'], ex['mfe_pct'], ex['mae_pct'], ex['exit_bar_time']),
                        )
            pattern_records.append({
                'asset': asset, 'pattern': pred['pattern'], 'direction': pred['direction'],
                'stage': pred['stage'], 'confidence': pred['pattern_confidence'], 'excursions': ex_map,
            })

    # Aggregate 6-bar & 12-bar MFE/MAE & signed return vs ordinary non-pattern bars!
    ord_mean_mfe6 = round(float(np.mean([r['mfe_6'] for r in ordinary_records])), 3) if ordinary_records else None
    ord_mean_mae6 = round(float(np.mean([r['mae_6'] for r in ordinary_records])), 3) if ordinary_records else None
    ord_mean_abs6 = round(float(np.mean([r['abs_ret_6'] for r in ordinary_records])), 3) if ordinary_records else None

    by_pattern = {}
    for ptype in sorted({r['pattern'] for r in pattern_records}):
        grp = [r for r in pattern_records if r['pattern'] == ptype]
        s6 = [r['excursions'][6]['signed_return_pct'] for r in grp if 6 in r['excursions'] and r['excursions'][6]['signed_return_pct'] is not None]
        mfe6 = [r['excursions'][6]['mfe_pct'] for r in grp if 6 in r['excursions']]
        mae6 = [r['excursions'][6]['mae_pct'] for r in grp if 6 in r['excursions']]
        s12 = [r['excursions'][12]['signed_return_pct'] for r in grp if 12 in r['excursions'] and r['excursions'][12]['signed_return_pct'] is not None]
        mean_mfe = round(float(np.mean(mfe6)), 3) if mfe6 else None
        mean_mae = round(float(np.mean(mae6)), 3) if mae6 else None
        by_pattern[ptype] = {
            'observations': len(grp),
            'initial_signals': sum(r['stage'] == 'initial_signal' for r in grp),
            'followthrough_confirmations': sum(r['stage'] == 'confirmed_followthrough' for r in grp),
            'mean_signed_return_6bar_pct': round(float(np.mean(s6)), 3) if s6 else None,
            'favourable_rate_6bar_pct': round(float(np.mean([x > 0 for x in s6]) * 100.0), 1) if s6 else None,
            'mean_mfe_6bar_pct': mean_mfe,
            'mean_mae_6bar_pct': mean_mae,
            'mfe_mae_ratio_6bar': round(mean_mfe / mean_mae, 2) if (mean_mfe is not None and mean_mae and mean_mae > 0) else None,
            'mfe_lift_vs_ordinary_pct': round(mean_mfe - ord_mean_mfe6, 3) if (mean_mfe is not None and ord_mean_mfe6 is not None) else None,
            'mean_signed_return_12bar_pct': round(float(np.mean(s12)), 3) if s12 else None,
            'market_direction_probability': None,
        }

    with _connect(db_path) as db:
        total_obs = db.execute('SELECT COUNT(*) FROM pattern_observations').fetchone()[0]
        total_exc = db.execute('SELECT COUNT(*) FROM pattern_excursions').fetchone()[0]

    return {
        'timeframe': timeframe,
        'total_pattern_observations_logged': total_obs,
        'total_excursion_rows_logged': total_exc,
        'ordinary_non_pattern_baseline_6bar': {
            'samples': len(ordinary_records),
            'mean_abs_return_pct': ord_mean_abs6,
            'mean_mfe_pct': ord_mean_mfe6,
            'mean_mae_pct': ord_mean_mae6,
        },
        'by_pattern': by_pattern,
        'note': 'Historical in-sample/walk-forward excursions for research evaluation only; market_direction_probability remains None.',
    }
