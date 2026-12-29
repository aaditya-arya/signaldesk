from collections import deque
from datetime import date, datetime, timedelta, timezone
from threading import Lock
from unittest.mock import Mock

import pytest

from driftwatch.detector import Candle
from driftwatch.market import Angel
from driftwatch.sessions import IST, candle_bucket, is_candle_open, session_bounds, session_coverage


def test_full_session_has_75_aligned_bars_and_final_close_at_1530():
    start, end = session_bounds(date(2026, 11, 20))
    opens = [start + timedelta(minutes=5*i) for i in range(75)]
    assert start.strftime('%H:%M') == '09:15'
    assert all(is_candle_open(stamp) for stamp in opens)
    assert opens[-1].strftime('%H:%M') == '15:25'
    assert opens[-1] + timedelta(minutes=5) == end
    assert not is_candle_open(end)
    assert not is_candle_open(start - timedelta(minutes=5))
    assert is_candle_open(start.astimezone(timezone.utc))


@pytest.mark.parametrize('offset', [timedelta(minutes=1), timedelta(seconds=1), timedelta(microseconds=1)])
def test_off_grid_provider_rows_are_not_rounded_into_real_candles(offset):
    start, end = session_bounds(date(2026, 11, 20))
    broker = Angel.__new__(Angel)
    broker.cfg, broker.lock = {'rest_spacing_seconds': 0}, Lock()
    broker.last_request, broker.request_times = 0, deque()
    broker.api = Mock()
    broker.api.getCandleData.return_value = {'status': True, 'data': [
        [stamp.isoformat(), 100, 101, 99, 100, 1000]
        for stamp in [start, start+offset, end-timedelta(minutes=5), end]]}
    rows = broker.candles('123', end+timedelta(seconds=5), start=start)
    assert [row.time for row in rows] == [start, end-timedelta(minutes=5)]


def test_quote_buckets_are_anchored_to_market_open_and_close():
    start, end = session_bounds(date(2026, 11, 20))
    assert candle_bucket(start+timedelta(minutes=4, seconds=59)) == start
    assert candle_bucket(end-timedelta(seconds=1)) == end-timedelta(minutes=5)
    with pytest.raises(ValueError):
        candle_bucket(end)


def test_coverage_exposes_missing_bars_duplicates_and_zero_volume_without_filling():
    start, _ = session_bounds(date(2026, 11, 20))
    rows = [Candle(start+timedelta(minutes=5*i), 100, 101, 99, 100, 1000) for i in range(75) if i != 4]
    rows += [rows[0], Candle(start+timedelta(seconds=1), 100, 101, 99, 100, 0)]
    result = session_coverage(rows, [start.date()])[0]
    assert result['missing_opens'] == [(start+timedelta(minutes=20)).isoformat()]
    assert result['duplicate_count'] == 1
    assert result['zero_volume_count'] == 1
    assert len(result['off_grid_opens']) == 1
    assert not result['complete_grid']
    assert len(rows) == 76
