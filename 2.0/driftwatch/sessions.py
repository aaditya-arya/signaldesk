"""Regular NSE cash-session grid. Missing broker bars are reported, never filled."""
from collections import Counter
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo('Asia/Kolkata')
BAR = timedelta(minutes=5)


def session_bounds(day):
    if isinstance(day, str):
        day = date.fromisoformat(day)
    return datetime.combine(day, time(9, 15), IST), datetime.combine(day, time(15, 30), IST)


def in_session(stamp):
    local = stamp.astimezone(IST) if stamp.tzinfo is not None else stamp.replace(tzinfo=IST)
    start, end = session_bounds(local.date())
    return local.weekday() < 5 and start <= local < end


def is_candle_open(stamp):
    """09:15, 09:20, ..., 15:25 IST; never a 15:30 or partial-minute open."""
    if stamp.tzinfo is None or stamp.utcoffset() is None or not in_session(stamp):
        return False
    start, _ = session_bounds(stamp.astimezone(IST).date())
    return (stamp - start) % BAR == timedelta(0)


def candle_bucket(stamp):
    if not in_session(stamp):
        raise ValueError('Quote is outside the regular NSE cash session.')
    local = stamp.astimezone(IST) if stamp.tzinfo is not None else stamp.replace(tzinfo=IST)
    start, _ = session_bounds(local.date())
    return start + ((local - start) // BAR) * BAR


def session_coverage(rows, days):
    """Audit completed requested sessions, whose dates the caller establishes."""
    result = []
    for day in days:
        start, end = session_bounds(day)
        selected = [row for row in rows if row.time.astimezone(IST).date() == start.date()]
        counts = Counter(row.time.astimezone(IST) for row in selected)
        expected = [start + i * BAR for i in range(75)]
        missing = [stamp.isoformat() for stamp in expected if stamp not in counts]
        off_grid = [row.time.isoformat() for row in selected if not is_candle_open(row.time)]
        result.append({'day': str(start.date()), 'session_open': start.isoformat(),
                       'session_close': end.isoformat(), 'first_expected_open': expected[0].isoformat(),
                       'last_expected_open': expected[-1].isoformat(), 'expected_rows': 75,
                       'rows': len(selected), 'missing_count': len(missing), 'missing_opens': missing,
                       'off_grid_opens': off_grid,
                       'duplicate_count': sum(n - 1 for n in counts.values()),
                       'zero_volume_count': sum(row.volume <= 0 for row in selected),
                       'complete_grid': not missing and not off_grid and len(selected) == 75})
    return result
