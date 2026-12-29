"""Explicit local/SSH operator activation; never starts a service or sends alerts."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import tempfile
from pathlib import Path

from server import live_paper, operating_focus, operation

ROOT = Path(__file__).resolve().parents[1]


def configure(mode: str, intent: str, *, root: Path = ROOT, service_active=False) -> dict:
    if mode not in operating_focus.MODES or intent not in ('RUNNING', 'STOPPED'):
        raise ValueError('Unknown mode or intent')
    if mode == 'stopped' and intent != 'STOPPED':
        raise ValueError('Stopped focus cannot have RUNNING intent')
    if service_active:
        raise RuntimeError('Stop the service before changing operating focus')
    root = Path(root).resolve()
    focus = root / 'runtime/operating-focus.json'
    database = root / 'runtime/live-paper.sqlite3'
    focus.parent.mkdir(parents=True, exist_ok=True)
    live_paper.initialize(database)
    # On activation, write the scope before RUNNING intent. On deactivation,
    # persist STOPPED intent before narrowing the scope. Both orders fail closed.
    def write_focus():
        with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=focus.parent,
                                         prefix='.operating-focus-', delete=False) as stream:
            json.dump({'mode': mode}, stream, sort_keys=True)
            stream.write('\n')
            pending = Path(stream.name)
        try:
            os.replace(pending, focus)
        finally:
            pending.unlink(missing_ok=True)
    if intent == 'RUNNING':
        write_focus()
    operation.apply(database, live_paper.DEFAULTS, intent=intent,
                    origin='authenticated_cloud_operator',
                    reason=f'Explicit operator selection: {mode}/{intent}')
    if intent == 'STOPPED':
        write_focus()
    return {'mode': mode, 'intent': intent, 'service_started': False}


def main() -> None:
    parser = argparse.ArgumentParser(description='Change SignalDesk operating mode while service is stopped')
    parser.add_argument('--mode', choices=sorted(operating_focus.MODES), required=True)
    parser.add_argument('--intent', choices=('RUNNING', 'STOPPED'), required=True)
    args = parser.parse_args()
    if os.name != 'posix' or os.geteuid() != __import__('pwd').getpwnam('signaldesk').pw_uid:
        parser.error('Run on the cloud host as the dedicated signaldesk OS user over authenticated SSH')
    active = subprocess.run(['systemctl', 'is-active', '--quiet', 'signaldesk.service'],
                            check=False).returncode == 0
    print(json.dumps(configure(args.mode, args.intent, service_active=active)))


if __name__ == '__main__':
    main()
