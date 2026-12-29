import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from driftwatch.review import metrics,evaluate_labels,choose_cases,build_review
from driftwatch.backtest import score_cached
from driftwatch.week import packed
from driftwatch.replay import load_candles

ROOT=Path(__file__).resolve().parents[1]
CFG=json.loads((ROOT/'config.json').read_text())


def test_precision_recall_use_human_truth_not_predictions_as_labels():
    measured=metrics([(True,True),(False,True),(True,False),(False,False)])
    assert measured['tp']==measured['fp']==measured['fn']==measured['tn']==1
    assert measured['precision']==measured['recall']==.5
    assert metrics([])['precision'] is None
    assert metrics([])['recall'] is None


def dataset(tmp_path):
    cases=[]
    for sample,case_id,split in [('quiet_drift.csv','yes','train'),('noise.csv','no','holdout')]:
        cases.append(dict(id=case_id,context=packed(load_candles(ROOT/'samples'/sample)),split=split))
    path=tmp_path/'dataset.json'
    path.write_text(json.dumps(dict(dataset_id='frozen',settings=CFG,cases=cases)))
    return path


def test_unlabelled_and_unsure_cases_never_create_fake_metrics(tmp_path):
    path=dataset(tmp_path)
    labels=tmp_path/'labels.json'
    labels.write_text(json.dumps(dict(dataset_id='frozen',labels=[{'id':'yes','label':None},{'id':'no','label':'unsure'}])))
    result=evaluate_labels(labels,tmp_path,path)
    assert result['status']=='needs_labels'
    assert result['labelled']==0
    assert len(result['grid'])==12
    assert all(row['train']['precision'] is None and row['holdout']['recall'] is None for row in result['grid'])


def test_labelled_grid_keeps_holdout_separate_and_checks_fingerprint(tmp_path):
    path=dataset(tmp_path)
    labels=tmp_path/'labels.json'
    labels.write_text(json.dumps(dict(dataset_id='frozen',labels=[{'id':'yes','label':'match'},{'id':'no','label':'no_match'}])))
    result=evaluate_labels(labels,tmp_path,path)
    assert result['labelled']==2
    assert not result['target_20_each_met']
    assert all(row['train']['count']==1 and row['holdout']['count']==1 for row in result['grid'])
    labels.write_text(json.dumps(dict(dataset_id='wrong',labels=[])))
    with pytest.raises(ValueError,match='fingerprint'):
        evaluate_labels(labels,tmp_path,path)


def test_review_selection_balances_both_directions_without_duplicate_stock_days():
    pool=[dict(token=str(i),symbol='STOCK'+str(i),day='2026-11-20',end_index=44,end='2026-11-20T12:55:00+05:30',
               window=24,score=90 if kind=='candidate' else 65,direction='UP' if i%2 else 'DOWN',kind=kind)
          for i in range(100) for kind in ('candidate','borderline','guard_rejected')]
    cases=choose_cases(pool)
    assert len(cases)==40
    assert len({(c['token'],c['day']) for c in cases})==40
    assert sum(c['kind']=='candidate' for c in cases)==20
    assert sum(c['kind']=='candidate' and c['direction']=='UP' for c in cases)==10


def test_cache_worker_runs_offline_and_compares_both_detectors(tmp_path):
    path=tmp_path/'123.json'
    path.write_text(json.dumps(packed(load_candles(ROOT/'samples/quiet_drift.csv'))))
    legacy=json.loads((ROOT/'configs/legacy-strict.json').read_text())
    result=score_cached(({'token':'123','symbol':'SMALL-EQ'},str(path),CFG,['2026-11-20'],legacy))
    assert len(result['signals'])==1
    assert len(result['legacy_signals'])==1
    assert result['signals'][0]['score']>=75
    assert result['first_day_baseline_rows']==0
