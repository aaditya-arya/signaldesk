"""Guardrails and arithmetic, not a measure of real model reasoning quality."""
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError

from server import business_intelligence as bi
from server import research_store as store
from server.gemini import Gemini, InferenceError, ROLES


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.db = self.root/'research.sqlite3'
        bi.initialize(self.db)
        body = b'Acme manufactures copper cables. Annual revenue was 500 crore.'
        digest = store.source(self.db, 'source', 'fixture', 'https://example.org/fixture', body,
            {'public_at':'2024-01-01T18:00:00+05:30'}, 'text/plain')
        self.pack = {'source_id':'source','source_sha256':digest,'source_url':'https://example.org/fixture',
            'public_at':'2024-01-01T18:00:00+05:30','pages':[{'page':1,'text':body.decode()}]}

    def profile(self, quote='Acme manufactures copper cables.', quantity=None):
        return bi.Profile(company_id='ACME', unknown_dimensions=[], claims=[bi.Claim(
            subject='Acme', relationship='manufactures', object='copper cables', scope='reported manufacturing activity',
            quantity_as_reported=quantity, evidence=bi.Citation(source_id='source',page=1,quote=quote))])

    def validate(self, value):
        return bi.validate_profile(value, 'fixture-call', self.db, 'ACME', [self.pack], profile_dir=self.root/'profiles')

    def test_exact_quote_admitted_but_never_independently_verified(self):
        r = self.validate(self.profile())
        self.assertEqual(len(r['claims']), 1)
        self.assertFalse(r['claims'][0]['independently_verified'])
        self.assertEqual(r['claims'][0]['evidence_tier'], 'C')

    def test_missing_dimensions_restored_when_model_claims_none_unknown(self):
        r = self.validate(self.profile())
        self.assertIn('subsidiaries',r['unknown_dimensions'])
        self.assertIn('financials',r['unknown_dimensions'])

    def test_invented_quote_excluded(self):
        r = self.validate(self.profile('Acme earns ten billion in copper profits.'))
        self.assertEqual(r['claims'], [])
        self.assertEqual(len(r['rejected_claims']), 1)

    def test_quantity_requires_explicit_quote(self):
        self.assertEqual(self.validate(self.profile(quantity='500 crore'))['claims'], [])

    def test_wrong_source_and_page_rejected(self):
        for field,value in [('source_id','other'),('page',2)]:
            citation={'source_id':'source','page':1,'quote':'Acme manufactures copper cables.'}
            citation[field]=value
            with self.assertRaises(ValueError):bi.check_citation(citation,[self.pack])

    def test_company_identity_cannot_be_substituted(self):
        r=self.profile();r.company_id='OTHER'
        with self.assertRaises(ValueError):self.validate(r)

    def test_unknown_fields_and_confidence_rejected(self):
        with self.assertRaises(ValidationError):
            bi.Reasoning.model_validate({'hypotheses':[],'abstention_reason':'Insufficient evidence',
                'evidence_limits':[],'confidence':0.99})

    def test_generic_ownership_and_joint_operations_not_subsidiaries(self):
        row=self.profile().claims[0].model_dump()
        row.update(relationship='owns_subsidiary',object='subsidiaries')
        self.assertTrue(bi.claim_issues(row))
        row.update(object='Other Company',evidence={'quote':'A joint operation, namely Other Company and its subsidiary.'})
        self.assertTrue(bi.claim_issues(row))
        row['evidence']['quote']='Other Company is a wholly owned subsidiary of Acme.'
        self.assertFalse(bi.claim_issues(row))
        row['evidence']['quote']='The proposed equity investment shall be completed by March 31.'
        self.assertTrue(bi.claim_issues(row))
        row.update(relationship='produces',evidence={'quote':'GenWorks is an authorized distributor of medical devices.'})
        self.assertTrue(bi.claim_issues(row))

    def test_unknown_future_and_stale_claims_excluded(self):
        r=self.validate(self.profile())['claims'][0]
        self.assertEqual(len(bi.retrieve_claims(self.db,{'products':['copper cables']},'2024-03-01T12:00:00+05:30')['claims']),1)
        self.assertEqual(bi.retrieve_claims(self.db,{'products':['copper cables']},r['known_from'])['excluded']['future'],1)
        self.assertEqual(bi.retrieve_claims(self.db,{'products':['copper cables']},'2027-03-01T12:00:00+05:30')['excluded']['stale'],1)
        unknown={**r,'id':'unknown','known_from':None}
        with store.connect(self.db) as db:
            db.execute('INSERT INTO research_generated_claims VALUES(?,?,?,?,?)',('unknown','ACME','source',None,store.encode(unknown)))
        self.assertEqual(bi.retrieve_claims(self.db,{'products':['copper cables']},'2024-03-01T12:00:00+05:30')['excluded']['unknown_date'],1)
        naive={**r,'id':'naive','known_from':'2024-01-01'}
        with store.connect(self.db) as db:
            db.execute('INSERT INTO research_generated_claims VALUES(?,?,?,?,?)',('naive','ACME','source','2024-01-01',store.encode(naive)))
        self.assertEqual(bi.retrieve_claims(self.db,{'products':['copper cables']},'2024-03-01T12:00:00+05:30')['excluded']['unknown_date'],2)

    def test_source_hash_checked(self):
        with store.connect(self.db) as db:
            db.execute("UPDATE research_artifacts SET content=?",(b'corrupt',))
        with self.assertRaises(ValueError):bi.read_source(self.db,'source')

    def test_event_issuer_claim_is_pinned_without_future_or_cross_company_substitution(self):
        self.validate(self.profile())
        query={'title':'Unrelated promoter filing'}
        r=bi.retrieve_claims(self.db,query,'2024-03-01T12:00:00+05:30',event_source_id='source',direct_company_ids=['ACME'])
        self.assertEqual(r['claims'][0]['company_id'],'ACME')
        self.assertEqual(r['claims'][0]['source_id'],'source')
        future=bi.retrieve_claims(self.db,query,'2023-01-01T12:00:00+05:30',event_source_id='source',direct_company_ids=['ACME'])
        self.assertEqual(future['claims'],[])

    def test_xml_projection_keeps_units_and_economic_fields_instead_of_namespace_boilerplate(self):
        raw=b'<xbrl xmlns:f="urn:fixture"><context id="OneD"><period>2024</period></context><f:NameOfTheCompany contextRef="OneD">Acme Limited</f:NameOfTheCompany><f:CostOfAcquisition contextRef="OneD" unitRef="INR" decimals="-7">200000000</f:CostOfAcquisition><f:ProfitAfterTax contextRef="OneD" unitRef="INR">-420000000</f:ProfitAfterTax></xbrl>'
        store.source(self.db,'xml','fixture','https://example.org/f.xml',raw,{},'application/xml')
        pack=bi.source_pack(bi.read_source(self.db,'xml'),'2024-01-01T00:00:00+00:00')
        text=pack['pages'][0]['text']
        self.assertIn('CostOfAcquisition [contextRef=OneD; unitRef=INR; decimals=-7]: 200000000',text)
        self.assertIn('-420000000',text);self.assertNotIn('xmlns',text)
        self.assertEqual(pack['source_sha256'],store.fingerprint(raw))

    def test_explicit_hypothetical_scenario_arithmetic(self):
        r=bi.scenario(expenditure=10000,addressable_fraction=.2,award_fraction=.05,years=3,revenue=5000,margin_fraction=.08)
        self.assertAlmostEqual(r['awards'],100)
        self.assertAlmostEqual(r['annual_revenue_fraction'],.006666666666666667)
        self.assertAlmostEqual(r['annual_ebitda'],2.666666666666667)
        self.assertTrue(r['hypothetical_assumptions_only'])
        self.assertIsNone(r['verified_financial_impact'])
        for fraction in [2,float('nan'),True]:
            with self.assertRaises(ValueError):
                bi.scenario(expenditure=10000,addressable_fraction=fraction,award_fraction=.05,years=3,revenue=5000,margin_fraction=.08)

    def test_materiality_assessment_allows_grounded_levels_and_mechanism_memory_filters_noise(self):
        from tools.complete_intelligence_cycles import comparable_memory
        h=bi.Hypothesis(company_id='ACME',connection_claim_ids=['c1'],direction='potentially_positive',
            mechanism='Order equals 25% of consolidated revenue.',assumptions=[],counterarguments=['Execution risk'],
            unknowns=[],materiality='high',materiality_basis='Order 500 Cr / Revenue 2000 Cr = 25%')
        self.assertEqual(h.materiality,'high')
        analysis={'event_source':{'source_id':'s1','public_at':'2026-12-11T10:00:00+00:00'},
            'development':{'title':'DGTR anti-dumping investigation on stainless steel','economic_development':'Anti-dumping import duty probe on 300/400 series CR flat stainless steel.','products':['stainless steel'],'industries':['steel']},
            'reasoning':{'hypotheses':[{'company_id':'JSL'}]}}
        memory=[
            {'id':'rbi-april-2025','source_id':'s2','source_sha256':'h2','url':'https://rbi.org.in/1','public_at':'2025-04-09T10:00:00+00:00',
             'development':{'title':'RBI repo rate cut 25 bps','economic_development':'Monetary policy repo rate cut by 25 bps.'}},
            {'id':'replay-test-kec','source_id':'s3','source_sha256':'h3','url':'https://nseindia.com/1','public_at':'2025-05-01T10:00:00+00:00',
             'memory_kind':'REPLAYED_HISTORICAL_TEST_NOT_PROSPECTIVE',
             'development':{'title':'Anti-dumping stainless steel synthetic replay','economic_development':'Synthetic anti-dumping stainless steel test.'}},
            {'id':'steel-safeguard-2025','source_id':'s4','source_sha256':'h4','url':'https://pib.gov.in/1','public_at':'2025-04-21T10:00:00+00:00',
             'development':{'title':'12% safeguard duty on steel flat products','economic_development':'India imposed safeguard duty on steel flat product imports against surges.'}},
        ]
        hits=comparable_memory(analysis,memory,{})
        self.assertEqual([x['event_id'] for x in hits],['steel-safeguard-2025'])


class GeminiTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        env=patch.dict('os.environ',{'GEMINI_API_KEY':'fixture-private-key'});env.start();self.addCleanup(env.stop)
        self.client=Gemini(log_dir=self.temp.name,max_calls=1)
        self.schema={'type':'object','properties':{'ok':{'type':'boolean'}},'required':['ok']}

    def test_exact_requested_models(self):
        self.assertEqual(list(ROLES.values()),['gemini-3.1-flash-lite','gemini-3.5-flash-lite','gemini-3.6-flash','gemini-3.6-flash'])

    def test_http_failure_redacted_and_no_automatic_retry(self):
        failure=urllib.error.HTTPError('https://generativelanguage.googleapis.com',429,'quota',{},io.BytesIO(b'fixture-private-key quota exceeded'))
        with patch.object(self.client.opener,'open',side_effect=failure) as opened:
            with self.assertRaises(InferenceError):self.client.generate('extraction','Public fixture',{},self.schema)
            with self.assertRaises(ValueError):self.client.generate('extraction','Public fixture',{},self.schema)
            self.assertEqual(opened.call_count,1)
        logs=[p for p in Path(self.temp.name).glob('*.json') if p.stem!='quota-state']
        self.assertEqual(len(logs),1)
        self.assertNotIn('fixture-private-key',logs[0].read_text())
        self.assertIn('[REDACTED]',logs[0].read_text())
        failure.close()

    def test_truncated_output_never_claimed_as_success(self):
        response=io.BytesIO(json.dumps({'candidates':[{'finishReason':'MAX_TOKENS','content':{'parts':[{'text':'{"ok":'}]}}]}).encode())
        response.status=200
        with patch.object(self.client.opener,'open',return_value=response):
            with self.assertRaises(InferenceError):self.client.generate('classification','Public fixture',{},self.schema)

    def test_request_bounds_prevent_network(self):
        self.client.max_input_chars=2
        with patch.object(self.client.opener,'open') as opened:
            with self.assertRaises(ValueError):self.client.generate('classification','too long',{},self.schema)
            opened.assert_not_called()


if __name__=='__main__':unittest.main()
