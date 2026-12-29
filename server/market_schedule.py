"""Market-session-aware resource priority scheduler (IST + US Eastern DST + exchange calendars).

Allocates processing attention dynamically without ever pausing either engine or
blocking critical alerts:
  - 04:00–09:15 IST : Pre-market research        (75% equities / 25% commodities)
  - 09:15–15:30 IST : Indian equity market       (80% equities / 20% commodities)
  - 15:30–16:00 IST : Equity close settlement    (70% equities / 30% commodities)
  - 16:00–18:00 IST : Market transition          (45% equities / 55% commodities)
  - 18:00–23:55 IST : Commodity priority         (20% equities / 80% commodities)
  - 23:55–04:00 IST : Global monitoring          (20% equities / 80% commodities)

Critical exceptions ALWAYS override ordinary queue priorities:
  open_position, major_material_development, geopolitical_or_outage,
  central_bank, scheduled_release, extreme_market_activity.
"""
from __future__ import annotations

from datetime import date, datetime, time as dtime, timedelta, timezone
from zoneinfo import ZoneInfo

IST = ZoneInfo('Asia/Kolkata')
EASTERN = ZoneInfo('America/New_York')

# Official NSE 2026 weekday market holidays (extendable via config)
NSE_HOLIDAYS_2026 = {
    '2026-01-26', '2026-03-03', '2026-03-26', '2026-03-31', '2026-04-03',
    '2026-04-14', '2026-05-01', '2026-05-28', '2026-06-26', '2026-09-14',
    '2026-10-02', '2026-10-20', '2026-11-10', '2026-11-24', '2026-12-25',
}

DEFAULT_WINDOWS = (
    # (name, start_hm, end_hm, equity_share, commodity_share, primary_engine)
    ('pre_market_research', (4, 0), (9, 15), 0.75, 0.25, 'equities'),
    ('indian_equity_market', (9, 15), (15, 30), 0.80, 0.20, 'equities'),
    ('equity_close_settlement', (15, 30), (16, 0), 0.70, 0.30, 'equities'),
    ('market_transition', (16, 0), (18, 0), 0.45, 0.55, 'commodities'),
    ('commodity_priority', (18, 0), (23, 55), 0.20, 0.80, 'commodities'),
    ('global_monitoring', (23, 55), (24, 0), 0.20, 0.80, 'commodities'),
    ('global_monitoring_overnight', (0, 0), (4, 0), 0.20, 0.80, 'commodities'),
)

CRITICAL_OVERRIDE_REASONS = frozenset({
    'open_position',
    'major_material_development',
    'geopolitical_or_outage',
    'central_bank',
    'scheduled_release',
    'extreme_market_activity',
})

# MCX's published 2026 metal and energy calendar, with separate morning/evening
# sessions. Refresh from the exchange before using another calendar year.
# https://www.mcxindia.com/market-operations/trading-surveillance/trading-holidays
MCX_2026_SESSIONS = {
    '2026-01-01': (True, False), '2026-01-26': (False, False),
    '2026-03-03': (False, True), '2026-03-26': (False, True),
    '2026-03-31': (False, True), '2026-04-03': (False, False),
    '2026-04-14': (False, True), '2026-05-01': (False, True),
    '2026-05-28': (False, True), '2026-06-26': (False, True),
    '2026-09-14': (False, True), '2026-10-02': (False, False),
    '2026-10-20': (False, True), '2026-11-10': (False, True),
    '2026-11-24': (False, True), '2026-12-25': (False, False),
}
MCX_2027_SESSIONS = {
    # MCX/TRD/719/2026, issued 22 December 2026.
    # https://www.mcxindia.com/docs/default-source/circulars/english/2026/december/circular-719-2026.pdf
    '2027-01-01': (True, False), '2027-01-26': (False, False),
    '2027-03-10': (False, True), '2027-03-22': (False, True),
    '2027-03-26': (False, False), '2027-04-14': (False, True),
    '2027-04-15': (False, True), '2027-04-19': (False, True),
    '2027-05-17': (False, True), '2027-06-16': (False, True),
    '2027-10-29': (False, False),
}


def is_us_dst(now: datetime | None = None) -> bool:
    now = now or datetime.now(timezone.utc)
    return bool(now.astimezone(EASTERN).dst())


def mcx_session_close_ist(now: datetime | None = None) -> tuple[int, int]:
    """MCX non-agri futures close at 23:30 IST during US DST, 23:55 IST during US standard time."""
    return (23, 30) if is_us_dst(now) else (23, 55)


def us_equity_open_ist(now: datetime | None = None) -> str:
    """US regular equity open (09:30 ET) = 19:00 IST in US DST, 20:00 IST in US Standard Time."""
    return '19:00 IST' if is_us_dst(now) else '20:00 IST'


def is_nse_trading_day(local_day: date, holidays: set[str] | None = None) -> bool:
    hols = holidays if holidays is not None else NSE_HOLIDAYS_2026
    return local_day.weekday() < 5 and local_day.isoformat() not in hols


def is_mcx_open(now: datetime | None = None, holidays: set[str] | None = None) -> bool:
    now = now or datetime.now(timezone.utc)
    local = now.astimezone(IST)
    if local.weekday() >= 5:
        return False
    if holidays is not None and local.date().isoformat() in holidays:
        return False
    sessions = MCX_2026_SESSIONS if local.year==2026 else MCX_2027_SESSIONS if local.year==2027 else {}
    morning, evening = sessions.get(local.date().isoformat(), (True, True))
    close_hm = mcx_session_close_ist(now)
    hm = (local.hour, local.minute)
    return ((9, 0) <= hm < (17, 0) and morning) or ((17, 0) <= hm <= close_hm and evening)


def upcoming_release_window(calendar_events: list[dict] | None, now: datetime | None = None,
                            window_minutes: int = 60) -> dict | None:
    """Return active scheduled release if within +/- window_minutes of an EIA/FOMC/CPI event."""
    now = now or datetime.now(timezone.utc)
    for ev in calendar_events or []:
        sched = ev.get('scheduled_at')
        if not sched:
            continue
        try:
            dt = datetime.fromisoformat(sched)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        delta_min = (dt - now).total_seconds() / 60.0
        if -window_minutes <= delta_min <= window_minutes:
            return {
                'label': ev.get('label', 'Scheduled release'),
                'scheduled_at': sched,
                'minutes_until': round(delta_min, 1),
            }
    return None


def current_regime(now: datetime | None = None, *, calendar_events: list[dict] | None = None,
                   config: dict | None = None) -> dict:
    """Compute the current market-session priority regime without ever pausing either engine."""
    now = now or datetime.now(timezone.utc)
    local = now.astimezone(IST)
    hm = (local.hour, local.minute)
    dst = is_us_dst(now)
    nse_day = is_nse_trading_day(local.date())
    nse_open = nse_day and (9, 15) <= hm <= (15, 30)
    mcx_open = is_mcx_open(now)
    release = upcoming_release_window(calendar_events, now)

    name = 'global_monitoring'
    eq_share, cm_share, primary = 0.20, 0.80, 'commodities'
    if local.weekday() >= 5 or not nse_day:
        # Weekend or NSE holiday: keep global commodity weather/research primary, still reserve 35% for equity backlog/filings
        name = 'weekend_or_holiday_global'
        eq_share, cm_share, primary = 0.35, 0.65, 'commodities'
    else:
        for w_name, start_hm, end_hm, w_eq, w_cm, w_pri in DEFAULT_WINDOWS:
            if start_hm <= hm < end_hm:
                name, eq_share, cm_share, primary = w_name, w_eq, w_cm, w_pri
                break

    # Apply optional user overrides cleanly while maintaining >=10% reserve for both engines
    if config:
        custom = (config.get('window_overrides') or {}).get(name)
        if isinstance(custom, dict) and 'equity_share' in custom:
            eq_share = max(0.10, min(0.90, float(custom['equity_share'])))
            cm_share = round(1.0 - eq_share, 2)
            primary = 'equities' if eq_share >= cm_share else 'commodities'

    # Scheduled release override boosts commodity share to 85% while keeping >=15% equity reserve
    if release:
        cm_share = max(cm_share, 0.85)
        eq_share = round(1.0 - cm_share, 2)
        primary = 'commodities'

    return {
        'as_of_ist': local.isoformat(),
        'window': name,
        'primary_engine': primary,
        'equity_share': round(eq_share, 2),
        'commodity_share': round(cm_share, 2),
        'equities_paused': False,
        'commodities_paused': False,
        'nse_open': nse_open,
        'nse_trading_day': nse_day,
        'mcx_open': mcx_open,
        'mcx_close_ist': f"{mcx_session_close_ist(now)[0]:02d}:{mcx_session_close_ist(now)[1]:02d} IST",
        'us_dst_active': dst,
        'us_equity_open_ist': us_equity_open_ist(now),
        'active_release_window': release,
        'critical_overrides': sorted(CRITICAL_OVERRIDE_REASONS),
    }


def worker_pacing(now: datetime | None = None, *, calendar_events: list[dict] | None = None,
                  has_critical_equity: bool = False, has_critical_commodity: bool = False) -> dict:
    """Return concrete pacing/budget parameters for live workers (never stops either engine)."""
    regime = current_regime(now, calendar_events=calendar_events)
    primary = regime['primary_engine']
    # Equity deep LLM worker pacing: full speed during equity window or critical equity override;
    # throttled background cadence during evening commodity priority so commodities stay snappy.
    if has_critical_equity:
        eq_deep_interval = 2.0
        eq_batch_limit = 3
    elif primary == 'equities':
        eq_deep_interval = 2.0
        eq_batch_limit = 3
    elif regime['window'] == 'market_transition':
        eq_deep_interval = 6.0
        eq_batch_limit = 2
    else:
        eq_deep_interval = 12.0
        eq_batch_limit = 1

    # Commodity worker pacing: fast during commodity priority, transition, or release/critical window;
    # lighter cadence during peak Indian equity market while still never paused.
    if has_critical_commodity or regime['active_release_window']:
        cm_context_interval = 30.0
        cm_technical_interval = 180.0
    elif primary == 'commodities':
        cm_context_interval = 45.0
        cm_technical_interval = 300.0
    else:
        cm_context_interval = 90.0
        cm_technical_interval = 600.0

    return {
        'regime': regime,
        'equity_deep_interval_seconds': eq_deep_interval,
        'equity_deep_batch_limit': eq_batch_limit,
        'commodity_context_interval_seconds': cm_context_interval,
        'commodity_technical_interval_seconds': cm_technical_interval,
        'commodity_delivery_first': (primary == 'commodities') or bool(regime['active_release_window']),
    }


def priority_rank(*, engine: str, is_open_position: bool = False, override_reason: str | None = None,
                  now: datetime | None = None, calendar_events: list[dict] | None = None) -> tuple[int, str]:
    """Deterministic queue/delivery priority rank (lower number = higher priority)."""
    if is_open_position:
        return (0, 'open_position_override')
    if override_reason in CRITICAL_OVERRIDE_REASONS:
        return (1, f'critical_override:{override_reason}')
    regime = current_regime(now, calendar_events=calendar_events)
    if engine == regime['primary_engine']:
        return (2, f"primary_session:{regime['window']}")
    return (3, f"secondary_session_reserved:{regime['window']}")
