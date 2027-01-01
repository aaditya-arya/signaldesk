"""Transactional code-only updater with lossless compressed backups and automatic retention.

Production CLI is deliberately fixed to /opt/signaldesk and systemd. Tests may
instantiate Deployment with temporary roots and a fake service controller.
Never restores a database automatically on normal rollback: additive migrations preserve evidence.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
import zipfile
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from urllib.request import urlopen

ROOT = Path('/opt/signaldesk')
BACKUPS = Path('/opt/signaldesk-backups')
MANAGED_DIRS = ('server', 'tools', 'deploy/linux', 'dist')
REQUIREMENTS = ('requirements.txt', 'requirements-cloud.txt', 'requirements-aws-arm64.txt')
REFERENCES = ('research/universe.json', 'research/model-registry.json',
              'research/experimental-protocol.json', 'research/business-intelligence-study.json',
              'research/runtime-control-reference.json', 'research/verified_entity_aliases.json')
SAFE_SINGLE = set(REQUIREMENTS) | set(REFERENCES) | {
    'deploy/linux/signaldesk.service',
    'deploy/linux/signaldesk-storage-housekeeping.service',
    'deploy/linux/signaldesk-storage-housekeeping.timer',
}
REQUIRED_UPDATE_FILES = {'server/app.py', 'server/live_paper.py', 'server/commodity_outcomes.py',
    'tools/run_live.py', 'deploy/linux/deployment.py', 'deploy/linux/diagnose-readonly.py',
    'deploy/linux/signaldesk.service', 'dist/index.html', 'dist/build-info.json',
    'requirements.txt', 'requirements-cloud.txt', 'research/universe.json',
    'research/model-registry.json', 'server/intelligence_memory.py',
    'server/operating_focus.py', 'server/learning_feedback.py',
    'server/commodity_alerts.py', 'server/product.py'}

DEFAULT_RETAIN_BACKUPS = 2
MIN_POST_DEPLOY_FREE_BYTES = 3 * 1024 * 1024 * 1024  # 3 GiB free floor after deployment
_CHUNK_BYTES = 1024 * 1024


def allowed(name: str) -> bool:
    suffix = PurePosixPath(name).suffix
    return (name in SAFE_SINGLE or
            (name.startswith(('server/', 'tools/')) and suffix == '.py') or
            (name.startswith('deploy/linux/') and suffix in ('.py', '.sh')) or
            (name.startswith('dist/') and suffix in
             ('.html', '.js', '.css', '.json', '.svg', '.png', '.ico', '.woff', '.woff2')) or
            (name.startswith('dist/fonts/') and suffix == '.txt'))


def verify_archive(archive: Path, expected_sha: str) -> tuple[dict, int]:
    if len(expected_sha) != 64 or any(c not in '0123456789abcdef' for c in expected_sha.lower()):
        raise ValueError('Expected SHA-256 must be 64 hex characters')
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    if digest != expected_sha.lower():
        raise ValueError('Archive SHA-256 mismatch')
    with zipfile.ZipFile(archive) as src:
        names = src.namelist()
        if names.count('UPDATE_MANIFEST.json') != 1 or len(names) != len(set(names)):
            raise ValueError('Missing or duplicate archive member')
        manifest = json.loads(src.read('UPDATE_MANIFEST.json'))
        if manifest.get('kind') != 'code_only_update':
            raise ValueError('Wrong update type')
        rows = manifest.get('files') or []
        listed = {r['path']: r for r in rows}
        if len(listed) != len(rows) or set(listed) != set(names) - {'UPDATE_MANIFEST.json'}:
            raise ValueError('Archive and manifest differ')
        if not REQUIRED_UPDATE_FILES <= set(listed):
            raise ValueError('Update is missing required application files')
        total = 0
        for name, row in listed.items():
            path = PurePosixPath(name)
            if name.startswith('/') or '\\' in name or '..' in path.parts or not allowed(name):
                raise ValueError('Unsafe archive path')
            data = src.read(name)
            if len(data) != row['bytes'] or hashlib.sha256(data).hexdigest() != row['sha256']:
                raise ValueError('File checksum mismatch')
            total += len(data)
    return manifest, total


def save_json(path: Path, payload: dict) -> None:
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(payload, sort_keys=True, indent=2) + '\n', encoding='utf-8')
    os.replace(temp, path)


def tree_bytes(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    if not path.exists():
        return 0
    return sum(p.stat().st_size for p in path.rglob('*') if p.is_file())


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as stream:
        while chunk := stream.read(_CHUNK_BYTES):
            h.update(chunk)
    return h.hexdigest()


def _compress_file_lossless(source: Path, dest_gz: Path) -> dict:
    """Losslessly gzip-compress a verified SQLite backup and prove round-trip SHA-256 identity."""
    orig_bytes = source.stat().st_size
    orig_hash = hashlib.sha256()
    tmp_gz = dest_gz.with_name(dest_gz.name + '.tmp')
    tmp_gz.unlink(missing_ok=True)
    try:
        with source.open('rb') as reader, gzip.open(tmp_gz, 'wb', compresslevel=6) as writer:
            while chunk := reader.read(_CHUNK_BYTES):
                orig_hash.update(chunk)
                writer.write(chunk)
        original_sha256 = orig_hash.hexdigest()
        # Verify round-trip lossless decompression matches original SHA-256 byte-for-byte
        verify_hash = hashlib.sha256()
        verify_bytes = 0
        with gzip.open(tmp_gz, 'rb') as verify_reader:
            while chunk := verify_reader.read(_CHUNK_BYTES):
                verify_hash.update(chunk)
                verify_bytes += len(chunk)
        if verify_bytes != orig_bytes or verify_hash.hexdigest() != original_sha256:
            raise RuntimeError(f'Lossless compression verification failed for {source.name}')
        compressed_sha256 = _sha256_file(tmp_gz)
        os.replace(tmp_gz, dest_gz)
        compressed_bytes = dest_gz.stat().st_size
        return {
            'compressed': True,
            'original_bytes': orig_bytes,
            'bytes': compressed_bytes,
            'original_sha256': original_sha256,
            'compressed_sha256': compressed_sha256,
        }
    except BaseException:
        tmp_gz.unlink(missing_ok=True)
        raise


def _decompress_to_file(src_gz: Path, dest: Path, expected_sha256: str | None = None) -> None:
    """Stream-decompress a .sqlite3.gz backup and verify SHA-256 when recorded."""
    h = hashlib.sha256()
    with gzip.open(src_gz, 'rb') as reader, dest.open('wb') as writer:
        while chunk := reader.read(_CHUNK_BYTES):
            h.update(chunk)
            writer.write(chunk)
    if expected_sha256 and h.hexdigest() != expected_sha256:
        raise RuntimeError(f'Decompressed checksum mismatch for {src_gz.name}')


def resolve_backup_db_entry(backup_db_dir: Path, row: dict) -> tuple[Path, bool]:
    """Return (file_path, is_compressed) for a manifest entry, supporting both .sqlite3 and .sqlite3.gz."""
    name = row['database']
    relative = PurePosixPath(name)
    if name.startswith('/') or '..' in relative.parts or not name.endswith('.sqlite3'):
        raise ValueError(f'Unsafe database backup path: {name}')
    stored = row.get('stored_path')
    if stored:
        sp = PurePosixPath(stored)
        if stored.startswith('/') or '..' in sp.parts:
            raise ValueError(f'Unsafe stored backup path: {stored}')
        candidate = backup_db_dir / stored
        if candidate.is_file():
            return candidate, bool(row.get('compressed') or stored.endswith('.gz'))
    gz_candidate = backup_db_dir / (name + '.gz')
    if gz_candidate.is_file():
        return gz_candidate, True
    raw_candidate = backup_db_dir / name
    if raw_candidate.is_file():
        return raw_candidate, False
    raise FileNotFoundError(f'Missing database backup file for {name}')


def verify_backup(backup: Path, *, deep_restore_check: bool = False) -> dict:
    """Verify that a deployment backup is healthy and sufficient for rollback."""
    backup = backup.resolve()
    result = {'backup': backup.name, 'valid': False, 'compressed_files': 0,
              'uncompressed_files': 0, 'total_bytes': tree_bytes(backup), 'reason': None}
    journal = backup / 'deployment.json'
    if not journal.is_file():
        result['reason'] = 'missing_deployment_journal'
        return result
    try:
        record = json.loads(journal.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        result['reason'] = 'corrupt_deployment_journal'
        return result
    if record.get('phase') != 'healthy':
        result['reason'] = f"phase_not_healthy:{record.get('phase')}"
        return result
    if not (backup / 'previous').is_dir() or not (backup / 'previous/server').is_dir():
        result['reason'] = 'missing_previous_code_snapshot'
        return result
    db_dir = backup / 'databases'
    manifest_path = db_dir / 'manifest.json'
    if not manifest_path.is_file():
        result['reason'] = 'missing_database_manifest'
        return result
    try:
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        result['reason'] = 'corrupt_database_manifest'
        return result
    files = manifest.get('files') or []
    for row in files:
        try:
            src, is_gz = resolve_backup_db_entry(db_dir, row)
        except (ValueError, FileNotFoundError) as exc:
            result['reason'] = str(exc)
            return result
        if is_gz:
            result['compressed_files'] += 1
        else:
            result['uncompressed_files'] += 1
        if row.get('original_bytes') == 0:
            continue
        if is_gz:
            if row.get('compressed_sha256') and _sha256_file(src) != row['compressed_sha256']:
                result['reason'] = f"compressed_sha256_mismatch:{row['database']}"
                return result
            if deep_restore_check:
                with tempfile.TemporaryDirectory(prefix='signaldesk-verify-', dir=backup.parent) as tmp:
                    restored = Path(tmp) / 'check.sqlite3'
                    try:
                        _decompress_to_file(src, restored, row.get('original_sha256'))
                        with closing(sqlite3.connect(restored.resolve().as_uri() + '?mode=ro', uri=True)) as db:
                            db.execute('PRAGMA cache_size=-8000')
                            if db.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                                result['reason'] = f"sqlite_integrity_failed:{row['database']}"
                                return result
                    except Exception as exc:
                        result['reason'] = f"restore_verify_failed:{row['database']}:{type(exc).__name__}"
                        return result
            elif row.get('original_sha256'):
                # Fast streaming gzip integrity + SHA-256 verification without disk writes
                try:
                    h = hashlib.sha256()
                    with gzip.open(src, 'rb') as reader:
                        while chunk := reader.read(_CHUNK_BYTES):
                            h.update(chunk)
                    if h.hexdigest() != row['original_sha256']:
                        result['reason'] = f"decompressed_sha256_mismatch:{row['database']}"
                        return result
                except Exception as exc:
                    result['reason'] = f"gzip_read_failed:{row['database']}:{type(exc).__name__}"
                    return result
        elif deep_restore_check:
            try:
                with closing(sqlite3.connect(src.resolve().as_uri() + '?mode=ro', uri=True)) as db:
                    if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                        result['reason'] = f"sqlite_integrity_failed:{row['database']}"
                        return result
            except Exception as exc:
                result['reason'] = f"sqlite_open_failed:{row['database']}:{type(exc).__name__}"
                return result
    result['valid'] = True
    result['reason'] = 'ok'
    return result


class SystemdController:
    def active(self) -> bool:
        return subprocess.run(['systemctl', 'is-active', '--quiet', 'signaldesk.service'],
                              check=False).returncode == 0

    def stop(self) -> None:
        subprocess.run(['systemctl', 'stop', 'signaldesk.service'], check=True)

    def start(self) -> None:
        subprocess.run(['systemctl', 'start', 'signaldesk.service'], check=True)

    def health(self, *, require_new: bool, require_collection: bool = False) -> bool:
        if not self.active():
            return False
        try:
            with urlopen('http://127.0.0.1:3000/api/health', timeout=3) as response:
                health = json.load(response)
            if not require_new:
                return response.status == 200 and isinstance(health, dict)
            mode = health.get('mode')
            if mode not in ('equities_only', 'commodities_only', 'unified', 'stopped') or health.get('status') in (None, 'failed'):
                return False
            with urlopen('http://127.0.0.1:3000/api/system/status', timeout=3) as response:
                status = json.load(response)
            version = status.get('version') or {}
            frontend = version.get('frontend_served') or {}
            if not (version.get('backend_matches_disk') and not version.get('restart_required')
                    and frontend.get('id')):
                return False
            endpoints = ['/api/live/status?compact=1', '/api/alert-followups']
            if mode in ('commodities_only', 'unified'):
                endpoints.append('/api/commodities')
            if mode in ('equities_only', 'unified'):
                endpoints.append('/api/product/companies?limit=1')
            for endpoint in endpoints:
                with urlopen('http://127.0.0.1:3000' + endpoint, timeout=8) as response:
                    payload = json.load(response)
                    if response.status != 200 or not isinstance(payload, dict):
                        return False
                    if endpoint.startswith('/api/live/status'):
                        operation = payload.get('operation') or {}
                        if (operation.get('intent') or {}).get('mode') not in ('RUNNING', 'STOPPED'):
                            return False
                        if require_collection and ((operation.get('intent') or {}).get('mode') != 'RUNNING'
                                or not (operation.get('effective_controls') or {}).get('collectors')):
                            return False
            if not require_collection:
                return True
            if health.get('status') != 'running':
                return False
            if mode in ('commodities_only', 'unified') and not (health.get('workers') or {}).get('commodity_outcomes'):
                return False
            return self._collection_attempt_recorded(version.get('backend_loaded_at'), mode)
        except (OSError, ValueError, sqlite3.Error):
            return False

    @staticmethod
    def _collection_attempt_recorded(loaded_at: str | None, mode='commodities_only') -> bool:
        """At least one due, always-on public feed must have attempted this build."""
        try:
            loaded = datetime.fromisoformat(loaded_at).astimezone(timezone.utc)
            if mode == 'equities_only':
                path = ROOT / 'runtime/live-paper.sqlite3'
                with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=2)) as db:
                    rows = dict(db.execute("SELECT key,payload FROM live_state WHERE key IN ('source:nse','source:rbi')"))
                keys = ('source:nse', 'source:rbi')
            else:
                path = ROOT / 'runtime/commodity.sqlite3'
                with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=2)) as db:
                    rows = dict(db.execute("SELECT key,payload FROM commodity_source_state WHERE key IN ('news_nhc','news_ofac')"))
                keys = ('news_nhc', 'news_ofac')
            now = datetime.now(timezone.utc).timestamp()
            due = []
            for key in keys:
                state = json.loads(rows.get(key) or '{}')
                attempted = state.get('last_attempt_at') or state.get('last_attempt')
                if attempted and datetime.fromisoformat(attempted).astimezone(timezone.utc) >= loaded:
                    return True
                due.append(float(state.get('next_poll_epoch') or state.get('next_attempt_epoch') or 0) <= now)
            return not any(due)
        except (OSError, ValueError, TypeError, sqlite3.Error, AttributeError):
            return False


class Deployment:
    def __init__(self, root: Path, backups: Path, controller,
                 install_dependencies=None, migrate=None, health_attempts=20,
                 *, retain_backups: int = DEFAULT_RETAIN_BACKUPS,
                 min_post_deploy_free_bytes: int = MIN_POST_DEPLOY_FREE_BYTES):
        self.root = root.resolve()
        self.backups = backups.resolve()
        self.controller = controller
        self.install_dependencies = install_dependencies or self._install_dependencies
        self.migrate = migrate or self._migrate
        self.health_attempts = health_attempts
        self.retain_backups = max(1, int(retain_backups))
        self.min_post_deploy_free_bytes = max(0, int(min_post_deploy_free_bytes))
        if self.backups == self.root or self.root in self.backups.parents:
            raise ValueError('Backups must be outside application root')

    def _python(self) -> str:
        python = self.root / '.venv/bin/python'
        if not python.exists():
            raise FileNotFoundError('Production virtual environment missing')
        return str(python)

    def _dependencies_healthy(self) -> bool:
        try:
            imports = subprocess.run([self._python(), '-c',
                'import fastapi,uvicorn,pypdf,jsonschema,bs4,truststore'],
                cwd=self.root, capture_output=True, timeout=15, check=False)
            check = subprocess.run([self._python(), '-m', 'pip', 'check'],
                cwd=self.root, capture_output=True, timeout=20, check=False)
            return imports.returncode == 0 and check.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def _install_dependencies(self) -> None:
        subprocess.run([self._python(), '-m', 'pip', 'install', '--upgrade',
                        '-r', str(self.root / 'requirements-cloud.txt')], check=True,
                       cwd=self.root, capture_output=True, text=True)

    def _migrate(self) -> None:
        environment = {**os.environ, 'SIGNALDESK_CLOUD_BOOTSTRAP': '1'}
        subprocess.run([self._python(), '-c',
                        'from server import commodity_outcomes,product,live_paper,intelligence_memory; '
                        'from pathlib import Path; '
                        'live_paper.initialize(Path("runtime/live-paper.sqlite3")); '
                        'product.initialize(); commodity_outcomes.initialize(); '
                        'intelligence_memory.initialize(Path("runtime/intelligence-memory.sqlite3"))'],
                       check=True, cwd=self.root, capture_output=True, text=True,
                       env=environment)

    def _fix_database_ownership(self) -> None:
        if os.name != 'posix':
            return
        import pwd
        identity = pwd.getpwnam('signaldesk')
        for name in ('runtime/live-paper.sqlite3', 'runtime/commodity.sqlite3',
                     'runtime/market.sqlite3', 'runtime/intelligence-memory.sqlite3'):
            path = self.root / name
            for candidate in (path, path.with_name(path.name + '-wal'), path.with_name(path.name + '-shm')):
                if candidate.exists():
                    os.chown(candidate, identity.pw_uid, identity.pw_gid)
        for directory in (self.root / 'runtime',):
            if directory.exists():
                os.chown(directory, identity.pw_uid, identity.pw_gid)

    def _journal(self, backup: Path, **fields) -> dict:
        path = backup / 'deployment.json'
        record = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
        record.update(fields)
        save_json(path, record)
        return record

    def _wait_health(self, require_new: bool, require_collection: bool = False) -> bool:
        for _ in range(self.health_attempts):
            if self.controller.health(require_new=require_new, require_collection=require_collection):
                return True
            time.sleep(2)
        return False

    def _databases(self) -> list[Path]:
        rows = list((self.root / 'runtime').rglob('*.sqlite3'))
        if (self.root / 'signaldesk.sqlite3').is_file():
            rows.append(self.root / 'signaldesk.sqlite3')
        return sorted(rows)

    def _backup_databases(self, backup: Path, *, compress: bool = True) -> None:
        """Create consistent SQLite backups, streaming directly to gzip when stopped with no uncheckpointed WAL."""
        manifest = []
        service_stopped = not self.controller.active()
        for source in self._databases():
            relative = source.relative_to(self.root)
            target = backup / 'databases' / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            if source.stat().st_size == 0:
                target.touch()  # An empty migrated placeholder is not a SQLite database.
                manifest.append({'database': relative.as_posix(), 'stored_path': relative.as_posix(),
                                 'compressed': False, 'bytes': 0, 'original_bytes': 0})
                continue
            wal = source.with_name(source.name + '-wal')
            has_wal = wal.is_file() and wal.stat().st_size > 0
            if compress and service_stopped and not has_wal:
                # Zero-temp-copy lossless backup for stopped DBs with empty/absent WAL (saves ~4.7 GiB peak on epc.sqlite3)
                with closing(sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True)) as ro_db:
                    if ro_db.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                        raise RuntimeError('SQLite source failed integrity check before backup')
                gz_target = target.with_name(target.name + '.gz')
                comp = _compress_file_lossless(source, gz_target)
                manifest.append({
                    'database': relative.as_posix(),
                    'stored_path': relative.as_posix() + '.gz',
                    'compressed': True,
                    'bytes': comp['bytes'],
                    'original_bytes': comp['original_bytes'],
                    'original_sha256': comp['original_sha256'],
                    'compressed_sha256': comp['compressed_sha256'],
                })
                continue
            with closing(sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True)) as old:
                with closing(sqlite3.connect(target)) as new:
                    old.backup(new)
                    if new.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                        raise RuntimeError('SQLite backup failed integrity check')
            if compress:
                gz_target = target.with_name(target.name + '.gz')
                comp = _compress_file_lossless(target, gz_target)
                target.unlink()
                manifest.append({
                    'database': relative.as_posix(),
                    'stored_path': relative.as_posix() + '.gz',
                    'compressed': True,
                    'bytes': comp['bytes'],
                    'original_bytes': comp['original_bytes'],
                    'original_sha256': comp['original_sha256'],
                    'compressed_sha256': comp['compressed_sha256'],
                })
            else:
                manifest.append({
                    'database': relative.as_posix(),
                    'stored_path': relative.as_posix(),
                    'compressed': False,
                    'bytes': target.stat().st_size,
                    'original_bytes': source.stat().st_size,
                    'original_sha256': _sha256_file(target),
                })
        save_json(backup / 'databases' / 'manifest.json', {'files': manifest})

    def _restore_failed_migration_databases(self, backup: Path, original_paths: set[str]) -> None:
        """Restore databases (uncompressed or lossless .sqlite3.gz) while service is stopped."""
        if self.controller.active():
            raise RuntimeError('Refusing database rollback while service is active')
        db_dir = backup / 'databases'
        manifest = json.loads((db_dir / 'manifest.json').read_text(encoding='utf-8'))
        for row in manifest['files']:
            name = row['database']
            source, is_gz = resolve_backup_db_entry(db_dir, row)
            target = self.root / name
            if self.root not in target.resolve().parents:
                raise ValueError('Missing or unsafe database backup')
            target.parent.mkdir(parents=True, exist_ok=True)
            temp = target.with_name(target.name + '.migration-rollback')
            temp.unlink(missing_ok=True)
            if row.get('original_bytes') == 0:
                temp.touch()
            elif is_gz:
                with tempfile.TemporaryDirectory(prefix='signaldesk-db-restore-', dir=target.parent) as tmp:
                    unpacked = Path(tmp) / 'source.sqlite3'
                    _decompress_to_file(source, unpacked, row.get('original_sha256'))
                    with closing(sqlite3.connect(unpacked.resolve().as_uri() + '?mode=ro', uri=True)) as old:
                        with closing(sqlite3.connect(temp)) as restored:
                            old.backup(restored)
                            if restored.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                                raise RuntimeError('Database rollback backup is invalid')
            else:
                with closing(sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True)) as old:
                    with closing(sqlite3.connect(temp)) as restored:
                        old.backup(restored)
                        if restored.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                            raise RuntimeError('Database rollback backup is invalid')
            for suffix in ('-wal', '-shm'):
                target.with_name(target.name + suffix).unlink(missing_ok=True)
            os.replace(temp, target)
        for name in ('runtime/live-paper.sqlite3', 'runtime/market.sqlite3',
                     'runtime/commodity.sqlite3', 'runtime/intelligence-memory.sqlite3'):
            if name not in original_paths:
                path = self.root / name
                for suffix in ('-wal', '-shm', ''):
                    path.with_name(path.name + suffix).unlink(missing_ok=True)

    def compress_inactive_backup(self, backup: Path) -> dict:
        """Losslessly compress any uncompressed SQLite files in an existing inactive backup."""
        backup = backup.resolve()
        if not backup.name.startswith('update-'):
            return {'backup': backup.name, 'skipped': 'preserved_non_update_backup', 'saved_bytes': 0}
        db_dir = backup / 'databases'
        manifest_path = db_dir / 'manifest.json'
        if not manifest_path.is_file():
            return {'backup': backup.name, 'skipped': 'no_database_manifest', 'saved_bytes': 0}
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        changed = False
        saved = 0
        compressed_now = 0
        new_files = []
        for row in manifest.get('files') or []:
            row = dict(row)
            try:
                src, is_gz = resolve_backup_db_entry(db_dir, row)
            except (ValueError, FileNotFoundError):
                new_files.append(row)
                continue
            if is_gz or row.get('original_bytes') == 0 or src.stat().st_size == 0:
                new_files.append(row)
                continue
            # Verify SQLite integrity BEFORE compressing
            with closing(sqlite3.connect(src.resolve().as_uri() + '?mode=ro', uri=True)) as db:
                if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise RuntimeError(f"Refusing to compress corrupt backup DB {row['database']} in {backup.name}")
            gz_target = src.with_name(src.name + '.gz')
            comp = _compress_file_lossless(src, gz_target)
            src.unlink()
            saved += max(0, comp['original_bytes'] - comp['bytes'])
            compressed_now += 1
            changed = True
            row.update(
                stored_path=row['database'] + '.gz',
                compressed=True,
                bytes=comp['bytes'],
                original_bytes=comp['original_bytes'],
                original_sha256=comp['original_sha256'],
                compressed_sha256=comp['compressed_sha256'],
            )
            new_files.append(row)
        if changed:
            save_json(manifest_path, {'files': new_files})
            if (backup / 'deployment.json').is_file():
                self._journal(backup, compression_verified_at=datetime.now(timezone.utc).isoformat())
        return {'backup': backup.name, 'compressed_files': compressed_now, 'saved_bytes': saved}

    def compress_inactive_backups(self) -> list[dict]:
        if not self.backups.is_dir():
            return []
        reports = []
        for entry in sorted(self.backups.glob('update-*')):
            if not entry.is_dir():
                continue
            jpath = entry / 'deployment.json'
            if not jpath.is_file():
                continue
            try:
                rec = json.loads(jpath.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue
            if rec.get('phase') == 'healthy':
                reports.append(self.compress_inactive_backup(entry))
        return reports

    def enforce_retention(self, keep: int | None = None, *,
                          deep_verify_retained: bool = False,
                          protected_archives: set[Path] | None = None) -> dict:
        """Keep the latest `keep` verified healthy update-* backups + always preserve pre-unified-*.

        Hard safety invariants:
          - Never touches production DBs, runtime evidence, credentials, or pre-unified-* backups.
          - Verifies retained rollback backups BEFORE deleting any superseded backup.
          - Never deletes the last known-good rollback backup.
        """
        keep = max(1, self.retain_backups if keep is None else int(keep))
        self.backups.mkdir(parents=True, exist_ok=True)
        preserved = []
        update_dirs = []
        for entry in sorted(self.backups.iterdir()):
            if not entry.is_dir():
                continue
            if entry.name.startswith('pre-unified'):
                preserved.append({'name': entry.name, 'bytes': tree_bytes(entry)})
            elif entry.name.startswith('update-'):
                update_dirs.append(entry)

        # Verify newest-first so we only prune superseded backups after proving retained backups are healthy
        verified_healthy: list[tuple[Path, dict]] = []
        unhealthy_or_obsolete: list[tuple[Path, dict]] = []
        for entry in reversed(update_dirs):
            need_deep = deep_verify_retained and len(verified_healthy) < keep
            check = verify_backup(entry, deep_restore_check=need_deep)
            if check['valid']:
                verified_healthy.append((entry, check))
            else:
                unhealthy_or_obsolete.append((entry, check))

        retained_pairs = verified_healthy[:keep]
        superseded_pairs = verified_healthy[keep:]
        pruned = []
        freed_bytes = 0

        # An archive under an owner hold must also survive subsequent automatic updates.
        protected = {'update-20261230T065247Z-33b17555'}
        superseded_pairs = [(d,info) for d,info in superseded_pairs if d.name not in protected]
        unhealthy_or_obsolete = [(d,info) for d,info in unhealthy_or_obsolete if d.name not in protected]
        # Rotation requires proof that both remaining recovery points restore.
        if len(retained_pairs) >= 2 and deep_verify_retained:
            for entry, info in superseded_pairs:
                if not verify_backup(entry, deep_restore_check=True)['valid']:
                    continue
                sz = info['total_bytes']
                shutil.rmtree(entry)
                freed_bytes += sz
                pruned.append({'name': entry.name, 'bytes': sz, 'reason': 'superseded_beyond_retention'})
            # Retain incomplete journals for recovery review. Age alone is not evidence
            # of a completed archive or of a recoverable backup.

        # Clean obsolete /tmp/signaldesk-update*.zip & /tmp/signaldesk-deployment-*.py older than 24h
        tmp_cleaned = []
        protected = {p.resolve() for p in (protected_archives or set())}
        try:
            protected.add(Path(__file__).resolve())
        except OSError:
            pass
        tmp_dir = Path('/tmp')
        completed = set()
        for entry, _ in retained_pairs:
            journal=json.loads((entry/'deployment.json').read_text(encoding='utf-8'))
            if journal.get('phase')=='healthy' and journal.get('archive_sha256'):
                completed.add(journal['archive_sha256'])
        if os.name == 'posix' and tmp_dir.is_dir() and deep_verify_retained and len(retained_pairs)>=2:
            cutoff = time.time() - 86400
            for pattern in ('signaldesk-update*.zip', 'signaldesk-deployment-*.py'):
                for cand in sorted(tmp_dir.glob(pattern)):
                    if not cand.is_file() or cand.is_symlink():
                        continue
                    if cand.resolve() in protected:
                        continue
                    try:
                        st = cand.stat()
                        if st.st_mtime < cutoff and cand.suffix=='.zip' and _sha256_file(cand) in completed:
                            cand.unlink()
                            freed_bytes += st.st_size
                            tmp_cleaned.append({'path': str(cand), 'bytes': st.st_size})
                    except OSError:
                        pass

        return {
            'as_of': datetime.now(timezone.utc).isoformat(),
            'retain_target': keep,
            'preserved_backups': preserved,
            'retained_backups': [
                {'name': p.name, 'bytes': tree_bytes(p), 'compressed_files': c['compressed_files'],
                 'uncompressed_files': c['uncompressed_files'], 'verified': c['valid']}
                for p, c in retained_pairs
            ],
            'pruned_backups': pruned,
            'tmp_archives_cleaned': tmp_cleaned,
            'freed_bytes': freed_bytes,
            'total_backup_bytes': sum(tree_bytes(p) for p in self.backups.iterdir() if p.is_dir()),
        }

    def maintain(self, keep: int | None = None, *, deep_verify: bool = False,
                 protected_archives: set[Path] | None = None) -> dict:
        """Run full backup compression + retention enforcement + write readable status snapshot."""
        self.backups.mkdir(parents=True, exist_ok=True)
        before_usage = shutil.disk_usage(self.backups)
        before_backup_bytes = sum(tree_bytes(p) for p in self.backups.iterdir() if p.is_dir())
        # Prune superseded beyond keep BEFORE compressing them (don't waste CPU compressing backups about to be removed)
        pre_prune = self.enforce_retention(keep=keep, deep_verify_retained=False, protected_archives=protected_archives)
        compression = self.compress_inactive_backups()
        final_ret = self.enforce_retention(keep=keep, deep_verify_retained=deep_verify, protected_archives=protected_archives)
        after_usage = shutil.disk_usage(self.backups)
        report = {
            'as_of': datetime.now(timezone.utc).isoformat(),
            'before': {
                'disk_free_bytes': before_usage.free,
                'disk_used_bytes': before_usage.used,
                'disk_total_bytes': before_usage.total,
                'backup_bytes': before_backup_bytes,
            },
            'after': {
                'disk_free_bytes': after_usage.free,
                'disk_used_bytes': after_usage.used,
                'disk_total_bytes': after_usage.total,
                'backup_bytes': final_ret['total_backup_bytes'],
            },
            'compression': compression,
            'pruned_backups': pre_prune['pruned_backups'] + final_ret['pruned_backups'],
            'tmp_archives_cleaned': pre_prune['tmp_archives_cleaned'] + final_ret['tmp_archives_cleaned'],
            'preserved_backups': final_ret['preserved_backups'],
            'retained_backups': final_ret['retained_backups'],
            'meets_min_free_floor': after_usage.free >= self.min_post_deploy_free_bytes,
            'min_free_floor_bytes': self.min_post_deploy_free_bytes,
        }
        status_path = self.root / 'runtime/backup-retention-status.json'
        if status_path.parent.is_dir():
            save_json(status_path, report)
            if os.name == 'posix':
                try:
                    import pwd
                    u = pwd.getpwnam('signaldesk')
                    os.chown(status_path, u.pw_uid, u.pw_gid)
                except (KeyError, PermissionError, OSError):
                    pass
        return report

    def _snapshot_code(self, backup: Path, include_venv: bool) -> None:
        for name in MANAGED_DIRS:
            source = self.root / name
            if source.is_dir():
                target = backup / 'previous' / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(source, target)
        for name in REQUIREMENTS + REFERENCES:
            source = self.root / name
            if source.is_file():
                target = backup / 'previous' / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
        if include_venv:
            shutil.copytree(self.root / '.venv', backup / 'previous' / '.venv')

    def _restore_code(self, backup: Path, record: dict) -> None:
        previous = backup / 'previous'
        for name in MANAGED_DIRS:
            target = self.root / name
            source = previous / name
            if target.exists():
                shutil.rmtree(target)
            if source.is_dir():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(source, target)
        for name in REQUIREMENTS + REFERENCES:
            source, target = previous / name, self.root / name
            if source.is_file():
                shutil.copy2(source, target)
            elif target.exists():
                target.unlink()
        if record.get('dependencies_changed'):
            target = self.root / '.venv'
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(previous / '.venv', target)

    def _apply_files(self, stage: Path, manifest: dict) -> None:
        listed = {row['path'] for row in manifest['files']}
        for dirname in ('server', 'tools', 'deploy/linux'):
            directory = self.root / dirname
            if not directory.exists():
                continue
            for old in directory.rglob('*'):
                if old.is_file() and old.suffix in ('.py', '.sh') and old.relative_to(self.root).as_posix() not in listed:
                    old.unlink()
        old_dist = self.root / 'dist'
        if old_dist.exists():
            shutil.rmtree(old_dist)
        for row in manifest['files']:
            name = row['path']
            source, target = stage / name, self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            temp = target.with_name(target.name + '.deploy-tmp')
            shutil.copy2(source, temp)
            os.replace(temp, target)
            if target.suffix == '.sh':
                target.chmod(0o750)
        self._fix_ownership(listed)

    def _intent(self) -> str:
        path = self.root / 'runtime/live-paper.sqlite3'
        if not path.is_file() or not path.stat().st_size:
            return 'STOPPED'
        try:
            with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
                rows = dict(db.execute("SELECT key,payload FROM live_state WHERE key IN ('controls','operating_intent')"))
            if 'operating_intent' in rows:
                value = json.loads(rows['operating_intent']).get('mode')
                if value not in ('RUNNING', 'STOPPED'):
                    raise ValueError('Invalid saved operating intent')
                return value
            controls = json.loads(rows.get('controls') or '{}')
            return 'RUNNING' if any(controls.get(k) for k in ('collectors', 'research', 'historical', 'telegram')) else 'STOPPED'
        except (sqlite3.Error, ValueError, TypeError) as exc:
            raise RuntimeError('Cannot determine saved operating intent safely') from exc

    def _collectors_enabled(self) -> bool:
        path = self.root / 'runtime/live-paper.sqlite3'
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
            row = db.execute("SELECT payload FROM live_state WHERE key='controls'").fetchone()
        return bool(json.loads(row[0]).get('collectors')) if row else False

    def _verify_installed(self, manifest: dict) -> bool:
        for row in manifest['files']:
            path = self.root / row['path']
            if not path.is_file() or path.stat().st_size != row['bytes']:
                return False
            if hashlib.sha256(path.read_bytes()).hexdigest() != row['sha256']:
                return False
        for name in ('runtime/live-paper.sqlite3', 'runtime/commodity.sqlite3',
                     'runtime/market.sqlite3', 'runtime/intelligence-memory.sqlite3'):
            path = self.root / name
            if path.is_file() and path.stat().st_size:
                with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
                    if db.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                        return False
        return True

    def _fix_ownership(self, listed: set[str]) -> None:
        if os.name != 'posix':
            return
        import pwd
        user = pwd.getpwnam('signaldesk')
        paths = {self.root / name for name in listed}
        for file in list(paths):
            parent = file.parent
            while parent != self.root and self.root in parent.parents:
                paths.add(parent)
                parent = parent.parent
        for path in sorted(paths, key=lambda p: len(p.parts)):
            if path.exists():
                os.chown(path, user.pw_uid, user.pw_gid)

    def _recover_incomplete(self) -> None:
        for journal in sorted(self.backups.glob('update-*/deployment.json')):
            record = json.loads(journal.read_text(encoding='utf-8'))
            phase = record.get('phase')
            if phase in ('healthy', 'rolled_back', 'recovered', 'failed'):
                continue
            backup = journal.parent
            if self.controller.active():
                self.controller.stop()
            if phase in ('applying', 'migrating', 'starting', 'rollback_starting'):
                if not (backup / 'previous').is_dir():
                    raise RuntimeError('Interrupted update lacks a complete code snapshot')
                self._restore_code(backup, record)
            if phase == 'migrating':
                self._restore_failed_migration_databases(backup, set(record.get('original_databases', [])))
            if record.get('was_active'):
                self.controller.start()
                if not self._wait_health(require_new=False):
                    raise RuntimeError('Recovered prior service failed health check')
            self._journal(backup, phase='recovered')

    def apply(self, archive: Path, expected_sha: str) -> dict:
        self.backups.mkdir(parents=True, exist_ok=True)
        self._recover_incomplete()
        archive = archive.resolve()
        manifest, unpacked = verify_archive(archive, expected_sha)
        was_active = self.controller.active()
        saved_intent = self._intent()
        original_databases = {p.relative_to(self.root).as_posix() for p in self._databases()}

        # Automatic pre-deploy maintenance: prune superseded backups beyond keep & compress inactive backups
        pre_maintain = self.maintain(keep=self.retain_backups, deep_verify=False, protected_archives={archive})

        with zipfile.ZipFile(archive) as src:
            deps_changed = any(not (self.root / name).is_file() or
                               (self.root / name).read_bytes() != src.read(name)
                               for name in ('requirements.txt', 'requirements-cloud.txt')) or not self._dependencies_healthy()

        dbs = self._databases()
        db_sizes = [tree_bytes(p) for p in dbs]
        db_bytes = sum(db_sizes)
        # Only DBs with non-empty WAL need a temp uncompressed sqlite3.backup copy; empty-WAL DBs stream directly to .gz
        largest_wal_db = max(
            (tree_bytes(p) for p in dbs
             if p.with_name(p.name + '-wal').is_file() and p.with_name(p.name + '-wal').stat().st_size > 0),
            default=0,
        )
        code_bytes = sum(tree_bytes(self.root / d) for d in MANAGED_DIRS)
        venv_bytes = tree_bytes(self.root / '.venv') if deps_changed else 0

        # Estimate compressed backup size from the most recent retained compressed backup if available, else 85% of db_bytes
        retained = pre_maintain.get('retained_backups') or []
        if retained and retained[0].get('compressed_files', 0) > 0:
            est_compressed_backup = max(retained[0]['bytes'], int(db_bytes * 0.55) + code_bytes)
        else:
            est_compressed_backup = int(db_bytes * 0.85) + code_bytes

        # Peak space needed during apply (empty-WAL DBs stream directly to .gz; WAL DBs back up one at a time)
        peak_needed = est_compressed_backup + largest_wal_db + venv_bytes + unpacked + 250 * 1024 * 1024
        # Steady-state post-deploy free space after pruning the oldest of (retain_backups + 1) backups
        will_reclaim_post_deploy = 0  # No contingent reclamation in the headroom guarantee.
        free = shutil.disk_usage(self.backups).free
        projected_post_free = free - (est_compressed_backup + venv_bytes) + will_reclaim_post_deploy

        if free < peak_needed:
            shortfall = peak_needed - free
            raise RuntimeError(
                f'Insufficient free disk for safe deployment: need {peak_needed} bytes peak '
                f'({peak_needed / (1024**2):.1f} MiB), have {free} bytes ({free / (1024**2):.1f} MiB); '
                f'shortfall {shortfall} bytes ({shortfall / (1024**2):.1f} MiB).'
            )
        if projected_post_free < self.min_post_deploy_free_bytes:
            shortfall = self.min_post_deploy_free_bytes - projected_post_free
            raise RuntimeError(
                f'Insufficient post-deployment disk headroom: projected free {projected_post_free} bytes '
                f'({projected_post_free / (1024**3):.2f} GiB) is below required floor '
                f'{self.min_post_deploy_free_bytes} bytes ({self.min_post_deploy_free_bytes / (1024**3):.2f} GiB); '
                f'shortfall {shortfall} bytes ({shortfall / (1024**2):.1f} MiB).'
            )

        backup = self.backups / ('update-' + time.strftime('%Y%m%dT%H%M%SZ', time.gmtime()) + '-' + uuid.uuid4().hex[:8])
        backup.mkdir(mode=0o700)
        record = self._journal(backup, phase='preparing', archive_sha256=expected_sha,
                               was_active=was_active, saved_intent=saved_intent,
                               original_databases=sorted(original_databases),
                               dependencies_changed=deps_changed)
        stage = backup / 'stage'
        stage.mkdir()
        try:
            with zipfile.ZipFile(archive) as src:
                for row in manifest['files']:
                    target = stage / row['path']
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(src.read(row['path']))
            if was_active:
                self.controller.stop()
            self._journal(backup, phase='stopped')
            self._backup_databases(backup, compress=True)
            self._snapshot_code(backup, deps_changed)
            self._journal(backup, phase='applying')
            self._apply_files(stage, manifest)
            if deps_changed:
                self.install_dependencies()
            self._journal(backup, phase='migrating')
            self.migrate()
            self._fix_database_ownership()
            if self._intent() != saved_intent:
                raise RuntimeError('Migration changed saved operating intent')
            if not self._verify_installed(manifest):
                raise RuntimeError('Installed file or SQLite integrity verification failed')
            if was_active:
                self._journal(backup, phase='starting')
                self.controller.start()
                require_collection = saved_intent == 'RUNNING' and self._collectors_enabled()
                if not self._wait_health(require_new=True, require_collection=require_collection):
                    raise RuntimeError('New service failed deployment or live collection acceptance')
            self._journal(backup, phase='healthy')
            shutil.rmtree(stage)
            # Post-deploy retention enforcement: keep latest `retain_backups` verified healthy backups + pre-unified-*
            post_maintain = self.maintain(keep=self.retain_backups, deep_verify=True)
            post_free = shutil.disk_usage(self.backups).free
            return {'status': 'healthy' if was_active else 'updated_service_stopped',
                    'backup': str(backup), 'files': len(manifest['files']),
                    'saved_intent': saved_intent, 'service_started': was_active,
                    'collection_acceptance': 'passed' if was_active and saved_intent == 'RUNNING' and self._collectors_enabled() else 'not_requested',
                    'dependencies_changed': deps_changed,
                    'disk_free_bytes': post_free,
                    'meets_min_free_floor': post_free >= self.min_post_deploy_free_bytes,
                    'retained_backups': post_maintain['retained_backups'],
                    'pruned_backups': pre_maintain['pruned_backups'] + post_maintain['pruned_backups']}
        except BaseException as exc:
            try:
                if self.controller.active():
                    self.controller.stop()
                phase = json.loads((backup / 'deployment.json').read_text())['phase']
                if phase in ('applying', 'migrating', 'starting'):
                    self._restore_code(backup, record)
                if phase == 'migrating':
                    self._restore_failed_migration_databases(backup, original_databases)
                if was_active:
                    self.controller.start()
                recovered = (self._wait_health(require_new=False) if was_active else True)
                self._journal(backup, phase='rolled_back' if recovered else 'failed',
                              failure_category=type(exc).__name__, prior_service_healthy=recovered)
            except Exception as rollback_exc:
                self._journal(backup, phase='failed', failure_category=type(exc).__name__,
                              rollback_failure_category=type(rollback_exc).__name__)
            raise

    def rollback(self, backup: Path | None = None, *, restore_databases: bool = False) -> dict:
        self.backups.mkdir(parents=True, exist_ok=True)
        self._recover_incomplete()
        if backup is None:
            candidates = []
            for journal in self.backups.glob('update-*/deployment.json'):
                record = json.loads(journal.read_text(encoding='utf-8'))
                if record.get('phase') == 'healthy':
                    candidates.append(journal.parent)
            if not candidates:
                raise FileNotFoundError('No successful update backup available')
            backup = sorted(candidates)[-1]
        backup = backup.resolve()
        if backup.parent != self.backups or not (backup / 'previous').is_dir():
            raise ValueError('Invalid rollback backup')
        check = verify_backup(backup, deep_restore_check=restore_databases)
        if not check['valid']:
            raise RuntimeError(f"Rollback backup failed integrity verification: {check['reason']}")
        record = json.loads((backup / 'deployment.json').read_text(encoding='utf-8'))
        was_active = self.controller.active()
        self._journal(backup, phase='rollback_starting', was_active=was_active)
        if was_active:
            self.controller.stop()
        self._restore_code(backup, record)
        if restore_databases:
            self._restore_failed_migration_databases(backup, set(record.get('original_databases', [])))
            self._fix_database_ownership()
        if was_active:
            self.controller.start()
            if not self._wait_health(require_new=False):
                raise RuntimeError('Rolled-back service failed health check')
        self._journal(backup, phase='rolled_back')
        return {'status': 'rolled_back', 'backup': str(backup), 'service_restarted': was_active,
                'database_restored': bool(restore_databases)}


@contextmanager
def deployment_lock(directory: Path):
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / '.deployment.lock').open('a+b') as lock:
        if os.name == 'posix':
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='action', required=True)
    apply_p = sub.add_parser('apply')
    apply_p.add_argument('archive', type=Path)
    apply_p.add_argument('expected_sha256')
    rb_p = sub.add_parser('rollback')
    rb_p.add_argument('--backup', type=Path, default=None)
    rb_p.add_argument('--restore-databases', action='store_true')
    maint_p = sub.add_parser('maintain')
    maint_p.add_argument('--keep', type=int, default=DEFAULT_RETAIN_BACKUPS)
    maint_p.add_argument('--verify-deep', action='store_true')
    ver_p = sub.add_parser('verify-backup')
    ver_p.add_argument('backup', type=Path)
    ver_p.add_argument('--deep', action='store_true')
    args = parser.parse_args()
    if os.name != 'posix' or os.geteuid() != 0:
        parser.error('Production deployment requires root on Linux')
    with deployment_lock(BACKUPS):
        worker = Deployment(ROOT, BACKUPS, SystemdController())
        if args.action == 'apply':
            result = worker.apply(args.archive, args.expected_sha256)
        elif args.action == 'rollback':
            result = worker.rollback(args.backup, restore_databases=args.restore_databases)
        elif args.action == 'maintain':
            result = worker.maintain(keep=args.keep, deep_verify=args.verify_deep)
        else:
            result = verify_backup(args.backup, deep_restore_check=args.deep)
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
