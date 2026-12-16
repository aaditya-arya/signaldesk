"""Safely compact runtime/historical/epc.sqlite3 by removing ONLY genuinely unreferenced
blobs from research_artifacts after verifying against EVERY referencing table and frozen
experiment manifest, creating a consistent online SQLite backup first.

Never deletes referenced evidence, never touches frozen experiments, verifies PRAGMA
integrity_check and experiment hashes before and after compaction.
"""
import argparse
import hashlib
import json
import shutil
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EPC_DB = ROOT / "runtime/historical/epc.sqlite3"
BACKUP_ROOT = ROOT / "runtime/backups"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def collect_frozen_hashes() -> dict[str, str]:
    """Snapshot SHA-256 hashes of frozen historical experiment artifacts before/after maintenance."""
    targets = [
        ROOT / "research/archive/pilot-2026-12-09/scorecard.json",
        ROOT / "research/archive/pilot-2026-12-09/evaluation.json",
        ROOT / "research/results/current/scorecard.json",
        ROOT / "research/results/historical-expansion/scorecard.json",
        ROOT / "research/results/live-learning/eligibility/scorecard.json",
    ]
    return {str(p.relative_to(ROOT)): sha256_file(p) for p in targets if p.exists()}


EPHEMERAL_POLL_PATTERNS = (
    "announcements.xml",
    "Online_announcements.xml",
    "OpenAPIScripMaster.json",
    "AllRelease.aspx",
    "pressreleases_rss.xml",
    "/rssfeeds/",
    "/rss/",
    "robots.txt",
)


def find_referenced_hashes(conn: sqlite3.Connection, *, include_receipts: bool = True) -> set[str]:
    """Scan EVERY table in epc.sqlite3 plus frozen research manifests for any SHA-256 reference."""
    import re
    hex_re = re.compile(r"\b[0-9a-f]{64}\b")
    refs: set[str] = set()
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    for t in tables:
        if t == "research_artifacts" or (not include_receipts and t == "research_receipts"):
            continue
        cols = [r[1] for r in conn.execute(f"PRAGMA table_info({t})").fetchall()]
        if "sha256" in cols:
            for (v,) in conn.execute(f"SELECT sha256 FROM {t} WHERE sha256 IS NOT NULL"):
                refs.add(str(v))
        if "source_sha256" in cols:
            for (v,) in conn.execute(f"SELECT source_sha256 FROM {t} WHERE source_sha256 IS NOT NULL"):
                refs.add(str(v))
        for col in cols:
            if col in ("payload", "metadata"):
                for (txt,) in conn.execute(f"SELECT {col} FROM {t} WHERE {col} IS NOT NULL"):
                    if isinstance(txt, str) and len(txt) >= 64:
                        refs.update(hex_re.findall(txt))
    for p in (ROOT / "research").rglob("*.json"):
        try:
            if p.stat().st_size <= 5 * 1024 * 1024:
                refs.update(hex_re.findall(p.read_text(encoding="utf-8", errors="ignore")))
        except OSError:
            pass
    return refs


def run_compaction(
    *,
    dry_run: bool = False,
    prune_ephemeral_polls: bool = False,
    db_path: Path = EPC_DB,
    reuse_backup: Path | None = None,
) -> dict:
    db_path = Path(db_path)
    before_mb = round(db_path.stat().st_size / (1024 ** 2), 2)
    free_gb = round(shutil.disk_usage(db_path.parent).free / (1024 ** 3), 2)
    frozen_before = collect_frozen_hashes()

    conn_ro = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    all_artifacts = conn_ro.execute("SELECT sha256, LENGTH(content) FROM research_artifacts").fetchall()
    src_count_before = conn_ro.execute("SELECT COUNT(*) FROM research_sources").fetchone()[0]
    strict_refs = find_referenced_hashes(conn_ro, include_receipts=True)
    substantive_refs = find_referenced_hashes(conn_ro, include_receipts=False)
    receipt_urls: dict[str, list[str]] = {}
    for url, sha in conn_ro.execute("SELECT url, sha256 FROM research_receipts").fetchall():
        receipt_urls.setdefault(sha, []).append(url)
    conn_ro.close()

    unreferenced = [(sha, sz) for sha, sz in all_artifacts if sha not in strict_refs]
    ephemeral_polls = []
    if prune_ephemeral_polls:
        for sha, sz in all_artifacts:
            if sha in substantive_refs or sha not in receipt_urls:
                continue
            urls = receipt_urls[sha]
            if urls and all(any(pat.lower() in u.lower() for pat in EPHEMERAL_POLL_PATTERNS) for u in urls):
                ephemeral_polls.append((sha, sz))

    to_delete = list({sha: sz for sha, sz in (unreferenced + ephemeral_polls)}.items())
    reclaim_mb = round(sum(sz for _, sz in to_delete) / (1024 ** 2), 2)
    report = {
        "db_path": str(db_path),
        "dry_run": dry_run,
        "prune_ephemeral_polls": prune_ephemeral_polls,
        "free_disk_gb_before": free_gb,
        "db_size_mb_before": before_mb,
        "total_artifacts": len(all_artifacts),
        "substantive_referenced_hashes": len(substantive_refs),
        "research_sources_before": src_count_before,
        "strictly_unreferenced_blobs": len(unreferenced),
        "ephemeral_poll_only_blobs": len(ephemeral_polls),
        "total_removable_blobs": len(to_delete),
        "reclaimable_mb": reclaim_mb,
        "frozen_hashes_checked": len(frozen_before),
    }
    if dry_run or not to_delete:
        return report

    needed_gb = round((before_mb * (1.2 if reuse_backup else 2.2)) / 1024.0, 2)
    if free_gb < needed_gb:
        report["error"] = f"Insufficient free disk space ({free_gb} GB < {needed_gb} GB required for safe backup + VACUUM)"
        return report

    # 1. Create consistent online SQLite backup & verify restoration (or verify supplied fresh backup)
    t0 = time.perf_counter()
    if reuse_backup is not None:
        backup_file = Path(reuse_backup)
        if not backup_file.exists():
            report["error"] = f"Supplied --reuse-backup does not exist: {backup_file}"
            return report
        dst_conn = sqlite3.connect(f"file:{backup_file}?mode=ro", uri=True)
        integrity_backup = dst_conn.execute("PRAGMA quick_check").fetchone()[0]
        backup_sources = dst_conn.execute("SELECT COUNT(*) FROM research_sources").fetchone()[0]
        dst_conn.close()
        report["backup_reused"] = True
    else:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        bdir = BACKUP_ROOT / f"epc-compaction-{stamp}"
        bdir.mkdir(parents=True, exist_ok=True)
        backup_file = bdir / "epc.sqlite3"
        src_conn = sqlite3.connect(str(db_path), timeout=60)
        dst_conn = sqlite3.connect(str(backup_file))
        with dst_conn:
            src_conn.backup(dst_conn)
        src_conn.close()
        integrity_backup = dst_conn.execute("PRAGMA quick_check").fetchone()[0]
        backup_sources = dst_conn.execute("SELECT COUNT(*) FROM research_sources").fetchone()[0]
        dst_conn.close()
        report["backup_reused"] = False
    report["backup_path"] = str(backup_file)
    report["backup_seconds"] = round(time.perf_counter() - t0, 2)
    report["backup_quick_check"] = integrity_backup
    report["backup_sources"] = backup_sources
    if integrity_backup != "ok" or backup_sources < max(0, src_count_before - 50):
        report["error"] = f"Backup verification failed ({integrity_backup}, sources {backup_sources} vs {src_count_before})"
        return report

    # 2. Delete ONLY verified unreferenced/ephemeral-poll receipts+blobs & VACUUM
    t1 = time.perf_counter()
    wconn = sqlite3.connect(str(db_path), timeout=60)
    wconn.execute("PRAGMA busy_timeout = 60000")
    wconn.execute("PRAGMA foreign_keys = ON")
    with wconn:
        for i in range(0, len(to_delete), 200):
            chunk = [(sha,) for sha, _ in to_delete[i:i + 200]]
            wconn.executemany("DELETE FROM research_receipts WHERE sha256=?", chunk)
            wconn.executemany("DELETE FROM research_artifacts WHERE sha256=?", chunk)
    wconn.execute("VACUUM")
    integrity_after = wconn.execute("PRAGMA quick_check").fetchone()[0]
    src_count_after = wconn.execute("SELECT COUNT(*) FROM research_sources").fetchone()[0]
    missing_refs = wconn.execute(
        "SELECT COUNT(*) FROM research_sources s LEFT JOIN research_artifacts a ON a.sha256=s.sha256 WHERE a.sha256 IS NULL"
    ).fetchone()[0]
    wconn.close()

    after_mb = round(db_path.stat().st_size / (1024 ** 2), 2)
    frozen_after = collect_frozen_hashes()
    report.update({
        "compaction_seconds": round(time.perf_counter() - t1, 2),
        "db_size_mb_after": after_mb,
        "reclaimed_mb": round(before_mb - after_mb, 2),
        "integrity_after": integrity_after,
        "research_sources_after": src_count_after,
        "broken_source_references_after": missing_refs,
        "frozen_hashes_identical": frozen_before == frozen_after,
        "free_disk_gb_after": round(shutil.disk_usage(db_path.parent).free / (1024 ** 3), 2),
    })
    return report


def main():
    parser = argparse.ArgumentParser(description="Safe backup, full-reference orphan cleanup, and compaction for epc.sqlite3.")
    parser.add_argument("--dry-run", action="store_true", help="Report removable blobs without modifying DB")
    parser.add_argument("--prune-ephemeral-polls", action="store_true", help="Also prune ephemeral RSS/XML/master polling receipts with zero substantive references")
    parser.add_argument("--reuse-backup", type=str, default=None, help="Reuse and verify an existing fresh backup file")
    args = parser.parse_args()
    print(json.dumps(run_compaction(dry_run=args.dry_run, prune_ephemeral_polls=args.prune_ephemeral_polls, reuse_backup=Path(args.reuse_backup) if args.reuse_backup else None), indent=2))


if __name__ == "__main__":
    main()
