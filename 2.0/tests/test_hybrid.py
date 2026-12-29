import json
from dataclasses import replace
from pathlib import Path

import pytest

from driftwatch.detector import WindowScorer
from driftwatch.detector_v4 import WindowScorer as LocalScorer
from test_scoring import drift,CFG

V4=json.loads((Path(__file__).resolve().parents[1]/'configs/scored-v4.json').read_text())


def evaluate(rows, cfg=CFG):
    return WindowScorer(rows,cfg).evaluate(len(rows),len(rows)-20)


def fat(rows, indexes):
    for i in indexes:
        c=rows[i]
        rows[i]=replace(c,open=c.close-.22,low=c.close-.24)
    return rows


def test_active_baseline_can_rescue_a_quieter_pattern_with_neighbour_variation():
    rows=fat(drift(base_body=.30),(30,31,32))
    assert LocalScorer(rows,V4).evaluate(44,24)[0] is None
    signal,reason=evaluate(rows)
    assert reason=='signal' and signal.outlier_count==0
    assert signal.guard_limits['body_effective']>=signal.guard_limits['body_baseline']
    assert signal.guard_limits['body_effective']>=signal.guard_limits['body_local']


def test_calm_baseline_can_also_use_a_firmer_pattern_local_limit():
    signal,reason=evaluate(drift(step=.18,base_body=0))
    assert reason=='signal' and signal.outlier_count==0
    assert signal.guard_limits['body_effective']>=signal.guard_limits['body_local']


def test_one_adjacent_pair_is_allowed_with_an_isolated_exception():
    signal,reason=evaluate(fat(drift(),(25,26,35)))
    assert reason=='signal' and signal.adjacent_outlier_pairs==1
    assert signal.outlier_count==3


@pytest.mark.parametrize('indexes,reason',[
    ((25,26,27),'three_consecutive_outliers'),
    ((25,26,35,36),'multiple_outlier_pairs'),
    ((24,28,32,36),'too_many_outliers'),
])
def test_triples_second_pair_and_excess_isolated_exceptions_still_reject(indexes,reason):
    assert evaluate(fat(drift(),indexes))==(None,reason)


def test_pair_can_be_disabled_and_explosions_are_still_unconditional():
    assert evaluate(fat(drift(),(25,26)),{**CFG,'max_adjacent_outlier_pairs':0})[1]=='multiple_outlier_pairs'
    rows=drift();rows[-1]=replace(rows[-1],volume=5001)
    assert evaluate(rows)[1]=='explosion_candle'
