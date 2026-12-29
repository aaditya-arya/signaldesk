"""Commodity workers must operate with no equity research or product database."""
import tempfile
import asyncio
import os
import json
import sqlite3
from contextlib import closing
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from server import commodity, commodity_market, commodity_news, commodity_sources, operating_focus
from server import research_store as store
from server.live_paper import LivePaper

CSV=b'''Energy Information Administration
"Working Gas in Underground Storage, Lower 48"
"Released: December 10, 2026 at 10:30 a.m. (eastern time) for the Week Ending December 4, 2026"
"Next Release: December 17, 2026"
,04-Dec-26,27-Nov-26,net change (Bcf),implied flow (Bcf),stocks (Bcf),stocks (Bcf)
Total,"3,811","3,834",-23,-25,"3,771","3,642"
'''


class CommodityBootstrapIsolation(unittest.TestCase):
    def test_versioned_control_migration_preserves_migrated_stop_intent(self):
        from server import live_paper
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'live-paper.sqlite3'
            with closing(sqlite3.connect(path)) as db:
                db.execute('CREATE TABLE live_state(key TEXT PRIMARY KEY,payload TEXT NOT NULL)')
                db.executemany('INSERT INTO live_state VALUES(?,?)',[
                    ('controls',json.dumps({'collectors':True,'research':True,'historical':True,'telegram':True})),
                    ('operating_intent',json.dumps({'mode':'STOPPED','origin':'windows_stop_button'})),
                ])
                db.commit()
            live_paper.initialize(path)
            live_paper.initialize(path)
            with store.connect(path,readonly=True) as db:
                self.assertEqual(db.execute('SELECT COUNT(*) FROM live_schema_migrations WHERE version=1').fetchone()[0],1)
                self.assertEqual(json.loads(db.execute("SELECT payload FROM live_state WHERE key='operating_intent'").fetchone()[0])['mode'],'STOPPED')

    def test_commodity_api_lifespan_does_not_initialize_general_equity_workspace(self):
        from server import app as api_module
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            focus=root/'operating-focus.json'
            focus.write_text('{"mode":"commodities_only"}')
            paper=root/'missing-general-equity.sqlite3'
            async def start_and_stop():
                async with api_module.lifespan(api_module.app):
                    self.assertFalse(paper.exists())
            with patch.object(operating_focus,'FILE',focus),patch.dict(os.environ,{
                    'SIGNALDESK_DEMO':'0','SIGNALDESK_PAPER_FIXTURES':'0','SIGNALDESK_LIVE_PAPER':'0',
                    'SIGNALDESK_ENGINE':'0','SIGNALDESK_DB':str(paper),
                    'SIGNALDESK_ENV_FILE':str(root/'missing.env')}):
                asyncio.run(start_and_stop())
            self.assertFalse(paper.exists())

    def test_migrated_pause_is_a_real_skip_despite_worker_heartbeat(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            focus=root/'operating-focus.json'
            focus.write_text('{"mode":"commodities_only"}')
            with patch.object(operating_focus,'FILE',focus),patch.object(commodity,'DB',root/'commodity.sqlite3'):
                service=LivePaper(path=root/'live-paper.sqlite3',research_path=root/'missing-equity.sqlite3')
                from server import operation, live_paper
                live_paper.controls(service.path,intent='STOPPED',origin='fixture')
                with patch.object(commodity_market,'refresh_benchmark_quotes') as quote:
                    service.collect_commodity_quotes()
                quote.assert_not_called()
                self.assertFalse((root/'missing-equity.sqlite3').exists())
                self.assertEqual(operation.snapshot(service.path,live_paper.DEFAULTS)['intent']['mode'],'STOPPED')

    def test_all_commodity_collector_groups_attempt_and_persist_without_equity_db(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            focus=root/'operating-focus.json'
            focus.write_text('{"mode":"commodities_only"}')
            comm=root/'commodity.sqlite3'
            research=root/'missing-equity.sqlite3'
            with patch.object(operating_focus,'FILE',focus),patch.object(commodity,'DB',comm):
                service=LivePaper(path=root/'live-paper.sqlite3',research_path=research)
                service.queue_commodity_alerts=lambda **kwargs: None

                def fake_fetch(self,url):
                    return (CSV if url==commodity.REPORT_URL else b'<rss/>'),'text/xml'

                future='2026-12-31T15:30:00+00:00'
                crude={'source_sha256':'fixture-crude','next_release':{'scheduled_at':future}}
                context={'source_sha256':'fixture-context'}
                from server import public_research
                with patch.object(public_research.PublicResearch,'fetch',fake_fetch), \
                     patch.object(commodity_sources,'fetch_oil',return_value=crude), \
                     patch.object(commodity_sources,'weather_runs',return_value=context), \
                     patch.object(commodity_sources,'fetch_fred',return_value=context), \
                     patch.object(commodity_sources,'fetch_cot',return_value=context), \
                     patch.object(commodity_sources,'fetch_gas_monthly',return_value=context), \
                     patch.object(commodity_sources,'fetch_bls',return_value=context), \
                     patch.object(commodity_sources,'fetch_steo',return_value=context), \
                     patch.object(commodity_sources,'fetch_fed',return_value=context), \
                     patch.object(commodity_sources,'fetch_opec',return_value=context), \
                     patch.object(commodity_sources,'fetch_individual_forecast',return_value=context), \
                     patch.object(commodity_news,'leads',return_value=[]), \
                     patch.object(commodity_market.market_schedule,'is_mcx_open',return_value=True), \
                     patch.object(commodity_market,'load_master',return_value=[]), \
                     patch.object(commodity_market,'contract_at',side_effect=lambda master,asset,now:
                         {'token':asset,'symbol':asset.upper()+'FUT','expiry':'2027-01-31'}), \
                     patch.object(commodity_market,'SmartAPI') as broker:
                    broker.return_value.quotes.return_value={'fetched':[
                        {'symbolToken':asset,'exchange':'MCX','tradingSymbol':asset.upper()+'FUT',
                         'ltp':100,'close':99,'exchFeedTime':datetime.now(commodity.INDIA).strftime('%d-%b-%Y %H:%M:%S')}
                        for asset in commodity_market.ROOTS]}
                    service.collect_commodity()
                    service.collect_commodity_crude()
                    service.collect_commodity_context()
                    service.collect_commodity_quotes()
                    for name in commodity_news.FEEDS:
                        service.collect_commodity_news(name)

                expected={'poll','crude_oil','mcx_benchmarks','weather_gfs_global','weather_ecmwf_ifs025',
                          'fred','positioning','opec',*(f'news_{name}' for name in commodity_news.FEEDS)}
                with store.connect(comm,readonly=True) as db:
                    state={row['key']:row['payload'] for row in db.execute('SELECT key,payload FROM commodity_source_state')}
                self.assertTrue(expected <= state.keys(),expected-state.keys())
                self.assertTrue(all('last_attempt_at' in state[key] for key in expected))
                self.assertFalse(research.exists())
                self.assertFalse((root/'market.sqlite3').exists())


if __name__=='__main__':unittest.main()
