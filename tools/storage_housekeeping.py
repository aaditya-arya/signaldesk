"""Conservative daily storage management. Only completed disposable files expire."""
from __future__ import annotations

import argparse
import gzip
import json
import os
import shutil
import sqlite3
import tempfile
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POLICY = {'temporary':24, 'api-cache':72, 'inference-cache':168,
          'failed-downloads':48, 'logs':168}
DATABASES = ('live-paper.sqlite3','commodity.sqlite3','market.sqlite3','intelligence-memory.sqlite3')


def _stamp():
    return datetime.now(timezone.utc).isoformat()


def _audit(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a',encoding='utf-8') as log:
        log.write(json.dumps({'at':_stamp(),**record},sort_keys=True)+'\n')


def load_policy(root: Path) -> dict:
    path=Path(root)/'runtime/storage-policy.json'
    if not path.is_file():return {}
    value=json.loads(path.read_text(encoding='utf-8'))
    allowed=set(POLICY)|{'warning_pct','critical_pct'}
    if not isinstance(value,dict) or set(value)-allowed:
        raise ValueError('Storage policy contains unknown settings')
    if any(not isinstance(v,(int,float)) or v<1 or v>365*24 for k,v in value.items() if k in POLICY):
        raise ValueError('Storage retention must be 1 hour to 1 year')
    if any(not isinstance(value[k],(int,float)) or not 1<=value[k]<=99
           for k in ('warning_pct','critical_pct') if k in value):
        raise ValueError('Storage thresholds must be percentages from 1 to 99')
    if value.get('critical_pct',90)<value.get('warning_pct',80):
        raise ValueError('Critical threshold below warning')
    return value


def _forecast(root: Path, used: int, now: float, *, record=False) -> dict:
    path=Path(root)/'runtime/housekeeping-history.jsonl'
    points=[]
    if path.is_file():
        for line in path.read_text(encoding='utf-8').splitlines()[-30:]:
            try:points.append(json.loads(line))
            except ValueError:continue
    points.append({'epoch':now,'disk_used_bytes':used})
    valid=[p for p in points if isinstance(p.get('epoch'),(int,float)) and
           isinstance(p.get('disk_used_bytes'),int)]
    if record:
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('a',encoding='utf-8') as stream:
            stream.write(json.dumps(valid[-1],sort_keys=True)+'\n')
    # A deployment backup can move several GB in an hour. Do not extrapolate
    # such one-off changes into a daily retention warning.
    if len(valid)<3 or valid[-1]['epoch']-valid[0]['epoch']<3*86400:
        return {'status':'insufficient_stable_history','samples':len(valid)}
    days=(valid[-1]['epoch']-valid[0]['epoch'])/86400
    delta=(valid[-1]['disk_used_bytes']-valid[0]['disk_used_bytes'])/days
    return {'status':'measured','samples':len(valid),'bytes_per_day':round(delta),
            'window_days':round(days,2)}


def inspect(root: Path = ROOT, *, now: float | None = None, policy: dict | None = None) -> dict:
    root = Path(root).resolve();runtime=root/'runtime';now=time.time() if now is None else now
    policy={**POLICY,**({**load_policy(root),**(policy or {})})}
    candidates=[]
    disposable=runtime/'disposable'
    for kind in ('temporary','api-cache','inference-cache','failed-downloads'):
        folder=disposable/kind
        if not folder.is_dir():continue
        for path in folder.iterdir():
            if not path.is_file() or path.suffix=='.done' or path.is_symlink():continue
            marker=path.with_name(path.name+'.done')
            if not marker.is_file() or marker.is_symlink():continue
            try:
                completion=json.loads(marker.read_text(encoding='utf-8'))
            except (ValueError,OSError):continue
            if completion.get('downstream_complete') is not True:continue
            if now-max(path.stat().st_mtime,marker.stat().st_mtime)<policy[kind]*3600:continue
            candidates.append({'path':str(path),'marker':str(marker),'bytes':path.stat().st_size,
                               'kind':kind,'reason':'completed_disposable_expired'})
    logs=runtime/'logs'
    if logs.is_dir():
        for path in logs.iterdir():
            if (path.is_file() and not path.is_symlink() and path.suffix=='.log' and
                    now-path.stat().st_mtime>=policy['logs']*3600):
                candidates.append({'path':str(path),'bytes':path.stat().st_size,
                                   'kind':'logs','reason':'debug_log_expired'})
    usage=shutil.disk_usage(root)
    return {'as_of':_stamp(),'root':str(root),'disk_total_bytes':usage.total,
            'disk_used_bytes':usage.used,'disk_free_bytes':usage.free,
            'disk_utilization_pct':round(usage.used/usage.total*100,2),
            'candidates':candidates,'reclaimable_bytes':sum(row['bytes'] for row in candidates),
            'growth_forecast':_forecast(root,usage.used,now)}


def run(root: Path = ROOT, *, delete=False, policy: dict | None = None,
        warning_pct=80, critical_pct=90) -> dict:
    root=Path(root).resolve()
    settings={**load_policy(root),**(policy or {})}
    warning_pct=settings.get('warning_pct',warning_pct)
    critical_pct=settings.get('critical_pct',critical_pct)
    report=inspect(root,policy=settings)
    report['warning']=report['disk_utilization_pct']>=warning_pct
    report['critical']=report['disk_utilization_pct']>=critical_pct
    report['deleted_bytes']=0;report['deleted_files']=0
    if not delete:return report
    audit=root/'runtime/housekeeping-audit.jsonl'
    for row in report['candidates']:
        path=Path(row['path'])
        marker=Path(row['marker']) if row.get('marker') else None
        # Recheck path and completion marker immediately before deletion.
        base=(root/'runtime/disposable'/row['kind']) if marker else (root/'runtime/logs')
        if path.parent.resolve()!=base.resolve() or not path.is_file() or path.is_symlink():continue
        if marker and (not marker.is_file() or marker.is_symlink() or
                       json.loads(marker.read_text(encoding='utf-8')).get('downstream_complete') is not True):continue
        size=path.stat().st_size
        path.unlink()
        if marker:marker.unlink()
        _audit(audit,{'action':'delete','path':str(path.relative_to(root)),
                      'bytes':size,'reason':row['reason']})
        report['deleted_bytes']+=size;report['deleted_files']+=1
    report['growth_forecast']=_forecast(root,shutil.disk_usage(root).used,time.time(),record=True)
    return report


def backup_small_databases(root: Path = ROOT, *, retain=7) -> dict:
    """Consistent gzip backups, never replacing originals; no automatic large-DB copy."""
    root=Path(root).resolve();runtime=root/'runtime';target=runtime/'backups/auto'
    target.mkdir(parents=True,exist_ok=True)
    made=[]
    for name in DATABASES:
        source=runtime/name
        if not source.is_file():continue
        with tempfile.TemporaryDirectory(prefix='signaldesk-sqlite-backup-') as tmp:
            copy=Path(tmp)/name
            with closing(sqlite3.connect(source.as_uri()+'?mode=ro',uri=True)) as original:
                with closing(sqlite3.connect(copy)) as dest:
                    original.backup(dest)
                    if dest.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
                        raise RuntimeError('Backup integrity check failed: '+name)
            output=target/(name+'.'+datetime.now(timezone.utc).strftime('%Y%m%d')+'.gz')
            pending=output.with_suffix('.tmp')
            with copy.open('rb') as read, gzip.open(pending,'wb',compresslevel=6) as write:
                shutil.copyfileobj(read,write)
            os.replace(pending,output)
            made.append(str(output.relative_to(root)))
        archives=sorted(target.glob(name+'.*.gz'))
        for old in archives[:-retain]:
            old.unlink()
            _audit(runtime/'housekeeping-audit.jsonl',{'action':'rotate_backup',
                   'path':str(old.relative_to(root)),'reason':'backup_retention'})
    return {'created':made}


def database_maintenance(root: Path = ROOT) -> dict:
    """PASSIVE checkpoint only; VACUUM requires explicit operator downtime."""
    result={}
    for name in DATABASES:
        path=Path(root)/'runtime'/name
        if not path.is_file():continue
        try:
            with closing(sqlite3.connect(path,timeout=2)) as db:
                result[name]={'passive_checkpoint':list(db.execute('PRAGMA wal_checkpoint(PASSIVE)').fetchone())}
        except sqlite3.Error as exc:
            result[name]={'error_category':type(exc).__name__}
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--apply',action='store_true',help='Delete only fully processed disposable files')
    args=parser.parse_args()
    result=run(delete=args.apply)
    print(json.dumps(result,sort_keys=True))


if __name__=='__main__':main()
