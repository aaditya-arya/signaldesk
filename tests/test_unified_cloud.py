"""Offline unified bootstrap, immutable memory and cautious storage fixtures."""
import hashlib
import json
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from server import intelligence_memory as memory, learning_feedback, live_paper, operating_focus, operation, memory_sync
from server.ng_pre_event import study_report
from tools import cloud_mode, migrate_intelligence, package_unified, storage_housekeeping, verify_unified, import_retrospective


NOW=datetime(2026,12,24,10,tzinfo=timezone.utc)


class UnifiedCloudTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)

    def test_fresh_cloud_intent_is_stopped_and_existing_stop_is_preserved(self):
        path=self.root/'runtime/live-paper.sqlite3'
        with patch.dict('os.environ',{'SIGNALDESK_CLOUD_BOOTSTRAP':'1'}):
            live_paper.initialize(path)
            self.assertEqual(operation.snapshot(path,live_paper.DEFAULTS)['intent']['mode'],'STOPPED')
            operation.apply(path,live_paper.DEFAULTS,intent='STOPPED',origin='user')
            live_paper.initialize(path)
            self.assertEqual(operation.snapshot(path,live_paper.DEFAULTS)['intent']['origin'],'user')

    def test_existing_cloud_controls_migrate_without_forcing_stop(self):
        for enabled, expected in ((True,'RUNNING'),(False,'STOPPED')):
            with self.subTest(enabled=enabled):
                path=self.root/f'legacy-{enabled}.sqlite3'
                with closing(sqlite3.connect(path)) as db:
                    db.execute('CREATE TABLE live_state(key TEXT PRIMARY KEY,payload TEXT NOT NULL)')
                    db.execute('INSERT INTO live_state VALUES(?,?)',('controls',json.dumps({
                        'collectors':enabled,'research':enabled,'historical':enabled,'telegram':enabled})))
                    db.commit()
                with patch.dict('os.environ',{'SIGNALDESK_CLOUD_BOOTSTRAP':'1'}):
                    live_paper.initialize(path)
                self.assertEqual(operation.snapshot(path,live_paper.DEFAULTS)['intent']['mode'],expected)

    def test_activation_requires_stopped_service_and_keeps_mode_separate(self):
        with self.assertRaises(RuntimeError):
            cloud_mode.configure('unified','RUNNING',root=self.root,service_active=True)
        self.assertFalse((self.root/'runtime/operating-focus.json').exists())
        result=cloud_mode.configure('unified','RUNNING',root=self.root)
        self.assertEqual(result['mode'],'unified')
        self.assertEqual(operation.snapshot(self.root/'runtime/live-paper.sqlite3',
                                            live_paper.DEFAULTS)['intent']['mode'],'RUNNING')
        cloud_mode.configure('stopped','STOPPED',root=self.root)
        self.assertEqual(json.loads((self.root/'runtime/operating-focus.json').read_text())['mode'],'stopped')

    def test_authenticated_mode_transition_primitive_is_audited_and_keeps_intent(self):
        path=self.root/'runtime/live-paper.sqlite3';focus=self.root/'runtime/operating-focus.json'
        live_paper.initialize(path)
        operation.apply(path,live_paper.DEFAULTS,intent='STOPPED',origin='fixture')
        focus.write_text(json.dumps({'mode':'stopped','assets':['natural_gas']}))
        result=operation.change_focus(path,focus,'unified',origin='authenticated_fixture')
        self.assertTrue(result['restart_required'])
        self.assertEqual(json.loads(focus.read_text())['mode'],'unified')
        self.assertEqual(json.loads(focus.read_text())['assets'],['natural_gas'])
        self.assertEqual(operation.snapshot(path,live_paper.DEFAULTS)['intent']['mode'],'STOPPED')
        with closing(sqlite3.connect(path)) as db:
            row=db.execute('SELECT origin,old_mode,new_mode,result FROM live_mode_audit').fetchone()
        self.assertEqual(row,('authenticated_fixture','stopped','unified','applied_restart_required'))

    def test_mode_worker_isolation_without_starting_workers(self):
        for focus in ('equities_only','commodities_only','unified','stopped'):
            with self.subTest(focus=focus):
                path=self.root/focus/'live.sqlite3'
                with patch.object(operating_focus,'mode',return_value=focus), \
                     patch.object(operating_focus,'equities_enabled',return_value=focus in ('equities_only','unified')), \
                     patch.object(operating_focus,'commodities_enabled',return_value=focus in ('commodities_only','unified')), \
                     patch.object(live_paper.volume_shockers,'enabled',return_value=False), \
                     patch.object(live_paper.commodity_news,'initialize'), \
                     patch.object(live_paper.commodity_outlook,'initialize'), \
                     patch('server.product.initialize'), \
                     patch.object(live_paper.LivePaper,'start_worker'), \
                     patch.object(live_paper.LivePaper,'supervise_workers'):
                    service=live_paper.LivePaper(path=path,research_path=self.root/focus/'research.sqlite3')
                    service.start()
                    workers=set(service.worker_specs)
                    self.assertEqual('collectors' in workers,focus in ('equities_only','unified'))
                    self.assertEqual('commodity_quotes' in workers,focus in ('commodities_only','unified'))
                    self.assertEqual('commodity_outcomes' in workers,focus in ('commodities_only','unified'))
                    self.assertNotIn('fast2',workers)
                    self.assertNotIn('research2',workers)
                    self.assertFalse(workers if focus=='stopped' else False)
                    service.stop();service.lock_handle.close()

    def test_memory_rejects_future_evidence_and_changed_assessment(self):
        path=self.root/'memory.sqlite3';memory.initialize(path)
        at=lambda minutes:(NOW+timedelta(minutes=minutes)).isoformat()
        event_id=memory.add_event(path,{'id':'e1','subject_kind':'commodity','subject_id':'natural_gas',
            'catalyst':'eia_storage','published_at':at(0),'acquired_at':at(1)})
        source_id=memory.add_source(path,{'url':'https://example.test/release','sha256':'abc',
            'published_at':at(0),'acquired_at':at(1)})
        memory.attach_source(path,event_id,source_id)
        with self.assertRaises(ValueError):memory.freeze_assessment(path,event_id,at(0),{'direction':'positive'},[source_id])
        aid=memory.freeze_assessment(path,event_id,at(2),{'id':'a1','direction':'positive'},[source_id])
        with self.assertRaises(ValueError):memory.freeze_assessment(path,event_id,at(2),{'id':'a1','direction':'negative'},[source_id])
        with self.assertRaises(ValueError):memory.add_outcome(path,aid,'5m',{'observed_at':at(1),'measured_at':at(3)})
        memory.add_outcome(path,aid,'5m',{'observed_at':at(7),'measured_at':at(8),'return_pct':1.2})
        self.assertEqual(learning_feedback.comparables(path,catalyst='eia_storage',subject_kind='commodity',
                        horizon='5m',decision_at=at(7)),[])
        self.assertEqual(len(learning_feedback.comparables(path,catalyst='eia_storage',subject_kind='commodity',
                        horizon='5m',decision_at=at(9))),1)

    def test_selective_migration_marks_replay_as_unverified(self):
        source=self.root/'original.sqlite3';destination=self.root/'compact.sqlite3'
        db=sqlite3.connect(source)
        db.execute('CREATE TABLE research_snapshots(build_id TEXT,id TEXT,payload TEXT)')
        payload={'event':{'id':'e1','company':'ABC','public_at':NOW.isoformat(),
                          'source_url':'https://example.test/a','source_sha256':'abc'},
                 'features':{'order_value_cr':100},'outcomes':{'1D':{'status':'provisional_unadjusted',
                        'stock_return_pct':2,'outcome_public_after':(NOW+timedelta(days=1)).isoformat()}},
                 'eligibility':'provisional'}
        db.execute('INSERT INTO research_snapshots VALUES(?,?,?)',('build','e1',json.dumps(payload)))
        db.commit();db.close()
        report=migrate_intelligence.export(source,destination)
        self.assertEqual(report['retrospective_records'],1)
        with closing(sqlite3.connect(destination)) as check:
            row=json.loads(check.execute('SELECT payload FROM memory_legacy').fetchone()[0])
        self.assertFalse(row['verified_training_eligible'])
        self.assertFalse(row['prospective_assessment'])
        self.assertTrue(source.exists())
        target=self.root/'imported.sqlite3';source_hash=hashlib.sha256(destination.read_bytes()).hexdigest()
        self.assertFalse(import_retrospective.import_file(destination,target,source_hash)['applied'])
        self.assertFalse(target.exists())
        self.assertTrue(import_retrospective.import_file(destination,target,source_hash,apply=True)['applied'])
        import_retrospective.import_file(destination,target,source_hash,apply=True)
        with closing(sqlite3.connect(target)) as check:
            self.assertEqual(check.execute('SELECT COUNT(*) FROM memory_legacy').fetchone()[0],1)
            self.assertEqual(check.execute('SELECT SUM(verified_training_eligible) FROM memory_legacy').fetchone()[0],0)

    def test_cleanup_requires_completed_marker_and_never_touches_evidence(self):
        folder=self.root/'runtime/disposable/api-cache';folder.mkdir(parents=True)
        old=folder/'done.bin';old.write_bytes(b'cache')
        marker=folder/'done.bin.done';marker.write_text('{"downstream_complete":true}')
        pending=folder/'pending.bin';pending.write_bytes(b'pending')
        evidence=self.root/'runtime/historical/evidence.pdf';evidence.parent.mkdir(parents=True)
        evidence.write_bytes(b'preserve')
        stamp=time.time()-4*86400
        for path in (old,marker,pending,evidence):
            import os;os.utime(path,(stamp,stamp))
        dry=storage_housekeeping.run(self.root)
        self.assertEqual(dry['deleted_files'],0)
        self.assertTrue(old.exists())
        applied=storage_housekeeping.run(self.root,delete=True)
        self.assertEqual(applied['deleted_files'],1)
        self.assertTrue(pending.exists());self.assertTrue(evidence.exists())

    def test_research_overflow_is_persisted_without_unbounded_pending_jobs(self):
        path=self.root/'queue.sqlite3';live_paper.initialize(path)
        for i in range(205):live_paper.queue(path,f'event-{i}','resolution')
        with closing(sqlite3.connect(path)) as db:
            states=dict(db.execute("SELECT state,COUNT(*) FROM live_jobs GROUP BY state"))
        self.assertEqual(states,{'pending':200,'deferred_capacity':5})
        with closing(sqlite3.connect(path)) as db:
            db.execute("UPDATE live_jobs SET state='completed' WHERE id IN (SELECT id FROM live_jobs WHERE state='pending' LIMIT 10)")
            db.commit()
        live_paper.claim(path,'resolution')
        with closing(sqlite3.connect(path)) as db:
            remaining=dict(db.execute("SELECT state,COUNT(*) FROM live_jobs GROUP BY state"))
        self.assertNotIn('deferred_capacity',remaining)

    def test_package_excludes_local_controls_and_verifies_hashes(self):
        for name in package_unified.SINGLE:
            path=self.root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text('fixture')
        for name in ('server/app.py','tools/run_live.py','deploy/linux/signaldesk.service','dist/index.html'):
            path=self.root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text('fixture')
        secret=self.root/'runtime/operating-focus.json';secret.write_text('{"mode":"stopped"}')
        archive=self.root/'package.zip';result=package_unified.build(archive,root=self.root)
        self.assertGreater(result['files'],4)
        self.assertEqual(verify_unified.verify(archive,result['archive_sha256'])['files'],result['files'])
        import zipfile
        with zipfile.ZipFile(archive) as z:
            self.assertNotIn('runtime/operating-focus.json',z.namelist())

    def test_ng_research_drops_post_release_forecast_revision(self):
        released=NOW
        bars=[{'at':(NOW+timedelta(minutes=m)).isoformat(),'contract':'NG-DEC',
               'price':100+m/100,'volume':100,'open_interest':200} for m in range(-130,131,5)]
        result=study_report({'published_at':released.isoformat(),'contract':'NG-DEC','actual_bcf':-55,
            'expectations':[{'provider':'A','expected_bcf':-105,'published_at':(NOW-timedelta(hours=1)).isoformat()},
                            {'provider':'A','expected_bcf':-60,'published_at':(NOW+timedelta(minutes=1)).isoformat()}]},bars)
        self.assertEqual(result['surprise_bcf_by_provider']['A'],50)
        self.assertIn('matched_non_report_days',result['missing'])
        self.assertEqual(result['causal_attribution'],'unestablished')

    def test_commodity_operational_assessment_syncs_without_promoting_training(self):
        path=self.root/'memory.sqlite3';source=self.root/'commodity.sqlite3'
        frozen=(NOW+timedelta(minutes=5)).isoformat()
        ledger={'drivers':[{'source_time':NOW.isoformat(),'sources':['https://example.test/eia'],
                 'family':'storage','event_key':'storage:fixture','fact':'Observed inventory release',
                 'mechanism':'Potential near-term supply balance','direction':'potentially_negative'}],
                 'basis':'provisional','unknowns':['Market expectations unverified']}
        with closing(sqlite3.connect(source)) as db:
            db.execute('CREATE TABLE commodity_assessment_ledger(id TEXT,asset TEXT,captured_at TEXT,direction TEXT,category TEXT,mcx_symbol TEXT,payload TEXT)')
            db.execute('INSERT INTO commodity_assessment_ledger VALUES(?,?,?,?,?,?,?)',
                       ('a','natural_gas',frozen,'mixed','evolving_fundamental','NATURALGAS28DEC26FUT',json.dumps(ledger)))
            db.commit()
        first=memory_sync.sync_commodity(path,source)
        second=memory_sync.sync_commodity(path,source)
        self.assertEqual(first['frozen_assessments_seen'],1)
        self.assertEqual(second['frozen_assessments_seen'],1)
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM memory_assessments').fetchone()[0],1)
            self.assertEqual(json.loads(db.execute('SELECT payload FROM memory_assessments').fetchone()[0])['verified_training_eligible'],False)


if __name__=='__main__':unittest.main()
