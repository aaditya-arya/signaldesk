from dataclasses import replace
import pytest
from driftwatch.developing import configure,detect,ongoing
from driftwatch.detector import detect as confirmed
from test_scoring import drift,CFG


@pytest.mark.parametrize('direction',[1,-1])
def test_forms_before_confirmed_minimum(direction):
    cfg=configure(CFG)
    rows=drift(8,direction=direction)
    signal=detect(rows,cfg)
    assert signal and signal.direction==('UP' if direction==1 else 'DOWN')
    assert 6<=signal.window<=8
    assert confirmed(rows,CFG) is None
    assert CFG['window_min']==15


def test_flat_or_reversing_tail_cannot_remain_ongoing():
    cfg=configure(CFG);rows=drift(12);signal=detect(rows,cfg)
    assert signal
    window=rows[-signal.window:]
    start=window[-4].close
    stalled=window[:-3]+[replace(c,open=start,close=start,high=start+.01,low=start-.01) for c in window[-3:]]
    assert ongoing(stalled,signal,cfg)==(False,'recent_stall_or_reversal')
    reversed_tail=window[:-3]+[replace(c,close=start-.02) for c in window[-3:]]
    assert ongoing(reversed_tail,signal,cfg)[0] is False


def test_old_extreme_is_not_current_motion():
    cfg=configure(CFG);rows=drift(12);signal=detect(rows,cfg);window=rows[-signal.window:]
    changed=[replace(c,close=c.close+1) if i==1 else c for i,c in enumerate(window)]
    assert ongoing(changed,signal,cfg)==(False,'no_fresh_closing_extreme')


def test_future_candles_not_used_in_prefix():
    cfg=configure(CFG);rows=drift(8)
    assert detect(rows,cfg)==detect((rows+drift(30))[:len(rows)],cfg)


def test_switching_back_restores_confirmed_lengths():
    restored=configure(configure(CFG),'confirmed')
    assert restored['window_min']==15 and restored['window_max']==30
