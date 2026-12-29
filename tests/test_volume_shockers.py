import unittest
from datetime import datetime,timedelta
from unittest.mock import patch
from server import volume_shockers as v

class VolumeShockersTest(unittest.TestCase):
    def candles(self):
        rows=[]
        for day in [7,8,9,10,11,18]:
            start=datetime(2026,12,day,9,15,tzinfo=v.IST)
            for i in range(75):
                price=100+i*.05
                rows.append([(start+timedelta(minutes=5*i)).isoformat(),price,price+.05,price-.05,price+.02,200 if i<35 else 80])
        return rows

    def test_equivalent_time_baseline_and_future_bars_excluded(self):
        rows=self.candles()
        cutoff=datetime(2026,12,18,10,15,tzinfo=v.IST)
        before=v.analyse_intraday(rows,'2026-12-18',cutoff=cutoff)
        self.assertEqual(before['bars'],12)
        self.assertEqual(before['baseline_volume'],2400)
        self.assertEqual(before['relative_volume'],1)
        rows[-1][4]=1000000
        self.assertEqual(v.analyse_intraday(rows,'2026-12-18',cutoff=cutoff),before)

    def test_controlled_rise_allows_volume_to_fall(self):
        result=v.analyse_intraday(self.candles(),'2026-12-18')
        self.assertTrue(result['sustained'])
        self.assertEqual(result['missing_bars'],[])
        self.assertLess(result['second_half_volume'],result['first_half_volume']+1)

    def test_missing_current_bar_cannot_qualify(self):
        rows=self.candles();rows.pop(-4)
        result=v.analyse_intraday(rows,'2026-12-18')
        self.assertFalse(result['sustained'])
        self.assertEqual(len(result['missing_bars']),1)

    def test_weekend_and_before_close_resolve_completed_session(self):
        self.assertEqual(v.last_completed_session(datetime(2026,12,19,12,tzinfo=v.IST)).isoformat(),'2026-12-18')
        self.assertEqual(v.last_completed_session(datetime(2026,12,18,14,tzinfo=v.IST)).isoformat(),'2026-12-17')

    def test_replay_never_allows_telegram(self):
        state={'data_mode':'historical_replay','session':'2026-12-18','expected_session':'2026-12-18','rows':[{'ticker':'ABC','lane':'shock'}]}
        with patch.object(v,'enabled',return_value=True),patch.object(v,'snapshot',return_value=state):
            self.assertTrue(v.selected({'ticker':'ABC'}))
            self.assertFalse(v.selected({'ticker':'ABC'},delivery=True))

    def test_price_and_volume_required(self):
        self.assertEqual(v.classify(4, 2, []), 'shock')
        self.assertIsNone(v.classify(-4, 3, []))
        self.assertIsNone(v.classify(4, None, []))
        self.assertIsNone(v.classify(1, 3, []))

    def test_tapering_volume_can_qualify_sustained_rise(self):
        samples=[{'at':i*120,'price':100+i,'volume':vol} for i,vol in enumerate([100,300,400,450])]
        self.assertEqual(v.classify(1,.5,samples),'sustained')
        samples[-1]['price']=samples[-2]['price']
        self.assertIsNone(v.classify(1,.5,samples))

    def test_stale_or_unselected_stocks_cannot_consume_research(self):
        with patch.object(v,'enabled',return_value=True),patch.object(v,'snapshot',return_value={'rows':[{'ticker':'ABC','lane':'shock','observed_epoch':100}]}),patch.object(v.time,'time',return_value=110):
            self.assertTrue(v.selected({'identity':{'ticker':'ABC'}}))
            self.assertFalse(v.selected({'ticker':'XYZ'}))
        with patch.object(v,'enabled',return_value=True),patch.object(v,'snapshot',return_value={'rows':[{'ticker':'ABC','lane':'shock','observed_epoch':100}]}),patch.object(v.time,'time',return_value=1200):
            self.assertFalse(v.selected({'ticker':'ABC'}))

    def test_string_identity_falls_back_to_record_ticker(self):
        state={'rows':[{'ticker':'ABC','lane':'shock','observed_epoch':100}]}
        with patch.object(v,'enabled',return_value=True),patch.object(v,'snapshot',return_value=state),patch.object(v.time,'time',return_value=110):
            self.assertTrue(v.selected({'identity':'Legacy issuer identity','ticker':'ABC'}))
            self.assertFalse(v.selected({'identity':'Legacy issuer identity','ticker':'XYZ'}))
            self.assertFalse(v.selected('[]'))
            self.assertFalse(v.selected('{invalid-json'))
