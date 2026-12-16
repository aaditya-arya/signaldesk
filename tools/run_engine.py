"""Load local credentials and run the real-data paper engine with its dashboard."""
import argparse
import os
import secrets
import socket
from pathlib import Path

from server.config import load_environment


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser()
    parser.add_argument("--env-file", default=str(root / ".env"))
    parser.add_argument("--port", type=int, default=3000)
    args = parser.parse_args()
    load_environment(args.env_file)
    with socket.socket() as check:
        check.bind(("127.0.0.1", args.port))
    runtime = root / "runtime"
    runtime.mkdir(exist_ok=True)
    token_path = runtime / "write-token.txt"
    if not os.getenv("SIGNALDESK_WRITE_TOKEN"):
        if not token_path.exists():
            token_path.write_text(secrets.token_urlsafe(40), encoding="utf-8")
            token_path.chmod(0o600)
        os.environ["SIGNALDESK_WRITE_TOKEN"] = token_path.read_text(encoding="utf-8").strip()
    os.environ.update(SIGNALDESK_DEMO="0", SIGNALDESK_PAPER_FIXTURES="0", SIGNALDESK_ENGINE="1", SIGNALDESK_ENV_FILE=args.env_file)
    os.environ.setdefault("SIGNALDESK_DB", str(root / "signaldesk.sqlite3"))
    print(f"SignalDesk real-data paper engine: http://127.0.0.1:{args.port}/#engine", flush=True)
    print("Collecting market data and RSS leads. External alerts remain in paper mode. Ctrl+C stops the engine.", flush=True)
    import uvicorn
    uvicorn.run("server.app:app", host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
