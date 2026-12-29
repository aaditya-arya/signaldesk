from collections import deque
from datetime import datetime
from threading import Lock
from unittest.mock import Mock

import pytest

from driftwatch.market import Angel,HistoricalRateLimit,IST


def test_rate_limit_stops_shared_client_from_repeating_requests_during_backoff(monkeypatch):
    broker=Angel.__new__(Angel)
    broker.cfg={'rest_spacing_seconds':0}
    broker.lock=Lock();broker.last_request=0;broker.request_times=deque()
    broker.api=Mock()
    broker.api.getCandleData.return_value={'status':False,'message':'Rate limit exceeded'}
    monkeypatch.setattr('driftwatch.market.time.sleep',lambda _:None)
    stamp=datetime(2026,11,23,10,tzinfo=IST)
    with pytest.raises(HistoricalRateLimit):
        broker.candles('1',stamp)
    with pytest.raises(HistoricalRateLimit,match='shared backoff'):
        broker.candles('2',stamp)
    assert broker.api.getCandleData.call_count==1
