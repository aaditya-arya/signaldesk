"""Start an isolated paper fixture server and import through the authenticated API."""
import argparse
import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

from .paper_fixture import bundle


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=3001)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    import socket
    # Do not post fixture data to a pre-existing service if the port is occupied.
    with socket.socket() as check:
        check.bind(("127.0.0.1", args.port))
    token = secrets.token_urlsafe(32)
    env = {**os.environ, "SIGNALDESK_DEMO": "0", "SIGNALDESK_PAPER_FIXTURES": "1",
           "SIGNALDESK_WRITE_TOKEN": token, "SIGNALDESK_DB": str(root / "signaldesk-paper-fixture.sqlite3")}
    process = subprocess.Popen([sys.executable, "-m", "uvicorn", "server.app:app", "--host", "127.0.0.1", "--port", str(args.port)],
                               cwd=root, env=env, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    base = f"http://127.0.0.1:{args.port}"
    try:
        for _ in range(100):
            if process.poll() is not None:
                raise RuntimeError("Fixture server stopped during startup.")
            try:
                with urlopen(base + "/api/workspace", timeout=1):
                    break
            except (URLError, TimeoutError):
                time.sleep(0.1)
        else:
            raise RuntimeError("Fixture server did not become ready.")
        request = Request(base + "/api/paper/import", data=json.dumps(bundle()).encode(),
                          headers={"Content-Type": "application/json", "Authorization": "Bearer " + token})
        with urlopen(request, timeout=30) as response:
            result = json.load(response)
        outcome = result["jobs"]["5m"]["outcome"]
        print(f"Paper fixture: {base} | event {result['id']} | 5m excess {outcome['excess_return_pct']:.2f}%", flush=True)
        print("Fictional evidence and prices. Six horizons pending. No external alerts. Ctrl+C stops the server.", flush=True)
        process.wait()
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=10)


if __name__ == "__main__":
    main()
