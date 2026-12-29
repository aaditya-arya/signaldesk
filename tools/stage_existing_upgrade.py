"""Offline upgrade drill from the retained original commodity AWS bootstrap.

No service, broker, Telegram or AWS calls. The extracted copy is temporary.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path, PurePosixPath
from unittest.mock import patch

from deploy.linux.deployment import Deployment
from server import commodity_outcomes, intelligence_memory, live_paper, product

ROOT=Path(__file__).resolve().parents[1]


def sha(path):
    digest=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):
            digest.update(block)
    return digest.hexdigest()


class StagedService:
    def __init__(self, root):self.root=root;self.running=True;self.starts=0;self.stops=0
    def active(self):return self.running
    def stop(self):self.running=False;self.stops+=1
    def start(self):self.running=True;self.starts+=1
    def health(self, *, require_new, require_collection=False):
        return self.running and not require_collection and (not require_new or
            (self.root/'server/intelligence_memory.py').is_file())


def extract_original(archive, root):
    with zipfile.ZipFile(archive) as source:
        manifest=json.loads(source.read('PACKAGE_MANIFEST.json'))
        listed={item['path']:item for item in manifest['files']}
        for name in source.namelist():
            path=PurePosixPath(name)
            if name.startswith('/') or '..' in path.parts or '\\' in name:
                raise ValueError('Unsafe original bootstrap member')
            if name=='PACKAGE_MANIFEST.json':continue
            if name not in listed:raise ValueError('Original bootstrap manifest mismatch')
            content=source.read(name)
            if len(content)!=listed[name]['bytes'] or hashlib.sha256(content).hexdigest()!=listed[name]['sha256']:
                raise ValueError('Original bootstrap content mismatch: '+name)
            target=root/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(content)
    return len(listed)


def migrate(root, *, fail=False):
    with patch.dict(os.environ,{'SIGNALDESK_CLOUD_BOOTSTRAP':'1'}):
        live_paper.initialize(root/'runtime/live-paper.sqlite3')
        product.initialize(root/'runtime/market.sqlite3')
        commodity_outcomes.initialize(root/'runtime/commodity.sqlite3')
        intelligence_memory.initialize(root/'runtime/intelligence-memory.sqlite3')
    if fail:
        with closing(sqlite3.connect(root/'runtime/commodity.sqlite3')) as db:
            db.execute('CREATE TABLE failed_migration_fixture(value TEXT)')
            db.commit()
        raise RuntimeError('deliberate staging migration failure')


def run(original=ROOT/'release/signaldesk-commodity-aws.zip',
        update=ROOT/'release/signaldesk-update.zip'):
    if not original.is_file() or not update.is_file():raise FileNotFoundError('Original and update archives required')
    (ROOT/'tmp').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='signaldesk-in-place-',dir=ROOT/'tmp') as folder:
        stage=Path(folder)/'opt/signaldesk';stage.mkdir(parents=True)
        files=extract_original(original,stage)
        if (stage/'runtime/historical/epc.sqlite3').exists():
            raise AssertionError('Staging source unexpectedly contains historical equity archive')
        (stage/'runtime/market.sqlite3').write_bytes(b'')
        nested=stage/'runtime/inference/router.sqlite3';nested.parent.mkdir(parents=True,exist_ok=True)
        with closing(sqlite3.connect(nested)) as db:
            db.execute('CREATE TABLE retained_marker(value TEXT)')
            db.execute("INSERT INTO retained_marker VALUES('original')")
            db.commit()
        (stage/'.env').write_text('STAGING_ONLY_CREDENTIAL=keep\n',encoding='utf-8')
        (stage/'.venv/bin').mkdir(parents=True,exist_ok=True)
        (stage/'.venv/bin/python').write_text('staging-interpreter',encoding='utf-8')
        service=StagedService(stage)
        backups=Path(folder)/'opt/backups'
        initial=Deployment(stage,backups,service,install_dependencies=lambda:None,
                           migrate=lambda:migrate(stage,fail=True),health_attempts=1)
        before_intent=initial._intent()
        if before_intent!='STOPPED':raise AssertionError('Original bootstrap did not retain STOPPED intent')
        with closing(sqlite3.connect(stage/'runtime/live-paper.sqlite3')) as db:
            saved_controls=db.execute("SELECT payload FROM live_state WHERE key='controls'").fetchone()[0]
        live_hash=sha(stage/'runtime/live-paper.sqlite3')
        commodity_hash=sha(stage/'runtime/commodity.sqlite3')
        focus_hash=sha(stage/'runtime/operating-focus.json')
        env_hash=sha(stage/'.env')
        try:initial.apply(update,sha(update))
        except RuntimeError as error:
            if 'deliberate staging migration failure' not in str(error):raise
        else:raise AssertionError('Failed migration was accepted')
        if sha(stage/'runtime/live-paper.sqlite3')!=live_hash or sha(stage/'runtime/commodity.sqlite3')!=commodity_hash:
            raise AssertionError('Failed migration changed an original database')
        if (stage/'runtime/market.sqlite3').stat().st_size!=0 or (stage/'runtime/intelligence-memory.sqlite3').exists():
            raise AssertionError('Failed migration left new database state')
        if (stage/'server/intelligence_memory.py').exists():raise AssertionError('Failed migration left replacement code')
        if sha(stage/'.env')!=env_hash or sha(stage/'runtime/operating-focus.json')!=focus_hash:
            raise AssertionError('Private configuration or mode changed')
        with closing(sqlite3.connect(stage/'runtime/live-paper.sqlite3')) as db:
            if db.execute("SELECT payload FROM live_state WHERE key='controls'").fetchone()[0]!=saved_controls:
                raise AssertionError('Previously disabled component settings changed')
        successful=Deployment(stage,backups,service,install_dependencies=lambda:None,
                              migrate=lambda:migrate(stage),health_attempts=1)
        result=successful.apply(update,sha(update))
        if result['saved_intent']!='STOPPED' or result['collection_acceptance']!='not_requested':
            raise AssertionError('Paused deployment incorrectly required live collection')
        with closing(sqlite3.connect(stage/'runtime/market.sqlite3')) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='product_state'").fetchone():
                raise AssertionError('Equity product schema missing')
        with closing(sqlite3.connect(stage/'runtime/intelligence-memory.sqlite3')) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='memory_legacy'").fetchone():
                raise AssertionError('Compact research schema missing')
        with closing(sqlite3.connect(nested)) as db:
            if db.execute('SELECT value FROM retained_marker').fetchone()[0]!='original':
                raise AssertionError('Nested SQLite record changed')
        if sha(stage/'.env')!=env_hash or sha(stage/'runtime/operating-focus.json')!=focus_hash:
            raise AssertionError('Private configuration or mode changed')
        if (stage/'runtime/historical/epc.sqlite3').exists():
            raise AssertionError('Missing historical equity archive was fabricated')
        with closing(sqlite3.connect(stage/'runtime/live-paper.sqlite3')) as db:
            if db.execute("SELECT payload FROM live_state WHERE key='controls'").fetchone()[0]!=saved_controls:
                raise AssertionError('Previously disabled component settings changed')
        rolled=successful.rollback(Path(result['backup']))
        if (stage/'server/intelligence_memory.py').exists():raise AssertionError('Code rollback did not restore old version')
        return {'kind':'offline_original_bootstrap_upgrade','original_archive_sha256':sha(original),
                'update_archive_sha256':sha(update),'original_files':files,
                'original_intent':before_intent,'failed_migration_database_restored':True,
                'successful_unified_schemas':True,'nested_database_preserved':True,
                'credentials_preserved':True,'focus_preserved':True,
                'component_preferences_preserved':True,'missing_equity_archive_remained_missing':True,
                'collection_acceptance':'not_requested_for_stopped_intent',
                'explicit_code_rollback':rolled['status'],'aws_connected':False,
                'service_started':False}


if __name__=='__main__':
    print(json.dumps(run(),sort_keys=True))
