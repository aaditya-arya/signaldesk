"""Angel One instrument discovery, paced historical requests and streaming screen."""
import json
import logging
import os
import re
import threading
import time
from collections import deque
from datetime import datetime, timedelta

from .detector import Candle
from .sessions import IST, in_session, is_candle_open, candle_bucket

MASTER_URL = 'https://margincalculator.angelone.in/OpenAPI_File/files/OpenAPIScripMaster.json'
LOG = logging.getLogger(__name__)


class HistoricalRateLimit(RuntimeError):
    """Safe, credential-free signal for provider throttling."""


def throttled(message):
    text = str(message).lower()
    return ('rate' in text and ('limit' in text or 'exceed' in text)) or 'too many requests' in text


def now_ist():
    return datetime.now(IST)


def select_universe(master, series):
    result = {}
    for row in master:
        symbol = row.get('symbol', '')
        if (row.get('exch_seg') == 'NSE' and symbol.rsplit('-', 1)[-1] in series
                and row.get('instrumenttype', '') == '' and row.get('token')
                and not re.fullmatch(r'\d*NSETEST\d*-[A-Z]+', symbol, re.I)):
            result[str(row['token'])] = {
                'token': str(row['token']), 'symbol': symbol,
                'chart_symbol': 'NSE:' + symbol.rsplit('-', 1)[0],
            }
    return dict(sorted(result.items(), key=lambda item: item[1]['symbol']))


def discover(cfg, runtime):
    import requests
    response = requests.get(MASTER_URL, timeout=60)
    response.raise_for_status()
    instruments = select_universe(response.json(), cfg['series'])
    from .universe import capitalisations, filter_capitalisations, record_universe
    excluded, caps = [], None
    for row in response.json():
        if row.get('exch_seg') == 'NSE' and re.fullmatch(r'\d*NSETEST\d*-[A-Z]+', row.get('symbol', ''), re.I):
            excluded.append({'symbol': row['symbol'], 'token': str(row['token']), 'reason': 'exchange_test_symbol'})
    if cfg.get('min_market_cap_crore', 0) > 0:
        caps = capitalisations(runtime)
        instruments, cap_excluded = filter_capitalisations(instruments, caps, cfg['min_market_cap_crore'])
        excluded += cap_excluded
    if not instruments:
        raise RuntimeError('Instrument master returned no matching NSE securities.')
    return record_universe(instruments, runtime, cfg, excluded, caps)


def load_universe(cfg, runtime):
    """Old saved lists must satisfy today's filters too; never trust their size."""
    path = runtime/'universe.json'
    if not path.exists():
        return discover(cfg, runtime)
    summary_path = runtime/'universe-summary.json'
    summary = json.loads(summary_path.read_text()) if summary_path.exists() else {}
    # Filtering a saved subset cannot recover stocks excluded by an older floor.
    if cfg.get('min_market_cap_crore', 0) > 0 and summary.get('min_market_cap_crore') != cfg['min_market_cap_crore']:
        return discover(cfg, runtime)
    instruments = {str(row['token']): row for row in json.loads(path.read_text())
                   if row['symbol'].rsplit('-', 1)[-1] in cfg['series']
                   and not re.fullmatch(r'\d*NSETEST\d*-[A-Z]+', row['symbol'], re.I)}
    if cfg.get('min_market_cap_crore', 0) > 0:
        from .universe import capitalisations, filter_capitalisations
        caps = capitalisations(runtime)
        instruments, _ = filter_capitalisations(instruments, caps, cfg['min_market_cap_crore'])
        # Refresh the report as well if a pre-filter saved universe was found.
        if any('market_cap_as_of' not in row for row in json.loads(path.read_text())):
            return discover(cfg, runtime)
    return instruments


class Angel:
    def __init__(self, cfg):
        from SmartApi import SmartConnect
        import pyotp
        from logzero import logger
        # The upstream SDK logs request payloads on errors. Do not emit credentials.
        logger.disabled = True
        self.cfg = cfg
        self.lock = threading.Lock()
        self.last_request = 0.0
        self.request_times = deque()
        self.throttle_until = 0.0
        self.api = SmartConnect(api_key=os.environ['ANGEL_API_KEY'], timeout=25)
        try:
            response = self.api.generateSession(os.environ['ANGEL_CLIENT_CODE'],
                                                os.environ['ANGEL_PIN'],
                                                pyotp.TOTP(os.environ['ANGEL_TOTP_SECRET']).now())
        except Exception:
            raise RuntimeError('Angel login request failed. Check local credentials, TOTP setup and network. '
                               'Credentials/session details are not logged.') from None
        if not response or not response.get('status'):
            raise RuntimeError('Angel login failed. Check API key, client code, PIN and TOTP secret.')
        self.jwt = response['data']['jwtToken']
        self.feed = self.api.getfeedToken()

    def candles(self, token, end=None, start=None):
        end = end or now_ist()
        start = start or end - timedelta(days=7)
        maximum = self.cfg.get('historical_max_days',21)
        if not 1 <= maximum <= 100 or not start < end or end - start > timedelta(days=maximum):
            raise ValueError('Historical request exceeds its configured interval limit (maximum 100 days).')
        with self.lock:
            if time.monotonic() < getattr(self,'throttle_until',0):
                raise HistoricalRateLimit('Angel historical API is in its shared backoff period.')
            # Account-wide published limit is 5000 historical calls/hour.
            # Leave a little room; this assumes no other program uses this account.
            while self.request_times and time.monotonic() - self.request_times[0] >= 3600:
                self.request_times.popleft()
            if len(self.request_times) >= 4900:
                raise RuntimeError('Historical hourly budget exhausted; candidate deferred.')
            time.sleep(max(0, self.cfg['rest_spacing_seconds'] - (time.monotonic() - self.last_request)))
            self.last_request = time.monotonic()
            self.request_times.append(self.last_request)
            try:
                result = self.api.getCandleData({
                    'exchange': self.cfg.get('exchange', 'NSE'), 'symboltoken': token, 'interval': 'FIVE_MINUTE',
                    'fromdate': start.strftime('%Y-%m-%d %H:%M'),
                    'todate': end.strftime('%Y-%m-%d %H:%M'),
                })
            except Exception as error:
                if throttled(error):
                    self.throttle_until = time.monotonic()+60
                    raise HistoricalRateLimit('Angel historical API throttled the request.') from None
                raise
        if not result or not result.get('status'):
            if result and throttled(result.get('message', '')):
                self.throttle_until = time.monotonic()+60
                raise HistoricalRateLimit('Angel historical API throttled the request.')
            code = result.get('errorcode', 'unknown') if result else 'empty'
            raise RuntimeError(f'Historical request failed ({code})')
        rows = {}
        for row in result.get('data') or []:
            stamp = datetime.fromisoformat(row[0])
            stamp = stamp.replace(tzinfo=IST) if stamp.tzinfo is None else stamp.astimezone(IST)
            grid = is_candle_open(stamp)
            if self.cfg.get('exchange') == 'MCX':
                grid = (stamp.weekday() < 5 and '09:00' <= stamp.strftime('%H:%M') < self.cfg['session_close']
                        and stamp.minute % 5 == 0 and stamp.second == 0 and stamp.microsecond == 0)
            if (grid
                    and stamp + timedelta(minutes=5, seconds=5) <= end):
                rows[stamp] = Candle(stamp, *map(float, row[1:6]))
        return [rows[t] for t in sorted(rows)]


class CandleBook:
    """Sampled quote bars are a screen only. REST candles confirm every alert.

    Volume is the DIFFERENCE of day-cumulative volume, never cumulative volume
    itself. First partial bars, reversed packets and reconnect gaps are discarded.
    """
    def __init__(self, size):
        self.size = size
        self.history = {}
        self.active = {}
        self.previous = {}
        self.lock = threading.Lock()

    def seed(self, token, rows):
        with self.lock:
            merged = {c.time: c for c in self.history.get(token, [])}
            merged.update({c.time: c for c in rows})
            self.history[token] = deque([merged[t] for t in sorted(merged)][-self.size:], maxlen=self.size)

    def reset(self, tokens):
        with self.lock:
            for token in tokens:
                self.active.pop(token, None)
                self.previous.pop(token, None)

    def tick(self, data):
        token = str(data['token'])
        stamp = datetime.fromtimestamp(data['exchange_timestamp'] / 1000, IST)
        if not in_session(stamp) or abs((now_ist() - stamp).total_seconds()) > 60:
            return
        price = float(data['last_traded_price']) / 100
        volume = float(data['volume_trade_for_the_day'])
        if price <= 0 or volume < 0:
            return
        bucket = candle_bucket(stamp)
        with self.lock:
            prev = self.previous.get(token)
            if prev and stamp <= prev[0]:
                return
            valid = bool(prev and prev[0].date() == stamp.date() and volume >= prev[1]
                         and (stamp - prev[0]).total_seconds() <= 60)
            delta = volume - prev[1] if valid else 0
            self.previous[token] = (stamp, volume)
            bar = self.active.get(token)
            if not bar or bar['time'] != bucket:
                if bar:
                    self._close(token, bar)
                self.active[token] = dict(time=bucket, open=price, high=price, low=price,
                                          close=price, volume=delta, valid=valid)
            else:
                bar.update(high=max(price, bar['high']), low=min(price, bar['low']),
                           close=price, volume=bar['volume'] + delta,
                           valid=bar['valid'] and valid)

    def _close(self, token, bar):
        if bar['valid']:
            history = self.history.setdefault(token, deque(maxlen=self.size))
            candle = Candle(**{k: v for k, v in bar.items() if k != 'valid'})
            if not history or candle.time > history[-1].time:
                history.append(candle)

    def completed(self, now):
        ready = {}
        with self.lock:
            for token, bar in list(self.active.items()):
                if bar['time'] + timedelta(minutes=5, seconds=8) <= now:
                    self._close(token, bar)
                    del self.active[token]
            for token, rows in self.history.items():
                ready[token] = list(rows)
        return ready


class Streams:
    """Up to three TLS-verified connections with 1000 QUOTE tokens each."""
    def __init__(self, angel, instruments, book, stop):
        self.angel, self.book, self.stop = angel, book, stop
        self.tokens = list(instruments)
        self.apps, self.threads = [], []
        self.seen = set()

    def start(self):
        for offset in range(0, len(self.tokens), 1000):
            group = self.tokens[offset:offset + 1000]
            thread = threading.Thread(target=self._run, args=(group,), daemon=True)
            thread.start()
            self.threads.append(thread)

    def _run(self, tokens):
        import websocket
        from SmartApi.smartWebSocketV2 import SmartWebSocketV2
        decoder = SmartWebSocketV2.__new__(SmartWebSocketV2)

        def opened(ws):
            self.book.reset(tokens)
            for i in range(0, len(tokens), 250):
                ws.send(json.dumps({'correlationID': 'drift2', 'action': 1,
                                    'params': {'mode': 2, 'tokenList': [
                                        {'exchangeType': 1, 'tokens': tokens[i:i + 250]}]}}))
            LOG.info('Subscribed QUOTE feed: %d securities', len(tokens))

        def received(ws, payload):
            if not isinstance(payload, bytes):
                if payload != 'pong':
                    LOG.warning('Stream control response received; inspect subscription health.')
                return
            try:
                tick = decoder._parse_binary_data(payload)
                if tick.get('subscription_mode') != 2:
                    return
                self.seen.add(str(tick['token']))
                self.book.tick(tick)
            except (KeyError, ValueError, TypeError):
                LOG.warning('Ignored invalid quote packet.')

        while not self.stop.is_set():
            app = websocket.WebSocketApp(
                'wss://smartapisocket.angelone.in/smart-stream',
                header={'Authorization': self.angel.jwt, 'x-api-key': os.environ['ANGEL_API_KEY'],
                        'x-client-code': os.environ['ANGEL_CLIENT_CODE'], 'x-feed-token': self.angel.feed},
                on_open=opened, on_message=received,
                on_error=lambda *_: LOG.warning('Stream disconnected/error; reconnecting.'))
            self.apps.append(app)
            # SmartAPI requires application-level "ping" text every 10 seconds.
            alive = threading.Event()

            def heartbeat(connection, finished):
                while not finished.wait(10) and not self.stop.is_set():
                    try:
                        if connection.sock and connection.sock.connected:
                            connection.send('ping')
                    except websocket.WebSocketException:
                        return

            threading.Thread(target=heartbeat, args=(app, alive), daemon=True).start()
            app.run_forever()  # websocket-client verifies TLS by default
            alive.set()
            self.apps.remove(app)
            self.book.reset(tokens)
            self.stop.wait(10)

    def close(self):
        for app in list(self.apps):
            app.close()
