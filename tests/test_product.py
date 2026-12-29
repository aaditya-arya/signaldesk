"""Product coverage fixtures; not market observations or training records."""
import json
import tempfile
import unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path
from unittest.mock import patch
from server import product as p


class ProductTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'market.sqlite3';p.initialize(self.path)
        p.retain('nse_equities','https://official.invalid/equities',b'SYMBOL,NAME OF COMPANY,SERIES,ISIN NUMBER\nTEST,Test Limited,EQ,INE000A01010\n',path=self.path)
        p.retain('bse_equity_bhavcopy','https://official.invalid/session',b'FinInstrmTp,FinInstrmId,ISIN,TckrSymb,FinInstrmNm,SctySrs\nSTK,500001,INE000A01010,TEST,Test Limited,A\nFUT,900001,INE000A01010,TESTFUT,Test futures,A\n',path=self.path)
        self.master=[{'exch_seg':'NSE','symbol':'TEST-EQ','token':'42','instrumenttype':''},
                     {'exch_seg':'BSE','symbol':'TEST','token':'999999','instrumenttype':''}]
        p.build_directory(self.master,path=self.path)

    def test_official_equities_group_by_isin_without_unverified_broker_mapping(self):
        result=p.search('Test',path=self.path)
        self.assertEqual(result['total'],1);self.assertEqual(len(result['items'][0]['listings']),2)
        listings={r['exchange']:r for r in result['items'][0]['listings']}
        self.assertEqual(listings['NSE']['token'],'42');self.assertIsNone(listings['BSE']['token'])
        self.assertEqual(p.search('%',path=self.path)['total'],0)
        self.assertIsNone(p.resolve_identity({'title':'Another Test Limited'},path=self.path))
        self.assertEqual(p.resolve_identity({'title':'Test Ltd'},path=self.path)['company_key'],'INE000A01010')

    def test_bse_traded_file_is_not_reported_as_full_bse_universe(self):
        with patch.object(p,'pipeline',return_value={}):
            coverage=p.overview(path=self.path)['coverage']['exchange_universe_coverage']
        self.assertEqual(coverage['bse_full_listing_universe']['status'],'not_acquired')
        self.assertEqual(coverage['bse_traded_session_file']['distinct_traded_equity_isins'],1)
        self.assertIn('not the full BSE listed universe',coverage['bse_traded_session_file']['coverage'])
        self.assertIn('not used as a substitute',coverage['company_name_matching'].lower())

    def test_calendar_keeps_proposals_and_date_types_separate_from_declared_actions(self):
        p.retain('nse_meetings','https://official.invalid/meetings',json.dumps([
            {'bm_symbol':'TEST','bm_date':'15-Dec-2026','bm_purpose':'Dividend','bm_desc':'To consider dividend'},
            {'bm_symbol':'GOVBOND','bm_date':'15-Dec-2026','bm_purpose':'Interest'}]).encode(),path=self.path)
        p.retain('nse_actions_future','https://official.invalid/actions',json.dumps([
            {'symbol':'TEST','exDate':'16-Dec-2026','subject':'Dividend - Rs 2 Per Share','recDate':'17-Dec-2026'}]).encode(),path=self.path)
        p.build_calendar(path=self.path);rows=p.calendar(start='2026-12-01',path=self.path)
        self.assertEqual(len(rows),2);self.assertEqual(rows[0]['kind'],'dividend_consideration')
        self.assertEqual(rows[0]['date_type'],'meeting_date');self.assertIsNone(rows[0]['dividend_amount'])
        self.assertEqual(rows[1]['dividend_amount'],2);self.assertEqual(rows[1]['record_date'],'2026-12-17')

    def test_completed_is_not_useful_until_critique_and_material_hypothesis(self):
        event={'id':'fixture','title':'Test Limited','description':'Official announcement','provider':'nse'}
        analysis={'reasoning':{'hypotheses':[{'direction':'potentially_positive','mechanism':'Conditional demand','counterarguments':[]}]}}
        job={'state':'completed','payload':{'assessment':{'analysis':analysis}}}
        result=p.event_summary(event,job)
        self.assertFalse(result['useful_hypothesis']);self.assertEqual(result['research_status'],'pending_critique')
        analysis.update(financial_review_status='completed',financial_review={'unsupported_or_overstated_claims':['Unsupported exposure']})
        self.assertFalse(p.event_summary(event,job)['useful_hypothesis'])
        analysis['financial_review']['unsupported_or_overstated_claims']=[]
        self.assertTrue(p.event_summary(event,job)['useful_hypothesis'])
        analysis['reasoning']={'hypotheses':[],'abstention_reason':'No established exposure'}
        result=p.event_summary(event,job);self.assertTrue(result['abstained']);self.assertFalse(result['useful_hypothesis'])

    def test_error_bodies_are_not_accepted_as_replacement_official_snapshots(self):
        for kind in ('nse_equities','bse_equity_bhavcopy','master_fresh','nse_meetings'):
            with self.assertRaises(ValueError):p.validate_source(kind,b'<html>Temporarily unavailable</html>')
        self.assertEqual(p.validate_source('nse_meetings',b'[]'),b'[]')
        with self.assertRaises(ValueError):p.validate_source('master_fresh',b'[]')

    def test_phase_reports_wait_and_blocker_without_fabricated_eta(self):
        now=datetime.now(timezone.utc);event={'id':'test','document_source_id':'official'}
        job={'event_id':'test','stage':'deep','state':'pending','due':now.timestamp()+300,'reason':'Qualified reasoning quota unavailable','payload':{}}
        item={'research_status':'investigating'}
        progress=p.event_progress(event,[job],item,{'research':True},now=now)
        self.assertEqual(progress['label'],'Waiting for retry');self.assertIsNone(progress['estimate'])
        self.assertEqual(progress['retry_after_seconds'],300)
        self.assertIn('quota',progress['blockers'][0])
        job.update(state='running',lease=now.timestamp()+900,payload={'phase':'critique','started_at':(now-timedelta(seconds=10)).isoformat()})
        progress=p.event_progress(event,[job],item,{'research':True},now=now)
        self.assertEqual(progress['step'],4);self.assertEqual(progress['elapsed_seconds'],10)
        self.assertIsNone(progress['estimate'])
        samples=[{'event_id':str(i),'stage':'deep','state':'completed','payload':{
            'started_at':(now-timedelta(seconds=100)).isoformat(),'completed_at':(now-timedelta(seconds=95)).isoformat()}} for i in range(5)]
        progress=p.event_progress(event,[job]+samples,item,{'research':True},now=now)
        self.assertIsNone(progress['estimate'])  # Never promise zero remaining time for an overdue active job.

    def test_completed_revision_supersedes_display_only_and_preserves_original(self):
        original={'event_id':'e','stage':'deep','state':'completed','payload':{'assessment':{'id':'original'}}}
        correction={'event_id':'e','stage':'resolution','state':'running','payload':{}}
        self.assertEqual(p.effective_jobs([original,correction])['e'],original)
        correction.update(state='completed',payload={'assessment':{'id':'revised','supersedes_assessment_id':'original'}})
        self.assertEqual(p.effective_jobs([original,correction])['e']['payload']['assessment']['id'],'revised')
        self.assertEqual(original['payload']['assessment']['id'],'original')

    def test_resolve_identity_covers_bse_only_prefix_relaxed_suffix_and_aliases(self):
        p.retain('nse_equities','https://official.invalid/equities',
            b'SYMBOL,NAME OF COMPANY,SERIES,ISIN NUMBER\n'
            b'DIXON,Dixon Technologies (India) Limited,EQ,INE935N01020\n'
            b'ETERNAL,ETERNAL LIMITED,EQ,INE758T01015\n'
            b'TMPV,Tata Motors Passenger Vehicles Limited,EQ,INE155A01022\n'
            b'DABUR,Dabur India Limited,EQ,INE016A01026\n',path=self.path)
        p.retain('bse_equity_bhavcopy','https://official.invalid/session',
            b'FinInstrmTp,FinInstrmId,ISIN,TckrSymb,FinInstrmNm,SctySrs\n'
            b'STK,500012,INE714B01016,ANDHRAPET,ANDHRA PETROCHEMICALS LTD.,B\n',path=self.path)
        p.retain('nse_symbolchange','https://official.invalid/sym',
            b'NAME OF THE COMPANY,OLD SYMBOL,NEW SYMBOL,EFFECTIVE DATE\n'
            b'ETERNAL LIMITED,ZOMATO,ETERNAL,09-APR-2025\n',path=self.path)
        p.retain('nse_namechange','https://official.invalid/name',
            b'SYMBOL,OLD NAME OF THE COMPANY,NEW NAME OF THE COMPANY,EFFECTIVE DATE\n'
            b'ETERNAL,Zomato Limited,ETERNAL LIMITED,09-APR-2025\n',path=self.path)
        p.build_directory([
            {'exch_seg':'NSE','symbol':'DIXON-EQ','token':'21690','instrumenttype':''},
            {'exch_seg':'NSE','symbol':'ETERNAL-EQ','token':'5097','instrumenttype':''},
            {'exch_seg':'NSE','symbol':'TMPV-EQ','token':'3456','instrumenttype':''},
            {'exch_seg':'NSE','symbol':'DABUR-EQ','token':'772','instrumenttype':''},
            {'exch_seg':'BSE','symbol':'ANDHRAPET','token':'500012','instrumenttype':''},
        ],path=self.path)
        p.build_aliases(path=self.path)
        self.assertEqual(p.resolve_identity({'title':'ANDHRA PETROCHEMICALS LTD.'},path=self.path)['ticker'],'ANDHRAPET')
        self.assertEqual(p.resolve_identity({'title':'Dixon Technologies'},path=self.path)['ticker'],'DIXON')
        self.assertEqual(p.resolve_identity({'title':'TMPV'},path=self.path)['isin'],'INE155A01022')
        self.assertEqual(p.resolve_identity({'title':'Dabur India Limited - USFDA warning letter'},path=self.path)['ticker'],'DABUR')
        z=p.resolve_identity({'title':'Zomato Limited'},path=self.path)
        self.assertEqual(z['ticker'],'ETERNAL');self.assertEqual(z['alias_effective_date'],'2025-04-09')
        self.assertIsNone(p.resolve_identity({'title':'Melhor Mansions LLP'},path=self.path))

    def test_discover_by_product_terms_and_indirect_claim_specificity(self):
        from server import business_intelligence as bi, research_store as store
        p.retain('nse_equities','https://official.invalid/eq2',
            b'SYMBOL,NAME OF COMPANY,SERIES,ISIN NUMBER\n'
            b'JSL,Jindal Stainless Limited,EQ,INE220G01021\n'
            b'VISL,Vedanta Iron And Steel Limited,EQ,INE000000001\n',path=self.path)
        p.build_directory([
            {'exch_seg':'NSE','symbol':'JSL-EQ','token':'111','instrumenttype':''},
            {'exch_seg':'NSE','symbol':'VISL-EQ','token':'222','instrumenttype':''},
        ],path=self.path)
        hits=p.discover_by_product_terms(['DGTR Anti-Dumping on Cold Rolled Stainless Steel','stainless steel'],path=self.path)
        self.assertEqual([h['ticker'] for h in hits],['JSL'])
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/'r.sqlite3';bi.initialize(db)
            broad={'id':'c-visl','company_id':'VISL','subject':'VISL','relationship':'operates_in','object':'steel alloys','scope':'general','known_from':'2026-01-01T00:00:00+00:00','evidence':{'source_id':'s1','page':1,'quote':'Manufacture and sale of steel and alloys'}}
            spec={'id':'c-jsl','company_id':'JSL','subject':'JSL','relationship':'produces','object':'cold rolled stainless steel 300 series','scope':'India','known_from':'2026-01-01T00:00:00+00:00','evidence':{'source_id':'s2','page':1,'quote':'Produces cold rolled flat stainless steel 300 series'}}
            store.source(db,'s1','k','https://example.org',b'src1',{})
            store.source(db,'s2','k','https://example.org',b'src2',{})
            with store.connect(db) as conn:
                conn.execute('INSERT INTO research_generated_claims VALUES(?,?,?,?,?)',(broad['id'],'VISL','s1',broad['known_from'],store.encode(broad)))
                conn.execute('INSERT INTO research_generated_claims VALUES(?,?,?,?,?)',(spec['id'],'JSL','s2',spec['known_from'],store.encode(spec)))
            ret=bi.retrieve_claims(db,{'title':'Cold Rolled Flat Products of Stainless Steel'},'2026-10-01T00:00:00+00:00')
            self.assertEqual([c['company_id'] for c in ret['claims']],['JSL'])


if __name__=='__main__':unittest.main()
