"""Persist a text-send reservation before HTTP; never blindly retry ambiguity."""
import sqlite3
from datetime import datetime,timezone


class FastOutbox:
    def __init__(self,path):
        self.path=path
        with sqlite3.connect(path) as db:
            db.execute('CREATE TABLE IF NOT EXISTS alerts (key TEXT PRIMARY KEY, status TEXT, message_id INTEGER, timestamp TEXT)')

    def send(self,instrument,signal,sender):
        key=f"{instrument['token']}:{signal.direction}:{signal.end.isoformat()}"
        with sqlite3.connect(self.path) as db:
            # Hold unknown sends across later cutoffs too, until manual reconciliation.
            if db.execute('SELECT 1 FROM alerts WHERE status IN (?,?) AND key LIKE ?',('pending','unknown',f"{instrument['token']}:{signal.direction}:%")).fetchone(): return None
            if db.execute('SELECT 1 FROM alerts WHERE key=?',(key,)).fetchone(): return None
            db.execute('INSERT INTO alerts VALUES (?,?,NULL,?)',(key,'pending',datetime.now(timezone.utc).isoformat()))
        title='EARLY DRIFT WATCH' if instrument.get('signal_stage')=='developing' else 'DRIFT WATCH'
        text=(f"{title} | {instrument['symbol']} | {signal.direction}\n"
              f"{signal.end:%d %b %H:%M} IST | 5m | {signal.move_pct:+.2f}%\n"
              'Pattern detected, not an entry instruction. Chart follows if available.')
        try: mid=sender(text)
        except Exception:
            with sqlite3.connect(self.path) as db: db.execute('UPDATE alerts SET status=? WHERE key=?',('unknown',key))
            raise RuntimeError('Text delivery uncertain; held for manual reconciliation') from None
        with sqlite3.connect(self.path) as db: db.execute('UPDATE alerts SET status=?,message_id=? WHERE key=?',('sent',mid,key))
        return mid
