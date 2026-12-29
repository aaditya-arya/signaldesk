"""Generate deterministic FIVE_MINUTE synthetic fixtures; never contacts a service."""
import csv
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path


def make_rows(noise=False):
    rng = random.Random(42)
    start = datetime(2026, 11, 20, 9, 15, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    rows = []
    for i in range(20):
        o, c = (100, 100.08) if i % 2 else (100.08, 100)
        rows.append((o, max(o, c)+.03, min(o, c)-.03, c, 1000))
    p = 100
    for i in range(24):
        # Alternating noisy colors with reproducible random magnitudes.
        change = ((1 if i % 2 else -1) * rng.uniform(.02, .09)) if noise else .03
        close = p + change
        rows.append((p, max(p, close)+.02, min(p, close)-.02, close,
                     rng.randint(750, 1000) if noise else 900))
        p = close
    return [(start+timedelta(minutes=5*i), *row) for i, row in enumerate(rows)]


def main():
    root = Path(__file__).resolve().parent
    for name, noise in [('quiet_drift.csv', False), ('noise.csv', True)]:
        with (root/name).open('w', newline='', encoding='utf-8') as target:
            writer = csv.writer(target)
            writer.writerow(['timestamp', 'open', 'high', 'low', 'close', 'volume'])
            for stamp, *values in make_rows(noise):
                writer.writerow([stamp.isoformat(), *[round(value, 6) for value in values]])
        print('Generated', root/name)


if __name__ == '__main__':
    main()
