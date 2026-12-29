"""Extract verified fresh bootstrap into an empty directory; never start services."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pwd
import shutil
import zipfile
from pathlib import Path, PurePosixPath


def install(archive: Path, expected_sha: str, target: Path, *, owner='signaldesk') -> dict:
    archive=Path(archive).resolve();target=Path(target).resolve()
    if target.exists() and any(target.iterdir()):
        raise FileExistsError('Fresh bootstrap requires an empty target; existing installation preserved')
    if len(expected_sha)!=64 or hashlib.sha256(archive.read_bytes()).hexdigest()!=expected_sha.lower():
        raise ValueError('Archive SHA-256 mismatch')
    identity=pwd.getpwnam(owner)
    with zipfile.ZipFile(archive) as source:
        names=source.namelist()
        if names.count('PACKAGE_MANIFEST.json')!=1 or len(names)!=len(set(names)):
            raise ValueError('Invalid package manifest/member count')
        manifest=json.loads(source.read('PACKAGE_MANIFEST.json'))
        if manifest.get('scope')!='fresh_unified_cloud_bootstrap' or manifest.get('default_mode')!='stopped':
            raise ValueError('Wrong bootstrap type')
        listed={row['path']:row for row in manifest['files']}
        if len(listed)!=len(manifest['files']) or set(listed)!=set(names)-{'PACKAGE_MANIFEST.json'}:
            raise ValueError('Package member list mismatch')
        # Verify ALL content before writing any application file.
        for name,row in listed.items():
            path=PurePosixPath(name)
            if (name.startswith('/') or '\\' in name or '..' in path.parts or
                    name.endswith(('.sqlite3','.env','.pem','.key')) or
                    name=='runtime/operating-focus.json'):
                raise ValueError('Unsafe package path')
            raw=source.read(name)
            if len(raw)!=row['bytes'] or hashlib.sha256(raw).hexdigest()!=row['sha256']:
                raise ValueError('Package content mismatch: '+name)
        target.mkdir(parents=True,exist_ok=True)
        for name in sorted(listed):
            dest=target/name;dest.parent.mkdir(parents=True,exist_ok=True)
            with source.open(name) as read, dest.open('wb') as write:
                shutil.copyfileobj(read,write)
            dest.chmod(0o750 if dest.suffix=='.sh' else 0o640)
            os.chown(dest,identity.pw_uid,identity.pw_gid)
        for directory in sorted((p for p in target.rglob('*') if p.is_dir()),key=lambda p:len(p.parts),reverse=True):
            directory.chmod(0o750);os.chown(directory,identity.pw_uid,identity.pw_gid)
        runtime=target/'runtime';runtime.mkdir(mode=0o700,exist_ok=True)
        (runtime/'operating-focus.json').write_text('{"mode":"stopped"}\n',encoding='utf-8')
        (runtime/'operating-focus.json').chmod(0o600)
        for directory in (runtime,target):
            os.chown(directory,identity.pw_uid,identity.pw_gid)
    return {'installed':str(target),'files':len(listed),'mode':'stopped',
            'service_started':False,'production_data_imported':False}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('archive',type=Path)
    parser.add_argument('sha256')
    parser.add_argument('--target',type=Path,default=Path('/opt/signaldesk'))
    args=parser.parse_args()
    if os.geteuid()!=0:parser.error('Run as root on the new Linux host')
    print(json.dumps(install(args.archive,args.sha256,args.target),sort_keys=True))


if __name__=='__main__':main()
