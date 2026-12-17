"""Non-blocking Signal Correlation Layer between SignalDesk (Fundamental) and DriftWatch 2.0 (Technical).

Design guarantees:
1. SignalDesk and DriftWatch 2.0 operate as completely independent intelligence engines.
2. Neither engine waits for, blocks, delays, or invalidates the other's alerts.
3. Maintains separate scores (NEVER arbitrarily summed into a profit probability):
     - fundamental_significance (0.0 - 1.0 or None)
     - fundamental_evidence_quality (0.0 - 1.0 or None)
     - technical_signal_strength (0.0 - 1.0 or None)
     - combined_agreement: fundamental_only | technical_only | agree_bullish | agree_bearish | conflict | none
4. Persists independent & combined signals BEFORE subsequent market outcomes occur so the learner
   can evaluate 4 distinct cohorts: fundamental_alone, technical_alone, both_agree, both_disagree.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import research_store as store

ROOT = Path(__file__).resolve().parents[1]
CORR_DB = ROOT / "runtime" / "signal-correlation.sqlite3"
LIVE_DB = ROOT / "runtime" / "live-paper.sqlite3"
DW_LATEST = ROOT / "2.0" / "runtime" / "volume-surge" / "latest.json"
DW_COMM_TECH = ROOT / "2.0" / "runtime" / "commodities-tech" / "latest.json"

FUNDAMENTAL_VALID_HOURS = 72.0
TECHNICAL_VALID_HOURS = 48.0


def initialize(path: Path = CORR_DB) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with store.connect(path) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS correlated_signals (
                signal_id TEXT PRIMARY KEY,
                company_key TEXT NOT NULL,
                ticker TEXT NOT NULL,
                company_name TEXT,
                signal_at TEXT NOT NULL,
                cohort TEXT NOT NULL,
                combined_agreement TEXT NOT NULL,
                alert_classification TEXT NOT NULL,
                fundamental_significance REAL,
                fundamental_evidence_quality REAL,
                technical_signal_strength REAL,
                fundamental_direction TEXT,
                technical_direction TEXT,
                entry_close REAL,
                valid_until TEXT,
                payload TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_corr_company ON correlated_signals(company_key, signal_at);
            CREATE INDEX IF NOT EXISTS idx_corr_cohort ON correlated_signals(cohort, signal_at);
            CREATE TABLE IF NOT EXISTS correlation_state (
                key TEXT PRIMARY KEY,
                payload TEXT NOT NULL
            );
        """)


def _norm_fundamental_direction(raw_dir: str | None, event_type: str | None) -> str:
    d = (raw_dir or "").lower()
    et = (event_type or "").lower()
    if "positive" in d or et in ("order_win", "acquisition_disclosure", "group_acquisition_update"):
        return "bullish"
    if "negative" in d or et in ("order_cancellation", "insolvency_or_debt_event", "monetary_penalty", "operational_restriction"):
        return "bearish"
    return "undetermined"


def _score_fundamental(event: dict, analysis: dict | None = None) -> tuple[float | None, float | None, str]:
    """Compute separate fundamental_significance (0-1) and fundamental_evidence_quality (0-1) from SignalDesk records."""
    imp = event.get("importance") or {}
    fact = event.get("fast_fact") or {}
    decision = imp.get("decision")
    ev_type = imp.get("event_type") or ""
    ratio = imp.get("order_revenue_ratio_pct")

    if decision not in ("deliver", "investigate") and not analysis:
        return None, None, "undetermined"

    hyps = ((analysis or {}).get("reasoning") or {}).get("hypotheses") or []
    review_status = (analysis or {}).get("financial_review_status")
    mat = ((analysis or {}).get("reasoning") or {}).get("financial_materiality") or ""

    # Fundamental significance (strictly from sourced facts / materiality, never fabricated)
    sig = None
    if decision == "deliver" and imp.get("local_factual_complete"):
        if ratio is not None:
            sig = min(0.95, 0.65 + min(0.30, float(ratio) / 100.0))
        else:
            sig = 0.80
    elif decision == "deliver":
        sig = 0.82
    elif hyps and review_status not in ("flagged", "failed"):
        base = 0.78 if mat == "high" else (0.62 if mat == "moderate" else 0.45)
        if ratio is not None and float(ratio) >= 10.0:
            base = max(base, 0.78)
        sig = base
    elif fact.get("order_value_cr") and ratio is not None and float(ratio) >= 5.0:
        sig = min(0.85, 0.50 + float(ratio) / 100.0)
    else:
        return None, None, "undetermined"

    # Separate evidence quality score (official source + verified identity + revenue scope + critique status)
    eq = 0.35
    if event.get("source_authority") == "official_source" or event.get("provider") in ("nse", "bse"):
        eq += 0.25
    if (event.get("security_identity") or {}).get("status") == "official_security_directory":
        eq += 0.15
    if (imp.get("financial_context") or {}).get("annual_revenue_cr"):
        eq += 0.15
    if review_status == "passed":
        eq += 0.10
    elif review_status == "flagged":
        eq -= 0.20
    eq = round(max(0.10, min(1.0, eq)), 3)

    # Direction
    raw_dir = imp.get("direction") or (hyps[0].get("direction") if hyps else None)
    direction = _norm_fundamental_direction(raw_dir, ev_type)
    return round(sig, 3), eq, direction


def classify_correlation(
    *,
    fundamental_sig: float | None,
    fundamental_dir: str | None,
    technical_strength: float | None,
    technical_dir: str | None,
    fundamental_threshold: float = 0.55,
    technical_threshold: float = 0.55,
) -> tuple[str, str, str]:
    """Return (combined_agreement, alert_classification, learner_cohort).

    Never blocks either engine; never inflates directional confidence on conflict.
    """
    has_f = fundamental_sig is not None and fundamental_sig >= fundamental_threshold
    has_t = technical_strength is not None and technical_strength >= technical_threshold

    if has_f and not has_t:
        return "fundamental_only", "independent_fundamental_alert", "fundamental_alone"
    if has_t and not has_f:
        return "technical_only", "independent_technical_alert", "technical_alone"
    if not has_f and not has_t:
        return "none", "no_alert", "none"

    f_d = (fundamental_dir or "undetermined").lower()
    t_d = (technical_dir or "undetermined").lower()

    if f_d == "bullish" and t_d == "bullish":
        return "agree_bullish", "combined_high_priority_alert", "both_agree"
    if f_d == "bearish" and t_d == "bearish":
        return "agree_bearish", "combined_high_priority_alert", "both_agree"
    if (f_d == "bullish" and t_d == "bearish") or (f_d == "bearish" and t_d == "bullish"):
        return "conflict", "conflicting_signal_alert", "both_disagree"
    # Both active, one is coiling or undetermined -> enriched correlation without overstating agreement
    if t_d == "coiling" and f_d in ("bullish", "bearish"):
        return "agree_bullish" if f_d == "bullish" else "agree_bearish", "combined_high_priority_alert", "both_agree"
    return "fundamental_only" if (fundamental_sig or 0) >= (technical_strength or 0) else "technical_only", "enriched_context_alert", "both_agree"


def load_active_fundamentals(*, live_db: Path = LIVE_DB, valid_hours: float = FUNDAMENTAL_VALID_HOURS) -> dict[str, dict]:
    """Read active recent SignalDesk fundamental signals (read-only, non-blocking)."""
    if not live_db.exists():
        return {}
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=valid_hours)).isoformat()
    by_key: dict[str, dict] = {}
    with store.connect(live_db, readonly=True) as db:
        rows = db.execute("""
            SELECT id, published_at, acquired_at, status, payload
            FROM live_news
            WHERE COALESCE(published_at, acquired_at) >= ?
              AND status NOT IN ('filtered_administrative','filtered_technical_commentary','filtered_local_ml_routine','quarantined_publication')
            ORDER BY COALESCE(published_at, acquired_at) DESC
            LIMIT 300
        """, (cutoff,)).fetchall()
        ev_ids = [r["id"] for r in rows]
        jobs_by_ev: dict[str, dict] = {}
        if ev_ids:
            # Single fast pass over recent completed deep/resolution jobs (no N+1 subquery!)
            for j in db.execute(
                "SELECT event_id, stage, payload FROM live_jobs WHERE stage IN ('deep','resolution') AND state='completed' ORDER BY due DESC LIMIT 350"
            ).fetchall():
                eid = j["event_id"]
                if eid not in jobs_by_ev or j["stage"] == "resolution":
                    jobs_by_ev[eid] = j

    for r in rows:
        try:
            ev = json.loads(r["payload"])
            jrow = jobs_by_ev.get(r["id"])
            job = json.loads(jrow["payload"]) if jrow else None
            analysis = ((job or {}).get("assessment") or {}).get("analysis") if job else None
        except Exception:
            continue
        ident = ev.get("security_identity") or {}
        isin = ident.get("isin") or ident.get("company_key") or ""
        ticker = (ident.get("ticker") or "").upper()
        if not ticker and not isin:
            continue
        sig, eq, direction = _score_fundamental(ev, analysis)
        if sig is None:
            continue
        ck = isin or f"NSE:{ticker}"
        prev = by_key.get(ck)
        if prev is None or sig > prev["fundamental_significance"]:
            by_key[ck] = {
                "company_key": ck,
                "isin": isin,
                "ticker": ticker or ck,
                "company_name": ident.get("name") or ev.get("title") or ticker,
                "event_id": r["id"],
                "published_at": r["published_at"] or r["acquired_at"],
                "fundamental_significance": sig,
                "fundamental_evidence_quality": eq,
                "fundamental_direction": direction,
                "event_type": (ev.get("importance") or {}).get("event_type"),
                "headline": (ev.get("description") or ev.get("title") or "")[:180],
                "source_url": ev.get("url"),
                "decision": (ev.get("importance") or {}).get("decision"),
            }
    return by_key


def load_active_technicals(*, dw_latest: Path = DW_LATEST, window: str = "5") -> dict[str, dict]:
    """Read active DriftWatch 2.0 technical signals (read-only, non-blocking)."""
    if not dw_latest.exists():
        return {}
    try:
        scan = json.loads(dw_latest.read_text(encoding="utf-8"))
    except Exception:
        return {}
    items = ((scan.get("windows") or {}).get(str(window)) or {}).get("items") or []
    gen_at = scan.get("generated_at") or store.stamp()
    by_key: dict[str, dict] = {}
    for item in items:
        isin = (item.get("isin") or "").strip()
        ticker = (item.get("ticker") or "").strip().upper()
        if not ticker:
            continue
        ck = isin or f"NSE:{ticker}"
        by_key[ck] = {
            "company_key": ck,
            "isin": isin,
            "ticker": ticker,
            "company_name": item.get("name") or ticker,
            "market_cap_crore": item.get("market_cap_crore"),
            "cap_category": item.get("cap_category"),
            "technical_signal_strength": item.get("technical_signal_strength", round((item.get("surge_score") or 0) / 100.0, 3)),
            "technical_direction": item.get("direction") or "undetermined",
            "pattern": item.get("pattern"),
            "rvol_5d": item.get("rvol_5d"),
            "rvol_14d": item.get("rvol_14d"),
            "latest_rvol": item.get("latest_rvol"),
            "volume_acceleration": item.get("volume_acceleration"),
            "consecutive_high_vol_sessions": item.get("consecutive_high_vol_sessions"),
            "trend_consistency": item.get("trend_consistency"),
            "pv_divergence": item.get("pv_divergence"),
            "price_drift_pct": item.get("price_drift_pct"),
            "latest_close": item.get("latest_close"),
            "latest_date": item.get("latest_date"),
            "intraday_rvol": item.get("intraday_rvol"),
            "drift_v5": item.get("drift_v5"),
            "spark_rvol": item.get("spark_rvol"),
            "recent_avg_turnover_cr": item.get("recent_avg_turnover_cr"),
            "chart_symbol": item.get("chart_symbol") or f"NSE:{ticker}",
            "detected_at": gen_at,
        }
    # Merge fresh live intraday equity DriftWatch detections (if from today) without overwriting Bhavcopy history
    eq_live = dw_latest.parents[1] / "equities-tech" / "latest.json"
    if eq_live.exists():
        try:
            live_doc = json.loads(eq_live.read_text(encoding="utf-8"))
            scanned_at = live_doc.get("scanned_at") or ""
            if scanned_at[:10] == datetime.now(timezone.utc).date().isoformat():
                for item in live_doc.get("items") or []:
                    ticker = (item.get("ticker") or "").strip().upper()
                    if not ticker or not item.get("alert_worthy"):
                        continue
                    isin = (item.get("isin") or "").strip()
                    ck = isin or f"NSE:{ticker}"
                    td = item.get("technical_direction") or "neutral"
                    mapped_dir = "bullish" if td in ("breakout_up", "bullish_drift") else (
                        "bearish" if td in ("breakout_down", "bearish_drift") else "coiling"
                    )
                    existing = by_key.get(ck) or {}
                    by_key[ck] = {
                        **existing,
                        "company_key": ck,
                        "isin": isin or existing.get("isin", ""),
                        "ticker": ticker,
                        "company_name": item.get("name") or existing.get("company_name") or ticker,
                        "market_cap_crore": item.get("market_cap_crore") or existing.get("market_cap_crore"),
                        "cap_category": item.get("cap_category") or existing.get("cap_category"),
                        "technical_signal_strength": max(
                            float(item.get("technical_strength") or 0.0),
                            float(existing.get("technical_signal_strength") or 0.0),
                        ),
                        "technical_direction": mapped_dir,
                        "pattern": existing.get("pattern") or f"intraday_{td}",
                        "intraday_rvol": item.get("intraday_rvol"),
                        "latest_close": item.get("ltp") or existing.get("latest_close"),
                        "latest_date": scanned_at[:10],
                        "recent_avg_turnover_cr": item.get("today_turnover_cr") or existing.get("recent_avg_turnover_cr"),
                        "chart_symbol": f"NSE:{ticker}",
                        "detected_at": scanned_at,
                        "intraday_live": True,
                    }
        except Exception:
            pass
    return by_key


def sync_correlations(
    *,
    corr_db: Path = CORR_DB,
    live_db: Path = LIVE_DB,
    dw_latest: Path = DW_LATEST,
    window: str = "5",
) -> dict:
    """Correlate independent SignalDesk + DriftWatch 2.0 signals and freeze new records for learner outcome tracking."""
    initialize(corr_db)
    funds = load_active_fundamentals(live_db=live_db)
    techs = load_active_technicals(dw_latest=dw_latest, window=window)

    # Secondary ticker index so ISIN-matched and ticker-matched records ALWAYS correlate cleanly
    tech_by_ticker = {v["ticker"]: k for k, v in techs.items() if v.get("ticker")}
    fund_by_ticker = {v["ticker"]: k for k, v in funds.items() if v.get("ticker")}

    merged_keys: list[tuple[str, dict | None, dict | None]] = []
    consumed_tech: set[str] = set()
    for fk, fv in funds.items():
        tk = fk if fk in techs else tech_by_ticker.get(fv["ticker"])
        tv = techs.get(tk) if tk else None
        if tk:
            consumed_tech.add(tk)
        merged_keys.append((fk, fv, tv))
    for tk, tv in techs.items():
        if tk in consumed_tech:
            continue
        fk = fund_by_ticker.get(tv["ticker"])
        if fk:
            continue
        merged_keys.append((tk, None, tv))

    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()
    active_items = []
    cohort_counts = Counter()
    agreement_counts = Counter()
    inserted = 0

    with store.connect(corr_db) as db:
        for ck, fv, tv in merged_keys:
            f_sig = fv["fundamental_significance"] if fv else None
            f_eq = fv["fundamental_evidence_quality"] if fv else None
            f_dir = fv["fundamental_direction"] if fv else None
            t_str = tv["technical_signal_strength"] if tv else None
            t_dir = tv["technical_direction"] if tv else None

            agreement, alert_cls, cohort = classify_correlation(
                fundamental_sig=f_sig,
                fundamental_dir=f_dir,
                technical_strength=t_str,
                technical_dir=t_dir,
            )
            if cohort == "none":
                continue

            ticker = (fv or tv)["ticker"]
            cname = (fv or tv).get("company_name") or ticker
            entry_close = tv.get("latest_close") if tv else None
            sig_at = (fv or {}).get("published_at") or (tv or {}).get("detected_at") or now_iso
            valid_hours = min(FUNDAMENTAL_VALID_HOURS, TECHNICAL_VALID_HOURS) if (fv and tv) else (FUNDAMENTAL_VALID_HOURS if fv else TECHNICAL_VALID_HOURS)
            valid_until = (now_dt + timedelta(hours=valid_hours)).isoformat()

            # Stable daily signal_id per (company, cohort, source date/event) so learner ledger stays deduplicated & pre-outcome!
            key_basis = f"{ck}|{cohort}|{agreement}|{(fv or {}).get('event_id','')}|{(tv or {}).get('latest_date','')}"
            sig_id = hashlib.sha256(key_basis.encode("utf-8")).hexdigest()[:24]

            rec = {
                "signal_id": sig_id,
                "company_key": ck,
                "ticker": ticker,
                "company_name": cname,
                "signal_at": sig_at,
                "cohort": cohort,
                "combined_agreement": agreement,
                "alert_classification": alert_cls,
                "scores": {
                    "fundamental_significance": f_sig,
                    "fundamental_evidence_quality": f_eq,
                    "technical_signal_strength": t_str,
                    "combined_agreement": agreement,
                    "note": "Signal-strength measurements only; not a probability of profit.",
                },
                "fundamental": fv,
                "technical": tv,
                "entry_close": entry_close,
                "valid_until": valid_until,
            }
            active_items.append(rec)
            cohort_counts[cohort] += 1
            agreement_counts[agreement] += 1

            cur = db.execute(
                "INSERT OR IGNORE INTO correlated_signals VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    sig_id, ck, ticker, cname, sig_at, cohort, agreement, alert_cls,
                    f_sig, f_eq, t_str, f_dir, t_dir, entry_close, valid_until,
                    store.encode(rec),
                ),
            )
            inserted += cur.rowcount

        ledger_cohorts = dict(db.execute("SELECT cohort, COUNT(*) FROM correlated_signals GROUP BY cohort").fetchall())
        summary = {
            "synced_at": now_iso,
            "window": window,
            "active_fundamental_count": len(funds),
            "active_technical_count": len(techs),
            "active_cohort_counts": dict(cohort_counts),
            "active_agreement_counts": dict(agreement_counts),
            "ledger_total_signals": sum(ledger_cohorts.values()),
            "ledger_cohort_counts": ledger_cohorts,
            "new_signals_frozen": inserted,
        }
        db.execute("INSERT OR REPLACE INTO correlation_state VALUES('latest_summary', ?)", (store.encode(summary),))

    # Sort active items: both_agree / both_disagree first, then highest independent strength
    priority_rank = {"both_agree": 0, "both_disagree": 1, "fundamental_alone": 2, "technical_alone": 3}
    active_items.sort(
        key=lambda x: (
            priority_rank.get(x["cohort"], 9),
            -(max(x["scores"]["fundamental_significance"] or 0.0, x["scores"]["technical_signal_strength"] or 0.0)),
        )
    )
    return {**summary, "items": active_items[:120]}


def enrich_fundamental_alert(company_key: str | None, ticker: str | None, fundamental_direction: str | None, *, dw_latest: Path = DW_LATEST) -> dict | None:
    """Fast, optional, non-blocking DriftWatch context lookup for a SignalDesk alert (<5ms).

    Returns None immediately if DriftWatch has no fresh signal or is unavailable.
    NEVER blocks or invalidates a SignalDesk fundamental alert.
    """
    try:
        techs = load_active_technicals(dw_latest=dw_latest, window="5")
        if not techs:
            return None
        tv = techs.get(company_key or "")
        if tv is None and ticker:
            tu = ticker.upper()
            tv = next((v for v in techs.values() if v.get("ticker") == tu), None)
        if not tv or (tv.get("technical_signal_strength") or 0) < 0.55:
            return None
        agreement, alert_cls, cohort = classify_correlation(
            fundamental_sig=0.80,
            fundamental_dir=fundamental_direction,
            technical_strength=tv["technical_signal_strength"],
            technical_dir=tv["technical_direction"],
        )
        return {
            "ticker": tv["ticker"],
            "combined_agreement": agreement,
            "alert_classification": alert_cls,
            "cohort": cohort,
            "technical_signal_strength": tv["technical_signal_strength"],
            "rvol_5d": tv.get("rvol_5d"),
            "latest_rvol": tv.get("latest_rvol"),
            "pattern": tv.get("pattern"),
            "price_drift_pct": tv.get("price_drift_pct"),
            "conflict_warning": agreement == "conflict",
        }
    except Exception:
        return None


def sync_commodity_correlations(
    *,
    corr_db: Path = CORR_DB,
    comm_db: Path | None = None,
    tech_latest: Path = DW_COMM_TECH,
) -> dict:
    """Correlate independent Commodity Fundamental Outlook + DriftWatch 2.0 MCX Technical signals.

    Neither engine blocks or invalidates the other. Freezes every non-neutral signal
    into commodity_signal_ledger BEFORE subsequent MCX price outcomes occur.
    """
    from . import commodity, commodity_outlook
    initialize(corr_db)
    cdb = comm_db or commodity.DB
    with store.connect(corr_db) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS commodity_signal_ledger(
                id TEXT PRIMARY KEY,
                recorded_at TEXT NOT NULL,
                asset TEXT NOT NULL,
                contract_symbol TEXT,
                entry_price REAL,
                fundamental_direction TEXT,
                technical_direction TEXT,
                technical_strength REAL,
                relationship TEXT NOT NULL,
                cohort TEXT NOT NULL,
                outcome_status TEXT NOT NULL DEFAULT 'pending_outcome',
                payload TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS csl_asset ON commodity_signal_ledger(asset, recorded_at DESC);
        """)

    outlooks = commodity_outlook.history(cdb, limit=1) if cdb.exists() else {}
    tech_data = {}
    if tech_latest.exists():
        try:
            tech_data = json.loads(tech_latest.read_text(encoding="utf-8")).get("assets") or {}
        except Exception:
            tech_data = {}

    now_iso = store.stamp()
    day_bucket = now_iso[:10]
    items = {}
    cohort_counts = {"fundamental_only": 0, "technical_only": 0, "combined_agree": 0, "combined_conflict": 0, "none": 0}

    for asset in ("natural_gas", "crude_oil", "gold", "silver"):
        ol = (outlooks.get(asset) or [None])[0] or {}
        td = tech_data.get(asset) or {}
        f_dir = ol.get("direction") or "undetermined"
        t_dir = td.get("technical_direction") or "neutral"
        t_str = float(td.get("technical_strength") or 0.0)
        f_active = f_dir in ("potentially_positive", "potentially_negative")
        t_active = t_dir in ("bullish_drift", "bearish_drift", "breakout_up", "breakout_down") and t_str >= 0.45

        f_sign = 1 if f_dir == "potentially_positive" else (-1 if f_dir == "potentially_negative" else 0)
        t_sign = 1 if t_dir in ("bullish_drift", "breakout_up") else (-1 if t_dir in ("bearish_drift", "breakout_down") else 0)

        if f_active and t_active:
            if f_sign == t_sign:
                rel, cohort = "agreement", "combined_agree"
            else:
                rel, cohort = "conflict", "combined_conflict"
        elif f_active:
            rel, cohort = ("sequential_watch" if t_dir == "range_compression" else "fundamental_only"), "fundamental_only"
        elif t_active:
            rel, cohort = "technical_only", "technical_only"
        else:
            rel, cohort = "none", "none"

        cohort_counts[cohort] = cohort_counts.get(cohort, 0) + 1
        contract = td.get("contract") or {}
        mcx = ol.get("mcx_context") or {}
        entry_price = (td.get("open_interest") or {}).get("ltp") or mcx.get("last_price")
        sym = contract.get("symbol") or mcx.get("symbol")

        record = {
            "asset": asset,
            "contract_symbol": sym,
            "entry_price": entry_price,
            "fundamental_direction": f_dir,
            "technical_direction": t_dir,
            "technical_strength": round(t_str, 3),
            "signal_stage": td.get("stage") or ("confirmed_closed_candle" if t_active else "none"),
            "closed_bars_only": bool(td.get("closed_bars_only", True)),
            "relationship": rel,
            "cohort": cohort,
            "conflict_warning": rel == "conflict",
            "signals": td.get("signals") or [],
            "non_blocking_note": "Fundamental and technical commodity signals operate independently; no fabricated probability.",
        }
        items[asset] = record

        if cohort != "none":
            # Use 2h bucket for intraday technical/combined signals so distinct evening setups are all preserved in the outcome ledger
            bucket = f"{day_bucket}-b{datetime.now(timezone.utc).hour // 2}" if t_active else day_bucket
            lid = store.fingerprint(["comm_corr", asset, bucket, f_dir, t_dir, cohort])[:24]
            with store.connect(corr_db) as db:
                db.execute(
                    "INSERT OR IGNORE INTO commodity_signal_ledger VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (lid, now_iso, asset, sym, entry_price, f_dir, t_dir, round(t_str, 3), rel, cohort, "pending_outcome", store.encode(record)),
                )

    with store.connect(corr_db, readonly=True) as db:
        total = db.execute("SELECT COUNT(*) FROM commodity_signal_ledger").fetchone()[0]
        by_cohort = dict(db.execute("SELECT cohort, COUNT(*) FROM commodity_signal_ledger GROUP BY cohort").fetchall())

    return {
        "as_of": now_iso,
        "assets": items,
        "active_cohort_counts": cohort_counts,
        "ledger_total": total,
        "ledger_by_cohort": by_cohort,
    }


def record_provisional_commodity_signal(
    ew: dict,
    *,
    corr_db: Path = CORR_DB,
    comm_db: Path | None = None,
) -> dict:
    """Freeze a Stage 1 provisional commodity early warning into commodity_signal_ledger BEFORE outcomes occur.

    Ensures unsuccessful provisional crossings are recorded and evaluated identically to confirmed signals.
    """
    from . import commodity, commodity_outlook
    initialize(corr_db)
    with store.connect(corr_db) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS commodity_signal_ledger(
                id TEXT PRIMARY KEY,
                recorded_at TEXT NOT NULL,
                asset TEXT NOT NULL,
                contract_symbol TEXT,
                entry_price REAL,
                fundamental_direction TEXT,
                technical_direction TEXT,
                technical_strength REAL,
                relationship TEXT NOT NULL,
                cohort TEXT NOT NULL,
                outcome_status TEXT NOT NULL DEFAULT 'pending_outcome',
                payload TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS csl_asset ON commodity_signal_ledger(asset, recorded_at DESC);
        """)
    asset = ew["asset"]
    sym = ew.get("symbol")
    direction = ew.get("direction") or "provisional"
    entry_price = ew.get("live_ltp")
    cdb = comm_db or commodity.DB
    f_dir = "undetermined"
    try:
        if cdb.exists():
            ol = (commodity_outlook.history(cdb, limit=1).get(asset) or [None])[0] or {}
            f_dir = ol.get("direction") or "undetermined"
    except Exception:
        pass
    now_dt = datetime.now(timezone.utc)
    now_iso = ew.get("detected_at") or now_dt.isoformat()
    bucket_2h = f"{now_dt.date().isoformat()}-b{now_dt.hour // 2}"
    lid = store.fingerprint(["comm_provisional", asset, sym or "", direction, str(ew.get("crossed_level")), bucket_2h])[:24]
    rec = {
        **ew,
        "asset": asset,
        "contract_symbol": sym,
        "entry_price": entry_price,
        "fundamental_direction": f_dir,
        "technical_direction": direction,
        "signal_stage": "early_warning_provisional",
        "confirmed": False,
        "candle_closed": False,
        "cohort": "provisional_early_warning",
    }
    with store.connect(corr_db) as db:
        cur = db.execute(
            "INSERT OR IGNORE INTO commodity_signal_ledger VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (lid, now_iso, asset, sym, entry_price, f_dir, direction, 0.35, "provisional_early_warning",
             "provisional_early_warning", "pending_outcome", store.encode(rec)),
        )
    return {"id": lid, "inserted": bool(cur.rowcount), "fundamental_direction": f_dir, "bucket_2h": bucket_2h}
