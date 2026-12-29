from unittest.mock import Mock

import pytest

from driftwatch.angel_chart import AngelChartBrowser
from driftwatch.delivery import upload_text


def test_setup_never_submits_web_login_or_requests_otp(tmp_path, monkeypatch):
    load_env = Mock(side_effect=AssertionError('Web setup must not read login credentials'))
    monkeypatch.setattr('dotenv.load_dotenv', load_env)
    monkeypatch.setattr('builtins.input', Mock(return_value=''))
    browser = AngelChartBrowser({'angel_chart_url': 'https://www.angelone.in/trade/tradeone/chart'}, tmp_path)
    browser.page = Mock(url='https://www.angelone.in/trade/tradeone/chart')
    browser.capture = Mock(return_value=tmp_path/'preview.png')
    assert browser.setup() == tmp_path/'preview.png'
    browser.page.locator.assert_not_called()
    browser.page.get_by_text.assert_not_called()
    load_env.assert_not_called()


def test_capture_stops_at_login_without_clicking_or_resending_otp(tmp_path):
    browser = AngelChartBrowser({}, tmp_path)
    browser.page = Mock()
    browser.page.get_by_text.return_value.count.return_value = 1
    browser.page.get_by_text.return_value.first.is_visible.return_value = True
    with pytest.raises(RuntimeError, match='signed out'):
        browser.chart_frame()
    browser.page.get_by_text.return_value.click.assert_not_called()
    browser.page.get_by_text.return_value.first.click.assert_not_called()
    browser.page.locator.assert_not_called()


def test_text_alert_requires_telegram_ack_and_hides_request_credentials(monkeypatch):
    monkeypatch.setenv('TELEGRAM_BOT_TOKEN', 'secret-test-token')
    monkeypatch.setenv('TELEGRAM_CHAT_ID', 'private-chat')
    response = Mock(ok=True)
    response.json.return_value = {'ok': True, 'result': {'message_id': 123}}
    post = Mock(return_value=response)
    monkeypatch.setattr('requests.post', post)
    assert upload_text('BACKTEST TEST') == 123
    response.ok = False
    response.status_code = 403
    response.json.return_value = {'ok': False, 'error_code': 403}
    with pytest.raises(RuntimeError) as error:
        upload_text('BACKTEST TEST')
    assert 'secret-test-token' not in str(error.value)
