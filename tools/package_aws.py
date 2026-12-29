"""Build a commodity-only Ubuntu transfer archive without touching source data.

Run only while SignalDesk is stopped. SQLite files are copied through backup(),
never by copying a potentially uncheckpointed database file.
"""
import argparse
import hashlib
import json
import socket
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATABASES = (
    'signaldesk.sqlite3',
    'runtime/commodity.sqlite3',
    'runtime/live-paper.sqlite3',
    'runtime/signal-correlation.sqlite3',
)
CONFIG = (
    '.env.example', 'requirements.txt', 'requirements-dev.txt', 'requirements-aws-arm64.txt',
    'runtime/operating-focus.json', 'runtime/angel-instrument-master.json',
    'research/universe.json', 'research/model-registry.json', 'commodity.md',
    'AWS_DEPLOYMENT.md', 'AWS_READINESS.md', 'DATA_SOURCE_MATRIX.md',
    'COMMODITY_ROADMAP.md',
)


def collect_files():
    files = {name: ROOT / name for name in CONFIG}
    for folder, pattern in (('server', '*.py'), ('tools', '*.py'),
                            ('deploy/linux', '*'), ('dist', '*')):
        for path in (ROOT / folder).rglob(pattern):
            if path.is_file() and '__pycache__' not in path.parts:
                files[path.relative_to(ROOT).as_posix()] = path
    missing = [name for name, path in files.items() if not path.is_file()]
    if missing:
        raise FileNotFoundError('Required package inputs absent: ' + ', '.join(missing))
    return files


def backup_database(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True)) as original:
        with closing(sqlite3.connect(target)) as copy:
            original.backup(copy)
            if copy.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise RuntimeError(f'SQLite backup integrity failed: {source}')


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def build(destination):
    destination = destination.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    with socket.socket() as sock:
        sock.settimeout(0.3)
        if sock.connect_ex(('127.0.0.1', 3000)) == 0:
            raise RuntimeError('Local SignalDesk port 3000 is active; stop the service before packaging')
    files = collect_files()
    with tempfile.TemporaryDirectory(prefix='signaldesk-package-') as temp:
        staging = Path(temp)
        for name in DATABASES:
            source = ROOT / name
            if not source.is_file():
                raise FileNotFoundError(f'Required database absent: {name}')
            target = staging / name
            backup_database(source, target)
            files[name] = target
        manifest = {'format': 1, 'scope': 'commodity-only', 'files': [],
                    'excluded': ['.env', '.git', '.venv', 'node_modules',
                                 'runtime/historical', 'runtime/inference',
                                 'equity archives', 'logs', 'model weights']}
        for name, path in sorted(files.items()):
            manifest['files'].append({'path': name, 'bytes': path.stat().st_size,
                                      'sha256': digest(path), 'sqlite_backup': name in DATABASES})
        manifest['total_uncompressed_bytes'] = sum(row['bytes'] for row in manifest['files'])
        content = json.dumps(manifest, indent=2, sort_keys=True).encode() + b'\n'
        with zipfile.ZipFile(destination, 'w', compression=zipfile.ZIP_DEFLATED,
                             compresslevel=6, allowZip64=True) as archive:
            for name, path in sorted(files.items()):
                info = zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = (0o644 << 16)
                with path.open('rb') as source, archive.open(info, 'w', force_zip64=True) as output:
                    for chunk in iter(lambda: source.read(1024 * 1024), b''):
                        output.write(chunk)
            info = zipfile.ZipInfo('PACKAGE_MANIFEST.json', (2020, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o644 << 16)
            archive.writestr(info, content)
        return manifest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('archive', nargs='?', type=Path,
                        default=ROOT / 'release' / 'signaldesk-commodity-aws.zip')
    args = parser.parse_args()
    result = build(args.archive)
    print(json.dumps({'archive': str(args.archive.resolve()),
                      'archive_bytes': args.archive.stat().st_size,
                      'files': len(result['files']),
                      'uncompressed_bytes': result['total_uncompressed_bytes']}))


if __name__ == '__main__':
    main()
