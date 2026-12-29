from datetime import datetime,timedelta
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from driftwatch.paper import charges,simulate,wick_setup
from driftwatch.fast_alerts import FastOutbox
from driftwatch.detector import Candle

CFG=json.loads((Path(__file__).resolve().parents[1]/'paper-config.json').read_text())
T=datetime.fromisoformat('2026-12-03T11:00:00+05:30')


def bar(i,o,h,l,c):return Candle(T+timedelta(minutes=5*i),o,h,l,c,1000)


def test_charges_both_orders_and_correct_buy_sell_sides():
    result=charges(10000,10100,'2026-12-03')
    assert result['brokerage']==40 and result['stt']==3 and result['stamp']==.3
    assert result['exchange']==.62 and result['sebi']==.02
    assert result['gst']==7.31
    assert result['total']==51.25
    with pytest.raises(ValueError):charges(100,100,'2027-01-01')


def test_no_retroactive_fill_and_gap_stop_adverse_price():
    rows=[bar(0,100,101,99,100),bar(1,100,100.5,99.9,100),bar(2,98,98.5,97,98)]
    setup=dict(direction='UP',stop=99,limit=99.95)
    result=simulate(rows,T+timedelta(seconds=10),setup,'immediate',CFG,100000)
    assert result['entry_time']==rows[1].time.isoformat()
    assert result['entry']>100 and result['exit']<98
    assert result['reason']=='stop' and result['charges']['brokerage']==40


def test_pullback_does_not_assume_intrabar_ordering():
    rows=[bar(0,100,102,99,100)]
    result=simulate(rows,T,dict(direction='DOWN',limit=101,stop=101.5),'wick_pullback',CFG,100000)
    assert result['status']=='ambiguous_entry_bar' and 'net' not in result


def test_missing_first_bar_does_not_fill_at_later_convenient_price():
    result=simulate([bar(2,100,101,99,100)],T,dict(direction='UP',stop=99,limit=99.5),'immediate',CFG,100000)
    assert result['status']=='missing_first_executable_bar'


def test_wick_uses_confirmed_earlier_swing_not_last_candle():
    rows=[bar(0,100,100.2,99.8,100),bar(1,100.1,100.5,100,100.2),
          bar(2,100.2,101,100.1,100.3),bar(3,100.2,100.5,100,100.1),
          bar(4,100.1,100.3,99.9,100),bar(5,100,100.2,99.8,100)]
    setup=wick_setup(rows,'DOWN',CFG)
    assert setup['pivot_time']==rows[2].time.isoformat()
    assert setup['pivot']==101 and setup['limit']==100.95 and setup['stop']>101
    assert wick_setup(rows[:3],'DOWN',CFG) is None


def test_fast_text_is_durable_and_unknown_is_held(tmp_path):
    outbox=FastOutbox(tmp_path/'outbox.db');instrument={'token':'1','symbol':'X-EQ'}
    signal=SimpleNamespace(direction='DOWN',end=T,move_pct=-1)
    sender=Mock(side_effect=TimeoutError)
    with pytest.raises(RuntimeError):outbox.send(instrument,signal,sender)
    assert outbox.send(instrument,signal,sender) is None
    signal.end+=timedelta(minutes=5)
    assert outbox.send(instrument,signal,sender) is None
    assert sender.call_count==1
