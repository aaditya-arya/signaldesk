"""Online SQLite backup utility with bounded rotation for SignalDesk databases."""
import argparse
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TARGETS = (
    ("live-paper.sqlite3", ROOT / "runtime" / "live-paper.sqlite3"),
    ("commodity.sqlite3", ROOT / "runtime" / "commodity.sqlite3"),
    ("market.sqlite3", ROOT / "runtime" / "market.sqlite3"),
    ("router.sqlite3", ROOT / "runtime" / "inference" / "gemini" / "router.sqlite3"),
)
HISTORICAL_TARGET = ("epc.sqlite3", ROOT / "runtime" / "historical" / "epc.sqlite3")


def backup_sqlite(src: Path, dst: Path) -> int:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(dst.suffix + ".tmp")
    source = sqlite3.connect(f"file:{src}?mode=ro", uri=True, timeout=30)
    target = sqlite3.connect(tmp, timeout=30)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()
    tmp.replace(dst)
    return dst.stat().st_size


def run_backup(*, dest_dir: Path | None = None, keep: int = 3, include_historical: bool = False) -> dict:
    dest = Path(dest_dir) if dest_dir else ROOT / "runtime" / "backups"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = dest / stamp
    targets = list(DEFAULT_TARGETS) + ([HISTORICAL_TARGET] if include_historical else [])
    copied = {}
    for name, src in targets:
        if src.exists():
            copied[name] = backup_sqlite(src, run_dir / name)
    existing = sorted(
        (d for d in dest.iterdir() if d.is_dir() and d.name[:8].isdigit()),
        key=lambda d: d.name,
        reverse=True,
    )
    removed = []
    for stale in existing[max(1, keep):]:
        for child in sorted(stale.rglob("*"), reverse=True):
            if child.is_file():
                child.unlink(missing_ok=True)
            elif child.is_dir():
                child.rmdir()
        stale.rmdir()
        removed.append(stale.name)
    return {"backup_dir": str(run_dir), "files_bytes": copied, "pruned": removed}


def main():
    parser = argparse.ArgumentParser(description="Create rotated online SQLite backups for SignalDesk.")
    parser.add_argument("--keep", type=int, default=3, help="Number of backup snapshots to retain (default: 3)")
    parser.add_argument("--include-historical", action="store_true", help="Also back up large runtime/historical/epc.sqlite3")
    parser.add_argument("--dest", type=str, default=None, help="Override backup destination directory")
    args = parser.parse_args()
    import json
    print(json.dumps(run_backup(dest_dir=args.dest, keep=args.keep, include_historical=args.include_historical), indent=2))


if __name__ == "__main__":
    main()
