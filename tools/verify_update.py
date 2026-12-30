"""Validate a selective update archive before any production file is changed."""
import hashlib
import json
import sys
import zipfile
from pathlib import PurePosixPath

SAFE_FILES={'requirements.txt','requirements-cloud.txt','requirements-aws-arm64.txt',
            'deploy/linux/signaldesk.service',
            'deploy/linux/signaldesk-storage-housekeeping.service',
            'deploy/linux/signaldesk-storage-housekeeping.timer',
            'research/universe.json','research/model-registry.json',
            'research/experimental-protocol.json','research/business-intelligence-study.json',
            'research/runtime-control-reference.json',
            'research/verified_entity_aliases.json'}
def allowed(name):
    suffix=PurePosixPath(name).suffix
    return (name in SAFE_FILES or
        (name.startswith(('server/','tools/')) and suffix=='.py') or
        (name.startswith('deploy/linux/') and suffix in ('.py','.sh')) or
        (name.startswith('dist/') and suffix in ('.html','.js','.css','.json','.svg','.png','.ico','.woff','.woff2')) or
        (name.startswith('dist/fonts/') and suffix=='.txt'))


def verify(path):
    with zipfile.ZipFile(path) as archive:
        names=archive.namelist()
        if len(names)!=len(set(names)) or names.count('UPDATE_MANIFEST.json')!=1:
            raise ValueError('Duplicate or missing archive entries')
        manifest=json.loads(archive.read('UPDATE_MANIFEST.json'))
        if manifest.get('kind')!='code_only_update':
            raise ValueError('Not a code-only update')
        listed={row['path']:row for row in manifest['files']}
        if set(names)-{'UPDATE_MANIFEST.json'}!=set(listed):
            raise ValueError('Manifest does not match archive entries')
        for name,row in listed.items():
            parts=PurePosixPath(name).parts
            if ('..' in parts or name.startswith('/') or '\\' in name or
                not allowed(name) or
                name.endswith(('.sqlite3','.env')) or name.startswith('dist/../')):
                raise ValueError('Unsafe update path')
            data=archive.read(name)
            if len(data)!=row['bytes'] or hashlib.sha256(data).hexdigest()!=row['sha256']:
                raise ValueError('Update checksum mismatch')
    return {'verified_files':len(listed)}


if __name__=='__main__':
    print(json.dumps(verify(sys.argv[1])))
