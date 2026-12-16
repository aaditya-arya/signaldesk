"""Durable operations tests; use temporary databases and no external delivery."""
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from server import live_paper as live, operation, research_store as store

class OperatingIntentTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'live.sqlite3';live.initialize(self.path)

    def test_global_stop_preserves_component_and_notification_preferences(self):
        live.controls(self.path,{'historical':False,'level1':False,'alert_preference':'balanced'})
        before=operation.snapshot(self.path)
        live.controls(self.path,intent='STOPPED',origin='test_explicit_stop')
        self.assertFalse(any(live.controls(self.path)[k] for k in operation.COMPONENTS))
        self.assertEqual(operation.snapshot(self.path)['component_preferences'],before['component_preferences'])
        live.initialize(self.path)  # deployment/bootstrap must not resume stopped intent
        self.assertEqual(operation.snapshot(self.path)['intent']['mode'],'STOPPED')
        live.controls(self.path,intent='RUNNING',origin='test_explicit_resume')
        self.assertTrue(live.controls(self.path)['research'])
        self.assertFalse(live.controls(self.path)['historical'])
        self.assertFalse(live.controls(self.path)['level1'])

    def test_restart_and_read_only_poll_do_not_write_settings(self):
        live.controls(self.path,intent='RUNNING',origin='test_user')
        before=operation.snapshot(self.path)
        for _ in range(5):live.controls(self.path)
        live.initialize(self.path)
        self.assertEqual(operation.snapshot(self.path),before)
        with store.connect(self.path) as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM live_control_audit').fetchone()[0],1)

    def test_legacy_pause_all_sets_intent_without_destroying_profile(self):
        live.controls(self.path,{k:False for k in operation.COMPONENTS},origin='test_user_pause')
        s=operation.snapshot(self.path)
        self.assertEqual(s['intent']['mode'],'STOPPED')
        self.assertTrue(s['component_preferences']['research'])
        self.assertFalse(s['effective_controls']['research'])

    def test_unplanned_worker_exit_is_recovered_without_control_changes(self):
        service=live.LivePaper(path=self.path,research_path=Path(self.temp.name)/'research.sqlite3')
        count=[]
        def work():
            count.append(1)
            if len(count)==1:raise SystemExit()  # actual dead thread, no job or API involved
        service.worker_specs={'fixture':(work,.1)}
        before=operation.snapshot(self.path)
        service.start_worker('fixture')
        monitor=threading.Thread(target=service.supervise_workers,daemon=True);monitor.start()
        try:
            deadline=time.monotonic()+10
            while len(count)<2 and time.monotonic()<deadline:time.sleep(.1)
            self.assertGreaterEqual(len(count),2)
            self.assertEqual(operation.snapshot(self.path),before)
        finally:service.stop();monitor.join(timeout=3)

    def test_network_exception_is_retried_without_global_pause(self):
        service=live.LivePaper(path=self.path,research_path=Path(self.temp.name)/'research.sqlite3')
        calls=[]
        def work():
            calls.append(1)
            if len(calls)==1:raise TimeoutError('isolated temporary API failure')
            service.stop_event.set()
        before=operation.snapshot(self.path)
        service.loop('fixture',work,.01)
        self.assertEqual(len(calls),2)
        self.assertEqual(operation.snapshot(self.path),before)

if __name__=='__main__':unittest.main()
