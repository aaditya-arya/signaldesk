"""Read-only disk and project size check."""
import shutil
from pathlib import Path

root = Path(__file__).resolve().parents[2]
usage = shutil.disk_usage(root)
print(f'Filesystem free {usage.free / 2**30:.2f} GiB of {usage.total / 2**30:.2f} GiB')
for folder in ('runtime', 'dist', '.venv'):
    path = root / folder
    size = sum(item.stat().st_size for item in path.rglob('*') if item.is_file()) if path.exists() else 0
    print(f'{folder}: {size / 2**30:.2f} GiB')
if usage.free < 2 * 2**30:
    raise SystemExit('Less than 2 GiB disk free')
