"""Isolated method fixtures only. Never research observations or performance."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from server import research_store as store
from server.financial_evidence import fact,quarterly_release_candidates,kec_quarterly_candidates,quarterly_developments,trailing_revenue
from server.research_review import separate_assessments
from tools.corroborate_research import exact_document_match
from tools.review_research import FACT_CHECKS,submit_financial


class FinancialValidationTests(unittest.TestCase):
    def source(self,company='TRANSRAILL'):
        return {'id':'isolated','sha256':'test','url':'https://example.invalid','metadata':{'company':company}}

    def test_fy_first_table_selects_current_quarter_not_annual_or_prior_year(self):
        body='Consolidated Financial Performance: Particulars (Rs. Crore) FY26 FY25 Y-o-Y % Q4 FY26 Q4 FY25 Y-o-Y% Revenue from Operations 6,880 5,308 30% 1,863 1,946 -4% EBITDA 820 676 21% 207 237 -13% End'
        result={f['metric']:f for f in quarterly_release_candidates(self.source(),body,'2026-05-26T23:59:00+05:30')}
        self.assertEqual(result['quarterly_revenue_cr']['value'],1863)
        self.assertEqual(result['quarterly_ebitda_cr']['value'],207)
        self.assertEqual(result['quarterly_revenue_cr']['period_end'],'2026-03-31')
        adjusted=body.replace(' End',' Operating Profit After Tax 421 329 28% 97 127 -24% End')
        result={f['metric']:f for f in quarterly_release_candidates(self.source(),adjusted,'2026-05-26T23:59:00+05:30')}
        self.assertNotIn('quarterly_pat_cr',result)
        self.assertEqual(result['quarterly_operating_pat_ex_exceptional_cr']['value'],97)

    def test_presentation_million_conversion_preserves_debt_scope_and_margin_definition(self):
        from contextlib import nullcontext
        from unittest.mock import patch
        from server.financial_evidence import skipper_candidates
        class Page:
            def __init__(self,value):self.value=value
            def get_text(self):return self.value
        pages=[Page('Date 15 May 2023'),Page('Consolidated Financial Performance - 12M FY23 Rs in Mn Revenues 19,803.0 17,070.8 Operating EBITDA (without Forex & JV) 2,168.0 1,487.8 % of Revenue 11.0% 8.7%'),Page('Standalone Debt Details 31.03.2023 31.03.2022 Gross Debt Level 4,840 5,667')]
        with patch('pymupdf.open',return_value=nullcontext(pages)):
            facts=skipper_candidates({**self.source('SKIPPER'),'content':b'isolated-fixture'},'2023-05-15T23:59:00+05:30')
        facts={f['metric']:f for f in facts}
        self.assertEqual(facts['annual_revenue_cr']['value'],1980.3)
        self.assertEqual(facts['gross_debt_cr']['value'],484)
        self.assertEqual(facts['gross_debt_cr']['basis'],'standalone')
        self.assertNotIn('net_debt_cr',facts)
        self.assertNotIn('annual_ebitda_margin_pct',facts)
        self.assertEqual(facts['annual_revenue_cr']['conversion_to_INR_crore'],.1)

    def test_standalone_scope_and_asterisk_ebitda_are_preserved(self):
        body="Financial Performance (Standalone, Rs. in Crores) Particulars Q4 FY'26 Q4 FY'25 YoY % FY'26 FY'25 YoY % Revenue from Operations 1,008 801 26% 2,792 2,598 7% EBITDA* 38 27 39% 125 90 38% End"
        result=quarterly_release_candidates(self.source('BAJEL'),body,'2026-05-27T23:59:00+05:30')
        self.assertEqual({r['basis'] for r in result},{'standalone'})
        self.assertEqual({r['metric']:r['value'] for r in result}['quarterly_ebitda_cr'],38)

    def test_kec_current_consolidated_first_column_does_not_take_standalone(self):
        body='Q1 FY26 vs Q1 FY25: Consolidated Financial Performance Standalone Financial Performance Revenue: Rs. 5,023 crore against Rs. 4,512 crore Revenue: Rs. 4,030 crore EBITDA*: Rs. 350 crore against Rs. 294 crore PAT: Rs. 124 crore End'
        found={f['metric']:f for f in kec_quarterly_candidates(self.source('KEC'),body,'2025-07-28T23:59:00+05:30')}
        self.assertEqual(found['quarterly_revenue_cr']['value'],5023)
        self.assertEqual(found['quarterly_revenue_cr']['period_end'],'2025-06-30')
        body='Consolidated Financial Performance: Q4 FY25 v/s Q4 FY24 FY25 v/s FY24 Revenue: Rs. 6,872 crore EBITDA: Rs. 539 crore EBITDA Margin (Y-o-Y): 7.8% against 6.3% EBITDA Margin: 7.0% against 6.1%'
        found={f['metric']:f for f in kec_quarterly_candidates(self.source('KEC'),body,'2025-05-26T23:59:00+05:30')}
        self.assertEqual(found['quarterly_ebitda_margin_pct']['value'],7.8)

    def test_four_future_quarter_endpoints_stay_missing_instead_of_skipping_years(self):
        event={'company':'A','public_at':'2023-01-24T23:59:00+05:30','public_lower':'2023-01-24T00:00:00+05:30'}
        far={'company':'A','metric':'quarterly_revenue_cr','basis':'consolidated','period_end':'2026-03-31','public_at':'2026-05-01','id':'late','value':100}
        outcomes=quarterly_developments(event,[far])
        self.assertEqual([o['period_end'] for o in outcomes],['2023-03-31','2023-06-30','2023-09-30','2023-12-31'])
        self.assertTrue(all(not o['measures'] for o in outcomes))

    def test_ttm_requires_four_consecutive_earlier_original_quarters(self):
        event={'company':'A','public_lower':'2025-06-01T00:00:00+05:30'}
        facts=[{'company':'A','metric':'quarterly_revenue_cr','basis':'consolidated','period_end':p,'public_at':pub,'value':100,'id':str(i)} for i,(p,pub) in enumerate([('2024-06-30','2024-08-01'),('2024-09-30','2024-11-01'),('2024-12-31','2025-02-01'),('2025-03-31','2025-05-01')])]
        self.assertEqual(trailing_revenue(facts,event)['value_cr'],400)
        self.assertEqual(trailing_revenue(facts,{'company':'A','public_lower':'2026-06-01T00:00:00+05:30'})['status'],'four_quarter_history_stale')
        facts[-1]['public_at']='2025-06-01T00:00:00+05:30'
        self.assertIsNone(trailing_revenue(facts,event)['value_cr'])

    def test_release_dateline_overrides_earlier_conflicting_cover_date(self):
        from unittest.mock import patch
        from server.fundamental import extract_document
        source={**self.source(),'content':b'test','content_type':'test'}
        candidate={'company':'TRANSRAILL','symbol':'TRANSRAILL-EQ','segment':'transmission_epc','title':'Financial results','archive_source_id':'fixture'}
        body='TRANSRAIL LIGHTING LIMITED October 3, 2026. Financial results for the quarter ended September 30, 2026. Mumbai | Tuesday, 3rd November 2026 - Transrail announces results. '+('context '*30)
        with patch('server.fundamental.document_text',return_value=(body,[body])):
            _,_,document=extract_document(source,candidate)
        self.assertEqual(document['public_at'][:10],'2026-11-03')

    def test_boilerplate_page_does_not_establish_same_economic_document(self):
        first='Company A secured an order for 500 crore '+('different details '*20)
        shared='Generic company background '+('boilerplate '*30)
        other='Company A secured an order for 900 crore '+('unrelated project '*20)
        self.assertIsNone(exact_document_match((first+shared,[first,shared]),(other+shared,[other,shared]),500))
        self.assertEqual(exact_document_match((first,[first]),('cover '+first,['cover',first]),500),'complete_original_text_contained')
        cover='Same issuer, date and 500 crore amount '+('same legal cover '*20)
        self.assertIsNone(exact_document_match((cover+first,[cover,first]),(cover+other,[cover,other]),500))

    def test_independent_financial_review_can_exist_without_any_market_label(self):
        with tempfile.TemporaryDirectory() as directory:
            db=Path(directory)/'fixture.sqlite3';store.initialize(db)
            sha=store.source(db,'fixture-source','test','https://example.invalid',b'isolated test evidence',{})
            f=fact({**self.source(),'sha256':sha},'annual_revenue_cr',100,'INR_crore','consolidated','2024-03-31','2024-05-01','isolated',1,'fixture')
            store.save_rows(db,'research_facts',[f])
            checked={'passed':True,'notes':'Unit fixture only','source_sha256':[sha]}
            review={'target':'financial_facts_verified','independent_reviewer':'Unit fixture reviewer','independent_of_extraction':True,
                    'financial_source_reviews':[{'fact_bindings':{f['id']:store.fingerprint(f)},'checks':{k:copy.deepcopy(checked) for k in FACT_CHECKS}}]}
            invalid=copy.deepcopy(review);invalid['independent_of_extraction']=False
            with self.assertRaises(ValueError):submit_financial(invalid,db)
            invalid=copy.deepcopy(review);invalid['independent_reviewer']='Codex'
            with self.assertRaises(ValueError):submit_financial(invalid,db)
            invalid=copy.deepcopy(review);invalid['financial_source_reviews'][0]['fact_bindings'][f['id']]='changed'
            with self.assertRaises(ValueError):submit_financial(invalid,db)
            self.assertTrue(submit_financial(review,db))
            with store.connect(db,readonly=True) as connection:
                saved=json.loads(connection.execute('SELECT payload FROM research_reviews').fetchone()[0])
            self.assertEqual(saved['events'],[])

    def test_paper_information_does_not_require_or_create_predictive_probability(self):
        row={'event':{'company':'UNIT','event_class':'confirmed_order_candidate'},'features':{'materiality_pct':30},'research_verified':False,
             'memory_statistics':{'companies':1},'market_reaction_prediction':{'probability':None,'status':'abstain'}}
        assessments,alert=separate_assessments(row)
        self.assertIsNone(assessments['combined_confidence']);self.assertIsNone(alert['message'])
        row['research_verified']=True
        _,alert=separate_assessments(row)
        self.assertEqual(alert['status'],'paper_information_only')
        self.assertFalse(alert['external_delivery']);self.assertFalse(alert['predictive_alert_enabled'])
        self.assertIsNone(alert['predictive_probability'])

    def test_fundamental_review_does_not_need_or_verify_future_market_outcome(self):
        from tools.review_research import submit,fundamental_binding
        with tempfile.TemporaryDirectory() as directory:
            db=Path(directory)/'fixture.sqlite3';store.initialize(db)
            sha=store.source(db,'document','test','https://example.invalid',b'isolated statement',{})
            row={'id':'isolated','event':{'company':'UNIT','source_sha256':sha},'facts':{'annual_revenue_cr':{'id':'annual','source_sha256':sha}},
                'eligibility':'provisional','features':{'missing':['debt','market_context']},'flags':[],'outcomes':{},'pre_context':{},'independently_reviewed_fact_ids':['annual']}
            check={'passed':True,'notes':'Isolated independent-review logic fixture','source_sha256':[sha]}
            review={'target':'fundamental_verified','independent_reviewer':'Unit fixture reviewer','independent_of_extraction':True,
                'events':[{'id':row['id'],'evidence_binding':fundamental_binding(row),'checks':{'identity':check,'publication':check}}]}
            self.assertTrue(submit(review,[row],db))
            self.assertEqual(row['outcomes'],{})
            changed=copy.deepcopy(row);changed['independently_reviewed_fact_ids']=[]
            with self.assertRaises(ValueError):submit(review,[changed],db)


if __name__=='__main__':unittest.main()
