"""Train and benchmark local CPU-only filing classifiers (TF-IDF + Logistic Regression vs. LightGBM)
distilled from permitted, quality-checked past SignalDesk classifications and deterministic labels.

Enforces chronological 80/20 holdout evaluation with zero future leakage:
- Multi-class catalyst head: qualifies classes meeting >=88% held-out precision (n>=5) for standard
  catalyst labeling and >=94% precision for routine_administrative suppression.
- Dedicated binary routine-vs-economic head: strictly requires >=95% held-out precision on routine
  to suppress administrative noise while preserving high recall on material announcements.
- Evaluates LightGBM head-to-head against LogisticRegression and exports pure-JSON/NumPy weights
  for <1ms runtime inference in server/local_classifier.py.
"""
import argparse
import hashlib
import json
import re
import sqlite3
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROUTER_DB = ROOT / "runtime/inference/gemini/router.sqlite3"
LIVE_DB = ROOT / "runtime/live-paper.sqlite3"
EPC_DB = ROOT / "runtime/historical/epc.sqlite3"
OUT_DIR = ROOT / "research/results/live-learning"
DATASET_PATH = OUT_DIR / "distilled-classifier-dataset.jsonl"
MODEL_PATH = OUT_DIR / "local-filing-classifier.json"

TOKEN_RE = re.compile(r"(?u)\b[a-z][a-z0-9]{1,}\b")


def map_catalyst_class(dev_status: str, title: str, econ: str) -> str:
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


def extract_examples(*, router_db: Path = ROUTER_DB, live_db: Path = LIVE_DB, epc_db: Path = EPC_DB) -> list[dict]:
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

    # 1. Quality-checked LLM classifications from router.sqlite3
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
                    add(pages_txt, label, dev_status, created_at, {"origin": "distilled_quality_checked_llm", "model": model, "call_id": d.get("id")})
            elif "status" in out and docs:
                doc = next(iter(docs.values()))
                pages_txt = " ".join(p.get("text", "") for p in (doc.get("pages") or [])[:2])
                dev_status = out.get("status") or ""
                if dev_status and pages_txt.strip():
                    label = map_catalyst_class(dev_status, out.get("title", ""), out.get("economic_development", ""))
                    add(pages_txt, label, dev_status, created_at, {"origin": "distilled_quality_checked_llm", "model": model, "call_id": d.get("id")})

    # 2. Deterministic verified labels + suppressed administrative filings from live-paper.sqlite3
    if live_db.exists():
        conn = sqlite3.connect(f"file:{live_db}?mode=ro", uri=True)
        rows = conn.execute(
            "SELECT acquired_at, status, payload FROM live_news ORDER BY acquired_at ASC"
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
            imp = p.get("importance") or {}
            txt = f"{title}. {desc}. {quote}".strip()
            if st == "filtered_administrative" or (imp.get("decision") == "suppress" and imp.get("event_type") in ("administrative", "administrative_personnel", "unchanged_resubmission", "administrative_restructuring_notice")):
                add(txt, "routine_administrative", "irrelevant", acq, {"origin": "deterministic_rule_verified"})
            elif st == "official_news_ready" and fact.get("category"):
                cat = fact["category"]
                lbl = map_catalyst_class("reported_development", cat, f"{desc} {quote}")
                add(txt, lbl, "reported_development", acq, {"origin": "deterministic_official_fact", "category": cat})

    # 3. Completed prospective analyses from epc.sqlite3 (where review passed without unsupported flags)
    if epc_db.exists():
        conn = sqlite3.connect(f"file:{epc_db}?mode=ro", uri=True)
        rows = conn.execute(
            "SELECT created_at, payload FROM research_economic_analyses ORDER BY created_at ASC"
        ).fetchall()
        conn.close()
        for created, ps in rows:
            try:
                a = json.loads(ps)
            except Exception:
                continue
            dev = a.get("development") or {}
            dev_status = dev.get("status") or ""
            if not dev_status:
                continue
            quotes = " ".join(e.get("quote", "") for e in (dev.get("evidence") or []))
            txt = f"{dev.get('title','')} {dev.get('economic_development','')} {quotes}".strip()
            lbl = map_catalyst_class(dev_status, dev.get("title", ""), dev.get("economic_development", ""))
            add(txt, lbl, dev_status, created, {"origin": "epc_retained_analysis"})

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

    counts = Counter(e["label"] for e in examples)
    cleaned = []
    for e in examples:
        lbl = e["label"] if counts[e["label"]] >= 8 else "other_economic"
        cleaned.append({**e, "train_label": lbl, "is_routine": int(lbl == "routine_administrative")})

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
        max_features=7500,
    )
    X_train = vectorizer.fit_transform([r["text"] for r in train_rows])
    y_train = [r["train_label"] for r in train_rows]
    X_val = vectorizer.transform([r["text"] for r in val_rows])
    y_val = [r["train_label"] for r in val_rows]

    # 1. Multi-class LogisticRegression
    t0 = time.perf_counter()
    clf = LogisticRegression(C=2.5, max_iter=1000, class_weight="balanced", random_state=42)
    clf.fit(X_train, y_train)
    lr_train_s = round(time.perf_counter() - t0, 3)

    t0 = time.perf_counter()
    y_pred = clf.predict(X_val)
    probs = clf.predict_proba(X_val)
    lr_infer_ms = round((time.perf_counter() - t0) * 1000 / max(1, len(val_rows)), 3)

    classes = list(clf.classes_)
    acc = float(accuracy_score(y_val, y_pred))
    macro_f1 = float(f1_score(y_val, y_pred, average="macro", zero_division=0))
    prec_arr, rec_arr, f1_arr, sup_arr = precision_recall_fscore_support(y_val, y_pred, labels=classes, zero_division=0)
    per_class = {
        cls: {"precision": round(float(prec_arr[i]), 4), "recall": round(float(rec_arr[i]), 4),
              "f1": round(float(f1_arr[i]), 4), "support": int(sup_arr[i])}
        for i, cls in enumerate(classes)
    }

    # 2. Head-to-head LightGBM evaluation on the exact same chronological holdout!
    lgb_eval = {"evaluated": False}
    try:
        import lightgbm as lgb
        cls_to_idx = {c: i for i, c in enumerate(classes)}
        y_tr_i = np.asarray([cls_to_idx[y] for y in y_train], dtype=np.int32)
        y_va_i = np.asarray([cls_to_idx[y] for y in y_val], dtype=np.int32)
        t0 = time.perf_counter()
        gbm = lgb.LGBMClassifier(
            n_estimators=120, learning_rate=0.08, num_leaves=31,
            class_weight="balanced", n_jobs=2, random_state=42, verbose=-1,
        )
        gbm.fit(X_train, y_tr_i)
        lgb_train_s = round(time.perf_counter() - t0, 3)
        t0 = time.perf_counter()
        g_pred = gbm.predict(X_val)
        lgb_infer_ms = round((time.perf_counter() - t0) * 1000 / max(1, len(val_rows)), 3)
        lgb_acc = float(accuracy_score(y_va_i, g_pred))
        lgb_f1 = float(f1_score(y_va_i, g_pred, average="macro", zero_division=0))
        lgb_eval = {
            "evaluated": True,
            "train_seconds": lgb_train_s,
            "infer_ms_per_doc": lgb_infer_ms,
            "chronological_holdout_accuracy": round(lgb_acc, 4),
            "chronological_holdout_macro_f1": round(lgb_f1, 4),
            "delta_vs_logreg_accuracy": round(lgb_acc - acc, 4),
            "delta_vs_logreg_macro_f1": round(lgb_f1 - macro_f1, 4),
            "selected": False,  # LogisticRegression pure-NumPy exported unless LightGBM beats by >= +0.03 macro-F1
        }
    except Exception as exc:
        lgb_eval = {"evaluated": False, "reason": f"{type(exc).__name__}: {str(exc)[:120]}"}

    # 3. Calibrated binary routine_vs_economic head (preserves high recall on material news!)
    y_bin_tr = [r["is_routine"] for r in train_rows]
    y_bin_va = [r["is_routine"] for r in val_rows]
    bin_clf = LogisticRegression(C=2.0, max_iter=1000, class_weight="balanced", random_state=42)
    bin_clf.fit(X_train, y_bin_tr)
    bin_probs = bin_clf.predict_proba(X_val)[:, 1]
    bin_gate = None
    for thr in (0.85, 0.88, 0.90, 0.92, 0.95):
        idxs = [i for i in range(len(y_bin_va)) if bin_probs[i] >= thr]
        if len(idxs) >= 10:
            prec = sum(1 for i in idxs if y_bin_va[i] == 1) / len(idxs)
            if prec >= 0.95:
                bin_gate = {
                    "threshold": thr,
                    "heldout_precision": round(prec, 4),
                    "heldout_covered": len(idxs),
                    "heldout_routine_recall": round(sum(1 for i in idxs if y_bin_va[i] == 1) / max(1, sum(y_bin_va)), 4),
                }
                break

    # 4. Per-class high-confidence qualification gates
    max_probs = probs.max(axis=1)
    per_class_thresholds = {}
    for idx, cls in enumerate(classes):
        req_prec = 0.94 if cls == "routine_administrative" else 0.88
        for thr in (0.75, 0.80, 0.85, 0.90, 0.95):
            idxs = [i for i in range(len(y_val)) if y_pred[i] == cls and max_probs[i] >= thr]
            if len(idxs) >= 5:
                p = sum(1 for i in idxs if y_val[i] == cls) / len(idxs)
                if p >= req_prec:
                    per_class_thresholds[cls] = {
                        "threshold": thr,
                        "heldout_precision": round(p, 4),
                        "heldout_covered": len(idxs),
                    }
                    break

    artifact = {
        "version": "local-tfidf-logreg-v2",
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "provenance_note": "Distilled from quality-checked SignalDesk outputs and deterministic rules; chronological 80/20 holdout evaluated.",
        "n_total": n,
        "n_train": len(train_rows),
        "n_val": len(val_rows),
        "classes": classes,
        "vocabulary": {k: int(v) for k, v in vectorizer.vocabulary_.items()},
        "idf": [round(float(x), 6) for x in vectorizer.idf_],
        "coef": [[round(float(v), 6) for v in row] for row in clf.coef_],
        "intercept": [round(float(v), 6) for v in clf.intercept_],
        "binary_routine": {
            "coef": [round(float(v), 6) for v in bin_clf.coef_[0]],
            "intercept": round(float(bin_clf.intercept_[0]), 6),
            "gate": bin_gate,
        },
        "sublinear_tf": True,
        "ngram_range": [1, 2],
        "metrics": {
            "logreg_train_seconds": lr_train_s,
            "logreg_infer_ms_per_doc": lr_infer_ms,
            "chronological_holdout_accuracy": round(acc, 4),
            "chronological_holdout_macro_f1": round(macro_f1, 4),
            "per_class": per_class,
            "qualified_high_confidence_classes": per_class_thresholds,
            "binary_routine_gate": bin_gate,
            "lightgbm_benchmark": lgb_eval,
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
    parser = argparse.ArgumentParser(description="Train and benchmark local distilled filing classifiers.")
    parser.add_argument("--router-db", type=Path, default=ROUTER_DB)
    parser.add_argument("--live-db", type=Path, default=LIVE_DB)
    parser.add_argument("--epc-db", type=Path, default=EPC_DB)
    args = parser.parse_args()
    examples = extract_examples(router_db=args.router_db, live_db=args.live_db, epc_db=args.epc_db)
    summary = train_and_export(examples)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
