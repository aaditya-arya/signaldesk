from datetime import datetime, timedelta
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('cutoff_labels', ROOT/'tools/prepare_cutoff_labels.py')
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)


def candles(count=60):
    start = datetime.fromisoformat('2026-11-23T09:15:00+05:30')
    return [[(start+timedelta(minutes=5*i)).isoformat(), 100+i*.1, 100.2+i*.1,
             99.9+i*.1, 100.1+i*.1, 1000] for i in range(count)]


def test_cutoff_uses_only_completed_bars_and_rejects_a_missing_final_bar():
    rows = candles()
    cutoff = '2026-11-23T12:15:00+05:30'
    selected = review.trim(rows, cutoff)
    assert len(selected) == 36
    assert selected[-1][0] == '2026-11-23T12:10:00+05:30'
    assert review.trim(rows[:36], cutoff) == selected
    with pytest.raises(ValueError, match='closes at cutoff'):
        review.trim(rows[:35], cutoff)
    rows[10][0] = rows[9][0]
    with pytest.raises(ValueError, match='duplicate'):
        review.trim(rows, cutoff)


def test_price_sampling_is_independent_of_volume_and_does_not_label_truth():
    a = candles(24)
    b = [r[:5]+[r[5]*(i+1)*100] for i,r in enumerate(a)]
    assert review.strata(a) == review.strata(b)
    assert 'distributed_up_proxy' in review.strata(a)
    assert 'ordinary_sample' in review.strata(a)


def test_non_session_bars_are_not_treated_as_valid_controls():
    rows = candles(1)
    rows[0][0] = '2026-11-23T09:10:00+05:30'
    with pytest.raises(ValueError, match='outside regular'):
        review.trim(rows, '2026-11-23T09:15:00+05:30')


def test_generated_pack_has_no_future_score_volume_or_holdout_in_page():
    # Verify the actual prepared artifact as well as its production helper.
    folder = ROOT/'runtime/cutoff-review/2026-11-24'
    if not (folder/'dataset.json').exists():
        pytest.skip('Local real-candle artifact is not committed')
    data = review.read(folder/'dataset.json')
    train = [c for c in data['cases'] if c['split']=='train']
    holdout = [c for c in data['cases'] if c['split']=='holdout']
    assert holdout
    assert not ({c['symbol'] for c in train} & {c['symbol'] for c in holdout})
    page = (folder/'index.html').read_text(encoding='utf-8')
    payload = page.split('const data=',1)[1].split(';\ndocument.',1)[0]
    public = json.loads(payload)
    assert len(public['cases']) == len(train)
    for c in public['cases']:
        assert set(c) == {'id','symbol','cutoff','candles'}
        assert all(len(r)==5 for r in c['candles'])
        assert all(datetime.fromisoformat(r[0])+timedelta(minutes=5) <= datetime.fromisoformat(c['cutoff'])
                   for r in c['candles'])
    assert not any(c['id'] in payload for c in holdout)
    assert data['volume_role'] == 'ignored_for_human_pattern_labels'


def test_frozen_dataset_cannot_be_overwritten(tmp_path):
    review.save(tmp_path/'dataset.json', {'frozen': True})
    with pytest.raises(ValueError, match='Frozen pack'):
        review.build(tmp_path, tmp_path)
    assert review.read(tmp_path/'dataset.json') == {'frozen': True}
