"""Validate every member of a fresh cloud bootstrap before extraction."""
from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from pathlib import Path, PurePosixPath


def verify(archive: Path, expected_sha256: str | None = None) -> dict:
    archive = Path(archive)
    if expected_sha256:
        got = hashlib.sha256(archive.read_bytes()).hexdigest()
        if got != expected_sha256.lower():
            raise ValueError('Archive checksum mismatch')
    with zipfile.ZipFile(archive) as source:
        names = source.namelist()
        if names.count('PACKAGE_MANIFEST.json') != 1 or len(names) != len(set(names)):
            raise ValueError('Missing or duplicate package manifest/member')
        manifest = json.loads(source.read('PACKAGE_MANIFEST.json'))
        if manifest.get('scope') != 'fresh_unified_cloud_bootstrap' or manifest.get('default_mode') != 'stopped':
            raise ValueError('Wrong bootstrap scope or default mode')
        rows = manifest.get('files') or []
        listed = {r['path']: r for r in rows}
        if len(listed) != len(rows) or set(listed) != set(names) - {'PACKAGE_MANIFEST.json'}:
            raise ValueError('Manifest does not match archive members')
        for name, row in listed.items():
            path = PurePosixPath(name)
            if (name.startswith('/') or '\\' in name or '..' in path.parts or
                    name.startswith(('.git/', '.venv/', 'node_modules/', 'runtime/historical/')) or
                    name.endswith(('.sqlite3', '.env', '.pem', '.key')) or
                    name == 'runtime/operating-focus.json'):
                raise ValueError('Unsafe package member')
            data = source.read(name)
            if len(data) != row['bytes'] or hashlib.sha256(data).hexdigest() != row['sha256']:
                raise ValueError('Package member integrity failure')
        if sum(r['bytes'] for r in rows) != manifest['total_uncompressed_bytes']:
            raise ValueError('Total size mismatch')
        return {'files': len(rows), 'uncompressed_bytes': manifest['total_uncompressed_bytes']}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('archive', type=Path)
    parser.add_argument('--sha256')
    args = parser.parse_args()
    print(json.dumps(verify(args.archive, args.sha256), sort_keys=True))


if __name__ == '__main__':
    main()
