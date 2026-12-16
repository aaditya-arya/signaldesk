"""Continuous paper research engine. Acquires data; never sends orders or messages."""
import hashlib
import io
import json
import os
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from .engine_store import artifact, candle_rows, connect, get_state, initialize, put_state, save_candles, stamp, utcnow
from .extraction import extract, parse_feed
from .smartapi import MASTER, SmartAPI, resolve

IST = ZoneInfo("Asia/Kolkata")
NSE_RSS = "https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml"
OFFICIAL_HOSTS = {"nsearchives.nseindia.com", "nsearchives.nseindia.in", "archives.nseindia.com", "www.bseindia.com", "bseindia.com"}


def fetch_bytes(url, *, maximum=3_000_000, timeout=15):
    request = Request(url, headers={"User-Agent": "SignalDesk/0.2 personal-paper-research", "Accept": "application/rss+xml, application/xml, application/pdf, application/json"})
    try:
        with urlopen(request, timeout=timeout) as response:
            if urlparse(response.url).hostname != urlparse(url).hostname:
                raise RuntimeError("Source redirected to a different host; review required")
            data = response.read(maximum + 1)
            if len(data) > maximum:
                raise RuntimeError("Source exceeds the configured size limit")
            return data
    except HTTPError as error:
        raise RuntimeError(f"Source returned HTTP {error.code}") from None
    except (URLError, TimeoutError, OSError):
        raise RuntimeError("Source network timeout or connection failure") from None


def telegram_check():
    token, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat:
        return {"status": "missing_configuration", "delivery": "paper"}
    # URLs contain the token: never log exception text or persist these responses.
    try:
        for method, body in (("getMe", {}), ("getChat", {"chat_id": chat})):
            request = Request("https://api.telegram.org/bot" + token + "/" + method,
                              data=urlencode(body).encode())
            with urlopen(request, timeout=15) as response:
                result = json.load(response)
            if not result.get("ok"):
                return {"status": "not_verified", "delivery": "paper"}
        return {"status": "bot_and_chat_verified", "delivery": "paper", "checked_at": stamp()}
    except Exception:
        return {"status": "credentials_or_network_not_verified", "delivery": "paper"}


class Engine:
    def __init__(self, app):
        self.app, self.path = app, app.state.database
        self.root = Path(__file__).resolve().parents[1]
        self.runtime = self.root / "runtime"
        self.inbox = self.runtime / "inbox"
        self.inbox.mkdir(parents=True, exist_ok=True)
        self.universe = list(dict.fromkeys(s.strip().upper() for s in os.getenv("SIGNALDESK_UNIVERSE", "RVNL,RAILTEL,IRCON,KEC,KPIL,NCC,NBCC,PNCINFRA,LT,REPL").split(",") if s.strip()))
        if not 1 <= len(self.universe) <= 30:
            raise ValueError("The first engine supports a focused universe of 1 to 30 symbols")
        self.market = os.getenv("SIGNALDESK_MARKET_BENCHMARK", "Nifty 50")
        self.sector = os.getenv("SIGNALDESK_SECTOR_BENCHMARK", "Nifty Infra")
        self.interval = max(120, int(os.getenv("SIGNALDESK_POLL_SECONDS", "300")))
        self.history_days = min(90, max(2, int(os.getenv("SIGNALDESK_HISTORY_DAYS", "14"))))
        self.daily_days = min(1900, max(30, int(os.getenv("SIGNALDESK_DAILY_HISTORY_DAYS", "730"))))
        self.stop_event, self.wake = threading.Event(), threading.Event()
        self.owner, self.client, self.master = uuid.uuid4().hex, None, None
        self.master_day, self.client_day, self.lock_handle = None, None, None
        self.first_cycle = True
        self.thread = None
        initialize(self.path)

    def start(self):
        # OS locks release on process exit, so a crash does not delay restart.
        lock_path = self.runtime / ("collector-" + hashlib.sha256(str(Path(self.path).resolve()).encode()).hexdigest()[:16] + ".lock")
        handle = lock_path.open("a+b")
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            return
        self.lock_handle = handle
        with connect(self.path) as db:
            db.execute("DELETE FROM engine_lease WHERE name='collector'")
        self.thread = threading.Thread(target=self.run, name="signaldesk-paper-engine", daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        self.wake.set()
        if self.thread:
            self.thread.join(timeout=3)

    def lease(self):
        now = utcnow()
        with connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM engine_lease WHERE name='collector'").fetchone()
            if row and row["owner"] != self.owner and row["expires_at"] > stamp(now):
                return False
            db.execute("INSERT INTO engine_lease VALUES ('collector', ?, ?) ON CONFLICT(name) DO UPDATE SET owner=excluded.owner,expires_at=excluded.expires_at",
                       (self.owner, stamp(now + timedelta(minutes=5))))
        return True

    def progress(self, phase, **fields):
        self.lease()
        current = get_state(self.path, "collector", {})
        put_state(self.path, "collector", {**current, "status": "running", "phase": phase, "heartbeat_at": stamp(), **fields})

    def source_status(self, source, success, reason=None):
        previous = get_state(self.path, "source:" + source, {})
        failures = 0 if success else min(6, previous.get("failures", 0) + 1)
        delay = min(14400, 900 * 2 ** max(0, failures - 1))
        put_state(self.path, "source:" + source,
                  {"status": "ok" if success else "backoff", "last_attempt": stamp(),
                   "last_success": stamp() if success else previous.get("last_success"), "failures": failures,
                   "next_attempt": stamp(utcnow() + timedelta(seconds=self.interval if success else delay)), "reason": reason})

    def due(self, source):
        state = get_state(self.path, "source:" + source, {})
        return not state.get("next_attempt") or state["next_attempt"] <= stamp()

    def ingest_feed(self, source, url):
        if not self.due(source):
            return
        self.progress("Reading " + source)
        try:
            data = fetch_bytes(url, timeout=10)
            digest = artifact(self.path, url, data, "application/rss+xml")
            rows = parse_feed(data, source, utcnow(), self.universe)
            with connect(self.path) as db:
                for row in rows:
                    extraction = row.pop("extraction")
                    row["artifact_sha256"] = digest
                    previous = db.execute("SELECT first_seen,payload,extraction FROM engine_filings WHERE source_key=?", (row["source_key"],)).fetchone()
                    if previous:
                        old = json.loads(previous["payload"])
                        if "document_sha256" not in old:
                            row["first_seen"] = old["first_seen"]
                            db.execute("UPDATE engine_filings SET payload=?,extraction=? WHERE source_key=?",
                                       (json.dumps(row), json.dumps(extraction), row["source_key"]))
                        continue
                    db.execute("INSERT OR IGNORE INTO engine_filings (source_key,source,published_at,first_seen,ticker,payload,extraction) VALUES (?,?,?,?,?,?,?)",
                               (row["source_key"], source, row["published_at"], stamp(datetime.fromisoformat(row["first_seen"])), row["ticker"], json.dumps(row), json.dumps(extraction)))
            self.source_status(source, True)
        except Exception as error:
            self.source_status(source, False, str(error) if isinstance(error, RuntimeError) else "Feed parsing failed; raw artifact retained when available")

    def ingest_documents(self):
        from pypdf import PdfReader
        with connect(self.path) as db:
            done = {row["sha256"] for row in db.execute("SELECT sha256,extraction FROM engine_documents")
                    if json.loads(row["extraction"]).get("document_parser_version") == 3}
        for path in list(self.inbox.glob("*.pdf"))[:20] + list(self.inbox.glob("*.txt"))[:20]:
            if path.stat().st_size > 12_000_000:
                continue
            data = path.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            if digest in done:
                continue
            self.progress("Extracting saved filing documents")
            try:
                if path.suffix.lower() == ".pdf":
                    reader = PdfReader(io.BytesIO(data))
                    if len(reader.pages) > 150:
                        raise ValueError("Document has too many pages")
                    pages = [{"page": i + 1, "text": page.extract_text() or ""} for i, page in enumerate(reader.pages)]
                    text = "\n".join(page["text"] for page in pages)[:500000]
                else:
                    text = data.decode("utf-8-sig")[:500000]
                    pages = [{"page": 1, "text": text}]
                extraction = extract(text)
                extraction.update(page_count=len(pages), evidence_pages=[p for p in pages if extract(p["text"])["amount_candidates"]][:20],
                                  text_extraction_only=True, ocr_required=any(len(p["text"].strip()) < 30 for p in pages), document_parser_version=3)
                if extraction["ocr_required"]:
                    extraction["needs_review"].append("Scanned/empty pages require OCR and visual verification")
                artifact(self.path, "local-inbox:" + path.name, data, "application/pdf" if path.suffix.lower() == ".pdf" else "text/plain")
                with connect(self.path) as db:
                    db.execute("""INSERT INTO engine_documents VALUES (?,?,?,?,?) ON CONFLICT(sha256)
                                  DO UPDATE SET text=excluded.text,extraction=excluded.extraction""", (digest, path.name, stamp(), text, json.dumps(extraction)))
                    # Link downloaded text candidates to the original feed record; keep facts unverified.
                    linked = db.execute("SELECT id,payload FROM engine_filings WHERE source_key=?", (path.stem.removeprefix("nse-"),)).fetchone()
                    if linked:
                        payload = json.loads(linked["payload"])
                        payload["document_sha256"] = digest
                        lead_extraction = extraction
                        if not text.strip():
                            lead_extraction = {**extract(payload["title"] + " " + payload.get("description", "")),
                                               "ocr_required": True, "needs_review": extraction["needs_review"]}
                        db.execute("UPDATE engine_filings SET payload=?,extraction=? WHERE id=?", (json.dumps(payload), json.dumps(lead_extraction), linked["id"]))
            except Exception:
                put_state(self.path, "document:" + digest, {"status": "review_needed", "reason": "PDF/text extraction failed or exceeded limits; original file preserved"})

    def download_official_documents(self):
        with connect(self.path) as db:
            rows = db.execute("SELECT source_key,payload FROM engine_filings WHERE source='nse_rss' ORDER BY published_at DESC LIMIT 20").fetchall()
        attempted = 0
        for row in rows:
            source = json.loads(row["payload"])
            url = source["url"]
            key = "filing_pdf:" + row["source_key"]
            destination = self.inbox / ("nse-" + row["source_key"] + ".pdf")
            if destination.exists() or not self.due(key) or attempted >= 4:
                continue
            if urlparse(url).scheme != "https" or urlparse(url).hostname not in OFFICIAL_HOSTS or not urlparse(url).path.lower().endswith(".pdf"):
                continue
            attempted += 1
            self.progress("Downloading official filing PDFs")
            try:
                data = fetch_bytes(url, maximum=12_000_000, timeout=15)
                if not data.startswith(b"%PDF-"):
                    raise RuntimeError("Official attachment did not return a PDF")
                destination.write_bytes(data)
                artifact(self.path, url, data, "application/pdf")
                self.source_status(key, True)
            except Exception:
                self.source_status(key, False, "Official PDF unavailable; source link retained for review")

    def instruments(self):
        today = utcnow().astimezone(IST).date()
        if self.master_day != today:
            self.master = None
        if self.master is None:
            cache = self.runtime / "angel-instrument-master.json"
            if cache.exists() and utcnow().timestamp() - cache.stat().st_mtime < 86400:
                self.master = json.loads(cache.read_text(encoding="utf-8"))
            else:
                self.progress("Downloading Angel instrument master")
                raw = fetch_bytes(MASTER, maximum=50_000_000, timeout=30)
                self.master = json.loads(raw)
                cache.write_bytes(raw)
            self.master_day = today
        selected = []
        stocks = []
        for ticker in self.universe:
            for series in ("EQ", "BE", "SM"):
                symbol = ticker + "-" + series
                if any(row.get("exch_seg") == "NSE" and row.get("symbol") == symbol for row in self.master):
                    stocks.append(("stock", symbol))
                    break
        for role, symbol in stocks + [("market", self.market), ("sector", self.sector)]:
            try:
                instrument = {**resolve(self.master, "NSE", symbol), "role": role}
                with connect(self.path) as db:
                    previous = db.execute("SELECT token FROM engine_instruments WHERE symbol=?", (symbol,)).fetchone()
                    if previous and previous[0] != instrument["token"]:
                        raise ValueError("Instrument token changed; historical identity review required")
                    db.execute("INSERT INTO engine_instruments VALUES (?,?,?,?) ON CONFLICT(symbol) DO UPDATE SET token=excluded.token,role=excluded.role,payload=excluded.payload",
                               (symbol, instrument["token"], role, json.dumps(instrument)))
                selected.append(instrument)
            except ValueError:
                put_state(self.path, "instrument:" + symbol, {"status": "review_needed", "reason": "Exact current symbol/token mapping is unavailable"})
        return selected

    def collect_market(self):
        source = get_state(self.path, "source:smartapi", {})
        if not self.due("smartapi") and (not self.first_cycle or source.get("status") == "backoff"):
            return
        try:
            instruments = self.instruments()
            self.progress("Authenticating read-only SmartAPI")
            if self.client is None or self.client_day != utcnow().astimezone(IST).date():
                self.client = SmartAPI()
                self.client_day = utcnow().astimezone(IST).date()
            for instrument in instruments:
                if self.stop_event.is_set():
                    return
                symbol = instrument["symbol"]
                for interval, days in (("FIVE_MINUTE", self.history_days), ("ONE_DAY", self.daily_days)):
                    self.progress("Collecting market history", current_symbol=symbol, current_interval=interval)
                    now = utcnow()
                    checkpoint_key = "checkpoint:" + symbol + ":" + interval
                    checkpoint = get_state(self.path, checkpoint_key)
                    if checkpoint and interval == "ONE_DAY" and checkpoint["date"] == now.astimezone(IST).date().isoformat():
                        continue
                    start = now - timedelta(days=days)
                    if checkpoint:
                        start = max(start, datetime.fromisoformat(checkpoint["end"]) - timedelta(days=2 if interval == "ONE_DAY" else 1))
                    start = start.astimezone(IST)
                    if interval == "ONE_DAY":
                        start = start.replace(hour=0, minute=0, second=0, microsecond=0)
                    else:
                        start = start.replace(second=0, microsecond=0)
                    rows = self.client.candles("NSE", instrument["token"], interval, start, now)
                    artifact(self.path, f"smartapi:{symbol}:{interval}", json.dumps({"symbol": symbol, "interval": interval, "rows": rows}).encode(), "application/json")
                    save_candles(self.path, symbol, interval, rows, utcnow())
                    put_state(self.path, checkpoint_key, {"start": start.isoformat(), "end": now.isoformat(), "date": now.astimezone(IST).date().isoformat(), "returned_rows": len(rows)})
            self.source_status("smartapi", True)
        except Exception as error:
            self.client = None
            self.source_status("smartapi", False, str(error) if isinstance(error, RuntimeError) else "Market validation failed; raw response retained when available")

    def fill_verified_outcomes(self):
        from .app import apply_paper_prices, database
        from .paper import Evidence, Prices
        with connect(self.path) as db:
            runs = db.execute("SELECT event_id,evidence,jobs FROM paper_runs").fetchall()
        for row in runs:
            evidence = Evidence.model_validate_json(row["evidence"])
            if evidence.mode != "real":
                continue
            prices = evidence.prices.model_dump(mode="json")
            start = min(datetime.fromisoformat(j["entry_at"]) for j in json.loads(row["jobs"]).values())
            missing_identity = False
            for series in prices.values():
                with connect(self.path) as db:
                    identity = db.execute("SELECT token FROM engine_instruments WHERE symbol=?", (series["symbol"],)).fetchone()
                    seen = db.execute("SELECT MAX(last_seen) FROM engine_candles WHERE symbol=? AND interval='FIVE_MINUTE'", (series["symbol"],)).fetchone()[0]
                if not identity or identity[0] != series["token"] or series["exchange"] != "NSE":
                    missing_identity = True
                    break
                series["candles"] = candle_rows(self.path, series["symbol"], start=start)
                series["retrieved_at"] = seen or stamp()
            if missing_identity:
                put_state(self.path, "paper:" + str(row["event_id"]), {"status": "review_needed", "reason": "Cached instrument identity does not match the reviewed paper run"})
                continue
            try:
                with database(self.app, write=True) as db:
                    apply_paper_prices(db, row["event_id"], evidence, json.loads(row["jobs"]), Prices.model_validate(prices), utcnow())
            except Exception:
                put_state(self.path, "paper:" + str(row["event_id"]), {"status": "review_needed", "reason": "Outcome update requires price/identity review"})

    def cycle(self):
        self.progress("Starting acquisition cycle", cycle_started_at=stamp())
        query = "(" + " OR ".join(self.universe) + ") (order OR contract OR cancellation) when:30d"
        media = "https://news.google.com/rss/search?" + urlencode({"q": query, "hl": "en-IN", "gl": "IN", "ceid": "IN:en"})
        self.ingest_feed("media_rss", media)
        self.ingest_feed("nse_rss", NSE_RSS)
        self.download_official_documents()
        self.ingest_documents()
        self.collect_market()
        self.progress("Measuring reviewed event outcomes")
        self.fill_verified_outcomes()
        self.measure_research()
        self.progress("Updating learner readiness")
        from .learning import update_model
        update_model(self.path)
        if not get_state(self.path, "telegram"):
            put_state(self.path, "telegram", telegram_check())
        put_state(self.path, "collector", {"status": "waiting", "phase": "Waiting for next collection cycle", "heartbeat_at": stamp(),
                                           "last_cycle_completed_at": stamp(), "next_cycle_at": stamp(utcnow() + timedelta(seconds=self.interval))})

    def measure_research(self):
        """Diagnostic intraday reactions; never enter verified outcomes or training."""
        from .intelligence import excess_return
        market = {datetime.fromisoformat(c["timestamp"]): c for c in candle_rows(self.path, self.market)}
        sector = {datetime.fromisoformat(c["timestamp"]): c for c in candle_rows(self.path, self.sector)}
        with connect(self.path) as db:
            filings = db.execute("SELECT id,ticker,payload,reactions FROM engine_filings ORDER BY published_at DESC LIMIT 250").fetchall()
            stock_symbols = {row["symbol"].rsplit("-", 1)[0]: row["symbol"] for row in db.execute("SELECT symbol FROM engine_instruments WHERE role='stock'")}
        for filing in filings:
            source = json.loads(filing["payload"])
            stock = {datetime.fromisoformat(c["timestamp"]): c for c in candle_rows(self.path, stock_symbols.get(filing["ticker"], filing["ticker"] + "-EQ"))}
            baseline = datetime.fromisoformat(source["published_at"]) + timedelta(seconds=60)
            entries = sorted(t for t in stock if t >= baseline and t in market and t in sector)
            local_baseline = baseline.astimezone(IST)
            if "09:15" <= local_baseline.strftime("%H:%M") < "15:30":
                rounded = local_baseline.replace(second=0, microsecond=0)
                if rounded < local_baseline:
                    rounded += timedelta(minutes=1)
                rounded += timedelta(minutes=(-rounded.minute) % 5)
                entries = [rounded] if rounded in stock and rounded in market and rounded in sector else []
            else:
                entries = [t for t in entries if t.astimezone(IST).strftime("%H:%M") == "09:15"]
            jobs = json.loads(filing["reactions"])
            for horizon, minutes in (("5m", 5), ("15m", 15), ("1h", 60)):
                if source.get("entity_role") not in {"issuer_candidate", "beneficiary_candidate"}:
                    jobs[horizon] = {"status": "pending", "reason": "Mentioned company's role is unverified or appears to be the awarding customer"}
                    continue
                if jobs.get(horizon, {}).get("status") == "raw_unadjusted" and jobs[horizon].get("calculation_version") == 2:
                    continue
                if not entries:
                    jobs[horizon] = {"status": "pending", "reason": "No cached aligned entry bar after source timestamp"}
                    continue
                entry = entries[0]
                # Do not silently jump across days when the beginning of history is missing.
                if (entry - baseline).total_seconds() > 3 * 86400:
                    jobs[horizon] = {"status": "pending", "reason": "Entry coverage missing near source publication"}
                    continue
                expected = [entry + timedelta(minutes=i) for i in range(0, minutes, 5)]
                if any(t.astimezone(IST).date() != entry.astimezone(IST).date() for t in expected) or any(t not in series for series in (stock, market, sector) for t in expected):
                    jobs[horizon] = {"status": "pending", "reason": "Missing aligned bars or session calendar required"}
                    continue
                if any(stock[t]["volume"] <= 0 for t in expected):
                    jobs[horizon] = {"status": "pending", "reason": "Zero-volume stock bars require liquidity review"}
                    continue
                values, audit = [], {}
                for role, series in (("stock", stock), ("market", market), ("sector", sector)):
                    opening, closing = series[entry]["open"], series[expected[-1]]["close"]
                    values.append(100 * (closing / opening - 1))
                    audit[role] = {"entry_open": opening, "exit_close": closing, "bars": len(expected)}
                jobs[horizon] = {"status": "raw_unadjusted", "entry_at": stamp(entry), "observed_at": stamp(expected[-1] + timedelta(minutes=5)),
                                 "calculation_version": 2,
                                 "stock_return_pct": values[0], "market_return_pct": values[1], "sector_return_pct": values[2],
                                 "excess_return_pct": excess_return(*values), "prices": audit,
                                 "available_at": stamp(), "publication_basis": source["publication_basis"],
                                 "warning": "Retrospective raw diagnostic. Source facts and adjustments unverified; excluded from training and alerts."}
            for horizon in ("1D", "5D", "20D", "60D"):
                jobs.setdefault(horizon, {"status": "pending", "reason": "Reviewed official event/calendar/adjustments required for validated daily outcomes"})
            with connect(self.path) as db:
                db.execute("UPDATE engine_filings SET reactions=? WHERE id=?", (json.dumps(jobs), filing["id"]))

    def run(self):
        try:
            while not self.stop_event.is_set():
                if self.lease():
                    try:
                        self.cycle()
                    except Exception:
                        put_state(self.path, "collector", {"status": "error", "phase": "Cycle interrupted; retry scheduled", "heartbeat_at": stamp()})
                    self.first_cycle = False
                self.wake.wait(self.interval)
                self.wake.clear()
        finally:
            with connect(self.path) as db:
                db.execute("DELETE FROM engine_lease WHERE name='collector' AND owner=?", (self.owner,))
            if self.lock_handle:
                self.lock_handle.close()
