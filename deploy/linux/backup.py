"""Consistent SQLite backups, with source databases retained."""
import argparse
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    destination = args.destination.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    if destination == ROOT / 'runtime' or (ROOT / 'runtime') in destination.parents:
        parser.error('Use a separate backup destination')
    manifest = []
    databases = list((ROOT / 'runtime').rglob('*.sqlite3'))
    if (ROOT / 'signaldesk.sqlite3').is_file():
        databases.append(ROOT / 'signaldesk.sqlite3')
    for source in sorted(databases):
        relative=source.relative_to(ROOT)
        target = destination / relative
        target.parent.mkdir(parents=True,exist_ok=True)
        with closing(sqlite3.connect(source.resolve().as_uri()+'?mode=ro', uri=True)) as original:
            with closing(sqlite3.connect(target)) as copy:
                original.backup(copy)
                ok = copy.execute('PRAGMA integrity_check').fetchone()[0]
        if ok != 'ok':
            raise RuntimeError(f'Backup integrity check failed for {source.name}')
        manifest.append({'database': relative.as_posix(), 'bytes': target.stat().st_size})
    (destination / 'manifest.json').write_text(json.dumps({
        'created_at': datetime.now(timezone.utc).isoformat(), 'files': manifest
    }, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
