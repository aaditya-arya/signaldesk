"""Delivery must stay opt-in, confirmed, and separate from the dry-run."""
from datetime import datetime
from pathlib import Path
from threading import Event
from unittest.mock import Mock

import pytest

import main
from driftwatch.delivery import send_photo
from driftwatch.market import IST
from driftwatch.replay import first_signal, load_candles, replay

ROOT = Path(__file__).resolve().parents[1]


def test_fast_confirmed_text_does_not_wait_for_chart(tmp_path,monkeypatch):
    cfg={**main.load_config(),'chart_source':'tradingview','fast_text_alerts':True}
    signal=Mock(end=datetime(2026,11,23,15,30,tzinfo=IST),direction='UP',move_pct=1)
    done=Event();events=[]
    monkeypatch.setattr(main,'now_ist',lambda:datetime(2026,11,23,16 if done.is_set() else 15,0 if done.is_set() else 30,10,tzinfo=IST))
    monkeypatch.setattr(main,'Angel',Mock(return_value=Mock(candles=Mock(return_value=['rows']))))
    monkeypatch.setattr(main,'CandleBook',Mock(return_value=Mock(completed=Mock(return_value={'1':['rows']}),history={})))
    monkeypatch.setattr(main,'Streams',Mock(return_value=Mock(threads=[],seen=set())))
    state=Mock(eligible=Mock(return_value=True));state.mark.side_effect=lambda *a:done.set()
    monkeypatch.setattr(main,'AlertState',Mock(return_value=state))
    monkeypatch.setattr(main,'detect',Mock(return_value=signal))
    monkeypatch.setattr(main,'upload_text',Mock(side_effect=lambda text:events.append('text') or 321))
    def chart():
        assert 'text' in events
        raise RuntimeError('Chart unavailable')
    monkeypatch.setattr(main,'ChartBrowser',Mock(side_effect=lambda *a:chart()))
    main.run(cfg,{'1':{'token':'1','coverage':'stream','symbol':'X-EQ'}},tmp_path,False,
             on_confirmed=lambda *a:events.append('confirmed'))
    assert events[:2]==['confirmed','text']
    state.mark.assert_called_once_with('1',signal)


@pytest.mark.parametrize('dry_run', [True, False])
def test_final_session_bar_confirmation_and_optional_photo(tmp_path, monkeypatch, dry_run):
    cfg = {**main.load_config(), 'chart_source': 'tradingview', 'fast_text_alerts': False}
    signal = Mock(end=datetime(2026, 11, 23, 15, 30, tzinfo=IST),
                  direction='UP', move_pct=1)
    rows = ['broker rows']
    done = Event()
    events = []
    monkeypatch.setattr(main, 'now_ist', lambda: datetime(2026, 11, 23, 16 if done.is_set() else 15,
                                                        0 if done.is_set() else 30, 10, tzinfo=IST))
    monkeypatch.setattr(main, 'Angel', Mock(return_value=Mock(candles=Mock(return_value=rows))))
    book = Mock(completed=Mock(return_value={'1': rows}), history={})
    monkeypatch.setattr(main, 'CandleBook', Mock(return_value=book))
    monkeypatch.setattr(main, 'Streams', Mock(return_value=Mock(threads=[], seen=set())))
    state = Mock(eligible=Mock(return_value=True))
    state.mark.side_effect = lambda *args: done.set()
    monkeypatch.setattr(main, 'AlertState', Mock(return_value=state))
    monkeypatch.setattr(main, 'detect', lambda *args: signal)
    browser = Mock(capture=Mock(side_effect=lambda *args: events.append('capture') or tmp_path/'chart.png'))
    factory = Mock(return_value=Mock(open=Mock(return_value=browser)))
    monkeypatch.setattr(main, 'ChartBrowser', factory)

    def send(*args):
        events.append('send')
        state.mark('1', signal)
        return 123

    sender = Mock(side_effect=send)
    monkeypatch.setattr(main, 'send_and_record', sender)
    confirmed = Mock(side_effect=lambda *args: events.append('confirmed'))
    delivered = Mock()
    main.run(cfg, {'1': {'coverage':'stream', 'symbol':'TEST-EQ'}}, tmp_path, dry_run,
             on_confirmed=confirmed, on_delivered=delivered)
    confirmed.assert_called_once_with('1', signal, rows)
    if dry_run:
        factory.assert_not_called()
        sender.assert_not_called()
        delivered.assert_not_called()
    else:
        assert events == ['confirmed', 'capture', 'send']
        delivered.assert_called_once_with('1', signal, 123)
        browser.close.assert_called_once()


def test_live_test_caption_names_actual_data_and_delayed_image(monkeypatch):
    cfg = {**main.load_config(), 'test_alerts': True}
    signal = first_signal(load_candles(ROOT/'samples/quiet_drift.csv'), cfg)
    sender = Mock(return_value=123)
    monkeypatch.setattr('driftwatch.delivery.upload_photo', sender)
    send_photo(Path('unused.png'), {'symbol':'TEST-EQ', 'chart_delay':'15 min delayed'}, signal, cfg)
    caption = sender.call_args.args[1]
    assert caption.startswith('LIVE TEST')
    assert '15 min delayed' in caption
    assert 'TradingView current view' in caption
    assert 'score' not in caption.lower()
    assert len(caption) <= 240


def test_tradingview_replay_uses_browser_and_never_angel_login(tmp_path, monkeypatch):
    cfg = {**main.load_config(), 'chart_source':'tradingview'}
    browser = Mock(capture=Mock(return_value=tmp_path/'chart.png'))
    factory = Mock(return_value=Mock(open=Mock(return_value=browser)))
    monkeypatch.setattr('driftwatch.delivery.ChartBrowser', factory)
    angel = Mock(side_effect=AssertionError('Angel web chart must not open'))
    monkeypatch.setattr('driftwatch.angel_chart.AngelChartBrowser', angel)
    monkeypatch.setattr('driftwatch.replay.render_chart', Mock(side_effect=AssertionError('No local chart')))
    result = replay(ROOT/'samples/quiet_drift.csv', cfg, tmp_path, capture_only=True)
    assert result['status'] == 'captured'
    assert not result['telegram_sent']
    browser.close.assert_called_once()
    angel.assert_not_called()


def test_cycle_honours_tradingview_without_manual_angel_setup(tmp_path, monkeypatch):
    from tests.test_cycle import prepare
    from driftwatch.cycle import run_cycle
    _, angel, sender = prepare(tmp_path, monkeypatch)
    browser = Mock(capture=Mock(return_value=tmp_path/'tradingview.png'))
    factory = Mock(return_value=Mock(open=Mock(return_value=browser)))
    monkeypatch.setattr('driftwatch.cycle.ChartBrowser', factory)
    report = run_cycle({**main.load_config(), 'chart_source':'tradingview'}, tmp_path)
    assert report['status'] == 'delivered'
    angel.assert_not_called()
    browser.setup.assert_not_called()
    browser.close.assert_called_once()
    assert 'TradingView CURRENT VIEW' in sender.call_args.args[1]
