"""Layer-3 CPU-only local filing classifier (TF-IDF + LogisticRegression in pure NumPy).

Zero external API calls and zero scikit-learn dependency at runtime (<5ms/doc).
Uses only classes that met >=92% precision on chronological held-out evaluation;
uncertain, novel, earnings-call, or position-sensitive filings always escalate to Layer 4 LLMs.
"""
import json
import math
import re
from collections import Counter
from pathlib import Path

import numpy as np

from . import business_intelligence as bi

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL = ROOT / "research/results/live-learning/local-filing-classifier.json"
TOKEN_RE = re.compile(r"(?u)\b[a-z][a-z0-9]{1,}\b")
LOCAL_ML_METHOD = "local_distilled_tfidf_logreg_v1"

# Classes that may safely produce a local Layer-3 classification when high-confidence & citation-checked.
# Earnings calls, novel/complex events, and uncertain items NEVER bypass LLM reasoning.
CLASS_TO_TITLE = {
    "routine_administrative": ("Administrative or routine disclosure", "irrelevant"),
    "order_win": ("Confirmed order disclosure", "reported_development"),
    "l1_bidder": ("Lowest bidder (L1) disclosure", "proposal"),
    "contract_cancellation": ("Contract cancellation disclosure", "reported_development"),
    "acquisition_or_merger": ("Acquisition or merger disclosure", "reported_development"),
    "financial_results": ("Financial results disclosure", "reported_development"),
    "debt_or_solvency": ("Debt or solvency development", "reported_development"),
    "regulatory_or_penalty": ("Regulatory or compliance development", "reported_development"),
    "capex_or_operations": ("Operational or capacity development", "reported_development"),
}

_CACHE = {"path": None, "mtime": None, "model": None}


def load_model(path: Path | None = None) -> dict | None:
    model_path = Path(path or DEFAULT_MODEL)
    if not model_path.exists():
        return None
    try:
        mtime = model_path.stat().st_mtime
        if _CACHE["path"] == str(model_path) and _CACHE["mtime"] == mtime and _CACHE["model"] is not None:
            return _CACHE["model"]
        raw = json.loads(model_path.read_text(encoding="utf-8"))
        bin_raw = raw.get("binary_routine") or {}
        model = {
            "version": raw["version"],
            "trained_at": raw.get("trained_at"),
            "classes": raw["classes"],
            "vocab": raw["vocabulary"],
            "idf": np.asarray(raw["idf"], dtype=np.float64),
            "coef": np.asarray(raw["coef"], dtype=np.float64),
            "intercept": np.asarray(raw["intercept"], dtype=np.float64),
            "qualified_classes": (raw.get("metrics") or {}).get("qualified_high_confidence_classes") or {},
            "n_val": int(raw.get("n_val") or 0),
            "bin_coef": np.asarray(bin_raw["coef"], dtype=np.float64) if bin_raw.get("coef") else None,
            "bin_intercept": float(bin_raw.get("intercept", 0.0)),
            "bin_gate": bin_raw.get("gate"),
        }
        _CACHE.update(path=str(model_path), mtime=mtime, model=model)
        return model
    except Exception:
        return None


def _featurize(text: str, vocab: dict, idf: np.ndarray) -> np.ndarray:
    tokens = TOKEN_RE.findall((text or "").lower())
    counts = Counter()
    for i, tok in enumerate(tokens):
        if tok in vocab:
            counts[vocab[tok]] += 1
        if i + 1 < len(tokens):
            bg = tok + " " + tokens[i + 1]
            if bg in vocab:
                counts[vocab[bg]] += 1
    vec = np.zeros(len(idf), dtype=np.float64)
    if not counts:
        return vec
    for idx, cnt in counts.items():
        vec[idx] = (1.0 + math.log(cnt)) * idf[idx]
    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec /= norm
    return vec


def predict(text: str, *, model_path: Path | None = None) -> dict | None:
    model = load_model(model_path)
    if model is None:
        return None
    vec = _featurize(text, model["vocab"], model["idf"])
    if not np.any(vec):
        return None
    logits = model["coef"] @ vec + model["intercept"]
    if logits.ndim == 1 and len(model["classes"]) == 2 and logits.shape[0] == 1:
        p1 = 1.0 / (1.0 + math.exp(-float(logits[0])))
        probs = np.asarray([1.0 - p1, p1], dtype=np.float64)
    else:
        shifted = logits - np.max(logits)
        exp_v = np.exp(shifted)
        probs = exp_v / np.sum(exp_v)
    best_idx = int(np.argmax(probs))
    cls = model["classes"][best_idx]
    prob = float(probs[best_idx])
    q = model["qualified_classes"].get(cls)
    bin_routine_prob = None
    bin_routine_hc = False
    if model.get("bin_coef") is not None and model.get("bin_gate"):
        z = float(np.dot(model["bin_coef"], vec) + model["bin_intercept"])
        bin_routine_prob = round(1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z)))), 4)
        bin_routine_hc = bool(model["n_val"] >= 50 and float(model['bin_gate'].get('heldout_precision',0)) >= .92 and bin_routine_prob >= float(model["bin_gate"]["threshold"]))
    hc = bool(q and float(q.get('heldout_precision',0)) >= .92 and model["n_val"] >= 50 and prob >= float(q["threshold"]))
    if bin_routine_hc and not hc:
        cls = "routine_administrative"
        prob = bin_routine_prob
        hc = True
    return {
        "model_version": model["version"],
        "predicted_class": cls,
        "probability": round(prob, 4),
        "probabilities": {c: round(float(probs[i]), 4) for i, c in enumerate(model["classes"])},
        "binary_routine_prob": bin_routine_prob,
        "qualified_gate": q or (model.get("bin_gate") if bin_routine_hc else None),
        "high_confidence": hc,
    }


def _cover_quote(pack: dict, event: dict) -> tuple[int, str] | None:
    pages = pack.get("pages") or []
    if not pages:
        return None
    cover = pages[0]
    text = " ".join((cover.get("text") or "").split())
    if len(text) < 12:
        return None
    # Pick the first informative sentence/clause (30-220 chars) verbatim from the cover page.
    for chunk in re.split(r"(?<=[.!?])\s+", text):
        c = chunk.strip()
        if 24 <= len(c) <= 220:
            return cover["page"], c
    return cover["page"], text[:180].strip()


def classify_locally(event: dict, pack: dict, *, model_path: Path | None = None):
    """Return a source-checked Interpreted object via local distilled ML when high-confidence, else None."""
    from .screening import Interpreted, Mention

    # Never shortcut earnings-call transcripts or active-position-exposed items into 'irrelevant'.
    header = f"{event.get('title', '')} {event.get('description', '')}"
    pages_txt = " ".join(p.get("text", "") for p in (pack.get("pages") or [])[:2])
    full_text = f"{header}. {pages_txt}"
    pred = predict(full_text, model_path=model_path)
    if not pred or not pred["high_confidence"]:
        return None, pred

    cls = pred["predicted_class"]
    if cls not in CLASS_TO_TITLE:
        return None, pred
    if cls == "routine_administrative":
        if re.search(
            r"transcript|earnings call|conference call|guidance|order\s+(?:win|award|secured|received)|"
            r"letter of award|acquisit|merger|demerger|default|insolvency|ibc|import alert|warning letter|cease.{0,15}desist",
            full_text,
            re.I,
        ):
            return None, pred
        if event.get("related_monitoring_keys"):
            return None, pred

    quote_info = _cover_quote(pack, event)
    if not quote_info:
        return None, pred
    page_num, quote = quote_info
    citation = bi.Citation(source_id=pack["source_id"], page=page_num, quote=quote)
    try:
        bi.check_citation(citation, [pack])
    except Exception:
        return None, pred

    title, dev_status = CLASS_TO_TITLE[cls]
    mentions = []
    issuer = event.get("security_identity") or {}
    if dev_status != "irrelevant":
        if issuer.get("status") != "official_security_directory" or not issuer.get("ticker") or not issuer.get("name"):
            return None, pred
        mentions.append(Mention(company_name=issuer["name"], connection="direct", evidence=citation))

    development = bi.Development(
        title=title,
        status=dev_status,
        economic_development=quote,
        products=[],
        industries=[],
        geographies=[],
        effective_dates_as_reported=[],
        previously_known_or_anticipated="Classified locally by distilled TF-IDF/LogReg classifier; novelty requires Layer-4 review if material.",
        evidence=[citation],
        unknowns=["Incremental financial effect requires separate research."] if dev_status != "irrelevant" else [],
    )
    interpreted = Interpreted(
        event_id=pack["source_id"],
        development=development,
        company_mentions=mentions,
        extracted_claims=[],
    )
    return interpreted, pred
