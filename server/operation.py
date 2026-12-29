"""Durable user intent and component preferences, separate from process liveness."""
import json
import os
import tempfile
from pathlib import Path
from . import research_store as store

COMPONENTS = ('collectors', 'research', 'historical', 'telegram')


def initialize(db, defaults, *, fresh_cloud=False):
    db.execute('CREATE TABLE IF NOT EXISTS live_schema_migrations(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)')
    migrated=db.execute('SELECT 1 FROM live_schema_migrations WHERE version=1').fetchone()
    if not migrated:
        db.execute('CREATE TABLE IF NOT EXISTS live_control_audit(id INTEGER PRIMARY KEY,at TEXT,pid INTEGER,origin TEXT,reason TEXT,before_state TEXT,after_state TEXT)')
        row = db.execute("SELECT payload FROM live_state WHERE key='controls'").fetchone()
        settings = {**defaults, **(json.loads(row[0]) if row else {})}
        # Preserve a saved STOPPED intent; a code migration cannot authorize RUNNING.
        # A fresh cloud database starts paused. An existing commodity installation
        # without v1 intent inherits its saved controls rather than being reset.
        fresh = fresh_cloud and os.getenv('SIGNALDESK_CLOUD_BOOTSTRAP')=='1'
        mode = ('STOPPED' if fresh else
                'RUNNING' if any(settings[k] for k in COMPONENTS) else 'STOPPED')
        db.execute('INSERT OR IGNORE INTO live_state VALUES(?,?)', ('operating_intent', store.encode({
            'mode': mode, 'changed_at': store.stamp(),
            'origin': 'new_cloud_bootstrap' if fresh else 'legacy_settings_migration',
            'reason': 'New cloud installation requires explicit activation' if fresh
                      else 'Migrated saved controls without changing their enabled state'})))
        db.execute('INSERT INTO live_schema_migrations VALUES(1,?)',(store.stamp(),))
    audit=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='live_control_audit'").fetchone()
    intent=db.execute("SELECT 1 FROM live_state WHERE key='operating_intent'").fetchone()
    if not audit or not intent:
        raise RuntimeError('Live controls schema v1 is incomplete; review database before starting workers')
    db.execute('''CREATE TABLE IF NOT EXISTS live_mode_audit(
        id INTEGER PRIMARY KEY, at TEXT NOT NULL, origin TEXT NOT NULL,
        old_mode TEXT NOT NULL, new_mode TEXT NOT NULL, result TEXT NOT NULL)''')
    db.execute('INSERT OR IGNORE INTO live_schema_migrations VALUES(2,?)',(store.stamp(),))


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


def change_focus(path, focus_file, new_mode, *, origin='authenticated_dashboard'):
    from . import operating_focus
    if new_mode not in operating_focus.MODES:
        raise ValueError('Unknown operating focus')
    focus_file=Path(focus_file)
    previous=json.loads(focus_file.read_text(encoding='utf-8')) if focus_file.exists() else {}
    if not isinstance(previous,dict):raise ValueError('Existing operating focus is invalid')
    old_mode=previous.get('mode','stopped')
    with store.connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        initialize(db,{})
        cursor=db.execute('INSERT INTO live_mode_audit(at,origin,old_mode,new_mode,result) VALUES(?,?,?,?,?)',
                          (store.stamp(),origin[:120],old_mode,new_mode,'pending'))
        audit_id=cursor.lastrowid
    focus_file.parent.mkdir(parents=True,exist_ok=True)
    try:
        with tempfile.NamedTemporaryFile('w',encoding='utf-8',dir=focus_file.parent,
                                         prefix='.operating-focus-',delete=False) as stream:
            json.dump({**previous,'mode':new_mode},stream,sort_keys=True)
            stream.write('\n')
            pending=Path(stream.name)
        os.replace(pending,focus_file)
    except Exception:
        with store.connect(path) as db:
            db.execute('UPDATE live_mode_audit SET result=? WHERE id=?',('failed',audit_id))
        raise
    finally:
        if 'pending' in locals():pending.unlink(missing_ok=True)
    with store.connect(path) as db:
        db.execute('UPDATE live_mode_audit SET result=? WHERE id=?',('applied_restart_required',audit_id))
    return {'previous_mode':old_mode,'selected_mode':new_mode,'audit_id':audit_id,'restart_required':old_mode!=new_mode}
