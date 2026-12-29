import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from driftwatch.market import select_universe, load_universe
from driftwatch.universe import filter_capitalisations, read_cap_workbook
from driftwatch.angel_chart import validate_chart_text
from driftwatch.locking import historical_lock
from driftwatch.verification import verify_charts
from driftwatch.detector import detect
from driftwatch.replay import load_candles

ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT/'config.json').read_text())


def test_exchange_test_symbols_excluded_at_discovery_and_saved_load(tmp_path):
    rows = [{'token': str(i), 'symbol': s, 'exch_seg': 'NSE', 'instrumenttype': ''}
            for i, s in enumerate(['011NSETEST-EQ', '11NSETEST-EQ', '181NSETEST-EQ', 'SMALL-SM', 'REAL-EQ'])]
    selected = select_universe(rows, CFG['series'])
    assert {r['symbol'] for r in selected.values()} == {'SMALL-SM', 'REAL-EQ'}
    (tmp_path/'universe.json').write_text(json.dumps(rows))
    assert len(load_universe({**CFG, 'min_market_cap_crore': 0}, tmp_path)) == 2


def test_cap_filter_strict_floor_unknown_and_smallcap_inclusion():
    caps = {'as_of': '2026-06-30', 'basis': 'NSE average', 'stocks': {
        'SMALL': {'market_cap_crore': 1000.01, 'cap_category': 'Small Cap'},
        'EDGE': {'market_cap_crore': 1000, 'cap_category': 'Small Cap'},
        'MICRO': {'market_cap_crore': 999.9, 'cap_category': 'Small Cap'}}}
    instruments = {str(i): {'symbol': s+'-EQ', 'token': str(i)} for i, s in enumerate(['SMALL', 'EDGE', 'MICRO', 'UNKNOWN'])}
    selected, excluded = filter_capitalisations(instruments, caps, 1000)
    assert list(selected) == ['0']
    assert selected['0']['market_cap_as_of'] == '2026-06-30'
    assert [r['reason'] for r in excluded].count('missing_market_cap') == 1


def test_official_workbook_uses_nse_column_and_retains_snapshot_date(tmp_path):
    from openpyxl import Workbook
    book = Workbook()
    sheet = book.active
    sheet.append(['Average Market Capitalization of listed companies during the six months ended 30 June 2026'])
    sheet.append(['NSE Symbol', 'NSE 6 month Avg Total Market Cap (Rs. Crs.)', 'Average of All Exchanges (Rs. Cr.)', 'Categorization as per SEBI'])
    sheet.append(['SMALL', 900, 1500, 'Small Cap'])
    path = tmp_path/'caps.xlsx'
    book.save(path)
    data = read_cap_workbook(path)
    assert data['as_of'] == '2026-06-30'
    assert data['stocks']['SMALL']['market_cap_crore'] == 900


@pytest.mark.parametrize('identity,interval,volume,ohlc', [
    ('OTHER NSE', '5m', 'Volume 123', 'O100 H101 L99 C100'),
    ('RELIANCE NSE', '15m', 'Volume 123', 'O100 H101 L99 C100'),
    ('RELIANCE NSE', '5m', 'Indicators', 'O100 H101 L99 C100'),
    ('RELIANCE NSE', '5m', 'Volume', 'Loading...')])
def test_angel_chart_refuses_wrong_or_unloaded_image(identity, interval, volume, ohlc):
    with pytest.raises(RuntimeError):
        validate_chart_text('NSE:RELIANCE', identity, interval, volume, ohlc)


def test_angel_chart_accepts_verified_five_minute_chart_text():
    validate_chart_text('NSE:RELIANCE', 'RELIANCE NSE', '5m', 'Vol 120K', 'O 100 H 101 L 99 C 100')


def test_duplicate_scan_lock_rejects_then_releases(tmp_path):
    with historical_lock(tmp_path):
        with pytest.raises(RuntimeError, match='already running'):
            with historical_lock(tmp_path):
                pytest.fail('Second scan must not start')
    with historical_lock(tmp_path):
        pass


def test_diagnostics_explain_rejection_without_changing_result():
    rows = load_candles(ROOT/'samples/quiet_drift.csv')
    diagnostic = {}
    assert detect(rows, CFG, diagnostic) == detect(rows, CFG)
    assert diagnostic['reason'] == 'signal'
    diagnostic = {}
    assert detect(rows[:10], CFG, diagnostic) is None
    assert diagnostic['reason'] == 'insufficient_history'


def test_chart_verification_prepares_all_before_sending_and_caps_at_three(tmp_path, monkeypatch):
    monkeypatch.setenv('TELEGRAM_BOT_TOKEN', 'fake')
    monkeypatch.setenv('TELEGRAM_CHAT_ID', 'fake')
    instruments = {str(i): {'token': str(i), 'symbol': f'STOCK{i}-EQ', 'chart_symbol': f'NSE:STOCK{i}',
                            'cap_category': category} for i, category in enumerate(['Large Cap', 'Mid Cap', 'Small Cap'])}
    monkeypatch.setattr('driftwatch.verification.load_universe', Mock(return_value=instruments))
    browser = Mock()
    browser.capture.return_value = tmp_path/'chart.png'
    monkeypatch.setattr('driftwatch.verification.AngelChartBrowser', Mock(return_value=Mock(open=Mock(return_value=browser))))
    upload = Mock(return_value=42)
    monkeypatch.setattr('driftwatch.verification.upload_photo', upload)
    result = verify_charts(CFG, tmp_path)
    assert result['telegram_sent'] == 3
    assert upload.call_count == 3
    assert all('no drift signal claimed' in call.args[1] for call in upload.call_args_list)
    browser.capture.side_effect = [tmp_path/'one.png', tmp_path/'two.png', RuntimeError('Wrong chart')]
    upload.reset_mock()
    with pytest.raises(RuntimeError):
        verify_charts(CFG, tmp_path)
    upload.assert_not_called()


def test_explicit_angel_csv_replay_uses_actual_broker_capture_and_labels_source(tmp_path, monkeypatch):
    from driftwatch.replay import replay
    monkeypatch.setenv('TELEGRAM_BOT_TOKEN', 'fake')
    monkeypatch.setenv('TELEGRAM_CHAT_ID', 'fake')
    browser = Mock()
    browser.capture.return_value = tmp_path/'actual-broker.png'
    factory = Mock(return_value=Mock(open=Mock(return_value=browser)))
    monkeypatch.setattr('driftwatch.angel_chart.AngelChartBrowser', factory)
    renderer = Mock(side_effect=AssertionError('Default must not draw candles'))
    monkeypatch.setattr('driftwatch.replay.render_chart', renderer)
    sender = Mock(return_value=10)
    monkeypatch.setattr('driftwatch.replay.send_photo', sender)
    result = replay(ROOT/'samples/quiet_drift.csv', {**CFG, 'chart_source':'angel_browser'}, tmp_path)
    assert result['telegram_sent']
    factory.assert_called_once()
    renderer.assert_not_called()
    browser.close.assert_called_once()
