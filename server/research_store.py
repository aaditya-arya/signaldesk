"""Separate, append-preserving historical research workspace. No live label writes."""
import hashlib
import json
import sqlite3
import zlib
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

_ZLIB_MAGIC = b'SDZ1'


def pack_blob(content: bytes) -> bytes:
    """Transparently zlib-compress large (>16 KB) artifacts while preserving exact original SHA-256."""
    if isinstance(content, (bytes, bytearray)) and len(content) > 16_384 and not content.startswith(_ZLIB_MAGIC):
        compressed = zlib.compress(content, level=6)
        if len(compressed) + len(_ZLIB_MAGIC) < len(content):
            return _ZLIB_MAGIC + compressed
    return bytes(content)


def unpack_blob(raw: bytes) -> bytes:
    if isinstance(raw, (bytes, bytearray)) and raw.startswith(_ZLIB_MAGIC):
        return zlib.decompress(raw[len(_ZLIB_MAGIC):])
    return bytes(raw)


def verify_artifact_integrity(path, sha256: str) -> dict:
    """Losslessly retrieve an artifact (compressed or uncompressed) and verify exact SHA-256 match."""
    with connect(path, readonly=True) as db:
        row = db.execute('SELECT content, content_type FROM research_artifacts WHERE sha256=?', (sha256,)).fetchone()
    if not row:
        return {'exists': False, 'verified': False, 'sha256': sha256}
    raw = bytes(row['content'])
    compressed = raw.startswith(_ZLIB_MAGIC)
    restored = unpack_blob(raw)
    computed = hashlib.sha256(restored).hexdigest()
    return {
        'exists': True,
        'verified': computed == sha256,
        'compressed': compressed,
        'stored_bytes': len(raw),
        'original_bytes': len(restored),
        'compression_ratio': round(len(raw) / max(1, len(restored)), 4),
        'sha256': sha256,
        'content_type': row['content_type'],
    }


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
    db.execute("PRAGMA cache_size=-4000")
    db.execute("PRAGMA temp_store=FILE")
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
    raw_bytes = bytes(content)
    digest = fingerprint(raw_bytes)
    stored = pack_blob(raw_bytes)
    with connect(path) as db:
        db.execute("INSERT OR IGNORE INTO research_artifacts VALUES(?,?,?)", (digest, stored, content_type))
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
        return [{**dict(row), "metadata": json.loads(row["metadata"]), "content": unpack_blob(row["content"])} for row in db.execute("SELECT s.*,a.content,a.content_type FROM research_sources s JOIN research_artifacts a ON a.sha256=s.sha256 ORDER BY s.id")]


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


def acquired_source(path, source_id, kind, url, content, metadata, content_type="application/pdf"):
    """Reuse identical evidence on reacquisition; version any substantive metadata change.

    The original source and its first acquisition time remain immutable. This is
    deliberately separate from source(), whose strict overwrite rejection stays intact.
    """
    import json
    volatile = {'collected_at', 'acquired_at', 'document_acquired_at'}
    semantic = {k: v for k, v in metadata.items() if k not in volatile}
    digest = fingerprint(bytes(content))
    identity = (kind, url, digest, encode(semantic))
    def matches(row):
        old = json.loads(row['metadata'])
        return (row['kind'], row['url'], row['sha256'],
                encode({k: v for k, v in old.items() if k not in volatile})) == identity
    with connect(path, readonly=True) as db:
        previous = db.execute('SELECT * FROM research_sources WHERE id=?', (source_id,)).fetchone()
    if previous and matches(previous):
        return source_id
    if previous:
        source_id += '-v-' + fingerprint(identity)[:16]
        with connect(path, readonly=True) as db:
            version = db.execute('SELECT * FROM research_sources WHERE id=?', (source_id,)).fetchone()
        if version and matches(version):
            return source_id
    try:
        source(path, source_id, kind, url, content, metadata, content_type)
    except ValueError:
        # Another acquisition may have saved the same immutable observation.
        with connect(path, readonly=True) as db:
            concurrent = db.execute('SELECT * FROM research_sources WHERE id=?', (source_id,)).fetchone()
        if not concurrent or not matches(concurrent):
            raise
    return source_id
