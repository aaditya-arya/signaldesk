import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from driftwatch.cycle import run_cycle
from driftwatch.replay import load_candles
from driftwatch.week import packed

ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT/'config.json').read_text())
CFG['chart_source'] = 'angel_browser'  # Explicitly exercise the optional broker adapter.


def prepare(tmp_path, monkeypatch, sample='quiet_drift.csv'):
    monkeypatch.setenv('TELEGRAM_BOT_TOKEN', 'fake')
    monkeypatch.setenv('TELEGRAM_CHAT_ID', 'fake')
    instrument = {'token': '123', 'symbol': 'AEROFLEX-EQ', 'chart_symbol': 'NSE:AEROFLEX'}
    monkeypatch.setattr('driftwatch.cycle.load_universe', Mock(return_value={'123': instrument}))
    folder = tmp_path/'week/2026-11-16_2026-11-20/candles'
    folder.mkdir(parents=True)
    (folder/'123.json').write_text(json.dumps(packed(load_candles(ROOT/'samples'/sample))))
    browser = Mock()
    browser.capture.return_value = tmp_path/'actual-browser.png'
    factory = Mock(return_value=Mock(open=Mock(return_value=browser)))
    monkeypatch.setattr('driftwatch.cycle.AngelChartBrowser', factory)
    sender = Mock(return_value=7)
    monkeypatch.setattr('driftwatch.cycle.upload_photo', sender)
    return browser, factory, sender


def test_real_detector_to_browser_to_photo_dispatch_is_historical_and_capped(tmp_path, monkeypatch):
    browser, factory, sender = prepare(tmp_path, monkeypatch)
    report = run_cycle(CFG, tmp_path)
    assert report['status'] == 'delivered'
    assert report['telegram_sent'] and report['message_id'] == 7
    sender.assert_called_once()
    assert sender.call_args.args[0] == tmp_path/'actual-browser.png'
    assert sender.call_args.args[1].startswith('END-TO-END HISTORICAL TEST - not a live alert')
    assert 'CURRENT VIEW' in sender.call_args.args[1]
    browser.setup.assert_called_once()
    browser.close.assert_called_once()


def test_cycle_noise_sends_nothing_and_does_not_open_browser(tmp_path, monkeypatch):
    browser, factory, sender = prepare(tmp_path, monkeypatch, 'noise.csv')
    assert run_cycle(CFG, tmp_path)['status'] == 'no_signal'
    factory.assert_not_called()
    sender.assert_not_called()


def test_cycle_bad_chart_cannot_upload_and_records_failure(tmp_path, monkeypatch):
    browser, factory, sender = prepare(tmp_path, monkeypatch)
    browser.capture.side_effect = RuntimeError('unverified ticker')
    with pytest.raises(RuntimeError):
        run_cycle(CFG, tmp_path)
    sender.assert_not_called()
    report = json.loads(next(tmp_path.glob('cycle-test-*.json')).read_text())
    assert report['status'] == 'failed_before_delivery'
    assert not report['telegram_sent']


def test_explicit_temporary_chart_uses_same_candles_without_browser(tmp_path, monkeypatch):
    browser, factory, sender = prepare(tmp_path, monkeypatch)
    renderer = Mock()
    monkeypatch.setattr('driftwatch.cycle.render_chart', renderer)
    report = run_cycle(CFG, tmp_path, temporary_chart=True)
    factory.assert_not_called()
    renderer.assert_called_once()
    assert report['status'] == 'delivered'
    assert report['temporary_chart']
    sender.assert_called_once()
    caption = sender.call_args.args[1]
    assert 'TEMPORARY LOCAL CHART' in caption
    assert 'Not an Angel web screenshot' in caption
    assert 'CURRENT VIEW' not in caption


def test_temporary_image_failure_never_sends(tmp_path, monkeypatch):
    browser, factory, sender = prepare(tmp_path, monkeypatch)
    monkeypatch.setattr('driftwatch.cycle.render_chart', Mock(side_effect=RuntimeError('renderer failed')))
    with pytest.raises(RuntimeError):
        run_cycle(CFG, tmp_path, temporary_chart=True)
    factory.assert_not_called()
    sender.assert_not_called()
