import csv
from datetime import datetime
from unittest.mock import Mock

import pytest

from driftwatch.check_angel import check_angel
from driftwatch.detector import Candle
from driftwatch.market import IST


def setup_broker(monkeypatch, rows):
    broker = Mock()
    broker.candles.return_value = rows
    factory = Mock(return_value=broker)
    monkeypatch.setattr('driftwatch.check_angel.Angel', factory)
    monkeypatch.setattr('driftwatch.check_angel.discover', lambda *_: {
        '123': {'token': '123', 'symbol': 'RELIANCE-EQ', 'chart_symbol': 'NSE:RELIANCE'}})
    return broker


def test_broker_check_exports_actual_adapter_data(tmp_path, monkeypatch):
    rows = [Candle(datetime(2026, 11, 20, 15, 20, tzinfo=IST), 100, 102, 99, 101, 400)]
    broker = setup_broker(monkeypatch, rows)
    path = check_angel({}, tmp_path, 'NSE:RELIANCE')
    broker.candles.assert_called_once_with('123')
    with path.open() as source:
        saved = list(csv.DictReader(source))
    assert saved[0]['close'] == '101'
    assert saved[0]['timestamp'] == rows[0].time.isoformat()


def test_empty_history_does_not_report_pass(tmp_path, monkeypatch):
    setup_broker(monkeypatch, [])
    with pytest.raises(RuntimeError, match='no historical candles'):
        check_angel({}, tmp_path, 'NSE:RELIANCE')


def test_unknown_symbol_does_not_fetch_candles(tmp_path, monkeypatch):
    broker = setup_broker(monkeypatch, [])
    with pytest.raises(ValueError, match='not found'):
        check_angel({}, tmp_path, 'NSE:UNKNOWN')
    broker.candles.assert_not_called()
