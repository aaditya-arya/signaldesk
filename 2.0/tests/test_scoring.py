import json
from dataclasses import replace
from datetime import datetime,timedelta
from pathlib import Path

import pytest

from driftwatch.detector import Candle,WindowScorer,detect,scan_sessions
from driftwatch.market import IST

CFG = json.loads((Path(__file__).resolve().parents[1]/'config.json').read_text())
START = datetime(2026,11,20,9,15,tzinfo=IST)


def drift(n=24,step=.03,direction=1,base_body=.08):
    rows = []
    for i in range(20):
        o,c = (100,100+base_body) if i%2 else (100+base_body,100)
        rows.append(Candle(START+timedelta(minutes=i*5),o,max(o,c)+.03,min(o,c)-.03,c,1000))
    p = 100
    for i in range(n):
        c = p+direction*step
        rows.append(Candle(START+timedelta(minutes=len(rows)*5),p,max(p,c)+.02,min(p,c)-.02,c,900))
        p = c
    return rows


@pytest.mark.parametrize('n',[15,18,24,28,30])
@pytest.mark.parametrize('direction',[1,-1])
def test_all_requested_lengths_and_directions(n,direction):
    signal = detect(drift(n,direction=direction),CFG)
    assert signal and signal.window == n
    assert signal.direction == ('UP' if direction==1 else 'DOWN')
    assert 75 <= signal.score <= 100


def test_red_bodies_in_rising_staircase_can_use_net_closes():
    rows = drift()
    for i in range(20,44):
        if i%2 == 0:
            c = rows[i]
            rows[i] = replace(c,open=c.close+.04,high=c.close+.06)
    signal,reason = WindowScorer(rows,CFG).evaluate(len(rows),24)
    assert signal and signal.score >= CFG['min_score']
    assert signal.dominant_fraction <= .6
    assert signal.net_close_balance >= 5
    assert signal.components['colour'] == 25


def test_dojis_are_neutral_not_opposing_votes():
    rows = drift()
    for i in range(20,44,2):
        c = rows[i]
        rows[i] = replace(c,open=c.close-.005)
    signal,_ = WindowScorer(rows,CFG).evaluate(len(rows),24)
    assert signal.dominant_fraction == 1


def test_isolated_fat_body_is_tolerated_and_p90_stays_small():
    rows = drift()
    c = rows[30]
    rows[30] = replace(c,open=c.close-.18,low=c.close-.20)
    signal,reason = WindowScorer(rows,CFG).evaluate(44,24)
    assert reason == 'signal' and signal.outlier_count == 1
    assert signal.components['smallness'] == 20
    assert signal.score < 100


def test_adjacent_outliers_and_true_explosion_are_never_scored_away():
    rows = drift()
    for i in (41,42,43):
        c = rows[i]
        rows[i] = replace(c,open=c.close-.18,low=c.close-.20)
    assert detect(rows,CFG) is None
    rows = drift()
    c = rows[-1]
    rows[-1] = replace(c,volume=6000)
    assert detect(rows,CFG) is None


def test_tiny_baseline_and_zero_body_baseline_have_a_floor():
    for body in (.02,0):
        signal = detect(drift(base_body=body,step=.04),CFG)
        assert signal and signal.score >= 75


def test_slow_three_percent_move_is_allowed_over_thirty_candles():
    signal = detect(drift(30,step=.1,base_body=.12),CFG)
    assert signal and signal.window == 30
    assert signal.move_pct == pytest.approx(3)
    assert signal.drift_rate_pct == pytest.approx(.1)


def test_smooth_but_fast_trend_does_not_win_just_from_other_components():
    assert detect(drift(30,step=.61,base_body=.25),CFG) is None


def test_one_missing_bar_is_measured_not_filled_two_are_rejected():
    rows = drift()
    rows[-1] = replace(rows[-1],time=rows[-1].time+timedelta(minutes=5))
    signal = detect(rows,CFG)
    assert signal and signal.missing_bars == 1
    assert signal.drift_rate_pct == pytest.approx(abs(signal.move_pct)/(signal.window+1))
    rows[-1] = replace(rows[-1],time=rows[-1].time+timedelta(minutes=5))
    assert detect(rows,CFG) is None


def test_historical_morning_uses_previous_session_baseline_without_overnight_pattern():
    rows = drift(15)
    previous = datetime(2026,11,19,13,50,tzinfo=IST)
    rows[:20] = [replace(c,time=previous+timedelta(minutes=i*5)) for i,c in enumerate(rows[:20])]
    rows[20:] = [replace(c,time=START+timedelta(minutes=i*5)) for i,c in enumerate(rows[20:])]
    signals = scan_sessions(rows,[START.date()],CFG)
    assert len(signals) == 1
    assert signals[0].end.hour == 10 and signals[0].end.minute == 30
    assert signals[0].start.date() == signals[0].end.date()


def test_best_daily_selection_is_retrospective_but_each_score_is_causal():
    rows = drift(30)
    signals = scan_sessions(rows,[START.date()],CFG)
    assert signals[0].window == 30
    assert signals[0].end == rows[-1].time+timedelta(minutes=5)
    prefix = rows[:40]
    before,_ = WindowScorer(prefix,CFG).evaluate(40,20)
    future = [replace(c,open=c.open*10,high=c.high*10,low=c.low*10,close=c.close*10) for c in rows[40:]]
    after,_ = WindowScorer(prefix+future,CFG).evaluate(40,20)
    assert before == after
