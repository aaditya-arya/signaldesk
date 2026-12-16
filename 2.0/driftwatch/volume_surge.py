"""Hard-wired 5-day and 14-day abnormal volume-rise & accumulation scanner for DriftWatch 2.0.

Covers every NSE stock above the configured market-cap floor (> Rs 600 Cr up to TCS & Reliance)
using official NSE UDiFF daily Bhavcopy archives cached locally under 2.0/runtime/bhavcopy/.
Zero SmartAPI quota consumed; missing/holiday sessions are never fabricated.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import statistics
import time
import urllib.error
import urllib.request
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "runtime"
BHAV_DIR = RUNTIME / "bhavcopy"
OUT_DIR = RUNTIME / "volume-surge"

NSE_BHAV_URL = "https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{ds}_F_0000.csv.zip"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Referer": "https://www.nseindia.com/all-reports",
    "Accept": "application/zip,application/octet-stream,*/*",
}


def _atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    for attempt in range(5):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.05 * (attempt + 1))


def load_universe(*, runtime: Path = RUNTIME, min_cap_cr: float = 600.0) -> tuple[dict[str, dict], dict]:
    """Load the >600 Cr NSE equity universe (up to TCS & Reliance) from 2.0/runtime/universe.json."""
    u_file = runtime / "universe.json"
    summary_file = runtime / "universe-summary.json"
    meta = json.loads(summary_file.read_text(encoding="utf-8")) if summary_file.exists() else {}
    allowed_series = {"EQ", "BE", "BZ", "SM", "ST", "SZ"}
    cfg_file = ROOT / "config.json"
    if cfg_file.exists():
        try:
            cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
            allowed_series = set(cfg.get("series") or allowed_series)
            min_cap_cr = float(cfg.get("min_market_cap_crore", min_cap_cr))
        except Exception:
            pass

    universe: dict[str, dict] = {}
    if u_file.exists():
        rows = json.loads(u_file.read_text(encoding="utf-8"))
        for row in rows:
            cap = float(row.get("market_cap_crore") or 0.0)
            if cap <= min_cap_cr:
                continue
            full_sym = str(row.get("symbol") or "").strip()
            if "-" in full_sym:
                ticker, series = full_sym.rsplit("-", 1)
            else:
                ticker, series = full_sym, "EQ"
            if not ticker or series not in allowed_series:
                continue
            universe[ticker] = {
                "ticker": ticker,
                "symbol": full_sym,
                "series": series,
                "token": str(row.get("token") or ""),
                "chart_symbol": row.get("chart_symbol") or f"NSE:{ticker}",
                "market_cap_crore": round(cap, 2),
                "cap_category": row.get("cap_category") or "Unclassified",
                "market_cap_as_of": row.get("market_cap_as_of") or meta.get("cap_as_of"),
            }
    return universe, {
        "min_market_cap_crore": min_cap_cr,
        "universe_count": len(universe),
        "cap_as_of": meta.get("cap_as_of"),
        "cap_basis": meta.get("cap_basis") or "NSE six-month average full market capitalisation",
        "allowed_series": sorted(allowed_series),
    }


def _fetch_bhavcopy(day: date, bhav_dir: Path, *, allow_network: bool = True) -> tuple[Path | None, str | None]:
    """Fetch and cache one official NSE UDiFF Bhavcopy ZIP. Returns (path, sha256) or (None, None)."""
    bhav_dir.mkdir(parents=True, exist_ok=True)
    ds = day.strftime("%Y%m%d")
    cached = bhav_dir / f"{ds}.csv.zip"
    if cached.exists() and cached.stat().st_size > 1000:
        raw = cached.read_bytes()
        return cached, hashlib.sha256(raw).hexdigest()
    # Skip negative-cache marker for known NSE holidays (older than today)
    hol_marker = bhav_dir / f"{ds}.holiday"
    if hol_marker.exists() and day < date.today():
        return None, None
    if not allow_network:
        return None, None

    url = NSE_BHAV_URL.format(ds=ds)
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read(25_000_000)
        if len(raw) < 1000 or not raw.startswith(b"PK"):
            return None, None
        # Validate ZIP structure before writing
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            if not zf.namelist():
                return None, None
        tmp = cached.with_suffix(".tmp")
        tmp.write_bytes(raw)
        tmp.replace(cached)
        return cached, hashlib.sha256(raw).hexdigest()
    except urllib.error.HTTPError as exc:
        if exc.code == 404 and day < date.today():
            try:
                hol_marker.write_text("404", encoding="utf-8")
            except OSError:
                pass
        return None, None
    except Exception:
        return None, None


def collect_sessions(
    *,
    target_sessions: int = 30,
    bhav_dir: Path = BHAV_DIR,
    as_of: date | None = None,
    allow_network: bool = True,
    max_lookback_days: int = 65,
) -> list[dict]:
    """Collect up to target_sessions completed official NSE trading sessions (newest last)."""
    anchor = as_of or date.today()
    found: list[dict] = []
    for offset in range(0, max_lookback_days):
        if len(found) >= target_sessions:
            break
        day = anchor - timedelta(days=offset)
        if day.weekday() >= 5:
            continue
        path, sha = _fetch_bhavcopy(day, bhav_dir, allow_network=allow_network)
        if path is not None:
            found.append({
                "date": day.isoformat(),
                "path": path,
                "sha256": sha,
                "url": NSE_BHAV_URL.format(ds=day.strftime("%Y%m%d")),
            })
            if allow_network and offset > 0:
                time.sleep(0.15)
    found.sort(key=lambda s: s["date"])
    return found


def parse_bhavcopy_session(zip_path: Path, universe: dict[str, dict]) -> dict[str, dict]:
    """Parse one NSE UDiFF Bhavcopy ZIP for all symbols in the >600 Cr universe."""
    out: dict[str, dict] = {}
    with zipfile.ZipFile(zip_path) as zf:
        csv_name = next((n for n in zf.namelist() if n.lower().endswith(".csv")), zf.namelist()[0])
        with io.TextIOWrapper(zf.open(csv_name), encoding="utf-8", errors="replace") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                sym = (row.get("TckrSymb") or "").strip()
                if sym not in universe:
                    continue
                srs = (row.get("SctySrs") or "").strip()
                if srs != universe[sym]["series"]:
                    continue
                try:
                    vol = int(float(row.get("TtlTradgVol") or 0))
                    op = float(row.get("OpnPric") or 0)
                    hi = float(row.get("HghPric") or 0)
                    lo = float(row.get("LwPric") or 0)
                    cl = float(row.get("ClsPric") or 0)
                    prev = float(row.get("PrvsClsgPric") or cl)
                    val_rs = float(row.get("TtlTrfVal") or (cl * vol))
                    trades = int(float(row.get("TtlNbOfTxsExctd") or 0))
                except (TypeError, ValueError):
                    continue
                if cl <= 0 or vol < 0:
                    continue
                out[sym] = {
                    "date": (row.get("TradDt") or "").strip(),
                    "isin": (row.get("ISIN") or "").strip(),
                    "name": (row.get("FinInstrmNm") or sym).strip(),
                    "open": op,
                    "high": hi,
                    "low": lo,
                    "close": cl,
                    "prev_close": prev,
                    "volume": vol,
                    "turnover_cr": val_rs / 1e7,
                    "trades": trades,
                }
    return out


def _norm_slope(values: list[float]) -> float:
    n = len(values)
    if n < 2:
        return 0.0
    xs = list(range(n))
    mx = (n - 1) / 2.0
    my = sum(values) / n
    denom = sum((x - mx) ** 2 for x in xs)
    if denom <= 0:
        return 0.0
    return sum((x - mx) * (y - my) for x, y in zip(xs, values)) / denom


def score_window(
    series_by_ticker: dict[str, list[dict]],
    universe: dict[str, dict],
    *,
    window: int,
    top_n: int = 100,
) -> dict:
    """Detect abnormal volume-rise, accumulation, coiling, or distribution over `window` (5 or 14) sessions."""
    candidates = []
    min_baseline = 8
    total_evaluated = 0
    excluded_corp_action = 0
    surge_ge_2x = 0
    pattern_counts = Counter()
    cap_counts = Counter()

    for ticker, bars in series_by_ticker.items():
        if len(bars) < window + min_baseline:
            continue
        recent = bars[-window:]
        baseline = bars[-(window + 16):-window]
        if len(baseline) < min_baseline:
            continue
        # Exclude unadjusted split/bonus/demerger gaps (>=35% single-day drop in raw Bhavcopy)
        # so share-count splits never masquerade as abnormal volume surges.
        if any(b["prev_close"] > 0 and (b["close"] / b["prev_close"]) <= 0.65 for b in (baseline + recent)):
            excluded_corp_action += 1
            continue

        base_vols = [b["volume"] for b in baseline if b["volume"] > 0]
        if len(base_vols) < min_baseline:
            continue
        base_med = float(statistics.median(base_vols))
        if base_med < 1000:  # exclude near-zero illiquid noise
            continue

        total_evaluated += 1
        rec_vols = [b["volume"] for b in recent]
        recent_avg = sum(rec_vols) / len(rec_vols)
        latest = recent[-1]
        latest_rvol = latest["volume"] / base_med
        window_ratio = recent_avg / base_med
        peak_rvol = max(rec_vols) / base_med
        exp_days = sum(1 for v in rec_vols if v >= 1.5 * base_med)
        exp_frac = exp_days / window
        slope = _norm_slope([v / base_med for v in rec_vols])

        # Price drift across the window (using prior close before window start)
        start_px = recent[0]["prev_close"] or recent[0]["open"] or recent[0]["close"]
        drift_pct = ((latest["close"] - start_px) / start_px * 100.0) if start_px > 0 else 0.0
        latest_day_pct = ((latest["close"] - latest["prev_close"]) / latest["prev_close"] * 100.0) if latest["prev_close"] > 0 else 0.0

        # Volume-weighted Close Location Value (CLV): +1 near highs (accumulation), -1 near lows (distribution)
        clv_num = 0.0
        clv_den = 0.0
        for b in recent:
            rng = b["high"] - b["low"]
            clv = (((b["close"] - b["low"]) - (b["high"] - b["close"])) / rng) if rng > 0 else 0.0
            clv_num += clv * b["volume"]
            clv_den += b["volume"]
        clv_avg = (clv_num / clv_den) if clv_den > 0 else 0.0

        # Up-volume vs down-volume ratio in window
        up_vol = sum(b["volume"] for b in recent if b["close"] >= b["prev_close"])
        tot_vol = max(1, sum(rec_vols))
        up_vol_share = up_vol / tot_vol

        # Classify volume-rise behavior
        is_abnormal = (window_ratio >= 1.45) or (latest_rvol >= 2.0) or (exp_days >= max(3, math.ceil(window * 0.45)))
        if window_ratio >= 2.0 or latest_rvol >= 2.0:
            surge_ge_2x += 1

        if drift_pct >= 1.5 and (clv_avg >= -0.05 or up_vol_share >= 0.55):
            pattern = "accumulation_up"
        elif drift_pct <= -1.5 and (clv_avg <= 0.05 or up_vol_share <= 0.45):
            pattern = "distribution_down"
        elif abs(drift_pct) < 2.5 and is_abnormal:
            pattern = "coiling_buildup"
        else:
            pattern = "volatile_surge"

        # Composite Abnormal Volume Surge Score (0–100), purely volume-rise & accumulation driven (no cap bias!)
        sustained_pts = min(38.0, math.log1p(max(0.0, window_ratio - 1.0)) * 27.0)
        latest_pts = min(26.0, math.log1p(max(0.0, latest_rvol - 1.0)) * 16.0)
        persist_pts = exp_frac * 20.0
        slope_pts = max(0.0, min(10.0, slope * 12.0))
        coherence_pts = 6.0 if pattern in ("accumulation_up", "coiling_buildup") else (4.0 if pattern == "distribution_down" else 2.0)
        score = round(min(100.0, sustained_pts + latest_pts + persist_pts + slope_pts + coherence_pts), 1)

        if not is_abnormal:
            continue

        pattern_counts[pattern] += 1
        meta = universe[ticker]
        cap_counts[meta["cap_category"]] += 1

        recent_avg_turnover = sum(b["turnover_cr"] for b in recent) / len(recent)
        candidates.append({
            "ticker": ticker,
            "symbol": meta["symbol"],
            "chart_symbol": meta["chart_symbol"],
            "isin": latest.get("isin") or "",
            "name": latest.get("name") or ticker,
            "market_cap_crore": meta["market_cap_crore"],
            "cap_category": meta["cap_category"],
            "surge_score": score,
            "pattern": pattern,
            "window_surge_ratio": round(window_ratio, 2),
            "latest_rvol": round(latest_rvol, 2),
            "peak_rvol": round(peak_rvol, 2),
            "expansion_days": exp_days,
            "window_days": window,
            "volume_slope": round(slope, 3),
            "up_volume_share_pct": round(up_vol_share * 100.0, 1),
            "clv_avg": round(clv_avg, 3),
            "price_drift_pct": round(drift_pct, 2),
            "latest_day_pct": round(latest_day_pct, 2),
            "latest_close": round(latest["close"], 2),
            "latest_volume": latest["volume"],
            "recent_avg_volume": int(round(recent_avg)),
            "baseline_median_volume": int(round(base_med)),
            "recent_avg_turnover_cr": round(recent_avg_turnover, 2),
            "latest_date": latest["date"],
            "spark_rvol": [round(v / base_med, 2) for v in rec_vols],
        })

    candidates.sort(key=lambda c: (c["surge_score"], c["window_surge_ratio"], c["latest_rvol"]), reverse=True)
    return {
        "window_sessions": window,
        "evaluated_stocks": total_evaluated,
        "excluded_corporate_action_count": excluded_corp_action,
        "abnormal_surge_count": len(candidates),
        "surge_ge_2x_count": surge_ge_2x,
        "pattern_counts": dict(pattern_counts),
        "cap_category_counts": dict(cap_counts),
        "items": candidates[:top_n],
    }


def run_volume_scan(
    *,
    runtime: Path = RUNTIME,
    top_n: int = 100,
    allow_network: bool = True,
    as_of: date | None = None,
) -> dict:
    """Execute the full >600 Cr NSE 5-day & 14-day abnormal volume-surge scan and save to 2.0/runtime/volume-surge/latest.json."""
    t0 = time.perf_counter()
    universe, u_meta = load_universe(runtime=runtime)
    sessions = collect_sessions(
        target_sessions=30,
        bhav_dir=runtime / "bhavcopy",
        as_of=as_of,
        allow_network=allow_network,
    )
    series_by_ticker: dict[str, list[dict]] = {}
    for sess in sessions:
        parsed = parse_bhavcopy_session(sess["path"], universe)
        for ticker, bar in parsed.items():
            if not bar["date"]:
                bar["date"] = sess["date"]
            series_by_ticker.setdefault(ticker, []).append(bar)

    win5 = score_window(series_by_ticker, universe, window=5, top_n=top_n)
    win14 = score_window(series_by_ticker, universe, window=14, top_n=top_n)

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "elapsed_seconds": round(time.perf_counter() - t0, 2),
        "source": "NSE Official UDiFF Daily Bhavcopy (Equity Segment)",
        "paper_research_only": True,
        "universe": u_meta,
        "sessions_count": len(sessions),
        "session_dates": [s["date"] for s in sessions],
        "latest_session_date": sessions[-1]["date"] if sessions else None,
        "windows": {
            "5": win5,
            "14": win14,
        },
    }
    _atomic_write_json(runtime / "volume-surge" / "latest.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="DriftWatch 2.0 abnormal volume-rise & accumulation scanner (>600 Cr NSE).")
    parser.add_argument("--top", type=int, default=100, help="Top candidates to persist per window (default: 100)")
    parser.add_argument("--offline", action="store_true", help="Use only already-cached Bhavcopy files")
    args = parser.parse_args()
    res = run_volume_scan(top_n=args.top, allow_network=not args.offline)
    summary = {
        "generated_at": res["generated_at"],
        "elapsed_seconds": res["elapsed_seconds"],
        "universe_count": res["universe"]["universe_count"],
        "sessions_count": res["sessions_count"],
        "latest_session_date": res["latest_session_date"],
        "5d_surges": res["windows"]["5"]["abnormal_surge_count"],
        "5d_top5": [(x["ticker"], x["market_cap_crore"], x["window_surge_ratio"], x["latest_rvol"], x["pattern"], x["price_drift_pct"]) for x in res["windows"]["5"]["items"][:5]],
        "14d_surges": res["windows"]["14"]["abnormal_surge_count"],
        "14d_top5": [(x["ticker"], x["market_cap_crore"], x["window_surge_ratio"], x["latest_rvol"], x["pattern"], x["price_drift_pct"]) for x in res["windows"]["14"]["items"][:5]],
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
