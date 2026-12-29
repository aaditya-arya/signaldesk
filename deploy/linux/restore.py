"""Restore a verified offline backup (uncompressed .sqlite3 or lossless .sqlite3.gz). Stop the service before invoking."""
import argparse
import gzip
import hashlib
import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_CHUNK = 1024 * 1024


def _resolve_entry(backup: Path, item: dict) -> tuple[Path, bool]:
    name = item['database']
    stored = item.get('stored_path')
    if stored:
        sp = Path(stored)
        if sp.is_absolute() or '..' in sp.parts:
            raise ValueError('Invalid stored backup path')
        cand = backup / sp
        if cand.is_file():
            return cand, bool(item.get('compressed') or stored.endswith('.gz'))
    gz = backup / (name + '.gz')
    if gz.is_file():
        return gz, True
    raw = backup / name
    return raw, False


def _decompress_verified(src_gz: Path, dest: Path, expected_sha256: str | None) -> None:
    h = hashlib.sha256()
    with gzip.open(src_gz, 'rb') as reader, dest.open('wb') as writer:
        while chunk := reader.read(_CHUNK):
            h.update(chunk)
            writer.write(chunk)
    if expected_sha256 and h.hexdigest() != expected_sha256:
        raise ValueError(f'Decompressed SHA-256 mismatch for {src_gz.name}')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('backup', type=Path)
    args = parser.parse_args()
    backup = args.backup.resolve()
    manifest = json.loads((backup / 'manifest.json').read_text(encoding='utf-8'))
    planned = []
    for item in manifest['files']:
        name = item['database']
        relative = Path(name)
        if (relative.is_absolute() or '..' in relative.parts or not name.endswith('.sqlite3')
                or (relative.parts[0] != 'runtime' and name != 'signaldesk.sqlite3'
                    and len(relative.parts) != 1)):
            raise ValueError('Invalid backup entry')
        source, is_gz = _resolve_entry(backup, item)
        target = ROOT / (relative if relative.parts[0] == 'runtime' or name == 'signaldesk.sqlite3'
                         else Path('runtime') / relative)
        if not source.is_file() or target.exists() or any(target.with_name(target.name + suffix).exists()
            for suffix in ('-wal', '-shm')):
            raise FileExistsError(f'Backup missing or destination already exists: {name}')
        planned.append((source, is_gz, item.get('original_sha256'), item.get('original_bytes'), target))
    for source, is_gz, expected_sha, orig_bytes, target in planned:
        target.parent.mkdir(parents=True, exist_ok=True)
        if orig_bytes == 0:
            target.touch()
            continue
        if is_gz:
            with tempfile.TemporaryDirectory(prefix='signaldesk-restore-', dir=target.parent) as tmp:
                unpacked = Path(tmp) / 'source.sqlite3'
                _decompress_verified(source, unpacked, expected_sha)
                with closing(sqlite3.connect(unpacked.resolve().as_uri() + '?mode=ro', uri=True)) as original:
                    if original.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                        raise ValueError('Backup integrity check failed')
                    with closing(sqlite3.connect(target)) as restored:
                        original.backup(restored)
        else:
            with closing(sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True)) as original:
                if original.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise ValueError('Backup integrity check failed')
                with closing(sqlite3.connect(target)) as restored:
                    original.backup(restored)


if __name__ == '__main__':
    main()
