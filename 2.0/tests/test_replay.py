import json
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests

from driftwatch.replay import first_signal, load_candles, replay
from driftwatch.delivery import send_photo, upload_photo

ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT/'config.json').read_text())
CFG.update(min_market_cap_crore=0, chart_source='local_diagnostic')


def test_shipped_examples_match_expected_outcomes():
    drift = load_candles(ROOT/'samples/quiet_drift.csv')
    noise = load_candles(ROOT/'samples/noise.csv')
    signal = first_signal(drift, CFG)
    assert signal.direction == 'UP'
    assert signal.move_pct == pytest.approx(.45)
    assert first_signal(noise, CFG) is None


def test_noise_opens_no_browser_and_sends_nothing(tmp_path, monkeypatch):
    browser, sender = Mock(), Mock()
    monkeypatch.setattr('driftwatch.replay.render_chart', browser)
    monkeypatch.setattr('driftwatch.replay.send_photo', sender)
    result = replay(ROOT/'samples/noise.csv', CFG, tmp_path)
    assert result['status'] == 'no_signal'
    browser.assert_not_called()
    sender.assert_not_called()


def test_drift_dry_run_does_not_need_credentials_or_browser(tmp_path, monkeypatch):
    browser, sender = Mock(), Mock()
    monkeypatch.setattr('driftwatch.replay.render_chart', browser)
    monkeypatch.setattr('driftwatch.replay.send_photo', sender)
    result = replay(ROOT/'samples/quiet_drift.csv', CFG, tmp_path, dry_run=True)
    assert result['status'] == 'detected'
    assert not result['telegram_sent']
    browser.assert_not_called()
    sender.assert_not_called()


def test_capture_only_does_not_send_or_need_telegram(tmp_path, monkeypatch):
    browser, sender = Mock(), Mock()
    browser.return_value = tmp_path/'chart.png'
    factory = browser
    monkeypatch.setattr('driftwatch.replay.render_chart', factory)
    monkeypatch.setattr('driftwatch.replay.send_photo', sender)
    result = replay(ROOT/'samples/quiet_drift.csv', CFG, tmp_path, capture_only=True)
    assert result['status'] == 'captured'
    assert not result['telegram_sent']
    browser.assert_called_once()
    sender.assert_not_called()


def test_drift_capture_and_delivery_together_are_labelled_replay(tmp_path, monkeypatch):
    # Only the chart renderer and Telegram boundaries are mocked.
    # Actual CSV loading, walk-forward detection, dispatch and report writing run.
    browser = Mock()
    browser.return_value = tmp_path/'test.png'
    factory = browser
    sender = Mock(return_value=1234)
    monkeypatch.setattr('driftwatch.replay.render_chart', factory)
    monkeypatch.setattr('driftwatch.replay.send_photo', sender)
    monkeypatch.setenv('TELEGRAM_BOT_TOKEN', 'fake-test-token')
    monkeypatch.setenv('TELEGRAM_CHAT_ID', 'fake-test-chat')
    result = replay(ROOT/'samples/quiet_drift.csv', CFG, tmp_path)
    assert result['telegram_sent'] and result['message_id'] == 1234
    assert sender.call_args.args[1]['signal_source'] == 'replay'
    assert browser.call_args.args[1]['chart_symbol'] == 'NSE:RELIANCE'
    assert json.loads((tmp_path/'replay-quiet_drift.json').read_text())['status'] == 'delivered'


def test_capture_failure_never_calls_telegram(tmp_path, monkeypatch):
    browser, sender = Mock(), Mock()
    browser.side_effect = RuntimeError('chart failed')
    factory = browser
    monkeypatch.setattr('driftwatch.replay.render_chart', factory)
    monkeypatch.setattr('driftwatch.replay.send_photo', sender)
    monkeypatch.setenv('TELEGRAM_BOT_TOKEN', 'fake-test-token')
    monkeypatch.setenv('TELEGRAM_CHAT_ID', 'fake-test-chat')
    with pytest.raises(RuntimeError, match='chart failed'):
        replay(ROOT/'samples/quiet_drift.csv', CFG, tmp_path)
    sender.assert_not_called()
    assert not json.loads((tmp_path/'replay-quiet_drift.json').read_text())['telegram_sent']


def test_replay_caption_cannot_be_confused_with_angel_signal(monkeypatch):
    sender = Mock(return_value=10)
    monkeypatch.setattr('driftwatch.delivery.upload_photo', sender)
    signal = first_signal(load_candles(ROOT/'samples/quiet_drift.csv'), CFG)
    send_photo(Path('unused.png'), {'symbol': 'NSE:RELIANCE', 'signal_source': 'replay'}, signal, CFG)
    caption = sender.call_args.args[1]
    assert caption.startswith('REPLAY TEST - not a live signal')
    assert 'NOT the CSV candles' in caption
    assert 'Signal: Angel One' not in caption
    assert len(caption) <= 1024


@pytest.mark.parametrize('bad_row', [
    '2026-11-20T09:15:00+05:30,100,99,98,100,1000',
    '2026-11-20T09:16:00+05:30,100,101,99,100,1000',
    '2026-11-20T09:15:00+05:30,100,101,99,100,nan',
])
def test_bad_csv_is_rejected_with_row_number(tmp_path, bad_row):
    path = tmp_path/'bad.csv'
    path.write_text('timestamp,open,high,low,close,volume\n'+bad_row+'\n')
    with pytest.raises(ValueError, match='row 2'):
        load_candles(path)


def test_duplicate_timestamp_rejected(tmp_path):
    path = tmp_path/'duplicate.csv'
    row = '2026-11-20T09:15:00+05:30,100,101,99,100,1000\n'
    path.write_text('timestamp,open,high,low,close,volume\n'+row+row)
    with pytest.raises(ValueError, match='strictly increasing'):
        load_candles(path)


def test_telegram_transport_and_rejection_errors_do_not_expose_token(tmp_path, monkeypatch):
    path = tmp_path/'test.png'
    path.write_bytes(b'fake-photo-for-mocked-upload')
    monkeypatch.setenv('TELEGRAM_BOT_TOKEN', 'do-not-print-me')
    monkeypatch.setenv('TELEGRAM_CHAT_ID', 'fake-chat')
    post = Mock(side_effect=requests.Timeout('secret-url-do-not-print-me'))
    monkeypatch.setattr('requests.post', post)
    with pytest.raises(RuntimeError) as error:
        upload_photo(path, 'TEST')
    assert 'do-not-print-me' not in str(error.value)
    post.side_effect = None
    post.return_value.ok = False
    post.return_value.json.return_value = {'ok': False, 'error_code': 403}
    with pytest.raises(RuntimeError, match='403'):
        upload_photo(path, 'TEST')
