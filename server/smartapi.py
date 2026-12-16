"""Read-only SmartAPI transport. No order, stream, or delivery endpoints."""
import base64
import hashlib
import hmac
import json
import os
import struct
import time
import re
from collections import deque
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BASE = "https://apiconnect.angelone.in"
MASTER = "https://margincalculator.angelone.in/OpenAPI_File/files/OpenAPIScripMaster.json"
DEFAULT_MASTER_CACHE = Path(__file__).resolve().parents[1] / "runtime" / "angel-instrument-master.json"
_MASTER_CACHE = {"path": None, "mtime": None, "data": None, "failed_at": 0.0}
LIMITS = {"ONE_MINUTE": 30, "THREE_MINUTE": 60, "FIVE_MINUTE": 100,
          "TEN_MINUTE": 100, "FIFTEEN_MINUTE": 200, "THIRTY_MINUTE": 200,
          "ONE_HOUR": 400, "ONE_DAY": 2000}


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
    except (URLError, TimeoutError, ValueError, OSError):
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
    def __init__(self, *, base=None, observer=None):
        base = base or os.getenv('SIGNALDESK_SMARTAPI_BASE') or BASE
        if base not in (BASE, 'https://apiconnect-v2.angelone.in'):
            raise ValueError('Only documented Angel hosts are allowed')
        self.base, self.observer = base, observer
        required = ("ANGEL_API_KEY", "ANGEL_CLIENT_CODE", "ANGEL_PIN", "ANGEL_TOTP_SECRET")
        if any(not os.getenv(key) for key in required):
            raise RuntimeError("Missing ANGEL_API_KEY, ANGEL_CLIENT_CODE, ANGEL_PIN or ANGEL_TOTP_SECRET.")
        self.calls = deque()
        self.headers = {"Accept": "application/json", "X-PrivateKey": os.environ["ANGEL_API_KEY"],
                        "X-UserType": "USER", "X-SourceID": "WEB",
                        "X-ClientLocalIP": "127.0.0.1",
                        "X-ClientPublicIP": os.getenv("ANGEL_PUBLIC_IP") or "127.0.0.1",
                        "X-MACAddress": os.getenv("ANGEL_MAC_ADDRESS") or "00:00:00:00:00:00"}
        try:
            secret = os.environ["ANGEL_TOTP_SECRET"].replace(" ", "").upper()
            key = base64.b32decode(secret + "=" * (-len(secret) % 8))
            digest = hmac.new(key, struct.pack(">Q", int(time.time()) // 30), hashlib.sha1).digest()
            offset = digest[-1] & 15
            otp = str((struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7fffffff) % 1000000).zfill(6)
        except Exception:
            raise RuntimeError("Invalid local TOTP configuration.") from None
        result = self.request('login', "/rest/auth/angelbroking/user/v1/loginByPassword",
                           {"clientcode": os.environ["ANGEL_CLIENT_CODE"],
                            "password": os.environ["ANGEL_PIN"], "totp": otp}, self.headers)
        if not result.get("status") or not (result.get("data") or {}).get("jwtToken"):
            raise RuntimeError("SmartAPI login rejected; verify local credentials and account access.")
        self.headers["Authorization"] = "Bearer " + result["data"]["jwtToken"]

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
        now = time.monotonic()
        while self.calls and now - self.calls[0] >= 3600:
            self.calls.popleft()
        if len(self.calls) >= 1800:
            raise RuntimeError("Local hourly request budget reached; retry later.")
        if self.calls:
            time.sleep(max(0, 2 - (now - self.calls[-1])))
        self.calls.append(time.monotonic())
        from zoneinfo import ZoneInfo
        ist = ZoneInfo("Asia/Kolkata")
        result = self.request('history', "/rest/secure/angelbroking/historical/v1/getCandleData",
                           {"exchange": exchange, "symboltoken": str(token), "interval": interval,
                            "fromdate": start.astimezone(ist).strftime("%Y-%m-%d %H:%M"),
                            "todate": end.astimezone(ist).strftime("%Y-%m-%d %H:%M")}, self.headers)
        if not result.get("status"):
            raise RuntimeError("SmartAPI candle request rejected; check entitlement, session and throttling.")
        return result.get("data") or []

    def quotes(self, exchange_tokens):
        """Bounded read-only FULL quote batch; no order/position operations."""
        if not exchange_tokens or set(exchange_tokens)-{'NSE','BSE','MCX'} or sum(len(v) for v in exchange_tokens.values())>50:
            raise ValueError('Use at most 50 supported exchange tokens per quote batch')
        now=time.monotonic()
        while self.calls and now-self.calls[0]>=3600:self.calls.popleft()
        if len(self.calls)>=1800:raise RuntimeError('Local hourly request budget reached')
        if self.calls:time.sleep(max(0,2-(now-self.calls[-1])))
        self.calls.append(time.monotonic())
        result=self.request('quote','/rest/secure/angelbroking/market/v1/quote',
            {'mode':'FULL','exchangeTokens':{k:[str(t) for t in v] for k,v in exchange_tokens.items()}},self.headers)
        if not result.get('status'):raise RuntimeError('SmartAPI quote request rejected: '+sanitized(result.get('message',''))[:160])
        return result.get('data') or {}


def resolve(master, exchange, symbol):
    matches = [row for row in master if row.get("exch_seg") == exchange and row.get("symbol") == symbol]
    if len(matches) != 1:
        raise ValueError(f"Expected one exact instrument match for {exchange}:{symbol}; found {len(matches)}.")
    return {key: matches[0].get(key) for key in ("symbol", "name", "token", "exch_seg", "instrumenttype")}
