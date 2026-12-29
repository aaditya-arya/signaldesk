"""Transactional code-only updater. Standalone: safe to transfer to older hosts.

Production CLI is deliberately fixed to /opt/signaldesk and systemd. Tests may
instantiate Deployment with temporary roots and a fake service controller.
Never restores a database automatically: additive migrations preserve evidence.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid
import zipfile
from contextlib import closing, contextmanager
from pathlib import Path, PurePosixPath
from datetime import datetime, timezone
from urllib.request import urlopen

ROOT = Path('/opt/signaldesk')
BACKUPS = Path('/opt/signaldesk-backups')
MANAGED_DIRS = ('server', 'tools', 'deploy/linux', 'dist')
REQUIREMENTS = ('requirements.txt', 'requirements-cloud.txt', 'requirements-aws-arm64.txt')
REFERENCES = ('research/universe.json', 'research/model-registry.json',
              'research/experimental-protocol.json', 'research/business-intelligence-study.json',
              'research/runtime-control-reference.json')
SAFE_SINGLE = set(REQUIREMENTS) | set(REFERENCES) | {'deploy/linux/signaldesk.service'}
REQUIRED_UPDATE_FILES = {'server/app.py','server/live_paper.py','server/commodity_outcomes.py',
    'tools/run_live.py','deploy/linux/deployment.py','deploy/linux/diagnose-readonly.py',
    'deploy/linux/signaldesk.service','dist/index.html','dist/build-info.json',
    'requirements.txt','requirements-cloud.txt','research/universe.json',
    'research/model-registry.json','server/intelligence_memory.py',
    'server/operating_focus.py','server/learning_feedback.py',
    'server/commodity_alerts.py','server/product.py'}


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
                return response.status == 200 and isinstance(health,dict)
            mode=health.get('mode')
            if mode not in ('equities_only','commodities_only','unified','stopped') or health.get('status') in (None,'failed'):
                return False
            with urlopen('http://127.0.0.1:3000/api/system/status', timeout=3) as response:
                status = json.load(response)
            version = status.get('version') or {}
            frontend = version.get('frontend_served') or {}
            if not (version.get('backend_matches_disk') and not version.get('restart_required')
                    and frontend.get('id')):
                return False
            endpoints=['/api/live/status?compact=1','/api/alert-followups']
            if mode in ('commodities_only','unified'):
                endpoints.append('/api/commodities')
            if mode in ('equities_only','unified'):
                endpoints.append('/api/product/companies?limit=1')
            for endpoint in endpoints:
                with urlopen('http://127.0.0.1:3000'+endpoint, timeout=8) as response:
                    payload=json.load(response)
                    if response.status != 200 or not isinstance(payload,dict):
                        return False
                    if endpoint.startswith('/api/live/status'):
                        operation=payload.get('operation') or {}
                        if (operation.get('intent') or {}).get('mode') not in ('RUNNING','STOPPED'):
                            return False
                        if require_collection and ((operation.get('intent') or {}).get('mode') != 'RUNNING'
                                or not (operation.get('effective_controls') or {}).get('collectors')):
                            return False
            if not require_collection:
                return True
            if health.get('status') != 'running':
                return False
            if mode in ('commodities_only','unified') and not (health.get('workers') or {}).get('commodity_outcomes'):
                return False
            return self._collection_attempt_recorded(version.get('backend_loaded_at'),mode)
        except (OSError, ValueError, sqlite3.Error):
            return False

    @staticmethod
    def _collection_attempt_recorded(loaded_at: str | None, mode='commodities_only') -> bool:
        """At least one due, always-on public feed must have attempted this build."""
        try:
            loaded=datetime.fromisoformat(loaded_at).astimezone(timezone.utc)
            if mode=='equities_only':
                path=ROOT/'runtime/live-paper.sqlite3'
                with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=2)) as db:
                    rows=dict(db.execute("SELECT key,payload FROM live_state WHERE key IN ('source:nse','source:rbi')"))
                keys=('source:nse','source:rbi')
            else:
                path=ROOT/'runtime/commodity.sqlite3'
                with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=2)) as db:
                    rows=dict(db.execute("SELECT key,payload FROM commodity_source_state WHERE key IN ('news_nhc','news_ofac')"))
                keys=('news_nhc','news_ofac')
            now=datetime.now(timezone.utc).timestamp()
            due=[]
            for key in keys:
                state=json.loads(rows.get(key) or '{}')
                attempted=state.get('last_attempt_at') or state.get('last_attempt')
                if attempted and datetime.fromisoformat(attempted).astimezone(timezone.utc)>=loaded:
                    return True
                due.append(float(state.get('next_poll_epoch') or state.get('next_attempt_epoch') or 0)<=now)
            return not any(due)
        except (OSError,ValueError,TypeError,sqlite3.Error,AttributeError):
            return False


class Deployment:
    def __init__(self, root: Path, backups: Path, controller,
                 install_dependencies=None, migrate=None, health_attempts=20):
        self.root = root.resolve()
        self.backups = backups.resolve()
        self.controller = controller
        self.install_dependencies = install_dependencies or self._install_dependencies
        self.migrate = migrate or self._migrate
        self.health_attempts = health_attempts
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
                cwd=self.root,capture_output=True,timeout=15,check=False)
            check = subprocess.run([self._python(), '-m', 'pip', 'check'],
                cwd=self.root,capture_output=True,timeout=20,check=False)
            return imports.returncode == 0 and check.returncode == 0
        except (OSError,subprocess.TimeoutExpired):
            return False

    def _install_dependencies(self) -> None:
        subprocess.run([self._python(), '-m', 'pip', 'install', '--upgrade',
                        '-r', str(self.root / 'requirements-cloud.txt')], check=True,
                       cwd=self.root, capture_output=True, text=True)

    def _migrate(self) -> None:
        environment={**os.environ,'SIGNALDESK_CLOUD_BOOTSTRAP':'1'}
        subprocess.run([self._python(), '-c',
                        'from server import commodity_outcomes,product,live_paper,intelligence_memory; '
                        'from pathlib import Path; '
                        'live_paper.initialize(Path("runtime/live-paper.sqlite3")); '
                        'product.initialize(); commodity_outcomes.initialize(); '
                        'intelligence_memory.initialize(Path("runtime/intelligence-memory.sqlite3"))'],
                       check=True, cwd=self.root, capture_output=True, text=True,
                       env=environment)

    def _fix_database_ownership(self) -> None:
        if os.name!='posix':return
        import pwd
        identity=pwd.getpwnam('signaldesk')
        for name in ('runtime/live-paper.sqlite3','runtime/commodity.sqlite3',
                     'runtime/market.sqlite3','runtime/intelligence-memory.sqlite3'):
            path=self.root/name
            for candidate in (path,path.with_name(path.name+'-wal'),path.with_name(path.name+'-shm')):
                if candidate.exists():os.chown(candidate,identity.pw_uid,identity.pw_gid)
        for directory in (self.root/'runtime',):
            if directory.exists():os.chown(directory,identity.pw_uid,identity.pw_gid)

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

    def _backup_databases(self, backup: Path) -> None:
        manifest = []
        for source in self._databases():
            relative = source.relative_to(self.root)
            target = backup / 'databases' / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            if source.stat().st_size==0:
                target.touch()  # An empty migrated placeholder is not a SQLite database.
            else:
                with closing(sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True)) as old:
                    with closing(sqlite3.connect(target)) as new:
                        old.backup(new)
                        if new.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                            raise RuntimeError('SQLite backup failed integrity check')
            manifest.append({'database': relative.as_posix(), 'bytes': target.stat().st_size,
                             'original_bytes':source.stat().st_size})
        save_json(backup / 'databases' / 'manifest.json', {'files': manifest})

    def _restore_failed_migration_databases(self, backup: Path, original_paths: set[str]) -> None:
        """Restore only before the replacement service starts; no new evidence can exist."""
        if self.controller.active():
            raise RuntimeError('Refusing database rollback while service is active')
        manifest=json.loads((backup/'databases/manifest.json').read_text(encoding='utf-8'))
        for row in manifest['files']:
            name=row['database']
            relative=PurePosixPath(name)
            if name.startswith('/') or '..' in relative.parts or not name.endswith('.sqlite3'):
                raise ValueError('Unsafe database backup path')
            source=backup/'databases'/name
            target=self.root/name
            if not source.is_file() or self.root not in target.resolve().parents:
                raise ValueError('Missing or unsafe database backup')
            temp=target.with_name(target.name+'.migration-rollback')
            temp.unlink(missing_ok=True)
            if row.get('original_bytes')==0:
                temp.touch()
            else:
                with closing(sqlite3.connect(source.resolve().as_uri()+'?mode=ro',uri=True)) as old:
                    with closing(sqlite3.connect(temp)) as restored:
                        old.backup(restored)
                        if restored.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
                            raise RuntimeError('Database rollback backup is invalid')
            for suffix in ('-wal','-shm'):
                target.with_name(target.name+suffix).unlink(missing_ok=True)
            os.replace(temp,target)
        for name in ('runtime/live-paper.sqlite3','runtime/market.sqlite3',
                     'runtime/commodity.sqlite3','runtime/intelligence-memory.sqlite3'):
            if name not in original_paths:
                path=self.root/name
                for suffix in ('-wal','-shm',''):
                    path.with_name(path.name+suffix).unlink(missing_ok=True)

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
        # Remove obsolete managed Python/shell code, while leaving unknown
        # configuration and retained evidence untouched.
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
        path=self.root/'runtime/live-paper.sqlite3'
        if not path.is_file() or not path.stat().st_size:
            return 'STOPPED'
        try:
            with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
                rows=dict(db.execute("SELECT key,payload FROM live_state WHERE key IN ('controls','operating_intent')"))
            if 'operating_intent' in rows:
                value=json.loads(rows['operating_intent']).get('mode')
                if value not in ('RUNNING','STOPPED'):raise ValueError('Invalid saved operating intent')
                return value
            controls=json.loads(rows.get('controls') or '{}')
            return 'RUNNING' if any(controls.get(k) for k in ('collectors','research','historical','telegram')) else 'STOPPED'
        except (sqlite3.Error,ValueError,TypeError) as exc:
            raise RuntimeError('Cannot determine saved operating intent safely') from exc

    def _collectors_enabled(self) -> bool:
        path=self.root/'runtime/live-paper.sqlite3'
        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
            row=db.execute("SELECT payload FROM live_state WHERE key='controls'").fetchone()
        return bool(json.loads(row[0]).get('collectors')) if row else False

    def _verify_installed(self, manifest: dict) -> bool:
        for row in manifest['files']:
            path=self.root/row['path']
            if not path.is_file() or path.stat().st_size!=row['bytes']:
                return False
            if hashlib.sha256(path.read_bytes()).hexdigest()!=row['sha256']:
                return False
        for name in ('runtime/live-paper.sqlite3','runtime/commodity.sqlite3',
                     'runtime/market.sqlite3','runtime/intelligence-memory.sqlite3'):
            path=self.root/name
            if path.is_file() and path.stat().st_size:
                with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
                    if db.execute('PRAGMA quick_check').fetchone()[0]!='ok':return False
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
        for path in sorted(paths, key=lambda p:len(p.parts)):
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
            if phase=='migrating':
                self._restore_failed_migration_databases(backup,set(record.get('original_databases',[])))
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
        was_active=self.controller.active()
        saved_intent=self._intent()
        original_databases={p.relative_to(self.root).as_posix() for p in self._databases()}
        with zipfile.ZipFile(archive) as src:
            deps_changed = any(not (self.root / name).is_file() or
                               (self.root / name).read_bytes() != src.read(name)
                               for name in ('requirements.txt','requirements-cloud.txt')) or not self._dependencies_healthy()
        db_bytes = sum(tree_bytes(p) for p in self._databases())
        code_bytes = sum(tree_bytes(self.root / d) for d in MANAGED_DIRS)
        venv_bytes = tree_bytes(self.root / '.venv') if deps_changed else 0
        required = db_bytes + code_bytes + venv_bytes + unpacked + 250 * 1024 * 1024
        free = shutil.disk_usage(self.backups).free
        if free < required:
            raise RuntimeError(f'Insufficient free disk: need {required} bytes, have {free} bytes')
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
            if was_active:self.controller.stop()
            self._journal(backup, phase='stopped')
            self._backup_databases(backup)
            self._snapshot_code(backup, deps_changed)
            self._journal(backup, phase='applying')
            self._apply_files(stage, manifest)
            if deps_changed:
                self.install_dependencies()
            self._journal(backup,phase='migrating')
            self.migrate()
            self._fix_database_ownership()
            if self._intent()!=saved_intent:
                raise RuntimeError('Migration changed saved operating intent')
            if not self._verify_installed(manifest):
                raise RuntimeError('Installed file or SQLite integrity verification failed')
            if was_active:
                self._journal(backup, phase='starting')
                self.controller.start()
                require_collection=saved_intent=='RUNNING' and self._collectors_enabled()
                if not self._wait_health(require_new=True,require_collection=require_collection):
                    raise RuntimeError('New service failed deployment or live collection acceptance')
            self._journal(backup, phase='healthy')
            shutil.rmtree(stage)
            return {'status': 'healthy' if was_active else 'updated_service_stopped',
                    'backup': str(backup), 'files': len(manifest['files']),
                    'saved_intent':saved_intent,'service_started':was_active,
                    'collection_acceptance':'passed' if was_active and saved_intent=='RUNNING' and self._collectors_enabled() else 'not_requested',
                    'dependencies_changed': deps_changed}
        except BaseException as exc:
            try:
                if self.controller.active():
                    self.controller.stop()
                phase = json.loads((backup / 'deployment.json').read_text())['phase']
                if phase in ('applying', 'migrating', 'starting'):
                    self._restore_code(backup, record)
                if phase=='migrating':
                    self._restore_failed_migration_databases(backup,original_databases)
                if was_active:self.controller.start()
                recovered = (self._wait_health(require_new=False) if was_active else True)
                self._journal(backup, phase='rolled_back' if recovered else 'failed',
                              failure_category=type(exc).__name__, prior_service_healthy=recovered)
            except Exception as rollback_exc:
                self._journal(backup, phase='failed', failure_category=type(exc).__name__,
                              rollback_failure_category=type(rollback_exc).__name__)
            raise

    def rollback(self, backup: Path | None = None) -> dict:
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
        record = json.loads((backup / 'deployment.json').read_text(encoding='utf-8'))
        was_active = self.controller.active()
        self._journal(backup, phase='rollback_starting', was_active=was_active)
        if was_active:
            self.controller.stop()
        self._restore_code(backup, record)
        if was_active:
            self.controller.start()
            if not self._wait_health(require_new=False):
                raise RuntimeError('Rolled-back service failed health check')
        self._journal(backup, phase='rolled_back')
        return {'status': 'rolled_back', 'backup': str(backup), 'service_restarted': was_active,
                'database_restored': False}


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
    apply = sub.add_parser('apply')
    apply.add_argument('archive', type=Path)
    apply.add_argument('expected_sha256')
    sub.add_parser('rollback')
    args = parser.parse_args()
    if os.name != 'posix' or os.geteuid() != 0:
        parser.error('Production deployment requires root on Linux')
    with deployment_lock(BACKUPS):
        worker = Deployment(ROOT, BACKUPS, SystemdController())
        result = worker.apply(args.archive, args.expected_sha256) if args.action == 'apply' else worker.rollback()
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
