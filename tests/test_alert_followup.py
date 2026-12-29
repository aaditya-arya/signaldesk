import unittest
from datetime import datetime,timedelta

from server import alert_followup as follow
from server.volume_shockers import rally_observation


class ReceiptWindowTests(unittest.TestCase):
    sent = datetime.fromisoformat('2026-12-21T10:00:37+05:30')
    subject = {'exchange':'NSE','direction':'potentially_positive'}

    def test_path_is_bounded_by_delivery(self):
        slots = follow.grid(self.sent,'NSE')
        bars = [[at.isoformat(),100,101,97,98] for at in slots]
        bars.append([(slots[0]-timedelta(minutes=1)).isoformat(),1,999,1,999])
        bars.append([(slots[-1]+timedelta(minutes=1)).isoformat(),1,999,1,999])
        state,r = follow.evaluate(self.sent,self.subject,bars)
        self.assertEqual((state,r['observed_minutes'],r['return_pct'],r['high_pct'],r['direction_comparison']),
                         ('observed',119,-2,1,'opposed'))
        state,r = follow.evaluate(self.sent,self.subject,bars[1:])
        self.assertEqual(state,'price_gap')
        self.assertNotIn('return_pct',r)

    def test_close_truncates_instead_of_rolling_overnight(self):
        sent = self.sent.replace(hour=15)
        bars = [[at.isoformat(),100,102,99,101] for at in follow.grid(sent,'NSE')]
        state,r = follow.evaluate(sent,self.subject,bars)
        self.assertEqual((state,r['observed_minutes'],r['direction_comparison']),('partial_session',29,'session_truncated'))
        self.assertEqual(follow.evaluate(sent.replace(hour=16),self.subject,[])[0],'market_closed')

    def test_retracement_needs_both_gain_and_abnormal_participation(self):
        self.assertTrue(rally_observation(99,100,110,2)['faded'])
        self.assertFalse(rally_observation(109,100,110,3)['faded'])
        self.assertFalse(rally_observation(99,100,110,None)['faded'])
