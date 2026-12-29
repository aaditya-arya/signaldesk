import json
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

import pytest

from driftwatch.detector import Candle
from driftwatch.market import IST
from driftwatch.replay import load_candles
from driftwatch.week import daily_signals, session_days, run_week, send_reviewed, packed
from driftwatch.charts import render_chart

ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT/'config.json').read_text())
CFG.update(min_market_cap_crore=0, chart_source='local_diagnostic')  # Offline fixtures explicitly use local images.


def week_rows():
    sample = load_candles(ROOT/'samples/quiet_drift.csv')
    return [replace(c, time=c.time-timedelta(days=offset)) for offset in (4, 3, 2, 1, 0) for c in sample]


def test_last_five_sessions_come_from_data_not_weekdays():
    rows = week_rows()
    rows = [c for c in rows if c.time.day != 18]  # Simulated exchange holiday.
    rows += [replace(c, time=c.time-timedelta(days=7)) for c in rows[:44]]
    anchor = datetime(2026, 11, 22, 10, tzinfo=IST)
    assert [d.day for d in session_days(rows, anchor)] == [9, 16, 17, 19, 20]


def test_current_incomplete_session_excluded():
    rows = week_rows()
    rows += [replace(c, time=c.time+timedelta(days=3)) for c in rows[-44:]]
    days = session_days(rows, datetime(2026, 11, 23, 12, tzinfo=IST))
    assert days[-1].day == 20


def test_rolling_scan_retains_one_signal_per_day_and_no_overnight_windows():
    rows = week_rows()
    days = sorted({c.time.date() for c in rows})
    signals = daily_signals(rows, days, CFG)
    assert len(signals) == 5
    assert len({s.start.date() for s in signals}) == 5
    assert all(s.start.date() == s.end.date() for s in signals)
    # Later sessions can borrow causal baseline candles from earlier sessions.
    short = [c for i, c in enumerate(rows) if i % 44 >= 10]
    assert daily_signals(short, days, CFG)
    assert all(s.start.date() == s.end.date() for s in daily_signals(short, days, CFG))


def test_dry_run_counts_caches_and_never_sends(tmp_path, monkeypatch):
    rows = week_rows()
    universe = [{'token': '1', 'symbol': 'RELIANCE-EQ', 'chart_symbol': 'NSE:RELIANCE'},
                {'token': '2', 'symbol': 'OTHER-EQ', 'chart_symbol': 'NSE:OTHER'}]
    (tmp_path/'universe.json').write_text(json.dumps(universe))
    broker = Mock()
    broker.candles.return_value = rows
    monkeypatch.setattr('driftwatch.week.Angel', Mock(return_value=broker))
    monkeypatch.setattr('driftwatch.week.now_ist', lambda: datetime(2026, 11, 22, 10, tzinfo=IST))
    monkeypatch.setattr('driftwatch.week.render_chart', Mock())
    sender = Mock(side_effect=AssertionError('Dry-run must never upload'))
    monkeypatch.setattr('driftwatch.delivery.upload_photo', sender)
    report = run_week(CFG, tmp_path, dry_run=True)
    assert report['status'] == 'completed'
    assert len(report['signals']) == 10
    assert all(value == 2 for value in report['counts_per_day'].values())
    assert broker.candles.call_count == 2  # reference reused + one other stock
    report = run_week(CFG, tmp_path, dry_run=True)
    assert report['cache_hits'] == 2
    assert broker.candles.call_count == 3  # new reference lookup only
    sender.assert_not_called()


def test_chart_renders_nonempty_png_without_future_candles(tmp_path, monkeypatch):
    import matplotlib.axes
    rows = load_candles(ROOT/'samples/quiet_drift.csv')
    signal = daily_signals(rows, [rows[-1].time.date()], CFG)[0]
    future = Candle(rows[-1].time+timedelta(minutes=5), 9000, 10000, 8000, 9000, 1)
    seen_highs = []
    original = matplotlib.axes.Axes.vlines
    def observe(self, x, low, high, *args, **kwargs):
        seen_highs.append(high)
        return original(self, x, low, high, *args, **kwargs)
    monkeypatch.setattr(matplotlib.axes.Axes, 'vlines', observe)
    path = render_chart(rows+[future], {'symbol': 'REAL-CANDLES'}, signal, tmp_path/'chart.png', 'BACKTEST')
    assert path.read_bytes().startswith(b'\x89PNG')
    assert path.stat().st_size > 10000
    assert max(seen_highs) < 200


def test_temporary_chart_shows_whole_market_session_and_preserves_open(tmp_path, monkeypatch):
    import matplotlib.axes
    from driftwatch.sessions import session_bounds
    start, end = session_bounds(datetime(2026, 11, 20).date())
    rows = [Candle(start+timedelta(minutes=5*i), 100, 101, 99, 100, 500) for i in range(75)]
    # A second day must not trim away today's early bars or appear on its axis.
    seen, bounds = [], []
    original_lines, original_xlim = matplotlib.axes.Axes.vlines, matplotlib.axes.Axes.set_xlim
    def lines(self, x, *args, **kwargs):
        seen.append(x)
        return original_lines(self, x, *args, **kwargs)
    def xlim(self, left=None, right=None, *args, **kwargs):
        if hasattr(left, 'date'):
            bounds.append((left, right))
        return original_xlim(self, left, right, *args, **kwargs)
    monkeypatch.setattr(matplotlib.axes.Axes, 'vlines', lines)
    monkeypatch.setattr(matplotlib.axes.Axes, 'set_xlim', xlim)
    render_chart(rows, {'symbol': 'TEST'}, None, tmp_path/'session.png')
    assert len(seen) == 75
    assert bounds[-1] == (start-timedelta(minutes=2.5), end)


def test_rate_limit_retries_same_stock_and_preserves_counts(tmp_path, monkeypatch):
    from driftwatch.market import HistoricalRateLimit
    rows = week_rows()
    (tmp_path/'universe.json').write_text(json.dumps([
        {'token': '1', 'symbol': 'RELIANCE-EQ', 'chart_symbol': 'NSE:RELIANCE'},
        {'token': '2', 'symbol': 'OTHER-EQ', 'chart_symbol': 'NSE:OTHER'}]))
    broker = Mock()
    broker.candles.side_effect = [rows, HistoricalRateLimit('throttled'), rows]
    monkeypatch.setattr('driftwatch.week.Angel', Mock(return_value=broker))
    monkeypatch.setattr('driftwatch.week.now_ist', lambda: datetime(2026, 11, 22, 10, tzinfo=IST))
    monkeypatch.setattr('driftwatch.week.render_chart', Mock())
    sleep = Mock()
    monkeypatch.setattr('driftwatch.week.time.sleep', sleep)
    report = run_week(CFG, tmp_path)
    assert report['rate_limit_retries'] == 1
    assert report['status'] == 'completed'
    assert report['failures'] == []
    assert broker.candles.call_args_list[-1].args[0] == '2'
    assert broker.candles.call_args_list[-2].args[0] == '2'
    sleep.assert_called_once_with(60)


def test_sending_requires_completed_dry_run(tmp_path, monkeypatch):
    rows = week_rows()
    (tmp_path/'universe.json').write_text(json.dumps([
        {'token': '1', 'symbol': 'RELIANCE-EQ', 'chart_symbol': 'NSE:RELIANCE'}]))
    broker = Mock()
    broker.candles.return_value = rows
    monkeypatch.setattr('driftwatch.week.Angel', Mock(return_value=broker))
    monkeypatch.setattr('driftwatch.week.now_ist', lambda: datetime(2026, 11, 22, 10, tzinfo=IST))
    with pytest.raises(ValueError, match='dry-run to completion'):
        run_week(CFG, tmp_path, dry_run=False)


def test_persistent_rate_limit_stops_instead_of_sweeping_failures(tmp_path, monkeypatch):
    from driftwatch.market import HistoricalRateLimit
    rows = week_rows()
    (tmp_path/'universe.json').write_text(json.dumps([
        {'token': '1', 'symbol': 'RELIANCE-EQ', 'chart_symbol': 'NSE:RELIANCE'},
        {'token': '2', 'symbol': 'OTHER-EQ', 'chart_symbol': 'NSE:OTHER'}]))
    broker = Mock()
    broker.candles.side_effect = [rows]+[HistoricalRateLimit('limited')]*4
    monkeypatch.setattr('driftwatch.week.Angel', Mock(return_value=broker))
    monkeypatch.setattr('driftwatch.week.now_ist', lambda: datetime(2026, 11, 22, 10, tzinfo=IST))
    monkeypatch.setattr('driftwatch.week.render_chart', Mock())
    monkeypatch.setattr('driftwatch.week.time.sleep', Mock())
    report = run_week(CFG, tmp_path)
    assert report['status'] == 'stopped_rate_limit'
    assert report['processed'] == 1
    assert report['rate_limit_retries'] == 3
    assert not (tmp_path/'week/2026-11-16_2026-11-20/candles/2.json').exists()


def test_reviewed_sends_are_capped_and_deduplicated_per_token_day(tmp_path, monkeypatch):
    from dataclasses import asdict
    rows = week_rows()
    days = sorted({c.time.date() for c in rows})
    signals = daily_signals(rows, days, CFG)
    report = {'signals': [{**asdict(s), 'start': s.start.isoformat(), 'end': s.end.isoformat(),
                           'symbol': 'RELIANCE-EQ', 'token': '1'} for s in signals]}
    (tmp_path/'candles').mkdir()
    (tmp_path/'candles/1.json').write_text(json.dumps(packed(rows)))
    monkeypatch.setattr('driftwatch.week.render_chart', Mock())
    monkeypatch.setattr('driftwatch.week.time.sleep', Mock())
    upload = Mock(return_value=42)
    monkeypatch.setattr('driftwatch.delivery.upload_photo', upload)
    assert send_reviewed(report, tmp_path, CFG, 3)['sent'] == 3
    assert send_reviewed(report, tmp_path, CFG, 3)['sent'] == 2
    assert send_reviewed(report, tmp_path, CFG, 3)['sent'] == 0
    assert upload.call_count == 5
    assert all('BACKTEST - not a live signal' in call.args[1] for call in upload.call_args_list)
