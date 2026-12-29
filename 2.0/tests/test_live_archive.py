from datetime import datetime, timedelta

from driftwatch.detector import Candle
from driftwatch.live_archive import LiveArchive
from driftwatch.sessions import IST


def bars(count=75):
    start = datetime(2026, 11, 25, 9, 15, tzinfo=IST)
    return [Candle(start+timedelta(minutes=5*i),100,101,99,100,1000) for i in range(count)]


def test_opening_survives_rolling_screen_windows_and_sources_stay_separate(tmp_path):
    rows = bars()
    archive = LiveArchive(tmp_path, rows[0].time.date(), ['1'])
    archive.record('screening', '1', rows[:60])
    archive.record('screening', '1', rows[-60:])
    coverage = archive.coverage(rows[-1].time+timedelta(minutes=5, seconds=8))
    assert len(archive.rows['screening']['1']) == 75
    assert coverage['broker_tokens'] == 0
    assert coverage['broker_opening_tokens'] == 0
    assert coverage['expected_closed_bars'] == 75
    assert coverage['broker_complete_tokens'] == 0
    archive.record('broker', '1', rows)
    assert archive.coverage(rows[-1].time+timedelta(minutes=5, seconds=8))['broker_complete_tokens'] == 1


def test_missing_history_and_previous_session_are_not_filled_or_counted(tmp_path):
    rows = bars(3)
    archive = LiveArchive(tmp_path, rows[0].time.date(), ['1', '2'])
    old = Candle(rows[0].time-timedelta(days=1),100,101,99,100,1000)
    archive.record('broker','1',[old]+rows[1:])
    c = archive.coverage(rows[-1].time+timedelta(minutes=5, seconds=8))
    assert c['broker_tokens'] == 1 and c['broker_opening_tokens'] == 0
    assert c['broker_complete_tokens'] == 0
    assert len(archive.rows['broker']['1']) == 2


def test_incomplete_final_candle_is_not_expected_before_buffer(tmp_path):
    rows = bars(1)
    archive = LiveArchive(tmp_path, rows[0].time.date(), ['1'])
    assert archive.coverage(rows[0].time+timedelta(minutes=5))['expected_closed_bars'] == 0
