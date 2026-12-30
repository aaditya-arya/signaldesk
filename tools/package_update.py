"""Build a code-only update. Never include runtime state or private configuration."""
import hashlib
import json
import zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
FILES=('requirements-aws-arm64.txt','requirements-cloud.txt','requirements.txt',
       'deploy/linux/signaldesk.service',
       'deploy/linux/signaldesk-storage-housekeeping.service',
       'deploy/linux/signaldesk-storage-housekeeping.timer',
       'research/universe.json','research/model-registry.json',
       'research/experimental-protocol.json','research/business-intelligence-study.json',
       'research/runtime-control-reference.json',
       'research/verified_entity_aliases.json')
FOLDERS=(('server','*.py'),('tools','*.py'),('deploy/linux','*.py'),
         ('deploy/linux','*.sh'),('dist','*'))


def build(destination=ROOT/'release/signaldesk-update.zip'):
    destination=Path(destination)
    destination.parent.mkdir(parents=True,exist_ok=True)
    files={name:ROOT/name for name in FILES}
    for folder,pattern in FOLDERS:
        for path in (ROOT/folder).rglob(pattern):
            if path.is_file() and '__pycache__' not in path.parts:
                files[path.relative_to(ROOT).as_posix()]=path
    for name,path in files.items():
        if not path.is_file():raise FileNotFoundError(name)
        if name.startswith(('runtime/','research/results/')) or name.endswith(('.sqlite3','.env')):
            raise ValueError('Unsafe update content: '+name)
    manifest={'kind':'code_only_update','files':[],'preserve':['.env','runtime/',
              'signaldesk.sqlite3','research/results/','deploy/linux/signaldesk.service'],
              'research_reference_updates':[name for name in FILES if name.startswith('research/')]}
    with zipfile.ZipFile(destination,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for name,path in sorted(files.items()):
            data=path.read_bytes()
            manifest['files'].append({'path':name,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()})
            info=zipfile.ZipInfo(name,(2020,1,1,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED
            info.external_attr=(0o644<<16)
            z.writestr(info,data)
        z.writestr('UPDATE_MANIFEST.json',json.dumps(manifest,sort_keys=True,indent=2)+'\n')
    return {'archive':str(destination.resolve()),'bytes':destination.stat().st_size,
            'sha256':hashlib.sha256(destination.read_bytes()).hexdigest(),'files':len(files)}


if __name__=='__main__':
    print(json.dumps(build()))
