"""Isolated logic fixtures; never research observations or reported model performance."""
import copy
import unittest
import io
import zipfile
from server.fundamental import dates,comparables,extract_financial_candidates,market_outcomes,document_text
from tools.run_fundamental_research import evaluate
from server.research_memory import FINANCIAL_FIELDS, memory_statistics, volume_context
from server.research_evaluation import company_holdout_folds
from server.fundamental import extract_document
from unittest.mock import patch


class FundamentalResearchTests(unittest.TestCase):
    def test_docx_preserves_digits_across_word_runs(self):
        xml='<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Revenue INR 19,6</w:t></w:r><w:r><w:t>26 crores</w:t></w:r></w:p></w:body></w:document>'
        content=io.BytesIO()
        with zipfile.ZipFile(content,'w') as z:z.writestr('word/document.xml',xml)
        body,_=document_text(content.getvalue(),'application/octet-stream')
        self.assertEqual(body,'Revenue INR 19,626 crores')

    def test_consolidated_block_after_standalone_and_month_first_reporting_period(self):
        source={'id':'isolated-test','metadata':{'company':'KPIL'},'sha256':'test','url':'https://example.invalid','collected_at':'2026-01-01'}
        body='Announces Financial Results for full year ended March 31, 2025 STANDALONE FINANCIAL HIGHLIGHTS Full Year Performance Revenue for FY25 stands at INR 80 crores Net Debt at INR 9 crores CONSOLIDATED FINANCIAL HIGHLIGHTS Quarterly Performance EBITDA Margin at 17% Full Year Performance Revenue for FY25 stands at INR 100 crores EBITDA Margin at 8.2% Net Debt stands at INR 20 crores'
        facts={f['metric']:f for f in extract_financial_candidates(source,body,'2025-05-16')}
        self.assertEqual(facts['annual_revenue_cr']['value'],100)
        self.assertEqual(facts['annual_revenue_cr']['period_end'],'2025-03-31')
        self.assertEqual(facts['annual_ebitda_margin_pct']['value'],8.2)
        self.assertEqual(facts['net_debt_cr']['value'],20)
    def test_dates_do_not_infer_a_year_from_filename_or_cms(self):
        self.assertEqual(dates('24th January'),[])
        self.assertEqual(dates('24th January 2025')[0][1],'2025-01-24')
        self.assertEqual(dates('January 24, 2025')[0][1],'2025-01-24')
        self.assertEqual(dates('31/02/2025'),[])

    def test_annual_consolidated_scope_excludes_standalone_and_quarter_revenue(self):
        source={'id':'isolated-test','metadata':{'company':'KPIL'},'sha256':'test','url':'https://example.invalid','collected_at':'2026-01-01'}
        body='Announces Q4 FY24 Results Annual consolidated revenue of INR 100 crores Mumbai 8 May 2024 full year ended 31 March 2024 CONSOLIDATED FINANCIAL HIGHLIGHTS Quarterly Revenue at INR 30 crores Yearly Performance EBITDA Margin at 8.3% for FY24 Net Debt stand at INR 20 crores STANDALONE FINANCIAL Revenue INR 80 crores Net Debt at INR 9 crores'
        facts=extract_financial_candidates(source,body,'2024-05-08')
        found={f['metric']:f['value'] for f in facts}
        self.assertEqual(found['annual_revenue_cr'],100)
        self.assertEqual(found['net_debt_cr'],20)
        self.assertNotEqual(found['annual_revenue_cr'],30)
        quarter=extract_financial_candidates(source,'Announces Q1 FY25 Results CONSOLIDATED Revenue at INR 40 crores quarter ended 30 June 2024','2024-07-29')
        self.assertNotIn('annual_revenue_cr',[f['metric'] for f in quarter])

    def row(self,company,publication,outcome_day):
        return {'id':company,'event':{'company':company,'public_at':publication,'public_lower':publication,'identity_key':company,'kind':'win','contract_status':'confirmed_candidate','segment':'transmission_epc','economic_development':'secured transmission construction order','duration_months':None,'pdf_date':publication[:10],'title':'Isolated logic fixture','source_url':'https://example.invalid','source_sha256':'test'},
          'features':{'materiality_pct':10,'net_debt_to_annual_revenue':.1,'backlog_to_annual_revenue':1,'annual_ebitda_margin_pct':10,'rally_20d_pct':None},'outcomes':{'1D':{'outcome_public_after':outcome_day,'excess_return_pct':1,'label':1}},'eligibility':'provisional'}

    def test_memory_excludes_future_outcomes_same_company_and_future_announcements(self):
        subject=self.row('A','2025-05-02T00:00:00+05:30','2025-05-06T23:59:00+05:30')
        prior=self.row('B','2025-04-02T00:00:00+05:30','2025-04-04T23:59:00+05:30')
        unavailable=self.row('C','2025-05-01T00:00:00+05:30','2025-05-05T23:59:00+05:30')
        self.assertEqual([r['company'] for r in comparables([prior,unavailable,subject],subject)],['B'])
        self.assertIn('execution duration and contract economics',comparables([prior],subject)[0]['missing_dimensions'])
        self.assertIsNone(comparables([prior],subject)[0]['probability'])

    def test_missing_stock_session_does_not_shift_entry_forward(self):
        event={'public_at':'2025-01-01T23:59:00+05:30','symbol':'FIXTURE','kind':'win'}
        bar=lambda day:{'bar':{'open':100,'close':101,'volume':100},'source_id':'isolated-test'}
        series={'Nifty 50':{d:bar(d) for d in ['2025-01-02','2025-01-03','2025-01-06']},'FIXTURE':{d:bar(d) for d in ['2025-01-03','2025-01-06']}}
        self.assertNotIn('1D',market_outcomes(event,series))

    def test_no_eligible_rows_means_no_fitted_model_or_fabricated_metrics(self):
        report={'coverage':[],'models':{'catboost':{'status':'blocked_eligibility','accuracy':None}}}
        evaluate(report,[])
        self.assertTrue(report['training_blockers'])
        self.assertEqual(report['partition_counts']['test'],0)
        self.assertIsNone(report['models']['catboost']['accuracy'])

    def test_deleting_any_financial_input_cannot_improve_distance_or_weight(self):
        subject=self.row('A','2025-05-02T00:00:00+05:30','2025-05-06T23:59:00+05:30')
        prior=self.row('B','2025-04-02T00:00:00+05:30','2025-04-04T23:59:00+05:30')
        prior['features']['materiality_pct']=100
        original=comparables([prior],subject)[0]
        for field,_,_ in FINANCIAL_FIELDS:
            for target in ('subject','comparator'):
                s,r=copy.deepcopy(subject),copy.deepcopy(prior)
                (s if target=='subject' else r)['features'][field]=None
                self.assertEqual(comparables([r],s),[])
                observed=comparables([r],s,include_incomplete=True)[0]
                self.assertGreaterEqual(observed['distance'],original['distance'])
                self.assertLessEqual(observed['evidence_weight'],original['evidence_weight'])
                self.assertIsNone(observed['probability'])

    def test_one_peer_company_does_not_become_multiple_independent_companies(self):
        subject=self.row('A','2025-05-02T00:00:00+05:30','2025-05-06T23:59:00+05:30')
        candidates=[]
        for i in range(5):
            row=self.row('B','2025-04-02T00:00:00+05:30','2025-04-04T23:59:00+05:30')
            row['id']=str(i);row['event']['identity_key']=str(i);candidates.append(row)
        summary=memory_statistics(comparables(candidates,subject))
        self.assertEqual(summary['effective_company_sample_size'],1)
        self.assertEqual(summary['largest_company_weight_share'],1)
        other=self.row('C','2025-04-02T00:00:00+05:30','2025-04-04T23:59:00+05:30')
        self.assertEqual({m['company'] for m in comparables(candidates+[other],subject,limit=2)},{'B','C'})

    def test_volume_ignores_post_announcement_and_uses_disjoint_5v20_windows(self):
        from datetime import date,timedelta
        days=[(date(2025,1,1)+timedelta(days=i)).isoformat() for i in range(27)]
        stock={d:{'bar':{'volume':100},'source_id':'test'} for d in days}
        stock[days[24]]['bar']['volume']=500
        stock[days[25]]['bar']['volume']=9999999
        ctx=volume_context({'public_lower':days[25]+'T00:00:00+05:30'},stock,days)
        self.assertEqual(ctx['last_session_vs_prior20_median'],5)
        self.assertEqual(ctx['last5_mean_vs_previous20_mean'],1.8)
        self.assertLess(ctx['last_day'],days[25])
        del stock[days[10]]
        self.assertIsNone(volume_context({'public_lower':days[25]},stock,days)['surge_ge_3x'])

    def test_company_holdout_excludes_issuer_from_training_calibration_and_future_memory(self):
        from datetime import date,timedelta
        rows=[]
        for i in range(30):
            day=(date(2024,1,1)+timedelta(days=i*4)).isoformat()
            end=(date(2024,1,2)+timedelta(days=i*4)).isoformat()
            for c in ('A','B','C'):
                row=self.row(c,day+'T00:00:00+05:30',end+'T23:59:00+05:30');row['id']=c+day
                row['outcomes']['1D']['label']=i%2;rows.append(row)
        protocol={'partitions':[.6,.2,.2],'minimum_partition_labels':[5,2,2]}
        for fold in company_holdout_folds(rows,protocol):
            self.assertEqual(fold['company_overlap_violations'],0)
            self.assertFalse(fold['blockers'])
            for group in ('train','calibration'):
                self.assertTrue(all(r['event']['company']!=fold['held_out_company'] for r in fold['groups'][group]))
            self.assertTrue(all(r['event']['company']==fold['held_out_company'] for r in fold['groups']['test']))
            self.assertTrue(all(r['outcomes']['1D']['outcome_public_after'][:10]<fold['boundaries']['calibration_day'] for r in fold['groups']['train']))

    def extract_fixture(self,title,body):
        source={'id':'test','sha256':'test','url':'https://example.invalid','content':b'test','content_type':'test','metadata':{'company':'BAJEL'}}
        candidate={'title':title,'company':'BAJEL','symbol':'BAJEL-EQ','segment':'transmission_epc','archive_source_id':'test'}
        with patch('server.fundamental.document_text',return_value=(body,[body])):
            return extract_document(source,candidate)[0]

    def test_management_target_does_not_become_an_order_or_materiality(self):
        event=self.extract_fixture('Bajel eyes Rs 30000 crore orders in FY27','BAJEL Mumbai, 20 May 2026. Company targets new orders. Last year it secured orders worth Rs 1000 crore. '+('context '*30))
        self.assertEqual(event['event_class'],'management_guidance')
        self.assertIsNone(event['order_value_cr'])
        self.assertIn('not_a_confirmed_contract_event',event['flags'])

    def test_classification_band_is_not_a_contract_amount(self):
        event=self.extract_fixture('Award announcement','BAJEL Mumbai, 26 October 2026. Company has been awarded a Major EPC order of GIS Substation. Project Classification Significant Orders Rs 50 Cr to Rs 100 Cr Major Orders Rs 200 Cr to Rs 300 Cr '+('context '*30))
        self.assertIsNone(event['order_value_cr'])
        self.assertIn('order_amount_unknown_or_range',event['flags'])

    def test_equal_company_date_amount_does_not_merge_distinct_documents(self):
        common='BAJEL Mumbai, 26 October 2026. Company has been awarded an order worth Rs 500 crore. '
        a=self.extract_fixture('Award',common+'Gujarat transmission project. '+('context '*30))
        b=self.extract_fixture('Award',common+'Mumbai GIS substation. '+('context '*30))
        self.assertNotEqual(a['identity_key'],b['identity_key'])
        self.assertIsNone(a['underlying_contract_identity'])

    def test_five_session_return_has_five_sessions_and_explicit_protocol(self):
        from datetime import date,timedelta
        days=[(date(2025,1,2)+timedelta(days=i)).isoformat() for i in range(7)]
        bar=lambda d:{'bar':{'open':100,'close':101,'volume':100},'source_id':'test'}
        series={symbol:{d:bar(d) for d in days} for symbol in ('Nifty 50','TEST')}
        outcomes=market_outcomes({'public_at':'2025-01-01T23:59:00+05:30','symbol':'TEST','kind':'win'},series)
        self.assertEqual(outcomes['5D']['exit_day'],days[4])
        self.assertEqual(outcomes['1D']['holding_sessions'],2)
        self.assertEqual(outcomes['ENTRY_SESSION']['entry_day'],outcomes['ENTRY_SESSION']['exit_day'])

    def test_shared_statement_review_requires_independent_checked_exact_fact_versions(self):
        import tempfile
        from pathlib import Path
        from server import research_store as store
        from server.fundamental import CHECKS
        from tools.review_research import submit,binding
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'isolated.sqlite3';store.initialize(path)
            digest=store.source(path,'prices','test','https://example.invalid',b'isolated evidence',{})
            row=self.row('A','2025-05-02T00:00:00+05:30','2025-05-06T23:59:00+05:30')
            row.update(facts={'annual_revenue_cr':{'id':'f1','source_sha256':digest}},flags=[],pre_context={'median_turnover_proxy_inr':100000000})
            row['event']['source_sha256']=digest;row['features']['missing']=[]
            row['outcomes']['1D']['price_sources']={'TEST':'prices'}
            checked={'passed':True,'notes':'Isolated logic fixture, not real verification','source_sha256':[digest]}
            item={'id':row['id'],'evidence_binding':binding(row),'checks':{c:copy.deepcopy(checked) for c in CHECKS}}
            for c in ('financial_basis','financial_values'):item['checks'][c]={'shared_review_ids':['s1']}
            shared={'id':'s1','fact_ids':['f1'],'checks':{c:copy.deepcopy(checked) for c in ('financial_basis','financial_values')}}
            review={'target':'research_verified','independent_reviewer':'Unit fixture reviewer','independent_of_extraction':True,'events':[item],'financial_source_reviews':[shared]}
            invalid=copy.deepcopy(review);invalid['financial_source_reviews'][0]['checks']['financial_values']['passed']=False
            with self.assertRaises(ValueError):submit(invalid,[row],path)
            invalid=copy.deepcopy(review);invalid['financial_source_reviews'][0]['fact_ids']=['wrong-version']
            with self.assertRaises(ValueError):submit(invalid,[row],path)
            invalid=copy.deepcopy(review);invalid['independent_of_extraction']=False
            with self.assertRaises(ValueError):submit(invalid,[row],path)
            self.assertTrue(submit(review,[row],path))


if __name__=='__main__':unittest.main()
