"""Hard-wired DriftWatch 2.0 Market Behaviour Intelligence Engine (> Rs 600 Cr NSE).

Operates completely independently of SignalDesk's fundamental news pipeline.
Computes all 8 abnormal-activity metrics relative to each company's own historical trading behaviour:
  1. 5-session relative volume (rvol_5d)
  2. 14-session relative volume (rvol_14d)
  3. Volume acceleration (volume_acceleration)
  4. Consecutive high-volume sessions (consecutive_high_vol_sessions)
  5. Intraday relative volume vs same time-of-day baseline (when 5m history exists; null otherwise)
  6. Price drift (price_drift_pct)
  7. Trend consistency (trend_consistency: directional close & path efficiency)
  8. Price-volume divergence (pv_divergence)

Average daily turnover is kept strictly as liquidity context, never as a primary ranking mechanism.
Existing DriftWatch v5 intraday detector outputs (when present under 2.0/runtime/live/) are read
as non-blocking enrichment. Missing/holiday bars are never fabricated.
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
            ticker, series = full_sym.rsplit("-", 1) if "-" in full_sym else (full_sym, "EQ")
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
    bhav_dir.mkdir(parents=True, exist_ok=True)
    ds = day.strftime("%Y%m%d")
    cached = bhav_dir / f"{ds}.csv.zip"
    if cached.exists() and cached.stat().st_size > 1000:
        raw = cached.read_bytes()
        return cached, hashlib.sha256(raw).hexdigest()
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


def load_recent_v5_detections(*, runtime: Path = RUNTIME, max_age_hours: float = 48.0) -> dict[str, dict]:
    """Read recent DriftWatch v5 5m intraday quiet-drift detections without modifying detector state."""
    detections: dict[str, dict] = {}
    live_root = runtime / "live"
    if not live_root.is_dir():
        return detections
    cutoff = time.time() - max_age_hours * 3600.0
    sessions = sorted([p for p in live_root.iterdir() if p.is_dir()], key=lambda p: p.stat().st_mtime, reverse=True)[:4]
    for sdir in sessions:
        if sdir.stat().st_mtime < cutoff:
            continue
        for fname in ("alerts.jsonl", "signals.jsonl", "detections.jsonl"):
            fpath = sdir / fname
            if not fpath.is_file():
                continue
            for line in fpath.read_text(encoding="utf-8", errors="ignore").splitlines():
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                except Exception:
                    continue
                raw_sym = str(rec.get("symbol") or rec.get("ticker") or "").strip()
                ticker = raw_sym.rsplit("-", 1)[0].replace("NSE:", "")
                if not ticker:
                    continue
                score = rec.get("score")
                direction = str(rec.get("direction") or rec.get("side") or "").lower()
                if ticker not in detections or (score or 0) > (detections[ticker].get("score") or 0):
                    detections[ticker] = {
                        "detector": "driftwatch_v5_5m",
                        "direction": "bullish" if "up" in direction or "bull" in direction else ("bearish" if "down" in direction or "bear" in direction else direction or "undetermined"),
                        "score": score,
                        "detected_at": rec.get("detected_at") or rec.get("timestamp") or rec.get("at"),
                        "session_dir": sdir.name,
                    }
    return detections


def compute_intraday_rvol(token: str, *, runtime: Path = RUNTIME) -> dict | None:
    """Compare latest session cumulative intraday 5m volume vs historical sessions at the same IST time-of-day.

    Returns None honestly if cached 5m candles for this token are unavailable or have <3 prior sessions.
    """
    if not token:
        return None
    hist_root = runtime / "history" / "5m"
    if not hist_root.is_dir():
        return None
    dirs = sorted([d for d in hist_root.iterdir() if d.is_dir()], key=lambda p: p.stat().st_mtime, reverse=True)
    candle_file = None
    for d in dirs[:3]:
        cand = d / "candles" / f"{token}.json"
        if cand.is_file():
            candle_file = cand
            break
    if candle_file is None:
        return None
    try:
        rows = json.loads(candle_file.read_text(encoding="utf-8"))
        if not isinstance(rows, list) or len(rows) < 120:
            return None
        by_day: dict[str, list[tuple[str, float]]] = {}
        for r in rows:
            if not isinstance(r, list) or len(r) < 6:
                continue
            ts = str(r[0])
            day_s, hhmm = ts[:10], ts[11:16]
            by_day.setdefault(day_s, []).append((hhmm, float(r[5] or 0.0)))
        days = sorted(by_day.keys())
        if len(days) < 4:
            return None
        latest_day = days[-1]
        latest_bars = by_day[latest_day]
        if not latest_bars:
            return None
        cutoff_hhmm = latest_bars[-1][0]
        latest_cum = sum(v for hm, v in latest_bars if hm <= cutoff_hhmm)
        prior_cums = []
        for d in days[-11:-1]:
            c = sum(v for hm, v in by_day[d] if hm <= cutoff_hhmm)
            if c > 0:
                prior_cums.append(c)
        if len(prior_cums) < 3:
            return None
        med = float(statistics.median(prior_cums))
        if med <= 0:
            return None
        return {
            "intraday_rvol": round(latest_cum / med, 2),
            "as_of_date": latest_day,
            "time_of_day_ist": cutoff_hhmm,
            "prior_sessions_compared": len(prior_cums),
        }
    except Exception:
        return None


def _norm_slope(values: list[float]) -> float:
    n = len(values)
    if n < 2:
        return 0.0
    mx = (n - 1) / 2.0
    my = sum(values) / n
    denom = sum((i - mx) ** 2 for i in range(n))
    return (sum((i - mx) * (y - my) for i, y in enumerate(values)) / denom) if denom > 0 else 0.0


def _trailing_streak(values: list[float], threshold: float) -> int:
    streak = 0
    for v in reversed(values):
        if v >= threshold:
            streak += 1
        else:
            break
    return streak


def _trend_consistency(bars: list[dict]) -> tuple[float, int]:
    """Compute trend consistency in [0, 1] combining directional close share & path efficiency."""
    if not bars:
        return 0.0, 0
    net_dir = 0
    total_abs_step = 0.0
    for b in bars:
        diff = b["close"] - b["prev_close"]
        if diff > 0:
            net_dir += 1
        elif diff < 0:
            net_dir -= 1
        total_abs_step += abs(diff)
    start_px = bars[0]["prev_close"] or bars[0]["open"] or bars[0]["close"]
    net_move = abs(bars[-1]["close"] - start_px)
    path_eff = (net_move / total_abs_step) if total_abs_step > 0 else 0.0
    dir_share = abs(net_dir) / len(bars)
    consistency = round(max(0.0, min(1.0, 0.55 * path_eff + 0.45 * dir_share)), 3)
    return consistency, net_dir


def _pv_divergence(window_rvol: float, latest_rvol: float, drift_pct: float, clv_avg: float, vol_accel: float) -> str:
    """Classify price-volume divergence / alignment cleanly without overclaiming causality."""
    high_vol = window_rvol >= 1.5 or latest_rvol >= 2.0
    if not high_vol:
        return "neutral"
    if abs(drift_pct) < 2.2 and clv_avg >= 0.12:
        return "absorption_bullish"
    if abs(drift_pct) < 2.2 and clv_avg <= -0.12:
        return "churning_bearish"
    if drift_pct >= 2.0 and clv_avg < -0.15 and vol_accel > 1.2:
        return "exhaustion_warning"
    if drift_pct <= -2.0 and clv_avg > 0.18:
        return "capitulation_absorption"
    if drift_pct >= 1.5:
        return "aligned_up"
    if drift_pct <= -1.5:
        return "aligned_down"
    return "neutral"


def score_window(
    series_by_ticker: dict[str, list[dict]],
    universe: dict[str, dict],
    *,
    window: int,
    top_n: int = 100,
    v5_detections: dict[str, dict] | None = None,
    runtime: Path | None = None,
) -> dict:
    """Evaluate all 8 abnormal-activity metrics across every >600 Cr NSE stock for `window` (5 or 14) sessions."""
    candidates = []
    min_baseline = 8
    total_evaluated = 0
    excluded_corp_action = 0
    surge_ge_2x = 0
    pattern_counts = Counter()
    cap_counts = Counter()
    v5_map = v5_detections or {}

    for ticker, bars in series_by_ticker.items():
        if len(bars) < max(window, 14) + min_baseline:
            continue
        recent = bars[-window:]
        baseline = bars[-(window + 16):-window]
        if len(baseline) < min_baseline:
            continue
        # Corporate-action split/bonus guard (>=35% single-day drop in raw Bhavcopy)
        if any(b["prev_close"] > 0 and (b["close"] / b["prev_close"]) <= 0.65 for b in (baseline + recent)):
            excluded_corp_action += 1
            continue

        base_vols = [b["volume"] for b in baseline if b["volume"] > 0]
        if len(base_vols) < min_baseline:
            continue
        base_med = float(statistics.median(base_vols))
        if base_med < 1000:
            continue

        # Also compute BOTH 5-session and 14-session relative volume on every candidate
        r5_bars = bars[-5:]
        b5_vols = [b["volume"] for b in bars[-21:-5] if b["volume"] > 0]
        b5_med = float(statistics.median(b5_vols)) if len(b5_vols) >= 6 else base_med
        rvol_5d = (sum(b["volume"] for b in r5_bars) / 5.0) / max(1.0, b5_med)

        r14_bars = bars[-14:]
        b14_vols = [b["volume"] for b in bars[-30:-14] if b["volume"] > 0]
        b14_med = float(statistics.median(b14_vols)) if len(b14_vols) >= 6 else base_med
        rvol_14d = (sum(b["volume"] for b in r14_bars) / 14.0) / max(1.0, b14_med)

        total_evaluated += 1
        rec_vols = [b["volume"] for b in recent]
        rec_rvols = [v / base_med for v in rec_vols]
        recent_avg = sum(rec_vols) / len(rec_vols)
        latest = recent[-1]
        latest_rvol = latest["volume"] / base_med
        window_ratio = recent_avg / base_med
        peak_rvol = max(rec_rvols)
        exp_days = sum(1 for rv in rec_rvols if rv >= 1.5)
        consecutive_hv = _trailing_streak(rec_rvols, 1.5)
        exp_frac = exp_days / window
        slope = _norm_slope(rec_rvols)

        # Volume acceleration: compare final ~40% of window vs initial ~60% of window
        split_at = max(1, int(math.floor(window * 0.6)))
        early_mean = sum(rec_rvols[:split_at]) / max(1, split_at)
        late_mean = sum(rec_rvols[split_at:]) / max(1, len(rec_rvols) - split_at)
        volume_accel = round(late_mean / max(0.25, early_mean), 2)

        # Price drift & trend consistency
        start_px = recent[0]["prev_close"] or recent[0]["open"] or recent[0]["close"]
        drift_pct = ((latest["close"] - start_px) / start_px * 100.0) if start_px > 0 else 0.0
        latest_day_pct = ((latest["close"] - latest["prev_close"]) / latest["prev_close"] * 100.0) if latest["prev_close"] > 0 else 0.0
        consistency, net_dir = _trend_consistency(recent)

        # Volume-weighted Close Location Value (CLV)
        clv_num, clv_den = 0.0, 0.0
        for b in recent:
            rng = b["high"] - b["low"]
            clv = (((b["close"] - b["low"]) - (b["high"] - b["close"])) / rng) if rng > 0 else 0.0
            clv_num += clv * b["volume"]
            clv_den += b["volume"]
        clv_avg = (clv_num / clv_den) if clv_den > 0 else 0.0

        up_vol = sum(b["volume"] for b in recent if b["close"] >= b["prev_close"])
        up_vol_share = up_vol / max(1, sum(rec_vols))
        pv_div = _pv_divergence(window_ratio, latest_rvol, drift_pct, clv_avg, volume_accel)

        v5 = v5_map.get(ticker)
        is_abnormal = (
            (window_ratio >= 1.45)
            or (latest_rvol >= 2.0)
            or (consecutive_hv >= 2 and window_ratio >= 1.30)
            or (exp_days >= max(3, math.ceil(window * 0.45)))
            or (v5 is not None)
        )
        if window_ratio >= 2.0 or latest_rvol >= 2.0:
            surge_ge_2x += 1

        if drift_pct >= 1.5 and (clv_avg >= -0.05 or up_vol_share >= 0.55):
            pattern = "accumulation_up"
            direction = "bullish"
        elif drift_pct <= -1.5 and (clv_avg <= 0.05 or up_vol_share <= 0.45):
            pattern = "distribution_down"
            direction = "bearish"
        elif abs(drift_pct) < 2.5 and is_abnormal:
            pattern = "coiling_buildup"
            direction = "coiling"
        else:
            pattern = "volatile_surge"
            direction = "bullish" if drift_pct > 0 else ("bearish" if drift_pct < 0 else "coiling")

        # Pure abnormal-behaviour Technical Signal Strength (0–100 & 0.00–1.00) — NO market-cap or turnover bias!
        sustained_pts = min(32.0, math.log1p(max(0.0, window_ratio - 1.0)) * 24.0)
        latest_pts = min(22.0, math.log1p(max(0.0, latest_rvol - 1.0)) * 14.0)
        persist_pts = min(18.0, exp_frac * 14.0 + min(4.0, consecutive_hv * 1.5))
        accel_pts = min(10.0, max(0.0, (volume_accel - 1.0) * 6.5) + max(0.0, min(4.0, slope * 5.0)))
        consistency_pts = consistency * 10.0
        v5_bonus = 8.0 if v5 else 0.0
        score = round(min(100.0, sustained_pts + latest_pts + persist_pts + accel_pts + consistency_pts + v5_bonus), 1)
        tech_strength = round(score / 100.0, 3)

        if not is_abnormal:
            continue

        pattern_counts[pattern] += 1
        meta = universe[ticker]
        cap_counts[meta["cap_category"]] += 1

        recent_avg_turnover = sum(b["turnover_cr"] for b in recent) / len(recent)
        candidates.append({
            "ticker": ticker,
            "symbol": meta["symbol"],
            "token": meta.get("token") or "",
            "chart_symbol": meta["chart_symbol"],
            "isin": latest.get("isin") or "",
            "name": latest.get("name") or ticker,
            "market_cap_crore": meta["market_cap_crore"],
            "cap_category": meta["cap_category"],
            "surge_score": score,
            "technical_signal_strength": tech_strength,
            "direction": direction,
            "pattern": pattern,
            "rvol_5d": round(rvol_5d, 2),
            "rvol_14d": round(rvol_14d, 2),
            "window_surge_ratio": round(window_ratio, 2),
            "latest_rvol": round(latest_rvol, 2),
            "peak_rvol": round(peak_rvol, 2),
            "volume_acceleration": volume_accel,
            "consecutive_high_vol_sessions": consecutive_hv,
            "expansion_days": exp_days,
            "window_days": window,
            "volume_slope": round(slope, 3),
            "trend_consistency": consistency,
            "pv_divergence": pv_div,
            "up_volume_share_pct": round(up_vol_share * 100.0, 1),
            "clv_avg": round(clv_avg, 3),
            "price_drift_pct": round(drift_pct, 2),
            "latest_day_pct": round(latest_day_pct, 2),
            "latest_close": round(latest["close"], 2),
            "latest_volume": latest["volume"],
            "recent_avg_volume": int(round(recent_avg)),
            "baseline_median_volume": int(round(base_med)),
            "recent_avg_turnover_cr": round(recent_avg_turnover, 2),  # Liquidity context ONLY, not ranking!
            "intraday_rvol": None,
            "drift_v5": v5,
            "latest_date": latest["date"],
            "spark_rvol": [round(rv, 2) for rv in rec_rvols],
        })

    candidates.sort(key=lambda c: (c["surge_score"], c["window_surge_ratio"], c["latest_rvol"]), reverse=True)
    top_items = candidates[:top_n]
    # Enrich top candidates with time-of-day intraday RVOL when cached 5m history exists
    if runtime is not None:
        for item in top_items[:50]:
            ir = compute_intraday_rvol(item.get("token", ""), runtime=runtime)
            if ir is not None:
                item["intraday_rvol"] = ir

    return {
        "window_sessions": window,
        "evaluated_stocks": total_evaluated,
        "excluded_corporate_action_count": excluded_corp_action,
        "abnormal_surge_count": len(candidates),
        "surge_ge_2x_count": surge_ge_2x,
        "pattern_counts": dict(pattern_counts),
        "cap_category_counts": dict(cap_counts),
        "items": top_items,
    }


def run_volume_scan(
    *,
    runtime: Path = RUNTIME,
    top_n: int = 100,
    allow_network: bool = True,
    as_of: date | None = None,
) -> dict:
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

    v5_detections = load_recent_v5_detections(runtime=runtime)
    win5 = score_window(series_by_ticker, universe, window=5, top_n=top_n, v5_detections=v5_detections, runtime=runtime)
    win14 = score_window(series_by_ticker, universe, window=14, top_n=top_n, v5_detections=v5_detections, runtime=runtime)

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "elapsed_seconds": round(time.perf_counter() - t0, 2),
        "engine": "driftwatch_2.0_independent",
        "source": "NSE Official UDiFF Daily Bhavcopy (Equity Segment) + DriftWatch v5 5m archive",
        "paper_research_only": True,
        "score_disclaimer": "Technical signal strength (0-1) measures relative volume & drift behaviour, not profit probability.",
        "universe": u_meta,
        "sessions_count": len(sessions),
        "session_dates": [s["date"] for s in sessions],
        "latest_session_date": sessions[-1]["date"] if sessions else None,
        "v5_live_detections_count": len(v5_detections),
        "windows": {
            "5": win5,
            "14": win14,
        },
    }
    _atomic_write_json(runtime / "volume-surge" / "latest.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="DriftWatch 2.0 independent abnormal volume & drift scanner (>600 Cr NSE).")
    parser.add_argument("--top", type=int, default=100)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    res = run_volume_scan(top_n=args.top, allow_network=not args.offline)
    print(json.dumps({
        "generated_at": res["generated_at"],
        "elapsed_seconds": res["elapsed_seconds"],
        "universe_count": res["universe"]["universe_count"],
        "sessions_count": res["sessions_count"],
        "latest_session_date": res["latest_session_date"],
        "5d_surges": res["windows"]["5"]["abnormal_surge_count"],
        "14d_surges": res["windows"]["14"]["abnormal_surge_count"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
