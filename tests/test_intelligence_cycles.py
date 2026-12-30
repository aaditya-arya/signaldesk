"""Scientific/data guardrails; fixtures are not model performance or training data."""
import io
import json
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError
from server import active_research as active
from server.gemini import Gemini, InferenceError, provider_schema
from tools.complete_intelligence_cycles import observe,rate_sensitivity_scenario
from tools import complete_intelligence_cycles as cycles


class ModelRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        loader=patch('server.gemini.load_environment',lambda *_a,**_k:None);loader.start();self.addCleanup(loader.stop)
        env=patch.dict('os.environ',{'GEMINI_API_KEY':'private-fixture-key'},clear=True);env.start();self.addCleanup(env.stop)
        self.schema={'type':'object','properties':{'value':{'const':'undetermined'}},'required':['value']}

    def client(self,**kwargs):
        kwargs.setdefault('models',{'economic_reasoning':'gemini-3.6-flash'})
        return Gemini(log_dir=self.tmp.name,minimum_interval=0,backoff_seconds=0,**kwargs)

    def test_const_translated_without_relaxing_single_allowed_value(self):
        schema=provider_schema(self.schema)
        self.assertEqual(schema['properties']['value']['enum'],['undetermined'])
        self.assertEqual(self.schema['properties']['value']['const'],'undetermined')

    def test_transient_retry_is_bounded_and_each_attempt_logged(self):
        first=urllib.error.HTTPError('https://generativelanguage.googleapis.com',503,'busy',{},io.BytesIO(b'{"error":{"status":"UNAVAILABLE"}}'))
        second=io.BytesIO(json.dumps({'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':'{"value":"undetermined"}'}]}}]}).encode());second.status=200
        client=self.client(max_calls=2,max_retries=1)
        with patch.object(client.opener,'open',side_effect=[first,second]) as opened:
            result=client.generate('economic_reasoning','Fixture source only',{},self.schema)
        self.assertEqual(opened.call_count,2)
        self.assertEqual(len(client.attempts),2)
        self.assertEqual(client.calls,2)
        self.assertEqual(result['automatic_retries'],1)
        self.assertEqual(result['model'],'gemini-3.6-flash')

    def test_retry_cannot_exceed_total_budget(self):
        failure=urllib.error.HTTPError('https://generativelanguage.googleapis.com',503,'busy',{},io.BytesIO(b'busy'))
        client=self.client(max_calls=1,max_retries=2)
        with patch.object(client.opener,'open',side_effect=failure) as opened:
            with self.assertRaises(InferenceError):client.generate('economic_reasoning','Fixture',{},self.schema)
        self.assertEqual(opened.call_count,1)

    def test_quota_cooldown_survives_new_client_without_retry_or_fallback(self):
        body={'error':{'message':'Free tier requests limit: 20','details':[{'retryDelay':'300s'}]}}
        failure=urllib.error.HTTPError('https://generativelanguage.googleapis.com',429,'quota',{},io.BytesIO(json.dumps(body).encode()))
        client=self.client(max_calls=2)
        with patch.object(client.opener,'open',side_effect=failure) as opened:
            with self.assertRaises(InferenceError):client.generate('economic_reasoning','Fixture',{},self.schema)
            self.assertEqual(opened.call_count,1)
        other=self.client(max_calls=2)
        with patch.object(other.opener,'open') as opened:
            with self.assertRaises(InferenceError):other.generate('economic_reasoning','Fixture',{},self.schema)
            opened.assert_not_called()

    def test_unapproved_model_rejected(self):
        with self.assertRaises(ValueError):self.client(models={'economic_reasoning':'unapproved-paid-model'})

    def test_source_selection_company_id_cannot_be_a_path(self):
        with self.assertRaises(ValidationError):
            active.Candidate(company_id='../secret',company_name='Fixture',source_url='https://example.org',
                search_result_id='r0',reason_to_investigate='Fixture')


class SourceTimingTests(unittest.TestCase):
    def test_publication_day_must_match_original_quote(self):
        self.assertTrue(active.date_matches_quote('2024-07-31','As filed on July 31, 2024'))
        self.assertTrue(active.date_matches_quote('2025-05-15','15th May, 2025'))
        self.assertFalse(active.date_matches_quote('2024-11-04','5 November 2024'))

    def test_archive_timestamp_requires_same_authoritative_source_and_signature(self):
        url='https://nsearchives.nseindia.com/corporate/FIXTURE_15052025213646_disclosure.pdf'
        result=active.exchange_archive_bound(url,'Date: 2025.05.15 21:34:19')
        self.assertEqual(result['known_by'],'2025-05-15T23:59:59+05:30')
        self.assertFalse(result['independently_verified'])
        self.assertEqual(result['evidence_tier'],'C')
        self.assertIsNone(active.exchange_archive_bound(url,'Undated disclosure'))
        self.assertIsNone(active.exchange_archive_bound(url.replace('nsearchives.nseindia.com','example.org'),'Date: 2025.05.15 21:34:19'))
        with self.assertRaises(ValueError):active.exchange_archive_bound(url,'Date: 2025.05.16 21:34:19')


class OutcomeTests(unittest.TestCase):
    def series(self):
        series={}
        for symbol,base in [('FIXTURE-EQ',100),('Nifty 50',200)]:
            series[symbol]={}
            for day in ['2024-01-05','2024-01-08','2024-01-09','2024-01-10','2024-01-11','2024-01-12']:
                close=110 if symbol=='FIXTURE-EQ' else 204
                series[symbol][day]=[{'bar':{'timestamp':day+'T00:00:00+05:30','open':base,'high':max(base,close),
                    'low':base,'close':close,'volume':1000},'source_id':'fixture','source_sha256':'fixture-sha','batch':'fixture-batch'}]
        return series

    def test_next_session_entry_and_aligned_arithmetic(self):
        r=observe(self.series(),'FIXTURE-EQ','2024-01-05T18:30:00+05:30',holding_sessions=2)
        self.assertEqual(r['entry_day'],'2024-01-08')
        self.assertEqual(r['exit_day'],'2024-01-09')
        self.assertAlmostEqual(r['excess_return_pp'],8)
        self.assertAlmostEqual(r['assumed_long_return_after_50bps_cost_pct'],9.5)
        self.assertFalse(r['independently_verified'])

    def test_intraday_event_cannot_use_earlier_same_day_open(self):
        r=observe(self.series(),'FIXTURE-EQ','2024-01-08T10:30:00+05:30',holding_sessions=2)
        self.assertEqual(r['entry_day'],'2024-01-09')

    def test_conflicting_prices_excluded_not_silently_selected(self):
        s=self.series();other=json.loads(json.dumps(s['FIXTURE-EQ']['2024-01-08'][0]));other['bar']['close']=999
        s['FIXTURE-EQ']['2024-01-08'].append(other)
        r=observe(s,'FIXTURE-EQ','2024-01-05T18:30:00+05:30',2)
        self.assertEqual(r['status'],'unavailable')
        self.assertIn('Conflicting',r['reason'])

    def test_missing_bars_or_volume_are_not_completed_labels(self):
        s=self.series();del s['FIXTURE-EQ']['2024-01-09']
        self.assertEqual(observe(s,'FIXTURE-EQ','2024-01-05T18:30:00+05:30',2)['status'],'unavailable')
        s=self.series();s['FIXTURE-EQ']['2024-01-09'][0]['bar']['volume']=0
        self.assertEqual(observe(s,'FIXTURE-EQ','2024-01-05T18:30:00+05:30',2)['status'],'unavailable')

    def test_rate_scenario_is_not_a_net_earnings_estimate(self):
        r=rate_sensitivity_scenario(.49,-50)
        self.assertAlmostEqual(r['annualized_gross_yield_change_on_loan_book_bps'],-24.5)
        self.assertIsNone(r['net_earnings_impact'])
        self.assertTrue(r['scenario_not_verified_earnings_impact'])


class MemoryTests(unittest.TestCase):
    def test_unrelated_matches_excluded_and_cached_assessment_cannot_follow_changed_interpretation(self):
        with tempfile.TemporaryDirectory() as tmp:
            file=Path(tmp)/'assessments.json'
            analysis={'event_source':{'source_id':'subject'},'development':{'title':'repo decision'}}
            candidates=[{'event_id':'prior','development':{'title':'earlier repo decision'}}]
            review={'call_id':'fixture-model-call','inputs':[{'subject_source_id':'subject','prior_event_id':'prior',
                'subject_development':analysis['development'],'prior_development':candidates[0]['development']}],
                'output':{'comparisons':[{'subject_source_id':'subject','prior_event_id':'prior','relation':'unrelated','explanation':'fixture'}]}}
            file.write_text(json.dumps(review))
            with patch.object(cycles,'COMPARABILITY',file):
                self.assertEqual(cycles.vetted_memory(candidates,analysis),[])
                review['output']['comparisons'][0]['relation']='same_mechanism';file.write_text(json.dumps(review))
                accepted=cycles.vetted_memory(candidates,analysis)
                self.assertEqual(len(accepted),1)
                self.assertFalse(accepted[0]['statistical_independence_established'])
                analysis['development']={'title':'trade restriction'}
                self.assertEqual(cycles.vetted_memory(candidates,analysis),[])


if __name__=='__main__':unittest.main()
