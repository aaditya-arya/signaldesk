import contextlib
import io
import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from server.smartapi import BASE, SmartAPI, resolve, read_json, ProviderError
from urllib.error import HTTPError
from tools.paper_fixture import bundle


class ReadOnlySmartAPITests(unittest.TestCase):
    def setUp(self):
        # Tests use one credential fixture but independent mocked broker sessions.
        SmartAPI._sessions.clear()
        SmartAPI._shared_calls.clear()

    def test_transport_enforces_overall_download_deadline(self):
        with patch('server.smartapi.urlopen',return_value=io.BytesIO(b'{"status":true}')), \
                patch('server.smartapi.time.monotonic',side_effect=[0,1,31]):
            with self.assertRaisesRegex(RuntimeError,'network/JSON failure'):
                read_json(BASE)

    def test_transport_decodes_a_complete_json_response(self):
        with patch('server.smartapi.urlopen',return_value=io.BytesIO(b'{"status":true,"data":[]}')):
            self.assertEqual(read_json(BASE),{'status':True,'data':[]})

    def test_http_diagnostic_retains_error_stage_and_redacts_credentials_and_data(self):
        body=io.BytesIO(b'{"status":false,"message":"rate denial private-test-key","errorcode":"AB1021","data":{"jwtToken":"sensitive"}}')
        error=HTTPError(BASE,403,'Forbidden',{},body)
        with self.credentials(),patch('server.smartapi.urlopen',side_effect=error):
            with self.assertRaises(ProviderError) as caught:read_json(BASE)
        self.assertEqual(caught.exception.detail['http_status'],403)
        self.assertNotIn('sensitive',str(caught.exception.detail))
        self.assertNotIn('private-test-key',str(caught.exception.detail))

    def test_observer_reports_authenticated_history_without_logging_auth_payload(self):
        records=[]
        responses=[{'status':True,'data':{'jwtToken':'private-test-session'}},{'status':False,'message':'rate limited','errorcode':'AB1021'}]
        with self.credentials(),patch('server.smartapi.read_json',side_effect=responses):
            client=SmartAPI(observer=records.append)
            with self.assertRaises(RuntimeError):client.candles('NSE','9552','ONE_DAY',datetime.fromisoformat('2025-01-01T00:00:00+05:30'),datetime.fromisoformat('2025-01-02T00:00:00+05:30'))
        self.assertEqual([r['stage'] for r in records],['login','history'])
        self.assertTrue(records[1]['authenticated'])
        self.assertFalse(records[0]['request'])
        self.assertNotIn('private-test',str(records))

    def credentials(self):
        return patch.dict(os.environ, ANGEL_API_KEY="private-test-key", ANGEL_CLIENT_CODE="private-test-client",
                          ANGEL_PIN="private-test-pin", ANGEL_TOTP_SECRET="JBSWY3DPEHPK3PXP")

    def test_transport_uses_only_login_and_candle_endpoints(self):
        responses = [{"status": True, "data": {"jwtToken": "private-test-session"}},
                     {"status": True, "data": [["2026-06-01T10:05:00+05:30", 100, 104, 100, 104, 10000]]}]
        with self.credentials(), patch("server.smartapi.read_json", side_effect=responses) as transport:
            client = SmartAPI()
            rows = client.candles("NSE", "9552", "FIVE_MINUTE", datetime.fromisoformat("2026-06-01T10:00:00+05:30"),
                                  datetime.fromisoformat("2026-06-01T10:10:00+05:30"))
            self.assertEqual(len(rows), 1)
            self.assertEqual(transport.call_args_list[0].args[0], BASE + "/rest/auth/angelbroking/user/v1/loginByPassword")
            self.assertEqual(transport.call_args_list[1].args[0], BASE + "/rest/secure/angelbroking/historical/v1/getCandleData")
            self.assertEqual(transport.call_args_list[1].args[1]["fromdate"], "2026-06-01 10:00")

    def test_login_errors_do_not_reveal_provider_payload(self):
        with self.credentials(), patch("server.smartapi.read_json", return_value={"status": False, "message": "private-test-pin"}):
            with self.assertRaises(RuntimeError) as error:
                SmartAPI()
            self.assertNotIn("private-test", str(error.exception))

    def test_exact_mapping_and_request_bounds(self):
        master = [{"symbol": "RVNL-EQ", "token": "9552", "exch_seg": "NSE"}]
        self.assertEqual(resolve(master, "NSE", "RVNL-EQ")["token"], "9552")
        with self.assertRaises(ValueError):
            resolve(master * 2, "NSE", "RVNL-EQ")
        with self.credentials(), patch("server.smartapi.read_json", return_value={"status": True, "data": {"jwtToken": "session"}}):
            client = SmartAPI()
            with self.assertRaises(ValueError):
                client.candles("NSE", "9552", "FIVE_MINUTE", datetime(2025, 1, 1, tzinfo=timezone.utc), datetime(2026, 1, 1, tzinfo=timezone.utc))

    def test_collector_preserves_unknown_adjustment_and_instrument_mapping(self):
        from tools.measure_smartapi import main
        source = bundle()["evidence"]
        source["mode"] = "real"
        master = []
        for series in source["prices"].values():
            series.update(provider="smartapi", adjustment="unknown", candles=[])
            master.append({"symbol": series["symbol"], "token": series["token"], "exch_seg": "NSE"})
        with patch("sys.argv", ["measure_smartapi", "--event-id", "1", "--from", "2026-06-01T10:05:00+05:30",
                                "--to", "2026-06-01T10:10:00+05:30"]), \
             patch("tools.measure_smartapi.local_request") as local, \
             patch("tools.measure_smartapi.read_json", return_value=master), \
             patch("tools.measure_smartapi.SmartAPI") as transport:
            local.side_effect = [{"evidence": source}, {"id": 1, "jobs": {}}]
            transport.return_value.candles.return_value = [["2026-06-01T10:05:00+05:30", 100, 104, 100, 104, 10000]]
            with contextlib.redirect_stdout(io.StringIO()):
                main()
            self.assertEqual(transport.return_value.candles.call_count, 3)
            payload = local.call_args_list[1].args[2]
            self.assertEqual(payload["stock"]["adjustment"], "unknown")
            self.assertEqual(payload["stock"]["candles"][0]["open"], 100)


if __name__ == "__main__":
    unittest.main()
