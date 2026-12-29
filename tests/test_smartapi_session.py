import concurrent.futures
import os
import unittest
from unittest.mock import patch

from server import smartapi


class SessionTests(unittest.TestCase):
    def setUp(self):
        smartapi.SmartAPI._sessions.clear()
        smartapi.SmartAPI._shared_calls.clear()
        self.env = patch.dict(os.environ, {
            'ANGEL_API_KEY': 'test-api-key', 'ANGEL_CLIENT_CODE': 'test-client',
            'ANGEL_PIN': 'test-pin', 'ANGEL_TOTP_SECRET': 'JBSWY3DPEHPK3PXP',
        })
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_short_lived_clients_share_one_login_across_threads(self):
        calls = []

        def fake(url, payload=None, headers=None):
            calls.append((url, dict(headers or {})))
            if 'loginByPassword' in url:
                return {'status': True, 'data': {'jwtToken': 'token-one'}}
            return {'status': True, 'data': {'fetched': []}}

        with patch.object(smartapi, 'read_json', side_effect=fake), \
             patch.object(smartapi.time, 'sleep'):
            with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
                list(pool.map(lambda _: smartapi.SmartAPI().quotes({'MCX': ['123']}), range(6)))
        self.assertEqual(sum('loginByPassword' in url for url, _ in calls), 1)
        self.assertEqual(sum('/market/v1/quote' in url for url, _ in calls), 6)

    def test_expired_token_refreshes_once_then_retries_quote(self):
        calls = []

        def fake(url, payload=None, headers=None):
            calls.append((url, dict(headers or {})))
            if 'loginByPassword' in url:
                token = 'token-' + str(sum('loginByPassword' in u for u, _ in calls))
                return {'status': True, 'data': {'jwtToken': token}}
            if sum('/market/v1/quote' in u for u, _ in calls) == 1:
                return {'status': False, 'errorcode': 'AG8001', 'message': 'Token expired'}
            return {'status': True, 'data': {'fetched': []}}

        with patch.object(smartapi, 'read_json', side_effect=fake):
            smartapi.SmartAPI().quotes({'MCX': ['123']})
        self.assertEqual(sum('loginByPassword' in url for url, _ in calls), 2)
        self.assertEqual(calls[-1][1]['Authorization'], 'Bearer token-2')

    def test_failed_login_has_cooldown(self):
        calls = []

        def fake(url, payload=None, headers=None):
            calls.append(url)
            return {'status': False, 'message': 'Bad credentials'}

        with patch.object(smartapi, 'read_json', side_effect=fake):
            with self.assertRaises(RuntimeError):
                smartapi.SmartAPI()
            with self.assertRaisesRegex(RuntimeError, 'cooldown'):
                smartapi.SmartAPI()
        self.assertEqual(len(calls), 1)

    def test_quote_transport_retries_once_without_relogin(self):
        calls = []

        def fake(url, payload=None, headers=None):
            calls.append(url)
            if 'loginByPassword' in url:
                return {'status': True, 'data': {'jwtToken': 'token-one'}}
            if sum('/market/v1/quote' in u for u in calls) == 1:
                raise RuntimeError('Provider network/JSON failure; credentials omitted')
            return {'status': True, 'data': {'fetched': []}}

        with patch.object(smartapi, 'read_json', side_effect=fake), \
             patch.object(smartapi.time, 'sleep'):
            smartapi.SmartAPI().quotes({'MCX': ['123']})
        self.assertEqual(sum('loginByPassword' in u for u in calls), 1)
        self.assertEqual(sum('/market/v1/quote' in u for u in calls), 2)


if __name__ == '__main__':
    unittest.main()
