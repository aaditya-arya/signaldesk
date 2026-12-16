"""Separate, append-preserving historical research workspace. No live label writes."""
import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


def stamp():
    return datetime.now(timezone.utc).isoformat()


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def fingerprint(value):
    return hashlib.sha256(value if isinstance(value, bytes) else encode(value).encode()).hexdigest()


@contextmanager
def connect(path, *, readonly=False):
    if readonly:
        db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    else:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path, timeout=20)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        with db:
            yield db
    finally:
        db.close()


def initialize(path):
    with connect(path) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS research_meta(key TEXT PRIMARY KEY,payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS research_artifacts(
            sha256 TEXT PRIMARY KEY,content BLOB NOT NULL,content_type TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS research_receipts(
            url TEXT NOT NULL,sha256 TEXT NOT NULL REFERENCES research_artifacts,
            collected_at TEXT NOT NULL,PRIMARY KEY(url,sha256));
        CREATE TABLE IF NOT EXISTS research_sources(
            id TEXT PRIMARY KEY,kind TEXT NOT NULL,url TEXT NOT NULL,
            sha256 TEXT NOT NULL REFERENCES research_artifacts,metadata TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS research_facts(
            id TEXT PRIMARY KEY,company TEXT NOT NULL,metric TEXT NOT NULL,
            public_at TEXT NOT NULL,payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS research_events(
            id TEXT PRIMARY KEY,company TEXT NOT NULL,public_at TEXT NOT NULL,
            canonical_key TEXT NOT NULL,payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS research_prices(
            batch TEXT NOT NULL,symbol TEXT NOT NULL,day TEXT NOT NULL,payload TEXT NOT NULL,
            PRIMARY KEY(batch,symbol,day));
        CREATE TABLE IF NOT EXISTS research_builds(
            id TEXT PRIMARY KEY,manifest_sha256 TEXT NOT NULL,protocol_sha256 TEXT NOT NULL,
            built_at TEXT NOT NULL,payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS research_snapshots(
            build_id TEXT NOT NULL REFERENCES research_builds,id TEXT NOT NULL,
            payload TEXT NOT NULL,PRIMARY KEY(build_id,id));
        CREATE TABLE IF NOT EXISTS research_runs(
            id TEXT PRIMARY KEY,created_at TEXT NOT NULL,payload TEXT NOT NULL);
        """)
        db.execute("INSERT OR IGNORE INTO research_meta VALUES('mode',?)", (encode({"mode": "historical_reconstruction", "paper_mode": True, "live_training_write": False}),))


def artifact(path, url, content, content_type):
    digest = fingerprint(content)
    with connect(path) as db:
        db.execute("INSERT OR IGNORE INTO research_artifacts VALUES(?,?,?)", (digest, content, content_type))
        db.execute("INSERT OR IGNORE INTO research_receipts VALUES(?,?,?)", (url, digest, stamp()))
    return digest


def source(path, source_id, kind, url, content, metadata, content_type="application/pdf"):
    digest = artifact(path, url, content, content_type)
    with connect(path) as db:
        previous = db.execute("SELECT * FROM research_sources WHERE id=?", (source_id,)).fetchone()
        expected = (kind, url, digest, encode(metadata))
        if previous and tuple(previous[k] for k in ("kind", "url", "sha256", "metadata")) != expected:
            raise ValueError(f"Source {source_id} changed; create a new version, never overwrite a locked source")
        db.execute("INSERT OR IGNORE INTO research_sources VALUES(?,?,?,?,?)", (source_id, *expected))
    return digest


def sources(path):
    with connect(path, readonly=True) as db:
        return [{**dict(row), "metadata": json.loads(row["metadata"]), "content": bytes(row["content"])} for row in db.execute("SELECT s.*,a.content,a.content_type FROM research_sources s JOIN research_artifacts a ON a.sha256=s.sha256 ORDER BY s.id")]


def save_rows(path, table, rows):
    if table not in {"research_facts", "research_events"}:
        raise ValueError("Unsupported research table")
    with connect(path) as db:
        for row in rows:
            payload = encode(row)
            previous = db.execute(f"SELECT payload FROM {table} WHERE id=?", (row["id"],)).fetchone()
            if previous and previous[0] != payload:
                raise ValueError("Research evidence changed: use a versioned source/record")
            extra = row["metric"] if table == "research_facts" else row["canonical_key"]
            columns = "id,company,metric,public_at,payload" if table == "research_facts" else "id,company,public_at,canonical_key,payload"
            values = (row["id"], row["company"], extra, row["public_at"], payload) if table == "research_facts" else (row["id"], row["company"], row["public_at"], extra, payload)
            db.execute(f"INSERT OR IGNORE INTO {table}({columns}) VALUES(?,?,?,?,?)", values)


def statistics(path):
    with connect(path, readonly=True) as db:
        tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'research_%' ORDER BY name")]
        counts = {t.removeprefix("research_"): db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables}
        counts["companies"] = db.execute("SELECT COUNT(DISTINCT company) FROM research_events").fetchone()[0]
        counts["distinct_price_bars"] = db.execute("SELECT COUNT(*) FROM (SELECT DISTINCT symbol,day FROM research_prices)").fetchone()[0]
        counts["source_bytes"] = db.execute("SELECT COALESCE(SUM(length(content)),0) FROM research_artifacts").fetchone()[0]
    return counts
