"""Old-production read-only diagnostics: no localhost or AWS requests."""
import importlib.util
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch


SCRIPT=Path(__file__).resolve().parents[1]/'deploy/linux/diagnose-readonly.py'
SPEC=importlib.util.spec_from_file_location('diagnose_readonly',SCRIPT)
diag=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(diag)


class OldProductionDiagnostics(unittest.TestCase):
    def test_migrated_stopped_intent_explains_live_heartbeats_without_attempts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'runtime').mkdir()
            (root/'runtime/operating-focus.json').write_text('{"mode":"commodities_only"}')
            (root/'.env').write_text('ANGEL_API_KEY=fixture-secret\nANGEL_PIN=1234\n')
            live=root/'runtime/live-paper.sqlite3'
            with closing(sqlite3.connect(live)) as db:
                db.execute('CREATE TABLE live_state(key TEXT,payload TEXT)')
                db.executemany('INSERT INTO live_state VALUES(?,?)',[
                    ('controls',json.dumps({'collectors':True,'research':True,'historical':True,'telegram':True})),
                    ('operating_intent',json.dumps({'mode':'STOPPED','origin':'windows_stop_button'})),
                    ('worker:commodity_quotes',json.dumps({'status':'running','heartbeat_at':'2026-12-24T03:53:00Z'})),
                ])
                db.commit()
            with patch.object(diag,'status_endpoint',return_value=None),patch.object(diag,'service_state',return_value={'MainPID':'0','ActiveState':'active'}):
                result=diag.main(root)
            execution=result['execution_diagnosis']
            self.assertEqual(execution['saved_intent']['mode'],'STOPPED')
            self.assertFalse(execution['effective_collectors_enabled'])
            self.assertEqual(execution['collector_rows']['mcx_benchmarks']['skip_reason'],'saved_operating_intent_stopped')
            self.assertEqual(execution['collector_rows']['mcx_benchmarks']['last_loop_heartbeat'],'2026-12-24T03:53:00Z')
            self.assertIsNone(execution['collector_rows']['mcx_benchmarks']['last_collection_attempt'])
            self.assertTrue(result['configuration_presence']['broker_keys_in_env_file']['ANGEL_API_KEY'])
            self.assertNotIn('fixture-secret',json.dumps(result))

    def test_older_schema_and_secret_redaction(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'runtime').mkdir()
            (root/'server').mkdir()
            (root/'server/app.py').write_text('old build')
            (root/'.env').write_text('GEMINI_API_KEY=fixture-secret')
            commodity=root/'runtime/commodity.sqlite3'
            live=root/'runtime/live-paper.sqlite3'
            with closing(sqlite3.connect(commodity)) as db:
                db.execute('CREATE TABLE commodity_context_versions(series TEXT, acquired_at TEXT,payload TEXT)')
                quotes={'quotes':{asset:{'symbol':asset.upper()+'26FUT','token':'11',
                    'expiry':'2026-12-29','last_price':100.0,
                    'feed_time':'2026-12-18T17:19:00+05:30','acquired_at':'2026-12-18T17:19:02+05:30'}
                    for asset in diag.ASSETS}}
                db.execute('INSERT INTO commodity_context_versions VALUES(?,?,?)',
                           ('mcx_benchmarks','2026-12-18T17:19:02+05:30',json.dumps(quotes)))
                db.execute('CREATE TABLE commodity_source_state(key TEXT,payload TEXT)')
                db.execute('INSERT INTO commodity_source_state VALUES(?,?)',
                           ('mcx_benchmarks',json.dumps({'source_status':'unavailable',
                             'error':'token fixture-secret authentication failed','last_attempt_at':'2026-12-18T17:20:00Z'})))
                db.execute('CREATE TABLE commodity_storage_reports(week_ending TEXT,acquired_at TEXT)')
                db.execute('INSERT INTO commodity_storage_reports VALUES(?,?)',('2026-12-12','2026-12-18T00:00:00Z'))
                db.execute('CREATE TABLE commodity_forecast_runs(model TEXT,issued_at TEXT,acquired_at TEXT)')
                db.commit()
            with closing(sqlite3.connect(live)) as db:
                db.execute('CREATE TABLE live_state(key TEXT,payload TEXT)')
                db.execute('CREATE TABLE live_delivery_log(id INTEGER,at TEXT,status TEXT)')
                db.execute('INSERT INTO live_delivery_log VALUES(?,?,?)',(1,'2026-12-18T00:00:00Z','delivered'))
                db.commit()
            before={p:p.stat().st_size for p in root.rglob('*') if p.is_file()}
            with patch.object(diag,'status_endpoint',return_value=None),patch.object(diag,'service_state',return_value={'MainPID':'0','ActiveState':'active'}):
                result=diag.main(root)
            after={p:p.stat().st_size for p in root.rglob('*') if p.is_file()}
            self.assertEqual(before,after)
            self.assertEqual(len(result['mcx_quotes']),4)
            self.assertEqual(result['version']['basis'],'disk_only_running_version_unavailable')
            self.assertEqual(result['latest_outcome']['status'],'unavailable')
            self.assertEqual(result['telegram']['counts'][0]['count'],1)
            self.assertNotIn('fixture-secret',json.dumps(result))


if __name__=='__main__':unittest.main()
