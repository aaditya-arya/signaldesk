from datetime import datetime, timezone

import pytest

from tools import monday_market_validation as monday


def test_one_time_diagnostic_rejects_wrong_day_without_provider_call(monkeypatch):
    monkeypatch.setattr(monday, '_broker', lambda *args: pytest.fail('broker called'))
    with pytest.raises(RuntimeError, match='restricted'):
        monday.run(datetime(2026,12,27,3,15,tzinfo=timezone.utc))


def test_scheduled_phases_are_reported_without_orders_or_alerts(monkeypatch,tmp_path):
    monkeypatch.setattr(monday, 'OUT', tmp_path)
    monkeypatch.setattr(monday, '_endpoint', lambda path: {'status':'running','mode':'unified',
                                                        'version':{'backend_loaded_id':'fixture'}})
    monkeypatch.setattr(monday, '_persisted', lambda now: {'mcx':{},'research_intraday_candle_latest':None})
    calls=[]
    monkeypatch.setattr(monday, '_broker', lambda phase,now: calls.append(phase) or {'authentication':{'status':'fixture'}})
    for hour, minute, expected in ((3,15,'0845'),(3,35,'0905'),(3,50,'0920'),(4,30,'1000')):
        result=monday.run(datetime(2026,12,28,hour,minute,tzinfo=timezone.utc))
        assert result['phase']==expected
    assert calls==['0845','0905','0920']
    assert (tmp_path/'CONSOLIDATED.json').is_file()
