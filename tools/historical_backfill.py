"""Bounded official-source acquisition and offline historical reconstruction.

No server, Telegram, trading endpoint or live-training table is used.
"""
import argparse
import csv
import io
import json
import re
import sqlite3
import time
import zipfile
from pathlib import Path
from urllib.parse import quote, urljoin, urlsplit, urlunsplit
from urllib.request import Request, urlopen

from server import research_store as store

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = "https://www.kecrpg.com/stock-exchange-intimations"
FINANCIAL_URLS = [
    "financial-performance-for-quarter-&-year-ended-31-march-2024",
    "financial-performance-for-quarter-&-half-year-ended-30-september-2024_5_Nov_24",
    "financial-performance-for-quarter-&-nine-months-ended-31-december-2024-3-feb-25",
    "financial-performance-for-quarter-&-year-ended-31-march-2025-26-05-25",
    "financial-performance-for-quarter-ended-30-june-2025",
    "financial-performance-for-quarter-&-half-year-ended-30-september-2025-10-11-25",
]


def safe_url(url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname not in {"www.kecrpg.com", "nsearchives.nseindia.com"} or parsed.username or parsed.password or parsed.port:
        raise ValueError("Acquisition is restricted to explicit official issuer/exchange HTTPS hosts")
    return urlunsplit((parsed.scheme, parsed.netloc, quote(parsed.path, safe="/%&=,.-_"), quote(parsed.query, safe="=&%"), ""))


def fetch(path, url):
    # A saved response is reused; re-evaluation never silently refreshes evidence.
    with store.connect(path, readonly=True) as db:
        old = db.execute("SELECT a.content FROM research_receipts r JOIN research_artifacts a ON a.sha256=r.sha256 WHERE r.url=? ORDER BY r.collected_at LIMIT 1", (url,)).fetchone()
    if old:
        return bytes(old[0])
    with urlopen(Request(safe_url(url), headers={"User-Agent": "SignalDesk personal historical research/0.1"}), timeout=30) as response:
        safe_url(response.url)
        content = response.read(20_000_001)
    if len(content) > 20_000_000:
        raise ValueError("Source exceeds bounded acquisition size")
    time.sleep(.3)
    return content


def archive_records(content):
    text = content.decode("utf-8")
    decoder = json.JSONDecoder()
    for match in re.finditer(r"var data\s*=\s*", text):
        try:
            data, _ = decoder.raw_decode(text[match.end():])
        except ValueError:
            continue
        if isinstance(data, dict) and any(isinstance(v, list) and v and "stockExchangeId" in v[0] for v in data.values()):
            rows = [r for values in data.values() for r in values]
            if len({r["stockExchangeId"] for r in rows}) != len(rows):
                raise ValueError("Duplicate archive identities require review")
            return rows
    raise ValueError("Official archive shape changed; no records inferred")


def order_candidate(row):
    return bool(re.search(r"(?:new|wins|secured|receiv).*orders?", row["title"], re.I))


def acquire(args):
    path = args.db
    store.initialize(path)
    content = Path(args.archive_cache).read_bytes() if args.archive_cache else fetch(path, ARCHIVE)
    archive_id = "kec-archive-" + store.fingerprint(content)[:16]
    archive_url = ARCHIVE + "?year=2025" if args.archive_cache else ARCHIVE
    store.source(path, archive_id, "archive", archive_url, content, {"company": "KEC", "scope": "issuer exchange-submission index; not a complete exchange archive"}, "text/html")
    records = archive_records(content)
    selected = [r for r in records if args.start <= r["publishDate"] <= args.end and order_candidate(r)]
    if len(selected) > args.max_documents:
        raise ValueError("Candidate count exceeds explicit bound; no silent truncation")
    manifest = {"mode": "historical_reconstruction", "archive_id": archive_id, "selection": {"start": args.start, "end": args.end, "all_candidates": len(selected)}, "sources": [], "acquisition_errors": [], "protocol": "research/protocol.json"}
    for row in sorted(selected, key=lambda r: (r["publishDate"], r["stockExchangeId"])):
        url = urljoin("https://www.kecrpg.com/", row["link"])
        try:
            body = fetch(path, url)
            if not body.startswith(b"%PDF"):
                raise ValueError("Official document did not return a PDF")
            source_id = f"kec-filing-{row['stockExchangeId']}-" + store.fingerprint(body)[:12]
            store.source(path, source_id, "filing", url, body, {"company": "KEC", "symbol": "KEC-EQ", "archive_id": archive_id, "archive_record": row})
            manifest["sources"].append(source_id)
            print(f"Saved official filing {row['stockExchangeId']}: {row['publishDate']}", flush=True)
        except Exception as error:
            manifest["acquisition_errors"].append({"record_id": row["stockExchangeId"], "url": url, "error_type": type(error).__name__})
    for suffix in FINANCIAL_URLS:
        url = "https://www.kecrpg.com/press-release/earnings/" + suffix
        try:
            body = fetch(path, url)
            source_id = "kec-financial-" + store.fingerprint(body)[:16]
            store.source(path, source_id, "financial", url, body, {"company": "KEC", "publication_verification": "issuer dated page; historical posting time not independently verified"}, "text/html")
            manifest["sources"].append(source_id)
            print(f"Saved official financial release {source_id}", flush=True)
        except Exception as error:
            manifest["acquisition_errors"].append({"url": url, "error_type": type(error).__name__})
    # An independently hosted exchange copy provides one concrete corroboration.
    url = "https://nsearchives.nseindia.com/corporate/KEC_24012025200240_PressRelease.pdf"
    try:
        body = fetch(path, url)
        if not body.startswith(b"%PDF"):
            raise ValueError("Exchange copy was not a PDF")
        source_id = "kec-exchange-copy-" + store.fingerprint(body)[:16]
        store.source(path, source_id, "corroboration", url, body, {"company": "KEC", "related_archive_record": 385, "filename_time_is_not_verified_dissemination_time": True})
        manifest["sources"].append(source_id)
    except Exception as error:
        manifest["acquisition_errors"].append({"url": url, "error_type": type(error).__name__})
    manifest["market_access"] = {"fresh_requests": "HTTP 403 observed on both documented hosts on 2026-12-09; no new candle data claimed", "source": "existing real SmartAPI cache", "adjustments": "unknown"}
    Path(args.manifest).parent.mkdir(parents=True, exist_ok=True)
    Path(args.manifest).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"manifest": args.manifest, "source_count": len(manifest["sources"]), "errors": manifest["acquisition_errors"]}))


def import_cache(args):
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    store.initialize(args.db)
    protocol = json.loads(Path(args.protocol).read_text(encoding="utf-8"))
    symbols = protocol["universe"] + [protocol["market"], protocol["sector"]]
    with sqlite3.connect(Path(args.cache).resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        mode = db.execute("SELECT * FROM workspace").fetchone()
        if not mode or mode[0] != "production":
            raise ValueError("Only the real production workspace may supply historical market data")
        # Fixture workspaces are never a market source. Engine cache and instrument
        # identities are required; the raw provider responses are retained as well.
        exported, raw_ids = [], []
        for symbol in symbols:
            instrument = db.execute("SELECT payload FROM engine_instruments WHERE symbol=?", (symbol,)).fetchone()
            if not instrument:
                raise ValueError(f"No exact cached identity for {symbol}")
            instrument = json.loads(instrument[0])
            rows = db.execute("SELECT * FROM engine_candles WHERE symbol=? AND interval='ONE_DAY' ORDER BY timestamp", (symbol,)).fetchall()
            for row in rows:
                exported.append({"symbol": symbol, "token": instrument["token"], "provider": "smartapi", "bar": json.loads(row["payload"]), "provider_first_collected_at": row["first_seen"], "provider_last_collected_at": row["last_seen"], "adjustment": "unknown"})
            originals = db.execute("SELECT sha256,content,observed_at FROM engine_artifacts WHERE source=?", (f"smartapi:{symbol}:ONE_DAY",)).fetchall()
            if not originals:
                raise ValueError("Cached prices lack retained raw provider response")
            for original in originals:
                source_id = "provider-raw-" + original["sha256"]
                store.source(args.db, source_id, "market_raw", f"smartapi:{symbol}:ONE_DAY", bytes(original["content"]), {"symbol": symbol, "provider": "smartapi", "original_collected_at": original["observed_at"], "adjustment": "unknown"}, "application/json")
                raw_ids.append(source_id)
    batch = store.fingerprint(exported)
    source_id = "market-batch-" + batch
    store.source(args.db, source_id, "market_cache", "local:signaldesk-real-market-cache", store.encode(exported).encode(), {"provider": "smartapi", "raw_sources": raw_ids, "retrospective_export": True, "adjustment": "unknown"}, "application/json")
    from server.paper import Candle
    from zoneinfo import ZoneInfo
    with store.connect(args.db) as db:
        for row in exported:
            candle = Candle.model_validate(row["bar"])
            day = candle.timestamp.astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()
            payload = store.encode(row)
            previous = db.execute("SELECT payload FROM research_prices WHERE batch=? AND symbol=? AND day=?", (batch, row["symbol"], day)).fetchone()
            if previous and previous[0] != payload:
                raise ValueError("Conflicting daily bars inside one source batch")
            db.execute("INSERT OR IGNORE INTO research_prices VALUES(?,?,?,?)", (batch, row["symbol"], day, payload))
    manifest["market_batch"] = batch
    manifest["market_source_id"] = source_id
    Path(args.manifest).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"batch": batch, "bars": len(exported), "symbols": symbols, "raw_provider_sources": len(raw_ids)}))


def verify_cache(args):
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    with store.connect(args.db, readonly=True) as db:
        prices = {(r[0],r[1]): json.loads(r[2])["bar"] for r in db.execute("SELECT symbol,day,payload FROM research_prices WHERE batch=?", (manifest["market_batch"],))}
    references, checks = [], []
    for day in args.reference_days.split(","):
        from datetime import date
        parsed = date.fromisoformat(day)
        urls = [f"https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{parsed:%Y%m%d}_F_0000.csv.zip", f"https://nsearchives.nseindia.com/content/indices/ind_close_all_{parsed:%d%m%Y}.csv"]
        for url in urls:
            content = fetch(args.db, url)
            source_id = "market-reference-" + store.fingerprint(content)[:16]
            content_type = "application/zip" if url.endswith("zip") else "text/csv"
            # Reuse already retained source metadata exactly when re-running.
            store.source(args.db, source_id, "market_reference", url, content, {"date": f"{parsed:%Y%m%d}", "role": "spot_check_only"}, content_type)
            references.append(source_id)
            if content_type == "application/zip":
                archive = zipfile.ZipFile(io.BytesIO(content))
                names = archive.namelist()
                if len(names) != 1 or archive.getinfo(names[0]).file_size > 30_000_000:
                    raise ValueError("Unexpected daily archive structure")
                content = archive.read(names[0])
                rows = list(csv.DictReader(io.StringIO(content.decode("utf-8-sig"))))
                matches = [r for r in rows if r["TckrSymb"] == "KEC" and r["SctySrs"] == "EQ" and r["TradDt"] == day]
                if len(matches) != 1:
                    raise ValueError("Exact dated NSE stock row not found")
                fields = {"open":"OpnPric","high":"HghPric","low":"LwPric","close":"ClsPric","volume":"TtlTradgVol"}
                targets = [("KEC-EQ",matches[0],fields)]
            else:
                rows = list(csv.DictReader(io.StringIO(content.decode("utf-8-sig"))))
                fields = {"open":"Open Index Value","high":"High Index Value","low":"Low Index Value","close":"Closing Index Value"}
                targets = []
                for symbol,name in [("Nifty 50","Nifty 50"),("Nifty Infra","Nifty Infrastructure")]:
                    matches = [r for r in rows if r["Index Name"].strip() == name and r["Index Date"] == f"{parsed:%d-%m-%Y}"]
                    if len(matches) != 1:
                        raise ValueError("Exact dated NSE index row not found")
                    targets.append((symbol,matches[0],fields))
            for symbol,row,mapping in targets:
                for field,official in mapping.items():
                    cached = prices[(symbol,day)][field]
                    reference = float(row[official])
                    checks.append({"symbol":symbol,"day":day,"field":field,"cached":cached,"official":reference,"matches":abs(cached-reference)<=.005,"source_id":source_id})
    manifest["market_reference_sources"] = sorted(set(references))
    manifest["market_cross_checks"] = checks
    Path(args.manifest).write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"checks":len(checks),"matches":sum(c["matches"] for c in checks),"coverage":"Spot checks only; not full corporate-action or historical data validation"}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["acquire", "import-cache", "verify-cache", "build"])
    parser.add_argument("--db", default=str(ROOT / "runtime/historical/research.sqlite3"))
    parser.add_argument("--manifest", default=str(ROOT / "research/kec-2025.lock.json"))
    parser.add_argument("--protocol", default=str(ROOT / "research/protocol.json"))
    parser.add_argument("--cache", default=str(ROOT / "signaldesk.sqlite3"))
    parser.add_argument("--archive-cache")
    parser.add_argument("--start", default="2025-01-01")
    parser.add_argument("--end", default="2025-12-31")
    parser.add_argument("--max-documents", type=int, default=30)
    parser.add_argument("--reference-days", default="2025-01-27,2025-01-28")
    args = parser.parse_args()
    if args.action == "acquire":
        acquire(args)
    elif args.action == "import-cache":
        import_cache(args)
    elif args.action == "verify-cache":
        verify_cache(args)
    else:
        from server.research import build
        result = build(args.db, args.manifest, args.protocol)
        print(json.dumps({k:result[k] for k in ("build_id","events","facts","source_errors","eligible_events","exclusions")},indent=2))


if __name__ == "__main__":
    main()
