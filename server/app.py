import json
import os
import secrets
import sqlite3
import threading
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timezone
from math import isfinite
from pathlib import Path
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, HttpUrl, model_validator

from .demo import DEMO_DATE, seed_events, seed_outcomes
from .intelligence import HORIZONS, alert_decision, excess_return, summarize_history
from .paper import Evidence, Prices, digest, measure, schedule, text_digest, validate_evidence
from . import runtime_version

ROOT = Path(__file__).resolve().parents[1]
DEFAULTS = {"minimum_materiality": 15, "minimum_comparables": 25, "minimum_success": 75}
NonNegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Percentage = Annotated[float, Field(ge=0, le=100)]
Return = Annotated[float, Field(ge=-100, allow_inf_nan=False)]
Horizon = Literal["5m", "15m", "1h", "1D", "5D", "20D", "60D"]


class Peer(BaseModel):
    company: str = Field(min_length=1, max_length=100)
    value_cr: NonNegative
    annual_revenue_cr: Annotated[float, Field(gt=0, allow_inf_nan=False)]
    duration_months: int | None = Field(default=None, gt=0)


class Event(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    source_id: str = Field(min_length=1, max_length=120)
    company: str = Field(min_length=1, max_length=120)
    ticker: str = Field(min_length=1, max_length=24)
    exchange: Literal["NSE", "BSE"]
    sector: str = Field(min_length=1, max_length=80)
    kind: Literal["win", "cancellation"]
    published_at: AwareDatetime
    order_value_cr: NonNegative
    annual_revenue_cr: Annotated[float, Field(gt=0, allow_inf_nan=False)]
    duration_months: int | None = Field(default=None, gt=0)
    contract_status: Literal["confirmed", "mou", "cancelled", "unconfirmed"]
    verified: bool = False
    extraction_verified: bool = False
    priced_in: bool | None = None
    pre_event_return_pct: Return | None = None
    source_url: HttpUrl | None = None
    peers: list[Peer] = Field(default_factory=list, max_length=50)
    notes: str = Field(default="", max_length=3000)

    @model_validator(mode="after")
    def validate_source_and_time(self):
        if not isfinite(self.order_value_cr / self.annual_revenue_cr * 100):
            raise ValueError("The order-to-revenue ratio must be finite.")
        if self.verified and self.source_url is None:
            raise ValueError("Verified filings require a source URL.")
        if self.published_at > datetime.now(timezone.utc):
            raise ValueError("Publication time cannot be in the future.")
        return self


class Outcome(BaseModel):
    horizon: Horizon
    observed_at: AwareDatetime
    stock_return_pct: Return
    market_return_pct: Return
    sector_return_pct: Return


class PaperImport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event: Event
    evidence: Evidence


class Settings(BaseModel):
    minimum_materiality: Annotated[float, Field(ge=0, le=1000)] = DEFAULTS["minimum_materiality"]
    minimum_comparables: Annotated[int, Field(ge=1, le=1_000_000)] = DEFAULTS["minimum_comparables"]
    minimum_success: Percentage = DEFAULTS["minimum_success"]


class Simulation(Settings):
    order_value_cr: NonNegative
    annual_revenue_cr: Annotated[float, Field(gt=0, allow_inf_nan=False)]
    comparable_count: int = Field(ge=0, le=1_000_000)
    successes: int = Field(ge=0)
    verified: bool = True
    extraction_verified: bool = True
    priced_in: bool | None = False
    actionable: bool = True

    @model_validator(mode="after")
    def validate_counts(self):
        if self.successes > self.comparable_count:
            raise ValueError("Successes cannot exceed the number of comparable events.")
        if not isfinite(self.order_value_cr / self.annual_revenue_cr * 100):
            raise ValueError("The order-to-revenue ratio must be finite.")
        return self


@contextmanager
def database(app: FastAPI, *, write: bool = False):
    connection = sqlite3.connect(app.state.database, timeout=10)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            if write:
                connection.execute("BEGIN IMMEDIATE")
            yield connection
    finally:
        connection.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    from .config import load_environment
    load_environment(os.getenv("SIGNALDESK_ENV_FILE", str(ROOT / ".env")))
    app.state.demo = os.getenv("SIGNALDESK_DEMO", "1") != "0"
    app.state.fixture = not app.state.demo and os.getenv("SIGNALDESK_PAPER_FIXTURES", "0") == "1"
    name = "signaldesk-demo.sqlite3" if app.state.demo else "signaldesk-paper-fixture.sqlite3" if app.state.fixture else "signaldesk.sqlite3"
    app.state.database = os.getenv("SIGNALDESK_DB", str(ROOT / name))

    from . import operating_focus
    commodity_mode = (not app.state.demo and not app.state.fixture
                      and not operating_focus.equities_enabled())

    if not commodity_mode:
        with database(app, write=True) as db:
            db.execute("CREATE TABLE IF NOT EXISTS workspace (mode TEXT NOT NULL)")
            mode = "demo" if app.state.demo else "paper-fixture" if app.state.fixture else "production"
            registered = db.execute("SELECT mode FROM workspace").fetchone()
            if registered is None:
                db.execute("INSERT INTO workspace VALUES (?)", (mode,))
            elif registered["mode"] != mode:
                raise RuntimeError("The database belongs to a different workspace mode.")
            db.execute("""
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY,
                    exchange TEXT NOT NULL,
                    source_id TEXT NOT NULL,
                    published_at TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    history TEXT NOT NULL,
                    UNIQUE(exchange, source_id)
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS outcomes (
                    event_id INTEGER NOT NULL,
                    horizon TEXT NOT NULL,
                    observed_at TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    PRIMARY KEY(event_id, horizon)
                )
            """)
            # Conservative migration: legacy data's local availability is unknown until now.
            for table in ("events", "outcomes"):
                columns = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
                if "available_at" not in columns:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN available_at TEXT")
                db.execute(f"UPDATE {table} SET available_at = ? WHERE available_at IS NULL", (normalize(datetime.now(timezone.utc)),))
            db.execute("""CREATE TABLE IF NOT EXISTS paper_runs (
                event_id INTEGER PRIMARY KEY, import_hash TEXT NOT NULL,
                evidence TEXT NOT NULL, audit TEXT NOT NULL, jobs TEXT NOT NULL
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS paper_price_batches (
                event_id INTEGER NOT NULL, sha256 TEXT NOT NULL, received_at TEXT NOT NULL,
                payload TEXT NOT NULL, PRIMARY KEY(event_id, sha256)
            )""")
            if app.state.demo and db.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0:
                for index, (event, history) in enumerate(seed_events()):
                    event_id = insert_event(db, event, history)
                    for horizon, outcome in seed_outcomes(event, 3 if index < 4 else 4).items():
                        insert_outcome(db, event_id, horizon, outcome)
    app.state.engine = None
    app.state.live_paper = None
    if not app.state.demo and not app.state.fixture:
        if not commodity_mode:
            from .engine_store import initialize
            initialize(app.state.database)
            if os.getenv("SIGNALDESK_ENGINE", "0") == "1":
                from .engine import Engine
                app.state.engine = Engine(app)
                app.state.engine.start()
        if os.getenv('SIGNALDESK_LIVE_PAPER','0')=='1':
            from .live_paper import LivePaper
            app.state.live_paper=LivePaper()
            app.state.live_paper.start()
            # Pre-warm dashboard read caches asynchronously so initial UI loads instantly
            def _warm_dashboard_caches():
                from . import operating_focus
                if not operating_focus.equities_enabled():
                    return
                import time as _t
                _t.sleep(3)
                try:
                    product_pipeline()
                except Exception:
                    pass
                try:
                    service = app.state.live_paper
                    if service:
                        _ttl_cache('live_status_compact', 20.0, lambda: json.dumps(service.status(compact=True), ensure_ascii=False, allow_nan=False, separators=(',', ':')))
                except Exception:
                    pass
                try:
                    product_news(filter='important', q='', limit=6, offset=0, company=None)
                except Exception:
                    pass
                try:
                    commodity_status()
                except Exception:
                    pass
            threading.Thread(target=_warm_dashboard_caches, name='dashboard-cache-warm', daemon=True).start()
    try:
        yield
    finally:
        if app.state.engine:
            app.state.engine.stop()
        if app.state.live_paper:
            app.state.live_paper.stop()


def normalize(timestamp: datetime) -> str:
    return timestamp.astimezone(timezone.utc).isoformat(timespec="microseconds")


def insert_event(db, event, history):
    published = normalize(datetime.fromisoformat(event["published_at"]))
    return db.execute(
        "INSERT INTO events (exchange, source_id, published_at, payload, history, available_at) VALUES (?, ?, ?, ?, ?, ?)",
        (event["exchange"], event["source_id"], published, json.dumps(event), json.dumps(history), normalize(datetime.now(timezone.utc))),
    ).lastrowid


def insert_outcome(db, event_id, horizon, outcome):
    observed = normalize(datetime.fromisoformat(outcome["observed_at"]))
    db.execute("INSERT INTO outcomes (event_id, horizon, observed_at, payload, available_at) VALUES (?, ?, ?, ?, ?)",
               (event_id, horizon, observed, json.dumps(outcome), normalize(datetime.now(timezone.utc))))


def materiality(event: dict) -> float:
    return event["order_value_cr"] / event["annual_revenue_cr"] * 100


def find_comparables(db, event):
    cutoff = normalize(datetime.fromisoformat(event["published_at"]))
    rows = db.execute("""
        SELECT e.id, e.payload AS event, o.horizon, o.payload AS outcome
        FROM events e JOIN outcomes o ON e.id = o.event_id
        WHERE e.published_at < ? AND o.observed_at < ? AND e.available_at < ? AND o.available_at < ?
    """, (cutoff, cutoff, cutoff, cutoff))
    low, high = materiality(event) * 0.5, materiality(event) * 2
    cohort = {}
    for row in rows:
        previous = json.loads(row["event"])
        if (
            previous["kind"] == event["kind"]
            and previous["sector"].casefold() == event["sector"].casefold()
            and previous["verified"]
            and previous["extraction_verified"]
            and previous["contract_status"] == event["contract_status"]
            and low <= materiality(previous) <= high
        ):
            cohort.setdefault(row["id"], {})[row["horizon"]] = json.loads(row["outcome"])["excess_return_pct"]
    return summarize_history(list(cohort.values()), event["kind"])


def event_detail(row, outcomes):
    event = json.loads(row["payload"])
    history = json.loads(row["history"])
    next_day = history["next_day"]
    decision = alert_decision(
        materiality=materiality(event),
        comparable_count=next_day["count"],
        successes=next_day["successes"],
        verified=event["verified"],
        extraction_verified=event["extraction_verified"],
        priced_in=event["priced_in"],
        actionable=event["contract_status"] == ("confirmed" if event["kind"] == "win" else "cancelled"),
        **DEFAULTS,
    )
    return {"id": row["id"], **event, "history": history, "decision": decision, "outcomes": outcomes}


def check_writer(request: Request, authorization: Annotated[str | None, Header()] = None):
    if request.app.state.demo:
        raise HTTPException(status_code=403, detail="Sample filings are read-only.")
    token = os.getenv("SIGNALDESK_WRITE_TOKEN")
    if not token:
        raise HTTPException(status_code=503, detail="Configure a write token to import data.")
    if not authorization and request.cookies.get('signaldesk_local_control'):
        if not local_control_request(request):
            raise HTTPException(status_code=403,detail='Local control requires the same-origin loopback dashboard.')
        authorization='Bearer '+request.cookies['signaldesk_local_control']
    if not secrets.compare_digest((authorization or "").encode(), f"Bearer {token}".encode()):
        raise HTTPException(status_code=401, detail="A valid bearer token is required.")


app = FastAPI(title="SignalDesk", version="0.1.0", lifespan=lifespan)


def local_control_request(request):
    from urllib.parse import urlsplit
    # A private reverse proxy may appear as loopback to FastAPI. Cloud admin
    # writes require the explicit bearer token, never an auto-issued cookie.
    if os.getenv('SIGNALDESK_CLOUD_BOOTSTRAP') == '1':
        return False
    host=urlsplit(str(request.base_url)).hostname
    origin=request.headers.get('origin')
    return (request.client is not None and request.client.host in ('127.0.0.1','::1')
            and host in ('127.0.0.1','localhost','::1')
            and (origin == str(request.base_url).rstrip('/') or
                 (request.method=='GET' and not origin and request.headers.get('sec-fetch-site')=='same-origin')))


@app.post('/api/local/session')
def local_dashboard_session(request:Request):
    if request.app.state.demo or not local_control_request(request):
        raise HTTPException(status_code=403,detail='Open the local SignalDesk dashboard to use personal controls.')
    token=os.getenv('SIGNALDESK_WRITE_TOKEN')
    if not token:raise HTTPException(status_code=503,detail='Local controls unavailable')
    response=Response(content='{"ready":true}',media_type='application/json')
    response.set_cookie('signaldesk_local_control',token,httponly=True,samesite='strict',path='/',max_age=43200)
    response.headers['Cache-Control']='no-store'
    return response


@app.get("/api/workspace")
def workspace(request: Request):
    with database(request.app) as db:
        db.execute("BEGIN")
        outcomes = {}
        for row in db.execute("SELECT event_id, horizon, payload FROM outcomes"):
            outcomes.setdefault(row["event_id"], {})[row["horizon"]] = json.loads(row["payload"])
        events = [
            event_detail(row, outcomes.get(row["id"], {}))
            for row in db.execute("SELECT * FROM events ORDER BY published_at DESC, id DESC")
        ]
        paper = {row["event_id"]: {"audit": json.loads(row["audit"]), "jobs": json.loads(row["jobs"])}
                 for row in db.execute("SELECT event_id, audit, jobs FROM paper_runs")}
        for event in events:
            event["paper"] = paper.get(event["id"])
    return {
        "demo": request.app.state.demo,
        "paper_mode": True,
        "fixture": request.app.state.fixture,
        "engine_enabled": request.app.state.engine is not None or request.app.state.live_paper is not None,
        "live_research": request.app.state.live_paper is not None,
        "as_of": DEMO_DATE if request.app.state.demo else datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat(),
        "horizons": HORIZONS,
        "defaults": DEFAULTS,
        "events": events,
    }


@app.post("/api/simulate")
def simulate(inputs: Simulation):
    fields = inputs.model_dump(exclude={"order_value_cr", "annual_revenue_cr"})
    return alert_decision(materiality=inputs.order_value_cr / inputs.annual_revenue_cr * 100, **fields)


@app.post("/api/events", dependencies=[Depends(check_writer)], status_code=201)
def add_event(inputs: Event, request: Request):
    if request.app.state.fixture:
        raise HTTPException(status_code=403, detail="Use the paper import endpoint in the isolated fixture workspace.")
    event = inputs.model_dump(mode="json")
    event["published_at"] = normalize(inputs.published_at)
    with database(request.app, write=True) as db:
        existing = db.execute("SELECT * FROM events WHERE exchange = ? AND source_id = ?", (
            event["exchange"], event["source_id"],
        )).fetchone()
        if existing:
            if json.loads(existing["payload"]) != event:
                raise HTTPException(status_code=409, detail="A different filing already uses that source ID.")
            return {"id": existing["id"], "duplicate": True}
        history = find_comparables(db, event)
        event_id = insert_event(db, event, history)
    return {"id": event_id, "duplicate": False}


@app.put("/api/events/{event_id}/outcomes", dependencies=[Depends(check_writer)])
def record_outcome(event_id: int, inputs: Outcome, request: Request):
    outcome = inputs.model_dump(mode="json", exclude={"horizon"})
    outcome["observed_at"] = normalize(inputs.observed_at)
    outcome["excess_return_pct"] = excess_return(inputs.stock_return_pct, inputs.market_return_pct, inputs.sector_return_pct)
    with database(request.app, write=True) as db:
        if request.app.state.fixture or db.execute("SELECT 1 FROM paper_runs WHERE event_id = ?", (event_id,)).fetchone():
            raise HTTPException(status_code=409, detail="Paper pipeline outcomes must be calculated from audited prices.")
        row = db.execute("SELECT published_at FROM events WHERE id = ?", (event_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Filing not found.")
        if outcome["observed_at"] <= row["published_at"] or inputs.observed_at > datetime.now(timezone.utc):
            raise HTTPException(status_code=422, detail="Outcome time must be after publication and no later than now.")
        existing = db.execute("SELECT payload FROM outcomes WHERE event_id = ? AND horizon = ?", (event_id, inputs.horizon)).fetchone()
        if existing:
            if json.loads(existing["payload"]) != outcome:
                raise HTTPException(status_code=409, detail="This horizon already has a different outcome.")
        else:
            insert_outcome(db, event_id, inputs.horizon, outcome)
    return outcome


def apply_paper_prices(db, event_id, evidence, jobs, prices, now):
    # Identity and mode cannot change when a pending horizon is retried.
    for role in ("stock", "market", "sector"):
        previous, current = getattr(evidence.prices, role), getattr(prices, role)
        if (previous.symbol, previous.token, previous.exchange, previous.provider) != (current.symbol, current.token, current.exchange, current.provider):
            raise HTTPException(status_code=422, detail="Price instrument identity cannot change during measurement.")
        if current.retrieved_at > now:
            raise HTTPException(status_code=422, detail="Price retrieval time cannot be in the future.")
    calculated = measure(evidence, jobs, prices, now)
    for horizon, job in calculated.items():
        if job["status"] != "measured":
            # Completed jobs never regress to pending on an incomplete retry.
            if jobs[horizon]["status"] == "measured":
                calculated[horizon] = jobs[horizon]
            continue
        outcome = job["outcome"]
        existing = db.execute("SELECT payload FROM outcomes WHERE event_id = ? AND horizon = ?", (event_id, horizon)).fetchone()
        if existing:
            old = json.loads(existing["payload"])
            def measurement_signature(value):
                value = {key: val for key, val in value.items() if key not in {"available_at", "data_retrieved_at"}}
                value["prices"] = {role: {key: val for key, val in price.items() if key not in {"retrieved_at", "adjustment_source"}}
                                   for role, price in value["prices"].items()}
                return value
            if measurement_signature(old) != measurement_signature(outcome):
                raise HTTPException(status_code=409, detail="Measured outcome is immutable; a corrected price batch requires explicit review.")
            # Preserve the first availability and provenance on identical price reruns.
            job["outcome"] = old
        else:
            insert_outcome(db, event_id, horizon, outcome)
    payload = prices.model_dump(mode="json")
    db.execute("INSERT OR IGNORE INTO paper_price_batches VALUES (?, ?, ?, ?)",
               (event_id, digest(payload), normalize(now), json.dumps(payload)))
    db.execute("UPDATE paper_runs SET jobs = ? WHERE event_id = ?", (json.dumps(calculated), event_id))
    return calculated


@app.post("/api/paper/import", dependencies=[Depends(check_writer)], status_code=201)
def import_paper(inputs: PaperImport, request: Request):
    evidence = inputs.evidence
    if (evidence.mode == "fixture") != request.app.state.fixture:
        raise HTTPException(status_code=422, detail="Fixture and real imports require separate workspace databases.")
    now = datetime.now(timezone.utc)
    try:
        validate_evidence(inputs.event, evidence, now)
        jobs = schedule(evidence, inputs.event.published_at)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    event = inputs.event.model_dump(mode="json")
    event["published_at"] = normalize(inputs.event.published_at)
    import_hash = digest(inputs.model_dump(mode="json"))
    with database(request.app, write=True) as db:
        existing = db.execute("SELECT id FROM events WHERE exchange = ? AND source_id = ?",
                              (event["exchange"], event["source_id"])).fetchone()
        if existing:
            run = db.execute("SELECT import_hash, jobs FROM paper_runs WHERE event_id = ?", (existing["id"],)).fetchone()
            if not run or run["import_hash"] != import_hash:
                raise HTTPException(status_code=409, detail="Source ID already imported with different evidence.")
            return {"id": existing["id"], "duplicate": True, "jobs": json.loads(run["jobs"])}
        event_id = insert_event(db, event, find_comparables(db, event))
        audit = {"mode": evidence.mode, "paper_mode": True, "ingested_at": normalize(now),
                 "filing_text_sha256": text_digest(evidence.filing.text), "revenue_text_sha256": text_digest(evidence.revenue.text),
                 "filing": evidence.filing.model_dump(mode="json", exclude={"text"}),
                 "revenue": evidence.revenue.model_dump(mode="json", exclude={"text"}),
                 "reviewer": evidence.reviewer, "reviewed_at": evidence.reviewed_at.isoformat(),
                 "revenue_period_end": evidence.revenue_period_end.isoformat(), "revenue_basis": evidence.revenue_basis,
                 "permission_reference": evidence.permission_reference, "calendar_source": evidence.calendar.source,
                 "execution_delay_seconds": evidence.execution_delay_seconds,
                 "round_trip_cost_bps": evidence.round_trip_cost_bps}
        db.execute("INSERT INTO paper_runs VALUES (?, ?, ?, ?, ?)",
                   (event_id, import_hash, evidence.model_dump_json(), json.dumps(audit), json.dumps(jobs)))
        jobs = apply_paper_prices(db, event_id, evidence, jobs, evidence.prices, now)
    return {"id": event_id, "duplicate": False, "jobs": jobs}


@app.post("/api/paper/{event_id}/measure", dependencies=[Depends(check_writer)])
def measure_paper(event_id: int, prices: Prices, request: Request):
    with database(request.app, write=True) as db:
        row = db.execute("SELECT evidence, jobs FROM paper_runs WHERE event_id = ?", (event_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Paper run not found.")
        jobs = apply_paper_prices(db, event_id, Evidence.model_validate_json(row["evidence"]),
                                  json.loads(row["jobs"]), prices, datetime.now(timezone.utc))
    return {"id": event_id, "jobs": jobs}


@app.get("/api/paper/{event_id}")
def read_paper(event_id: int, request: Request):
    with database(request.app) as db:
        row = db.execute("SELECT evidence, jobs, audit FROM paper_runs WHERE event_id = ?", (event_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Paper run not found.")
        return {"id": event_id, **{key: json.loads(row[key]) for key in ("evidence", "jobs", "audit")}}


@app.get("/api/engine/status")
def engine_status(request: Request):
    if request.app.state.demo or request.app.state.fixture:
        return {"enabled": False, "paper_mode": True, "reason": "Start tools.run_engine for actual data acquisition"}
    from .engine_store import connect, get_state
    path = request.app.state.database
    with connect(path) as db:
        instruments = [dict(row) for row in db.execute("""SELECT i.symbol,i.role,i.token,
            (SELECT COUNT(*) FROM engine_candles c WHERE c.symbol=i.symbol AND c.interval='FIVE_MINUTE') AS five_minute_rows,
            (SELECT COUNT(*) FROM engine_candles c WHERE c.symbol=i.symbol AND c.interval='ONE_DAY') AS daily_rows,
            (SELECT MAX(timestamp) FROM engine_candles c WHERE c.symbol=i.symbol AND c.interval='FIVE_MINUTE') AS latest_bar
            FROM engine_instruments i ORDER BY i.role,i.symbol""")]
        counts = {"candles": db.execute("SELECT COUNT(*) FROM engine_candles").fetchone()[0],
                  "filing_leads": db.execute("SELECT COUNT(*) FROM engine_filings").fetchone()[0],
                  "saved_documents": db.execute("SELECT COUNT(*) FROM engine_documents").fetchone()[0],
                  "price_revisions": db.execute("SELECT COUNT(*) FROM engine_price_revisions").fetchone()[0],
                  "verified_outcomes": db.execute("SELECT COUNT(*) FROM outcomes").fetchone()[0]}
        sources = {row["key"][7:]: json.loads(row["payload"]) for row in db.execute("SELECT * FROM engine_state WHERE key IN ('source:smartapi','source:media_rss','source:nse_rss')")}
    collector = get_state(path, "collector", {"status": "not_started"})
    if collector.get("heartbeat_at") and (datetime.now(timezone.utc) - datetime.fromisoformat(collector["heartbeat_at"])).total_seconds() > 900:
        collector = {**collector, "status": "stale", "phase": "Worker heartbeat is stale; inspect the running process"}
    return {"enabled": request.app.state.engine is not None, "paper_mode": True, "collector": collector,
            "counts": counts, "instruments": instruments, "sources": sources,
            "telegram": get_state(path, "telegram", {"status": "not_checked", "delivery": "paper"}),
            "learner": get_state(path, "learner", {"status": "waiting_for_verified_outcomes", "eligible_labels": 0}),
            "inbox": "runtime/inbox", "probability_available": False}


@app.get("/api/engine/filings")
def engine_filings(request: Request, limit: int = 100):
    if request.app.state.demo or request.app.state.fixture:
        return {"filings": [], "documents": []}
    from .engine_store import connect
    with connect(request.app.state.database) as db:
        rows = db.execute("SELECT * FROM engine_filings ORDER BY published_at DESC,id DESC LIMIT ?", (max(1, min(limit, 250)),)).fetchall()
        documents = db.execute("SELECT sha256,name,received_at,extraction FROM engine_documents ORDER BY received_at DESC LIMIT 20").fetchall()
    return {"filings": [{"id": row["id"], **json.loads(row["payload"]), "extraction": json.loads(row["extraction"]),
                         "reactions": json.loads(row["reactions"])} for row in rows],
            "documents": [{**dict(row), "extraction": json.loads(row["extraction"])} for row in documents]}


@app.get("/api/engine/candles")
def engine_candles(request: Request, symbol: str, interval: Literal["FIVE_MINUTE", "ONE_DAY"] = "FIVE_MINUTE", limit: int = 100):
    if request.app.state.demo or request.app.state.fixture:
        return {"candles": []}
    from .engine_store import connect
    with connect(request.app.state.database) as db:
        rows = db.execute("SELECT payload FROM engine_candles WHERE symbol=? AND interval=? ORDER BY timestamp DESC LIMIT ?",
                          (symbol, interval, max(1, min(limit, 1000)))).fetchall()
    return {"symbol": symbol, "interval": interval, "provider": "smartapi", "adjustments": "unverified",
            "candles": [json.loads(row[0]) for row in reversed(rows)]}


@app.post("/api/engine/refresh", dependencies=[Depends(check_writer)])
def engine_refresh(request: Request):
    if request.app.state.engine is None:
        raise HTTPException(status_code=409, detail="The acquisition engine is not running")
    request.app.state.engine.wake.set()
    return {"queued": True, "paper_mode": True}


@app.get("/api/engine/documents/{sha256}")
def engine_document(sha256: str, request: Request):
    if request.app.state.demo or request.app.state.fixture:
        raise HTTPException(status_code=404, detail="Document not found")
    from .engine_store import connect
    with connect(request.app.state.database) as db:
        row = db.execute("SELECT a.content,a.content_type FROM engine_artifacts a JOIN engine_documents d ON d.sha256=a.sha256 WHERE a.sha256=?", (sha256,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Document not found")
    return Response(content=row["content"], media_type=row["content_type"], headers={"X-Content-Type-Options": "nosniff"})


import threading, time as _time
_API_CACHE: dict[str, tuple[float, object]] = {}
_API_LOCKS: dict[str, threading.Lock] = {}
_API_REFRESHING: set[str] = set()
_API_LOCKS_GUARD = threading.Lock()


def _ttl_cache(key: str, ttl: float, fn):
    """Single-flight stale-while-revalidate cache so live dashboard reads return in <5ms."""
    now = _time.monotonic()
    hit = _API_CACHE.get(key)
    if hit:
        age = now - hit[0]
        if age < ttl:
            return hit[1]
        # Stale hit: return immediately and refresh asynchronously in a single background thread
        with _API_LOCKS_GUARD:
            if key not in _API_REFRESHING:
                _API_REFRESHING.add(key)
                def _bg():
                    try:
                        val = fn()
                        _API_CACHE[key] = (_time.monotonic(), val)
                    except Exception:
                        pass
                    finally:
                        with _API_LOCKS_GUARD:
                            _API_REFRESHING.discard(key)
                threading.Thread(target=_bg, name=f'swr-{key[:18]}', daemon=True).start()
        return hit[1]
    with _API_LOCKS_GUARD:
        lock = _API_LOCKS.setdefault(key, threading.Lock())
    with lock:
        hit = _API_CACHE.get(key)
        if hit and (_time.monotonic() - hit[0]) < ttl:
            return hit[1]
        val = fn()
        _API_CACHE[key] = (_time.monotonic(), val)
        if len(_API_CACHE) > 64:
            oldest = sorted(_API_CACHE.items(), key=lambda kv: kv[1][0])[:16]
            with _API_LOCKS_GUARD:
                for k, _ in oldest:
                    _API_CACHE.pop(k, None)
                    _API_LOCKS.pop(k, None)
        return val


@app.get('/api/product/overview')
def product_overview():
    from .product import overview
    return _ttl_cache('overview', 25.0, overview)


@app.get('/api/product/pipeline')
def product_pipeline():
    from .product import pipeline
    from . import research_store as store
    return _ttl_cache('pipeline', 20.0, lambda: {'as_of':store.stamp(),'pipeline':pipeline()})


@app.get('/api/system/status')
async def system_status(request:Request):
    import hashlib
    ver = _ttl_cache('sys_version', 10.0, runtime_version.status)
    return {'running':True,'pid':os.getpid(),'workspace_id':hashlib.sha256(str(ROOT).casefold().encode()).hexdigest()[:20],
            'live_paper':request.app.state.live_paper is not None,
            'version':ver}


@app.get('/api/health')
def commodity_health(request: Request):
    from . import operating_focus, operation
    from .live_paper import DEFAULTS
    service = request.app.state.live_paper
    if service is None:
        return Response('{"status":"stopped"}', status_code=503, media_type='application/json')
    mode=operating_focus.mode()
    required={'delivery','alert_followups'}
    if operating_focus.commodities_enabled():
        required.update({'commodity','commodity_crude','commodity_context',
                         'commodity_quotes','commodity_outcomes'})
    if operating_focus.equities_enabled():
        required.update({'collectors','fast','research','market','maintenance','outcome_prices'})
    if mode=='stopped':required=set()
    alive = {name: bool(service.worker_threads.get(name) and service.worker_threads[name].is_alive())
             for name in required}
    controls=operation.snapshot(service.path,DEFAULTS)
    intent=controls['intent']['mode']
    state=('disabled' if mode=='stopped' else 'paused' if intent!='RUNNING' else
           'failed' if required and not any(alive.values()) else
           'degraded' if not all(alive.values()) else 'running')
    return Response(json.dumps({'status':state,'process':'alive','mode':mode,
                                'collection_intent':intent,
                                'components':{'equities':'enabled' if operating_focus.equities_enabled() else 'disabled',
                                              'commodities':'enabled' if operating_focus.commodities_enabled() else 'disabled'},
                                'workers':alive},separators=(',',':')),
                    status_code=503 if state in ('degraded','failed') else 200,media_type='application/json')


@app.get('/api/product/news')
def product_news(filter:str='all',q:str='',limit:int=60,offset:int=0,company:str|None=None):
    from .product import news
    if not q:
        return _ttl_cache(f'news:{filter}:{limit}:{offset}:{company}', 20.0,
                          lambda: news(filter=filter,query='',limit=limit,offset=offset,company_key=company))
    return news(filter=filter,query=q,limit=limit,offset=offset,company_key=company)


@app.get('/api/product/companies')
def product_companies(q:str='',limit:int=30,offset:int=0):
    from .product import search
    return search(q,limit=limit,offset=offset)


@app.get('/api/product/companies/{company_key}')
def product_company(company_key:str):
    from .product import profile
    result=profile(company_key)
    if not result:raise HTTPException(404,'Security not present in supported directory')
    return result


@app.get('/api/product/calendar')
def product_calendar(company:str|None=None,start:str|None=None,end:str|None=None):
    from .product import calendar
    return {'items':calendar(company_key=company,start=start,end=end)}


@app.get('/api/product/stocks-in-focus')
def product_stocks_in_focus(request: Request):
    from . import stocks_in_focus
    service = request.app.state.live_paper
    live_path = service.path if service else (ROOT / 'runtime/live-paper.sqlite3')
    return _ttl_cache('stocks_in_focus', 15.0, lambda: stocks_in_focus.list_focus_stocks(live_path))


@app.get('/api/product/engine2-shadow')
def product_engine2_shadow(request: Request, limit: int = 40):
    from . import engine2_shadow
    service = request.app.state.live_paper
    live_path = service.path if service else (ROOT / 'runtime/live-paper.sqlite3')
    return {'items': engine2_shadow.list_recent(live_path, limit=limit)}


@app.get('/api/live/status')
def live_paper_status(request:Request, compact:bool=False):
    service=request.app.state.live_paper
    if not service:
        return Response(json.dumps({'enabled':False,'real_trading':False,'predictive_alerts':False},separators=(',',':')),media_type='application/json')
    key = 'live_status_compact' if compact else 'live_status_full'
    raw = _ttl_cache(key, 20.0 if compact else 25.0,
                     lambda: json.dumps(service.status(compact=compact),ensure_ascii=False,allow_nan=False,separators=(',',':')))
    return Response(raw,media_type='application/json')


@app.get('/api/commodities/natural-gas')
def natural_gas_storage_status():
    from . import operating_focus
    if not operating_focus.commodities_enabled():
        return {'status':'disabled','operating_focus':operating_focus.mode()}
    from .commodity import status
    return status()


@app.get('/api/commodities')
def commodity_status():
    from . import operating_focus
    if not operating_focus.commodities_enabled():
        return {'status':'disabled','operating_focus':operating_focus.mode()}
    def _build():
        from . import commodity, commodity_alerts, commodity_market, commodity_news, commodity_outlook, commodity_sources, market_schedule, signal_correlation as sc
        from .commodity_benchmarks import BENCHMARKS, daily_reference
        context=commodity_sources.context_status()
        importance=commodity_alerts.assess()
        tech_path=ROOT/'2.0/runtime/commodities-tech/latest.json'
        tech=json.loads(tech_path.read_text(encoding='utf-8')) if tech_path.exists() else None
        return {'natural_gas_storage':commodity.status(),'context':context,
                'market':commodity_market.history(),'release_research':commodity_market.release_research(),
                'importance':importance,'benchmarks':BENCHMARKS,'daily_reference':daily_reference(context),
                'continuous_news':commodity_news.recent(interpreted=True),'facilities':commodity_news.facility_registry(),
                'outlook':commodity_outlook.history(),
                'current_outlook':commodity_outlook.build(importance,context,now=datetime.now(timezone.utc)),
                'outlook_ledger':commodity_outlook.ledger_summary(),
                'market_schedule':market_schedule.current_regime(calendar_events=context.get('calendar')),
                'technical':tech,'commodity_correlation':sc.sync_commodity_correlations()}
    return _ttl_cache('commodities', 30.0, _build)


@app.get('/api/alert-followups')
def telegram_followups():
    from .alert_followup import recent
    return {'rows':recent(ROOT/'runtime/live-paper.sqlite3',100)}


_DW_SCAN_STATE = {'running': False, 'last_started': 0.0, 'last_error': None}
_DW_SCAN_LOCK = threading.Lock()


@app.get('/api/driftwatch/paper-journal')
def driftwatch_paper_journal(limit: int = 80):
    """Read-only ₹1,00,000 visual paper-trade journal (Entry vs 15:30 IST/Close screenshots & PnL)."""
    import sys as _sys
    dw_root = ROOT / '2.0'
    if str(dw_root) not in _sys.path:
        _sys.path.append(str(dw_root))
    from driftwatch import paper_journal as pj
    return pj.summary(limit=max(1, min(int(limit), 200)))


@app.get('/api/driftwatch/paper-journal/charts/{filename}')
def driftwatch_paper_journal_chart(filename: str):
    """Serve strictly validated PNG screenshots from 2.0/runtime/paper-journal/charts/."""
    if not filename or '/' in filename or '\\' in filename or '..' in filename or not filename.endswith('.png'):
        raise HTTPException(status_code=400, detail='Invalid chart filename')
    chart_path = ROOT / '2.0' / 'runtime' / 'paper-journal' / 'charts' / filename
    if not chart_path.is_file():
        raise HTTPException(status_code=404, detail='Chart screenshot not found')
    return FileResponse(chart_path, media_type='image/png')


@app.get('/api/driftwatch/equities/live')
def driftwatch_equities_live():
    """Read-only bridge to DriftWatch 2.0's live intraday >600 Cr NSE equity scanner."""
    eq_dir = ROOT / '2.0' / 'runtime' / 'equities-tech'
    latest = eq_dir / 'latest.json'
    sweep = eq_dir / 'latest_sweep.json'
    data = json.loads(latest.read_text(encoding='utf-8')) if latest.exists() else None
    sweep_data = json.loads(sweep.read_text(encoding='utf-8')) if sweep.exists() else None
    return {
        'available': eq_dir.exists() or (ROOT / '2.0' / 'driftwatch' / 'equity_technical.py').exists(),
        'paper_research_only': True,
        'latest': data,
        'sweep': sweep_data,
    }


@app.get('/api/driftwatch/volume-surge')
def driftwatch_volume_surge():
    """Read-only bridge to DriftWatch 2.0's hard-wired >600 Cr 5d/14d abnormal volume-surge scanner."""
    dw_root = ROOT / '2.0'
    latest = dw_root / 'runtime' / 'volume-surge' / 'latest.json'
    u_sum = dw_root / 'runtime' / 'universe-summary.json'
    eng = dw_root / 'runtime' / 'engine' / 'latest.json'
    data = json.loads(latest.read_text(encoding='utf-8')) if latest.exists() else None
    universe_summary = json.loads(u_sum.read_text(encoding='utf-8')) if u_sum.exists() else None
    engine_status = json.loads(eng.read_text(encoding='utf-8')) if eng.exists() else None
    return {
        'available': dw_root.exists(),
        'scanning': _DW_SCAN_STATE['running'],
        'last_error': _DW_SCAN_STATE['last_error'],
        'paper_research_only': True,
        'universe_summary': universe_summary,
        'engine_status': engine_status,
        'scan': data,
    }


@app.post('/api/driftwatch/volume-surge/scan', dependencies=[Depends(check_writer)])
def driftwatch_volume_surge_trigger():
    from . import volume_shockers
    if volume_shockers.enabled():
        raise HTTPException(status_code=409,detail='Legacy detector disabled in Volume Shockers mode')
    """Trigger a bounded, read-only NSE Bhavcopy volume-surge scan inside 2.0/ without touching broker orders."""
    dw_root = ROOT / '2.0'
    if not (dw_root / 'driftwatch' / 'volume_surge.py').exists():
        raise HTTPException(status_code=404, detail='DriftWatch 2.0 volume_surge module not found')
    with _DW_SCAN_LOCK:
        if _DW_SCAN_STATE['running']:
            return {'started': False, 'running': True, 'message': 'DriftWatch 2.0 volume scan already in progress'}
        if _time.monotonic() - _DW_SCAN_STATE['last_started'] < 30.0:
            return {'started': False, 'running': False, 'message': 'Recent scan completed less than 30s ago'}
        _DW_SCAN_STATE['running'] = True
        _DW_SCAN_STATE['last_started'] = _time.monotonic()
        _DW_SCAN_STATE['last_error'] = None

    def _run():
        import subprocess, sys
        try:
            res = subprocess.run(
                [sys.executable, 'app.py', 'volume-scan', '--top', '100'],
                cwd=dw_root,
                capture_output=True,
                text=True,
                timeout=180,
            )
            if res.returncode != 0:
                _DW_SCAN_STATE['last_error'] = (res.stderr or res.stdout or 'Scan failed')[-300:]
            else:
                try:
                    from . import signal_correlation as sc
                    sc.sync_correlations()
                    _API_CACHE.pop('correlated_5', None)
                    _API_CACHE.pop('correlated_14', None)
                except Exception:
                    pass
        except Exception as exc:
            _DW_SCAN_STATE['last_error'] = f'{type(exc).__name__}: {exc}'
        finally:
            with _DW_SCAN_LOCK:
                _DW_SCAN_STATE['running'] = False

    threading.Thread(target=_run, name='driftwatch-volume-scan', daemon=True).start()
    return {'started': True, 'running': True, 'message': 'DriftWatch 2.0 >600 Cr volume-surge scan started'}


@app.get('/api/intelligence/correlated')
def intelligence_correlated(request: Request, window: str = '5'):
    """Independent SignalDesk (fundamental) + DriftWatch 2.0 (technical) correlation view & learner cohorts."""
    win = '14' if str(window) == '14' else '5'
    def _build():
        from . import signal_correlation as sc
        from .live_paper import get as lp_get
        corr = sc.sync_correlations(window=win)
        service = request.app.state.live_paper
        dw_state = lp_get(service.path, 'driftwatch_engine', {}) if service else {}
        workers = {k: t.is_alive() for k, t in service.worker_threads.items()} if service else {}
        return {
            **corr,
            'engines': {
                'signaldesk': {
                    'independent': True,
                    'status': 'running' if workers.get('collectors') and workers.get('fast') else 'degraded',
                    'workers_alive': sum(1 for k, v in workers.items() if k != 'driftwatch_engine' and v),
                },
                'driftwatch': {
                    'independent': True,
                    'status': dw_state.get('status') or ('running' if workers.get('driftwatch_engine') else 'ready'),
                    'worker_alive': bool(workers.get('driftwatch_engine')),
                    'last_error': dw_state.get('last_error'),
                },
            },
            'non_blocking_guarantee': 'Neither engine waits for or invalidates the other. Scores are signal-strength measurements, not profit probabilities.',
        }
    return _ttl_cache(f'correlated_{win}', 20.0, _build)


def monitoring_service(request: Request):
    service = request.app.state.live_paper
    if service is None:
        raise HTTPException(409,'Live-paper service is not running')
    return service


@app.get('/api/monitoring',dependencies=[Depends(check_writer)])
def monitoring_view(request: Request, company: str | None = None):
    from . import monitoring, commodity, commodity_sources
    service=monitoring_service(request)
    state=monitoring.snapshot(service.path,company_key=company)
    state['positions']=[p for p in monitoring.marked_positions(service.path) if company is None or p['company_key']==company or p['ticker']==company]
    from .live_paper import get
    state['quote_error']=get(service.path,'personal_position_quotes',{}).get('error')
    state['upcoming']=[e for e in monitoring.upcoming(service.path) if company is None or e['company_key']==company]
    state['commodity_quotes']=commodity_sources.latest_context(commodity.DB,'position_quotes') if commodity.DB.exists() else None
    return state


@app.get('/api/monitoring/search',dependencies=[Depends(check_writer)])
def monitoring_search(q:str):
    from . import product
    if len(q.strip())<2:return {'companies':[]}
    with product.store.connect(product.DB,readonly=True) as db:
        hits=db.execute("SELECT ticker,name,isin FROM securities WHERE status='current' AND exchange='NSE' AND (ticker LIKE ? OR name LIKE ?) ORDER BY CASE WHEN ticker=? THEN 0 ELSE 1 END,ticker LIMIT 12",(q.strip().upper()+'%','%'+q.strip()+'%',q.strip().upper())).fetchall()
    return {'companies':[dict(r) for r in hits]}


@app.put('/api/monitoring/positions/{symbol}',dependencies=[Depends(check_writer)])
def monitoring_position(symbol: str, updates: dict, request: Request):
    from . import monitoring
    service=monitoring_service(request)
    try:return monitoring.set_position(service.path,monitoring.official_identity(symbol),updates,origin='authenticated_dashboard')
    except (ValueError,TypeError) as exc:raise HTTPException(422,str(exc))


@app.put('/api/monitoring/commodity-positions/{symbol}',dependencies=[Depends(check_writer)])
def monitoring_commodity_position(symbol: str, updates: dict, request: Request):
    from . import commodity_market, monitoring
    service=monitoring_service(request)
    try:
        identity=commodity_market.exact_contract(symbol)
        return monitoring.set_position(service.path,identity,updates,origin='manual_mcx_contract')
    except (ValueError,OSError,RuntimeError) as exc:
        raise HTTPException(422,str(exc)) from exc


@app.put('/api/monitoring/catalysts/{catalyst_id}',dependencies=[Depends(check_writer)])
def monitoring_catalyst(catalyst_id: str, updates: dict, request: Request):
    from . import monitoring
    service=monitoring_service(request)
    try:return monitoring.set_catalyst(service.path,catalyst_id,updates.get('tracked'),updates.get('priority','normal'))
    except ValueError as exc:raise HTTPException(422,str(exc))


@app.post('/api/monitoring/analysis/{symbol}',dependencies=[Depends(check_writer)],status_code=202)
def monitoring_analysis(symbol: str, request: Request):
    from . import monitoring
    service=monitoring_service(request)
    try:return {'job_id':service.request_dossier(monitoring.official_identity(symbol))}
    except ValueError as exc:raise HTTPException(422,str(exc))


@app.post('/api/live/control',dependencies=[Depends(check_writer)])
def live_paper_control(updates:dict,request:Request):
    service=request.app.state.live_paper
    if service is None:raise HTTPException(409,'Live-paper service is not running')
    from .live_paper import controls
    intent=updates.pop('operating_intent',None)
    origin=request.headers.get('X-SignalDesk-Control-Origin','authenticated_frontend')[:120]
    try:return controls(service.path,updates,intent=intent,origin=origin,reason='Authenticated operating control request')
    except ValueError as exc:raise HTTPException(422,str(exc))


@app.post('/api/operations/mode',dependencies=[Depends(check_writer)])
def change_operating_mode(updates:dict,request:Request):
    """Cloud-only audited focus change, followed by a managed service restart."""
    service=request.app.state.live_paper
    if service is None:raise HTTPException(409,'Live service is unavailable')
    if os.name!='posix' or os.getenv('SIGNALDESK_CLOUD_BOOTSTRAP')!='1' or not os.getenv('INVOCATION_ID'):
        raise HTTPException(409,'Mode changes require the managed cloud service')
    from . import operating_focus, operation
    selected=updates.get('mode')
    if selected not in operating_focus.MODES or set(updates)!={'mode'}:
        raise HTTPException(422,'Select one supported operating mode')
    if selected=='stopped':
        from . import live_paper
        operation.apply(service.path,live_paper.DEFAULTS,intent='STOPPED',origin='authenticated_mode_control',
                        reason='Operator selected stopped mode')
    result=operation.change_focus(service.path,operating_focus.FILE,selected,
                                  origin='authenticated_mode_control')
    if result['restart_required']:
        import threading
        # Existing production unit uses Restart=on-failure. Exit 75 after
        # requesting worker drain so systemd loads the selected focus.
        def restart():
            service.stop()
            os._exit(75)
        threading.Timer(1.5,restart).start()
    return result


@app.get('/api/operations/storage-preview',dependencies=[Depends(check_writer)])
def storage_cleanup_preview():
    from tools import storage_housekeeping
    report=storage_housekeeping.inspect(ROOT)
    return {'as_of':report['as_of'],'reclaimable_bytes':report['reclaimable_bytes'],
            'disk_free_bytes':report['disk_free_bytes'],'growth_forecast':report['growth_forecast'],
            'candidates':[{'path':str(Path(row['path']).relative_to(ROOT)),
                           'bytes':row['bytes'],'reason':row['reason']}
                          for row in report['candidates']]}


@app.post('/api/live/alerts/{alert_id}/authorize-delivery',dependencies=[Depends(check_writer)])
def authorize_paper_alert(alert_id:str,request:Request):
    service=request.app.state.live_paper
    if service is None:raise HTTPException(409,'Live-paper service is not running')
    try:return service.authorize_delivery(alert_id)
    except ValueError as exc:raise HTTPException(422,str(exc))


@app.post('/api/live/workers/{name}/recycle',dependencies=[Depends(check_writer)])
def recycle_live_worker(name:str,request:Request):
    service=request.app.state.live_paper
    if service is None:raise HTTPException(409,'Live-paper service is not running')
    try:return service.recycle_worker(name)
    except ValueError as exc:raise HTTPException(422,str(exc))


from .research_api import router as research_router
app.include_router(research_router)

@app.get("/api/volume-shockers")
def volume_shockers_snapshot():
    from . import volume_shockers
    return volume_shockers.view(ROOT / "runtime/live-paper.sqlite3")


@app.get("/api/learning/feedback")
def learning_feedback_report():
    from . import learning_feedback, intelligence_memory
    mem_path = ROOT / "runtime/intelligence-memory.sqlite3"
    if not mem_path.exists():
        intelligence_memory.initialize(mem_path)
    return _ttl_cache("learning_feedback", 30.0, lambda: learning_feedback.summary_report(mem_path))


@app.get("/api/commodities/diagnostics")
def commodities_diagnostics():
    def _build():
        from . import commodity, commodity_sources, commodity_market, ng_pre_event
        ctx = commodity_sources.context_status(commodity.DB) if commodity.DB.exists() else {}
        rollovers = commodity_market.rollover_history(commodity.DB, limit=20) if commodity.DB.exists() else []
        try:
            ng_ctx = ng_pre_event.live_pre_event_context(commodity.DB)
        except Exception as exc:
            ng_ctx = {"available": False, "error": type(exc).__name__}
        return {
            "normalized_sources": ctx.get("normalized_sources") or {},
            "context_status": ctx,
            "contract_rollovers": rollovers,
            "ng_pre_event": ng_ctx,
        }
    return _ttl_cache("commodities_diagnostics", 20.0, _build)


@app.post("/api/commodities/cross-impact")
def commodities_cross_impact(payload: dict):
    from . import cross_commodity
    headline = str(payload.get("headline") or payload.get("title") or "").strip()
    summary = str(payload.get("summary") or payload.get("body") or "").strip()
    if not headline and not summary:
        raise HTTPException(status_code=422, detail="headline or summary is required")
    return cross_commodity.evaluate_cross_commodity_event(
        headline,
        summary,
        context={"source_url": payload.get("source_url"), "published_at": payload.get("published_at")},
    ) or {"matched": False, "impacts": {}}


@app.get("/api/smartapi/diagnostics")
def smartapi_diagnostics():
    from . import smartapi, commodity, commodity_market
    def _build():
        diag = smartapi.diagnose_connectivity(timeout=3.0)
        quotes = commodity_market.quote_snapshot(commodity.DB) if commodity.DB.exists() else {"quotes": {}}
        return {"connectivity": diag, "commodity_quotes": quotes}
    return _ttl_cache("smartapi_diagnostics", 45.0, _build)


@app.get('/api/operations/home')
def home_status():
    from .mobile_status import status
    service = getattr(app.state,'live_paper',None)
    return _ttl_cache('home_status',15.0,lambda:status(
        ROOT,service.path if service else ROOT/'runtime/live-paper.sqlite3'))


@app.get('/api/operations/intelligence-summary')
def intelligence_operations_summary():
    """Read-only, count-based investigation visibility for the private dashboard."""
    def _build():
        from . import business_intelligence as bi, commodity, research_store as store, market_investigations, institutional_research
        equity = {'status': 'unavailable'}
        if bi.DB.is_file():
            try:
                with store.connect(bi.DB, readonly=True) as db:
                    row = db.execute('''SELECT COUNT(*) AS total,
                        SUM(CASE WHEN json_extract(payload,'$.financial_review_status')='completed' THEN 1 ELSE 0 END) AS reviewed,
                        SUM(CASE WHEN json_array_length(json_extract(payload,'$.financial_review.unsupported_or_overstated_claims'))>0 THEN 1 ELSE 0 END) AS critique_flagged,
                        SUM(CASE WHEN json_extract(payload,'$.reasoning.abstention_reason') IS NOT NULL THEN 1 ELSE 0 END) AS abstained
                        FROM research_economic_analyses''').fetchone()
                    equity = {'status':'measured','total':row['total'], 'reviewed':row['reviewed'] or 0,
                              'critique_flagged':row['critique_flagged'] or 0, 'abstained':row['abstained'] or 0}
            except (sqlite3.Error, ValueError):
                pass
        commodity_ai = {}
        if commodity.DB.is_file():
            try:
                with store.connect(commodity.DB, readonly=True) as db:
                    for row in db.execute("SELECT key,payload FROM commodity_source_state WHERE key LIKE 'commodity_ai:%'"):
                        state = json.loads(row['payload'])
                        commodity_ai[row['key'].split(':',1)[1]] = {
                            'checked_at':state.get('checked_at'), 'status':state.get('status'),
                            'model':state.get('model'), 'requests_used':state.get('requests_used'),
                            'critique_status':state.get('critique_status'),
                            'critique_verdict':(state.get('critique') or {}).get('verdict'),
                        }
            except (sqlite3.Error, ValueError):
                pass
        return {'as_of':datetime.now(timezone.utc).isoformat(),
                'commodity_ai_shadow':os.environ.get('SIGNALDESK_COMMODITY_AI_SHADOW','1')=='1',
                'commodity_investigations':commodity_ai, 'equity_analyses':equity,
                'independent_market':market_investigations.summary(ROOT/'runtime/live-paper.sqlite3'),
                'institutional_research':institutional_research.summary(bi.DB)}
    return _ttl_cache('intelligence_operations_summary', 20.0, _build)


dist = ROOT / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
