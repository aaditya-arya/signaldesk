"""Explicit, checksum-pinned import of selected retrospective research rows.

This is separate from code deployment and never marks records as verified.
Dry-run is the default. Run as the application OS user after reviewing the file.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from server import intelligence_memory

FIELDS = ('id','source_database_sha256','source_build_id','event_id','event_public_at',
          'source_url','source_sha256','payload','retrospective','verified_training_eligible')


def import_file(source: Path, target: Path, expected_sha256: str, *, apply=False) -> dict:
    source, target = Path(source).resolve(), Path(target).resolve()
    if source == target or not source.is_file():
        raise ValueError('A separate existing source export is required')
    if len(expected_sha256) != 64 or any(c not in '0123456789abcdef' for c in expected_sha256.lower()):
        raise ValueError('Expected SHA-256 must be 64 hex characters')
    digest = hashlib.sha256()
    with source.open('rb') as stream:
        for block in iter(lambda: stream.read(1024*1024), b''):
            digest.update(block)
    if digest.hexdigest() != expected_sha256.lower():
        raise ValueError('Historical export checksum mismatch')
    with closing(sqlite3.connect(source.as_uri()+'?mode=ro',uri=True)) as original:
        if original.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise ValueError('Historical export SQLite integrity failed')
        rows=original.execute('SELECT '+','.join(FIELDS)+' FROM memory_legacy ORDER BY id').fetchall()
    if not rows:
        raise ValueError('Historical export contains no selected records')
    for row in rows:
        payload=json.loads(row[7])
        if row[8] != 1 or row[9] != 0 or payload.get('prospective_assessment') is not False or payload.get('verified_training_eligible') is not False:
            raise ValueError('Historical export contains ineligible or promoted records')
    result={'source_sha256':expected_sha256.lower(),'retrospective_records':len(rows),
            'verified_training_labels_added':0,'target':str(target),'applied':False}
    if not apply:
        return result
    intelligence_memory.initialize(target)
    with intelligence_memory.connect(target) as db:
        for row in rows:
            previous=db.execute('SELECT '+','.join(FIELDS[1:])+' FROM memory_legacy WHERE id=?',(row[0],)).fetchone()
            if previous and tuple(previous)!=tuple(row[1:]):
                raise ValueError('Conflicting retained historical record: '+row[0])
            if not previous:
                db.execute('INSERT INTO memory_legacy VALUES(?,?,?,?,?,?,?,?,?,?)',row)
    result['applied']=True
    return result


def main() -> None:
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--expected-sha256',required=True)
    parser.add_argument('--target',type=Path,default=Path('/opt/signaldesk/runtime/intelligence-memory.sqlite3'))
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    print(json.dumps(import_file(args.source,args.target,args.expected_sha256,apply=args.apply),sort_keys=True))


if __name__=='__main__':
    main()
