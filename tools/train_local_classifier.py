"""Train a local CPU-only TF-IDF + Logistic Regression filing classifier distilled from
permitted, quality-checked past SignalDesk classifications and deterministic labels.

Never treats model outputs as independently verified ground truth; enforces chronological
train/validation splitting and requires >=92% held-out precision before enabling high-confidence
local classification. Exports compact JSON weights for zero-sklearn runtime inference in server/local_classifier.py.
"""
import argparse
import hashlib
import json
import re
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROUTER_DB = ROOT / "runtime/inference/gemini/router.sqlite3"
LIVE_DB = ROOT / "runtime/live-paper.sqlite3"
OUT_DIR = ROOT / "research/results/live-learning"
DATASET_PATH = OUT_DIR / "distilled-classifier-dataset.jsonl"
MODEL_PATH = OUT_DIR / "local-filing-classifier.json"

TOKEN_RE = re.compile(r"(?u)\b[a-z][a-z0-9]{1,}\b")


def map_catalyst_class(dev_status: str, title: str, econ: str) -> str:
    """Map a quality-reviewed classification into a clean catalyst taxonomy."""
    status = (dev_status or "").strip().lower()
    blob = f"{title or ''} {econ or ''}".lower()
    if status == "irrelevant":
        return "routine_administrative"
    if re.search(r"\b(?:lowest bidder|l\s*-?\s*1\b|emerged as l1|declared l1)\b", blob) and not re.search(
        r"\bletter of award\b|\bloa\b|\bawarded\b", blob
    ):
        return "l1_bidder"
    if re.search(r"\b(?:cancel|terminat)\w*\b.{0,50}\b(?:order|contract|project|ppa)\b", blob):
        return "contract_cancellation"
    if re.search(r"\b(?:letter of award|work order|purchase order|contract|bagged|secured|awarded)\b.{0,60}\b(?:order|contract|project|epc|supply|mw)\b|\b(?:order|contract)\b.{0,40}\b(?:win|awarded|received|secured)\b", blob):
        return "order_win"
    if re.search(r"\b(?:transcript|earnings call|conference call|guidance)\b", blob):
        return "earnings_call_guidance"
    if re.search(r"\b(?:financial results|quarterly results|q[1-4]\s*fy|net profit|revenue from operations|ebitda)\b", blob):
        return "financial_results"
    if re.search(r"\b(?:acquisit|merger|amalgamat|demerger|share purchase|joint venture|stake\s+in|subsidiar\w*\s+acqui)\b", blob):
        return "acquisition_or_merger"
    if re.search(r"\b(?:lng|natural gas|crude oil|opec|refiner|pipeline|henry hub|ttf|gold|silver|copper|steel)\b", blob) and re.search(
        r"\b(?:outage|shutdown|restart|supply|inventory|tariff|export|sanction|disruption)\b", blob
    ):
        return "commodity_disruption"
    if re.search(r"\b(?:insolvency|ibc|nclt|nclat|cirp|default|debt|repaid|repayment|ncd|debenture|credit rating|fund\s*rais|qip|rights issue)\b", blob):
        return "debt_or_solvency"
    if re.search(r"\b(?:penalty|fine|sebi|rbi|usfda|fda|import alert|warning letter|cease and desist|licen[cs]e|debar|regulatory|policy rate|repo rate|tariff|duty)\b", blob):
        return "regulatory_or_penalty"
    if re.search(r"\b(?:commercial operations|cod\b|commissioned|plant|factory|capacity|expansion|capex|launch|facility)\b", blob):
        return "capex_or_operations"
    return "other_economic"


def extract_examples(*, router_db: Path = ROUTER_DB, live_db: Path = LIVE_DB) -> list[dict]:
    """Build chronologically ordered, deduplicated distillation examples."""
    examples: list[dict] = []
    seen_hashes: set[str] = set()

    def add(text: str, label: str, dev_status: str, created_at: str, provenance: dict):
        cleaned = " ".join((text or "").split())[:4500]
        if len(cleaned) < 40:
            return
        digest = hashlib.sha256(cleaned.lower().encode("utf-8", errors="ignore")).hexdigest()
        if digest in seen_hashes:
            return
        seen_hashes.add(digest)
        examples.append({
            "text_sha256": digest,
            "created_at": created_at or "",
            "text": cleaned,
            "label": label,
            "development_status": dev_status,
            "provenance": provenance,
        })

    # 1. Quality-checked LLM classification records from router.sqlite3
    if router_db.exists():
        conn = sqlite3.connect(f"file:{router_db}?mode=ro", uri=True)
        rows = conn.execute("""
            SELECT at, model, result FROM calls
            WHERE result IS NOT NULL
              AND json_extract(result, '$.status') = 'generated_pending_application_validation'
              AND json_extract(result, '$.schema_title') IN ('BatchInterpretation', 'Development')
            ORDER BY at ASC
        """).fetchall()
        conn.close()
        for at, model, rs in rows:
            try:
                d = json.loads(rs)
            except Exception:
                continue
            if d.get("application_schema_valid") is False:
                continue
            ev = d.get("input_evidence") or {}
            docs = {doc.get("source_id"): doc for doc in ev.get("documents", []) if isinstance(doc, dict)}
            out = d.get("output") or {}
            created_at = d.get("created_at") or datetime.fromtimestamp(at, timezone.utc).isoformat()
            if "items" in out:
                for it in out.get("items", []):
                    doc = docs.get(it.get("event_id")) or (next(iter(docs.values()), {}) if docs else {})
                    pages_txt = " ".join(p.get("text", "") for p in (doc.get("pages") or [])[:2])
                    dev = it.get("development") or {}
                    dev_status = dev.get("status") or ""
                    if not dev_status or not pages_txt.strip():
                        continue
                    label = map_catalyst_class(dev_status, dev.get("title", ""), dev.get("economic_development", ""))
                    add(
                        pages_txt,
                        label,
                        dev_status,
                        created_at,
                        {
                            "origin": "distilled_quality_checked_llm",
                            "model": model,
                            "call_id": d.get("id"),
                            "provider_terms_note": "Candidate training example subject to provider terms; not independently verified ground truth.",
                        },
                    )
            elif "status" in out and docs:
                doc = next(iter(docs.values()))
                pages_txt = " ".join(p.get("text", "") for p in (doc.get("pages") or [])[:2])
                dev_status = out.get("status") or ""
                if dev_status and pages_txt.strip():
                    label = map_catalyst_class(dev_status, out.get("title", ""), out.get("economic_development", ""))
                    add(
                        pages_txt,
                        label,
                        dev_status,
                        created_at,
                        {
                            "origin": "distilled_quality_checked_llm",
                            "model": model,
                            "call_id": d.get("id"),
                            "provider_terms_note": "Candidate training example subject to provider terms; not independently verified ground truth.",
                        },
                    )

    # 2. Deterministic verified administrative & official news examples from live-paper.sqlite3
    if live_db.exists():
        conn = sqlite3.connect(f"file:{live_db}?mode=ro", uri=True)
        rows = conn.execute(
            "SELECT acquired_at, status, payload FROM live_news WHERE status IN ('filtered_administrative', 'official_news_ready') ORDER BY acquired_at ASC"
        ).fetchall()
        conn.close()
        for acq, st, ps in rows:
            try:
                p = json.loads(ps)
            except Exception:
                continue
            title = p.get("title") or ""
            desc = p.get("description") or ""
            fact = p.get("fast_fact") or {}
            quote = fact.get("source_quote") or ""
            txt = f"{title}. {desc}. {quote}".strip()
            if st == "filtered_administrative":
                add(txt, "routine_administrative", "irrelevant", acq, {"origin": "deterministic_rule_verified"})
            elif st == "official_news_ready" and fact.get("category"):
                cat = fact["category"]
                lbl = map_catalyst_class("reported_development", cat, f"{desc} {quote}")
                add(txt, lbl, "reported_development", acq, {"origin": "deterministic_official_fact", "category": cat})

    examples.sort(key=lambda x: (x["created_at"], x["text_sha256"]))
    return examples


def train_and_export(examples: list[dict], *, dataset_path: Path = DATASET_PATH, model_path: Path = MODEL_PATH) -> dict:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import accuracy_score, f1_score, precision_recall_fscore_support
    import numpy as np

    dataset_path.parent.mkdir(parents=True, exist_ok=True)
    with dataset_path.open("w", encoding="utf-8") as fh:
        for row in examples:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    # Filter out ultra-rare classes (<8 total samples) into 'other_economic' so train/val splits stay meaningful
    counts = Counter(e["label"] for e in examples)
    cleaned = []
    for e in examples:
        lbl = e["label"] if counts[e["label"]] >= 8 else "other_economic"
        cleaned.append({**e, "train_label": lbl})

    n = len(cleaned)
    if n < 50:
        raise ValueError(f"Insufficient distillation examples ({n} < 50)")
    split = int(n * 0.80)
    train_rows, val_rows = cleaned[:split], cleaned[split:]

    vectorizer = TfidfVectorizer(
        lowercase=True,
        token_pattern=TOKEN_RE.pattern,
        ngram_range=(1, 2),
        sublinear_tf=True,
        min_df=2,
        max_features=6000,
    )
    X_train = vectorizer.fit_transform([r["text"] for r in train_rows])
    y_train = [r["train_label"] for r in train_rows]
    X_val = vectorizer.transform([r["text"] for r in val_rows])
    y_val = [r["train_label"] for r in val_rows]

    clf = LogisticRegression(
        C=2.0,
        max_iter=1000,
        class_weight="balanced",
        random_state=42,
    )
    clf.fit(X_train, y_train)

    y_pred = clf.predict(X_val)
    probs = clf.predict_proba(X_val)
    classes = list(clf.classes_)

    acc = float(accuracy_score(y_val, y_pred))
    macro_f1 = float(f1_score(y_val, y_pred, average="macro", zero_division=0))
    prec_arr, rec_arr, f1_arr, sup_arr = precision_recall_fscore_support(y_val, y_pred, labels=classes, zero_division=0)

    per_class = {}
    for idx, cls in enumerate(classes):
        per_class[cls] = {
            "precision": round(float(prec_arr[idx]), 4),
            "recall": round(float(rec_arr[idx]), 4),
            "f1": round(float(f1_arr[idx]), 4),
            "support": int(sup_arr[idx]),
        }

    # Evaluate calibrated high-confidence thresholds strictly on chronological holdout
    threshold_sweep = {}
    max_probs = probs.max(axis=1)
    for thr in (0.75, 0.80, 0.85, 0.90, 0.95):
        mask = max_probs >= thr
        covered = int(mask.sum())
        if covered > 0:
            hc_acc = float(accuracy_score([y_val[i] for i in range(len(y_val)) if mask[i]],
                                          [y_pred[i] for i in range(len(y_pred)) if mask[i]]))
        else:
            hc_acc = None
        threshold_sweep[str(thr)] = {
            "covered": covered,
            "coverage_pct": round(100.0 * covered / max(1, len(y_val)), 2),
            "precision": round(hc_acc, 4) if hc_acc is not None else None,
        }

    # Also evaluate per-class precision at >=0.85 and >=0.90 so we ONLY gate classes with proven >=92% precision
    per_class_thresholds = {}
    for idx, cls in enumerate(classes):
        best_thr = None
        best_prec = 0.0
        best_cov = 0
        for thr in (0.85, 0.90, 0.95):
            idxs = [i for i in range(len(y_val)) if y_pred[i] == cls and max_probs[i] >= thr]
            if len(idxs) >= 5:
                p = sum(1 for i in idxs if y_val[i] == cls) / len(idxs)
                if p >= 0.92:
                    best_thr = thr
                    best_prec = p
                    best_cov = len(idxs)
                    break
        if best_thr is not None:
            per_class_thresholds[cls] = {
                "threshold": best_thr,
                "heldout_precision": round(best_prec, 4),
                "heldout_covered": best_cov,
            }

    # Export compact pure-JSON/NumPy weights so .venv needs ZERO sklearn at runtime!
    artifact = {
        "version": "local-tfidf-logreg-v1",
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "provenance_note": "Distilled from quality-checked SignalDesk outputs and deterministic rules; chronological 80/20 holdout evaluated; not independent ground truth.",
        "n_total": n,
        "n_train": len(train_rows),
        "n_val": len(val_rows),
        "classes": classes,
        "vocabulary": {k: int(v) for k, v in vectorizer.vocabulary_.items()},
        "idf": [round(float(x), 6) for x in vectorizer.idf_],
        "coef": [[round(float(v), 6) for v in row] for row in clf.coef_],
        "intercept": [round(float(v), 6) for v in clf.intercept_],
        "sublinear_tf": True,
        "ngram_range": [1, 2],
        "metrics": {
            "chronological_holdout_accuracy": round(acc, 4),
            "chronological_holdout_macro_f1": round(macro_f1, 4),
            "per_class": per_class,
            "threshold_sweep": threshold_sweep,
            "qualified_high_confidence_classes": per_class_thresholds,
        },
    }
    tmp = model_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(artifact, ensure_ascii=False), encoding="utf-8")
    tmp.replace(model_path)
    return {
        "dataset_path": str(dataset_path),
        "model_path": str(model_path),
        "model_kb": round(model_path.stat().st_size / 1024, 1),
        "n_total": n,
        "n_train": len(train_rows),
        "n_val": len(val_rows),
        "label_distribution": dict(Counter(r["train_label"] for r in cleaned)),
        "metrics": artifact["metrics"],
    }


def main():
    parser = argparse.ArgumentParser(description="Train distilled local TF-IDF + LogisticRegression filing classifier.")
    parser.add_argument("--router-db", type=Path, default=ROUTER_DB)
    parser.add_argument("--live-db", type=Path, default=LIVE_DB)
    args = parser.parse_args()
    examples = extract_examples(router_db=args.router_db, live_db=args.live_db)
    summary = train_and_export(examples)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
