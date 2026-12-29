"""Isolated lifecycle and scheduling tests with explicitly fictional filings."""
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
from pathlib import Path

from server import live_paper as live, monitoring as mon, research_store as store


class MonitoringTests(unittest.TestCase):
    def setUp(self):
        mode=patch('server.volume_shockers.enabled',return_value=False)
        mode.start();self.addCleanup(mode.stop)
        directory=tempfile.TemporaryDirectory();self.addCleanup(directory.cleanup)
        self.path=Path(directory.name)/'live.db';live.initialize(self.path)
        self.company={'company_key':'INE000000001','ticker':'FIXTURE','name':'Fixture Company'}

    def observe(self, number, text):
        published=(datetime(2026,1,1,tzinfo=timezone.utc)+timedelta(days=number)).isoformat()
        event={'provider':'nse','url':f'https://example.invalid/fixture-{number}','id':str(number),
               'published_at':published,'security_identity':self.company}
        pack={'pages':[{'text':text,'page':1}],'source_id':f'source-{number}','source_sha256':store.fingerprint(text)}
        return mon.observe(self.path,event,pack)

    def test_confirmation_and_duplicates_do_not_turn_a_bid_into_an_award(self):
        first=self.observe(1,'The company emerged as L1 bidder for tender ID ROAD-1552.')
        self.assertEqual(first['stage'],'lowest_bidder');self.assertEqual(first['status'],'pending')
        mon.set_catalyst(self.path,first['id'],True,'high')
        clarification=self.observe(2,'The company emerged as L1 for tender ID ROAD-1552. No award has been issued.')
        self.assertFalse(clarification['notice_warranted'])
        unrelated=self.observe(3,'The company received a letter of award for tender ID ROAD-9922.')
        self.assertNotEqual(unrelated['id'],first['id'])
        award=self.observe(4,'The company received a letter of award for tender ID ROAD-1552.')
        self.assertEqual(award['id'],first['id']);self.assertTrue(award['notice_warranted']);self.assertEqual(award['stage'],'awarded')
        live.initialize(self.path)
        timeline=next(c for c in mon.snapshot(self.path)['catalysts'] if c['id']==first['id'])
        self.assertEqual([x['stage'] for x in timeline['history']],['awarded','lowest_bidder','lowest_bidder'])

    def test_active_queue_reserves_turns_and_exit_releases_priority(self):
        mon.set_position(self.path,self.company,{'status':'long','thesis':'Cash conversion should improve.'},origin='isolated_fixture')
        now=store.stamp()
        with store.connect(self.path) as db:
            for i in range(6):
                payload={'security_identity':self.company} if i<4 else {}
                db.execute('INSERT INTO live_news VALUES(?,?,?,?,?,?)',(str(i),'nse',now,now,'investigate',store.encode(payload)))
        for i in range(6):live.queue(self.path,str(i),'fast')
        for _ in range(3):self.assertEqual(live.claim(self.path,'fast')['lane'],0)
        self.assertEqual(live.claim(self.path,'fast')['lane'],2)
        position=mon.set_position(self.path,self.company,{'status':'exited'},origin='isolated_fixture')
        self.assertEqual(position['thesis'],'Cash conversion should improve.')
        self.assertEqual(live.claim(self.path,'fast')['lane'],2)
        with store.connect(self.path,readonly=True) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM monitor_position_revisions').fetchone()[0],2)
