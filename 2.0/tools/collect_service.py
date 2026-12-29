"""Restart daily read-only collection. Weekday schedule; not an exchange holiday calendar."""
import argparse
from datetime import datetime
import logging
from pathlib import Path
import subprocess
import sys
import time
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from driftwatch.locking import file_lock


def eligible(now):
    return now.weekday() < 5 and (9, 10) <= (now.hour, now.minute) < (15, 35)


def run(telegram=False):
    runtime = ROOT/'runtime'/'collector'
    runtime.mkdir(parents=True, exist_ok=True)
    stop = runtime/'STOP'
    if stop.exists():
        raise RuntimeError('Remove runtime/collector/STOP explicitly before restarting')
    with file_lock(runtime/'service.lock'):
        retry_after = 0
        while not stop.exists():
            now = datetime.now(ZoneInfo('Asia/Kolkata'))
            if not eligible(now) or time.monotonic() < retry_after:
                time.sleep(15)
                continue
            command = [sys.executable, '-u', 'tools/live_dry_run.py']
            if telegram:
                command.append('--telegram')
            log = runtime/(now.strftime('%Y-%m-%d')+'.log')
            with log.open('a', encoding='utf-8') as output:
                child = subprocess.Popen(command, cwd=ROOT, stdout=output, stderr=output)
                while child.poll() is None:
                    if stop.exists():
                        import json
                        pointer = ROOT/'runtime'/'live'/'latest.json'
                        if pointer.exists():
                            state = json.loads(pointer.read_text())
                            # Only signal the session started by this service.
                            if state.get('pid') == child.pid:
                                Path(state['stop_file']).write_text('Collector service stopped')
                    time.sleep(15)
            logging.info('Collector ended; waiting at least 15 minutes before another attempt')
            retry_after = time.monotonic()+900


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--telegram', action='store_true')
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    run(args.telegram)
