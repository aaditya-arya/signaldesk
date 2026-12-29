"""No network, service or broker calls: isolated code-update staging fixtures."""
import hashlib
import json
import sqlite3
import tempfile
import unittest
import zipfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from collections import namedtuple

from deploy.linux.deployment import Deployment, SystemdController, verify_archive, verify_backup
from deploy.linux import restore


class FakeService:
    def __init__(self, root):
        self.root = root
        self.running = True
        self.fail_health = False
        self.fail_start_once = False
        self.stops = self.starts = 0

    def active(self):
        return self.running

    def stop(self):
        self.stops += 1
        self.running = False

    def start(self):
        self.starts += 1
        if self.fail_start_once:
            self.fail_start_once = False
            raise RuntimeError('simulated service restart failure')
        self.running = True

    def health(self, *, require_new, require_collection=False):
        return self.running and not (self.fail_health and require_new) and (not require_new or
            (self.root/'server/new.py').is_file())


class DeploymentStagingTests(unittest.TestCase):
    def test_deployment_health_accepts_paused_but_live_collection_check_remains_strict(self):
        class Response:
            status=200
            def __init__(self,payload): self.payload=payload
            def __enter__(self): return self
            def __exit__(self,*args): return False
            def read(self): return json.dumps(self.payload).encode()
        data={
            '/api/health':{'status':'running','mode':'commodities_only','workers':{'commodity_outcomes':True}},
            '/api/system/status':{'version':{'backend_matches_disk':True,'restart_required':False,
                                              'frontend_served':{'id':'new'},'backend_loaded_at':'2026-12-24T00:00:00Z'}},
            '/api/live/status?compact=1':{'operation':{'intent':{'mode':'RUNNING'},
                                                        'effective_controls':{'collectors':True}}},
            '/api/commodities':{'outlook':{}},'/api/alert-followups':{'rows':[]},
        }
        controller=SystemdController()
        with patch.object(controller,'active',return_value=True), \
             patch.object(controller,'_collection_attempt_recorded',return_value=True), \
             patch('deploy.linux.deployment.urlopen',side_effect=lambda url,timeout:Response(data[url.removeprefix('http://127.0.0.1:3000')])):
            self.assertTrue(controller.health(require_new=True))
            data['/api/live/status?compact=1']={'operation':{'intent':{'mode':'STOPPED'},
                                                            'effective_controls':{'collectors':False}}}
            data['/api/health']['status']='paused'
            self.assertTrue(controller.health(require_new=True))
            self.assertFalse(controller.health(require_new=True,require_collection=True))

    def test_deployment_rejects_live_workers_without_due_collection_attempt(self):
        from datetime import datetime, timedelta, timezone
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'runtime').mkdir()
            path=root/'runtime/commodity.sqlite3'
            with closing(sqlite3.connect(path)) as db:
                db.execute('CREATE TABLE commodity_source_state(key TEXT,payload TEXT)')
                db.execute('INSERT INTO commodity_source_state VALUES(?,?)',
                           ('news_nhc',json.dumps({'last_attempt_at':'2026-12-18T00:00:00+00:00',
                                                   'next_poll_epoch':0})))
                db.commit()
            loaded=(datetime.now(timezone.utc)-timedelta(minutes=2)).isoformat()
            with patch('deploy.linux.deployment.ROOT',root):
                self.assertFalse(SystemdController._collection_attempt_recorded(loaded))
                with closing(sqlite3.connect(path)) as db:
                    db.execute('UPDATE commodity_source_state SET payload=? WHERE key=?',
                               (json.dumps({'last_attempt_at':datetime.now(timezone.utc).isoformat(),
                                            'next_poll_epoch':0}),'news_nhc'))
                    db.commit()
                self.assertTrue(SystemdController._collection_attempt_recorded(loaded))

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.root = base/'opt/signaldesk'
        self.backups = base/'opt/signaldesk-backups'
        (self.root/'server').mkdir(parents=True)
        (self.root/'tools').mkdir()
        (self.root/'deploy/linux').mkdir(parents=True)
        (self.root/'dist').mkdir()
        (self.root/'.venv/bin').mkdir(parents=True)
        (self.root/'.venv/bin/python').write_text('old-interpreter')
        (self.root/'server/old.py').write_text('OLD')
        (self.root/'server/config.json').write_text('preserve')
        (self.root/'dist/old.js').write_text('old frontend')
        (self.root/'requirements.txt').write_text('old-requirements')
        (self.root/'requirements-cloud.txt').write_text('old-cloud')
        (self.root/'requirements-aws-arm64.txt').write_text('old-arm64')
        (self.root/'.env').write_text('secret-fixture')
        (self.root/'runtime/inference').mkdir(parents=True)
        for name in ('runtime/commodity.sqlite3','runtime/inference/router.sqlite3',
                     'signaldesk.sqlite3'):
            with closing(sqlite3.connect(self.root/name)) as db:
                db.execute('CREATE TABLE evidence(value TEXT)')
                db.execute('INSERT INTO evidence VALUES(?)',(name,))
                db.commit()
        self.service = FakeService(self.root)
        self.archive = base/'update.zip'
        self.sha = self.make_archive()

    def tearDown(self):
        self.tmp.cleanup()

    def make_archive(self, missing=False):
        files = {'server/new.py':b'NEW', 'server/app.py':b'app',
                 'server/live_paper.py':b'live', 'server/commodity_outcomes.py':b'outcome',
                 'tools/helper.py':b'helper','tools/run_live.py':b'runner',
                 'deploy/linux/deployment.py':b'updater',
                 'deploy/linux/diagnose-readonly.py':b'diagnose',
                 'dist/index.html':b'<html>new</html>', 'dist/build-info.json':b'{"id":"new"}',
                 'requirements.txt':b'new-requirements',
                 'requirements-cloud.txt':b'new-cloud',
                 'requirements-aws-arm64.txt':b'old-arm64',
                 'deploy/linux/signaldesk.service':b'[Service]\n',
                 'research/universe.json':b'{"companies":[]}',
                 'research/model-registry.json':b'{}',
                 'research/experimental-protocol.json':b'{}',
                 'research/business-intelligence-study.json':b'{}',
                 'research/runtime-control-reference.json':b'{}',
                 'server/intelligence_memory.py':b'memory',
                 'server/operating_focus.py':b'focus',
                 'server/learning_feedback.py':b'feedback',
                 'server/commodity_alerts.py':b'alerts',
                 'server/product.py':b'product'}
        manifest = {'kind':'code_only_update','files':[
            {'path':name,'bytes':len(content),'sha256':hashlib.sha256(content).hexdigest()}
            for name,content in files.items()]}
        with zipfile.ZipFile(self.archive,'w') as z:
            for name,content in files.items():
                if missing and name=='server/new.py':
                    continue
                z.writestr(name,content)
            z.writestr('UPDATE_MANIFEST.json',json.dumps(manifest))
        return hashlib.sha256(self.archive.read_bytes()).hexdigest()

    def manager(self, install=None, migrate=None):
        def fake_install():
            (self.root/'.venv/bin/python').write_text('new-interpreter')
            if install:
                install()
        def fake_migrate():
            with closing(sqlite3.connect(self.root/'runtime/commodity.sqlite3')) as db:
                db.execute('CREATE TABLE IF NOT EXISTS additive_outcomes(id TEXT)')
                db.commit()
            if migrate:
                migrate()
        return Deployment(self.root,self.backups,self.service,fake_install,fake_migrate,
                          health_attempts=1,min_post_deploy_free_bytes=0)

    def test_success_backup_obsolete_cleanup_and_explicit_rollback(self):
        result = self.manager().apply(self.archive,self.sha)
        self.assertEqual(result['status'],'healthy')
        self.assertFalse((self.root/'server/old.py').exists())
        self.assertTrue((self.root/'server/new.py').exists())
        self.assertEqual((self.root/'server/config.json').read_text(),'preserve')
        self.assertEqual((self.root/'.env').read_text(),'secret-fixture')
        self.assertFalse((self.root/'dist/old.js').exists())
        backup = Path(result['backup'])
        manifest = json.loads((backup/'databases/manifest.json').read_text())
        self.assertEqual(len(manifest['files']),3)
        self.assertTrue(all(item.get('compressed') for item in manifest['files']))
        self.assertTrue(verify_backup(backup, deep_restore_check=True)['valid'])
        with closing(sqlite3.connect(self.root/'runtime/commodity.sqlite3')) as db:
            self.assertTrue(db.execute("SELECT 1 FROM sqlite_master WHERE name='additive_outcomes'").fetchone())
        rolled = self.manager().rollback()
        self.assertEqual(rolled['status'],'rolled_back')
        self.assertTrue((self.root/'server/old.py').exists())
        self.assertFalse((self.root/'server/new.py').exists())
        self.assertEqual((self.root/'.venv/bin/python').read_text(),'old-interpreter')
        with closing(sqlite3.connect(self.root/'runtime/commodity.sqlite3')) as db:
            self.assertTrue(db.execute("SELECT 1 FROM sqlite_master WHERE name='additive_outcomes'").fetchone())

    def test_health_failure_restores_previous_code_and_service(self):
        self.service.fail_health = True
        with self.assertRaises(RuntimeError):
            self.manager().apply(self.archive,self.sha)
        self.assertTrue((self.root/'server/old.py').exists())
        self.assertFalse((self.root/'server/new.py').exists())
        self.assertTrue(self.service.active())

    def test_service_start_failure_restores_previous_code(self):
        self.service.fail_start_once = True
        with self.assertRaises(RuntimeError):
            self.manager().apply(self.archive,self.sha)
        self.assertTrue((self.root/'server/old.py').exists())
        self.assertTrue(self.service.active())

    def test_dependency_failure_restores_virtual_environment(self):
        def fail():
            raise RuntimeError('simulated dependency failure')
        with self.assertRaises(RuntimeError):
            self.manager(install=fail).apply(self.archive,self.sha)
        self.assertEqual((self.root/'.venv/bin/python').read_text(),'old-interpreter')
        self.assertTrue(self.service.active())

    def test_stopped_service_updates_code_without_starting_or_collecting(self):
        self.service.running=False
        result=self.manager().apply(self.archive,self.sha)
        self.assertEqual(result['status'],'updated_service_stopped')
        self.assertEqual(result['saved_intent'],'STOPPED')
        self.assertEqual(result['collection_acceptance'],'not_requested')
        self.assertEqual(self.service.starts,0)
        self.assertTrue((self.root/'server/new.py').exists())

    def test_failed_migration_restores_database_before_old_service_restarts(self):
        def fail():
            with closing(sqlite3.connect(self.root/'runtime/commodity.sqlite3')) as db:
                db.execute("INSERT INTO evidence VALUES('uncommitted-release')")
                db.commit()
            raise RuntimeError('fixture migration failure')
        with self.assertRaisesRegex(RuntimeError,'fixture migration failure'):
            self.manager(migrate=fail).apply(self.archive,self.sha)
        with closing(sqlite3.connect(self.root/'runtime/commodity.sqlite3')) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM evidence').fetchone()[0],1)
            self.assertFalse(db.execute("SELECT 1 FROM sqlite_master WHERE name='additive_outcomes'").fetchone())
        self.assertTrue((self.root/'server/old.py').exists())
        self.assertTrue(self.service.active())

    def test_missing_archive_member_rejected_before_stop(self):
        self.sha = self.make_archive(missing=True)
        with self.assertRaises(ValueError):
            verify_archive(self.archive,self.sha)
        with self.assertRaises(ValueError):
            self.manager().apply(self.archive,self.sha)
        self.assertEqual(self.service.stops,0)

    def test_low_disk_rejected_before_stop(self):
        usage=namedtuple('usage','total used free')(1000,999,1)
        with patch('deploy.linux.deployment.shutil.disk_usage',return_value=usage):
            with self.assertRaises(RuntimeError):
                self.manager().apply(self.archive,self.sha)
        self.assertEqual(self.service.stops,0)

    def test_sqlite_backup_includes_uncheckpointed_wal_content(self):
        import gzip
        connection=sqlite3.connect(self.root/'runtime/commodity.sqlite3')
        try:
            connection.execute('PRAGMA journal_mode=WAL')
            connection.execute('INSERT INTO evidence VALUES(?)',('uncheckpointed',))
            connection.commit()
            result=self.manager().apply(self.archive,self.sha)
            copied_gz=Path(result['backup'])/'databases/runtime/commodity.sqlite3.gz'
            self.assertTrue(copied_gz.is_file())
            with tempfile.TemporaryDirectory() as td:
                unpacked=Path(td)/'commodity.sqlite3'
                with gzip.open(copied_gz,'rb') as r, unpacked.open('wb') as w:
                    w.write(r.read())
                with closing(sqlite3.connect(unpacked)) as db:
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM evidence WHERE value='uncheckpointed'").fetchone()[0],1)
        finally:
            connection.close()

    def test_interrupted_apply_is_recovered_before_new_update(self):
        backup = self.backups/'update-20261223T000000Z-12345678'
        (backup/'previous/server').mkdir(parents=True)
        (backup/'previous/server/old.py').write_text('OLD')
        (backup/'previous/tools').mkdir()
        (backup/'previous/deploy/linux').mkdir(parents=True)
        (backup/'previous/dist').mkdir()
        (backup/'previous/requirements.txt').write_text('old-requirements')
        (backup/'previous/requirements-cloud.txt').write_text('old-cloud')
        (backup/'previous/requirements-aws-arm64.txt').write_text('old-arm64')
        (backup/'previous/.venv/bin').mkdir(parents=True)
        (backup/'previous/.venv/bin/python').write_text('old-interpreter')
        (backup/'deployment.json').write_text(json.dumps({
            'phase':'applying','was_active':True,'dependencies_changed':True}))
        (self.root/'server/old.py').unlink()
        (self.root/'server/new.py').write_text('PARTIAL')
        self.service.running = False
        self.manager()._recover_incomplete()
        self.assertTrue((self.root/'server/old.py').exists())
        self.assertFalse((self.root/'server/new.py').exists())
        self.assertTrue(self.service.active())
        self.assertEqual(json.loads((backup/'deployment.json').read_text())['phase'],'recovered')

    def test_nested_database_backup_can_be_restored_without_overwrite(self):
        result=self.manager().apply(self.archive,self.sha)
        backup=Path(result['backup'])/'databases'
        files=json.loads((backup/'manifest.json').read_text())['files']
        self.service.stop()
        for item in files:
            target=self.root/item['database']
            target.rename(target.with_name(target.name+'.held'))
        with patch.object(restore,'ROOT',self.root),patch('sys.argv',['restore.py',str(backup)]):
            restore.main()
        for item in files:
            with closing(sqlite3.connect(self.root/item['database'])) as db:
                self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')

    def test_automatic_retention_keeps_latest_two_preserves_pre_unified_and_compresses_inactive(self):
        # Create preserved pre-unified backup + 2 older uncompressed healthy backups
        pre = self.backups / 'pre-unified-20261226'
        pre.mkdir(parents=True)
        (pre / 'env').write_text('preserved-env')

        mgr = self.manager()
        for stamp in ('20261227T010000Z-aaaaaaaa', '20261228T010000Z-bbbbbbbb'):
            b = self.backups / f'update-{stamp}'
            (b / 'previous/server').mkdir(parents=True)
            (b / 'previous/server/old.py').write_text('OLD')
            mgr._backup_databases(b, compress=False)
            (b / 'deployment.json').write_text(json.dumps({'phase': 'healthy', 'was_active': True, 'dependencies_changed': False}))

        # Applying a 3rd deployment compresses older retained backup and prunes the oldest beyond keep=2
        result = mgr.apply(self.archive, self.sha)
        self.assertEqual(result['status'], 'healthy')
        self.assertTrue((pre / 'env').is_file())
        remaining = sorted(p.name for p in self.backups.glob('update-*'))
        self.assertEqual(len(remaining), 2)
        self.assertNotIn('update-20261227T010000Z-aaaaaaaa', remaining)
        self.assertIn('update-20261228T010000Z-bbbbbbbb', remaining)
        # Retained older backup was losslessly compressed & verified
        old_b = self.backups / 'update-20261228T010000Z-bbbbbbbb'
        self.assertTrue((old_b / 'databases/runtime/commodity.sqlite3.gz').is_file())
        self.assertFalse((old_b / 'databases/runtime/commodity.sqlite3').exists())
        self.assertTrue(verify_backup(old_b, deep_restore_check=True)['valid'])

        # Rollback with database restoration succeeds from compressed backup
        with closing(sqlite3.connect(self.root / 'runtime/commodity.sqlite3')) as db:
            db.execute("INSERT INTO evidence VALUES('post-deploy-only')")
            db.commit()
        rb = mgr.rollback(Path(result['backup']), restore_databases=True)
        self.assertEqual(rb['status'], 'rolled_back')
        self.assertTrue(rb['database_restored'])
        with closing(sqlite3.connect(self.root / 'runtime/commodity.sqlite3')) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM evidence WHERE value='post-deploy-only'").fetchone()[0], 0)

    def test_post_deploy_3gb_free_floor_stops_safely_with_exact_shortfall(self):
        mgr = Deployment(self.root, self.backups, self.service,
                         health_attempts=1, min_post_deploy_free_bytes=3 * 1024**3)
        # 2.5 GiB free < 3.0 GiB required floor -> must refuse BEFORE stopping service
        usage = namedtuple('usage', 'total used free')(19 * 1024**3, 16 * 1024**3 + 512 * 1024**2, 2 * 1024**3 + 512 * 1024**2)
        with patch('deploy.linux.deployment.shutil.disk_usage', return_value=usage):
            with self.assertRaisesRegex(RuntimeError, r'shortfall'):
                mgr.apply(self.archive, self.sha)
        self.assertEqual(self.service.stops, 0)

    def test_storage_housekeeping_tracks_databases_separately_from_backups_and_cleans_old_research_cache(self):
        import os, time
        from tools import storage_housekeeping as sh
        lr = self.root / 'runtime/live-research/sessions'
        lr.mkdir(parents=True)
        old_cache = lr / 'old-session.json'
        old_cache.write_text('{"done":true}')
        old_mtime = time.time() - 9 * 86400
        os.utime(old_cache, (old_mtime, old_mtime))
        fresh_cache = lr / 'fresh-session.json'
        fresh_cache.write_text('{"fresh":true}')

        rep = sh.run(self.root, delete=True, backups_dir=self.backups)
        self.assertFalse(old_cache.exists())
        self.assertTrue(fresh_cache.exists())
        bd = rep['storage_breakdown']
        self.assertGreater(bd['databases_bytes'], 0)
        self.assertIn('runtime/commodity.sqlite3', bd['databases_by_file'])
        self.assertIn('database_growth', rep['growth_forecast'])
        self.assertIn('backup_growth', rep['growth_forecast'])


if __name__=='__main__':
    unittest.main()
