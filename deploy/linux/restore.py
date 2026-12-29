"""Restore a verified offline backup. Stop the service before invoking."""
import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('backup', type=Path)
    args = parser.parse_args()
    backup = args.backup.resolve()
    manifest = json.loads((backup / 'manifest.json').read_text(encoding='utf-8'))
    planned=[]
    for item in manifest['files']:
        name = item['database']
        relative=Path(name)
        if (relative.is_absolute() or '..' in relative.parts or not name.endswith('.sqlite3')
                or (relative.parts[0] != 'runtime' and name != 'signaldesk.sqlite3'
                    and len(relative.parts) != 1)):
            raise ValueError('Invalid backup entry')
        source=backup/relative
        target=ROOT/(relative if relative.parts[0]=='runtime' or name=='signaldesk.sqlite3'
                     else Path('runtime')/relative)
        if not source.is_file() or target.exists() or any(target.with_name(target.name+suffix).exists()
            for suffix in ('-wal','-shm')):
            raise FileExistsError(f'Backup missing or destination already exists: {name}')
        planned.append((source,target))
    for source,target in planned:
        target.parent.mkdir(parents=True,exist_ok=True)
        with closing(sqlite3.connect(source.resolve().as_uri()+'?mode=ro', uri=True)) as original:
            if original.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise ValueError('Backup integrity check failed')
            with closing(sqlite3.connect(target)) as restored:
                original.backup(restored)


if __name__ == '__main__':
    main()
