"""Import saved, reviewed exchange evidence into the local paper API."""
import argparse
import json
import os
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.request import Request, urlopen


def local_request(base, path, payload=None):
    parsed = urlparse(base)
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"} or parsed.username or parsed.password:
        raise ValueError("Use the local SignalDesk HTTP service.")
    headers = {"Content-Type": "application/json"}
    if payload is not None:
        token = os.getenv("SIGNALDESK_WRITE_TOKEN")
        if not token:
            raise ValueError("Set SIGNALDESK_WRITE_TOKEN in this shell to match the server.")
        headers["Authorization"] = "Bearer " + token
    request = Request(base.rstrip("/") + path, data=json.dumps(payload).encode() if payload is not None else None, headers=headers)
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)
    except HTTPError as error:
        raise RuntimeError(f"Local API rejected the request (HTTP {error.code}); review the payload in /docs.") from None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--url", default="http://127.0.0.1:3002")
    args = parser.parse_args()
    result = local_request(args.url, "/api/paper/import", json.loads(Path(args.bundle).read_text(encoding="utf-8")))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
