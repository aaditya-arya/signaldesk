"""Offline disk accounting. Filesystem block counts measure allocation, not logical size."""
import math
import shutil
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path
from statistics import median

MIB = 1024**2
RESERVE = 3072*MIB


def allocation(path):
    stat = path.stat()
    return stat.st_blocks*512 if hasattr(stat,'st_blocks') else stat.st_size


def snapshot(root, backups, databases, *, staging_bytes, code_bytes, environment_bytes=0):
    files, tables = {}, {}
    for path in databases:
        if not path.is_file():
            continue
        key = path.relative_to(root).as_posix()
        files[key] = allocation(path)
        for suffix in ('-wal','-shm'):
            sidecar=Path(str(path)+suffix)
            if sidecar.exists():
                files[key+suffix] = allocation(sidecar)
        # Keep expensive page scans off the managed host.
        if files[key] and files[key] <= 32*MIB:
            try:
                with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.2)) as db:
                    tables[key]=dict(db.execute('SELECT name,sum(pgsize) FROM dbstat GROUP BY name'))
            except sqlite3.Error:
                pass
    dirs={}
    for folder in [*backups.glob('*/'),root/'runtime/cache',root/'runtime/logs',root/'runtime/validation']:
        if folder.is_dir() and not folder.is_symlink():
            dirs[folder.name]=sum(allocation(p) for p in folder.rglob('*') if not p.is_symlink())
    sizes=[p.stat().st_size for p in databases if p.is_file()]
    # Conservative fallback for an unverified compression ratio.
    backup=max([int(sum(sizes)*.85)+code_bytes]+[v for k,v in dirs.items() if k.startswith('update-')])
    return dict(day=date.today().isoformat(),databases=files,tables=tables,directories=dirs,
                **plan(shutil.disk_usage(root).free,backup,max(sizes,default=0),staging_bytes,environment_bytes))


def plan(free, backup, largest, staging, environment=0):
    steady=backup+environment
    peak=steady+largest+staging+250*MIB
    required=max(peak,steady+RESERVE)
    return dict(free_bytes=free,required_bytes=required,peak_bytes=peak,rollback_bytes=steady,
                post_free_bytes=free-steady,margin=free-required)


def trend(history):
    days=sorted({r['day']:r for r in history}.values(),key=lambda r:r['day'])[-15:]
    deltas=[]
    for left,right in zip(days,days[1:]):
        if (date.fromisoformat(right['day'])-date.fromisoformat(left['day'])).days!=1:
            deltas=[]
            continue
        item={'day':right['day'],'margin_loss':left['margin']-right['margin']}
        for key in ('databases','directories'):
            item[key]={n:right[key][n]-left[key][n] for n in right[key].keys() & left[key].keys()}
        item['tables']={db:{n:cols[n]-left['tables'][db][n] for n in cols.keys() & left['tables'][db].keys()}
                        for db,cols in right['tables'].items() if db in left['tables']}
        deltas.append(item)
    forecast=None
    if days and days[-1]['margin']<0:
        forecast=0
    elif len(deltas)>=7:
        slope=median(r['margin_loss'] for r in deltas)
        if slope>0:
            forecast=math.floor(days[-1]['margin']/slope)+1
    return {'days_until_unsafe':forecast,'daily_deltas':deltas}
