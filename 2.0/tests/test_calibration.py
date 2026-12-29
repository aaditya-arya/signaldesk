from dataclasses import replace
import json
from pathlib import Path

import pytest

from driftwatch.detector import WindowScorer,wick_pressure
from driftwatch.detector_v3 import WindowScorer as V3Scorer
from test_scoring import drift,CFG

V3=json.loads((Path(__file__).resolve().parents[1]/'configs/scored-v3.json').read_text())


def score(rows, cfg=CFG):
    return WindowScorer(rows,cfg).evaluate(len(rows),len(rows)-20)


def test_uniformly_larger_staircase_is_not_punished_for_sleeping_baseline():
    rows=drift(step=.18,base_body=0)
    old,reason=V3Scorer(rows,V3).evaluate(44,24)
    assert old is None and reason=='consecutive_outliers'
    new,reason=score(rows)
    assert reason=='signal' and new.outlier_count==0
    active=list(rows)
    active[:20]=drift(base_body=.5)[:20]
    same,_=score(active)
    assert new.components==same.components
    assert new.baseline_metrics['median_body_pct'] < same.baseline_metrics['median_body_pct']


@pytest.mark.parametrize('n,expected',[(23,'too_many_outliers'),(24,'signal'),(30,'signal')])
def test_three_isolated_exceptions_only_from_24_bars(n,expected):
    rows=drift(n)
    for i in (24,30,36):
        c=rows[i]
        rows[i]=replace(c,open=c.close-.18,low=c.close-.20)
    signal,reason=score(rows)
    assert reason==expected
    if signal:
        assert signal.outlier_count==3


def test_two_volume_spikes_are_separate_from_body_exceptions_and_can_be_adjacent():
    rows=drift()
    for i in (30,31):
        rows[i]=replace(rows[i],volume=3000)
    signal,reason=score(rows)
    assert reason=='signal' and signal.outlier_count==0
    assert signal.volume_outlier_count==2
    assert signal.components['volume']==15
    rows[32]=replace(rows[32],volume=3000)
    extra,reason=score(rows)
    assert reason=='signal' and extra.volume_outlier_count==3
    assert extra.components['penalty'] > signal.components['penalty']


def test_only_extreme_individual_volume_is_a_hard_volume_rejection():
    rows=drift()
    rows[-1]=replace(rows[-1],volume=5001)
    assert score(rows)==(None,'explosion_candle')
    rows[-1]=replace(rows[-1],volume=5000)
    assert score(rows)[0] is not None


def test_gentle_volume_rise_bonus_is_optional_and_single_spike_cannot_earn_it():
    rows=drift()
    flat,_=score(rows)
    for i in range(24):
        rows[20+i]=replace(rows[20+i],volume=900+15*i)
    rising,_=score(rows)
    assert 0 < rising.components['volume_trend_bonus'] <= CFG['volume_trend_bonus']
    assert flat.components['volume_trend_bonus']==0 and flat.score>=75
    rows=drift()
    rows[-1]=replace(rows[-1],volume=2500)
    assert score(rows)[0].components['volume_trend_bonus']==0


@pytest.mark.parametrize('step',[.02,.20])
def test_widened_rate_band_gets_full_gentleness_credit(step):
    signal,_=score(drift(step=step))
    assert signal.components['gentleness']==pytest.approx(15)


def test_above_max_decay_is_half_credit_at_two_times_max_zero_at_three():
    middle,_=score(drift(step=.4))
    end,_=score(drift(step=.6))
    assert middle.components['gentleness']==pytest.approx(7.5)
    assert end.components['gentleness']==pytest.approx(0,abs=1e-10)


@pytest.mark.parametrize('direction',[1,-1])
def test_wick_pressure_is_mirrored_and_rejection_flags_are_soft(direction):
    rows=drift(direction=direction)
    support,reject=list(rows),list(rows)
    for i in range(20,44):
        c=rows[i]
        lower,upper=min(c.open,c.close),max(c.open,c.close)
        support[i]=replace(c,low=lower-(.10 if direction==1 else .002),high=upper+(.002 if direction==1 else .10))
        reject[i]=replace(c,low=lower-(.002 if direction==1 else .10),high=upper+(.10 if direction==1 else .002))
    good,_=score(support)
    bad,reason=score(reject)
    assert good.wick_pressure>0>bad.wick_pressure
    assert good.components['wick_pressure']>bad.components['wick_pressure']
    assert len(bad.wick_flags)==24 and not good.wick_flags
    assert reason=='signal'  # All flags are advisory/soft, never a new hard rejection.
    assert bad.score < good.score


def test_rejection_wick_exactly_half_is_not_flagged():
    c=replace(drift()[0],open=10,close=11,low=10,high=12)
    assert not wick_pressure([c],1,.5)[1]


def test_baseline_metrics_use_only_preceding_20_candles():
    rows=drift()
    signal,_=score(rows)
    metrics=signal.baseline_metrics
    assert metrics['candles']==20
    assert metrics['start']==rows[0].time.isoformat()
    assert metrics['end']==rows[19].time.isoformat()
    assert metrics['range_pct']>0
    assert 0<=metrics['directional_efficiency']<=1
