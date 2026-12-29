"""Notification-policy fixtures, never real event performance or training labels."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs

from server import live_paper as live, news_importance as gate, product, research_store as store


class ImportanceTests(unittest.TestCase):
    def setUp(self):
        # Fixture databases must not inherit the user's active scanner mode.
        mode=patch('server.volume_shockers.enabled',return_value=False)
        mode.start();self.addCleanup(mode.stop)
        self.event={'id':'fixture','title':'KEC International','description':'Order secured','provider':'nse',
                    'url':'https://nsearchives.nseindia.in/fixture.pdf','published_at':store.stamp()}
        self.pack={'source_id':'fixture','pages':[{'page':1,'text':'NSE Symbol: KEC. The company has secured orders worth INR 1,200 crores.'}]}
        self.settings={**live.DEFAULTS}
        self.financial={'annual_revenue_cr':4800,'revenue_evidence':{'source_id':'revenue-fixture','evidence':'Consolidated annual revenue INR 4,800 crore.'}}

    def assess(self,text=None,financial=None):
        if text:self.pack['pages'][0]['text']=text
        fact=live.factual_news(self.event,self.pack,self.settings)
        return gate.assess(self.event,self.pack,fact,self.settings,financial_context=financial)

    def test_official_provenance_and_big_absolute_order_do_not_imply_materiality(self):
        # Material confirmed orders (>= 25 Cr) deliver immediately without waiting for uncached revenue;
        # when revenue IS locally cached, scale-aware ratio applies (1200/120000 = 1% is held unless >= 500 Cr).
        self.assertEqual(self.assess()['decision'],'deliver')
        self.assertTrue(self.assess().get('local_factual_complete'))
        small_order=self.assess('NSE Symbol: KEC. The company has secured orders worth INR 10 crores.',financial={**self.financial,'annual_revenue_cr':120000})
        self.assertIn(small_order['decision'],('investigate','digest'))
        large=self.assess('NSE Symbol: KEC. The company has secured orders worth INR 1,200 crores.',financial=self.financial)
        self.assertEqual(large['decision'],'deliver');self.assertTrue(large.get('local_factual_complete'))
        self.assertEqual(large['order_revenue_ratio_pct'],25)
        self.assertIsNone(large['market_reaction_probability'])

    def test_director_eligibility_negation_is_not_an_operational_restriction(self):
        self.event['description']='Appointment of Director (Commercial)'
        result=self.assess('NSE Symbol: KEC. Appointment of Director (Commercial). She is neither related to any Director nor been debarred from holding the office by any SEBI order.')
        self.assertEqual(result['decision'],'suppress')
        self.assertEqual(result['event_type'],'administrative_personnel')
        self.event['description']='Change in management'
        result=self.assess('TypeOfChange [contextRef=MainD]: Appointment CategoryForChange: Director AffirmationThatThePersonProposedToBeAppointedAsDirectorIsNotDebarredFromHoldingTheOffice: true')
        self.assertEqual(result['decision'],'suppress')

    def test_negated_restriction_and_section_reference_do_not_authorize_delivery(self):
        self.event['description']='Regulatory update'
        for text in ('The company is not prohibited from lending.', 'This notice refers to section 45L.', 'The company has not received an import alert.'):
            self.assertNotEqual(self.assess(text)['decision'],'deliver')

    def test_genuine_restriction_retained_for_scope_review(self):
        self.event['description']='Regulatory update'
        result=self.assess('The company licence was revoked by the regulator with effect from today.')
        self.assertEqual(result['event_type'],'operational_restriction')
        self.assertEqual(result['decision'],'investigate')

    def test_unchanged_annexed_results_are_not_new_results(self):
        self.event['description']='Financial results resubmission. Contents Remain Unchanged.'
        self.pack['pages'].append({'page':2,'text':'Financial results: revenue from operations INR 500 crores.'})
        self.assertIsNone(live.factual_news(self.event,self.pack,self.settings))
        self.assertEqual(self.assess()['decision'],'suppress')

    def test_clarifications_require_original_comparison(self):
        self.event['description']='Reply to Clarification - Financial results'
        self.assertEqual(self.assess()['event_type'],'results_clarification')
        self.assertEqual(self.assess()['decision'],'investigate')

    def test_new_significant_order_is_not_suppressed_by_generic_keywords(self):
        self.event['description']='Order secured'
        self.assertEqual(self.assess(financial=self.financial)['decision'],'deliver')

    def test_consortium_gross_order_is_not_attributable_revenue(self):
        r=self.assess('NSE Symbol: KEC. Our consortium has secured orders worth INR 1,200 crores.',self.financial)
        self.assertEqual(r['decision'],'investigate')

    def test_similarly_named_kalpataru_is_not_kpil(self):
        self.event.update(title='Kalpataru Limited',description='Acquisition update')
        self.pack['pages'][0]['text']='NSE Code: KALPATARU. Completed the acquisition of 16.67% in step down subsidiaries.'
        r=self.assess();self.assertEqual(r['issuer']['ticker'],'KALPATARU');self.assertNotEqual(r['issuer']['company_id'],'KPIL')
        self.assertEqual(r['decision'],'investigate')

    def test_penalty_not_called_immaterial_without_context(self):
        self.event.update(title='RBI monetary penalty on issuer',provider='rbi',description='')
        r=self.assess('RBI imposed a monetary penalty of INR 4.50 lakh for asset classification failures.')
        self.assertEqual(r['decision'],'investigate');self.assertAlmostEqual(r['penalty_cr'],.045)

    def test_material_board_outcome_is_not_suppressed_as_administrative(self):
        self.event['description']='Outcome of Board Meeting'
        result=self.assess('The Board approved the strategic investment of INR 20 crore in a named business, subject to closing conditions.')
        self.assertEqual(result['decision'],'investigate')

    def test_cooperative_extension_without_listed_exposure_suppressed(self):
        self.event.update(title='Cooperative bank - Extension of Period',provider='rbi',description='')
        r=self.assess('RBI decided to further extend directions for a further period of three months.')
        self.assertEqual(r['decision'],'suppress')

    def test_html_escapes_all_dynamic_content_and_uses_ist(self):
        self.event.update(acquired_at=self.event['published_at'],document_acquired_at=self.event['published_at'])
        r=self.assess(financial=self.financial);r['issuer']['name']='<script>& issuer';r['risks']=['x < y & z']
        text=gate.render(self.event,r,live.factual_news(self.event,self.pack,self.settings))
        self.assertNotIn('<script>',text);self.assertIn('&lt;script&gt;&amp;',text);self.assertIn('IST',text)
        self.assertNotIn('unavailable',text);self.assertIn('<a href="https://',text)

    def test_unknown_preference_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'live.db';live.initialize(p)
            with self.assertRaises(ValueError):live.controls(p,{'alert_preference':'spam'})
            self.assertEqual(live.controls(p,{'alert_preference':'balanced'})['alert_preference'],'balanced')

    def test_publisher_topic_and_canonical_issuer_ignore_related_insolvency(self):
        self.event.update(title='Fixture Company raises deposit rates',description='Funding cost update',provider='bs_companies',source_authority='publisher_report')
        self.pack['pages'][0]['text']='Fixture Company raises fixed-deposit rates. Related story: NCLT insolvency appeal.'
        analysis={'development':{'title':'Deposit rate increase','status':'implementation','economic_development':'Fixed-deposit rates increased.','evidence':[]},
            'reasoning':{'hypotheses':[{'company_id':'FIXTURECO','direction':'mixed','materiality':'moderate','mechanism':'Higher rates may raise funding costs and attract deposits.','counterarguments':['Funding mix unknown.']}]},
            'news_company_mentions':[{'connection':'direct','company_name':'Fixture Company Limited'}],
            'financial_review_status':'completed','financial_review':{'unsupported_or_overstated_claims':[]},'retrieval':{}}
        resolved={'ticker':'FIXTURECO','name':'Fixture Company Limited','isin':'fixture-isin','status':'official_security_directory'}
        with patch('server.product.resolve_identity',side_effect=lambda e:resolved if e.get('title')=='Fixture Company Limited' else None),patch('server.product.DB',Path('nonexistent-market.sqlite3')):
            r=gate.assess(self.event,self.pack,None,self.settings,analysis=analysis)
        self.assertEqual(r['decision'],'deliver');self.assertEqual(r['event_type'],'funding_cost_change')
        self.assertEqual(r['issuer']['ticker'],'FIXTURECO')
        self.assertEqual(r['evidence_quality'],'publisher_report_not_independent_review')

    def test_small_absolute_order_can_be_large_for_small_company(self):
        self.pack['pages'][0]['text']='NSE Symbol: KEC. The company has secured orders worth INR 50 crores.'
        fact=live.factual_news(self.event,self.pack,self.settings)
        self.assertEqual(fact['order_value_cr'],50)
        r=gate.assess(self.event,self.pack,fact,self.settings,financial_context={**self.financial,'annual_revenue_cr':100})
        self.assertEqual(r['decision'],'deliver');self.assertEqual(r['order_revenue_ratio_pct'],50)

    def test_reviewed_order_can_qualify_below_old_cutoff_or_without_revenue(self):
        analysis={'development':{'status':'reported_development','economic_development':'Confirmed new contract with sourced business significance.','evidence':[]},
            'reasoning':{'hypotheses':[{'company_id':'KEC','direction':'potentially_positive','materiality':'moderate',
                'mechanism':'Source-supported event-specific economics.','counterarguments':['Execution and margin risks remain.']}]},
            'financial_review_status':'completed','financial_review':{'unsupported_or_overstated_claims':[]},
            'retrieval':{'financial_freshness_gaps':[]}}
        fact=live.factual_news(self.event,self.pack,self.settings)
        for revenue in (120000,None):
            fc={**self.financial,'annual_revenue_cr':revenue} if revenue else {}
            r=gate.assess(self.event,self.pack,fact,self.settings,financial_context=fc,analysis=analysis)
            self.assertEqual(r['decision'],'deliver')
            self.assertIsNone(r['market_reaction_probability'])
        analysis['retrieval']['financial_freshness_gaps']=['Latest annual revenue not acquired; no earnings magnitude claimed.']
        r=gate.assess(self.event,self.pack,fact,self.settings,analysis=analysis)
        self.assertEqual(r['decision'],'deliver');self.assertTrue(r['unknowns'])
        analysis['financial_review']['unsupported_or_overstated_claims']=['Unsupported profit estimate.']
        self.assertNotEqual(gate.assess(self.event,self.pack,fact,self.settings,analysis=analysis)['decision'],'deliver')
        analysis['financial_review']['unsupported_or_overstated_claims']=[]
        analysis['reasoning']['hypotheses'][0]['materiality']='negligible'
        self.assertIn(gate.assess(self.event,self.pack,fact,self.settings,analysis=analysis)['decision'],('investigate','digest'))

    def test_source_explicit_milestone_allows_preliminary_without_revenue(self):
        self.pack['pages'][0]['text']='NSE Symbol: KEC. The company has secured its largest ever order worth INR 1,200 crores.'
        r=self.assess()
        self.assertEqual(r['decision'],'deliver');self.assertTrue(r['preliminary'])
        self.assertNotIn('order_revenue_ratio_pct',r)
        rendered=gate.render(self.event,r,live.factual_news(self.event,self.pack,self.settings))
        self.assertIn('₹1,200 Cr Order Win',rendered)
        self.assertNotIn('Preliminary factual notice',rendered)
        self.assertNotIn('Sent ',rendered)
        self.event['provider']='et_markets'
        self.assertEqual(self.assess()['decision'],'investigate')

    def test_loss_making_exit_can_alert_without_an_order_or_profit_estimate(self):
        self.event['description']='Closure of business operations'
        r=self.assess('NSE Symbol: KEC. We have discontinued the loss-making operations. Exit costs are being assessed.')
        self.assertEqual(r['decision'],'deliver');self.assertTrue(r['preliminary'])
        self.assertEqual(r['direction'],'mixed');self.assertNotIn('order_revenue_ratio_pct',r)
        self.assertIn('could reduce cash burn',r['why_it_matters'])
        r=self.assess('NSE Symbol: KEC. We are considering closure of loss-making operations.')
        self.assertNotEqual(r['decision'],'deliver')

    def test_legacy_outbox_is_not_grandfathered_into_delivery(self):
        with tempfile.TemporaryDirectory() as d:
            service=live.LivePaper(path=Path(d)/'live.db',research_path=Path(d)/'research.db')
            live.enqueue_alert(service.path,'fixture',1,'Legacy unreviewed news')
            with patch('server.live_paper.telegram_send') as send:service.deliver();send.assert_not_called()
            with store.connect(service.path,readonly=True) as db:self.assertEqual(db.execute('SELECT state FROM live_alerts').fetchone()[0],'held_importance_review')

    def test_telegram_html_parse_mode_is_transmitted(self):
        from io import BytesIO
        import os
        response=BytesIO(b'{"ok":true,"result":{"message_id":1}}')
        with patch.dict(os.environ,{'TELEGRAM_BOT_TOKEN':'fixture','TELEGRAM_CHAT_ID':'fixture'}),patch('server.live_paper.urlopen',return_value=response) as opened:
            self.assertEqual(live.telegram_send('<b>Fixture</b>',parse_mode='HTML')['status'],'sent')
        fields=parse_qs(opened.call_args.args[0].data.decode());self.assertEqual(fields['parse_mode'],['HTML'])

    def test_scope_and_publication_checks_exclude_future_or_standalone_denominators(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'research.db';store.initialize(p)
            rows=[{'id':'future','public_at':'2027-05-01T00:00:00+00:00','period_end':'2027-03-31','basis':'consolidated'},
                  {'id':'wrong-scope','public_at':'2026-05-01T00:00:00+00:00','period_end':'2026-03-31','basis':'standalone'},
                  {'id':'future-period','public_at':'2026-05-01T00:00:00+00:00','period_end':'2027-03-31','basis':'consolidated'}]
            with store.connect(p) as db:
                for row in rows:
                    row.update(source_id='s',value=4800,unit='INR_crore',evidence='Revenue INR 4,800 crore.')
                    db.execute('INSERT INTO research_facts VALUES(?,?,?,?,?)',(row['id'],'KEC','annual_revenue_cr',row['public_at'],json.dumps(row)))
            self.assertEqual(gate.context(p,'KEC','2026-12-11T00:00:00+00:00'),{})

    def test_context_attaches_point_in_time_financial_facts_without_inventing_market_cap(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'research.db';store.initialize(p)
            source_id='financial-source'
            store.source(p,source_id,'official_xbrl','https://example.org/filing',
                b'Official retained filing',{'company':'KEC'})
            facts=[
                ('annual_revenue_cr',4800.0,'INR_crore','2025-03-31'),
                ('pat_cr',220.0,'INR_crore','2025-03-31'),
                ('borrowings_cr',700.0,'INR_crore','2025-03-31'),
                ('order_book_cr',9300.0,'INR_crore','2025-03-31'),
            ]
            with store.connect(p) as db:
                for metric,value,unit,period in facts:
                    row={'metric':metric,'value':value,'unit':unit,'basis':'consolidated',
                        'period_end':period,'public_at':'2025-05-01T00:00:00+00:00',
                        'source_id':source_id,'source_sha256':store.fingerprint(b'Official retained filing'),
                        'source_url':'https://example.org/filing','evidence':f'{metric} {value:g}',
                        'extraction_method':'official_nse_ixbrl_deterministic'}
                    db.execute('INSERT INTO research_facts VALUES(?,?,?,?,?)',
                        (metric,'KEC',metric,row['public_at'],store.encode(row)))
            result=gate.context(p,'KEC','2025-06-01T00:00:00+00:00')
            self.assertEqual(result['annual_revenue_cr'],4800)
            self.assertEqual(result['pat_cr'],220)
            self.assertEqual(result['borrowings_cr'],700)
            self.assertEqual(result['order_book_cr'],9300)
            self.assertAlmostEqual(result['order_book_to_revenue_pct'],193.75)
            self.assertIsNone(result['market_cap_cr'])
            self.assertIn('unavailable',result['market_cap_status'])

    def test_context_attaches_only_a_dated_market_cap_source_known_by_event_time(self):
        with tempfile.TemporaryDirectory() as d:
            research=Path(d)/'research.db';market=Path(d)/'market.db'
            store.initialize(research);product.initialize(market)
            acquired='2025-06-01T00:00:00+00:00'
            url='https://portal.amfiindia.com/spages/AverageMarketCapitalization31Mar2025.xlsx'
            source=b'retained official AMFI workbook fixture'
            digest=product.retain('amfi_market_cap',url,source,acquired_at=acquired,path=market)
            with store.connect(market) as db:
                db.execute('CREATE TABLE IF NOT EXISTS market_cap_observations(isin TEXT,period_end TEXT,source_sha256 TEXT,payload TEXT)')
                row={'isin':'INE123A01010','name':'Fixture Limited','nse_symbol':'FIXTURE',
                     'average_market_cap_cr':1200.0,'period_end':'2025-03-31',
                     'measure':'six_month_average_full_market_cap','identity_matched':True,
                     'current_market_cap_cr':None,'current_market_cap_verified':False,
                     'source_url':url,'source_sha256':digest,'acquired_at':acquired}
                db.execute('INSERT INTO market_cap_observations VALUES(?,?,?,?)',
                           (row['isin'],row['period_end'],digest,store.encode(row)))
            identity={'status':'official_security_directory','isin':'INE123A01010'}
            result=gate.context(research,'FIXTURE','2025-06-02T00:00:00+00:00',
                                issuer_identity=identity,market_path=market)
            self.assertEqual(result['dated_average_market_cap_cr'],1200)
            self.assertEqual(result['dated_market_cap_context']['period_end'],'2025-03-31')
            self.assertFalse(result['dated_market_cap_context']['current_market_cap_verified'])
            self.assertIsNone(result['market_cap_cr'])
            self.assertEqual(result['market_cap_status'],'dated_six_month_average_available_not_current')
            earlier=gate.context(research,'FIXTURE','2025-05-31T00:00:00+00:00',
                                 issuer_identity=identity,market_path=market)
            self.assertIsNone(earlier['dated_average_market_cap_cr'])

    def test_prior_announcement_reference_does_not_become_new_order(self):
        r=self.assess('NSE Symbol: KEC. Further to our earlier announcement, the company has secured orders worth INR 1,200 crores.',self.financial)
        self.assertEqual(r['decision'],'investigate');self.assertEqual(r['novelty'],'incremental_change_unresolved')

    def test_verified_page_repetition_only_allows_digest(self):
        self.event['description']='Reply to clarification - financial results'
        self.pack['source_sha256']='current'
        self.event['financial_version_comparison']={'source_id':'original','clarification_source_sha256':'current','all_original_pages_exact_text_matches':True}
        self.assertEqual(self.assess()['decision'],'digest')
        self.event['financial_version_comparison']['clarification_source_sha256']='wrong-source'
        self.assertEqual(self.assess()['decision'],'investigate')

    def test_nse_non_order_catalyst_qualifies_for_level2_and_renders_history(self):
        self.event.update(title='Polycab India Limited',description='Q2 FY27 financial results: Net profit jumps 49% YoY',provider='nse')
        self.pack['pages'][0]['text']='NSE Symbol: POLYCAB. Revenue from operations grew 53% YoY and net profit jumped 49%.'
        analysis={
            'development':{'title':'Polycab Q2 results','status':'reported_development',
                'economic_development':'Strong Q2 revenue and profit expansion across wires and cables.',
                'evidence':[{'source_id':'fixture','page':1,'quote':'Revenue from operations grew 53% YoY'}]},
            'reasoning':{'hypotheses':[{'company_id':'POLYCAB','direction':'potentially_positive',
                'mechanism':'Strong volume-led revenue and profit expansion.',
                'counterarguments':['Copper price pass-through may inflate topline.'],
                'unknowns':['FMEG segment margins'],'materiality':'high',
                'materiality_basis':'49% YoY net profit growth'}]},
            'retrieval':{'financial_freshness_gaps':[]},
            'financial_review_status':'completed','financial_review':{'unsupported_or_overstated_claims':[]},
            'historical_memory_candidates':[{'event_id':'prior-polycab','public_at':'2025-10-20T10:00:00+00:00',
                'mechanism_bucket':'earnings_results','development':{'title':'Prior quarterly earnings beat'},
                'companies':['POLYCAB'],'outcome_identity_version':2,
                'outcomes':[{'excess_return_pp':3.45,'company_id':'POLYCAB','comparable_event_id':'prior-polycab','holding_sessions':5}]}]}
        with patch('server.product.DB', Path('nonexistent-market.sqlite3')):
            r=gate.assess(self.event,self.pack,None,self.settings,analysis=analysis)
        self.assertEqual(r['decision'],'deliver');self.assertEqual(r['event_type'],'earnings_update')
        html_out=gate.render(self.event,r,None,analysis)
        self.assertIn('Prior quarterly earnings beat',html_out)
        self.assertIn('+3.45 pp',html_out)
        analysis['historical_memory_candidates'][0]['outcomes'][0]['company_id']='WRONG_ISSUER'
        self.assertNotIn('+3.45 pp',gate.render(self.event,r,None,analysis))
        self.assertNotIn('remains insufficient for a validated market prediction',html_out)

    def test_deterministic_restrictions_minor_penalties_wos_and_repeat_l1(self):
        self.event.update(title='ECL Finance',description='RBI supervisory restrictions',provider='rbi')
        r1=self.assess('RBI directed ECL Finance under Section 45L to cease and desist from undertaking structured transactions.')
        self.assertEqual(r1['event_type'],'operational_restriction');self.assertEqual(r1['decision'],'investigate')
        self.event.update(title='SRF Limited',description='Penalty intimation',provider='nse')
        r2=self.assess('Customs imposed Rs., redemption fine of Rs. 1,00,000 and penalty of INR 25,000.')
        self.assertEqual(r2['event_type'],'minor_monetary_penalty');self.assertEqual(r2['decision'],'digest')
        self.event.update(title='NBCC (India) Limited',description='Intimation of date of hearing',provider='nse')
        r3=self.assess('Fixation of date of hearing for amalgamation of wholly-owned subsidiary HSCC into NBCC.')
        self.assertEqual(r3['event_type'],'administrative_restructuring_notice');self.assertEqual(r3['decision'],'suppress')
        self.event.update(title='Patel Engineering Limited',description='Clarification',url='https://nsearchives.nseindia.com/Final_Revised.pdf',provider='nse')
        r4=self.assess('Further to our earlier intimation, this replaces the word declared with emerged as L1.')
        self.assertEqual(r4['event_type'],'repeat_clarification');self.assertEqual(r4['decision'],'digest')


if __name__=='__main__':unittest.main()
