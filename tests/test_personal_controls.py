import unittest
from unittest.mock import patch
from starlette.requests import Request
from server import monitoring as mon
from server.app import local_control_request,check_writer
from fastapi import HTTPException

def request(method='POST',origin='http://127.0.0.1:3000',client='127.0.0.1',cookie=None,authorization=None):
    headers=[(b'host',b'127.0.0.1:3000')]
    if origin:headers.append((b'origin',origin.encode()))
    else:headers.append((b'sec-fetch-site',b'same-origin'))
    if cookie:headers.append((b'cookie',('signaldesk_local_control='+cookie).encode()))
    class State:demo=False
    class App:state=State()
    return Request({'type':'http','method':method,'scheme':'http','path':'/api/monitoring','query_string':b'',
                    'headers':headers,'client':(client,50000),'server':('127.0.0.1',3000),'app':App()})

class PersonalControlsTests(unittest.TestCase):
    def test_cookie_requires_same_origin_and_loopback(self):
        self.assertTrue(local_control_request(request()))
        self.assertFalse(local_control_request(request(origin='https://evil.example')))
        self.assertFalse(local_control_request(request(client='192.168.1.5')))
        with patch.dict('os.environ',{'SIGNALDESK_WRITE_TOKEN':'fixture-only'}):
            check_writer(request(cookie='fixture-only'),None)
            with self.assertRaises(HTTPException):check_writer(request(origin='https://evil.example',cookie='fixture-only'),None)
            with self.assertRaises(HTTPException):check_writer(request(cookie='wrong'),None)

    def test_marked_long_short_and_missing_prices(self):
        position={'status':'long','entry_price':100,'quantity':10,'entry_date':'2026-12-17'}
        quote={'price':110,'observed_at':'2026-12-18T15:30:00+05:30'}
        self.assertEqual(mon.position_performance(position,quote)['unrealized_pnl'],100)
        self.assertEqual(mon.position_performance({**position,'status':'short'},quote)['change_pct'],-10)
        self.assertIsNone(mon.position_performance(position,None)['change_pct'])
        self.assertIsNone(mon.position_performance({**position,'entry_date':'2026-12-19'},quote)['change_pct'])

    def test_groq_is_disabled_even_when_key_exists(self):
        from server.model_router import inference_credentials
        with patch.dict('os.environ',{'groq_api':'fixture','GROQ_API_KEY':'fixture'}):
            self.assertNotIn('groq',inference_credentials())

    def test_entry_round_trip_uses_temporary_database(self):
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from fastapi.testclient import TestClient
        from server.app import app
        from server import live_paper,monitoring
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'positions.sqlite3';live_paper.initialize(path)
            identity={'ticker':'FIXTURE','name':'Fixture Company','company_key':'INE000000001'}
            previous_service=getattr(app.state,'live_paper',None)
            previous_demo=getattr(app.state,'demo',None)
            app.state.live_paper=SimpleNamespace(path=path);app.state.demo=False
            try:
                client=TestClient(app,client=('127.0.0.1',12345))
                with patch.dict('os.environ',{'SIGNALDESK_WRITE_TOKEN':'fixture-only'}),patch.object(monitoring,'official_identity',return_value=identity):
                    session=client.post('/api/local/session',headers={'origin':'http://testserver'})
                    self.assertEqual(session.status_code,403) # non-loopback Host cannot obtain session
                    response=client.put('/api/monitoring/positions/FIXTURE',headers={'authorization':'Bearer fixture-only'},json={'status':'long','entry_price':100,'quantity':5,'entry_date':'2026-12-18'})
                    self.assertEqual(response.status_code,200)
                    retained=monitoring.snapshot(path)['positions'][0]
                    self.assertEqual(retained['entry_price'],100)
                    self.assertEqual(retained['quantity'],5)
                    self.assertEqual(retained['status'],'long')
            finally:app.state.live_paper=previous_service;app.state.demo=previous_demo
