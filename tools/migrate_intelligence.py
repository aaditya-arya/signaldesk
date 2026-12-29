"""Selectively export compact retrospective knowledge, never raw PDF blobs.

Run against a retained local historical database. The destination is a NEW
SQLite file for separate review and transfer; source is opened read-only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from server import intelligence_memory as memory

ROOT = Path(__file__).resolve().parents[1]


def file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def compact_snapshot(snapshot: dict) -> dict:
    event = snapshot.get('event') or {}
    outcomes = snapshot.get('outcomes') or {}
    return {
        'kind': 'retrospective_historical_reconstruction',
        'event': {k: event.get(k) for k in ('id','canonical_key','company','symbol','title',
                  'kind','segment','economic_development','public_at','public_lower',
                  'publication_precision','source_url','source_sha256','contract_status')},
        'features': snapshot.get('features') or {},
        'outcomes': {k: {f: v.get(f) for f in ('status','outcome_public_after',
                     'stock_return_pct','benchmark_return_pct','excess_return_pct',
                     'price_sources','label_is_verified')}
                     for k,v in outcomes.items() if isinstance(v,dict)},
        'eligibility': snapshot.get('eligibility'),
        'flags': snapshot.get('flags') or [],
        'training_exclusions': snapshot.get('training_exclusions') or [],
        'prospective_assessment': False,
        'independently_verified': False,
        'verified_training_eligible': False,
    }


def export(source: Path, destination: Path, *, source_sha256: str | None = None) -> dict:
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if source == destination or not source.is_file():
        raise ValueError('Source must be an existing separate SQLite file')
    if destination.exists():
        raise FileExistsError('Refusing to overwrite a previous migration')
    source_sha256 = source_sha256 or file_hash(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)) as original:
        build = original.execute('''SELECT build_id FROM research_snapshots
                GROUP BY build_id ORDER BY COUNT(*) DESC, MAX(rowid) DESC LIMIT 1''').fetchone()
        if not build:
            raise ValueError('No historical snapshots available for migration')
        build_id = build[0]
        memory.initialize(destination)
        count = 0
        with memory.connect(destination) as target:
            for row_id, raw in original.execute('SELECT id,payload FROM research_snapshots WHERE build_id=? ORDER BY id',(build_id,)):
                snapshot = json.loads(raw)
                compact = compact_snapshot(snapshot)
                event = compact['event']
                if not event.get('id') or not event.get('public_at') or not event.get('source_url'):
                    continue
                target.execute('INSERT INTO memory_legacy VALUES(?,?,?,?,?,?,?,?,?,0)',
                               (row_id, source_sha256, build_id, event['id'], event['public_at'],
                                event['source_url'], event.get('source_sha256'), memory.canonical(compact), 1))
                count += 1
    return {'source_sha256': source_sha256, 'source_build_id': build_id,
            'retrospective_records': count, 'destination': str(destination),
            'destination_bytes': destination.stat().st_size,
            'verified_training_labels_added': 0}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', type=Path, default=ROOT/'runtime/historical/epc.sqlite3')
    parser.add_argument('--destination', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(export(args.source,args.destination), sort_keys=True))


if __name__ == '__main__':
    main()
