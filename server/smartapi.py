"""Read-only SmartAPI transport (REST + WebSocket v2 streaming). No order or delivery endpoints."""
import base64
import hashlib
import hmac
import json
import os
import socket
import ssl
import struct
import time
import re
import threading
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BASE = "https://apiconnect.angelone.in"
BASE_V2 = "https://apiconnect-v2.angelone.in"
ALLOWED_BASES = (BASE, BASE_V2)
WS_HOST = "smartapisocket.angelone.in"
WS_PATH = "/smart-stream"
WS_ENDPOINT = f"wss://{WS_HOST}{WS_PATH}"
MASTER = "https://margincalculator.angelone.in/OpenAPI_File/files/OpenAPIScripMaster.json"
DEFAULT_MASTER_CACHE = Path(__file__).resolve().parents[1] / "runtime" / "angel-instrument-master.json"
_MASTER_CACHE = {"path": None, "mtime": None, "data": None, "failed_at": 0.0}
LIMITS = {"ONE_MINUTE": 30, "THREE_MINUTE": 60, "FIVE_MINUTE": 100,
          "TEN_MINUTE": 100, "FIFTEEN_MINUTE": 200, "THIRTY_MINUTE": 200,
          "ONE_HOUR": 400, "ONE_DAY": 2000}
EXCHANGE_TYPE_MAP = {1: "NSE", 2: "NFO", 3: "BSE", 4: "BFO", 5: "MCX", 7: "NCX", 13: "CDS"}
EXCHANGE_CODE_MAP = {v: k for k, v in EXCHANGE_TYPE_MAP.items()}


class NetworkTimeoutError(RuntimeError):
    """Distinct timeout/firewall failure (subclass of RuntimeError for backwards compatibility)."""
    def __init__(self, message="Provider network/JSON failure; credentials and response omitted.", *, failure_category="network_timeout"):
        super().__init__(message)
        self.failure_category = failure_category


def diagnose_connectivity(*, timeout: float = 5.0) -> dict:
    """Bounded, credential-free network stage diagnostics (DNS -> IPv4/IPv6 TCP -> TLS) for Angel One hosts."""
    hosts = ("apiconnect.angelone.in", "apiconnect-v2.angelone.in", WS_HOST, "margincalculator.angelone.in")
    report = {"checked_at": datetime.now(timezone.utc).isoformat(), "hosts": {}}
    for host in hosts:
        entry = {"dns": [], "ipv4": None, "ipv6": None, "diagnosis": "unknown"}
        try:
            addrs = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
            entry["dns"] = sorted({(a[0].name, a[4][0]) for a in addrs})
        except OSError as exc:
            entry["diagnosis"] = "dns_failure"
            entry["dns_error"] = type(exc).__name__
            report["hosts"][host] = entry
            continue
        for fam_name, fam in (("ipv4", socket.AF_INET), ("ipv6", socket.AF_INET6)):
            t0 = time.monotonic()
            sock = None
            try:
                f_addrs = socket.getaddrinfo(host, 443, fam, socket.SOCK_STREAM)
                ip = f_addrs[0][4][0]
                sock = socket.socket(fam, socket.SOCK_STREAM)
                sock.settimeout(timeout)
                sock.connect((ip, 443))
                tcp_s = round(time.monotonic() - t0, 3)
                ss = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
                tls_s = round(time.monotonic() - t0, 3)
                tls_ver = ss.version()
                ss.close()
                sock = None
                entry[fam_name] = {"ok": True, "ip": ip, "tcp_seconds": tcp_s, "tls_seconds": tls_s, "tls_version": tls_ver}
            except TimeoutError:
                entry[fam_name] = {"ok": False, "category": "tcp_timeout", "elapsed_seconds": round(time.monotonic() - t0, 3)}
            except ssl.SSLError as exc:
                entry[fam_name] = {"ok": False, "category": "tls_failure", "error": type(exc).__name__, "elapsed_seconds": round(time.monotonic() - t0, 3)}
            except OSError as exc:
                cat = "no_address" if isinstance(exc, socket.gaierror) else ("network_unreachable" if getattr(exc, "errno", None) in (101, 10051, 10065) else "socket_error")
                entry[fam_name] = {"ok": False, "category": cat, "elapsed_seconds": round(time.monotonic() - t0, 3)}
            finally:
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass
        if (entry["ipv4"] or {}).get("ok") or (entry["ipv6"] or {}).get("ok"):
            entry["diagnosis"] = "reachable"
        elif (entry["ipv4"] or {}).get("category") == "tcp_timeout":
            entry["diagnosis"] = "tcp_timeout_possible_geo_or_firewall_block"
        elif (entry["ipv4"] or {}).get("category") == "tls_failure":
            entry["diagnosis"] = "tls_failure"
        else:
            entry["diagnosis"] = "unreachable"
        report["hosts"][host] = entry
    rest_ok = any(report["hosts"][h]["diagnosis"] == "reachable" for h in ("apiconnect.angelone.in", "apiconnect-v2.angelone.in"))
    ws_ok = report["hosts"][WS_HOST]["diagnosis"] == "reachable"
    master_ok = report["hosts"]["margincalculator.angelone.in"]["diagnosis"] == "reachable"
    report["summary"] = {
        "rest_api_reachable": rest_ok,
        "websocket_reachable": ws_ok,
        "instrument_master_reachable": master_ok,
        "likely_regional_or_egress_block": (not rest_ok) and (ws_ok or master_ok),
    }
    return report


def load_env(path):
    """Explicit local file only; never evaluate shell syntax or copy credentials."""
    from .config import load_environment
    load_environment(path)


def sanitized(value):
    """Redact configured credentials and token-like strings before logging."""
    value = str(value)
    secrets = [v for k, v in os.environ.items() if k.startswith(('ANGEL_', 'TELEGRAM_')) and v]
    for secret in sorted(secrets, key=len, reverse=True):
        value = value.replace(secret, '[redacted]')
    value = re.sub(r'eyJ[A-Za-z0-9_.-]+', '[redacted-token]', value)
    value = re.sub(r'(?i)(bearer\s+)\S+', r'\1[redacted]', value)
    return value[:1000]


class ProviderError(RuntimeError):
    def __init__(self, detail):
        self.detail = detail
        super().__init__(f"Provider HTTP {detail['http_status']}: {detail['response']}")


def read_json(url, payload=None, headers=None, *, max_bytes=30_000_000, max_seconds=30):
    request = Request(url, data=json.dumps(payload).encode() if payload is not None else None,
                      headers={"Content-Type": "application/json", **(headers or {})})
    try:
        started=time.monotonic()
        with urlopen(request, timeout=20) as response:
            chunks=[]
            size=0
            read=getattr(response,'read1',response.read)
            while True:
                if time.monotonic()-started>max_seconds:
                    raise TimeoutError('Broker response exceeded its overall time budget')
                chunk=read(65536)
                if not chunk:
                    break
                size+=len(chunk)
                if size>max_bytes:
                    raise ValueError('Broker response exceeds the document bound')
                chunks.append(chunk)
            return json.loads(b''.join(chunks))
    except HTTPError as error:
        try:
            raw = error.read(8192).decode('utf-8', errors='replace')
        finally:
            error.close()
        try:
            body = json.loads(raw)
            # A failing login can still include account data: never retain data or tokens.
            response = {k: sanitized(body[k]) for k in ('status', 'message', 'errorcode') if k in body}
        except (ValueError, TypeError):
            response = sanitized(raw)
        raise ProviderError({'http_status': error.code, 'response': response,
                             'content_type': error.headers.get('Content-Type'),
                             'retry_after': error.headers.get('Retry-After')}) from None
    except TimeoutError:
        raise NetworkTimeoutError(
            "Provider network/JSON failure; credentials and response omitted.",
            failure_category="network_timeout",
        ) from None
    except URLError as err:
        reason = getattr(err, "reason", None)
        cat = "network_timeout" if isinstance(reason, (TimeoutError, socket.timeout)) or "timed out" in str(reason).lower() else "network_error"
        raise NetworkTimeoutError(
            "Provider network/JSON failure; credentials and response omitted.",
            failure_category=cat,
        ) from None
    except (ValueError, OSError):
        raise RuntimeError("Provider network/JSON failure; credentials and response omitted.") from None


def _validate_master(data):
    if not isinstance(data, list) or not data:
        raise ValueError("Instrument master must be a non-empty list")
    step = max(1, len(data) // 250)
    for row in data[::step]:
        if not isinstance(row, dict) or not all(k in row for k in ("symbol", "token", "exch_seg")):
            raise ValueError("Instrument master row missing required keys")
    if len(data) >= 1000:
        segs = {r.get("exch_seg") for r in data if isinstance(r, dict)}
        if not {"NSE", "MCX"}.issubset(segs):
            raise ValueError("Instrument master missing required NSE/MCX segments")
    return data


def load_master(cache_path=None, *, max_age_hours=24):
    """Load the Angel One instrument master from an atomic, validated daily cache with last-known-good fallback."""
    path = Path(cache_path) if cache_path is not None else DEFAULT_MASTER_CACHE
    path_key = str(path.resolve()) if path.exists() else str(path)
    def _read_disk():
        st = path.stat()
        if (_MASTER_CACHE["path"] == path_key and _MASTER_CACHE["mtime"] == st.st_mtime
                and _MASTER_CACHE["data"] is not None):
            return _MASTER_CACHE["data"]
        data = _validate_master(json.loads(path.read_text(encoding="utf-8")))
        _MASTER_CACHE.update(path=path_key, mtime=st.st_mtime, data=data)
        return data

    if path.exists():
        try:
            st = path.stat()
            if st.st_size > 0 and (
                (time.time() - st.st_mtime) < max_age_hours * 3600
                or (time.monotonic() - _MASTER_CACHE.get("failed_at", 0.0)) < 1800
            ):
                return _read_disk()
        except (OSError, ValueError):
            pass

    try:
        data = _validate_master(read_json(MASTER, max_bytes=80_000_000, max_seconds=60))
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
        st = path.stat()
        _MASTER_CACHE.update(path=str(path.resolve()), mtime=st.st_mtime, data=data, failed_at=0.0)
        return data
    except Exception:
        if path.exists():
            try:
                _MASTER_CACHE["failed_at"] = time.monotonic()
                return _read_disk()
            except (OSError, ValueError):
                pass
        raise


class SmartAPI:
    _session_lock = threading.RLock()
    _sessions = {}
    _rate_lock = threading.Lock()
    _shared_calls = {}

    def __init__(self, *, base=None, observer=None):
        base = base or os.getenv('SIGNALDESK_SMARTAPI_BASE') or BASE
        if base not in (BASE, 'https://apiconnect-v2.angelone.in'):
            raise ValueError('Only documented Angel hosts are allowed')
        self.base, self.observer = base, observer
        required = ("ANGEL_API_KEY", "ANGEL_CLIENT_CODE", "ANGEL_PIN", "ANGEL_TOTP_SECRET")
        if any(not os.getenv(key) for key in required):
            raise RuntimeError("Missing ANGEL_API_KEY, ANGEL_CLIENT_CODE, ANGEL_PIN or ANGEL_TOTP_SECRET.")
        self._credentials = tuple(os.environ[k] for k in required)
        # Share session & rate-limit accounting across apiconnect.angelone.in and apiconnect-v2.angelone.in
        # so the same account never runs duplicate TOTP logins or uncoordinated rate bursts.
        self._session_key = hashlib.sha256(repr(self._credentials).encode()).hexdigest()
        self.headers = {"Accept": "application/json", "X-PrivateKey": os.environ["ANGEL_API_KEY"],
                        "X-UserType": "USER", "X-SourceID": "WEB",
                        "X-ClientLocalIP": "127.0.0.1",
                        "X-ClientPublicIP": os.getenv("ANGEL_PUBLIC_IP") or "127.0.0.1",
                        "X-MACAddress": os.getenv("ANGEL_MAC_ADDRESS") or "00:00:00:00:00:00"}
        self.feed_token = None
        self._ensure_session()

    def _otp(self):
        try:
            secret = os.environ["ANGEL_TOTP_SECRET"].replace(" ", "").upper()
            key = base64.b32decode(secret + "=" * (-len(secret) % 8))
            digest = hmac.new(key, struct.pack(">Q", int(time.time()) // 30), hashlib.sha1).digest()
            offset = digest[-1] & 15
            otp = str((struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7fffffff) % 1000000).zfill(6)
            return otp
        except Exception:
            raise RuntimeError("Invalid local TOTP configuration.") from None

    def _ensure_session(self, *, force=False):
        with self._session_lock:
            state = self._sessions.get(self._session_key, {})
            now = time.monotonic()
            if not force and state.get('token') and state.get('expires_at', 0) > now:
                self.headers['Authorization'] = 'Bearer ' + state['token']
                self.feed_token = state.get('feed_token')
                return
            if not force and state.get('retry_at', 0) > now:
                cat = state.get('failure_category') or 'authentication_cooldown'
                if cat == 'network_timeout':
                    raise NetworkTimeoutError('SmartAPI host unreachable (network timeout cooldown); verify region/egress path.', failure_category='network_timeout')
                raise RuntimeError('SmartAPI authentication temporarily unavailable; retry after cooldown.')
            headers = {k: v for k, v in self.headers.items() if k != 'Authorization'}
            # Prefer refreshToken renewal when available before consuming a fresh TOTP login
            if force and state.get('refresh_token') and state.get('token'):
                try:
                    renew_headers = {**headers, 'Authorization': 'Bearer ' + state['token']}
                    renewed = self.request('renew', '/rest/auth/angelbroking/jwt/v1/generateTokens',
                                           {'refreshToken': state['refresh_token']}, renew_headers)
                    rdata = (renewed.get('data') or {}) if isinstance(renewed, dict) else {}
                    if renewed.get('status') and rdata.get('jwtToken'):
                        self._sessions[self._session_key] = {
                            'token': rdata['jwtToken'],
                            'feed_token': rdata.get('feedToken') or state.get('feed_token'),
                            'refresh_token': rdata.get('refreshToken') or state.get('refresh_token'),
                            'expires_at': time.monotonic() + 20 * 60,
                        }
                        self.headers['Authorization'] = 'Bearer ' + rdata['jwtToken']
                        self.feed_token = self._sessions[self._session_key]['feed_token']
                        return
                except (RuntimeError, ProviderError):
                    pass  # Fall back to full TOTP login below
            payload = {"clientcode": self._credentials[1], "password": self._credentials[2], "totp": self._otp()}
            try:
                try:
                    result = self.request('login', "/rest/auth/angelbroking/user/v1/loginByPassword", payload, headers)
                except (RuntimeError, ProviderError) as error:
                    if isinstance(error, ProviderError) and error.detail.get('http_status') not in (429, 500, 502, 503, 504):
                        raise
                    if getattr(error, 'failure_category', None) == 'network_timeout':
                        raise  # Do not double-hang on a blocked TCP SYN timeout
                    time.sleep(0.5)
                    result = self.request('login', "/rest/auth/angelbroking/user/v1/loginByPassword", payload, headers)
                data = (result.get('data') or {}) if isinstance(result, dict) else {}
                token = data.get('jwtToken')
                if not result.get('status') or not token:
                    raise RuntimeError('SmartAPI login rejected; verify local credentials and account access.')
            except (RuntimeError, ProviderError) as exc:
                self._sessions[self._session_key] = {
                    'retry_at': time.monotonic() + 60,
                    'failure_category': getattr(exc, 'failure_category', 'authentication_failed'),
                }
                raise
            # Renew conservatively. A secure endpoint may invalidate earlier; that path retries once.
            self._sessions[self._session_key] = {
                'token': token,
                'feed_token': data.get('feedToken'),
                'refresh_token': data.get('refreshToken'),
                'expires_at': time.monotonic() + 20 * 60,
            }
            self.headers['Authorization'] = 'Bearer ' + token
            self.feed_token = data.get('feedToken')

    @staticmethod
    def _auth_rejected(result=None, error=None):
        if error is not None:
            status=error.detail.get('http_status')
            detail=str(error.detail.get('response','')).lower()
            return status==401 or (status==403 and any(word in detail for word in ('token','session','authentication')))
        if not isinstance(result, dict) or result.get('status') is not False:
            return False
        code = str(result.get('errorcode') or '').upper()
        message = str(result.get('message') or '').lower()
        return code in {'AG8001', 'AG8002', 'AG8003', 'AB1007'} or any(
            word in message for word in ('token', 'session expired', 'unauthoriz'))

    def _authenticated_request(self, stage, endpoint, payload):
        self._ensure_session()
        transient_retried = False
        for attempt in range(2):
            try:
                try:
                    result = self.request(stage, endpoint, payload, dict(self.headers))
                except (RuntimeError, ProviderError) as error:
                    retryable = isinstance(error, RuntimeError) and not isinstance(error, ProviderError)
                    retryable |= isinstance(error, ProviderError) and error.detail.get('http_status') in (500, 502, 503, 504)
                    if not retryable or transient_retried:
                        raise
                    transient_retried = True
                    time.sleep(0.5)
                    result = self.request(stage, endpoint, payload, dict(self.headers))
            except ProviderError as error:
                if attempt or not self._auth_rejected(error=error):
                    raise
            else:
                if attempt or not self._auth_rejected(result=result):
                    return result
            # A different thread may already have refreshed the token.
            prior = self.headers.get('Authorization')
            with self._session_lock:
                current = self._sessions.get(self._session_key, {})
                if current.get('token') and prior != 'Bearer ' + current['token']:
                    self.headers['Authorization'] = 'Bearer ' + current['token']
                else:
                    self._ensure_session(force=True)
        raise RuntimeError('SmartAPI authentication retry exhausted.')

    def _throttle(self):
        with self._rate_lock:
            calls = self._shared_calls.setdefault(self._session_key, deque())
            now = time.monotonic()
            while calls and now - calls[0] >= 3600:
                calls.popleft()
            if len(calls) >= 1800:
                raise RuntimeError('Local hourly request budget reached; retry later.')
            if calls:
                time.sleep(max(0, 2 - (now - calls[-1])))
            calls.append(time.monotonic())

    def request(self, stage, endpoint, payload, headers):
        record = {'at': datetime.now().astimezone().isoformat(), 'stage': stage,
                  'endpoint': self.base + endpoint, 'authenticated': 'Authorization' in headers,
                  'public_ip_configured': bool(os.getenv('ANGEL_PUBLIC_IP')),
                  'request': {k: v for k, v in payload.items() if k in ('exchange', 'symboltoken', 'interval', 'fromdate', 'todate')}}
        try:
            result = read_json(self.base + endpoint, payload, headers)
            record.update(http_status=200, provider_status=result.get('status'),
                          errorcode=sanitized(result.get('errorcode', '')),
                          response=sanitized(result.get('message', '')),
                          rows=len(result.get('data') or []) if stage == 'history' else None)
            return result
        except ProviderError as error:
            record.update(error.detail)
            raise
        except RuntimeError:
            record.update(http_status=None, response='Network/JSON failure; no response available')
            raise
        finally:
            if self.observer:
                self.observer(record)

    def candles(self, exchange, token, interval, start: datetime, end: datetime):
        if interval not in LIMITS or exchange not in {"NSE", "BSE", "MCX"}:
            raise ValueError("Unsupported exchange or interval.")
        if start.tzinfo is None or end.tzinfo is None or not 0 < (end - start).total_seconds() <= LIMITS[interval] * 86400:
            raise ValueError("Use aware timestamps within the documented request window.")
        # Below 2/s, 40/min and 2000/hour. Other clients share the account budget.
        self._throttle()
        from zoneinfo import ZoneInfo
        ist = ZoneInfo("Asia/Kolkata")
        result = self._authenticated_request('history', "/rest/secure/angelbroking/historical/v1/getCandleData",
                           {"exchange": exchange, "symboltoken": str(token), "interval": interval,
                            "fromdate": start.astimezone(ist).strftime("%Y-%m-%d %H:%M"),
                            "todate": end.astimezone(ist).strftime("%Y-%m-%d %H:%M")})
        if not result.get("status"):
            raise RuntimeError("SmartAPI candle request rejected; check entitlement, session and throttling.")
        return result.get("data") or []

    def quotes(self, exchange_tokens):
        """Bounded read-only FULL quote batch; no order/position operations."""
        if not exchange_tokens or set(exchange_tokens)-{'NSE','BSE','MCX'} or sum(len(v) for v in exchange_tokens.values())>50:
            raise ValueError('Use at most 50 supported exchange tokens per quote batch')
        self._throttle()
        result=self._authenticated_request('quote','/rest/secure/angelbroking/market/v1/quote',
            {'mode':'FULL','exchangeTokens':{k:[str(t) for t in v] for k,v in exchange_tokens.items()}})
        if not result.get('status'):raise RuntimeError('SmartAPI quote request rejected: '+sanitized(result.get('message',''))[:160])
        return result.get('data') or {}


def resolve(master, exchange, symbol):
    matches = [row for row in master if row.get("exch_seg") == exchange and row.get("symbol") == symbol]
    if len(matches) != 1:
        raise ValueError(f"Expected one exact instrument match for {exchange}:{symbol}; found {len(matches)}.")
    return {key: matches[0].get(key) for key in ("symbol", "name", "token", "exch_seg", "instrumenttype")}


def parse_smart_ws_packet(packet: bytes) -> dict | None:
    """Parse Angel One SmartWebSocketV2 binary market-data packet (LTP/QUOTE/SNAP_QUOTE).

    Strictly read-only market data decoding. Prices are scaled from paise (/100.0).
    """
    if not isinstance(packet, (bytes, bytearray)) or len(packet) < 51:
        return None
    mode = packet[0]
    exch_code = packet[1]
    exchange = EXCHANGE_TYPE_MAP.get(exch_code)
    if not exchange or mode not in (1, 2, 3):
        return None
    raw_token = bytes(packet[2:27]).split(b"\x00", 1)[0].decode("ascii", errors="ignore").strip()
    if not raw_token:
        return None
    seq_num, exch_ts_ms, ltp_raw = struct.unpack_from("<qqq", packet, 27)
    # Angel One scales standard exchanges by 100.0 (CDS currencies by 1e7)
    divisor = 10_000_000.0 if exchange == "CDS" else 100.0
    ltp = ltp_raw / divisor
    if ltp <= 0:
        return None
    feed_time = (
        datetime.fromtimestamp(exch_ts_ms / 1000.0, timezone.utc).isoformat()
        if exch_ts_ms > 1_000_000_000_000 else None
    )
    tick = {
        "mode": mode,
        "exchange": exchange,
        "token": raw_token,
        "sequence_number": seq_num,
        "feed_time": feed_time,
        "last_price": round(ltp, 4),
        "received_at": datetime.now(timezone.utc).isoformat(),
    }
    if mode in (2, 3) and len(packet) >= 123:
        ltq, avg_raw, vol, buy_q, sell_q, open_r, high_r, low_r, close_r = struct.unpack_from("<qqqddqqqq", packet, 51)
        tick.update({
            "last_traded_qty": ltq,
            "avg_traded_price": round(avg_raw / divisor, 4) if avg_raw > 0 else None,
            "volume": vol if vol >= 0 else None,
            "total_buy_qty": buy_q if buy_q >= 0 else None,
            "total_sell_qty": sell_q if sell_q >= 0 else None,
            "open": round(open_r / divisor, 4) if open_r > 0 else None,
            "high": round(high_r / divisor, 4) if high_r > 0 else None,
            "low": round(low_r / divisor, 4) if low_r > 0 else None,
            "prev_close": round(close_r / divisor, 4) if close_r > 0 else None,
        })
    if mode == 3 and len(packet) >= 147:
        ltt_ms, oi_val, _oi_change = struct.unpack_from("<qdd", packet, 123)
        tick["open_interest"] = oi_val if oi_val >= 0 else None
        if ltt_ms > 1_000_000_000_000:
            tick["last_traded_time"] = datetime.fromtimestamp(ltt_ms / 1000.0, timezone.utc).isoformat()
    return tick


class SmartAPIWebSocketStream:
    """Read-only SmartWebSocketV2 client with heartbeat, exponential backoff, token renewal & REST fallback.

    Pure stdlib TLS + RFC 6455 framing (no external websocket dependency required).
    """

    def __init__(self, *, client_factory=None, on_tick=None, mode: int = 3, heartbeat_seconds: float = 10.0,
                 max_backoff_seconds: float = 120.0):
        if mode not in (1, 2, 3):
            raise ValueError("WebSocket subscription mode must be 1 (LTP), 2 (QUOTE) or 3 (SNAP_QUOTE)")
        self._client_factory = client_factory or SmartAPI
        self._on_tick = on_tick
        self.mode = mode
        self.heartbeat_seconds = heartbeat_seconds
        self.max_backoff_seconds = max_backoff_seconds
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._subscriptions: dict[str, set[str]] = {}
        self._latest_ticks: dict[tuple[str, str], dict] = {}
        self._thread: threading.Thread | None = None
        self._sock: ssl.SSLSocket | None = None
        self.state = {
            "status": "idle",
            "connected": False,
            "reconnect_attempts": 0,
            "last_connect_at": None,
            "last_tick_at": None,
            "last_pong_at": None,
            "last_error_category": None,
            "transport": "websocket_v2",
        }

    def subscribe(self, exchange_tokens: dict[str, list[str]]) -> None:
        with self._lock:
            for exch, tokens in exchange_tokens.items():
                if exch not in EXCHANGE_CODE_MAP:
                    raise ValueError(f"Unsupported exchange for streaming: {exch}")
                self._subscriptions.setdefault(exch, set()).update(str(t) for t in tokens)
            if self._sock is not None and self.state["connected"]:
                self._send_subscription_locked(action=1)

    def latest_ticks(self, *, max_age_seconds: float = 180.0) -> dict[tuple[str, str], dict]:
        now = datetime.now(timezone.utc)
        fresh = {}
        with self._lock:
            for key, tick in self._latest_ticks.items():
                try:
                    age = (now - datetime.fromisoformat(tick["received_at"])).total_seconds()
                except (KeyError, ValueError):
                    continue
                if age <= max_age_seconds:
                    fresh[key] = {**tick, "age_seconds": round(max(0.0, age), 1)}
        return fresh

    def status(self) -> dict:
        with self._lock:
            return {**self.state, "subscribed_tokens": sum(len(v) for v in self._subscriptions.values())}

    def start(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._run_loop, name="signaldesk-smartapi-ws", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            sock = self._sock
            self._sock = None
            self.state["connected"] = False
            self.state["status"] = "stopped"
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
        if self._thread:
            self._thread.join(timeout=2.0)

    def _ws_handshake(self, api: SmartAPI) -> ssl.SSLSocket:
        if not api.feed_token:
            raise RuntimeError("SmartAPI session missing feedToken required for WebSocket v2")
        raw_sock = socket.create_connection((WS_HOST, 443), timeout=10.0)
        sock = ssl.create_default_context().wrap_socket(raw_sock, server_hostname=WS_HOST)
        sock.settimeout(5.0)
        ws_key = base64.b64encode(os.urandom(16)).decode("ascii")
        auth_token = api.headers.get("Authorization", "").removeprefix("Bearer ").strip()
        req = (
            f"GET {WS_PATH} HTTP/1.1\r\n"
            f"Host: {WS_HOST}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {ws_key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n"
            f"Authorization: {auth_token}\r\n"
            f"x-api-key: {api._credentials[0]}\r\n"
            f"x-client-code: {api._credentials[1]}\r\n"
            f"x-feed-token: {api.feed_token}\r\n\r\n"
        )
        sock.sendall(req.encode("utf-8"))
        resp = b""
        while b"\r\n\r\n" not in resp and len(resp) < 16384:
            chunk = sock.recv(4096)
            if not chunk:
                break
            resp += chunk
        status_line = resp.split(b"\r\n", 1)[0].decode("ascii", errors="replace")
        if " 101 " not in status_line:
            sock.close()
            raise RuntimeError(f"SmartAPI WebSocket handshake rejected: {status_line[:80]}")
        return sock

    @staticmethod
    def _send_frame(sock: ssl.SSLSocket, opcode: int, payload: bytes) -> None:
        mask = os.urandom(4)
        length = len(payload)
        header = bytearray([0x80 | (opcode & 0x0F)])
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", length))
        header.extend(mask)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        sock.sendall(bytes(header) + masked)

    @staticmethod
    def _recv_exact(sock: ssl.SSLSocket, n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n:
            chunk = sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("WebSocket closed")
            buf.extend(chunk)
        return bytes(buf)

    def _recv_frame(self, sock: ssl.SSLSocket) -> tuple[int, bytes]:
        b1, b2 = self._recv_exact(sock, 2)
        opcode = b1 & 0x0F
        masked = bool(b2 & 0x80)
        length = b2 & 0x7F
        if length == 126:
            length = struct.unpack("!H", self._recv_exact(sock, 2))[0]
        elif length == 127:
            length = struct.unpack("!Q", self._recv_exact(sock, 8))[0]
        if length > 2_000_000:
            raise ValueError("WebSocket frame exceeds size bound")
        mask_key = self._recv_exact(sock, 4) if masked else None
        data = self._recv_exact(sock, length)
        if mask_key:
            data = bytes(b ^ mask_key[i % 4] for i, b in enumerate(data))
        return opcode, data

    def _send_subscription_locked(self, action: int = 1) -> None:
        if not self._sock or not self._subscriptions:
            return
        token_list = [
            {"exchangeType": EXCHANGE_CODE_MAP[exch], "tokens": sorted(tokens)}
            for exch, tokens in self._subscriptions.items() if tokens
        ]
        if not token_list:
            return
        msg = json.dumps({
            "correlationID": "signaldesk_ro",
            "action": action,
            "params": {"mode": self.mode, "tokenList": token_list},
        }).encode("utf-8")
        self._send_frame(self._sock, 0x1, msg)

    def _run_loop(self) -> None:
        attempt = 0
        while not self._stop.is_set():
            sock = None
            try:
                api = self._client_factory()
                sock = self._ws_handshake(api)
                with self._lock:
                    self._sock = sock
                    self.state.update({
                        "status": "connected",
                        "connected": True,
                        "reconnect_attempts": attempt,
                        "last_connect_at": datetime.now(timezone.utc).isoformat(),
                        "last_error_category": None,
                    })
                    self._send_subscription_locked(action=1)
                attempt = 0
                last_ping = time.monotonic()
                while not self._stop.is_set():
                    if time.monotonic() - last_ping >= self.heartbeat_seconds:
                        self._send_frame(sock, 0x1, b"ping")
                        last_ping = time.monotonic()
                    try:
                        opcode, payload = self._recv_frame(sock)
                    except TimeoutError:
                        continue
                    if opcode == 0x8:  # close
                        break
                    if opcode == 0x9:  # ping -> pong
                        self._send_frame(sock, 0xA, payload)
                        continue
                    if opcode == 0x1 and payload.strip().lower() == b"pong":
                        with self._lock:
                            self.state["last_pong_at"] = datetime.now(timezone.utc).isoformat()
                        continue
                    if opcode == 0x2:
                        tick = parse_smart_ws_packet(payload)
                        if tick:
                            with self._lock:
                                self._latest_ticks[(tick["exchange"], tick["token"])] = tick
                                self.state["last_tick_at"] = tick["received_at"]
                            if self._on_tick:
                                self._on_tick(tick)
            except Exception as exc:
                attempt += 1
                cat = getattr(exc, "failure_category", None) or (
                    "authentication_failed" if "login" in str(exc).lower() or "feedtoken" in str(exc).lower()
                    else "websocket_transport_failure"
                )
                with self._lock:
                    self.state.update({
                        "status": "reconnecting",
                        "connected": False,
                        "reconnect_attempts": attempt,
                        "last_error_category": cat,
                    })
            finally:
                with self._lock:
                    if self._sock is sock:
                        self._sock = None
                    self.state["connected"] = False
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass
            backoff = min(self.max_backoff_seconds, 2.0 * (2 ** min(attempt - 1, 6))) if attempt else 2.0
            self._stop.wait(backoff)
