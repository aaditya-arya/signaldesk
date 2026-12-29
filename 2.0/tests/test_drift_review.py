from datetime import datetime,timedelta
import importlib.util
from pathlib import Path
import pytest
from driftwatch.cutoff_evaluation import evaluate,prediction
from main import load_config

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('drift_review_builder',ROOT/'tools/build_drift_review.py')
builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)


def test_gap_report_distinguishes_missing_from_future():
    day='2026-12-03';rows=[[day+'T09:15:00+05:30',100,101,99,100,100]]
    result=builder.coverage(rows,day,day+'T09:30:00+05:30')
    assert [s[11:16] for s in result['missing_before_cutoff']]==['09:20','09:25']
    assert len(result['unavailable_later'])==72
    assert rows[0][0][11:16]=='09:15'


def test_merge_keeps_full_session_and_provider_overrides_local_context():
    before=[['2026-12-03T09:15:00+05:30',1],['2026-12-03T09:20:00+05:30',2]]
    after=[['2026-12-03T09:20:00+05:30',3],['2026-12-03T15:25:00+05:30',4]]
    assert builder.merge_rows(before,after)==[before[0],after[0],after[1]]


def test_prediction_hides_later_candles():
    from test_scoring import drift
    rows=[[c.time.isoformat(),c.open,c.high,c.low,c.close,c.volume] for c in drift()]
    cutoff=(datetime.fromisoformat(rows[-1][0])+timedelta(minutes=5)).isoformat()
    expected=prediction(rows,cutoff,load_config())
    future=[cutoff,100,99999,1,99999,100000]
    assert prediction(rows+[future],cutoff,load_config())==expected
    assert expected['label']=='ongoing_up'


def test_evaluation_six_categories_and_exclusions():
    cases=[dict(id=str(i),symbol='X',cutoff='2026-12-03T11:00:00+05:30',prediction={'label':p})
           for i,p in enumerate(['ongoing_up','ongoing_down','no_signal','no_signal','ongoing_up','ongoing_down'])]
    dataset={'dataset_id':'abc','cases':cases}
    labels=['ongoing_up','sideways_or_chop','ongoing_down','ended_or_reversed','unsure','ongoing_down']
    answers={'dataset_id':'abc','format_version':2,'labels':[dict(id=str(i),label=l,hindsight=i==5) for i,l in enumerate(labels)]}
    result=evaluate(dataset,answers)
    assert result['counts']==dict(tp=1,fp=1,fn=1,tn=1,direction_correct=1,direction_wrong=0,unsure=1,unlabelled=0,hindsight=1,unavailable=0)
    assert result['precision']==result['recall']==.5
    answers['dataset_id']='different'
    with pytest.raises(ValueError,match='different'):evaluate(dataset,answers)


def test_direction_mismatch_is_reported_separately():
    dataset={'dataset_id':'a','cases':[dict(id='1',symbol='X',cutoff='x',prediction={'label':'ongoing_down'})]}
    result=evaluate(dataset,dict(dataset_id='a',format_version=2,labels=[dict(id='1',label='ongoing_up')]))
    assert result['counts']['direction_wrong']==1 and result['direction_accuracy']==0


def test_missing_baseline_is_not_a_false_negative_or_true_negative():
    cfg=load_config()
    case=dict(id='1',symbol='X',cutoff='2026-12-03T10:45:00+05:30',context=[],
              detected_at=None,prediction={'label':'no_signal'})
    dataset=dict(dataset_id='a',settings=cfg,cases=[case],review_type='diagnostic_marked')
    answers=dict(dataset_id='a',format_version=2,labels=[dict(id='1',label='ongoing_up')])
    result=evaluate(dataset,answers)
    assert result['counts']['insufficient_history']==1
    assert result['counts']['fn']==result['counts']['tn']==0
    assert result['recall'] is None
