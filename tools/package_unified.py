"""Fresh unified cloud bootstrap; deliberately excludes Windows runtime state.

The archive contains no SQLite database, local operating controls or secrets.
Selective historical records are exported separately by migrate_intelligence.py.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SINGLE = (
    '.env.example', 'requirements.txt', 'requirements-cloud.txt', 'requirements-aws-arm64.txt',
    'research/universe.json', 'research/model-registry.json',
    'runtime/angel-instrument-master.json',
)
FOLDERS = (
    ('server', '.py'), ('tools', '.py'), ('deploy/linux', ('.py', '.sh', '.service')),
    ('dist', ('.html', '.js', '.css', '.json', '.svg', '.png', '.ico', '.woff', '.woff2')),
)
EXCLUDED = ('runtime databases and local controls', 'historical source archives',
            'credentials and .env', 'virtual environments', 'node_modules',
            'Git history', 'model weights', 'inference caches', 'logs')


def sources(root: Path = ROOT) -> dict[str, Path]:
    root = Path(root)
    files = {name: root / name for name in SINGLE}
    for folder, suffixes in FOLDERS:
        for path in (root / folder).rglob('*'):
            if (path.is_file() and '__pycache__' not in path.parts
                    and path.suffix in ((suffixes,) if isinstance(suffixes, str) else suffixes)):
                files[path.relative_to(root).as_posix()] = path
    # Deployment helpers need the systemd unit, which has no suffix.
    files['deploy/linux/signaldesk.service'] = root / 'deploy/linux/signaldesk.service'
    missing = [name for name, path in files.items() if not path.is_file()]
    if missing:
        raise FileNotFoundError('Missing bootstrap files: ' + ', '.join(missing))
    if not (root / 'dist/index.html').is_file():
        raise FileNotFoundError('Build the frontend before packaging')
    for name in files:
        if name.endswith(('.sqlite3', '.env', '.pem', '.key')) or name in (
                'runtime/operating-focus.json', 'runtime/live-paper.sqlite3'):
            raise ValueError('Private operating state in bootstrap: ' + name)
    return files


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def build(destination: Path, *, root: Path = ROOT) -> dict:
    destination = Path(destination).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    files = sources(root)
    rows = [{'path': name, 'bytes': path.stat().st_size, 'sha256': digest(path)}
            for name, path in sorted(files.items())]
    manifest = {'format': 2, 'scope': 'fresh_unified_cloud_bootstrap',
                'default_mode': 'stopped', 'contains_credentials': False,
                'files': rows, 'excluded': EXCLUDED,
                'total_uncompressed_bytes': sum(row['bytes'] for row in rows)}
    with zipfile.ZipFile(destination, 'w', compression=zipfile.ZIP_DEFLATED,
                         compresslevel=6, allowZip64=True) as archive:
        for name, path in sorted(files.items()):
            info = zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o644 << 16)
            with path.open('rb') as source, archive.open(info, 'w', force_zip64=True) as target:
                for block in iter(lambda: source.read(1024 * 1024), b''):
                    target.write(block)
        archive.writestr('PACKAGE_MANIFEST.json', json.dumps(manifest, indent=2, sort_keys=True) + '\n')
    return {'archive': str(destination), 'archive_bytes': destination.stat().st_size,
            'archive_sha256': digest(destination), 'files': len(rows),
            'uncompressed_bytes': manifest['total_uncompressed_bytes']}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('archive', nargs='?', type=Path,
                        default=ROOT / 'release/signaldesk-unified-bootstrap.zip')
    args = parser.parse_args()
    print(json.dumps(build(args.archive), sort_keys=True))


if __name__ == '__main__':
    main()
