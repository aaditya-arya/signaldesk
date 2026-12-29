"""Offline regressions for retained December 2026 commodity failures."""
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from server import commodity, commodity_alerts, commodity_news, commodity_outlook
from server import commodity_market, commodity_outcomes, commodity_sources, market_schedule
from server import research_store as store
from tools.repair_commodity_outcomes import stuck


class PhaseOneRegressions(unittest.TestCase):
    def test_december_18_quote_is_stale_on_december_23(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'commodity.sqlite3'
            commodity.initialize(path)
            commodity_sources.capture(path,'mcx_benchmarks',{'quotes':{
                'natural_gas':{'symbol':'NATURALGAS29DEC26FUT','token':'11',
                    'expiry':'2026-12-29','last_price':300.0,
                    'feed_time':'2026-12-18T17:19:00+05:30',
                    'acquired_at':'2026-12-18T17:20:00+05:30','freshness':'fresh'}}})
            now=datetime(2026,12,23,12,tzinfo=market_schedule.IST)
            quote=commodity_market.quote_snapshot(path,now=now)['quotes']['natural_gas']
            self.assertEqual(quote['status'],'STALE')
            self.assertEqual(quote['last_price'],300.0)
            self.assertEqual(quote['token'],'11')

    def test_official_mcx_evening_session_calendar(self):
        self.assertTrue(market_schedule.is_mcx_open(datetime(2026,3,3,18,tzinfo=market_schedule.IST)))
        self.assertFalse(market_schedule.is_mcx_open(datetime(2026,3,3,12,tzinfo=market_schedule.IST)))
        self.assertFalse(market_schedule.is_mcx_open(datetime(2026,12,25,18,tzinfo=market_schedule.IST)))

    def test_ecb_index_title_is_not_policy_decision(self):
        item={'title':'Monetary policy decisions','description':'','url':'https://www.ecb.europa.eu/press/'}
        self.assertIsNone(commodity_news.interpret('ecb',item,''))
        self.assertIsNone(commodity_news.interpret('ecb',item,'The Governing Council met today.'))
        action=commodity_news.interpret('ecb',item,'The Governing Council decided to raise the deposit facility rate by 25 basis points.')
        self.assertEqual(action['direction'],'potentially_negative')

    def test_ordinary_gas_withdrawal_is_not_bullish_support(self):
        report={'week_ending':'2026-12-11','released_at':'2026-12-17T15:30:00Z',
            'net_change_bcf':-55,'seasonal_net_change_bcf':-105,
            'working_gas_bcf':3500,'five_year_average_bcf':3400,
            'surplus_to_five_year_average_bcf':100,'prior_surplus_pct':2.0,
            'surprise':{'surprise_bcf':None},'source_url':'https://www.eia.gov/naturalgas/storage/'}
        result=next(commodity_alerts.inventory_decisions({'latest_release':report},None))
        self.assertEqual(result['comparisons']['seasonal_deviation_bcf'],50)
        self.assertFalse(result.get('supporting_factors'))
        self.assertTrue(any('looser' in text for text in result['opposing_factors']))
        self.assertEqual(result['direction'],'uncertain')

    def test_six_legacy_30m_records_remain_repairable(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'commodity.sqlite3'
            commodity_outlook.initialize(path)
            with store.connect(path) as db:
                db.execute('''CREATE TABLE commodity_ledger_outcomes(
                    source_ledger TEXT,ledger_id TEXT,status TEXT,return_30m_pct REAL)''')
                for n in range(6):
                    aid=f'old-{n}'
                    db.execute('INSERT INTO commodity_assessment_ledger VALUES(?,?,?,?,?,?,?,?,?)',
                        (aid,'natural_gas','2026-12-18T10:00:00Z','undetermined',
                         'outlook_shift','NATURALGAS29DEC26FUT',300,'pending_outcome','{}'))
                    db.execute('INSERT INTO commodity_ledger_outcomes VALUES(?,?,?,?)',
                               ('fundamental',aid,'observed_30m',0.5))
            self.assertEqual(len(stuck(path)),6)

    def test_horizon_replay_is_idempotent_and_exact_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'commodity.sqlite3'
            commodity_outlook.initialize(path)
            event=datetime(2026,12,18,10,tzinfo=market_schedule.IST).astimezone(timezone.utc)
            symbol='NATURALGAS29DEC26FUT'
            frozen={'mcx_context':{'symbol':symbol,'token':'11','expiry':'2026-12-29'},
                    'drivers':[]}
            with store.connect(path) as db:
                db.execute('INSERT INTO commodity_assessment_ledger VALUES(?,?,?,?,?,?,?,?,?)',
                    ('test-1','natural_gas',event.isoformat(),'potentially_positive',
                     'outlook_shift',symbol,300,'pending_outcome',json.dumps(frozen)))
            master=[{'symbol':symbol,'exch_seg':'MCX','instrumenttype':'FUTCOM',
                     'name':'NATURALGAS','expiry':'29DEC2026','token':'11'}]
            bars=[]
            for n in range(-4,55):
                at=event+timedelta(minutes=5*n)
                bars.append([at.isoformat(),300,301+n*0.1,299+n*0.1,300+n*0.1,100])
            class Broker:
                calls=0
                def candles(self,*args):
                    self.calls+=1
                    return bars
            broker=Broker()
            now=event+timedelta(hours=5)
            first=commodity_outcomes.tick(path,now=now,client=broker,master=master,force=True)
            self.assertGreater(first['observed'],0)
            calls=broker.calls
            second=commodity_outcomes.tick(path,now=now,client=broker,master=master,force=True)
            self.assertEqual(second['observed'],0)
            self.assertEqual(broker.calls,calls)
            with store.connect(path,readonly=True) as db:
                rows=list(db.execute('SELECT horizon,contract_token,raw_candles_sha256 FROM commodity_outcome_horizons'))
            self.assertEqual(len(rows),6)
            self.assertTrue(all(r['contract_token']=='11' and r['raw_candles_sha256'] for r in rows))


if __name__=='__main__':unittest.main()
