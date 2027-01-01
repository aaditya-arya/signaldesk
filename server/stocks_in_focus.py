"""Stocks in Focus (Daily + Weekly) registry and intraday price/volume watch engine.

Automatically tracks equities with recent material news disclosures:
- Section 1 (Stocks in Focus): Ready before market open for the target trading session
  (pre-market news -> today's session; intraday / post-close / weekend news -> active
  immediately and stays in Focus through the next NSE trading session).
- Section 2 (Stocks in Focus — Weekly): Once a stock's initial focus session passes,
  it rolls automatically into Weekly Focus for 5 NSE trading sessions so follow-through
  moves on subsequent days are not missed.
- Intraday Watch Engine: Monitors all stocks in both sections during NSE trading hours
  (09:16–15:29 IST). Retains price and comparable closed-bar volume evidence for
  dashboard review and silent research. Milestones never authorize delivery.
"""
from __future__ import annotations

import html
import json
import math
import re
import sqlite3
import statistics
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import business_intelligence as bi
from . import market_schedule, news_importance as importance, research_store as store
from .public_research import utc
from .telegram_formatter import short_company_name

IST = ZoneInfo('Asia/Kolkata')
ROOT = bi.ROOT
DEFAULT_MARKET_DB = ROOT / 'runtime/market.sqlite3'

# Progressive intraday % move milestones from session opening price.
ALIGNED_MILESTONES = (1.0, 2.0, 3.0, 5.0, 8.0, 12.0)
OPPOSITE_MILESTONES = (2.0, 3.0, 5.0, 8.0, 12.0)
VOLUME_SURGE_RATIO = 2.0
STANDALONE_VOLUME_SURGE_RATIO = 2.5
MIN_SURGE_SHARES = 5000
MIN_BASELINE_VOLUME = 1000
WEEKLY_TRADING_SESSIONS = 5

EXCLUDED_EVENT_TYPES = {
    'focus_stock_move',
    'market_reaction',
    'technical_setup',
    'unusual_market_movement',
    'volume_shock',
    'synthetic_test',
    'ongoing_moratorium_default',
    'proposed_promoter_sale_mps',
    'tribunal_litigation_update',
    'insolvency_or_debt_event',
    'review',
}


def initialize(db: sqlite3.Connection) -> None:
    """Create additive Stocks in Focus tables if they do not exist."""
    db.executescript('''
    CREATE TABLE IF NOT EXISTS focus_stocks(
        company_key TEXT PRIMARY KEY,
        ticker TEXT,
        company_name TEXT,
        exchange TEXT,
        instrument_token TEXT,
        catalyst_event_id TEXT,
        catalyst_headline TEXT,
        catalyst_category TEXT,
        catalyst_direction TEXT,
        catalyst_published_at TEXT,
        added_at TEXT,
        focus_session TEXT,
        weekly_until TEXT,
        source_url TEXT,
        payload TEXT NOT NULL DEFAULT '{}'
    );
    CREATE INDEX IF NOT EXISTS focus_stocks_session ON focus_stocks(focus_session, weekly_until);
    CREATE TABLE IF NOT EXISTS focus_alerts_log(
        company_key TEXT NOT NULL,
        session_date TEXT NOT NULL,
        direction TEXT NOT NULL,
        milestone_key TEXT NOT NULL,
        sent_at TEXT NOT NULL,
        alert_id TEXT,
        payload TEXT NOT NULL DEFAULT '{}',
        PRIMARY KEY(company_key, session_date, direction, milestone_key)
    );
    CREATE INDEX IF NOT EXISTS focus_alerts_session ON focus_alerts_log(session_date, company_key);
    ''')


def next_nse_trading_day(day: date) -> date:
    """Return the first NSE trading day strictly after ``day``."""
    cur = day + timedelta(days=1)
    for _ in range(30):
        if market_schedule.is_nse_trading_day(cur):
            return cur
        cur += timedelta(days=1)
    return day + timedelta(days=1)


def add_nse_trading_days(day: date, sessions: int) -> date:
    """Advance ``day`` by ``sessions`` NSE trading sessions."""
    cur = day
    for _ in range(max(0, sessions)):
        cur = next_nse_trading_day(cur)
    return cur


def count_trading_days_between(start_day: date, end_day: date) -> int:
    """Count NSE trading sessions strictly after ``start_day`` up to and including ``end_day``."""
    if end_day <= start_day:
        return 0
    count = 0
    cur = start_day + timedelta(days=1)
    while cur <= end_day and count < 60:
        if market_schedule.is_nse_trading_day(cur):
            count += 1
        cur += timedelta(days=1)
    return count


def active_focus_session(now: datetime | None = None) -> date:
    """Return the trading session currently in focus (today if < 15:30 IST on a trading day, else next trading day)."""
    local = (now or datetime.now(timezone.utc)).astimezone(IST)
    today = local.date()
    if market_schedule.is_nse_trading_day(today) and (local.hour, local.minute) < (15, 30):
        return today
    return next_nse_trading_day(today)


def compute_focus_session(published_at: str | datetime | None, now: datetime | None = None) -> date:
    """Determine the target primary Focus session for a disclosure timestamp.

    - Pre-market (< 09:15 IST) on an NSE trading day -> that same trading day (ready before open).
    - Intraday (>= 09:15 IST), post-market (>= 15:30 IST), weekend, or holiday -> next NSE trading day
      (appears immediately in Section 1 today and stays in Focus through the next session).
    """
    if isinstance(published_at, datetime):
        dt = published_at.astimezone(IST)
    elif isinstance(published_at, str) and published_at.strip():
        try:
            dt = utc(published_at).astimezone(IST)
        except ValueError:
            dt = (now or datetime.now(timezone.utc)).astimezone(IST)
    else:
        dt = (now or datetime.now(timezone.utc)).astimezone(IST)
    pub_day = dt.date()
    if market_schedule.is_nse_trading_day(pub_day) and (dt.hour, dt.minute) < (9, 15):
        return pub_day
    return next_nse_trading_day(pub_day)


def is_nse_live_market(now: datetime | None = None) -> bool:
    """True during regular NSE live trading hours (09:16–15:29 IST) on an NSE trading day."""
    local = (now or datetime.now(timezone.utc)).astimezone(IST)
    if not market_schedule.is_nse_trading_day(local.date()):
        return False
    return (9, 16) <= (local.hour, local.minute) <= (15, 29)


def _fmt_ist_time(now: datetime | None = None) -> str:
    local = (now or datetime.now(timezone.utc)).astimezone(IST)
    hour = local.hour % 12 or 12
    ampm = 'AM' if local.hour < 12 else 'PM'
    return f'{hour}:{local.minute:02d} {ampm} IST'


def _fmt_inr_compact(value_inr: float | int | None) -> str:
    if not value_inr or not isinstance(value_inr, (int, float)) or value_inr <= 0:
        return ''
    if value_inr >= 1e7:
        return f'₹{value_inr / 1e7:.1f} Cr'
    if value_inr >= 1e5:
        return f'₹{value_inr / 1e5:.1f} L'
    return f'₹{value_inr:,.0f}'


def _clean_text(text: str | None, limit: int = 72) -> str:
    cleaned = ' '.join((text or '').split()).strip(' -·|:;,')
    if len(cleaned) <= limit:
        return cleaned
    trimmed = cleaned[:limit - 1].rsplit(' ', 1)[0].rstrip(' ,.;:-')
    return (trimmed or cleaned[:limit - 1]) + '…'


def build_catalyst_headline(event: dict, fact: dict | None = None, assessment: dict | None = None) -> str:
    """Produce a concise, human-readable catalyst label for Focus cards and Telegram one-liners."""
    fact = fact or event.get('fast_fact') or {}
    assessment = assessment or event.get('importance') or {}
    if fact.get('version') and fact.get('summary'):
        return fact['summary']
    if assessment.get('filing'):
        return assessment['filing']['summary'] or 'Filing requires review'
    etype = (assessment.get('event_type') or '').strip().lower()
    cat = (fact.get('category') or '').strip()

    order_cr = fact.get('order_value_cr')
    if etype in ('order_win', 'contract_development') or 'order' in cat.lower():
        if isinstance(order_cr, (int, float)) and order_cr > 0:
            val_str = f'₹{order_cr:,.0f} Cr' if order_cr >= 10 else f'₹{order_cr:.1f} Cr'
            cp = (fact.get('counterparty') or '').strip()
            if cp and len(cp) <= 28:
                return _clean_text(f'{val_str} {cp} Order Win', 72)
            return f'{val_str} Order Win'
        return 'Order / Contract Win'

    if etype == 'order_cancellation' or 'cancel' in cat.lower():
        if isinstance(order_cr, (int, float)) and order_cr > 0:
            return f'₹{order_cr:,.0f} Cr Order Cancellation'
        return 'Order Cancellation'

    if etype == 'insider_transaction' or 'insider' in cat.lower():
        action = (fact.get('transaction_type') or 'acquisition').lower()
        verb = 'Insider Sale' if any(w in action for w in ('sale', 'sell', 'dispos')) else 'Insider Buy'
        parts = [verb]
        shares = fact.get('shares')
        val_inr = fact.get('transaction_value_inr')
        if isinstance(shares, (int, float)) and shares > 0:
            parts.append(f'{int(shares):,} shares')
        val_s = _fmt_inr_compact(val_inr)
        if val_s:
            parts.append(f'({val_s})')
        return _clean_text(' · '.join(parts[:2]) + (f' {parts[2]}' if len(parts) > 2 else ''), 72)

    if etype == 'sast_shareholding' or 'sast' in cat.lower():
        action = (fact.get('transaction_type') or 'acquisition').lower()
        verb = 'SAST Disposal' if any(w in action for w in ('sale', 'sell', 'dispos')) else 'SAST Acquisition'
        pct = fact.get('acquired_pct')
        if isinstance(pct, (int, float)) and pct > 0:
            return f'{verb} · {pct:.2f}% stake'
        return verb

    if etype == 'institutional_research':
        inst = (fact.get('institution') or '').strip()
        target = fact.get('target_price')
        if inst and target:
            return _clean_text(f'{inst} Target ₹{target:,.0f}', 72)
        return _clean_text(fact.get('headline') or event.get('title') or 'Brokerage Recommendation', 72)

    labels = {
        'acquisition_disclosure': 'Acquisition / M&A',
        'group_acquisition_update': 'Acquisition Update',
        'capacity_expansion': 'Capacity Expansion / Plant',
        'commercial_production': 'Commercial Production',
        'earnings_update': 'Financial Results',
        'financial_results': 'Financial Results',
        'operational_restriction': 'Regulatory Action',
        'monetary_penalty': 'Regulatory Penalty',
        'insolvency_or_debt_event': 'Debt / Insolvency Update',
        'business_closure_restructuring': 'Restructuring Update',
        'promoter_pledge': 'Promoter Pledge Update',
    }
    if etype in labels:
        return labels[etype]

    raw_title = (fact.get('headline') or fact.get('category') or event.get('title') or '').strip()
    # Strip boilerplate prefix like "Company Name - " or "Announcement under Regulation 30 (LODR)-"
    raw_title = re.sub(r'^Announcement under Regulation\s*30\s*\(LODR\)\s*[-–:]\s*', '', raw_title, flags=re.I)
    return _clean_text(raw_title or 'Material Corporate Disclosure', 72)


def resolve_instrument(
    company_key: str | None,
    ticker: str | None,
    *,
    market_path: Path | None = None,
) -> tuple[str | None, str | None, str | None, str | None]:
    """Resolve (exchange, instrument_token, ticker, company_name) from market.sqlite3 securities directory.

    Prefers NSE token when available, falling back to BSE token.
    """
    mpath = Path(market_path or DEFAULT_MARKET_DB)
    if not mpath.exists():
        return None, None, ticker, None
    try:
        with store.connect(mpath, readonly=True) as db:
            rows = []
            if company_key and re.fullmatch(r'IN[A-Z0-9]{10}', company_key.upper()):
                rows = db.execute(
                    """SELECT exchange, token, ticker, name FROM securities
                       WHERE isin=? AND status='current' AND token IS NOT NULL AND token<>''
                       ORDER BY CASE exchange WHEN 'NSE' THEN 0 WHEN 'BSE' THEN 1 ELSE 2 END,
                                CASE series WHEN 'EQ' THEN 0 WHEN 'BE' THEN 1 ELSE 2 END
                       LIMIT 4""",
                    (company_key.upper(),),
                ).fetchall()
            if not rows and ticker:
                clean_t = ticker.strip().upper()
                rows = db.execute(
                    """SELECT exchange, token, ticker, name FROM securities
                       WHERE upper(ticker)=? AND status='current' AND token IS NOT NULL AND token<>''
                       ORDER BY CASE exchange WHEN 'NSE' THEN 0 WHEN 'BSE' THEN 1 ELSE 2 END,
                                CASE series WHEN 'EQ' THEN 0 WHEN 'BE' THEN 1 ELSE 2 END
                       LIMIT 4""",
                    (clean_t,),
                ).fetchall()
            if rows:
                r = rows[0]
                return r['exchange'], str(r['token']), r['ticker'] or ticker, r['name']
    except sqlite3.Error:
        pass
    return None, None, ticker, None


def _is_eligible_focus_alert(
    event_id: str,
    importance_decision: dict | None,
    *,
    commodity_notice: dict | None = None,
    capacity_notice: dict | None = None,
    monitoring_notice: dict | None = None,
    focus_notice: dict | None = None,
    text: str = '',
) -> bool:
    if commodity_notice or capacity_notice or focus_notice:
        return False
    if (monitoring_notice or {}).get('kind') in ('reminder', 'commodity_reminder'):
        return False
    if str(event_id or '').startswith(('synthetic', 'focus:', 'commodity:')):
        return False
    if 'SYSTEM TEST' in (text or '').upper():
        return False
    gate = importance_decision or {}
    etype = (gate.get('event_type') or '').strip().lower()
    if etype in EXCLUDED_EVENT_TYPES:
        return False
    if gate.get('decision') and gate.get('decision') != 'deliver':
        return False
    return True


def register_from_alert(
    db: sqlite3.Connection,
    event: dict,
    importance_decision: dict | None = None,
    fact: dict | None = None,
    *,
    source_url: str | None = None,
    text: str = '',
    commodity_notice: dict | None = None,
    capacity_notice: dict | None = None,
    monitoring_notice: dict | None = None,
    focus_notice: dict | None = None,
    market_path: Path | None = None,
    now: datetime | None = None,
) -> dict | None:
    """Register or update a stock in ``focus_stocks`` from a qualifying material equity alert."""
    event = event or {}
    event_id = str(event.get('id') or '')
    if not _is_eligible_focus_alert(
        event_id,
        importance_decision,
        commodity_notice=commodity_notice,
        capacity_notice=capacity_notice,
        monitoring_notice=monitoring_notice,
        focus_notice=focus_notice,
        text=text,
    ):
        return None

    gate = importance_decision or event.get('importance') or {}
    fact = fact or event.get('fast_fact') or {}
    sec = event.get('security_identity') or {}
    issuer = gate.get('issuer') or {}

    company_key = (
        issuer.get('company_key')
        or sec.get('company_key')
        or sec.get('isin')
        or issuer.get('isin')
    )
    ticker = (issuer.get('ticker') or sec.get('ticker') or '').strip().upper() or None
    raw_name = (issuer.get('name') or sec.get('name') or event.get('company') or '').strip()
    if not company_key and ticker:
        company_key = f'ticker:{ticker}'
    if not company_key:
        return None

    exchange = sec.get('exchange') or issuer.get('exchange')
    token = sec.get('token') or sec.get('instrument_token') or issuer.get('token')
    resolved_exch, resolved_tok, resolved_ticker, resolved_name = resolve_instrument(
        company_key, ticker, market_path=market_path
    )
    if resolved_tok:
        exchange = resolved_exch
        token = resolved_tok
    if resolved_ticker and not ticker:
        ticker = resolved_ticker
    company_name = short_company_name(resolved_name or raw_name or ticker or company_key, ticker)

    published_at = event.get('earliest_published_at') or event.get('published_at') or store.stamp()
    now_dt = now or datetime.now(timezone.utc)
    focus_day = compute_focus_session(published_at, now=now_dt)
    weekly_end = add_nse_trading_days(focus_day, WEEKLY_TRADING_SESSIONS)
    headline = build_catalyst_headline(event, fact, gate)
    category = (gate.get('event_type') or fact.get('category') or 'material_disclosure').strip()
    direction = (gate.get('direction') or 'potentially_positive').strip()
    url = source_url or event.get('url') or ''

    initialize(db)
    existing = db.execute('SELECT * FROM focus_stocks WHERE company_key=?', (company_key,)).fetchone()
    payload: dict = {}
    if existing:
        try:
            payload = json.loads(existing['payload'] or '{}')
        except ValueError:
            payload = {}
        # Never shrink focus window or overwrite with an older event.
        prev_focus = existing['focus_session'] or ''
        prev_weekly = existing['weekly_until'] or ''
        prev_pub = existing['catalyst_published_at'] or ''
        focus_iso = max(prev_focus, focus_day.isoformat())
        weekly_iso = max(prev_weekly, weekly_end.isoformat())
        keep_old_catalyst = bool(prev_pub and published_at < prev_pub)
        if keep_old_catalyst:
            headline = existing['catalyst_headline'] or headline
            category = existing['catalyst_category'] or category
            direction = existing['catalyst_direction'] or direction
            published_at = existing['catalyst_published_at'] or published_at
            event_id = existing['catalyst_event_id'] or event_id
            url = existing['source_url'] or url
        if not token and existing['instrument_token']:
            token = existing['instrument_token']
            exchange = existing['exchange'] or exchange
    else:
        focus_iso = focus_day.isoformat()
        weekly_iso = weekly_end.isoformat()

    history = list(payload.get('catalysts') or [])
    if event_id and not any(c.get('event_id') == event_id for c in history):
        history.insert(0, {
            'event_id': event_id,
            'headline': headline,
            'category': category,
            'direction': direction,
            'published_at': published_at,
            'source_url': url,
        })
        payload['catalysts'] = history[:5]

    added_at = now_dt.isoformat()
    db.execute(
        '''INSERT INTO focus_stocks(
               company_key, ticker, company_name, exchange, instrument_token,
               catalyst_event_id, catalyst_headline, catalyst_category, catalyst_direction,
               catalyst_published_at, added_at, focus_session, weekly_until, source_url, payload
           ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(company_key) DO UPDATE SET
               ticker=COALESCE(excluded.ticker, focus_stocks.ticker),
               company_name=COALESCE(excluded.company_name, focus_stocks.company_name),
               exchange=COALESCE(excluded.exchange, focus_stocks.exchange),
               instrument_token=COALESCE(excluded.instrument_token, focus_stocks.instrument_token),
               catalyst_event_id=excluded.catalyst_event_id,
               catalyst_headline=excluded.catalyst_headline,
               catalyst_category=excluded.catalyst_category,
               catalyst_direction=excluded.catalyst_direction,
               catalyst_published_at=excluded.catalyst_published_at,
               added_at=excluded.added_at,
               focus_session=excluded.focus_session,
               weekly_until=excluded.weekly_until,
               source_url=excluded.source_url,
               payload=excluded.payload''',
        (
            company_key, ticker, company_name, exchange, token,
            event_id, headline, category, direction,
            published_at, added_at, focus_iso, weekly_iso, url,
            store.encode(payload),
        ),
    )
    return {
        'company_key': company_key,
        'ticker': ticker,
        'company_name': company_name,
        'focus_session': focus_iso,
        'weekly_until': weekly_iso,
        'catalyst_headline': headline,
    }


def sync_from_recent_alerts(
    live_path: Path | str,
    *,
    market_path: Path | None = None,
    days: int = 8,
    now: datetime | None = None,
) -> dict:
    """Idempotently populate focus_stocks from recent sent/pending equity alerts (never sends Telegram)."""
    now_dt = now or datetime.now(timezone.utc)
    cutoff = (now_dt - timedelta(days=days)).isoformat()
    added = 0
    scanned = 0
    with store.connect(live_path) as db:
        initialize(db)
        rows = db.execute(
            """SELECT a.event_id, a.payload AS alert_payload, n.payload AS news_payload
               FROM live_alerts a
               JOIN live_news n ON n.id = a.event_id
               WHERE a.level IN (1, 2)
                 AND a.state IN ('sent', 'pending')
                 AND a.created_at >= ?
               ORDER BY a.created_at ASC""",
            (cutoff,),
        ).fetchall()
        for row in rows:
            scanned += 1
            try:
                apay = json.loads(row['alert_payload'] or '{}')
                event = json.loads(row['news_payload'] or '{}')
            except ValueError:
                continue
            res = register_from_alert(
                db,
                event,
                importance_decision=apay.get('importance') or event.get('importance'),
                fact=event.get('fast_fact'),
                source_url=apay.get('source') or event.get('url'),
                text=apay.get('text') or '',
                commodity_notice=apay.get('commodity_notice'),
                capacity_notice=apay.get('capacity_notice'),
                monitoring_notice=apay.get('monitoring_notice'),
                focus_notice=apay.get('focus_notice'),
                market_path=market_path,
                now=now_dt,
            )
            if res:
                added += 1
    return {'scanned': scanned, 'registered': added}


def _row_to_item(row: sqlite3.Row, bucket: str, active_day: date, fired_map: dict[str, list[dict]]) -> dict:
    try:
        payload = json.loads(row['payload'] or '{}')
    except ValueError:
        payload = {}
    quote = payload.get('quote') or None
    weekly_end = date.fromisoformat(row['weekly_until']) if row['weekly_until'] else active_day
    days_left = max(0, count_trading_days_between(active_day, weekly_end)) + (1 if active_day <= weekly_end else 0)
    return {
        'company_key': row['company_key'],
        'ticker': row['ticker'] or '',
        'company_name': row['company_name'] or row['ticker'] or row['company_key'],
        'exchange': row['exchange'] or 'NSE',
        'instrument_token': row['instrument_token'],
        'catalyst_event_id': row['catalyst_event_id'],
        'catalyst_headline': row['catalyst_headline'] or '',
        'catalyst_category': row['catalyst_category'] or '',
        'catalyst_direction': row['catalyst_direction'] or 'uncertain',
        'catalyst_published_at': row['catalyst_published_at'],
        'added_at': row['added_at'],
        'focus_session': row['focus_session'],
        'weekly_until': row['weekly_until'],
        'source_url': row['source_url'] or '',
        'bucket': bucket,
        'weekly_sessions_remaining': days_left if bucket == 'weekly' else WEEKLY_TRADING_SESSIONS,
        'quote': quote,
        'catalysts': payload.get('catalysts') or [],
        'triggered_today': fired_map.get(row['company_key'], []),
    }


def list_focus_stocks(live_path: Path | str, *, now: datetime | None = None) -> dict:
    """Return Section 1 (Stocks in Focus) and Section 2 (Stocks in Focus — Weekly) for UI & watch engine."""
    now_dt = now or datetime.now(timezone.utc)
    active_day = active_focus_session(now_dt)
    active_iso = active_day.isoformat()
    today_ist_iso = now_dt.astimezone(IST).date().isoformat()
    market_open = is_nse_live_market(now_dt)

    focus_items: list[dict] = []
    weekly_items: list[dict] = []
    watch_status: dict = {}

    with store.connect(live_path, readonly=True) as db:
        has_table = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='focus_stocks'"
        ).fetchone()
        if has_table:
            fired_map: dict[str, list[dict]] = {}
            log_rows = db.execute(
                """SELECT company_key, direction, milestone_key, sent_at, payload
                   FROM focus_alerts_log
                   WHERE session_date=?
                   ORDER BY sent_at DESC""",
                (today_ist_iso,),
            ).fetchall()
            for lr in log_rows:
                try:
                    lp = json.loads(lr['payload'] or '{}')
                except ValueError:
                    lp = {}
                fired_map.setdefault(lr['company_key'], []).append({
                    'direction': lr['direction'],
                    'milestone': lr['milestone_key'],
                    'sent_at': lr['sent_at'],
                    'change_from_open_pct': lp.get('change_from_open_pct'),
                    'volume_surge': bool(lp.get('volume_surge')),
                    'volume_ratio': lp.get('volume_ratio'),
                })

            rows = db.execute(
                """SELECT * FROM focus_stocks
                   WHERE weekly_until >= ?
                   ORDER BY focus_session DESC, catalyst_published_at DESC""",
                (active_iso,),
            ).fetchall()
            # A read never rewrites historical snapshots. Project each current label from
            # the same assessment as delivery, including reviews of weekly catalysts.
            versions = {r[0]:json.loads(r[1]) for r in db.execute(
                "SELECT id,json_extract(payload,'$.importance') FROM live_news "
                "WHERE id IN (SELECT catalyst_event_id FROM focus_stocks WHERE weekly_until>=?) "
                "AND json_type(payload,'$.importance')='object'", (active_iso,))}
            for r in rows:
                gate = versions.get(r['catalyst_event_id']) or {}
                if gate and gate.get('version') != importance.VERSION:
                    r = dict(r, catalyst_headline='Filing requires revalidation',
                             catalyst_category='review', catalyst_direction='uncertain')
                elif gate.get('filing'):
                    r = dict(r, catalyst_headline=gate['filing']['summary'] or gate['reason'],
                             catalyst_category=gate['event_type'], catalyst_direction='uncertain')
                if (r['focus_session'] or '') >= active_iso:
                    focus_items.append(_row_to_item(r, 'focus', active_day, fired_map))
                else:
                    weekly_items.append(_row_to_item(r, 'weekly', active_day, fired_map))

        st_row = db.execute("SELECT payload FROM live_state WHERE key='focus_watch'").fetchone()
        if st_row:
            try:
                watch_status = json.loads(st_row[0] or '{}')
            except ValueError:
                watch_status = {}

    return {
        'as_of': now_dt.isoformat(),
        'active_session': active_iso,
        'market_open': market_open,
        'counts': {
            'focus': len(focus_items),
            'weekly': len(weekly_items),
            'total': len(focus_items) + len(weekly_items),
        },
        'focus': focus_items,
        'weekly': weekly_items,
        'watch_status': watch_status,
    }


def evaluate_move(stock: dict, quote: dict, fired_milestones: set[tuple[str, str]]) -> dict | None:
    """Evaluate whether a focus stock's intraday move from open warrants a Telegram one-liner.

    Rules:
    - Works in either direction (up or down from session opening price).
    - Catalyst-aligned moves (e.g., positive news moving +1% / +2% / +3% up) trigger
      EVEN WITHOUT volume surge.
    - Opposite-direction moves trigger from 2% (or from 1% when accompanied by a volume surge).
    - Standalone volume surge (>= 2.5x with >= 0.5% move) triggers once per direction.
    - Progressive milestones fire at most once per stock per session per direction; jumping
      multiple tiers sends one alert at the highest crossed tier and marks intermediate tiers.
    """
    pct = quote.get('change_from_open_pct')
    open_px = quote.get('open')
    ltp = quote.get('ltp')
    if pct is None or not open_px or open_px <= 0 or not ltp or ltp <= 0:
        return None
    if not math.isfinite(pct) or abs(pct) < 0.5:
        return None

    direction = 'up' if pct > 0 else 'down'
    abs_pct = abs(pct)
    cat_dir = (stock.get('catalyst_direction') or 'uncertain').strip().lower()
    aligned = (
        (cat_dir == 'potentially_positive' and direction == 'up')
        or (cat_dir == 'potentially_negative' and direction == 'down')
        or cat_dir not in ('potentially_positive', 'potentially_negative')
    )
    vol_surge = bool(quote.get('volume_surge'))
    vol_ratio = quote.get('volume_ratio')

    milestones = ALIGNED_MILESTONES if (aligned or vol_surge) else OPPOSITE_MILESTONES
    crossed = [m for m in milestones if abs_pct >= m]
    new_crossed = [m for m in crossed if (direction, f'pct_{int(m)}') not in fired_milestones]

    if new_crossed:
        highest = new_crossed[-1]
        mark = [f'pct_{int(m)}' for m in new_crossed]
        if vol_surge and (direction, 'vol_surge') not in fired_milestones:
            mark.append('vol_surge')
        return {
            'direction': direction,
            'trigger_milestone': f'pct_{int(highest)}',
            'mark_milestones': mark,
            'aligned': aligned,
            'reason': f'{direction}_{int(highest)}pct_from_open',
        }

    # Standalone volume surge when stock already triggered an earlier price tier without volume
    # or is moving >= 0.5% on strong volume (>= 2.5x).
    if (
        vol_surge
        and vol_ratio is not None
        and vol_ratio >= STANDALONE_VOLUME_SURGE_RATIO
        and (direction, 'vol_surge') not in fired_milestones
    ):
        return {
            'direction': direction,
            'trigger_milestone': 'vol_surge',
            'mark_milestones': ['vol_surge'],
            'aligned': aligned,
            'reason': f'{direction}_volume_surge',
        }

    return None


def format_focus_move_alert(
    stock: dict,
    quote: dict,
    *,
    now: datetime | None = None,
    bucket: str = 'focus',
) -> str:
    """Format a crisp one-liner Telegram HTML alert for a Stocks in Focus intraday move.

    Includes volume surge ONLY when ``quote['volume_surge']`` is True; omits any mention
    of volume completely when there is no volume surge.
    """
    pct = float(quote.get('change_from_open_pct') or 0.0)
    ltp = float(quote.get('ltp') or 0.0)
    is_up = pct >= 0
    arrow = '📈' if is_up else '📉'
    word = 'up' if is_up else 'down'
    time_str = _fmt_ist_time(now)
    name = stock.get('company_name') or stock.get('ticker') or stock.get('company_key') or 'Stock'
    label = 'Weekly Focus' if bucket == 'weekly' else 'In Focus'
    catalyst = _clean_text(stock.get('catalyst_headline') or '', 60)

    parts = [
        f'{arrow} <b>{html.escape(name)}</b> — As of {html.escape(time_str)}, '
        f'{word} <b>{abs(pct):.1f}%</b> from open (₹{ltp:,.2f})'
    ]
    if quote.get('volume_surge'):
        ratio = quote.get('volume_ratio')
        if isinstance(ratio, (int, float)) and ratio >= VOLUME_SURGE_RATIO:
            parts.append(f'<b>Volume surge ({ratio:.1f}×)</b>')
        else:
            parts.append('<b>Volume surge</b>')
    if catalyst:
        parts.append(f'<i>{label}: {html.escape(catalyst)}</i>')
    return ' · '.join(parts)


def _exchange_stamp(raw, now):
    value = str(raw or '').strip()
    for pattern in ('%d-%b-%Y %H:%M:%S','%d-%m-%Y %H:%M:%S'):
        try:
            stamp = datetime.strptime(value, pattern).replace(tzinfo=IST)
            break
        except ValueError:
            continue
    else:
        try:
            stamp = datetime.fromisoformat(value)
        except ValueError:
            return None
    if not stamp.tzinfo or not -5 <= (now-stamp).total_seconds() <= 90:
        return None
    local = stamp.astimezone(IST)
    if local.date()!=now.astimezone(IST).date() or not (9,15)<=(local.hour,local.minute)<(15,30):
        return None
    return local


def same_window_volume(client, exchange, token, feed):
    """Require complete aligned sessions. Never extrapolate from a full-day average."""
    from .volume_shockers import analyse_intraday
    start=(feed-timedelta(days=18)).replace(hour=9,minute=15,second=0,microsecond=0)
    bars=client.candles(exchange, token, 'FIVE_MINUTE', start, feed)
    result=analyse_intraday(bars,feed.date(),cutoff=feed)
    return {k:result.get(k) for k in ('baseline_sessions','baseline_dates','volume_basis',
        'volume','baseline_volume','relative_volume','gap','expected_bars')} | {
        'cutoff':feed.replace(minute=feed.minute//5*5,second=0,microsecond=0).isoformat(),
        'exchange':exchange,'token':token,'interval':'5m'}


def _safe_float(value) -> float | None:
    if value is None:
        return None
    try:
        f = float(value)
        return f if math.isfinite(f) else None
    except (ValueError, TypeError):
        return None


def watch_tick(
    live_path: Path | str,
    *,
    market_path: Path | None = None,
    client=None,
    now: datetime | None = None,
    force_market_open: bool = False,
) -> dict:
    """Poll live quotes for all stocks in Stocks in Focus + Weekly and retain internal investigations."""
    now_dt = now or datetime.now(timezone.utc)
    local_ist = now_dt.astimezone(IST)
    session_iso = local_ist.date().isoformat()
    market_open = force_market_open or is_nse_live_market(now_dt)

    with store.connect(live_path) as db:
        initialize(db)

    snapshot = list_focus_stocks(live_path, now=now_dt)
    all_stocks = snapshot['focus'] + snapshot['weekly']
    status_out = {
        'checked_at': now_dt.isoformat(),
        'session_date': session_iso,
        'active_session': snapshot['active_session'],
        'market_open': market_open,
        'tracked_focus': len(snapshot['focus']),
        'tracked_weekly': len(snapshot['weekly']),
        'tracked_total': len(all_stocks),
        'quoted': 0,
        'alerts_enqueued': 0,
        'status': 'idle_market_closed' if not market_open else 'active',
        'last_error': None,
    }

    if not market_open or not all_stocks:
        if market_open and not all_stocks:
            status_out['status'] = 'active_no_focus_stocks'
        with store.connect(live_path) as db:
            db.execute(
                'INSERT OR REPLACE INTO live_state VALUES(?,?)',
                ('focus_watch', store.encode(status_out)),
            )
        return status_out

    # Resolve any missing SmartAPI instrument tokens lazily from market.sqlite3
    token_targets: dict[str, list[dict]] = {}
    for st in all_stocks:
        exch = st.get('exchange')
        tok = st.get('instrument_token')
        if not tok:
            r_exch, r_tok, r_tick, r_name = resolve_instrument(
                st['company_key'], st.get('ticker'), market_path=market_path
            )
            if r_tok:
                exch, tok = r_exch, r_tok
                st['exchange'] = exch
                st['instrument_token'] = tok
                with store.connect(live_path) as db:
                    db.execute(
                        'UPDATE focus_stocks SET exchange=?, instrument_token=?, ticker=COALESCE(ticker,?) WHERE company_key=?',
                        (exch, tok, r_tick, st['company_key']),
                    )
        if exch in ('NSE', 'BSE') and tok:
            token_targets.setdefault(exch, []).append(st)

    if not token_targets:
        status_out['status'] = 'active_no_tokens'
        with store.connect(live_path) as db:
            db.execute('INSERT OR REPLACE INTO live_state VALUES(?,?)', ('focus_watch', store.encode(status_out)))
        return status_out

    if client is None:
        from .smartapi import SmartAPI
        client = SmartAPI()

    # Fetch FULL quotes in bounded batches of <= 50 tokens per SmartAPI call.
    fetched_by_key: dict[tuple[str, str], dict] = {}
    try:
        flat: list[tuple[str, str]] = [
            (exch, str(st['instrument_token']))
            for exch, items in token_targets.items()
            for st in items
        ]
        # Deduplicate while preserving order
        seen_pairs: set[tuple[str, str]] = set()
        unique_pairs: list[tuple[str, str]] = []
        for pair in flat:
            if pair not in seen_pairs:
                seen_pairs.add(pair)
                unique_pairs.append(pair)

        for i in range(0, len(unique_pairs), 50):
            chunk = unique_pairs[i:i + 50]
            batch: dict[str, list[str]] = {}
            for exch, tok in chunk:
                batch.setdefault(exch, []).append(tok)
            resp = client.quotes(batch)
            for q in (resp.get('fetched') or []):
                q_exch = str(q.get('exchange') or '').upper()
                q_tok = str(q.get('symbolToken') or '')
                if q_exch and q_tok:
                    fetched_by_key[(q_exch, q_tok)] = q
    except Exception as exc:
        status_out['status'] = 'quote_error'
        status_out['last_error'] = f'{type(exc).__name__}: {str(exc)[:180]}'
        with store.connect(live_path) as db:
            db.execute('INSERT OR REPLACE INTO live_state VALUES(?,?)', ('focus_watch', store.encode(status_out)))
        return status_out

    from . import live_paper
    settings = live_paper.controls(live_path)

    baselines_fetched = 0
    quoted_count = 0
    enqueued_count = 0

    for st in all_stocks:
        exch = st.get('exchange')
        tok = str(st.get('instrument_token') or '')
        raw_q = fetched_by_key.get((exch, tok))
        if not raw_q:
            continue

        ltp = _safe_float(raw_q.get('ltp'))
        open_px = _safe_float(raw_q.get('open'))
        prev_close = _safe_float(raw_q.get('close'))
        high_px = _safe_float(raw_q.get('high'))
        low_px = _safe_float(raw_q.get('low'))
        volume = _safe_float(raw_q.get('tradeVolume'))
        if not ltp or ltp <= 0 or not open_px or open_px <= 0:
            continue

        feed=_exchange_stamp(raw_q.get('exchFeedTime'),now_dt)
        if not feed or not math.isfinite(ltp+open_px):
            status_out['unverified_quotes']=status_out.get('unverified_quotes',0)+1
            continue
        quoted_count += 1
        chg_open=(ltp/open_px-1)*100
        chg_close=(ltp/prev_close-1)*100 if prev_close and prev_close>0 else None
        with store.connect(live_path) as db:
            row=db.execute('SELECT payload FROM focus_stocks WHERE company_key=?',(st['company_key'],)).fetchone()
            payload=json.loads(row['payload'] or '{}') if row else {}
        obs_id=store.fingerprint([exch,tok,feed.isoformat()])
        prior=payload.get('quote') or {}
        if prior.get('feed_time') and utc(prior['feed_time'])>=feed:
            continue
        cutoff=feed.replace(minute=feed.minute//5*5,second=0,microsecond=0).isoformat()
        proof=payload.get('aligned_volume') or {}
        if (proof.get('cutoff'),proof.get('exchange'),proof.get('token'))!=(cutoff,exch,tok):
            proof={'gap':'Comparable closed bars unavailable'}
            if baselines_fetched<3 and hasattr(client,'candles'):
                baselines_fetched+=1
                try:
                    proof=same_window_volume(client,exch,tok,feed)
                except (RuntimeError,ValueError,TypeError,OSError) as error:
                    proof={'gap':type(error).__name__}
                payload['aligned_volume']=proof
        vol_ratio=proof.get('relative_volume')
        vol_surge=bool(vol_ratio and vol_ratio>=VOLUME_SURGE_RATIO and proof['volume']>=MIN_SURGE_SHARES)
        from . import market_investigations
        market_investigations.observe(Path(live_path),{'exchange':exch,'ticker':st.get('ticker') or tok,
            'company_key':st['company_key'],'ltp':ltp,'previous_close':prev_close,'open':open_px,
            'volume':volume,'quoted_at':feed.isoformat(),'source':'Angel One SmartAPI FULL'},now=now_dt)
        quote_snap = {
            'session_date': session_iso,
            'quoted_at': now_dt.isoformat(),
            'open': open_px, 'exchange':exch,'instrument_token':tok,'feed_time':feed.isoformat(),
            'observation_id':obs_id,'volume_evidence':proof,
            'ltp': ltp,
            'prev_close': round(prev_close, 2) if prev_close else None,
            'high': round(high_px, 2) if high_px else None,
            'low': round(low_px, 2) if low_px else None,
            'change_from_open_pct': chg_open,
            'change_from_close_pct': chg_close,
            'volume': int(volume) if volume is not None else None,
            'baseline_volume':proof.get('baseline_volume'),
            'volume_ratio': vol_ratio,
            'volume_surge': vol_surge,
        }
        payload['quote'] = quote_snap

        with store.connect(live_path) as db:
            db.execute(
                'UPDATE focus_stocks SET payload=? WHERE company_key=?',
                (store.encode(payload), st['company_key']),
            )
            fired_rows = db.execute(
                'SELECT direction, milestone_key FROM focus_alerts_log WHERE company_key=? AND session_date=?',
                (st['company_key'], session_iso),
            ).fetchall()
        fired_set = {(r['direction'], r['milestone_key']) for r in fired_rows}

        trigger = evaluate_move(st, quote_snap, fired_set)
        if not trigger:
            continue

        alert_id='internal:'+obs_id
        focus_notice={**quote_snap,'ticker':st.get('ticker'),'company_key':st['company_key'],
                      'external_delivery':False,'trigger':trigger,'bucket':st.get('bucket')}
        with store.connect(live_path) as db:
            for mk in trigger['mark_milestones']:
                db.execute(
                    '''INSERT OR IGNORE INTO focus_alerts_log(
                           company_key, session_date, direction, milestone_key, sent_at, alert_id, payload
                       ) VALUES(?,?,?,?,?,?,?)''',
                    (
                        st['company_key'],
                        session_iso,
                        trigger['direction'],
                        mk,
                        now_dt.isoformat(),
                        alert_id,
                        store.encode(focus_notice),
                    ),
                )
        status_out['internal_triggers']=status_out.get('internal_triggers',0)+1

    status_out['quoted'] = quoted_count
    status_out['alerts_enqueued'] = enqueued_count
    with store.connect(live_path) as db:
        db.execute('INSERT OR REPLACE INTO live_state VALUES(?,?)', ('focus_watch', store.encode(status_out)))
    return status_out
