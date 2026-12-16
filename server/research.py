"""Evidence-first historical features and provisional daily market measurements.

Public availability and collection time are deliberately different fields.
Nothing here inserts operational events, outcomes or live-training labels.
"""
import io
import json
import math
import re
from collections import Counter
from datetime import date, datetime, time, timedelta
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

from pypdf import PdfReader

from . import research_store as store

IST = ZoneInfo("Asia/Kolkata")
MONTHS = {name.lower(): i for i, name in enumerate(["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"], 1)}
DATE_PATTERN = r"\b(" + "|".join(MONTHS) + r")\s+(\d{1,2})(?:st|nd|rd|th)?\s*,?\s+(20\d{2})\b"
FEATURE_NAMES = ["log_materiality", "log_order_cr", "net_debt_revenue", "annual_ebitda_margin", "backlog_revenue", "rally_20d", "materiality_x_debt", "materiality_x_rally", "debt_x_rally", "materiality_x_debt_x_rally", "liquidity_log_turnover", "cancellation"]


class TextParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.skip = [], 0
        self.tables, self.table, self.row, self.cell = [], None, None, None
        self.table_scopes, self.table_scope = [], ""

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.skip += 1
        if tag == "table":
            self.table = []
            self.table_scope = " ".join(self.parts[-30:])
        elif tag == "tr":
            self.row = []
        elif tag in {"th", "td"}:
            self.cell = []

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.skip = max(0, self.skip - 1)
        if tag in {"th", "td"} and self.cell is not None:
            if self.row is not None:
                self.row.append(" ".join(" ".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            if self.table is not None:
                self.table.append(self.row)
            self.row = None
        elif tag == "table" and self.table is not None:
            self.tables.append(self.table)
            self.table_scopes.append(self.table_scope)
            self.table = None

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)
            if self.cell is not None:
                self.cell.append(data)


def text(content, content_type):
    if content_type == "application/pdf":
        reader = PdfReader(io.BytesIO(content))
        pages = [page.extract_text() or "" for page in reader.pages]
        return "\n\f\n".join(pages), pages
    parser = TextParser()
    parser.feed(content.decode("utf-8"))
    return " ".join(" ".join(parser.parts).split()), []


def dated(value):
    result = []
    for month, day, year in re.findall(DATE_PATTERN, value, re.I):
        try:
            result.append(date(int(year), MONTHS[month.lower()], int(day)))
        except ValueError:
            continue
    return result


def day_start(day):
    return datetime.combine(date.fromisoformat(str(day)), time(), IST)


def day_end(day):
    return day_start(day) + timedelta(days=1) - timedelta(microseconds=1)


def amount_matches(value):
    return [float(v.replace(",", "")) for v in re.findall(r"(?:Rs\.?|INR|\u20b9)\s*([\d,]+(?:\.\d+)?)\s*(?:crores?|cr)\b", value, re.I)]


def extract_event(source, collected_at):
    meta = source["metadata"]
    record = meta["archive_record"]
    body, pages = text(source["content"], source["content_type"])
    flat = " ".join(body.split())
    amounts = amount_matches(record["title"])
    flags = ["publication_time_not_exchange_verified", "financial_review_not_independent", "adjustments_unverified", "calendar_not_independently_verified", "canonical_identity_not_independently_verified"]
    if len(amounts) != 1:
        flags.append("ambiguous_archive_amount")
    amount = amounts[0] if len(amounts) == 1 else None
    # The subject amount must occur in PDF order/press-release context as well.
    subject = re.search(r"(?:Sub\s*:|Press Release|wins New|secured new).{0,2500}", flat, re.I)
    pdf_amounts = amount_matches(subject[0] if subject else flat[:2500])
    if amount is None or amount not in pdf_amounts:
        flags.append("pdf_amount_mismatch")
    dates = dated(flat[:2000])
    pdf_day = dates[0].isoformat() if dates else None
    if not pdf_day:
        flags.append("pdf_date_missing")
    archive_day = record["publishDate"]
    if pdf_day and archive_day != pdf_day:
        flags.append("archive_pdf_date_disagreement")
    if not re.search(r"KEC\s+INTERNATIONAL", flat, re.I):
        flags.append("issuer_not_found_in_pdf")
    if not re.search(r"secured|received|new orders|wins", flat, re.I):
        flags.append("contract_status_ambiguous")
    if sum(len(p.strip()) > 50 for p in pages) != len(pages):
        flags.append("ocr_or_page_review_required")
    # Do not silently substitute a CMS timestamp or filename for dissemination.
    earliest_day = min(archive_day, pdf_day or archive_day)
    latest_day = max(archive_day, pdf_day or archive_day)
    return {"id": source["id"], "company": meta["company"], "symbol": meta["symbol"], "industry": "infrastructure_EPC", "kind": "win", "contract_status": "confirmed_candidate", "order_value_cr": amount,
            "title": record["title"], "source_id": source["id"], "source_sha256": source["sha256"], "source_url": source["url"], "archive_record_id": record["stockExchangeId"],
            "archive_date": archive_day, "pdf_date": pdf_day, "cms_created_at": record.get("created_at"), "cms_updated_at": record.get("updated_at"),
            "public_at": day_end(latest_day).isoformat(), "public_lower": day_start(earliest_day).isoformat(), "publication_precision": "issuer_asserted_date_range", "reconstructed_at": collected_at,
            "canonical_key": store.fingerprint([meta["company"], pdf_day or archive_day, amount, "win"]), "page_count": len(pages), "flags": sorted(set(flags)), "confidence": None,
            "evidence": {"pdf_subject_amounts_cr": pdf_amounts, "date_candidates": [d.isoformat() for d in dates], "text_sha256": store.fingerprint(body.encode())}}


def extract_financials(source, collected_at):
    body, _ = text(source["content"], source["content_type"])
    matches = list(re.finditer(r"Mumbai\s*,?\s*:?\s*(" + DATE_PATTERN + r")", body, re.I))
    if not matches:
        raise ValueError("Dated financial release not found")
    publication_day = dated(matches[0][0])[0]
    section = re.split(r"Standalone Financial Performance", body, flags=re.I)[0]
    section = re.split(r"Consolidated Financial Performance\s*:?,?", section, flags=re.I)[-1]
    annual = bool(re.search(r"full year|year ended 31 march", body[:body.find("Mumbai") + 100], re.I))
    # Scope annual numbers to the consolidated column. Previous-year comparative
    # figures in this newer release never become the original older-year version.
    parser = TextParser()
    parser.feed(source["content"].decode("utf-8"))
    annual_column = ""
    if annual:
        for table, scope in zip(parser.tables, parser.table_scopes):
            scope = " ".join(scope.lower().split())
            consolidated = scope.rfind("consolidated financial performance")
            standalone = scope.rfind("standalone financial performance")
            if consolidated > standalone and table and len(table[0]) == 2 and re.search(r"Q4\s*FY", table[0][0], re.I) and re.match(r"FY\s*\d", table[0][1], re.I):
                annual_column = " ".join(row[1] for row in table if len(row)==2)
                break  # First such table is explicitly consolidated, before standalone.
    revenue = list(re.finditer(r"Revenue\s*:\s*(?:Rs\.?|INR)\s*([\d,]+(?:\.\d+)?)\s*crore", annual_column, re.I))
    margins = list(re.finditer(r"EBITDA\s+Margin(?:\s*\([^)]*\))?\s*:?\s*([\d.]+)\s*%", annual_column, re.I))
    debt = re.search(r"Net Debt\s+(?:including\s+Acceptances\s+)?stands? at\s*(?:Rs\.?|INR)\s*([\d,]+(?:\.\d+)?)\s*(?:crores?|cr)\b", body, re.I)
    backlog = re.search(r"Order Book(?: as on\s+.{0,45}?)?\s+of\s*(?:Rs\.?|INR)\s*([\d,]+(?:\.\d+)?)\s*crore", body, re.I)
    # Source release dates are conservative assertions, not independently captured
    # historical receipts. Both fields are kept and strict evaluation stays gated.
    period_match = re.search(r"ended\s+(\d{1,2})\s+(" + "|".join(MONTHS) + r")\s+(20\d{2})", body, re.I)
    if not period_match:
        raise ValueError("Financial reporting period not found")
    period = date(int(period_match[3]), MONTHS[period_match[2].lower()], int(period_match[1]))
    if period >= publication_day:
        raise ValueError("Financial period must precede release date")
    extracted = []
    candidates = []
    if annual and revenue:
        candidates.append(("annual_revenue_cr", revenue[-1], "INR_crore"))
    if annual and margins:
        candidates.append(("annual_ebitda_margin_pct", margins[-1], "percent"))
    if debt:
        candidates.append(("net_debt_including_acceptances_cr", debt, "INR_crore"))
    if backlog:
        candidates.append(("order_book_excluding_L1_cr", backlog, "INR_crore"))
    for metric, match, unit in candidates:
        value = float(match[1].replace(",", ""))
        if not math.isfinite(value) or value < 0:
            raise ValueError("Invalid financial value")
        fact = {"company": source["metadata"]["company"], "metric": metric, "value": value, "unit": unit, "basis": "consolidated", "period_end": period.isoformat(),
                "public_at": day_end(publication_day).isoformat(), "collected_at": collected_at, "source_id": source["id"], "source_sha256": source["sha256"], "source_url": source["url"],
                "evidence": match[0], "verification": "source_template_extracted_not_independently_reviewed", "historical_posting_verified": False}
        fact["id"] = store.fingerprint(fact)
        extracted.append(fact)
    return extracted


def point_in_time_facts(facts, event):
    cutoff = datetime.fromisoformat(event["public_lower"])
    eligible = [f for f in facts if f["company"] == event["company"] and f["basis"] == "consolidated" and datetime.fromisoformat(f["public_at"]) < cutoff and date.fromisoformat(f["period_end"]) < cutoff.date()]
    result = {}
    for fact in sorted(eligible, key=lambda f: (f["period_end"], f["public_at"], f["id"])):
        # Latest period first, then latest original release version known at cutoff.
        result[fact["metric"]] = fact
    return result


def pre_context(event, stock, market_days, lookback=20):
    cutoff = datetime.fromisoformat(event["public_lower"]).date().isoformat()
    days = [d for d in market_days if d < cutoff][-lookback - 1:]
    if len(days) != lookback + 1 or any(d not in stock for d in days):
        return {"status": "missing_pre_event_sessions", "rally_20d_pct": None, "median_turnover_proxy_inr": None, "last_price_day": None}
    bars = [stock[d]["bar"] for d in days]
    if any(b["volume"] <= 0 for b in bars):
        return {"status": "zero_volume_pre_event", "rally_20d_pct": None, "median_turnover_proxy_inr": None, "last_price_day": days[-1]}
    turnover = sorted(b["close"] * b["volume"] for b in bars[1:])
    median = (turnover[(lookback - 1) // 2] + turnover[lookback // 2]) / 2
    return {"status": "provisional_cached_prices", "rally_20d_pct": (bars[-1]["close"] / bars[0]["close"] - 1) * 100,
            "median_turnover_proxy_inr": median, "last_price_day": days[-1], "first_price_day": days[0]}


def reactions(event, series, protocol):
    market, sector, symbol = protocol["market"], protocol["sector"], event["symbol"]
    # A day present in any leg must be accounted for in every leg. Taking an
    # intersection would silently drop missing benchmark/stock sessions.
    market_days = sorted(set(series.get(market, {})) | set(series.get(sector, {})) | set(series.get(symbol, {})))
    public = datetime.fromisoformat(event["public_at"]) + timedelta(minutes=1)
    entries = [d for d in market_days if datetime.combine(date.fromisoformat(d), time(9, 15), IST) > public]
    results = {}
    if not entries:
        return {h: {"status": "pending", "reason": "entry_not_cached"} for h in protocol["horizons_sessions_after_entry"]}
    entry = entries[0]
    start_index = market_days.index(entry)
    for horizon, offset in protocol["horizons_sessions_after_entry"].items():
        end_index = start_index + offset
        if end_index >= len(market_days):
            results[horizon] = {"status": "pending", "reason": "exit_not_cached"}; continue
        end = market_days[end_index]
        days = market_days[start_index:end_index + 1]
        missing = [(role, day) for role in (symbol, market, sector) for day in days if day not in series.get(role, {})]
        if missing:
            results[horizon] = {"status": "pending", "reason": "missing_aligned_daily_bars", "missing": missing}; continue
        if any(series[symbol][d]["bar"]["volume"] <= 0 for d in days):
            results[horizon] = {"status": "pending", "reason": "zero_volume_stock_bar"}; continue
        prices = {role: {"symbol": role, "entry_open": series[role][entry]["bar"]["open"], "exit_close": series[role][end]["bar"]["close"],
                         "bars": len(days), "adjustment": "unknown"} for role in (symbol, market, sector)}
        returns = {role: (p["exit_close"] / p["entry_open"] - 1) * 100 for role, p in prices.items()}
        excess = returns[symbol] - (returns[market] + returns[sector]) / 2
        results[horizon] = {"status": "provisional_unadjusted", "entry_day": entry, "exit_day": end, "entry_at": datetime.combine(date.fromisoformat(entry), time(9, 15), IST).isoformat(),
                            "outcome_public_after": datetime.combine(date.fromisoformat(end), time(15, 30), IST).isoformat(), "prices": prices, "returns_pct": returns, "stock_return_pct": returns[symbol],
                            "excess_return_pct": excess, "label": int((1 if event["kind"] == "win" else -1) * excess > 0), "label_is_verified": False,
                            "assumed_long_net_returns_pct": {str(bps): returns[symbol] - bps / 100 for bps in protocol["cost_bps_scenarios"]}}
    return results


def engineered_features(event, facts, context):
    def value(name):
        return facts.get(name, {}).get("value")
    revenue, debt, margin, backlog = (value(name) for name in ("annual_revenue_cr", "net_debt_including_acceptances_cr", "annual_ebitda_margin_pct", "order_book_excluding_L1_cr"))
    amount, rally = event["order_value_cr"], context["rally_20d_pct"]
    materiality = amount / revenue if amount is not None and revenue else None
    d = debt / revenue if debt is not None and revenue else None
    r = rally / 100 if rally is not None else None
    turnover = context["median_turnover_proxy_inr"]
    values = [math.log1p(materiality) if materiality is not None else None, math.log1p(amount) if amount is not None else None, d, margin / 100 if margin is not None else None,
              backlog / revenue if backlog is not None and revenue else None, r,
              materiality * d if materiality is not None and d is not None else None,
              materiality * r if materiality is not None and r is not None else None,
              d * r if d is not None and r is not None else None,
              materiality * d * r if all(v is not None for v in (materiality, d, r)) else None,
              math.log1p(turnover) if turnover is not None else None, int(event["kind"] == "cancellation")]
    return {"materiality_pct": materiality * 100 if materiality is not None else None, "net_debt_to_annual_revenue": d, "annual_ebitda_margin_pct": margin,
            "backlog_to_annual_revenue": backlog / revenue if backlog is not None and revenue else None, "rally_20d_pct": rally,
            "names": FEATURE_NAMES, "values": values, "missing": [name for name, v in zip(FEATURE_NAMES, values) if v is None], "priced_in": None}


def build(path, manifest_path, protocol_path):
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    protocol = json.loads(Path(protocol_path).read_text(encoding="utf-8"))
    selected = set(manifest["sources"] + manifest.get("market_reference_sources", []) + [manifest["archive_id"], manifest["market_source_id"]])
    all_sources = store.sources(path)
    market_source = next((s for s in all_sources if s["id"] == manifest["market_source_id"]), None)
    if market_source:
        selected.update(market_source["metadata"].get("raw_sources", []))
    sources = [s for s in all_sources if s["id"] in selected]
    if len(sources) != len(selected):
        raise ValueError("Locked manifest source missing")
    if any(store.fingerprint(s["content"]) != s["sha256"] for s in sources):
        raise ValueError("Retained source content failed SHA-256 integrity check")
    with store.connect(path, readonly=True) as db:
        receipts = {s["id"]: db.execute("SELECT MIN(collected_at) FROM research_receipts WHERE sha256=?", (s["sha256"],)).fetchone()[0] for s in sources}
        rows = db.execute("SELECT symbol,day,payload FROM research_prices WHERE batch=? ORDER BY day,symbol", (manifest["market_batch"],)).fetchall()
    ordered_prices = sorted([json.loads(r["payload"]) for r in rows],key=lambda r:(r["symbol"],r["bar"]["timestamp"]))
    frozen_prices = sorted(json.loads(market_source["content"]),key=lambda r:(r["symbol"],r["bar"]["timestamp"]))
    if store.fingerprint(ordered_prices) != store.fingerprint(frozen_prices):
        raise ValueError("Normalized price table differs from the frozen market batch")
    series = {}
    for row in rows:
        series.setdefault(row["symbol"], {})[row["day"]] = json.loads(row["payload"])
    facts, events, errors = [], [], []
    for source in sources:
        try:
            if source["kind"] == "financial":
                facts.extend(extract_financials(source, receipts[source["id"]]))
            elif source["kind"] == "filing":
                events.append(extract_event(source, receipts[source["id"]]))
        except Exception as error:
            errors.append({"source": source["id"], "type": type(error).__name__, "reason": str(error)})
    store.save_rows(path, "research_facts", facts)
    store.save_rows(path, "research_events", events)
    snapshots, canonicals = [], set()
    for event in sorted(events, key=lambda e: (e["public_at"], e["id"])):
        flags = list(event["flags"])
        if event["canonical_key"] in canonicals:
            flags.append("duplicate_canonical_event")
        canonicals.add(event["canonical_key"])
        selected_facts = point_in_time_facts(facts, event)
        context_days = sorted(set(series.get(protocol["market"], {})) | set(series.get(protocol["sector"], {})) | set(series.get(event["symbol"], {})))
        context = pre_context(event, series.get(event["symbol"], {}), context_days, protocol["pre_rally_sessions"])
        features = engineered_features(event, selected_facts, context)
        if any(f in flags for f in ("pdf_amount_mismatch", "issuer_not_found_in_pdf", "pdf_date_missing", "contract_status_ambiguous", "ocr_or_page_review_required")):
            measured = {h: {"status": "pending", "reason": "filing_identity_or_extraction_requires_review"} for h in protocol["horizons_sessions_after_entry"]}
        else:
            measured = reactions(event, series, protocol)
        for name in ("annual_revenue_cr", "net_debt_including_acceptances_cr", "annual_ebitda_margin_pct", "order_book_excluding_L1_cr"):
            if name not in selected_facts:
                flags.append("missing_" + name)
                continue
            age = (datetime.fromisoformat(event["public_lower"]).date() - date.fromisoformat(selected_facts[name]["period_end"])).days
            maximum = protocol["annual_revenue_max_age_days"] if name.startswith("annual_") else protocol["context_max_age_days"]
            if age > maximum:
                flags.append("stale_" + name)
        if context["rally_20d_pct"] is None:
            flags.append(context["status"])
        liquidity = context["median_turnover_proxy_inr"]
        participation = protocol["liquidity_notional_inr"] / liquidity if liquidity else None
        if participation is None or participation > protocol["maximum_turnover_participation"]:
            flags.append("liquidity_gate_failed_or_unknown")
        flags = sorted(set(flags))
        snapshots.append({"id": event["id"], "event": event, "facts": selected_facts, "pre_context": context, "features": features, "outcomes": measured, "flags": flags,
                          "liquidity": {"notional_inr": protocol["liquidity_notional_inr"], "participation_proxy": participation, "proxy_is_close_times_volume_not_actual_turnover": True},
                          "eligible_for_training": not flags and measured.get("1D", {}).get("label_is_verified", False), "probability": None, "delivery": "abstain_paper_only"})
    code_files = [Path(__file__), Path(store.__file__), Path(__file__).resolve().parents[1] / "tools/historical_backfill.py"]
    code_hashes = {p.name: store.fingerprint(p.read_bytes()) for p in code_files}
    identity = {"manifest": store.fingerprint(manifest), "protocol": store.fingerprint(protocol), "implementation": store.fingerprint(code_hashes), "snapshots": store.fingerprint(sorted(snapshots,key=lambda r:r['id']))}
    build_id = store.fingerprint(identity)
    result = {"build_id": build_id, **identity, "events": len(events), "facts": len(facts), "source_errors": errors,
              "implementation_hashes": code_hashes, "source_versions": {s["id"]: s["sha256"] for s in sources}, "market_cross_checks": manifest.get("market_cross_checks", []),
              "eligible_events": sum(s["eligible_for_training"] for s in snapshots), "exclusions": dict(Counter(flag for s in snapshots for flag in s["flags"]))}
    with store.connect(path) as db:
        db.execute("INSERT OR IGNORE INTO research_builds VALUES(?,?,?,?,?)", (build_id, identity["manifest"], identity["protocol"], store.stamp(), store.encode(result)))
        for snapshot in snapshots:
            db.execute("INSERT OR IGNORE INTO research_snapshots VALUES(?,?,?)", (build_id, snapshot["id"], store.encode(snapshot)))
    return result


def snapshots(path, build_id=None):
    with store.connect(path, readonly=True) as db:
        if build_id is None:
            row = db.execute("SELECT id FROM research_builds ORDER BY built_at DESC,id DESC LIMIT 1").fetchone()
            if not row:
                return []
            build_id = row[0]
        return [json.loads(r[0]) for r in db.execute("SELECT payload FROM research_snapshots WHERE build_id=? ORDER BY id", (build_id,))]


def similar(rows, subject, *, limit=5, verified_only=True):
    """Historical memory with a strict historical outcome-availability cutoff.

    It supports cross-company candidates; this pilot does not provide that coverage.
    Provisional comparisons require an explicit caller choice and stay descriptive.
    """
    cutoff = datetime.fromisoformat(subject["event"]["public_lower"])
    x = subject["features"]["values"]
    candidates = []
    for row in rows:
        outcome = row["outcomes"].get("1D", {})
        if row["event"]["canonical_key"] == subject["event"]["canonical_key"] or (verified_only and not row["eligible_for_training"]):
            continue
        if row["event"]["industry"] != subject["event"]["industry"] or row["event"]["kind"] != subject["event"]["kind"]:
            continue
        if not outcome.get("outcome_public_after") or datetime.fromisoformat(outcome["outcome_public_after"]) >= cutoff:
            continue
        if datetime.fromisoformat(row["event"]["public_at"]) >= cutoff:
            continue
        common = [(a, b) for a, b in zip(x, row["features"]["values"]) if a is not None and b is not None]
        if len(common) < 6:
            continue
        # Deterministic dimensionless distance, not a learned probability or semantic embedding.
        distance = math.sqrt(sum(((a-b)/(1+abs(a)+abs(b)))**2 for a,b in common)/len(common))
        candidates.append({"id": row["id"], "company": row["event"]["company"], "distance": distance, "outcome_available_after": outcome["outcome_public_after"], "excess_return_pct": outcome["excess_return_pct"], "directional_label": outcome["label"], "verified": row["eligible_for_training"]})
    return sorted(candidates, key=lambda r: (r["distance"], r["id"]))[:limit]
