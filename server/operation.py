"""Durable user intent and component preferences, separate from process liveness."""
import json
import os
from . import research_store as store

COMPONENTS = ('collectors', 'research', 'historical', 'telegram')


def initialize(db, defaults):
    db.execute('CREATE TABLE IF NOT EXISTS live_control_audit(id INTEGER PRIMARY KEY,at TEXT,pid INTEGER,origin TEXT,reason TEXT,before_state TEXT,after_state TEXT)')
    row = db.execute("SELECT payload FROM live_state WHERE key='controls'").fetchone()
    settings = {**defaults, **(json.loads(row[0]) if row else {})}
    # Never auto-resume a legacy stopped database merely by installing an update.
    mode = 'RUNNING' if any(settings[k] for k in COMPONENTS) else 'STOPPED'
    db.execute('INSERT OR IGNORE INTO live_state VALUES(?,?)', ('operating_intent', store.encode({
        'mode': mode, 'changed_at': store.stamp(), 'origin': 'legacy_settings_migration',
        'reason': 'Migrated saved controls without changing their enabled state'})))


def snapshot(path, defaults=None):
    with store.connect(path, readonly=True) as db:
        rows = {r['key']: json.loads(r['payload']) for r in db.execute(
            "SELECT key,payload FROM live_state WHERE key IN ('controls','operating_intent')")}
    settings = {**(defaults or {}), **rows.get('controls', {})}
    intent = rows.get('operating_intent') or {'mode': 'RUNNING' if any(settings.get(k) for k in COMPONENTS) else 'STOPPED'}
    effective = dict(settings)
    if intent['mode'] != 'RUNNING':
        effective.update({k: False for k in COMPONENTS})
    return {'intent': intent, 'component_preferences': settings, 'effective_controls': effective}


def apply(path, defaults, updates=None, *, intent=None, origin='local_python', reason='Explicit control change'):
    if intent not in (None, 'RUNNING', 'STOPPED'):
        raise ValueError('Operating intent must be RUNNING or STOPPED')
    updates = dict(updates or {})
    with store.connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        initialize(db, defaults)
        rows = {r['key']: json.loads(r['payload']) for r in db.execute(
            "SELECT key,payload FROM live_state WHERE key IN ('controls','operating_intent')")}
        before = {'intent': rows['operating_intent'], 'component_preferences': {**defaults, **rows['controls']}}
        settings = dict(before['component_preferences'])
        # Legacy Pause All means stop intent, not erase the saved component profile.
        if all(k in updates for k in COMPONENTS):
            if not any(updates[k] for k in COMPONENTS):
                intent = intent or 'STOPPED'
                updates = {k: v for k, v in updates.items() if k not in COMPONENTS}
            elif all(updates[k] for k in COMPONENTS):
                intent = intent or 'RUNNING'
        settings.update(updates)
        settings['level3'] = False
        desired = before['intent']
        if intent is not None:
            desired = {'mode': intent, 'changed_at': store.stamp(), 'origin': origin[:120], 'reason': reason[:400]}
        after = {'intent': desired, 'component_preferences': settings}
        for key, value in [('controls', settings), ('operating_intent', desired)]:
            db.execute('INSERT INTO live_state VALUES(?,?) ON CONFLICT(key) DO UPDATE SET payload=excluded.payload', (key, store.encode(value)))
        db.execute('INSERT INTO live_control_audit(at,pid,origin,reason,before_state,after_state) VALUES(?,?,?,?,?,?)',
                   (store.stamp(), os.getpid(), origin[:120], reason[:400], store.encode(before), store.encode(after)))
    return snapshot(path, defaults)['effective_controls']
