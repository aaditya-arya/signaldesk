"""Fixtures for EIA CSV units, release timing and expectation leakage."""
import unittest
from datetime import datetime, timedelta, timezone
from server import commodity_alerts, commodity_market, commodity_sources

from server.commodity import next_release, parse_schedule, parse_storage, poll_after_release, storage_surprise


CSV = b'''Energy Information Administration
"Working Gas in Underground Storage, Lower 48"
"Released: December 10, 2026 at 10:30 a.m. (eastern time) for the Week Ending December 4, 2026"
"Next Release: December 17, 2026"
,04-Dec-26,27-Nov-26,net change (Bcf),implied flow (Bcf),stocks (Bcf),stocks (Bcf)
Total,"3,811","3,834",-23,-25,"3,771","3,642"
'''


class CommodityTests(unittest.TestCase):
    def test_parse_storage_keeps_net_change_and_implied_flow_distinct(self):
        report=parse_storage(CSV)
        self.assertEqual(report['released_at'],'2026-12-10T10:30:00-05:00')
        self.assertEqual(report['working_gas_bcf'],3811)
        self.assertEqual(report['net_change_bcf'],-23)
        self.assertEqual(report['implied_flow_bcf'],-25)
        with self.assertRaises(ValueError):
            parse_storage(CSV.replace(b'-23,-25',b'-12,-25'))

    def test_schedule_uses_eastern_dst_and_holiday_times(self):
        schedule=parse_schedule(b'''<table><tr><th>Alternate release date</th></tr>
          <tr><td>December 23, 2026 - (Updated)</td><td>Wednesday</td><td>12:00 p.m.</td><td>Christmas</td></tr></table>''')
        self.assertEqual(next_release('2026-12-23',schedule)['scheduled_at_ist'],'2026-12-23T22:30:00+05:30')
        self.assertEqual(next_release('2026-07-09',schedule)['scheduled_at_ist'],'2026-07-09T20:00:00+05:30')
        self.assertIsNone(next_release('2026-12-23')['scheduled_at'])

    def test_consensus_requires_capture_before_the_release_for_the_same_week(self):
        report=parse_storage(CSV)
        forecast={'week_ending':'2026-12-04','source_public_at':'2026-12-10T12:00:00+00:00',
                  'captured_at':'2026-12-10T15:29:00+00:00','expected_net_change_bcf':-29,'kind':'market_consensus'}
        after={**forecast,'captured_at':'2026-12-10T15:30:00+00:00','expected_net_change_bcf':-1}
        other_week={**forecast,'week_ending':'2026-11-27'}
        individual={**forecast,'kind':'individual_forecast'}
        self.assertIsNone(storage_surprise(report,[after,other_week,individual])['surprise_bcf'])
        result=storage_surprise(report,[after,forecast])
        self.assertEqual(result['surprise_bcf'],6)
        self.assertEqual(result['inventory_signal'],'looser_than_expected')

    def test_weather_revision_uses_only_dates_shared_by_both_runs(self):
        earlier={'model':'gfs_global','grid':[[40,-74]],'issued_at':'previous',
                 'source_url':'https://example.test/previous',
                 'days':{'2026-12-15':{'hdd':10,'cdd':0},'2026-12-16':{'hdd':20,'cdd':0}}}
        latest={**earlier,'issued_at':'latest','acquired_at':'acquired','source_url':'https://example.test/latest',
                'days':{'2026-12-16':{'hdd':24,'cdd':0},'2026-12-17':{'hdd':33,'cdd':0}}}
        result=commodity_sources.compare_runs(earlier,latest)
        self.assertEqual(result['common_dates'],['2026-12-16'])
        self.assertEqual(result['hdd']['change'],4)
        self.assertIsNone(commodity_sources.compare_runs(earlier,{**latest,'grid':[[41,-74]]}))

    def test_commodity_alert_requires_a_qualifying_change(self):
        report=parse_storage(CSV)
        report['acquired_at']='2026-12-10T15:31:45+00:00'
        report['surprise']={'surprise_bcf':None}
        item=next(commodity_alerts.inventory_decisions({'latest_release':report},None))
        self.assertEqual(item['importance'],'context')
        report['surprise']={'surprise_bcf':17,'expectation':{'expected_net_change_bcf':-40,
                            'source_url':'https://example.test/consensus'}}
        item=next(commodity_alerts.inventory_decisions({'latest_release':report},None))
        self.assertEqual(item['importance'],'high')
        body=commodity_alerts.render(item)
        self.assertIn('Commodity · Natural Gas',body)
        self.assertIn('Published (EIA)</b> · 10 Dec 2026 · 09:00:00 PM IST',body)
        self.assertNotIn('09:01:45 PM IST',body)

    def test_oil_schedule_is_labelled_as_scheduled(self):
        oil={'week_ending':'2026-12-04','scheduled_at':'2026-12-09T10:30:00-05:00',
             'acquired_at':'2026-12-09T15:31:00+00:00','net_change_million_bbl':7.0,
             'stock_million_bbl':420.0,'seasonal_typical_change_million_bbl':0,'source_url':commodity_sources.OIL_TABLE}
        item=next(commodity_alerts.inventory_decisions({},oil))
        text=commodity_alerts.render(item)
        self.assertIn('Scheduled release (EIA)</b> · 09 Dec 2026 · 09:00:00 PM IST',text)
        self.assertNotIn('Published',text)
        self.assertIn('🔴',text)
        self.assertIn('Official data checks · No AI',text)

    def test_next_inventory_poll_stays_close_to_a_future_release(self):
        now=datetime(2026,12,9,15,29,45,tzinfo=timezone.utc)
        due=now+timedelta(seconds=15)
        self.assertEqual(poll_after_release(due,now,3600),due.timestamp()+5)
        self.assertEqual(poll_after_release(now-timedelta(minutes=1),now,3600),now.timestamp()+60)

    def test_mcx_release_window_requires_all_exact_traded_bars(self):
        release=datetime(2026,12,10,15,30,tzinfo=timezone.utc)
        bars=[[(release+timedelta(minutes=minutes)).isoformat(),100,110,98,100+i,40]
              for i,minutes in enumerate(range(-5,30,5))]
        result=commodity_market.reaction(bars,release,{'symbol':'NATURALGAS-TEST'})
        self.assertEqual(result['return_pct'],6)
        with self.assertRaises(ValueError):
            commodity_market.reaction(bars[:3]+bars[4:],release,{'symbol':'NATURALGAS-TEST'})
