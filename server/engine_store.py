"""Persistent acquisition state, raw artifacts and idempotent market cache."""
import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone


def utcnow():
    return datetime.now(timezone.utc)


def stamp(value=None):
    return (value or utcnow()).astimezone(timezone.utc).isoformat(timespec="microseconds")


@contextmanager
def connect(path):
    db = sqlite3.connect(path, timeout=20)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


def initialize(path):
    with connect(path) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS engine_state (key TEXT PRIMARY KEY, payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS engine_instruments (
            symbol TEXT PRIMARY KEY, token TEXT NOT NULL, role TEXT NOT NULL, payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS engine_candles (
            symbol TEXT NOT NULL, interval TEXT NOT NULL, timestamp TEXT NOT NULL,
            payload TEXT NOT NULL, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
            PRIMARY KEY(symbol, interval, timestamp));
        CREATE TABLE IF NOT EXISTS engine_price_revisions (
            symbol TEXT, interval TEXT, timestamp TEXT, observed_at TEXT, before TEXT, after TEXT);
        CREATE TABLE IF NOT EXISTS engine_artifacts (
            sha256 TEXT PRIMARY KEY, source TEXT NOT NULL, observed_at TEXT NOT NULL,
            content_type TEXT NOT NULL, content BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS engine_receipts (
            source TEXT NOT NULL, sha256 TEXT NOT NULL, observed_at TEXT NOT NULL,
            PRIMARY KEY(source, sha256));
        CREATE TABLE IF NOT EXISTS engine_filings (
            id INTEGER PRIMARY KEY, source_key TEXT NOT NULL UNIQUE, source TEXT NOT NULL,
            published_at TEXT NOT NULL, first_seen TEXT NOT NULL, ticker TEXT,
            payload TEXT NOT NULL, extraction TEXT NOT NULL, reactions TEXT NOT NULL DEFAULT '{}');
        CREATE TABLE IF NOT EXISTS engine_documents (
            sha256 TEXT PRIMARY KEY, name TEXT NOT NULL, received_at TEXT NOT NULL,
            text TEXT NOT NULL, extraction TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS engine_lease (
            name TEXT PRIMARY KEY, owner TEXT NOT NULL, expires_at TEXT NOT NULL);
        """)
        # Early development cached provider auction bars too. Keep their original
        # payloads in engine_artifacts; the normalized cache uses regular sessions.
        if not db.execute("SELECT 1 FROM engine_state WHERE key='regular-session-cache-v1'").fetchone():
            db.execute("DELETE FROM engine_candles WHERE interval='FIVE_MINUTE' AND (substr(timestamp,12,5)<'03:45' OR substr(timestamp,12,5)>='10:00')")
            db.execute("INSERT INTO engine_state VALUES (?,?)", ("regular-session-cache-v1", json.dumps({"migrated_at": stamp(), "raw_artifacts_preserved": True})))


def put_state(path, key, value):
    with connect(path) as db:
        db.execute("INSERT INTO engine_state VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET payload=excluded.payload",
                   (key, json.dumps(value)))


def get_state(path, key, default=None):
    with connect(path) as db:
        row = db.execute("SELECT payload FROM engine_state WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def artifact(path, source, data, content_type):
    digest = hashlib.sha256(data).hexdigest()
    now = stamp()
    with connect(path) as db:
        db.execute("INSERT OR IGNORE INTO engine_artifacts VALUES (?, ?, ?, ?, ?)", (digest, source, now, content_type, data))
        db.execute("INSERT OR IGNORE INTO engine_receipts VALUES (?, ?, ?)", (source, digest, now))
    return digest


def save_candles(path, symbol, interval, rows, fetched_at):
    from .paper import Candle
    from datetime import timedelta
    from zoneinfo import ZoneInfo
    accepted = []
    for row in rows:
        if len(row) != 6:
            raise ValueError("Unexpected OHLCV response shape")
        candle = Candle(timestamp=row[0], open=row[1], high=row[2], low=row[3], close=row[4], volume=row[5])
        if interval == "FIVE_MINUTE":
            local = candle.timestamp.astimezone(ZoneInfo("Asia/Kolkata"))
            if local.second or local.microsecond or local.minute % 5:
                raise ValueError("Provider returned an off-grid five-minute timestamp")
            if not "09:15" <= local.strftime("%H:%M") < "15:30":
                continue
        duration = timedelta(minutes=5) if interval == "FIVE_MINUTE" else timedelta(days=1)
        if candle.timestamp + duration > fetched_at:
            continue
        accepted.append(candle)
    now, count = stamp(fetched_at), 0
    with connect(path) as db:
        for candle in accepted:
            timestamp = stamp(candle.timestamp)
            payload = json.dumps(candle.model_dump(mode="json"), sort_keys=True)
            previous = db.execute("SELECT payload FROM engine_candles WHERE symbol=? AND interval=? AND timestamp=?",
                                  (symbol, interval, timestamp)).fetchone()
            if previous and previous[0] != payload:
                db.execute("INSERT INTO engine_price_revisions VALUES (?, ?, ?, ?, ?, ?)",
                           (symbol, interval, timestamp, now, previous[0], payload))
            if not previous:
                count += 1
            db.execute("""INSERT INTO engine_candles VALUES (?, ?, ?, ?, ?, ?)
                       ON CONFLICT(symbol,interval,timestamp) DO UPDATE SET payload=excluded.payload,last_seen=excluded.last_seen""",
                       (symbol, interval, timestamp, payload, now, now))
    return count


def candle_rows(path, symbol, interval="FIVE_MINUTE", start=None, end=None):
    query, params = "SELECT payload FROM engine_candles WHERE symbol=? AND interval=?", [symbol, interval]
    if start:
        query += " AND timestamp>=?"
        params.append(stamp(start))
    if end:
        query += " AND timestamp<?"
        params.append(stamp(end))
    with connect(path) as db:
        rows = db.execute(query + " ORDER BY timestamp", params).fetchall()
    return [json.loads(row[0]) for row in rows]
