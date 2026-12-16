"""Prospective timing and financial extraction regression tests, not investment metrics."""
import json
import sqlite3
import tempfile
import unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
from server import screening as s, fundamental as f
from server import research_store as store
from server.gemini import provider_schema
from tools.observe_prospective import outcome


class ProspectiveTests(unittest.TestCase):
    def test_local_classification_requires_exact_current_official_cover(self):
        url='https://nsearchives.nseindia.in/corporate/example.pdf'
        quote='The company has received a work order to supply electrical equipment.'
        pack={'source_id':'fixture','source_url':url,'source_sha256':'fixture-hash','pages':[{'page':1,'text':quote}]}
        event={'provider':'nse','url':url,'published_at':'2026-12-14T09:00:00+00:00','source_sha256':'fixture-hash',
               'security_identity':{'status':'official_security_directory','ticker':'EXAMPLE','name':'Example Limited'},
               'fast_fact':{'source_id':'fixture','source_quote':quote,'category':'Confirmed order disclosure'}}
        item=s.classify_official_filing(event,pack)
        self.assertEqual(item.development.evidence[0].quote,quote)
        self.assertEqual(item.company_mentions[0].company_name,'Example Limited')
        for change in ({'description':'L1 bidder'}, {'description':'Clarification of earlier disclosure'},
                       {'source_sha256':'wrong-hash'}, {'source_authority':'publisher_report'}):
            with self.subTest(change=change):
                self.assertIsNone(s.classify_official_filing({**event,**change},pack))
        self.assertIsNone(s.classify_official_filing(event,{**pack,'pages':[{'page':1,'text':'Generic cover'}, {'page':2,'text':quote}]}))

    def test_scheduled_results_do_not_count_as_published_results(self):
        url='https://www.bseindia.com/example.pdf'
        quote='The board meeting is scheduled tomorrow to consider and approve the unaudited financial results.'
        pack={'source_id':'fixture','source_url':url,'source_sha256':'fixture-hash','pages':[{'page':1,'text':quote}]}
        event={'provider':'bse','url':url,'published_at':'2026-12-14T09:00:00+00:00','source_sha256':'fixture-hash',
               'security_identity':{'status':'official_security_directory','ticker':'EXAMPLE','name':'Example Limited'},
               'fast_fact':{'source_id':'fixture','source_quote':quote,'category':'Financial results disclosure'}}
        self.assertIsNone(s.classify_official_filing(event,pack))

    def test_publication_is_not_backdated_from_future_or_naive_unknown_origin(self):
        self.assertEqual(s.publication('11-Dec-2026 15:00:00','nse','2026-12-11T10:00:00+00:00')[0],'2026-12-11T09:30:00+00:00')
        self.assertIsNone(s.publication('11-Dec-2026 17:00:00','nse','2026-12-11T10:00:00+00:00')[0])
        self.assertIsNone(s.publication('2026-12-11T10:00:00','unknown','2026-12-11T10:00:00+00:00')[0])

    def test_administrative_filter_preserves_material_results(self):
        self.assertEqual(s.relevance({'title':'Board meeting','description':'financial results and contract award'}),'investigate')
        self.assertEqual(s.relevance({'title':'Investor meet intimation'}),'filtered_administrative')

    def test_frozen_assessment_is_append_only_and_entry_cannot_precede_completion(self):
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/'r.sqlite3';s.initialize(db)
            event={'id':'e','acquired_at':'2026-12-11T10:00:00+00:00','published_at':'2026-12-11T09:30:00+00:00'}
            a=s.freeze(db,event,decision='abstain',reason='No company evidence',completed_at='2026-12-11T10:05:00+00:00')
            self.assertEqual(a['earliest_entry_not_before'],'2026-12-11T10:06:00+00:00')
            with store.connect(db) as conn:
                with self.assertRaises(sqlite3.IntegrityError):conn.execute('UPDATE research_prospective_assessments SET completed_at=?',('2026-12-10',))
                with self.assertRaises(sqlite3.IntegrityError):conn.execute('DELETE FROM research_prospective_assessments')

    def test_historical_prices_cannot_become_prospective_outcomes(self):
        task={'company_id':'KEC','horizon':'1_session','entry_not_before':'2026-12-11T10:06:00+00:00','costs_bps':[50]}
        self.assertEqual(outcome(task,{},datetime.now(timezone.utc))['status'],'pending_future_market_data')

    def test_provider_compaction_does_not_mutate_local_schema(self):
        schema={'type':'array','maxItems':6,'items':{'type':'string','maxLength':900}}
        encoded=provider_schema(schema)
        self.assertNotIn('maxItems',encoded);self.assertEqual(schema['maxItems'],6)
        self.assertEqual(schema['items']['maxLength'],900)

    def test_missing_stock_session_cannot_shorten_observation_horizon(self):
        task={'company_id':'KEC','horizon':'5_sessions','entry_not_before':'2026-12-11T00:00:00+00:00','costs_bps':[50]}
        days=['2026-12-11','2026-12-14','2026-12-15','2026-12-16','2026-12-17','2026-12-18']
        series={'KEC':{},'Nifty 50':{}}
        for day in days:
            bar={'bar':{'timestamp':day+'T09:15:00+05:30','open':100,'close':101,'volume':100},'source_id':day}
            series['Nifty 50'][day]=[bar]
            if day!='2026-12-14':series['KEC'][day]=[bar]
        with patch('tools.observe_prospective.company_symbols',return_value={'KEC':'KEC'}):
            result=outcome(task,series,datetime(2026,12,20,tzinfo=timezone.utc))
        self.assertEqual(result['status'],'pending_aligned_market_data')

    def test_router_citations_match_existing_contiguous_whitespace_normalization(self):
        from server.model_router import validate_output
        evidence={'documents':[{'source_id':'s','pages':[{'page':1,'text':'Revenue\n 500 crore, not 500 million.'}]}]}
        schema={'type':'object'}
        validate_output({'source_id':'s','page':1,'quote':'Revenue 500 crore'},schema,evidence)
        with self.assertRaises(ValueError):validate_output({'source_id':'s','page':1,'quote':'Revenue 500 million'},schema,evidence)

    def test_new_consolidated_debt_wording_does_not_pick_standalone_comparator(self):
        source={'id':'fixture','sha256':'hash','url':'https://example.org','metadata':{'company':'KPIL'}}
        text=('Financial Results for Full Year ended 31st March 2026. CONSOLIDATED FINANCIAL PERFORMANCE '
              'Full Year Performance Revenue stands at Rs.27,143 crores EBITDA Margin at 8.3% '
              'Quarterly Performance Net Debt As on 31st March 2026 down by 53% YoY to Rs.915 Crores '
              'STANDALONE FINANCIAL PERFORMANCE Net Debt As on 31st March 2026 down by 32% YoY to Rs.749 Crores')
        facts=f.extract_financial_candidates(source,text,'2026-05-15')
        debt=next(r for r in facts if r['metric']=='net_debt_cr')
        revenue=next(r for r in facts if r['metric']=='annual_revenue_cr')
        self.assertEqual(debt['value'],915);self.assertEqual(revenue['value'],27143)
        self.assertEqual(debt['basis'],'consolidated')

    def test_pib_and_relevance_screening_and_learning_feedback_loop(self):
        from tools.refresh_live_learning import prospective_learning_candidates
        self.assertEqual(s.publication('Posted on: 11 Dec 2026','pib','2026-12-12T03:00:00+00:00')[1],'official_date_only_conservative_bound')
        self.assertEqual(s.publication('प्रविष्टि तिथि: 11 DEC 2026 9:35PM by PIB Delhi','pib','2026-12-12T03:00:00+00:00')[0],'2026-12-11T16:05:00+00:00')
        self.assertEqual(s.relevance({'title':'Juniper Green Energy','description':'GUVNL 50 MW Wind PPA'}),'investigate')
        self.assertEqual(s.relevance({'title':'Cabinet approves Rs 11,000 crore CIE manufacturing scheme'}),'investigate')
        self.assertEqual(s.relevance({'title':'Crompton','description':'Solar rooftop units worth Rs 53.2 crore'}),'investigate')
        self.assertEqual(s.relevance({'title':'Miscellaneous notice'}),'investigate_uncertain')
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/'r.sqlite3';s.initialize(db)
            ev={'id':'ev1','title':'Test Co','url':'https://nsearchives.nseindia.com/x.pdf','acquired_at':'2026-12-10T10:00:00+00:00',
                'published_at':'2026-12-10T09:30:00+00:00','source_sha256':'sha1',
                'fast_fact':{'order_value_cr':500.0,'summary':'Order won'},
                'importance':{'order_revenue_ratio_pct':25.0,'event_type':'order_win','financial_context':{'annual_revenue_cr':2000.0}}}
            a=s.freeze(db,ev,decision='research_candidate',reason='Test',completed_at='2026-12-10T10:05:00+00:00')
            obs={'status':'observed_provisional_unadjusted','exit_day':'2026-12-11','stock_return_pct':2.5,
                 'benchmark_return_pct':0.5,'excess_return_pct':2.0,'independently_verified_label':False,'source_adjustments_verified':False}
            task={'assessment_id':a['id'],'company_id':'TEST','horizon':'1_session','observation':obs}
            with store.connect(db) as conn:
                conn.execute('INSERT INTO research_prospective_outcomes VALUES(?,?,?,?)',('t1',a['id'],'observed_provisional_unadjusted',json.dumps(task)))
            cands=prospective_learning_candidates(db)
            self.assertEqual(len(cands),1);self.assertEqual(cands[0]['experimental_evidence']['tier'],'C')
            self.assertFalse(cands[0]['eligible_for_training'])


if __name__=='__main__':unittest.main()
