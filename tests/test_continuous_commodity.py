"""Economic interpretation and operational regressions with local fixtures."""
import tempfile
import unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import patch

from server import commodity,commodity_alerts as alerts,commodity_news as news,commodity_outlook as outlook
from server import commodity_market as market,commodity_sources as sources


class ContinuousCommodityTests(unittest.TestCase):
    def test_lng_outage_and_storage_restoration_have_distinct_mechanisms(self):
        result=news.interpret('freeport',{'title':'Freeport LNG terminal shutdown'},'')
        self.assertEqual(result['direction'],'potentially_negative')
        self.assertEqual(result['international_lng_direction'],'potentially_positive')
        self.assertIsNone(result['affected_volume'])
        restored=news.interpret('freeport',{'title':'Freeport LNG restores service to its third LNG storage tank'},'')
        self.assertEqual(restored['family'],'lng_storage_restoration')
        self.assertEqual(restored['direction'],'uncertain')

    def test_one_large_weather_revision_can_qualify(self):
        now=datetime(2026,12,15,12,tzinfo=timezone.utc)
        days={(now.date()+timedelta(days=i)).isoformat():{'hdd':{'previous':10,'latest':16},
               'cdd':{'previous':0,'latest':0}} for i in range(1,16)}
        run={'latest_issued_at':now.isoformat(),'latest_acquired_at':now.isoformat(),
             'daily':days,'latest_source':'https://example.test/run'}
        rows=list(alerts.weather_decisions({'ecmwf_ifs025':run},now))
        immediate=next(r for r in rows if r['horizon']=='immediate')
        self.assertEqual(immediate['importance'],'high')
        self.assertEqual(immediate['evidence_confidence'],'single_deterministic_run')
        self.assertEqual(len(immediate['forecast_evidence'][0]['dates']),5)
        self.assertEqual(next(r for r in rows if r['horizon']=='medium')['importance'],'watch')

    def test_unknown_publisher_time_is_never_replaced_by_receipt(self):
        event={'id':'f','publisher':'freeport','url':'https://example.test/filing','title':'Freeport LNG terminal shutdown',
            'published_at':None,'public_date':'2026-12-14','acquired_at':'2026-12-15T12:00:00+00:00',
            'verification':'official_publisher_detail'}
        event['interpretation']=news.interpret('freeport',event,'')
        item=next(alerts.news_decisions([event]))
        self.assertEqual(item['importance'],'watch')
        self.assertIn('14 Dec 2026',alerts.render(item))
        self.assertNotIn('2026-12-15',alerts.render(item))

    def test_new_grid_is_never_compared_to_old_weighting(self):
        row={'model':'gfs_global','grid':[[1,2]],'days':{'2026-12-15':{'hdd':1,'cdd':0}},
             'issued_at':'2026-12-15T00:00:00+00:00','source_url':'https://example.test'}
        self.assertIsNone(sources.compare_runs(row,{**row,'sampling_version':sources.WEATHER_SAMPLE}))

    def test_outlook_restoration_supersedes_outage_and_preserves_history(self):
        now=datetime(2026,12,15,12,tzinfo=timezone.utc)
        base={'asset':'natural_gas','key':'news:outage','family':'lng_operations','as_of':now.isoformat(),
            'title':'Outage','facts':'Terminal shutdown','why':'Feedgas demand declines','gaps':'Duration unknown',
            'links':['https://example.test'],'direction':'potentially_negative','horizon':'short',
            'evidence_confidence':'official_publisher_detail','importance':'high','facility':'freeport_lng','operating_state':'disrupted'}
        restored={**base,'key':'news:restored','as_of':(now+timedelta(minutes=1)).isoformat(),
                  'direction':'potentially_positive','operating_state':'restored'}
        current=outlook.build([base,restored],{},now=now+timedelta(minutes=2))['natural_gas']
        self.assertEqual(current['direction'],'potentially_positive')
        self.assertEqual(current['unresolved'],[])
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'commodity.sqlite3'
            with patch.object(outlook.sources,'context_status',return_value={}),patch.object(outlook.commodity_alerts,'assess',return_value=[base]):
                outlook.refresh(path,now=now)
                outlook.refresh(path,now=now+timedelta(seconds=1))
            self.assertEqual(len(outlook.history(path)['natural_gas']),1)

    def test_event_return_uses_same_contract_and_complete_horizon(self):
        release=datetime(2026,12,15,12,2,tzinfo=timezone.utc)
        start=release.replace(minute=0)
        bars=[[(start+timedelta(minutes=i)).isoformat(),100,102,99,100+i/5,10]
              for i in range(-5,36,5)]
        result=market.reaction(bars,release,{'symbol':'EXACT-DEC26'},minutes=30)
        self.assertEqual(result['entry_bar_start'],(start-timedelta(minutes=5)).isoformat())
        self.assertEqual(result['end_bar_start'],(start+timedelta(minutes=30)).isoformat())


if __name__=='__main__':
    unittest.main()
