"""Live CPU-only quantized MiniLM ONNX semantic index for historical comparables and company claims.

Precomputes and persists 384-dim L2-normalized float32 embeddings in SQLite so retrieval runs
in milliseconds instead of scanning thousands of JSON rows. Strictly enforces point-in-time
cutoffs and combines semantic similarity with economic mechanism, issuer/industry exposure,
financial scale, and event stage.
"""
import hashlib
import json
import re
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

import numpy as np

from . import research_store as store

ROOT = Path(__file__).resolve().parents[1]
MINILM_DIR = ROOT / "runtime/models/minilm-onnx"
INDEX_DB = ROOT / "runtime/historical/semantic_index.sqlite3"
DIM = 384

_LOCK = threading.RLock()
_EMBEDDER = {"loaded": False, "tok": None, "sess": None, "inputs": []}
_MEM_CACHE = {"db": None, "hist_count": -1, "hist_rows": [], "hist_mat": None, "claims": {}, "last_sync": {}}

_INSIDER_NOISE = re.compile(
    r"\binsider trading\b|\bpit regulations?\b|regulation 7\(2\)|regulation 29\(|\bsast\b|"
    r"trading window|loss of share|duplicate share|postal ballot",
    re.I,
)


def _load_embedder():
    with _LOCK:
        if _EMBEDDER["loaded"]:
            return _EMBEDDER["tok"], _EMBEDDER["sess"], _EMBEDDER["inputs"]
        model_file = MINILM_DIR / "onnx_model_quint8_avx2.onnx"
        tok_file = MINILM_DIR / "tokenizer.json"
        if not model_file.exists() or not tok_file.exists():
            return None, None, []
        import onnxruntime as ort
        from tokenizers import Tokenizer

        tok = Tokenizer.from_file(str(tok_file))
        tok.enable_truncation(max_length=256)
        tok.enable_padding(length=None)
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        opts.inter_op_num_threads = 1
        opts.enable_cpu_mem_arena = False
        opts.enable_mem_pattern = False
        sess = ort.InferenceSession(str(model_file), sess_options=opts, providers=["CPUExecutionProvider"])
        in_names = [i.name for i in sess.get_inputs()]
        _EMBEDDER.update(loaded=True, tok=tok, sess=sess, inputs=in_names)
        return tok, sess, in_names


def available() -> bool:
    return (MINILM_DIR / "onnx_model_quint8_avx2.onnx").exists() and (MINILM_DIR / "tokenizer.json").exists()


def embed_texts(texts: list[str], *, batch_size: int = 32) -> np.ndarray | None:
    if not texts:
        return np.zeros((0, DIM), dtype=np.float32)
    tok, sess, in_names = _load_embedder()
    if tok is None or sess is None:
        return None
    out_chunks = []
    for i in range(0, len(texts), batch_size):
        batch = [" ".join((t or "").split())[:1500] or "empty" for t in texts[i:i + batch_size]]
        encs = tok.encode_batch(batch)
        ids = np.asarray([e.ids for e in encs], dtype=np.int64)
        mask = np.asarray([e.attention_mask for e in encs], dtype=np.int64)
        tt = np.zeros_like(ids, dtype=np.int64)
        feed = {k: v for k, v in [("input_ids", ids), ("attention_mask", mask), ("token_type_ids", tt)] if k in in_names}
        hidden = sess.run(None, feed)[0]  # (B, T, 384)
        mask_f = mask[:, :, None].astype(np.float32)
        pooled = (hidden * mask_f).sum(axis=1) / np.clip(mask_f.sum(axis=1), 1e-9, None)
        norms = np.linalg.norm(pooled, axis=1, keepdims=True)
        normed = pooled / np.clip(norms, 1e-9, None)
        out_chunks.append(normed.astype(np.float32))
    return np.vstack(out_chunks)


def _init_index(index_path: Path):
    index_path.parent.mkdir(parents=True, exist_ok=True)
    with store.connect(index_path) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS historical_events(
                event_id TEXT PRIMARY KEY,
                public_at TEXT NOT NULL,
                source_id TEXT NOT NULL,
                source_sha256 TEXT,
                source_url TEXT,
                companies TEXT NOT NULL,
                mechanism_bucket TEXT NOT NULL,
                stage TEXT,
                order_ratio REAL,
                title TEXT,
                economic_development TEXT,
                assessment_id TEXT,
                available_at TEXT,
                memory_kind TEXT,
                text_sha256 TEXT NOT NULL,
                embedding BLOB NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_hist_pub ON historical_events(public_at);
            CREATE TABLE IF NOT EXISTS company_claims(
                claim_id TEXT PRIMARY KEY,
                company_id TEXT NOT NULL,
                source_id TEXT NOT NULL,
                known_from TEXT,
                text_sha256 TEXT NOT NULL,
                embedding BLOB NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_claims_comp ON company_claims(company_id);
            CREATE TABLE IF NOT EXISTS index_meta(
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
        """)


def _mechanism_bucket(text: str) -> str:
    t = (text or "").lower()
    if re.search(r"\b(?:order|contract|work order|letter of award|\bloa\b|\bl1\b|lowest bidder|epc|bagged|secured|awarded)\b", t):
        return "contract_order"
    if re.search(r"\b(?:acquisit|merger|amalgamat|demerger|share purchase|joint venture|stake)\b", t):
        return "acquisition_merger"
    if re.search(r"\b(?:financial results|revenue|net profit|ebitda|earnings|quarter|q[1-4]\s*fy)\b", t):
        return "financial_results"
    if re.search(r"\b(?:insolvency|ibc|nclt|cirp|default|debt|ncd|debenture|refinanc|repay)\b", t):
        return "debt_solvency"
    if re.search(r"\b(?:import alert|warning letter|usfda|fda|cease and desist|licen[cs]e|debar|penalty|fine|sebi|rbi|repo rate|tariff|duty)\b", t):
        return "regulatory_policy"
    if re.search(r"\b(?:clos(?:e|ing|ure)|discontinu|shut\w*|loss[- ]making|restructur|divest|sale of business)\b", t):
        return "restructuring_exit"
    if re.search(r"\b(?:capacity|plant|factory|commissioned|commercial operations|capex|expansion|ppa|solar|wind)\b", t):
        return "capacity_operations"
    return "other"


def _event_stage(text: str) -> str:
    t = (text or "").lower()
    if re.search(r"\b(?:lowest bidder|\bl1\b|l-1)\b", t) and not re.search(r"\bletter of award|\bloa\b|\bawarded\b", t):
        return "lowest_bidder"
    if re.search(r"\b(?:cancel|terminat)\w*\b", t):
        return "cancelled"
    if re.search(r"\b(?:completed|closed|commissioned|awarded|letter of award|\bloa\b)\b", t):
        return "confirmed"
    if re.search(r"\b(?:proposed|proposal|letter of intent|\bloi\b|\bmou\b|subject to)\b", t):
        return "proposed"
    return "reported"


def sync_historical_index(epc_path: Path, *, external_memory: list | None = None, index_path: Path = INDEX_DB, max_new: int = 1200) -> int:
    """Incrementally embed and persist new historical events from epc.sqlite3, historical_library, and external_memory."""
    if not available():
        return 0
    _init_index(index_path)
    with store.connect(index_path, readonly=True) as db:
        existing = {r[0] for r in db.execute("SELECT event_id FROM historical_events").fetchall()}

    candidates = []
    seen = set(existing)

    # 1. External curated memory
    for row in (external_memory or []):
        eid = str(row.get("id") or "")
        if not eid or eid in seen or not row.get("source_id") or not row.get("public_at"):
            continue
        dev = row.get("development") or {}
        title = dev.get("title") or ""
        econ = dev.get("economic_development") or row.get("text", "")[:800]
        if _INSIDER_NOISE.search(title + " " + econ):
            continue
        seen.add(eid)
        candidates.append({
            "event_id": eid,
            "public_at": row["public_at"],
            "source_id": row["source_id"],
            "source_sha256": row.get("source_sha256") or "",
            "source_url": row.get("url") or "",
            "companies": sorted(set(row.get("companies") or [])),
            "title": title[:220],
            "economic_development": econ[:1000],
            "order_ratio": (row.get("financial_features") or {}).get("order_revenue_ratio_pct"),
            "assessment_id": row.get("assessment_id"),
            "available_at": row.get("assessment_available_at") or row["public_at"],
            "memory_kind": row.get("memory_kind") or "external_memory",
        })

    # 2. Historical library (verified EPC / general catalyst archive)
    try:
        from .historical_library import candidates as lib_candidates
        for row in lib_candidates(epc_path, "2099-01-01T00:00:00+00:00", text=""):
            eid = str(row.get("id") or "")
            if not eid or eid in seen or not row.get("source_id") or not row.get("public_at"):
                continue
            dev = row.get("development") or {}
            title = dev.get("title") or ""
            econ = dev.get("economic_development") or row.get("text", "")[:800]
            if _INSIDER_NOISE.search(title + " " + econ):
                continue
            seen.add(eid)
            candidates.append({
                "event_id": eid,
                "public_at": row["public_at"],
                "source_id": row["source_id"],
                "source_sha256": row.get("source_sha256") or "",
                "source_url": row.get("url") or "",
                "companies": sorted(set(row.get("companies") or [])),
                "title": title[:220],
                "economic_development": econ[:1000],
                "order_ratio": (row.get("financial_features") or {}).get("order_revenue_ratio_pct"),
                "assessment_id": row.get("assessment_id"),
                "available_at": row.get("assessment_available_at") or row["public_at"],
                "memory_kind": row.get("memory_kind") or "historical_library",
            })
    except Exception:
        pass

    # 3. Prospective assessments with completed analyses in epc.sqlite3
    if Path(epc_path).exists():
        with store.connect(epc_path, readonly=True) as db:
            rows = db.execute(
                "SELECT id, event_id, completed_at, payload FROM research_prospective_assessments "
                "WHERE json_extract(payload, '$.analysis') IS NOT NULL ORDER BY completed_at DESC LIMIT 2500"
            ).fetchall()
        for aid, eid, comp_at, ps in rows:
            if len(candidates) >= max_new:
                break
            if not eid or eid in seen or str(eid).startswith("replay-test") or "REPLAYED_HISTORICAL_TEST_NOT_PROSPECTIVE" in ps:
                continue
            try:
                assessment = json.loads(ps)
                prev = assessment.get("analysis") or {}
                src = prev.get("event_source") or {}
                pub = assessment.get("news_publication_at") or src.get("public_at")
                if not pub or not src.get("source_id"):
                    continue
                dev = prev.get("development") or {}
                title = dev.get("title") or ""
                econ = dev.get("economic_development") or ""
                if dev.get("status") == "irrelevant" or _INSIDER_NOISE.search(title + " " + econ):
                    continue
                comps = [h["company_id"] for h in (prev.get("reasoning") or {}).get("hypotheses", []) if h.get("company_id")]
                orig_imp = (assessment.get("original_news") or {}).get("importance") or {}
                ratio = orig_imp.get("order_revenue_ratio_pct")
                seen.add(eid)
                candidates.append({
                    "event_id": eid,
                    "public_at": pub,
                    "source_id": src["source_id"],
                    "source_sha256": src.get("source_sha256") or "",
                    "source_url": src.get("source_url") or "",
                    "companies": sorted(set(comps)),
                    "title": title[:220],
                    "economic_development": econ[:1000],
                    "order_ratio": ratio if isinstance(ratio, (int, float)) else None,
                    "assessment_id": aid,
                    "available_at": comp_at or pub,
                    "memory_kind": "frozen_prospective_analysis",
                })
            except Exception:
                continue

    if not candidates:
        import time as _time
        with store.connect(index_path) as db:
            db.execute("INSERT OR REPLACE INTO index_meta VALUES('last_sync_epoch', ?)", (str(_time.time()),))
        return 0
    candidates = candidates[:max_new]
    texts = [f"{c['title']}. {c['economic_development']}".strip() for c in candidates]
    vecs = embed_texts(texts)
    if vecs is None:
        return 0

    import time as _time
    with store.connect(index_path) as db:
        db.execute("BEGIN IMMEDIATE")
        for c, txt, vec in zip(candidates, texts, vecs):
            bucket = _mechanism_bucket(txt)
            stage = _event_stage(txt)
            sha = hashlib.sha256(txt.encode("utf-8", errors="ignore")).hexdigest()[:24]
            db.execute(
                "INSERT OR IGNORE INTO historical_events VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    c["event_id"], c["public_at"], c["source_id"], c["source_sha256"], c["source_url"],
                    json.dumps(c["companies"]), bucket, stage, c["order_ratio"], c["title"],
                    c["economic_development"], c["assessment_id"], c["available_at"], c["memory_kind"],
                    sha, vec.tobytes(),
                ),
            )
        db.execute("INSERT OR REPLACE INTO index_meta VALUES('last_sync_epoch', ?)", (str(_time.time()),))
    with _LOCK:
        _MEM_CACHE["hist_count"] = -1  # invalidate matrix cache
    return len(candidates)


def _load_hist_matrix(index_path: Path):
    with store.connect(index_path, readonly=True) as db:
        cnt = db.execute("SELECT COUNT(*) FROM historical_events").fetchone()[0]
        with _LOCK:
            if _MEM_CACHE["db"] == str(index_path) and _MEM_CACHE["hist_count"] == cnt and _MEM_CACHE["hist_mat"] is not None:
                return _MEM_CACHE["hist_rows"], _MEM_CACHE["hist_mat"]
        rows = [dict(r) for r in db.execute(
            "SELECT event_id, public_at, source_id, source_sha256, source_url, companies, mechanism_bucket, "
            "stage, order_ratio, title, economic_development, assessment_id, available_at, memory_kind, embedding "
            "FROM historical_events"
        ).fetchall()]
    if not rows:
        return [], np.zeros((0, DIM), dtype=np.float32)
    mat = np.vstack([np.frombuffer(r.pop("embedding"), dtype=np.float32) for r in rows])
    for r in rows:
        r["companies_list"] = json.loads(r["companies"])
    with _LOCK:
        _MEM_CACHE.update(db=str(index_path), hist_count=cnt, hist_rows=rows, hist_mat=mat)
    return rows, mat


def _resolve_index_path(epc_path: Path, index_path: Path | None) -> Path:
    if index_path is not None:
        return Path(index_path)
    ep = Path(epc_path).resolve()
    prod = (ROOT / "runtime/historical/epc.sqlite3").resolve()
    if ep == prod:
        return INDEX_DB
    return ep.with_name(ep.stem + "_semantic.sqlite3")


def search_historical(analysis: dict, *, epc_path: Path, external_memory: list | None = None,
                      index_path: Path | None = None, limit: int = 5) -> list[dict] | None:
    """Fast indexed MiniLM semantic + mechanism + scale + stage retrieval (<40ms)."""
    import time as _time
    if not available():
        return None
    idx_path = _resolve_index_path(epc_path, index_path)
    sync_key = str(idx_path)
    now_t = _time.monotonic()
    last_s = _MEM_CACHE["last_sync"].get(sync_key, 0.0)
    needs_sync = (not idx_path.exists()) or (now_t - last_s >= 600.0)
    if needs_sync and idx_path.exists():
        # Cross-process TTL: skip rescanning epc.sqlite3 if persisted index was synced within 10 minutes
        try:
            with store.connect(idx_path, readonly=True) as db:
                has_meta = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='index_meta'").fetchone()
                cnt_row = db.execute("SELECT COUNT(*) FROM historical_events").fetchone()
                if has_meta and cnt_row and cnt_row[0] > 0:
                    m = db.execute("SELECT value FROM index_meta WHERE key='last_sync_epoch'").fetchone()
                    if m and (_time.time() - float(m[0]) < 600.0):
                        needs_sync = False
                        _MEM_CACHE["last_sync"][sync_key] = now_t
        except Exception:
            pass
    if needs_sync:
        sync_historical_index(epc_path, external_memory=external_memory, index_path=idx_path, max_new=300)
        _MEM_CACHE["last_sync"][sync_key] = now_t
    rows, mat = _load_hist_matrix(idx_path)
    if not rows:
        return []

    cutoff = datetime.fromisoformat(analysis["event_source"]["public_at"])
    dev = analysis.get("development") or {}
    subj_text = " ".join([
        dev.get("title", ""), dev.get("economic_development", ""),
        *(dev.get("products") or []), *(dev.get("industries") or []),
    ]).strip()
    if not subj_text:
        return []
    q_vec = embed_texts([subj_text])
    if q_vec is None:
        return None
    sims = (mat @ q_vec[0]).astype(np.float64)

    subj_bucket = _mechanism_bucket(subj_text)
    subj_stage = _event_stage(subj_text)
    subj_companies = {h["company_id"] for h in (analysis.get("reasoning") or {}).get("hypotheses", []) if h.get("company_id")}
    subj_ratio = (analysis.get("financial_context") or {}).get("order_revenue_ratio_pct")
    src_id = analysis["event_source"].get("source_id")
    src_sha = analysis["event_source"].get("source_sha256")

    scored = []
    # Pre-filter top 80 by semantic similarity for speed
    top_idx = np.argsort(-sims)[:80]
    for i in top_idx:
        sim = float(sims[i])
        if sim < 0.34:
            break
        r = rows[i]
        try:
            pub_dt = datetime.fromisoformat(r["public_at"])
        except Exception:
            continue
        if pub_dt >= cutoff:
            continue
        if r["source_id"] == src_id or (src_sha and r["source_sha256"] and r["source_sha256"] == src_sha):
            continue
        same_company = bool(subj_companies & set(r["companies_list"]))
        same_mech = (r["mechanism_bucket"] == subj_bucket and subj_bucket != "other")
        same_stage = (r["stage"] == subj_stage)
        # Require semantic similarity AND either same mechanism, same issuer, or very high semantic similarity (>=0.58)
        if not same_company and not same_mech and sim < 0.58:
            continue
        scale_match = bool(
            isinstance(subj_ratio, (int, float)) and isinstance(r["order_ratio"], (int, float))
            and subj_ratio > 0 and r["order_ratio"] > 0 and 0.4 <= (r["order_ratio"] / subj_ratio) <= 2.5
        )
        dims = []
        if same_mech: dims.append("mechanism_family")
        if same_company: dims.append("same_issuer")
        if same_stage: dims.append("event_stage")
        if scale_match: dims.append("comparable_financial_scale")
        dims.append("minilm_semantic_similarity")
        score = round(0.65 * sim + 0.15 * int(same_mech) + 0.10 * int(same_company) + 0.05 * int(same_stage) + 0.05 * int(scale_match), 6)
        scored.append((score, sim, r, dims))

    scored.sort(key=lambda x: (-x[0], x[2]["public_at"]))
    out = []
    for score, sim, r, dims in scored[:limit]:
        out.append({
            "event_id": r["event_id"],
            "source_url": r["source_url"],
            "source_id": r["source_id"],
            "source_sha256": r["source_sha256"],
            "public_at": r["public_at"],
            "development": {"title": r["title"], "economic_development": r["economic_development"]},
            "mechanism_bucket": r["mechanism_bucket"],
            "stage": r["stage"],
            "retrieval_score": score,
            "semantic_cosine": round(sim, 4),
            "companies": r["companies_list"],
            "outcome_identity_version": 2,
            "matched_dimensions": dims,
            "method": "minilm_onnx_indexed_hybrid_v1",
            "memory_kind": r["memory_kind"],
            "assessment_id": r["assessment_id"],
        })
    return out


def semantic_claim_scores(query_text: str, claims: list[dict], *, index_path: Path = INDEX_DB) -> dict[str, float]:
    """Return {claim_id: cosine_similarity} using persisted MiniLM ONNX embeddings for company knowledge claims."""
    if not claims or not query_text or not available():
        return {}
    _init_index(index_path)
    q_vec = embed_texts([query_text])
    if q_vec is None:
        return {}
    q = q_vec[0]
    ids = [c["id"] for c in claims if c.get("id")]
    cached_vecs = {}
    with store.connect(index_path, readonly=True) as db:
        for i in range(0, len(ids), 400):
            chunk = ids[i:i + 400]
            ph = ",".join("?" for _ in chunk)
            for cid, blob in db.execute(f"SELECT claim_id, embedding FROM company_claims WHERE claim_id IN ({ph})", chunk):
                cached_vecs[cid] = np.frombuffer(blob, dtype=np.float32)

    missing = [c for c in claims if c.get("id") and c["id"] not in cached_vecs]
    if missing:
        texts = [
            f"{c.get('subject','')} {c.get('relationship','')} {c.get('object','')} {c.get('scope','')} {(c.get('evidence') or {}).get('quote','')}"
            for c in missing
        ]
        new_vecs = embed_texts(texts)
        if new_vecs is not None:
            with store.connect(index_path) as db:
                db.execute("BEGIN IMMEDIATE")
                for c, txt, vec in zip(missing, texts, new_vecs):
                    sha = hashlib.sha256(txt.encode("utf-8", errors="ignore")).hexdigest()[:24]
                    db.execute(
                        "INSERT OR IGNORE INTO company_claims VALUES(?,?,?,?,?,?)",
                        (c["id"], c.get("company_id", ""), c.get("source_id", ""), c.get("known_from"), sha, vec.tobytes()),
                    )
                    cached_vecs[c["id"]] = vec

    scores = {}
    for cid in ids:
        v = cached_vecs.get(cid)
        if v is not None:
            scores[cid] = float(np.dot(v, q))
    return scores
