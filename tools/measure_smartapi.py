"""Collect actual SmartAPI bars for a reviewed paper run; never infer adjustments."""
import argparse
import json
from datetime import datetime, timedelta, timezone

from server.paper import Prices
from server.smartapi import MASTER, SmartAPI, load_env, read_json, resolve
from .import_paper import local_request


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:3002")
    parser.add_argument("--event-id", type=int, required=True)
    parser.add_argument("--from", dest="start", required=True, help="Aware ISO timestamp")
    parser.add_argument("--to", dest="end", required=True, help="Aware ISO timestamp")
    parser.add_argument("--env-file")
    args = parser.parse_args()
    start, end = datetime.fromisoformat(args.start), datetime.fromisoformat(args.end)
    if start.tzinfo is None or end.tzinfo is None or not start < end <= datetime.now(timezone.utc):
        raise ValueError("Use aware timestamps in chronological order, no later than now.")
    run = local_request(args.url, f"/api/paper/{args.event_id}")
    if run["evidence"]["mode"] != "real":
        raise ValueError("SmartAPI data cannot be mixed with a fixture.")
    if args.env_file:
        load_env(args.env_file)
    master, client = read_json(MASTER), SmartAPI()
    prices = run["evidence"]["prices"]
    for role, series in prices.items():
        instrument = resolve(master, series["exchange"], series["symbol"])
        if instrument["token"] != series["token"]:
            raise ValueError(f"{role}: saved token differs from current exact master mapping; review identity before measuring.")
        rows = {}
        cursor = start
        while cursor < end:
            boundary = min(cursor + timedelta(days=99), end)
            for row in client.candles(series["exchange"], series["token"], "FIVE_MINUTE", cursor, boundary):
                stamp = datetime.fromisoformat(row[0])
                if stamp.tzinfo is None:
                    raise ValueError("Provider candle timestamp has no timezone.")
                if start <= stamp < end and stamp + timedelta(minutes=5) <= end:
                    candle = dict(zip(("timestamp", "open", "high", "low", "close", "volume"), row))
                    if stamp in rows and rows[stamp] != candle:
                        raise ValueError("Provider returned conflicting candles across request windows.")
                    rows[stamp] = candle
            cursor = boundary
        series.update(candles=[rows[stamp] for stamp in sorted(rows)], provider="smartapi",
                      retrieved_at=datetime.now(timezone.utc).isoformat())
    payload = Prices.model_validate(prices).model_dump(mode="json")
    result = local_request(args.url, f"/api/paper/{args.event_id}/measure", payload)
    print(json.dumps({"id": result["id"], "jobs": {h: {"status": j["status"], "reason": j["reason"]}
                                                    for h, j in result["jobs"].items()}}, indent=2))


if __name__ == "__main__":
    main()
