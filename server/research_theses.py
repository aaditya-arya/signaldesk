"""Append-only research theses and event reassessments."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import research_store as store

RELATIONS = {
    'new_information', 'confirmation', 'strengthening', 'weakening',
    'contradiction', 'invalidation', 'already_known', 'insufficient_evidence',
}


def initialize(path: Path) -> None:
    with store.connect(path) as db:
        db.executescript('''
        CREATE TABLE IF NOT EXISTS research_theses(
          id TEXT PRIMARY KEY, subject_kind TEXT NOT NULL, subject_id TEXT NOT NULL,
          asset TEXT, catalyst TEXT NOT NULL, opened_at TEXT NOT NULL,
          expires_at TEXT NOT NULL, next_trigger_at TEXT, status TEXT NOT NULL,
          frozen_payload TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS research_theses_lookup
          ON research_theses(subject_kind,subject_id,asset,status,expires_at);
        CREATE TABLE IF NOT EXISTS research_thesis_updates(
          id TEXT PRIMARY KEY, thesis_id TEXT NOT NULL, event_key TEXT NOT NULL,
          assessed_at TEXT NOT NULL, relation TEXT NOT NULL, payload TEXT NOT NULL,
          UNIQUE(thesis_id,event_key),
          FOREIGN KEY(thesis_id) REFERENCES research_theses(id));
        ''')


def _utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('Thesis timestamps must include a timezone')
    return parsed.astimezone(timezone.utc)


def active(path: Path, *, subject_kind: str, subject_id: str | None = None,
           asset: str | None = None, catalyst: str | None = None,
           now: datetime | None = None, limit: int = 8) -> list[dict]:
    if not 1 <= limit <= 20:
        raise ValueError('Thesis retrieval limit must be between 1 and 20')
    initialize(path)
    cutoff = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
    clauses = ["subject_kind=?", "expires_at>?", "status NOT IN ('invalidated','expired')"]
    args: list[object] = [subject_kind, cutoff]
    if subject_id:
        clauses.append('subject_id=?')
        args.append(subject_id)
    elif asset:
        clauses.append('asset=?')
        args.append(asset)
    if catalyst:
        clauses.append('catalyst=?')
        args.append(catalyst)
    args.append(limit)
    with store.connect(path, readonly=True) as db:
        rows = db.execute(
            f"SELECT * FROM research_theses WHERE {' AND '.join(clauses)} "
            'ORDER BY opened_at DESC LIMIT ?', args).fetchall()
        results = []
        for row in rows:
            thesis = dict(row)
            thesis['original'] = json.loads(thesis.pop('frozen_payload'))
            thesis['updates'] = [
                json.loads(update['payload'])
                for update in db.execute(
                    'SELECT payload FROM research_thesis_updates WHERE thesis_id=? ORDER BY assessed_at',
                    (row['id'],))
            ]
            results.append(thesis)
    return results


def freeze(path: Path, *, subject_kind: str, subject_id: str,
           asset: str | None, catalyst: str, event_key: str,
           opened_at: str, expires_at: str, next_trigger_at: str | None,
           payload: dict) -> str:
    if subject_kind not in ('commodity', 'company', 'sector'):
        raise ValueError('Unknown research thesis subject kind')
    if not subject_id or not catalyst or not event_key:
        raise ValueError('Thesis identity and catalyst are required')
    if _utc(expires_at) <= _utc(opened_at):
        raise ValueError('Thesis must expire after it is opened')
    if next_trigger_at and not _utc(opened_at) <= _utc(next_trigger_at) <= _utc(expires_at):
        raise ValueError('Next trigger must fall within the thesis lifetime')
    initialize(path)
    frozen = dict(payload)
    frozen.setdefault('original_event_key', event_key)
    identifier = store.fingerprint([subject_kind, subject_id, catalyst, event_key])
    with store.connect(path) as db:
        prior = db.execute('SELECT frozen_payload FROM research_theses WHERE id=?', (identifier,)).fetchone()
        encoded = store.encode(frozen)
        if prior:
            if prior['frozen_payload'] != encoded:
                raise ValueError('Conflicting frozen thesis; original assessment is immutable')
            return identifier
        db.execute('INSERT INTO research_theses VALUES(?,?,?,?,?,?,?,?,?,?)',
                   (identifier, subject_kind, subject_id, asset, catalyst, opened_at,
                    expires_at, next_trigger_at, 'active', encoded))
    return identifier


def append_update(path: Path, thesis_id: str, *, event_key: str, assessed_at: str,
                  relation: str, payload: dict) -> str:
    if relation not in RELATIONS:
        raise ValueError('Unknown thesis reassessment relation')
    initialize(path)
    identifier = store.fingerprint([thesis_id, event_key])
    with store.connect(path) as db:
        thesis = db.execute('SELECT expires_at,status FROM research_theses WHERE id=?', (thesis_id,)).fetchone()
        if not thesis:
            raise ValueError('Unknown research thesis')
        if _utc(assessed_at) > _utc(thesis['expires_at']) or thesis['status'] == 'invalidated':
            raise ValueError('Expired or invalidated thesis cannot be reassessed')
        value = {'thesis_id': thesis_id, 'event_key': event_key,
                 'assessed_at': assessed_at, 'relation': relation, **payload}
        encoded = store.encode(value)
        previous = db.execute(
            'SELECT payload FROM research_thesis_updates WHERE thesis_id=? AND event_key=?',
            (thesis_id, event_key)).fetchone()
        if previous:
            if previous['payload'] != encoded:
                raise ValueError('Conflicting thesis update for the same event')
            return identifier
        db.execute('INSERT INTO research_thesis_updates VALUES(?,?,?,?,?,?)',
                   (identifier, thesis_id, event_key, assessed_at, relation, encoded))
        if relation == 'invalidation':
            db.execute("UPDATE research_theses SET status='invalidated' WHERE id=?", (thesis_id,))
    return identifier


def expire(path: Path, *, now: datetime | None = None) -> int:
    initialize(path)
    cutoff = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
    with store.connect(path) as db:
        cursor = db.execute(
            "UPDATE research_theses SET status='expired' WHERE status='active' AND expires_at<=?",
            (cutoff,))
        return cursor.rowcount


def bounded_expiry(asset: str, opened_at: str) -> tuple[str, str]:
    """Choose a conservative follow-up window; this is scheduling, not confidence."""
    days = 14 if asset == 'natural_gas' else 30
    opened = _utc(opened_at)
    trigger = opened + timedelta(days=1 if asset == 'natural_gas' else 3)
    expiry = opened + timedelta(days=days)
    return trigger.isoformat(), expiry.isoformat()
