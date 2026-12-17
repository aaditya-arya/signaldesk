"""DriftWatch 2.0 — Visual ₹1,00,000 Paper-Trade Journal & 15:30 IST Outcome Screenshot Engine.

Strictly paper simulation only (ZERO broker orders, ZERO LLM calls, ZERO profit guarantees):
  - Whenever DriftWatch 2.0 reaches a conclusion on an NSE stock or MCX commodity:
      1. Records a ₹1,00,000 notional paper trade at the exact detection/observation price.
      2. Renders a strictly point-in-time ENTRY chart PNG (ONLY closed candles <= detection time).
  - Automatically at NSE close (15:30 IST) — and also at MCX session close for evening commodities:
      3. Fetches realized 5m candles up to the settlement cutoff (15:30 IST / MCX close).
      4. Computes gross & cost-adjusted ₹ PnL, % return, final capital from ₹1,00,000, MFE & MAE.
      5. Renders a side-by-side CLOSE outcome chart PNG showing the exact entry marker and every
         subsequent candle through settlement.
  - Persists immutably to 2.0/runtime/paper-journal/paper_journal.sqlite3 and regenerates a
    standalone visual gallery at 2.0/runtime/paper-journal/index.html.
"""
from __future__ import annotations

import contextlib
import hashlib
import html
import json
import math
import sqlite3
import sys
import time
from datetime import date, datetime, time as dtime, timedelta, timezone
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

IST = ZoneInfo('Asia/Kolkata')
JOURNAL_DIR = DW_ROOT / 'runtime' / 'paper-journal'
CHARTS_DIR = JOURNAL_DIR / 'charts'
DEFAULT_DB = JOURNAL_DIR / 'paper_journal.sqlite3'
NOTIONAL_INR = 100_000.0
NSE_EQUITY_ROUNDTRIP_COST_PCT = 0.10  # Conservative intraday STT + brokerage + exchange + slippage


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
    CHARTS_DIR.mkdir(parents=True, exist_ok=True)
    with _connect(db_path) as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS paper_trades (
                trade_id TEXT PRIMARY KEY,
                asset_class TEXT NOT NULL,           -- 'equity' | 'commodity'
                exchange TEXT NOT NULL,              -- 'NSE' | 'MCX'
                asset_key TEXT NOT NULL,             -- ticker (e.g. UNICHEMLAB) or commodity (e.g. gold)
                symbol TEXT NOT NULL,                -- e.g. UNICHEMLAB-EQ or GOLD05FEB27FUT
                token TEXT NOT NULL,
                direction TEXT NOT NULL,             -- 'long' | 'short'
                raw_direction TEXT NOT NULL,
                timeframe TEXT NOT NULL,
                conclusion TEXT NOT NULL,
                technical_strength REAL NOT NULL DEFAULT 0.0,
                trigger_level REAL,
                entry_price REAL NOT NULL,
                notional_inr REAL NOT NULL DEFAULT 100000.0,
                units REAL NOT NULL,
                entry_at TEXT NOT NULL,
                session_date TEXT NOT NULL,
                settle_after TEXT NOT NULL,          -- e.g. 2026-12-17T15:30:00+05:30 (or 23:30/23:55 for evening MCX)
                entry_chart_path TEXT,
                close_chart_path TEXT,
                status TEXT NOT NULL DEFAULT 'open', -- 'open' | 'settled' | 'no_data'
                close_price REAL,
                close_at TEXT,
                gross_return_pct REAL,
                gross_pnl_inr REAL,
                cost_pct REAL,
                cost_inr REAL,
                net_return_pct REAL,
                net_pnl_inr REAL,
                final_value_inr REAL,
                mfe_pct REAL,
                mfe_inr REAL,
                mae_pct REAL,
                mae_inr REAL,
                created_at TEXT NOT NULL,
                settled_at TEXT,
                payload TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS pt_status_settle ON paper_trades(status, settle_after);
            CREATE INDEX IF NOT EXISTS pt_session_class ON paper_trades(session_date DESC, asset_class);
        """)


def _compute_settle_after(asset_class: str, entry_ist: datetime) -> datetime:
    """Equities always settle at 15:30 IST. Commodities before 15:30 settle at 15:30 IST; evening MCX settles at 23:30/23:55 IST."""
    d = entry_ist.date()
    cut_1530 = datetime.combine(d, dtime(15, 30), tzinfo=IST)
    if asset_class == 'equity':
        return cut_1530 if entry_ist <= cut_1530 else datetime.combine(d, dtime(15, 30), tzinfo=IST)
    if entry_ist < cut_1530:
        return cut_1530
    from server import market_schedule
    ch, cm = market_schedule.mcx_session_close_ist(entry_ist.astimezone(timezone.utc))
    return datetime.combine(d, dtime(ch, cm), tzinfo=IST)


def _render_chart(
    bars: list[dict],
    *,
    out_path: Path,
    title: str,
    subtitle: str,
    entry_price: float,
    direction: str,
    trigger_level: float | None = None,
    entry_idx: int | None = None,
    close_price: float | None = None,
    outcome_badge: str | None = None,
) -> Path:
    """Render a crisp dark OHLCV chart with causal swings, entry marker, trigger level, and outcome overlay."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    out_path.parent.mkdir(parents=True, exist_ok=True)
    visible = bars[-95:] if len(bars) > 95 else list(bars)
    offset = len(bars) - len(visible)
    if not visible:
        return out_path

    fig, (ax_p, ax_v) = plt.subplots(
        2, 1, figsize=(13.0, 7.0), sharex=True,
        gridspec_kw={'height_ratios': [4.3, 1.0]}, layout='constrained',
    )
    try:
        fig.patch.set_facecolor('#0b1120')
        for ax in (ax_p, ax_v):
            ax.set_facecolor('#0f172a')
            ax.tick_params(colors='#cbd5e1', labelsize=8)
            ax.grid(True, color='#1e293b', linestyle=':', linewidth=0.6, alpha=0.8)
            for sp in ax.spines.values():
                sp.set_color('#334155')

        xs = list(range(len(visible)))
        for x, b in zip(xs, visible):
            col = '#10b981' if b['close'] >= b['open'] else '#f43f5e'
            ax_p.vlines(x, b['low'], b['high'], color=col, linewidth=1.15)
            body = abs(b['close'] - b['open'])
            if body < 1e-9:
                ax_p.hlines(b['open'], x - 0.32, x + 0.32, color=col, linewidth=1.3)
            else:
                ax_p.add_patch(Rectangle((x - 0.32, min(b['open'], b['close'])), 0.64, body, facecolor=col, edgecolor=col))
            ax_v.bar(x, b['volume'], width=0.64, color=col, alpha=0.72)

        # Overlay causal confirmed swings on the bars being shown
        try:
            swings, _ = ms.extract_causal_swings(visible, tf_label='5m')
            if len(swings) >= 2:
                ax_p.plot([s['idx'] for s in swings], [s['price'] for s in swings], color='#38bdf8', linewidth=1.3, alpha=0.7)
            for s in swings[-8:]:
                dy = 9 if s['kind'] == 'high' else -13
                ax_p.annotate(
                    s['label'], (s['idx'], s['price']), xytext=(0, dy), textcoords='offset points',
                    ha='center', fontsize=7, fontweight='bold', color='#fbbf24',
                )
        except Exception:
            pass

        # Trigger level & entry price guides
        if trigger_level and trigger_level > 0:
            ax_p.axhline(trigger_level, color='#f59e0b', linestyle='--', linewidth=1.2, alpha=0.9, label=f'Trigger ₹{trigger_level:,.2f}')
        entry_col = '#22c55e' if direction == 'long' else '#ef4444'
        ax_p.axhline(entry_price, color=entry_col, linestyle='-', linewidth=1.3, alpha=0.85, label=f'Entry ({direction.upper()}) ₹{entry_price:,.2f}')

        # Mark entry bar & highlight post-entry region on Close charts
        if entry_idx is not None:
            ex = entry_idx - offset
            if 0 <= ex < len(visible):
                ax_p.axvline(ex, color=entry_col, linestyle=':', linewidth=1.6, alpha=0.9)
                ax_p.scatter([ex], [entry_price], color=entry_col, s=68, zorder=6, marker='^' if direction == 'long' else 'v', edgecolor='#ffffff', linewidth=0.8)
                if close_price is not None and ex < len(visible) - 1:
                    shade = '#10b981' if ((close_price >= entry_price) if direction == 'long' else (close_price <= entry_price)) else '#f43f5e'
                    ax_p.axvspan(ex, len(visible) - 1, color=shade, alpha=0.08)
        else:
            # Entry chart: vertical cutoff line at last bar
            ax_p.axvline(len(visible) - 1, color='#38bdf8', linestyle='--', linewidth=1.1, alpha=0.75)

        if close_price is not None:
            ax_p.axhline(close_price, color='#e2e8f0', linestyle='-.', linewidth=1.1, alpha=0.85, label=f'Close ₹{close_price:,.2f}')

        # X-axis timestamps (IST)
        step = max(1, len(visible) // 10)
        ticks = list(range(0, len(visible), step))
        if ticks[-1] != len(visible) - 1:
            ticks.append(len(visible) - 1)
        labels = [visible[i]['dt'].astimezone(IST).strftime('%d-%b %H:%M') for i in ticks]
        ax_v.set_xticks(ticks)
        ax_v.set_xticklabels(labels, rotation=22, ha='right', fontsize=7.5)

        ax_p.set_title(title, color='#f8fafc', fontsize=11.5, fontweight='bold', pad=14)
        ax_p.text(0.01, 1.01, subtitle, transform=ax_p.transAxes, color='#94a3b8', fontsize=8.5, va='bottom')
        if outcome_badge:
            is_pos = '+' in outcome_badge.split('|')[0]
            bg = '#064e3b' if is_pos else '#7f1d1d'
            ec = '#10b981' if is_pos else '#f43f5e'
            ax_p.text(
                0.99, 0.96, outcome_badge, transform=ax_p.transAxes,
                color='#f8fafc', fontsize=9.5, fontweight='bold', ha='right', va='top',
                bbox={'boxstyle': 'round,pad=0.45', 'facecolor': bg, 'edgecolor': ec, 'alpha': 0.92},
            )
        ax_p.legend(loc='upper left', facecolor='#0f172a', edgecolor='#334155', labelcolor='#e2e8f0', fontsize=8)
        ax_v.set_ylabel('Vol', color='#94a3b8', fontsize=8)

        fig.savefig(out_path, dpi=125)
    finally:
        plt.close(fig)
    return out_path


def record_entry(
    *,
    asset_class: str,
    exchange: str,
    asset_key: str,
    symbol: str,
    token: str,
    raw_direction: str,
    entry_price: float,
    closed_5m_bars: list[dict],
    conclusion: str,
    timeframe: str = '5m',
    technical_strength: float = 0.0,
    trigger_level: float | None = None,
    signals: list[str] | None = None,
    entry_dt: datetime | None = None,
    notional_inr: float = NOTIONAL_INR,
    db_path: Path = DEFAULT_DB,
    charts_dir: Path = CHARTS_DIR,
) -> dict | None:
    """Record a ₹1,00,000 paper trade and immediately save its point-in-time ENTRY chart PNG.

    Deduplicates per (asset_class, symbol, session_date, direction) so repeated ticks of the
    same move don't create duplicate ₹1L entries on the same session.
    """
    if entry_price is None or not math.isfinite(entry_price) or entry_price <= 0:
        return None
    if raw_direction in ('breakout_up', 'bullish_drift', 'bullish', 'up', 'long'):
        direction = 'long'
    elif raw_direction in ('breakout_down', 'bearish_drift', 'bearish', 'down', 'short'):
        direction = 'short'
    else:
        return None

    initialize(db_path)
    now_utc = (entry_dt or datetime.now(timezone.utc)).astimezone(timezone.utc)
    entry_ist = now_utc.astimezone(IST)
    session_day = entry_ist.date().isoformat()
    settle_dt = _compute_settle_after(asset_class, entry_ist)

    # Deduplicate same symbol + direction within same trading session (keep first detection!)
    trade_id = hashlib.sha256(f"pj|{asset_class}|{symbol}|{session_day}|{direction}".encode('utf-8')).hexdigest()[:16]
    with _connect(db_path) as conn:
        exists = conn.execute('SELECT trade_id, entry_chart_path FROM paper_trades WHERE trade_id=?', (trade_id,)).fetchone()
        if exists:
            return {'trade_id': trade_id, 'created': False, 'entry_chart_path': exists['entry_chart_path']}

    units = notional_inr / float(entry_price)
    entry_file = f'{session_day}_{asset_class}_{asset_key}_{trade_id}_entry.png'
    entry_path = charts_dir / entry_file

    # Strictly filter bars <= entry_ist (ZERO future leakage in entry screenshot!)
    causal_bars = [b for b in (closed_5m_bars or []) if b['dt'].astimezone(timezone.utc) <= now_utc]
    if causal_bars:
        _render_chart(
            causal_bars,
            out_path=entry_path,
            title=f"ENTRY SNAPSHOT | {symbol} ({timeframe}) | {direction.upper()} @ ₹{entry_price:,.2f} | Capital ₹{notional_inr:,.0f}",
            subtitle=f"{conclusion} · Strength {technical_strength:.2f} · Entry {entry_ist.strftime('%d %b %Y %H:%M IST')} · NO FUTURE CANDLES",
            entry_price=float(entry_price),
            direction=direction,
            trigger_level=trigger_level,
            entry_idx=None,
            close_price=None,
        )
        rel_entry = f'charts/{entry_file}'
    else:
        rel_entry = None

    payload = {
        'signals': list(signals or [])[:6],
        'bars_at_entry': len(causal_bars),
        'paper_research_only': True,
        'disclaimer': 'Simulated ₹1,00,000 paper trade for visual pattern verification; not real trading.',
    }
    with _connect(db_path) as conn:
        conn.execute(
            """INSERT OR IGNORE INTO paper_trades(
                trade_id, asset_class, exchange, asset_key, symbol, token,
                direction, raw_direction, timeframe, conclusion, technical_strength,
                trigger_level, entry_price, notional_inr, units, entry_at,
                session_date, settle_after, entry_chart_path, close_chart_path,
                status, created_at, payload
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL,'open',?,?)""",
            (
                trade_id, asset_class, exchange, asset_key, symbol, str(token),
                direction, raw_direction, timeframe, conclusion, float(technical_strength),
                trigger_level, float(entry_price), float(notional_inr), float(units),
                entry_ist.isoformat(), session_day, settle_dt.isoformat(),
                rel_entry, now_utc.isoformat(), json.dumps(payload),
            ),
        )
    try:
        render_html_gallery(db_path=db_path)
    except Exception:
        pass
    return {'trade_id': trade_id, 'created': True, 'entry_chart_path': rel_entry, 'settle_after': settle_dt.isoformat()}


def _compute_trade_metrics(
    *,
    direction: str,
    entry_price: float,
    close_price: float,
    notional_inr: float,
    post_bars: list[dict],
    cost_pct: float,
) -> dict:
    sign = 1.0 if direction == 'long' else -1.0
    gross_ret = sign * ((close_price - entry_price) / entry_price) * 100.0
    net_ret = gross_ret - cost_pct
    gross_pnl = notional_inr * (gross_ret / 100.0)
    cost_inr = notional_inr * (cost_pct / 100.0)
    net_pnl = notional_inr * (net_ret / 100.0)
    final_val = notional_inr + net_pnl

    if post_bars:
        hi = max(float(b['high']) for b in post_bars)
        lo = min(float(b['low']) for b in post_bars)
        if direction == 'long':
            mfe_pct = max(0.0, (hi - entry_price) / entry_price * 100.0)
            mae_pct = min(0.0, (lo - entry_price) / entry_price * 100.0)
        else:
            mfe_pct = max(0.0, (entry_price - lo) / entry_price * 100.0)
            mae_pct = min(0.0, (entry_price - hi) / entry_price * 100.0)
    else:
        mfe_pct = max(0.0, gross_ret)
        mae_pct = min(0.0, gross_ret)

    return {
        'gross_return_pct': round(gross_ret, 3),
        'gross_pnl_inr': round(gross_pnl, 2),
        'cost_pct': round(cost_pct, 3),
        'cost_inr': round(cost_inr, 2),
        'net_return_pct': round(net_ret, 3),
        'net_pnl_inr': round(net_pnl, 2),
        'final_value_inr': round(final_val, 2),
        'mfe_pct': round(mfe_pct, 3),
        'mfe_inr': round(notional_inr * mfe_pct / 100.0, 2),
        'mae_pct': round(mae_pct, 3),
        'mae_inr': round(notional_inr * mae_pct / 100.0, 2),
    }


def settle_due_trades(
    *,
    now: datetime | None = None,
    api=None,
    max_per_run: int = 12,
    db_path: Path = DEFAULT_DB,
    charts_dir: Path = CHARTS_DIR,
) -> dict:
    """Settle all open ₹1,00,000 paper trades whose 15:30 IST (or MCX close) cutoff has passed and save Close PNGs."""
    initialize(db_path)
    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    now_ist = now_utc.astimezone(IST)

    with _connect(db_path) as conn:
        open_rows = [
            dict(r) for r in conn.execute(
                "SELECT * FROM paper_trades WHERE status='open' ORDER BY settle_after ASC LIMIT ?",
                (max_per_run * 2,),
            ).fetchall()
        ]

    due = []
    for r in open_rows:
        try:
            s_dt = datetime.fromisoformat(r['settle_after']).astimezone(timezone.utc)
            # Wait 2 minutes past 15:30 / close so broker final 5m bar is published
            if now_utc >= s_dt + timedelta(minutes=2):
                due.append((r, s_dt))
        except ValueError:
            continue

    if not due:
        return {'checked_at': now_utc.isoformat(), 'due': 0, 'settled': 0, 'errors': 0}

    if api is None:
        from server.smartapi import SmartAPI, load_env
        load_env(REPO_ROOT / '.env')
        api = SmartAPI()

    settled_n = 0
    errors_n = 0
    for r, settle_utc in due[:max_per_run]:
        try:
            entry_dt = datetime.fromisoformat(r['entry_at']).astimezone(IST)
            settle_ist = settle_utc.astimezone(IST)
            from_dt = entry_dt - timedelta(days=3)
            to_dt = min(now_ist, settle_ist + timedelta(minutes=10))
            rows = []
            for attempt in range(2):
                try:
                    rows = api.candles(r['exchange'], str(r['token']), 'FIVE_MINUTE', from_dt, to_dt) or []
                    time.sleep(0.55)
                    break
                except Exception:
                    if attempt == 0:
                        time.sleep(2.5)
            bars = ct.parse_bars(rows)
            # Keep only bars up to settle_ist (e.g., <= 15:30 IST!)
            bars_cut = [b for b in bars if b['dt'].astimezone(IST) + timedelta(minutes=5) <= settle_ist + timedelta(minutes=1)]
            if not bars_cut:
                # If trade is >4 days old and broker has no bars, mark no_data so it doesn't loop forever
                if (now_utc - settle_utc).days >= 4:
                    with _connect(db_path) as conn:
                        conn.execute("UPDATE paper_trades SET status='no_data', settled_at=? WHERE trade_id=?", (now_utc.isoformat(), r['trade_id']))
                continue

            # Locate entry candle index & post-entry candles up to 15:30/close
            entry_utc = entry_dt.astimezone(timezone.utc)
            entry_idx = 0
            for idx, b in enumerate(bars_cut):
                if b['dt'].astimezone(timezone.utc) <= entry_utc:
                    entry_idx = idx
            post_bars = [b for b in bars_cut[entry_idx + 1:] if b['dt'].astimezone(IST).date() == entry_dt.date()]
            close_bar = post_bars[-1] if post_bars else bars_cut[-1]
            close_price = float(close_bar['close'])
            close_at = (close_bar['dt'].astimezone(IST) + timedelta(minutes=5)).isoformat()

            cost_pct = (
                NSE_EQUITY_ROUNDTRIP_COST_PCT
                if r['asset_class'] == 'equity'
                else float(ct.MCX_ROUNDTRIP_COST_PCT.get(r['asset_key'], 0.06))
            )
            metrics = _compute_trade_metrics(
                direction=r['direction'],
                entry_price=float(r['entry_price']),
                close_price=close_price,
                notional_inr=float(r['notional_inr']),
                post_bars=post_bars,
                cost_pct=cost_pct,
            )

            close_file = f"{r['session_date']}_{r['asset_class']}_{r['asset_key']}_{r['trade_id']}_close.png"
            close_path = charts_dir / close_file
            badge = (
                f"Net {metrics['net_pnl_inr']:+,.0f} INR ({metrics['net_return_pct']:+.2f}%) | "
                f"₹{r['notional_inr']:,.0f} → ₹{metrics['final_value_inr']:,.0f}\n"
                f"MFE +{metrics['mfe_pct']:.2f}% (₹{metrics['mfe_inr']:+,.0f}) · MAE {metrics['mae_pct']:.2f}% (₹{metrics['mae_inr']:+,.0f})"
            )
            _render_chart(
                bars_cut,
                out_path=close_path,
                title=f"OUTCOME @ {settle_ist.strftime('%H:%M IST')} | {r['symbol']} | {r['direction'].upper()} ₹{r['entry_price']:,.2f} → ₹{close_price:,.2f}",
                subtitle=f"Entry {entry_dt.strftime('%d %b %H:%M IST')} · Settled {settle_ist.strftime('%d %b %H:%M IST')} · Est cost {cost_pct:.2f}% (₹{metrics['cost_inr']:,.0f})",
                entry_price=float(r['entry_price']),
                direction=r['direction'],
                trigger_level=r['trigger_level'],
                entry_idx=entry_idx,
                close_price=close_price,
                outcome_badge=badge,
            )

            with _connect(db_path) as conn:
                conn.execute(
                    """UPDATE paper_trades SET
                        status='settled', close_chart_path=?, close_price=?, close_at=?,
                        gross_return_pct=?, gross_pnl_inr=?, cost_pct=?, cost_inr=?,
                        net_return_pct=?, net_pnl_inr=?, final_value_inr=?,
                        mfe_pct=?, mfe_inr=?, mae_pct=?, mae_inr=?, settled_at=?
                       WHERE trade_id=?""",
                    (
                        f'charts/{close_file}', close_price, close_at,
                        metrics['gross_return_pct'], metrics['gross_pnl_inr'], metrics['cost_pct'], metrics['cost_inr'],
                        metrics['net_return_pct'], metrics['net_pnl_inr'], metrics['final_value_inr'],
                        metrics['mfe_pct'], metrics['mfe_inr'], metrics['mae_pct'], metrics['mae_inr'],
                        now_utc.isoformat(), r['trade_id'],
                    ),
                )
            settled_n += 1
        except Exception:
            errors_n += 1

    if settled_n:
        try:
            render_html_gallery(db_path=db_path)
        except Exception:
            pass
    return {'checked_at': now_utc.isoformat(), 'due': len(due), 'settled': settled_n, 'errors': errors_n}


def summary(db_path: Path = DEFAULT_DB, *, limit: int = 80) -> dict:
    """Return aggregate ₹1,00,000 paper-trade statistics and recent trades (with chart paths)."""
    initialize(db_path)
    with _connect(db_path) as conn:
        rows = [dict(r) for r in conn.execute(
            'SELECT * FROM paper_trades ORDER BY entry_at DESC LIMIT ?', (limit,)
        ).fetchall()]
        agg = conn.execute(
            """SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN status='open' THEN 1 ELSE 0 END) AS open_cnt,
                SUM(CASE WHEN status='settled' THEN 1 ELSE 0 END) AS settled_cnt,
                SUM(CASE WHEN status='settled' AND net_pnl_inr > 0 THEN 1 ELSE 0 END) AS wins,
                COALESCE(SUM(CASE WHEN status='settled' THEN gross_pnl_inr ELSE 0 END), 0) AS total_gross_pnl,
                COALESCE(SUM(CASE WHEN status='settled' THEN net_pnl_inr ELSE 0 END), 0) AS total_net_pnl,
                AVG(CASE WHEN status='settled' THEN net_return_pct END) AS avg_net_ret
               FROM paper_trades"""
        ).fetchone()
        by_class = {}
        for row in conn.execute(
            """SELECT asset_class, COUNT(*) AS total,
                SUM(CASE WHEN status='settled' THEN 1 ELSE 0 END) AS settled,
                SUM(CASE WHEN status='settled' AND net_pnl_inr > 0 THEN 1 ELSE 0 END) AS wins,
                COALESCE(SUM(CASE WHEN status='settled' THEN net_pnl_inr ELSE 0 END), 0) AS net_pnl_inr
               FROM paper_trades GROUP BY asset_class"""
        ).fetchall():
            sc = int(row['settled'] or 0)
            by_class[row['asset_class']] = {
                'total': int(row['total'] or 0),
                'settled': sc,
                'wins': int(row['wins'] or 0),
                'win_rate_pct': round(100.0 * (row['wins'] or 0) / sc, 1) if sc else None,
                'net_pnl_inr': round(float(row['net_pnl_inr'] or 0.0), 2),
            }

    settled_cnt = int(agg['settled_cnt'] or 0)
    return {
        'notional_per_trade_inr': NOTIONAL_INR,
        'paper_research_only': True,
        'total_trades': int(agg['total'] or 0),
        'open_trades': int(agg['open_cnt'] or 0),
        'settled_trades': settled_cnt,
        'wins': int(agg['wins'] or 0),
        'win_rate_pct': round(100.0 * (agg['wins'] or 0) / settled_cnt, 1) if settled_cnt else None,
        'total_gross_pnl_inr': round(float(agg['total_gross_pnl'] or 0.0), 2),
        'total_net_pnl_inr': round(float(agg['total_net_pnl'] or 0.0), 2),
        'avg_net_return_pct': round(float(agg['avg_net_ret']), 3) if agg['avg_net_ret'] is not None else None,
        'by_asset_class': by_class,
        'gallery_html': str(JOURNAL_DIR / 'index.html'),
        'trades': rows,
    }


def render_html_gallery(db_path: Path = DEFAULT_DB) -> Path:
    """Write a standalone side-by-side HTML visual journal (Entry Chart vs 15:30/Close Chart)."""
    data = summary(db_path, limit=120)
    cards = []
    for t in data['trades']:
        pnl_cls = 'pos' if (t.get('net_pnl_inr') or 0) > 0 else ('neg' if (t.get('net_pnl_inr') or 0) < 0 else 'open')
        pnl_str = (
            f"₹{t['net_pnl_inr']:+,.0f} ({t['net_return_pct']:+.2f}%) · Final ₹{t['final_value_inr']:,.0f}"
            if t['status'] == 'settled' else f"OPEN · Settles {t['settle_after'][:16].replace('T', ' ')} IST"
        )
        e_img = f'<img src="{html.escape(t["entry_chart_path"])}" alt="Entry chart">' if t.get('entry_chart_path') else '<div class="empty">No entry chart</div>'
        c_img = f'<img src="{html.escape(t["close_chart_path"])}" alt="Close chart">' if t.get('close_chart_path') else '<div class="empty">Awaiting 15:30 IST / closeout screenshot…</div>'
        cards.append(f"""
        <article class="card">
          <header>
            <div>
              <span class="tag">{html.escape(t['asset_class'].upper())}</span>
              <strong>{html.escape(t['symbol'])}</strong>
              <span class="dir {t['direction']}">{t['direction'].upper()}</span>
              <span class="muted">Entry ₹{t['entry_price']:,.2f} · {html.escape(t['entry_at'][:16].replace('T', ' '))} IST</span>
            </div>
            <div class="pnl {pnl_cls}">{html.escape(pnl_str)}</div>
          </header>
          <p class="sub">{html.escape(t['conclusion'])} · Strength {t['technical_strength']:.2f} · Notional ₹{t['notional_inr']:,.0f}</p>
          <div class="grid">
            <figure><figcaption>Entry Point-in-Time Snapshot (No Future Candles)</figcaption>{e_img}</figure>
            <figure><figcaption>Close / 15:30 IST Outcome Snapshot</figcaption>{c_img}</figure>
          </div>
        </article>""")

    doc = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>DriftWatch 2.0 · ₹1,00,000 Paper-Trade Visual Journal</title>
<style>
  body{{font-family:system-ui,-apple-system,sans-serif;background:#070d19;color:#e2e8f0;margin:0;padding:24px}}
  h1{{margin:0 0 6px;font-size:22px}} .muted{{color:#94a3b8;font-size:13px}}
  .kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:18px 0 24px}}
  .kpi{{background:#0f172a;border:1px solid #1e293b;border-radius:12px;padding:14px}}
  .kpi b{{display:block;font-size:22px;margin-top:4px}}
  .card{{background:#0f172a;border:1px solid #1e293b;border-radius:14px;padding:16px;margin-bottom:18px}}
  .card header{{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px}}
  .tag{{background:#1e293b;color:#38bdf8;padding:3px 8px;border-radius:6px;font-size:11px;font-weight:700;margin-right:6px}}
  .dir{{padding:2px 8px;border-radius:6px;font-size:11px;font-weight:700;margin:0 6px}}
  .dir.long{{background:#064e3b;color:#34d399}} .dir.short{{background:#7f1d1d;color:#fda4af}}
  .pnl{{font-weight:700;font-size:14px;padding:5px 10px;border-radius:8px}}
  .pnl.pos{{background:#064e3b;color:#34d399}} .pnl.neg{{background:#7f1d1d;color:#fda4af}} .pnl.open{{background:#1e293b;color:#fbbf24}}
  .sub{{color:#cbd5e1;font-size:13px;margin:8px 0 12px}}
  .grid{{display:grid;grid-template-columns:1fr 1fr;gap:12px}} @media(max-width:960px){{.grid{{grid-template-columns:1fr}}}}
  figure{{margin:0;background:#0b1120;border:1px solid #1e293b;border-radius:10px;padding:8px}}
  figcaption{{font-size:12px;color:#94a3b8;margin-bottom:6px}}
  img{{width:100%;height:auto;border-radius:6px;display:block}}
  .empty{{padding:48px 16px;text-align:center;color:#64748b;font-size:13px}}
</style></head><body>
<h1>DriftWatch 2.0 · ₹1,00,000 Paper-Trade Visual Journal</h1>
<div class="muted">Simulated ₹1,00,000 entry on every DriftWatch 2.0 stock &amp; commodity conclusion · Point-in-time Entry screenshot vs. 15:30 IST / Close outcome screenshot · Paper research only.</div>
<div class="kpis">
  <div class="kpi"><span class="muted">Total Paper Trades</span><b>{data['total_trades']}</b></div>
  <div class="kpi"><span class="muted">Open / Settled</span><b>{data['open_trades']} / {data['settled_trades']}</b></div>
  <div class="kpi"><span class="muted">Win Rate (Net)</span><b>{f"{data['win_rate_pct']}%" if data['win_rate_pct'] is not None else '—'}</b></div>
  <div class="kpi"><span class="muted">Cumulative Net PnL (₹1L/trade)</span><b>₹{data['total_net_pnl_inr']:+,.0f}</b></div>
</div>
{''.join(cards) if cards else '<div class="empty">No DriftWatch 2.0 paper trades recorded yet; trades will appear automatically as signals trigger.</div>'}
</body></html>"""
    out = JOURNAL_DIR / 'index.html'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(doc, encoding='utf-8')
    return out
