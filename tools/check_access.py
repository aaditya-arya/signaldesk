"""Run with python -m tools.check_access; outputs contain no account identifiers."""
import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from server.smartapi import MASTER, SmartAPI, load_env, read_json, resolve


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--env-file")
    parser.add_argument("--output", default="runtime/access-check.json")
    parser.add_argument("--day", default=(datetime.now(ZoneInfo("Asia/Kolkata")) - timedelta(days=1)).date().isoformat())
    args = parser.parse_args()
    if args.env_file:
        load_env(args.env_file)
    report = {"checked_at": datetime.now(ZoneInfo("Asia/Kolkata")).isoformat(),
              "paper_mode": True, "checks": [], "adjustment_status": "unverified",
              "archive_depth": "not established; request windows are not retention guarantees"}
    try:
        master = read_json(MASTER)
        report["master"] = {"status": "ok", "rows": len(master), "source": MASTER}
        client = SmartAPI()
        report["login"] = "ok"
        start = datetime.fromisoformat(args.day + "T09:15:00+05:30")
        for symbol in ("RVNL-EQ", "Nifty 50", "Nifty Infra"):
            try:
                instrument = resolve(master, "NSE", symbol)
                for interval in ("FIVE_MINUTE", "ONE_DAY"):
                    query_start = start.replace(hour=0, minute=0) if interval == "ONE_DAY" else start
                    query_end = query_start + timedelta(days=1) if interval == "ONE_DAY" else start.replace(hour=15, minute=30)
                    rows = client.candles("NSE", instrument["token"], interval, query_start, query_end)
                    from server.paper import Candle
                    for row in rows:
                        Candle(timestamp=row[0], open=row[1], high=row[2], low=row[3], close=row[4], volume=row[5])
                    report["checks"].append({"instrument": instrument, "interval": interval,
                                             "rows": len(rows), "first": rows[0][0] if rows else None,
                                             "last": rows[-1][0] if rows else None,
                                             "from": query_start.isoformat(), "to": query_end.isoformat(),
                                             "ohlcv_valid": True,
                                             "status": "ok" if rows else "empty"})
            except (RuntimeError, ValueError) as error:
                report["checks"].append({"symbol": symbol, "status": "blocked", "reason": str(error)})
    except (RuntimeError, ValueError) as error:
        report["blocker"] = str(error)
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
