from datetime import date
from tools.run_commodities import select_contracts


def test_nearest_unexpired_futures_only():
    def row(token, expiry, **extra):
        return dict(token=token,expiry=expiry,exch_seg='MCX',instrumenttype='FUTCOM',
                    name='GOLD',symbol='GOLD'+token,tick_size='100',**extra)
    rows=[row('1','03DEC2026'),row('2','04DEC2026'),row('3','05JAN2027')]
    rows.append({**row('4','04DEC2026'),'instrumenttype':'OPTFUT'})
    rows.append({**row('5','04DEC2026'),'name':'COTTON'})
    selected=select_contracts(rows,date(2026,12,3))
    assert len(selected)==1
    assert selected[0]['token']=='2'
    assert selected[0]['chart_symbol']=='MCX:GOLDZ2026'
    assert selected[0]['tick_size']==1


def test_tradingview_uses_expiry_month_code():
    from tools.run_commodities import chart_symbol
    assert chart_symbol('SILVERMIC','2027-02-26')=='MCX:SILVERMICG2027'
    assert chart_symbol('CRUDEOIL','2026-12-18')=='MCX:CRUDEOILZ2026'


def test_evening_pattern_requires_explicit_mcx_session():
    from dataclasses import replace
    from datetime import timedelta
    from test_scoring import drift, CFG
    from driftwatch.detector import detect
    rows=[replace(c,time=c.time+timedelta(hours=9)) for c in drift()]
    assert detect(rows,CFG) is None
    signal=detect(rows,{**CFG,'session_open':'09:00','session_close':'23:55'})
    assert signal and signal.direction=='UP'


def test_mcx_historical_exchange_and_evening_grid(monkeypatch):
    from collections import deque
    from datetime import datetime
    from threading import Lock
    from unittest.mock import Mock
    from driftwatch.market import Angel, IST
    client=Angel.__new__(Angel)
    client.cfg={'exchange':'MCX','session_close':'23:55','rest_spacing_seconds':0}
    client.lock=Lock();client.last_request=0;client.request_times=deque();client.throttle_until=0
    client.api=Mock()
    client.api.getCandleData.return_value={'status':True,'data':[
        ['2026-12-03T19:00:00+05:30',100,102,99,101,50],
        ['2026-12-03T19:03:00+05:30',100,102,99,101,50],
        ['2026-12-03T19:10:00+05:30',100,102,99,101,50]]}
    rows=client.candles('42',end=datetime(2026,12,3,19,12,tzinfo=IST))
    assert len(rows)==1 and rows[0].time.hour==19
    assert client.api.getCandleData.call_args.args[0]['exchange']=='MCX'
