"""Compact, immutable research memory; no automatic prediction promotion.

The original evidence can stay in local archives. Cloud records retain source
identities, publication/acquisition times, checksums and bounded excerpts.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 1


def canonical(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))


def fingerprint(value) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def instant(value: str) -> datetime:
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.tzinfo is None:
        raise ValueError('Timestamp must contain timezone')
    return result.astimezone(timezone.utc)


@contextmanager
def connect(path: Path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('PRAGMA busy_timeout=5000')
    try:
        with db:
            yield db
    finally:
        db.close()


def initialize(path: Path) -> None:
    with connect(path) as db:
        db.executescript('''
        CREATE TABLE IF NOT EXISTS memory_migrations(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS memory_events(
          id TEXT PRIMARY KEY, subject_kind TEXT NOT NULL, subject_id TEXT NOT NULL,
          catalyst TEXT NOT NULL, contract_id TEXT, published_at TEXT NOT NULL,
          acquired_at TEXT NOT NULL, payload TEXT NOT NULL, hash TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS memory_events_lookup ON memory_events(subject_kind,catalyst,published_at);
        CREATE TABLE IF NOT EXISTS memory_sources(
          id TEXT PRIMARY KEY, url TEXT NOT NULL, sha256 TEXT NOT NULL,
          published_at TEXT NOT NULL, acquired_at TEXT NOT NULL, observation_period TEXT,
          provider TEXT, content_type TEXT, bounded_excerpt TEXT, payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS memory_event_sources(
          event_id TEXT NOT NULL, source_id TEXT NOT NULL,
          PRIMARY KEY(event_id,source_id), FOREIGN KEY(event_id) REFERENCES memory_events(id),
          FOREIGN KEY(source_id) REFERENCES memory_sources(id));
        CREATE TABLE IF NOT EXISTS memory_assessments(
          id TEXT PRIMARY KEY, event_id TEXT NOT NULL, frozen_at TEXT NOT NULL,
          direction TEXT, mechanism TEXT, confidence_basis TEXT,
          payload TEXT NOT NULL, hash TEXT NOT NULL,
          FOREIGN KEY(event_id) REFERENCES memory_events(id));
        CREATE TABLE IF NOT EXISTS memory_assessment_sources(
          assessment_id TEXT NOT NULL, source_id TEXT NOT NULL,
          PRIMARY KEY(assessment_id,source_id),
          FOREIGN KEY(assessment_id) REFERENCES memory_assessments(id),
          FOREIGN KEY(source_id) REFERENCES memory_sources(id));
        CREATE TABLE IF NOT EXISTS memory_outcomes(
          id TEXT PRIMARY KEY, assessment_id TEXT NOT NULL, horizon TEXT NOT NULL,
          observed_at TEXT NOT NULL, measured_at TEXT NOT NULL,
          payload TEXT NOT NULL, hash TEXT NOT NULL,
          UNIQUE(assessment_id,horizon),
          FOREIGN KEY(assessment_id) REFERENCES memory_assessments(id));
        CREATE TABLE IF NOT EXISTS memory_analogues(
          assessment_id TEXT NOT NULL, analogue_assessment_id TEXT NOT NULL,
          score REAL NOT NULL, basis TEXT NOT NULL,
          PRIMARY KEY(assessment_id,analogue_assessment_id));
        CREATE TABLE IF NOT EXISTS memory_feedback(
          id TEXT PRIMARY KEY, evaluated_at TEXT NOT NULL, cutoff TEXT NOT NULL,
          cohort_hash TEXT NOT NULL, payload TEXT NOT NULL,
          validated INTEGER NOT NULL DEFAULT 0 CHECK(validated IN (0,1)));
        CREATE TABLE IF NOT EXISTS memory_legacy(
          id TEXT PRIMARY KEY, source_database_sha256 TEXT NOT NULL,
          source_build_id TEXT NOT NULL, event_id TEXT NOT NULL,
          event_public_at TEXT, source_url TEXT, source_sha256 TEXT,
          payload TEXT NOT NULL, retrospective INTEGER NOT NULL DEFAULT 1,
          verified_training_eligible INTEGER NOT NULL DEFAULT 0);
        ''')
        db.execute('INSERT OR IGNORE INTO memory_migrations VALUES(?,?)',
                   (SCHEMA_VERSION, datetime.now(timezone.utc).isoformat()))


def _immutable_insert(db, table: str, identifier: str, fields: tuple, values: tuple) -> None:
    existing = db.execute(f'SELECT {",".join(fields)} FROM {table} WHERE id=?', (identifier,)).fetchone()
    if existing:
        if tuple(existing) != values:
            raise ValueError(f'Conflicting immutable {table} record: {identifier}')
        return
    columns = ('id',) + fields
    db.execute(f'INSERT INTO {table}({",".join(columns)}) VALUES({",".join("?" for _ in columns)})',
               (identifier,) + values)


def add_event(path: Path, event: dict) -> str:
    required = ('subject_kind','subject_id','catalyst','published_at','acquired_at')
    if any(not event.get(key) for key in required):
        raise ValueError('Event identity and source timing required')
    if event['subject_kind'] not in ('company','commodity'):
        raise ValueError('Unknown subject type')
    if instant(event['published_at']) > instant(event['acquired_at']):
        raise ValueError('Acquisition precedes publication')
    identifier = event.get('id') or fingerprint([event['subject_kind'],event['subject_id'],
                                                  event.get('contract_id'),event['catalyst'],event['published_at']])
    payload = canonical(event)
    values = (event['subject_kind'],event['subject_id'],event['catalyst'],event.get('contract_id'),
              event['published_at'],event['acquired_at'],payload,fingerprint(event))
    with connect(path) as db:
        _immutable_insert(db,'memory_events',identifier,
                          ('subject_kind','subject_id','catalyst','contract_id','published_at','acquired_at','payload','hash'),values)
    return identifier


def add_source(path: Path, source: dict) -> str:
    required = ('url','sha256','published_at','acquired_at')
    if any(not source.get(key) for key in required):
        raise ValueError('Source attribution and timing required')
    if instant(source['published_at']) > instant(source['acquired_at']):
        raise ValueError('Source acquisition precedes publication')
    if len(source.get('bounded_excerpt') or '') > 4000:
        raise ValueError('Excerpt must be bounded')
    identifier = source.get('id') or fingerprint([source['url'],source['sha256']])
    values = (source['url'],source['sha256'],source['published_at'],source['acquired_at'],
              source.get('observation_period'),source.get('provider'),source.get('content_type'),
              source.get('bounded_excerpt'),canonical(source))
    with connect(path) as db:
        _immutable_insert(db,'memory_sources',identifier,
                          ('url','sha256','published_at','acquired_at','observation_period','provider',
                           'content_type','bounded_excerpt','payload'),values)
    return identifier


def attach_source(path: Path, event_id: str, source_id: str) -> None:
    with connect(path) as db:
        db.execute('INSERT OR IGNORE INTO memory_event_sources VALUES(?,?)',(event_id,source_id))


def freeze_assessment(path: Path, event_id: str, frozen_at: str, assessment: dict,
                      source_ids: list[str]) -> str:
    cutoff = instant(frozen_at)
    if not source_ids:
        raise ValueError('Frozen assessment needs at least one retained source')
    with connect(path) as db:
        event = db.execute('SELECT published_at FROM memory_events WHERE id=?',(event_id,)).fetchone()
        if not event or instant(event['published_at']) > cutoff:
            raise ValueError('Unknown or future event')
        for source_id in set(source_ids):
            source = db.execute('SELECT published_at,acquired_at FROM memory_sources WHERE id=?',(source_id,)).fetchone()
            linked = db.execute('SELECT 1 FROM memory_event_sources WHERE event_id=? AND source_id=?',
                                (event_id,source_id)).fetchone()
            if not source or not linked or max(instant(source['published_at']),instant(source['acquired_at'])) > cutoff:
                raise ValueError('Evidence was unavailable at assessment time')
        identifier = assessment.get('id') or fingerprint([event_id,frozen_at,assessment,sorted(set(source_ids))])
        values = (event_id,frozen_at,assessment.get('direction'),assessment.get('mechanism'),
                  assessment.get('confidence_basis'),canonical(assessment),fingerprint(assessment))
        _immutable_insert(db,'memory_assessments',identifier,
                          ('event_id','frozen_at','direction','mechanism','confidence_basis','payload','hash'),values)
        for source_id in set(source_ids):
            db.execute('INSERT OR IGNORE INTO memory_assessment_sources VALUES(?,?)',(identifier,source_id))
    return identifier


def add_outcome(path: Path, assessment_id: str, horizon: str, outcome: dict) -> str:
    if not horizon or not outcome.get('observed_at') or not outcome.get('measured_at'):
        raise ValueError('Observed and measurement times required')
    with connect(path) as db:
        assessment = db.execute('SELECT frozen_at FROM memory_assessments WHERE id=?',(assessment_id,)).fetchone()
        if not assessment or instant(outcome['observed_at']) <= instant(assessment['frozen_at']):
            raise ValueError('Outcome must follow frozen assessment')
        if instant(outcome['measured_at']) < instant(outcome['observed_at']):
            raise ValueError('Outcome measured before observation')
        identifier = fingerprint([assessment_id,horizon])
        values = (assessment_id,horizon,outcome['observed_at'],outcome['measured_at'],
                  canonical(outcome),fingerprint(outcome))
        _immutable_insert(db,'memory_outcomes',identifier,
                          ('assessment_id','horizon','observed_at','measured_at','payload','hash'),values)
    return identifier
