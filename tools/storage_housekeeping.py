"""Conservative daily storage management with separate DB vs backup growth tracking.

Never deletes production databases, historical research, intelligence memory, credentials,
or collected evidence. Only completed disposable files, expired debug logs, and completed
live-research scratch caches expire.
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import shutil
import sqlite3
import tempfile
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POLICY = {'temporary': 24, 'api-cache': 72, 'inference-cache': 168,
          'failed-downloads': 48, 'logs': 168, 'live-research-cache': 168}
DATABASES = ('live-paper.sqlite3', 'commodity.sqlite3', 'market.sqlite3', 'intelligence-memory.sqlite3')
MIN_FREE_FLOOR_BYTES = 3 * 1024 * 1024 * 1024


def _stamp():
    return datetime.now(timezone.utc).isoformat()


def _audit(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a', encoding='utf-8') as log:
        log.write(json.dumps({'at': _stamp(), **record}, sort_keys=True) + '\n')


def _tree_bytes(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    if not path.exists():
        return 0
    return sum(p.stat().st_size for p in path.rglob('*') if p.is_file())


def load_policy(root: Path) -> dict:
    path = Path(root) / 'runtime/storage-policy.json'
    if not path.is_file():
        return {}
    value = json.loads(path.read_text(encoding='utf-8'))
    allowed = set(POLICY) | {'warning_pct', 'critical_pct'}
    if not isinstance(value, dict) or set(value) - allowed:
        raise ValueError('Storage policy contains unknown settings')
    if any(not isinstance(v, (int, float)) or v < 1 or v > 365 * 24 for k, v in value.items() if k in POLICY):
        raise ValueError('Storage retention must be 1 hour to 1 year')
    if any(not isinstance(value[k], (int, float)) or not 1 <= value[k] <= 99
           for k in ('warning_pct', 'critical_pct') if k in value):
        raise ValueError('Storage thresholds must be percentages from 1 to 99')
    if value.get('critical_pct', 90) < value.get('warning_pct', 80):
        raise ValueError('Critical threshold below warning')
    return value


def storage_breakdown(root: Path = ROOT, backups_dir: Path | None = None) -> dict:
    """Measure live databases separately from deployment backups, auto backups, and caches."""
    root = Path(root).resolve()
    runtime = root / 'runtime'
    db_files = {}
    db_total = 0
    if runtime.is_dir():
        for p in sorted(runtime.rglob('*.sqlite3')):
            if not p.is_file():
                continue
            rel = p.relative_to(root).as_posix()
            sz = p.stat().st_size
            for suf in ('-wal', '-shm'):
                side = p.with_name(p.name + suf)
                if side.is_file():
                    sz += side.stat().st_size
            db_files[rel] = sz
            db_total += sz
    root_db = root / 'signaldesk.sqlite3'
    if root_db.is_file():
        sz = root_db.stat().st_size
        db_files['signaldesk.sqlite3'] = sz
        db_total += sz

    auto_backup_bytes = _tree_bytes(runtime / 'backups/auto')
    retention_status_path = runtime / 'backup-retention-status.json'
    retention_status = None
    deploy_backup_bytes = None
    if retention_status_path.is_file():
        try:
            retention_status = json.loads(retention_status_path.read_text(encoding='utf-8'))
            deploy_backup_bytes = (retention_status.get('after') or {}).get('backup_bytes')
        except (OSError, ValueError):
            retention_status = None
    if deploy_backup_bytes is None and backups_dir and Path(backups_dir).is_dir():
        try:
            deploy_backup_bytes = _tree_bytes(Path(backups_dir))
        except PermissionError:
            deploy_backup_bytes = None

    cache_bytes = (
        _tree_bytes(runtime / 'live-research')
        + _tree_bytes(runtime / 'disposable')
        + _tree_bytes(runtime / 'logs')
    )
    return {
        'databases_bytes': db_total,
        'databases_by_file': db_files,
        'deployment_backups_bytes': deploy_backup_bytes,
        'auto_backups_bytes': auto_backup_bytes,
        'backups_total_bytes': (deploy_backup_bytes or 0) + auto_backup_bytes,
        'runtime_caches_bytes': cache_bytes,
        'backup_retention_status': retention_status,
    }


def _rate_per_day(points: list[dict], field: str) -> dict:
    valid = [p for p in points if isinstance(p.get('epoch'), (int, float))
             and isinstance(p.get(field), int)]
    if len(valid) < 3 or valid[-1]['epoch'] - valid[0]['epoch'] < 3 * 86400:
        return {'status': 'insufficient_stable_history', 'samples': len(valid)}
    days = (valid[-1]['epoch'] - valid[0]['epoch']) / 86400
    delta = (valid[-1][field] - valid[0][field]) / days
    return {'status': 'measured', 'samples': len(valid), 'bytes_per_day': round(delta),
            'window_days': round(days, 2)}


def _forecast(root: Path, used: int, now: float, *,
              databases_bytes: int | None = None, backups_bytes: int | None = None,
              free_bytes: int | None = None, record: bool = False) -> dict:
    path = Path(root) / 'runtime/housekeeping-history.jsonl'
    points = []
    if path.is_file():
        for line in path.read_text(encoding='utf-8').splitlines()[-60:]:
            try:
                points.append(json.loads(line))
            except ValueError:
                continue
    sample = {'epoch': now, 'disk_used_bytes': used}
    if databases_bytes is not None:
        sample['databases_bytes'] = int(databases_bytes)
    if backups_bytes is not None:
        sample['backups_bytes'] = int(backups_bytes)
    if free_bytes is not None:
        sample['disk_free_bytes'] = int(free_bytes)
    points.append(sample)
    if record:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(sample, sort_keys=True) + '\n')

    total_rate = _rate_per_day(points, 'disk_used_bytes')
    db_rate = _rate_per_day(points, 'databases_bytes')
    backup_rate = _rate_per_day(points, 'backups_bytes')
    projected_days = None
    if db_rate.get('status') == 'measured' and db_rate.get('bytes_per_day', 0) > 0 and free_bytes is not None:
        headroom = max(0, free_bytes - MIN_FREE_FLOOR_BYTES)
        projected_days = round(headroom / db_rate['bytes_per_day'], 1)
    return {
        **total_rate,
        'database_growth': db_rate,
        'backup_growth': backup_rate,
        'projected_days_to_3gb_floor': projected_days,
    }


def _active_job_event_ids(root: Path) -> set[str]:
    live_db = root / 'runtime/live-paper.sqlite3'
    if not live_db.is_file() or live_db.stat().st_size == 0:
        return set()
    try:
        with closing(sqlite3.connect(live_db.resolve().as_uri() + '?mode=ro', uri=True, timeout=2)) as db:
            rows = db.execute("SELECT DISTINCT event_id FROM live_jobs WHERE state IN ('pending','running')").fetchall()
            return {r[0] for r in rows if r and r[0]}
    except sqlite3.Error:
        return set()


def inspect(root: Path = ROOT, *, now: float | None = None, policy: dict | None = None,
            backups_dir: Path | None = None) -> dict:
    root = Path(root).resolve()
    runtime = root / 'runtime'
    now = time.time() if now is None else now
    policy = {**POLICY, **({**load_policy(root), **(policy or {})})}
    candidates = []
    disposable = runtime / 'disposable'
    for kind in ('temporary', 'api-cache', 'inference-cache', 'failed-downloads'):
        folder = disposable / kind
        if not folder.is_dir():
            continue
        for path in folder.iterdir():
            if not path.is_file() or path.suffix == '.done' or path.is_symlink():
                continue
            marker = path.with_name(path.name + '.done')
            if not marker.is_file() or marker.is_symlink():
                continue
            try:
                completion = json.loads(marker.read_text(encoding='utf-8'))
            except (ValueError, OSError):
                continue
            if completion.get('downstream_complete') is not True:
                continue
            if now - max(path.stat().st_mtime, marker.stat().st_mtime) < policy[kind] * 3600:
                continue
            candidates.append({'path': str(path), 'marker': str(marker), 'bytes': path.stat().st_size,
                               'kind': kind, 'reason': 'completed_disposable_expired'})
    logs = runtime / 'logs'
    if logs.is_dir():
        for path in logs.iterdir():
            if (path.is_file() and not path.is_symlink() and path.suffix == '.log' and
                    now - path.stat().st_mtime >= policy['logs'] * 3600):
                candidates.append({'path': str(path), 'bytes': path.stat().st_size,
                                   'kind': 'logs', 'reason': 'debug_log_expired'})

    # Completed live-research scratch JSONs & session caches older than live-research-cache hours
    lr_dir = runtime / 'live-research'
    if lr_dir.is_dir():
        active_ids = _active_job_event_ids(root)
        max_age_s = policy['live-research-cache'] * 3600
        for sub in (lr_dir, lr_dir / 'sessions'):
            if not sub.is_dir():
                continue
            for path in sub.iterdir():
                if not path.is_file() or path.is_symlink() or path.suffix != '.json':
                    continue
                if path.stem in active_ids:
                    continue
                if now - path.stat().st_mtime >= max_age_s:
                    candidates.append({'path': str(path), 'bytes': path.stat().st_size,
                                       'kind': 'live-research-cache',
                                       'reason': 'completed_live_research_cache_expired'})

    usage = shutil.disk_usage(root)
    breakdown = storage_breakdown(root, backups_dir=backups_dir)
    return {'as_of': _stamp(), 'root': str(root), 'disk_total_bytes': usage.total,
            'disk_used_bytes': usage.used, 'disk_free_bytes': usage.free,
            'disk_utilization_pct': round(usage.used / usage.total * 100, 2),
            'storage_breakdown': breakdown,
            'candidates': candidates, 'reclaimable_bytes': sum(row['bytes'] for row in candidates),
            'growth_forecast': _forecast(
                root, usage.used, now,
                databases_bytes=breakdown['databases_bytes'],
                backups_bytes=breakdown['backups_total_bytes'],
                free_bytes=usage.free,
            )}


def run(root: Path = ROOT, *, delete=False, policy: dict | None = None,
        warning_pct=80, critical_pct=90, backups_dir: Path | None = None) -> dict:
    root = Path(root).resolve()
    settings = {**load_policy(root), **(policy or {})}
    warning_pct = settings.get('warning_pct', warning_pct)
    critical_pct = settings.get('critical_pct', critical_pct)
    report = inspect(root, policy=settings, backups_dir=backups_dir)
    report['warning'] = report['disk_utilization_pct'] >= warning_pct
    report['critical'] = report['disk_utilization_pct'] >= critical_pct
    report['deleted_bytes'] = 0
    report['deleted_files'] = 0
    if not delete:
        return report
    audit = root / 'runtime/housekeeping-audit.jsonl'
    active_ids = _active_job_event_ids(root)
    for row in report['candidates']:
        path = Path(row['path'])
        marker = Path(row['marker']) if row.get('marker') else None
        kind = row['kind']
        if kind == 'live-research-cache':
            allowed_parents = {(root / 'runtime/live-research').resolve(),
                               (root / 'runtime/live-research/sessions').resolve()}
            if path.parent.resolve() not in allowed_parents or not path.is_file() or path.is_symlink() or path.suffix != '.json':
                continue
            if path.stem in active_ids:
                continue
        else:
            base = (root / 'runtime/disposable' / kind) if marker else (root / 'runtime/logs')
            if path.parent.resolve() != base.resolve() or not path.is_file() or path.is_symlink():
                continue
            if marker and (not marker.is_file() or marker.is_symlink() or
                           json.loads(marker.read_text(encoding='utf-8')).get('downstream_complete') is not True):
                continue
        size = path.stat().st_size
        path.unlink()
        if marker:
            marker.unlink()
        _audit(audit, {'action': 'delete', 'path': str(path.relative_to(root)),
                       'bytes': size, 'reason': row['reason']})
        report['deleted_bytes'] += size
        report['deleted_files'] += 1
    post_usage = shutil.disk_usage(root)
    post_breakdown = storage_breakdown(root, backups_dir=backups_dir)
    report['disk_free_bytes'] = post_usage.free
    report['disk_used_bytes'] = post_usage.used
    report['disk_utilization_pct'] = round(post_usage.used / post_usage.total * 100, 2)
    report['storage_breakdown'] = post_breakdown
    report['growth_forecast'] = _forecast(
        root, post_usage.used, time.time(),
        databases_bytes=post_breakdown['databases_bytes'],
        backups_bytes=post_breakdown['backups_total_bytes'],
        free_bytes=post_usage.free,
        record=True,
    )
    return report


def backup_small_databases(root: Path = ROOT, *, retain=7) -> dict:
    """Consistent gzip backups, never replacing originals; no automatic large-DB copy."""
    root = Path(root).resolve()
    runtime = root / 'runtime'
    target = runtime / 'backups/auto'
    target.mkdir(parents=True, exist_ok=True)
    made = []
    for name in DATABASES:
        source = runtime / name
        if not source.is_file():
            continue
        with tempfile.TemporaryDirectory(prefix='signaldesk-sqlite-backup-', dir=target) as tmp:
            copy = Path(tmp) / name
            with closing(sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True)) as original:
                with closing(sqlite3.connect(copy)) as dest:
                    original.backup(dest)
                    if dest.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                        raise RuntimeError('Backup integrity check failed: ' + name)
            output = target / (name + '.' + datetime.now(timezone.utc).strftime('%Y%m%d') + '.gz')
            pending = output.with_suffix('.tmp')
            with copy.open('rb') as read, gzip.open(pending, 'wb', compresslevel=6) as write:
                shutil.copyfileobj(read, write)
            os.replace(pending, output)
            made.append(str(output.relative_to(root)))
        archives = sorted(target.glob(name + '.*.gz'))
        for old in archives[:-retain]:
            old.unlink()
            _audit(runtime / 'housekeeping-audit.jsonl', {'action': 'rotate_backup',
                   'path': str(old.relative_to(root)), 'reason': 'backup_retention'})
    return {'created': made}


def database_maintenance(root: Path = ROOT) -> dict:
    """PASSIVE checkpoint only; VACUUM requires explicit operator downtime."""
    result = {}
    for name in DATABASES:
        path = Path(root) / 'runtime' / name
        if not path.is_file():
            continue
        try:
            with closing(sqlite3.connect(path, timeout=2)) as db:
                result[name] = {'passive_checkpoint': list(db.execute('PRAGMA wal_checkpoint(PASSIVE)').fetchone())}
        except sqlite3.Error as exc:
            result[name] = {'error_category': type(exc).__name__}
    return result


def prune_epc_raw_artifacts(
    root: Path = ROOT,
    *,
    routine_days: int = 7,
    extracted_days: int | None = None,
    delete: bool = False,
) -> dict:
    """Replace ONLY exclusively routine filtered/suppressed raw blobs with compact JSON stubs.

    CRITICAL SAFETY INVARIANT:
    NEVER deletes or stubs raw source documents referenced by ANY meaningful investigation,
    fact, claim, economic analysis, prospective assessment (non-filtered), prospective
    outcome, delivered/queued alert, Engine 2 shadow result, or Engine 3 memory source!
    A URL + hash alone cannot reconstruct a deleted document if the original source disappears.
    (``extracted_days`` is accepted solely for backward CLI compatibility and ignored.)
    """
    from datetime import timedelta
    del extracted_days  # Intentionally ignored: never prune meaningful investigation evidence!
    root = Path(root).resolve()
    epc = root / 'runtime/historical/epc.sqlite3'
    live = root / 'runtime/live-paper.sqlite3'
    mem = root / 'runtime/intelligence-memory.sqlite3'
    if not epc.is_file():
        return {'status': 'missing_epc_db', 'candidates': 0, 'reclaimable_bytes': 0, 'pruned': 0, 'pruned_bytes': 0}

    now_dt = datetime.now(timezone.utc)
    routine_cutoff = (now_dt - timedelta(days=routine_days)).isoformat()

    filtered_sids: set[str] = set()
    protected_sids: set[str] = set()
    protected_shas: set[str] = set()

    _FILTERED_DECISIONS = (
        'filtered', 'filtered_administrative', 'filtered_local_ml_routine',
        'filtered_technical_commentary', 'trading_window_closure',
    )

    if live.is_file():
        try:
            with closing(sqlite3.connect(live.resolve().as_uri() + '?mode=ro', uri=True, timeout=5)) as ldb:
                for (sid,) in ldb.execute(
                    """SELECT json_extract(payload, '$.document_source_id')
                       FROM live_news
                       WHERE (status LIKE 'filtered_%' OR json_extract(payload, '$.importance.decision') = 'suppress')
                         AND acquired_at < ?
                         AND json_extract(payload, '$.document_source_id') IS NOT NULL""",
                    (routine_cutoff,),
                ):
                    filtered_sids.add(str(sid))
                # Protect EVERY document linked to delivered/queued alerts or Engine 2 shadow records
                if ldb.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='live_alerts'").fetchone():
                    for (sid,) in ldb.execute(
                        """SELECT DISTINCT json_extract(n.payload, '$.document_source_id')
                           FROM live_alerts a
                           JOIN live_news n ON n.id = a.event_id
                           WHERE json_extract(n.payload, '$.document_source_id') IS NOT NULL"""
                    ):
                        protected_sids.add(str(sid))
                if ldb.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='engine2_shadow_results'").fetchone():
                    for (sid,) in ldb.execute(
                        """SELECT DISTINCT json_extract(n.payload, '$.document_source_id')
                           FROM engine2_shadow_results s
                           JOIN live_news n ON n.id = s.event_id
                           WHERE json_extract(n.payload, '$.document_source_id') IS NOT NULL"""
                    ):
                        protected_sids.add(str(sid))
        except sqlite3.Error:
            pass

    if mem.is_file():
        try:
            with closing(sqlite3.connect(mem.resolve().as_uri() + '?mode=ro', uri=True, timeout=5)) as mdb:
                if mdb.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='memory_sources'").fetchone():
                    for (sha,) in mdb.execute("SELECT DISTINCT sha256 FROM memory_sources WHERE sha256 IS NOT NULL"):
                        protected_shas.add(str(sha))
        except sqlite3.Error:
            pass

    candidates: list[tuple[str, str, int, str]] = []
    with closing(sqlite3.connect(epc.resolve().as_uri() + '?mode=ro', uri=True, timeout=10)) as rdb:
        has_art = rdb.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='research_artifacts'").fetchone()
        if not has_art:
            return {'status': 'missing_tables', 'candidates': 0, 'reclaimable_bytes': 0, 'pruned': 0, 'pruned_bytes': 0}

        # Protect ALL sources referenced by facts, claims, economic analyses, outcomes, or non-filtered assessments!
        for tbl in ('research_generated_claims', 'research_facts', 'research_economic_analyses'):
            if rdb.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tbl,)).fetchone():
                col = 'source_id' if tbl == 'research_generated_claims' else (
                    "json_extract(payload,'$.source_id')" if tbl == 'research_facts'
                    else "json_extract(payload,'$.event_source.source_id')"
                )
                for (sid,) in rdb.execute(f'SELECT DISTINCT {col} FROM {tbl} WHERE {col} IS NOT NULL'):
                    protected_sids.add(str(sid))
                if tbl == 'research_economic_analyses':
                    for (sha,) in rdb.execute(
                        "SELECT DISTINCT json_extract(payload,'$.event_source.source_sha256') FROM research_economic_analyses WHERE json_extract(payload,'$.event_source.source_sha256') IS NOT NULL"
                    ):
                        protected_shas.add(str(sha))

        if rdb.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='research_prospective_assessments'").fetchone():
            ph = ','.join('?' for _ in _FILTERED_DECISIONS)
            for (sid, sha) in rdb.execute(
                f"""SELECT DISTINCT json_extract(payload, '$.original_news.document_source_id'),
                                   json_extract(payload, '$.analysis.event_source.source_sha256')
                    FROM research_prospective_assessments
                    WHERE COALESCE(json_extract(payload, '$.decision'), '') NOT IN ({ph})
                       OR json_extract(payload, '$.analysis') IS NOT NULL""",
                _FILTERED_DECISIONS,
            ):
                if sid:
                    protected_sids.add(str(sid))
                if sha:
                    protected_shas.add(str(sha))
            if rdb.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='research_prospective_outcomes'").fetchone():
                for (sid, sha) in rdb.execute(
                    """SELECT DISTINCT json_extract(a.payload, '$.original_news.document_source_id'),
                                       json_extract(a.payload, '$.analysis.event_source.source_sha256')
                       FROM research_prospective_outcomes o
                       JOIN research_prospective_assessments a ON a.id = o.assessment_id"""
                ):
                    if sid:
                        protected_sids.add(str(sid))
                    if sha:
                        protected_shas.add(str(sha))

        # Only touch artifacts referenced EXCLUSIVELY by prospective_official_document sources
        non_doc_shas = {
            r[0] for r in rdb.execute(
                "SELECT DISTINCT sha256 FROM research_sources WHERE kind != 'prospective_official_document'"
            )
        }
        protected_shas.update(non_doc_shas)
        if protected_sids:
            sid_list = sorted(protected_sids)
            for i in range(0, len(sid_list), 200):
                chunk = sid_list[i:i + 200]
                ph = ','.join('?' for _ in chunk)
                for (sha,) in rdb.execute(f'SELECT DISTINCT sha256 FROM research_sources WHERE id IN ({ph})', tuple(chunk)):
                    if sha:
                        protected_shas.add(str(sha))

        rows = rdb.execute(
            """SELECT s.id, s.sha256, s.url, json_extract(s.metadata, '$.collected_at') AS collected_at,
                      length(a.content) AS sz, a.content_type
               FROM research_sources s
               JOIN research_artifacts a ON a.sha256 = s.sha256
               WHERE s.kind = 'prospective_official_document'
                 AND a.content_type != 'application/vnd.signaldesk.pruned-stub+json'
                 AND length(a.content) > 512"""
        ).fetchall()

        seen_shas: set[str] = set()
        for sid, sha, url, _collected_at, sz, _ctype in rows:
            if sha in protected_shas or sid in protected_sids or sha in seen_shas:
                continue
            if sid in filtered_sids:
                seen_shas.add(sha)
                candidates.append((sha, url or '', int(sz or 0), 'filtered_routine_binary_older_than_retention'))

    reclaimable = sum(c[2] for c in candidates)
    out = {
        'status': 'dry_run' if not delete else 'pruned',
        'candidates': len(candidates),
        'reclaimable_bytes': reclaimable,
        'pruned': 0,
        'pruned_bytes': 0,
        'routine_days': routine_days,
        'protected_sources_count': len(protected_sids),
        'protected_shas_count': len(protected_shas),
    }
    if not delete or not candidates:
        return out

    pruned_at = _stamp()
    with closing(sqlite3.connect(epc, timeout=20)) as rdb:
        for sha, url, sz, reason in candidates:
            stub = json.dumps({
                'pruned_raw_binary': True,
                'original_sha256': sha,
                'url': url,
                'original_bytes': sz,
                'reason': reason,
                'pruned_at': pruned_at,
            }, sort_keys=True).encode('utf-8')
            cur = rdb.execute(
                "UPDATE research_artifacts SET content=?, content_type='application/vnd.signaldesk.pruned-stub+json' WHERE sha256=? AND content_type!='application/vnd.signaldesk.pruned-stub+json'",
                (stub, sha),
            )
            if cur.rowcount:
                out['pruned'] += 1
                out['pruned_bytes'] += max(0, sz - len(stub))
        rdb.commit()
    _audit(root / 'runtime/housekeeping-audit.jsonl', {'action': 'prune_epc_raw_artifacts', **out})
    return out


def prune_router_history(root: Path = ROOT, *, keep_days: int = 14, delete: bool = False) -> dict:
    """Compact raw JSON prompt/response blobs in router.sqlite3 older than ``keep_days``."""
    router_db = Path(root).resolve() / 'runtime/inference/gemini/router.sqlite3'
    if not router_db.is_file():
        return {'status': 'missing_router_db', 'candidates': 0, 'pruned': 0, 'reclaimed_bytes': 0}
    cutoff = time.time() - keep_days * 86400
    with closing(sqlite3.connect(router_db, timeout=15)) as db:
        has_calls = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='calls'").fetchone()
        if not has_calls:
            return {'status': 'missing_tables', 'candidates': 0, 'pruned': 0, 'reclaimed_bytes': 0}
        c_row = db.execute(
            "SELECT COUNT(*), COALESCE(SUM(length(result)),0) FROM calls WHERE at < ? AND result IS NOT NULL AND length(result) > 256",
            (cutoff,),
        ).fetchone()
        t_row = db.execute(
            "SELECT COUNT(*), COALESCE(SUM(length(result)),0) FROM tasks WHERE updated < ? AND state IN ('completed','failed') AND result IS NOT NULL AND length(result) > 256",
            (cutoff,),
        ).fetchone()
        reclaim = int(c_row[1] or 0) + int(t_row[1] or 0)
        count = int(c_row[0] or 0) + int(t_row[0] or 0)
        out = {'status': 'dry_run' if not delete else 'pruned', 'candidates': count, 'reclaimable_bytes': reclaim, 'pruned': 0, 'keep_days': keep_days}
        if not delete or count == 0:
            return out
        cur1 = db.execute(
            """UPDATE calls
               SET result = json_object(
                   'pruned_at', ?,
                   'status', json_extract(result, '$.status'),
                   'created_at', json_extract(result, '$.created_at')
               )
               WHERE at < ? AND result IS NOT NULL AND length(result) > 256""",
            (_stamp(), cutoff),
        )
        cur2 = db.execute(
            "UPDATE tasks SET result = NULL WHERE updated < ? AND state IN ('completed','failed') AND result IS NOT NULL AND length(result) > 256",
            (cutoff,),
        )
        db.commit()
        out['pruned'] = cur1.rowcount + cur2.rowcount
    return out


def prune_routine_live_news(root: Path = ROOT, *, keep_days: int = 30, delete: bool = False) -> dict:
    """Remove old filtered_administrative / filtered_local_ml_routine rows from live_news."""
    from datetime import timedelta
    live_db = Path(root).resolve() / 'runtime/live-paper.sqlite3'
    if not live_db.is_file():
        return {'status': 'missing_live_db', 'candidates': 0, 'pruned': 0}
    cutoff = (datetime.now(timezone.utc) - timedelta(days=keep_days)).isoformat()
    with closing(sqlite3.connect(live_db, timeout=15)) as db:
        cnt = db.execute(
            """SELECT COUNT(*) FROM live_news
               WHERE status IN ('filtered_administrative','filtered_local_ml_routine','filtered_technical_commentary')
                 AND acquired_at < ?
                 AND id NOT IN (SELECT event_id FROM live_alerts)""",
            (cutoff,),
        ).fetchone()[0]
        out = {'status': 'dry_run' if not delete else 'pruned', 'candidates': int(cnt), 'pruned': 0, 'keep_days': keep_days}
        if not delete or not cnt:
            return out
        cur = db.execute(
            """DELETE FROM live_news
               WHERE status IN ('filtered_administrative','filtered_local_ml_routine','filtered_technical_commentary')
                 AND acquired_at < ?
                 AND id NOT IN (SELECT event_id FROM live_alerts)""",
            (cutoff,),
        )
        db.commit()
        out['pruned'] = cur.rowcount
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true', help='Delete only fully processed disposable files and expired caches')
    parser.add_argument('--tiered-prune', action='store_true', help='Also prune old raw PDF/HTML blobs, router JSON, and routine live_news')
    args = parser.parse_args()
    result = run(delete=args.apply)
    if args.tiered_prune:
        result['tiered_prune'] = {
            'epc_raw_artifacts': prune_epc_raw_artifacts(delete=args.apply),
            'router_history': prune_router_history(delete=args.apply),
            'routine_live_news': prune_routine_live_news(delete=args.apply),
        }
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
