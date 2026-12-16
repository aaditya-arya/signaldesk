"""Safely move unnecessary past and stale temporary runtime files into workspace junk/."""
import argparse
import fnmatch
import json
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "runtime"
JUNK = ROOT / "junk"

PROTECTED_RUNTIME = {
    "historical",
    "backups",
    "inference",
    "live-research",
    "models",
    "active-research",
    "inbox",
    "logs",
    "angel-instrument-master.json",
    "model-metadata-routing.json",
    "write-token.txt",
    "live-process.json",
    "live-launch.json",
    "supervisor.json",
    "supervisor.lock",
    "live-runner.lock",
    "live-paper.sqlite3",
    "live-paper.sqlite3-wal",
    "live-paper.sqlite3-shm",
    "live-paper.sqlite3.lock",
    "market.sqlite3",
    "market.sqlite3-wal",
    "market.sqlite3-shm",
    "commodity.sqlite3",
    "commodity.sqlite3-wal",
    "commodity.sqlite3-shm",
}

JUNK_RUNTIME_DIRS = {
    "ui-review",
    "product-ui",
    "market-product",
    "browser-validation",
    "ui-check",
    "phase3-validation",
    "review-pages",
    "v1-review",
    "reviews",
    "pdf-preview",
    "alert-correction",
    "paper-research",
}

JUNK_RUNTIME_DIR_GLOBS = (
    "live-operation-*",
    "persistent-operation-*",
    "ui-core-*",
    "*-validation*",
    "*-review*",
)

JUNK_RUNTIME_FILE_GLOBS = (
    "*.png",
    "theme-demo.*",
    "paper-fixture-before-*.sqlite3",
    "media-rss-probe.xml",
    "product-tests.log",
    "research-server.*.log",
    "access-check*.json",
    "business-intelligence-*.json",
    "business-replay-*.json",
    "classification-recovery-*.json",
    "current-env-access.json",
    "experimental-replay-check.json",
    "gemini-*-2026-*.json",
    "gemini-model-availability.json",
    "gemma-*.json",
    "groq-*.json",
    "live-after-restart.json",
    "live-before-restart.json",
    "phase4-replay-check.json",
)

PROTECTED_INFERENCE_FILES = {"quota-state.json", "live-priority.json"}


def _safe_move(src: Path, dst_dir: Path, manifest: list[dict]) -> int:
    dst_dir.mkdir(parents=True, exist_ok=True)
    target = dst_dir / src.name
    if target.exists():
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        target = dst_dir / f"{src.stem}_{stamp}{src.suffix}"
    size = (
        sum(f.stat().st_size for f in src.rglob("*") if f.is_file())
        if src.is_dir()
        else src.stat().st_size
    )
    shutil.move(str(src), str(target))
    manifest.append({
        "moved_at": datetime.now(timezone.utc).isoformat(),
        "source": str(src),
        "destination": str(target),
        "bytes": size,
        "kind": "dir" if target.is_dir() else "file",
    })
    return size


def sweep_junk(
    *,
    root: Path | None = None,
    stale_hours: float = 24.0,
    max_temp_files: int | None = None,
) -> dict:
    """Move non-essential past clutter and stale temporary files into junk/ without touching live DBs."""
    base = Path(root) if root is not None else ROOT
    runtime = base / "runtime"
    junk = base / "junk"
    junk.mkdir(parents=True, exist_ok=True)
    if not runtime.exists():
        return {"moved_items": 0, "moved_bytes": 0, "junk_dir": str(junk)}

    now = time.time()
    cutoff = now - stale_hours * 3600
    manifest: list[dict] = []
    total_bytes = 0

    # 1. Move one-off historical clutter dirs & probe/screenshot files in runtime/
    for entry in sorted(runtime.iterdir()):
        name = entry.name
        if name in PROTECTED_RUNTIME or name.startswith("collector-") or name.endswith((".lock", "-wal", "-shm")):
            continue
        matched = False
        if entry.is_dir():
            if name in JUNK_RUNTIME_DIRS or any(fnmatch.fnmatch(name, pat) for pat in JUNK_RUNTIME_DIR_GLOBS):
                matched = True
        else:
            if any(fnmatch.fnmatch(name, pat) for pat in JUNK_RUNTIME_FILE_GLOBS):
                matched = True
        if matched:
            try:
                total_bytes += _safe_move(entry, junk / "runtime-archive", manifest)
            except OSError:
                pass

    # 2. Move stale >stale_hours per-event scratch files in runtime/live-research/ and sessions/
    moved_temp = 0
    for sub, dest_sub in ((runtime / "live-research", junk / "live-research"),
                          (runtime / "live-research" / "sessions", junk / "live-research" / "sessions")):
        if not sub.is_dir():
            continue
        for f in sorted(sub.glob("*.json")):
            if max_temp_files is not None and moved_temp >= max_temp_files:
                break
            try:
                if f.stat().st_mtime < cutoff:
                    total_bytes += _safe_move(f, dest_sub, manifest)
                    moved_temp += 1
            except OSError:
                pass

    # 3. Move stale >stale_hours per-call JSON logs in runtime/inference/gemini/ (already persisted in router.sqlite3)
    gemini_dir = runtime / "inference" / "gemini"
    if gemini_dir.is_dir():
        for f in sorted(gemini_dir.glob("*.json")):
            if f.name in PROTECTED_INFERENCE_FILES:
                continue
            if max_temp_files is not None and moved_temp >= max_temp_files:
                break
            try:
                if f.stat().st_mtime < cutoff:
                    total_bytes += _safe_move(f, junk / "inference-logs", manifest)
                    moved_temp += 1
            except OSError:
                pass

    if manifest:
        with (junk / "manifest.jsonl").open("a", encoding="utf-8") as fh:
            for row in manifest:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    return {
        "moved_at": datetime.now(timezone.utc).isoformat(),
        "moved_items": len(manifest),
        "moved_mb": round(total_bytes / (1024 ** 2), 2),
        "junk_dir": str(junk),
    }


def verify_junk(*, root: Path | None = None) -> dict:
    """Evaluate every item in junk/ against protected folders and live SQLite databases."""
    import sqlite3
    base = Path(root) if root is not None else ROOT
    junk = base / "junk"
    runtime = base / "runtime"
    mf = junk / "manifest.jsonl"
    summary = {
        "junk_exists": junk.exists(),
        "manifest_records": 0,
        "code_or_doc_or_research_moved": [],
        "inference_logs_total": 0,
        "inference_logs_backed_by_router_db": 0,
        "live_research_total": 0,
        "live_research_backed_by_live_db": 0,
        "runtime_archive_items": [],
        "safe_to_delete_after_review": False,
    }
    if not junk.exists():
        return summary
    if mf.exists():
        for ln in mf.read_text(encoding="utf-8", errors="ignore").splitlines():
            if not ln.strip():
                continue
            rec = json.loads(ln)
            summary["manifest_records"] += 1
            src = str(rec.get("source", "")).replace("\\", "/")
            rel = src.split("signaldesk/", 1)[-1] if "signaldesk/" in src else src
            ext = Path(rel).suffix.lower()
            if any(rel.startswith(p) for p in ("server/", "src/", "tools/", "tests/", "docs/", "research/")) or ext in (".py", ".jsx", ".js", ".md"):
                summary["code_or_doc_or_research_moved"].append(rel)

    # 1. Cross-check junk/inference-logs/*.json against router.sqlite3
    inf_dir = junk / "inference-logs"
    router_db = runtime / "inference" / "gemini" / "router.sqlite3"
    if inf_dir.is_dir():
        inf_files = list(inf_dir.glob("*.json"))
        summary["inference_logs_total"] = len(inf_files)
        if router_db.exists() and inf_files:
            conn = sqlite3.connect(f"file:{router_db}?mode=ro", uri=True)
            known_ids = {r[0] for r in conn.execute("SELECT id FROM calls").fetchall()}
            conn.close()
            summary["inference_logs_backed_by_router_db"] = sum(
                1 for f in inf_files if f.stem.split("_")[0] in known_ids
            )

    # 2. Cross-check junk/live-research/*.json against live-paper.sqlite3
    lr_dir = junk / "live-research"
    live_db = runtime / "live-paper.sqlite3"
    if lr_dir.is_dir():
        lr_files = [f for f in lr_dir.glob("*.json")]
        summary["live_research_total"] = len(lr_files)
        if live_db.exists() and lr_files:
            conn = sqlite3.connect(f"file:{live_db}?mode=ro", uri=True)
            known_ev = {r[0] for r in conn.execute("SELECT id FROM live_news").fetchall()}
            conn.close()
            summary["live_research_backed_by_live_db"] = sum(
                1 for f in lr_files if f.stem.split("_")[0] in known_ev
            )

    # 3. Inventory runtime-archive items (one-off validation snapshots/probes)
    ra_dir = junk / "runtime-archive"
    if ra_dir.is_dir():
        for entry in sorted(ra_dir.iterdir()):
            sz = sum(f.stat().st_size for f in entry.rglob("*") if f.is_file()) if entry.is_dir() else entry.stat().st_size
            summary["runtime_archive_items"].append({
                "name": entry.name,
                "kind": "dir" if entry.is_dir() else "file",
                "mb": round(sz / (1024 ** 2), 2),
            })

    summary["safe_to_delete_after_review"] = (
        len(summary["code_or_doc_or_research_moved"]) == 0
        and summary["inference_logs_backed_by_router_db"] == summary["inference_logs_total"]
        and summary["live_research_backed_by_live_db"] == summary["live_research_total"]
    )
    return summary


def restore_from_junk(name_or_substring: str, *, root: Path | None = None) -> list[dict]:
    """Restore any item matching name_or_substring back to its original path from manifest.jsonl."""
    base = Path(root) if root is not None else ROOT
    mf = base / "junk" / "manifest.jsonl"
    restored = []
    if not mf.exists():
        return restored
    for ln in mf.read_text(encoding="utf-8", errors="ignore").splitlines():
        if not ln.strip():
            continue
        rec = json.loads(ln)
        dst = Path(rec["destination"])
        src = Path(rec["source"])
        if name_or_substring in dst.name or name_or_substring in str(src):
            if dst.exists() and not src.exists():
                src.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(dst), str(src))
                restored.append({"restored_from": str(dst), "restored_to": str(src)})
    return restored


def main():
    parser = argparse.ArgumentParser(description="Move unnecessary runtime clutter and stale temp files into junk/.")
    parser.add_argument("--stale-hours", type=float, default=24.0, help="Age threshold in hours for stale temp files (default: 24)")
    parser.add_argument("--max-temp-files", type=int, default=None, help="Optional cap on temp files moved in one pass")
    parser.add_argument("--verify", action="store_true", help="Audit junk/ against protected dirs and live SQLite DBs")
    parser.add_argument("--restore", type=str, default=None, help="Restore matching item(s) from junk/ back to original path")
    args = parser.parse_args()
    if args.verify:
        print(json.dumps(verify_junk(), indent=2))
    elif args.restore:
        print(json.dumps(restore_from_junk(args.restore), indent=2))
    else:
        print(json.dumps(sweep_junk(stale_hours=args.stale_hours, max_temp_files=args.max_temp_files), indent=2))


if __name__ == "__main__":
    main()
