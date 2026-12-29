from datetime import datetime, timedelta
from unittest.mock import Mock
import json

import pytest

from driftwatch.detector import Candle
from driftwatch.history import completed_sessions, audit, download
from driftwatch.sessions import IST
from driftwatch.locking import file_lock
from driftwatch.market import HistoricalRateLimit


def rows():
    first=datetime(2026,11,16,9,15,tzinfo=IST)
    return [Candle(first+timedelta(days=d,minutes=5*i),100,101,99,100,1000)
            for d in range(17) if (first+timedelta(days=d)).weekday()<5
            and (first+timedelta(days=d)).day!=24 for i in range(75)]


def test_ten_completed_observed_sessions_skip_current_day_and_borrow_prior_day():
    data=rows();anchor=datetime(2026,12,3,10,tzinfo=IST)
    data+=[Candle(datetime(2026,12,3,9,15,tzinfo=IST),100,101,99,100,1000)]
    days,baseline=completed_sessions(data,anchor)
    assert len(days)==10 and str(days[0])=='2026-11-18' and str(days[-1])=='2026-12-02'
    assert str(baseline)=='2026-11-17'
    assert not any(str(d)=='2026-11-24' for d in days)


def test_audit_reports_missing_opening_without_filling_and_rejects_bad_ohlc():
    data=rows()[:75];day=data[0].time.date();q=audit(data[1:],[day])
    assert q['missing_bars']==1 and q['target_rows']==74 and not q['complete']
    assert '09:15' in q['sessions'][0]['missing_opens'][0]
    with pytest.raises(ValueError,match='Invalid OHLCV'):
        audit([Candle(data[0].time,100,99,98,100,1)],[day])


def test_downloader_caches_real_rows_audits_and_resumes_without_candle_refetch(tmp_path,monkeypatch):
    instruments=[{'token':'1','symbol':'RELIANCE-EQ'},{'token':'2','symbol':'OTHER-EQ'}]
    monkeypatch.setattr('driftwatch.history.cached_universe',lambda *a:instruments)
    monkeypatch.setattr('driftwatch.history.now_ist',lambda:datetime(2026,12,3,9,tzinfo=IST))
    broker=Mock();broker.candles.return_value=rows()
    monkeypatch.setattr('driftwatch.history.Angel',Mock(return_value=broker))
    r=download({'rest_spacing_seconds':2.1},tmp_path,tmp_path/'job')
    assert r['status']=='completed' and r['processed']==2 and r['target_rows']==1500
    assert r['complete_securities']==2 and r['telegram_enabled'] is False
    assert broker.candles.call_count==2
    saved=json.loads((tmp_path/'history/5m/2026-11-18_2026-12-02/candles/1.json').read_text())
    assert len(saved)==825 and saved[0][0].startswith('2026-11-17T09:15')
    broker.candles.reset_mock()
    r=download({'rest_spacing_seconds':2.1},tmp_path,tmp_path/'job',resume=True)
    assert r['cache_hits']==2 and r['status']=='completed'
    broker.candles.assert_not_called()


def test_same_account_collection_lock_prevents_a_second_downloader(tmp_path,monkeypatch):
    monkeypatch.setattr('driftwatch.history.cached_universe',lambda *a:[{'token':'1','symbol':'RELIANCE-EQ'}])
    broker=Mock();monkeypatch.setattr('driftwatch.history.Angel',broker)
    with file_lock(tmp_path/'live/scanner.lock'):
        r=download({'rest_spacing_seconds':2.1},tmp_path,tmp_path/'job')
    assert r['status']=='failed'
    broker.assert_not_called()


def test_throttling_retries_same_stock_and_stop_does_not_claim_coverage(tmp_path,monkeypatch):
    monkeypatch.setattr('driftwatch.history.cached_universe',lambda *a:[{'token':'1','symbol':'RELIANCE-EQ'}])
    broker=Mock();broker.candles.side_effect=HistoricalRateLimit('rate limit')
    monkeypatch.setattr('driftwatch.history.Angel',Mock(return_value=broker))
    job=tmp_path/'job'
    monkeypatch.setattr('driftwatch.history.time.sleep',lambda _: (job/'STOP').touch())
    r=download({'rest_spacing_seconds':2.1},tmp_path,job)
    assert r['status']=='stopped_by_request' and r['processed']==0 and r['target_rows']==0
    assert r['rate_limit_retries']==1 and broker.candles.call_count==1
