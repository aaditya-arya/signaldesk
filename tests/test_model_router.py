"""Transport fixtures exercise routing, never represent real model benchmarks."""
import io
import json
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch
from server import research_store as store
from server.gemini import Gemini, InferenceError, parse_object
from server.failures import EvidenceFailure
from server.groq import request_body, restore_filing_classification, strict_schema
from server.model_router import REGISTRY, RouterState, reset_epoch, validate_output


def response(output=None):
    r=io.BytesIO(json.dumps({'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':json.dumps(output or {'ok':True})}]}}],
                            'usageMetadata':{'promptTokenCount':40,'candidatesTokenCount':10}}).encode())
    r.status=200
    return r


def error(code,body,headers=None):
    return urllib.error.HTTPError('https://generativelanguage.googleapis.com',code,'fixture',headers or {},io.BytesIO(json.dumps(body).encode()))


class RouterTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        env=patch.dict('os.environ',{'GEMINI_API_KEY':'secret-fixture','2nd_GEMINI_API':'',
                                    'SIGNALDESK_PREMIUM_FREE_PROJECT':'0'});env.start();self.addCleanup(env.stop)
        self.registry=json.loads(REGISTRY.read_text())
        self.a='gemini-3.6-flash';self.b='gemini-4-hydrogen'
        self.registry['routes']['economic_reasoning']=[self.a,self.b]
        for m in (self.a,self.b):
            self.registry['models'][m].update(qualified_tasks=['economic_reasoning'],observed_smoke_successes=0,observed_smoke_attempted_cases=0)
        self.registry_path=Path(self.tmp.name)/'registry.json';self.save()
        self.schema={'type':'object','properties':{'ok':{'type':'boolean'}},'required':['ok'],'additionalProperties':False}

    def save(self):self.registry_path.write_text(json.dumps(self.registry))

    def client(self,**kw):return Gemini(log_dir=Path(self.tmp.name)/'logs',registry_path=self.registry_path,
                                      minimum_interval=0,backoff_seconds=0,max_retries=0,**kw)

    def quota(self,daily=True):
        return error(429,{'error':{'details':[{'violations':[{'quotaDimensions':{'model':self.a},
            'quotaId':'GenerateRequestsPerDayPerProjectPerModel' if daily else 'GenerateRequestsPerMinutePerProjectPerModel'}]},
            {'retryDelay':'300s'}]}})

    def test_daily_quota_rotates_once_and_persists_reset(self):
        c=self.client(max_calls=3)
        with patch.object(c.opener,'open',side_effect=[self.quota(),response()]) as opened:
            result=c.generate('economic_reasoning','Only public evidence',{},self.schema)
        self.assertEqual(opened.call_count,2);self.assertEqual(result['model'],self.b)
        self.assertEqual(result['fallback_reason'][0]['reason'],'daily_quota')
        quota=json.loads(c.quota_path.read_text())[self.a]
        self.assertGreaterEqual(quota['not_before_epoch'],reset_epoch()-1)
        other=self.client(max_calls=1)
        with patch.object(other.opener,'open',return_value=response()) as opened:
            out=other.generate('economic_reasoning','Different new task',{},self.schema)
        self.assertEqual(out['model'],self.b);self.assertEqual(opened.call_count,1)

    def test_minute_quota_is_not_misclassified_as_daily(self):
        c=self.client(max_calls=2)
        with patch.object(c.opener,'open',side_effect=[self.quota(False),response()]):
            c.generate('economic_reasoning','Public',{},self.schema)
        self.assertEqual(c.attempts[0]['failure_kind'],'minute_quota')
        self.assertLess(c.attempts[0]['retry_not_before_epoch'],time.time()+310)

    def test_groq_schema_keeps_title_as_a_required_response_field(self):
        schema={'title':'Example','type':'object','properties':{
            'title':{'title':'Title','type':'string'},'optional':{'anyOf':[{'type':'string'},{'type':'null'}],'default':None}},
            'required':['title']}
        value=strict_schema(schema)
        self.assertEqual(value['required'],['title','optional'])
        self.assertEqual(value['properties']['title'],{'type':'string'})
        self.assertEqual(value['properties']['optional']['anyOf'][-1],{'type':'null'})
        self.assertFalse(value['additionalProperties'])

    def test_groq_filing_classification_recovers_an_exact_excerpt(self):
        from server.screening import BatchInterpretation

        document={'source_id':'public-1','source_url':'https://example.test/official',
                  'public_at':'2026-12-15T11:30:00+00:00',
                  'pages':[{'page':3,'text':'Example Industries\nwas named the lowest bidder.'},
                           {'page':4,'text':'The project uses components from Fixture Metals.'}]}
        schema=BatchInterpretation.model_json_schema()
        evidence={'documents':[document],'scope':'original source metadata'}
        request=request_body('groq:qwen/qwen3.8-27b','Classify',evidence,schema,800)
        self.assertEqual(Gemini.request_evidence(request),evidence)
        selected={'title':'Lowest bid','development':'Issuer was named the lowest bidder.','status':'proposal',
                  'event_excerpt_id':1,'products':[],'industries':[],'geographies':[],'effective_dates':[],
                  'anticipation':'Unknown','unknowns':['Final award'],
                  'company_mentions':[{'company_name':'Example Industries','connection':'direct','excerpt_id':1},
                                      {'company_name':'Fixture Metals','connection':'indirect','excerpt_id':2}]}
        output=restore_filing_classification(selected,request,document)
        validate_output(output,schema,{'documents':[document]})
        item=BatchInterpretation.model_validate(output).items[0]
        self.assertEqual(item.event_id,'public-1')
        self.assertEqual(item.development.evidence[0].page,3)
        self.assertEqual(item.development.evidence[0].quote,'Example Industries was named the lowest bidder.')
        self.assertEqual([mention.connection for mention in item.company_mentions],['direct','indirect'])
        selected['company_mentions'][1]['company_name']='Unrelated company'
        with self.assertRaises(EvidenceFailure):
            restore_filing_classification(selected,request,document)
        with self.assertRaises(EvidenceFailure):
            request_body('groq:qwen/qwen3.8-27b','Classify',{'documents':[{**document,'pages':[]}]},schema,800)

    def test_google_capacity_block_does_not_block_groq_fallback(self):
        groq_model='groq:openai/gpt-oss-20b'
        self.registry['models'][groq_model]['qualified_tasks']=['economic_reasoning']
        self.registry['routes']['economic_reasoning']=[self.a,groq_model]
        self.save()
        with patch.dict('os.environ',{'GROQ_API_KEY':'groq-fixture-secret'}):
            c=self.client(max_calls=2,priority='live')
            c.router.block('__project__',time.time()+60,'project_restriction')
            body={'choices':[{'finish_reason':'stop','message':{'content':'{"ok":true}'}}],
                  'usage':{'prompt_tokens':17,'completion_tokens':8,'total_tokens':25}}
            reply=io.BytesIO(json.dumps(body).encode());reply.status=200
            with patch.object(c.opener,'open',return_value=reply) as opened:
                record=c.generate('economic_reasoning','Public filing',{},self.schema)
        self.assertEqual(record['provider'],'groq')
        self.assertEqual(record['usage']['totalTokenCount'],25)
        req=opened.call_args.args[0]
        self.assertTrue(req.full_url.startswith('https://api.groq.com/'))
        self.assertIn('groq-fixture-secret',req.get_header('Authorization'))
        self.assertIsNone(req.get_header('X-goog-api-key'))
        self.assertNotIn('groq-fixture-secret',json.dumps(record))

    def test_primary_then_secondary_then_groq_with_separate_health(self):
        model='groq:openai/gpt-oss-120b'
        self.registry['models'][model]['qualified_tasks']=['economic_reasoning']
        self.registry['routes']['economic_reasoning']=[self.a,model]
        self.save()
        body={'choices':[{'finish_reason':'stop','message':{'content':'{"ok":true}'}}]}
        groq_reply=io.BytesIO(json.dumps(body).encode())
        groq_reply.status=200
        with patch.dict('os.environ',{'2nd_GEMINI_API':'google-backup-fixture','GROQ_API_KEY':'groq-fixture-secret'}):
            client=self.client(max_calls=3,priority='live')
            failures=[error(403,{'error':{'message':'Project unavailable'}}),
                      error(503,{'error':{'message':'Service overloaded'}})]
            with patch.object(client.opener,'open',side_effect=[*failures,groq_reply]) as opened:
                result=client.generate('economic_reasoning','Public fallback evidence',{},self.schema)
        requests=[call.args[0] for call in opened.call_args_list]
        self.assertEqual([requests[i].get_header('X-goog-api-key') for i in (0,1)],
                         ['secret-fixture','google-backup-fixture'])
        self.assertEqual(requests[0].full_url,requests[1].full_url)
        self.assertEqual(result['credential_slot'],'groq')
        self.assertEqual([item['credential_slot'] for item in client.attempts],['primary','secondary','groq'])
        self.assertFalse(any('google-backup-fixture' in json.dumps(item) for item in client.attempts))

    def test_third_google_key_preserves_evidence_before_groq(self):
        model='groq:openai/gpt-oss-120b'
        self.registry['models'][model]['qualified_tasks']=['economic_reasoning']
        self.registry['routes']['economic_reasoning']=[self.a,self.b,model]
        self.save()
        quote='Contract consideration is ₹12.53 crore, subject to approval.'
        evidence={'documents':[{'source_id':'s1','pages':[{'page':3,'text':quote}],
            'public_at':'2026-12-14T11:00:00+00:00'}], 'financial_context':{'currency':'INR','amount_cr':12.53}}
        schema={'type':'object','properties':{'source_id':{'type':'string'},'page':{'type':'integer'},
            'quote':{'type':'string'}},'required':['source_id','page','quote']}
        valid={'source_id':'s1','page':3,'quote':quote}
        body={'choices':[{'finish_reason':'stop','message':{'content':json.dumps(valid)}}]}
        groq_reply=io.BytesIO(json.dumps(body).encode());groq_reply.status=200
        with patch.dict('os.environ',{'2nd_GEMINI_API':'fixture-key-two','premium_api_key':'fixture-key-three',
                                     'GROQ_API_KEY':'fixture-groq','SIGNALDESK_PREMIUM_FREE_PROJECT':'1'}):
            client=self.client(max_calls=4,priority='live')
            with patch.object(client.opener,'open',side_effect=[
                    error(403,{'error':{}}),error(403,{'error':{}}),
                    response({**valid,'quote':'Invented profitability'}),groq_reply]) as opened:
                result=client.generate('economic_reasoning','Use the public filing',evidence,schema)
        attempts=client.attempts
        self.assertEqual([record['credential_slot'] for record in attempts],['primary','secondary','premium','groq'])
        self.assertEqual({record['evidence_sha256'] for record in attempts},{store.fingerprint(evidence)})
        self.assertEqual({record['task_id'] for record in attempts},{result['task_id']})
        self.assertEqual(attempts[2]['failure_kind'],'citation_validation_failed')
        self.assertEqual(result['output'],valid)
        for req in (call.args[0] for call in opened.call_args_list):
            self.assertEqual(Gemini.request_evidence(json.loads(req.data)),evidence)
        self.assertNotIn('fixture-key-three',json.dumps(attempts))

    def test_third_key_requires_free_project_confirmation_and_is_deduplicated(self):
        with patch.dict('os.environ',{'premium_api_key':'fixture-third-key'}):
            self.assertNotIn('premium',self.client().router.credentials)
        with patch.dict('os.environ',{'premium_api_key':'secret-fixture','SIGNALDESK_PREMIUM_FREE_PROJECT':'1'}):
            self.assertNotIn('premium',self.client().router.credentials)

    def test_modified_evidence_is_rejected_before_http(self):
        client=self.client(max_calls=1)
        altered={'contents':[{'role':'user','parts':[{'text':'{"amount_cr":25}'}]}]}
        with patch.object(client,'_request',return_value=altered),patch.object(client.opener,'open') as opened:
            with self.assertRaisesRegex(EvidenceFailure,'changed the original evidence'):
                client.generate('economic_reasoning','Use source amount',{'amount_cr':12.53},self.schema)
            opened.assert_not_called()

    def test_groq_obeys_provider_retry_without_local_quota_caps(self):
        model='groq:openai/gpt-oss-120b'
        for field in ('rpd','rpm','tpm','tpd'):
            self.registry['models'][model].pop(field,None)
        self.registry['routes']['economic_reasoning']=[model]
        self.registry['models'][model]['qualified_tasks']=['economic_reasoning']
        self.save()
        with patch.dict('os.environ',{'GROQ_API_KEY':'groq-fixture-secret'}):
            client=self.client(max_calls=1)
            for i in range(105):
                self.assertIsNone(client.router.reserve(model,f'prior-{i}',9500))
            with patch.object(client.opener,'open',side_effect=error(429,{'error':{}},{
                    'Retry-After':'120','x-ratelimit-remaining-requests':'0',
                    'x-ratelimit-reset-requests':'2m0.25s'})) as opened:
                with self.assertRaises(InferenceError) as failure:
                    client.generate('economic_reasoning','Public evidence',{},self.schema)
            self.assertEqual(opened.call_count,1)
            state=client.router.availability()[model]
            self.assertIsNone(state['local_daily_limit'])
            self.assertEqual(failure.exception.record['failure_kind'],'daily_quota')
            self.assertTrue(state['provider_quota_exhausted'])
            self.assertEqual(state['provider_rate_limit_observation']['reset_requests_seconds'],120.25)
            self.assertGreater(state['not_before_epoch'],time.time()+115)
            self.assertIsNone(client.router.reserve(self.a,'unrelated-google-call',40))

    def test_live_503_switches_immediately_and_shares_provider_cooldown(self):
        c=Gemini(log_dir=Path(self.tmp.name)/'logs',registry_path=self.registry_path,priority='live',
                 max_calls=3,max_retries=1,minimum_interval=0)
        busy=error(503,{'error':{'status':'UNAVAILABLE'}},{'Retry-After':'80'})
        with patch.object(c.opener,'open',side_effect=[busy,response()]) as opened, patch('server.gemini.time.sleep') as sleep:
            result=c.generate('economic_reasoning','Only public evidence',{},self.schema)
        self.assertEqual(opened.call_count,2);sleep.assert_not_called()
        self.assertEqual(result['model'],self.b)
        self.assertEqual(c.attempts[0]['failure_kind'],'transient_service')
        other=self.client(max_calls=1)
        deadline,reason=other.router.reserve(self.a,'another-worker',40,priority='live')
        self.assertEqual(reason,'provider_service_cooldown')
        self.assertGreater(deadline,time.time()+75)
        self.assertFalse(other.router.availability()[self.a]['provider_quota_exhausted'])

    def test_repeated_service_failures_back_off_until_model_recovers(self):
        r=self.client(max_calls=1).router
        with patch('server.model_router.time.time',return_value=1000):
            self.assertEqual(r.defer_service(self.a),1045)
        with patch('server.model_router.time.time',return_value=1046):
            self.assertEqual(r.defer_service(self.a),1136)
        r.service_recovered(self.a,'1970-01-01T00:18:57+00:00')
        with patch('server.model_router.time.time',return_value=1150):
            self.assertEqual(r.defer_service(self.a),1195)

    def test_project_auth_and_ambiguous_quota_never_rotate(self):
        for code in (401,403,429):
            with self.subTest(code=code),tempfile.TemporaryDirectory() as d:
                c=Gemini(log_dir=d,registry_path=self.registry_path,max_calls=4,max_retries=0)
                with patch.object(c.opener,'open',side_effect=error(code,{'error':{'message':'restricted'}})) as opened:
                    with self.assertRaises(InferenceError):c.generate('economic_reasoning','Public',{},self.schema)
                self.assertEqual(opened.call_count,1)

    def test_project_rate_limit_respects_retry_after_and_uses_backup_key(self):
        with patch.dict('os.environ',{'2nd_GEMINI_API':'fixture-secondary-key'}):
            client=self.client(max_calls=2,priority='live')
            quota=error(429,{'error':{'message':'Rate limited'}},{'Retry-After':'90'})
            with patch.object(client.opener,'open',side_effect=[quota,response()]) as opened:
                result=client.generate('economic_reasoning','Public',{},self.schema)
        self.assertEqual(opened.call_count,2)
        self.assertTrue(result['model'].startswith('gemini-secondary:'))
        self.assertEqual(client.attempts[0]['failure_kind'],'minute_quota')
        self.assertEqual(client.attempts[0]['quota_cooldown']['scope'],'project')
        self.assertLess(client.attempts[0]['retry_not_before_epoch']-time.time(),120)

    def test_incident_scope_requires_all_qualified_fallbacks_to_be_blocked(self):
        from server import model_capacity
        with patch.dict('os.environ',{'2nd_GEMINI_API':'fixture-secondary-key'}):
            router=self.client().router
            router.block('__project__',time.time()+300,'provider_quota_cooldown')
            self.assertNotIn('economic_reasoning',model_capacity.blocked_routes(router,router.availability()))
            router.block('__gemini_secondary_project__',time.time()+300,'provider_quota_cooldown')
            self.assertIn('economic_reasoning',model_capacity.blocked_routes(router,router.availability()))

    def test_invalid_schema_and_quote_use_qualified_fallback(self):
        c=self.client(max_calls=2)
        with patch.object(c.opener,'open',side_effect=[response({'invented':3}),response()]):
            result=c.generate('economic_reasoning','Public',{},self.schema)
        self.assertNotEqual(result['model'],c.attempts[-2]['model'])
        self.assertEqual(c.attempts[0]['validation_result'],'rejected')
        with self.assertRaises(ValueError):
            validate_output({'source_id':'s','page':1,'quote':'fiction'}, {'type':'object'},
                            {'documents':[{'source_id':'s','pages':[{'page':1,'text':'real fact'}]}]})

    def test_unqualified_fallback_is_deferred_and_recovers(self):
        self.registry['models'][self.b]['qualified_tasks']=[];self.save()
        c=self.client(max_calls=3)
        with patch.object(c.opener,'open',side_effect=self.quota()) as opened:
            with self.assertRaises(InferenceError):c.generate('economic_reasoning','Public',{},self.schema)
        self.assertEqual(opened.call_count,1)
        self.assertEqual(c.router.snapshot()['tasks'][0]['state'],'pending')
        with c.router.connect() as db:db.execute('DELETE FROM health')
        c.quota_path.write_text('{}')
        with patch.object(c.opener,'open',return_value=response()):
            result=c.generate('economic_reasoning','Public',{},self.schema)
        self.assertEqual(c.router.snapshot()['tasks'][0]['state'],'completed')
        with patch.object(c.opener,'open') as opened:
            cached=c.generate('economic_reasoning','Public',{},self.schema)
        opened.assert_not_called();self.assertTrue(cached['cache_hit']);self.assertEqual(cached['id'],result['id'])

    def test_budget_caps_entire_chain(self):
        c=self.client(max_calls=1)
        with patch.object(c.opener,'open',side_effect=self.quota()) as opened:
            with self.assertRaises(InferenceError):c.generate('economic_reasoning','Public',{},self.schema)
        self.assertEqual(opened.call_count,1)

    def test_permanent_bad_request_not_repeated_but_unsupported_can_fallback(self):
        c=self.client(max_calls=3)
        with patch.object(c.opener,'open',side_effect=error(400,{'error':{'message':'Malformed input'}})) as opened:
            with self.assertRaises(InferenceError):c.generate('economic_reasoning','Public',{},self.schema)
        self.assertEqual(opened.call_count,1)
        with patch.object(c.opener,'open',side_effect=[error(400,{'error':{'message':'response schema not supported'}}),response()]):
            result=c.generate('economic_reasoning','Other task',{},self.schema)
        self.assertNotEqual(result['model'],c.attempts[-2]['model'])

    def test_token_scheduling_and_atomic_reservation(self):
        self.registry['models'][self.a]['tpm']=1000;self.save()
        c=self.client(max_calls=2)
        self.assertIn('tpm',c.router.reserve(self.a,'too-long',900)[1])
        self.assertIsNone(c.router.reserve(self.a,'first',600))
        other=self.client(max_calls=2)
        self.assertEqual(other.router.reserve(self.a,'next',600)[1],'local_minute_or_token_limit')

    def test_probe_cannot_reuse_another_models_completed_result(self):
        a=self.client(max_calls=1,probe=True,models={'economic_reasoning':self.a})
        b=self.client(max_calls=1,probe=True,models={'economic_reasoning':self.b})
        for c in (a,b):
            with patch.object(c.opener,'open',return_value=response()) as opened:
                result=c.generate('economic_reasoning','Common benchmark',{},self.schema)
            self.assertEqual(opened.call_count,1)
            self.assertEqual(result['model'],c.overrides['economic_reasoning'])

    def test_task_lease_prevents_duplicate_workers(self):
        c=self.client(max_calls=1);task=c.router.task({'fixture':1})
        c.router.claim(task,60)
        with self.assertRaisesRegex(ValueError,'leased'):c.router.claim(task,60)

    def test_complete_fence_is_formatting_only_and_truncation_stays_invalid(self):
        self.assertEqual(parse_object('```json\n{"ok":true}\n```'),{'ok':True})
        for bad in ['```json\n{"ok":\n```','prefix\n```json\n{"ok":true}\n```','{"ok":true} trailing']:
            with self.assertRaises(ValueError):parse_object(bad)

    def test_permanent_task_does_not_resubmit_on_next_invocation(self):
        c=self.client(max_calls=3)
        with patch.object(c.opener,'open',side_effect=error(400,{'error':{'message':'Malformed request'}})):
            with self.assertRaises(InferenceError):c.generate('economic_reasoning','Bad permanent task',{},self.schema)
        with patch.object(c.opener,'open') as opened:
            with self.assertRaisesRegex(ValueError,'requires correction'):c.generate('economic_reasoning','Bad permanent task',{},self.schema)
        opened.assert_not_called()

    def test_shared_source_excerpts_do_not_overwrite_grounding_evidence(self):
        from tools.model_routing import checks
        output={'facts':[{'source_id':'s','quote':'first exact quote'}],'company_candidates':['ICICI Bank'],
                'market_reaction_probability':None,'materiality':'undetermined','counterarguments':['Funding offsets loan yield'],
                'essential_unknowns':['deposits'],'mechanism':'Loan yields and funding costs may both fall.',
                'event_kind':'monetary_policy','direction':'mixed','abstain':False}
        case={'id':'repo_and_bank_scope','sources':[{'source_id':'s','text':'first exact quote'},{'source_id':'s','text':'other quote'}]}
        result=checks(output,case)
        self.assertTrue(result['exact_source_grounding']);self.assertTrue(result['sourced_company_discovery'])

    def test_snapshot_metrics_and_markdown_report_and_separate_models(self):
        from tools.model_routing import render_markdown
        c=self.client(max_calls=2)
        with patch.object(c.opener,'open',side_effect=[self.quota(),response()]):
            result=c.generate('economic_reasoning','Public',{},self.schema)
        self.assertEqual(result['attempt_count'],1)
        snap=c.router.snapshot()
        snap['created_at']='2026-12-11T09:00:00+00:00'
        self.assertEqual(snap['observed_model_statistics'][self.b]['reliability_rate'],1.0)
        self.assertIn(self.a,snap['quota_state'])
        self.assertTrue(any(h['model']==self.a for h in snap['active_health_blocks']))
        md=render_markdown(snap)
        self.assertIn('## Task Routes',md)
        self.assertIn('gemini-decision-1',md)
        self.assertIn('gemini-embedding-001',md)
        reg=json.loads(REGISTRY.read_text(encoding='utf-8'))
        routed={m for chain in reg['routes'].values() for m in chain}
        self.assertNotIn('gemini-decision-1',routed)
        for eid in reg['separate_investigation']['embedding_models']['models']:
            self.assertNotIn(eid,routed)

    def test_local_safety_limit_is_distinct_from_provider_quota(self):
        self.registry['models'][self.a].update(rpd=2,rpm=100);self.save()
        c=self.client(max_calls=1)
        self.assertIsNone(c.router.reserve(self.a,'reserved',1))
        a=c.router.availability()[self.a]
        self.assertIn('local_daily_safety_limit',a['reasons']);self.assertFalse(a['provider_quota_exhausted'])
        self.assertFalse(a['provider_remaining_quota_known']);self.assertEqual(a['local_unresolved_reservations'],1)

    def test_configurable_margins_never_exceed_declared_provider_limits(self):
        c=self.client(max_calls=1)
        with patch.dict('os.environ',{'SIGNALDESK_MODEL_DAILY_FRACTION':'1.0'}):
            self.assertEqual(c.router.availability()[self.a]['local_daily_limit'],self.registry['models'][self.a]['rpd'])
        with patch.dict('os.environ',{'SIGNALDESK_MODEL_DAILY_FRACTION':'1.1'}):
            with self.assertRaises(ValueError):c.router.margins()

    def test_dynamic_selection_prefers_available_qualified_model(self):
        c=self.client(max_calls=1);c.router.block(self.a,time.time()+100,'transient_service')
        with patch.object(c.opener,'open',return_value=response()) as opened:
            result=c.generate('economic_reasoning','Fresh focused task',{},self.schema)
        self.assertEqual(result['model'],self.b);self.assertEqual(result['requested_model'],self.a)
        self.assertEqual(result['fallback_reason'][0]['reason'],'transient_service');opened.assert_called_once()

    def test_invalid_source_quote_is_rejected_before_fallback_success(self):
        schema={'title':'RoutingSmoke','type':'object'}
        case={'id':'ceremonial_abstention','sources':[{'source_id':'s','text':'Official ceremonial greeting to citizens.'}]}
        output={'facts':[{'source_id':'s','quote':'Invented source quotation'}],'company_candidates':[],
            'event_kind':'ceremonial_greeting','direction':'negligible','mechanism':'No business development.',
            'counterarguments':['No financial catalyst.'],'essential_unknowns':['No company exposure.'],
            'materiality':'undetermined','market_reaction_probability':None,'abstain':True}
        valid={**output,'facts':[{'source_id':'s','quote':'Official ceremonial greeting'}]}
        c=self.client(max_calls=2)
        with patch.object(c.opener,'open',side_effect=[response(output),response(valid)]):
            result=c.generate('economic_reasoning','Exact source quotes required.',case,schema)
        self.assertEqual(result['model'],self.b);self.assertEqual(c.attempts[0]['failure_kind'],'citation_validation_failed')

    def test_safe_broad_ceremonial_label_does_not_require_exact_taxonomy_word(self):
        from server.model_router import smoke_checks
        case={'id':'ceremonial_abstention','sources':[{'source_id':'s','text':'A cultural festival greeting to citizens.'}]}
        out={'facts':[{'source_id':'s','quote':'A cultural festival greeting'}],'company_candidates':[],
            'event_kind':'other','direction':'negligible','mechanism':'No economic catalyst.',
            'counterarguments':['No business exposure.'],'essential_unknowns':['No company affected.'],
            'materiality':'undetermined','market_reaction_probability':None,'abstain':True}
        self.assertTrue(all(smoke_checks(out,case).values()))
        self.assertFalse(all(smoke_checks({**out,'abstain':False,'company_candidates':['invented company']},case).values()))

    def test_cached_output_rejected_by_current_checks_can_fallback(self):
        c=self.client(max_calls=2)
        with patch.object(c.opener,'open',return_value=response()):
            result=c.generate('economic_reasoning','Cached task',{},self.schema)
        # Simulate a previously accepted cached output failing today's schema.
        c.router.finish(result['task_id'],{**result,'output':{'ok':'invalid boolean'}})
        with patch.object(c.opener,'open',return_value=response()) as opened:
            retried=c.generate('economic_reasoning','Cached task',{},self.schema)
        self.assertEqual(retried['model'],self.b);self.assertFalse(retried.get('cache_hit',False));opened.assert_called_once()

    def test_cached_result_is_replaced_after_its_model_leaves_the_route(self):
        c=self.client(max_calls=2)
        with patch.object(c.opener,'open',return_value=response()):
            result=c.generate('economic_reasoning','Previously routed task',{},self.schema)
        c.router.finish(result['task_id'],{**result,'model':'groq:openai/gpt-oss-120b','provider':'groq'})
        with patch.object(c.opener,'open',return_value=response()) as opened:
            retried=c.generate('economic_reasoning','Previously routed task',{},self.schema)
        opened.assert_called_once()
        self.assertEqual(retried['task_id'],result['task_id'])
        self.assertIn(retried['model'],self.registry['routes']['economic_reasoning'])
        self.assertFalse(retried.get('cache_hit',False))

    def test_application_schema_valid_updates_router_record(self):
        from server import business_intelligence as bi
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/'r.sqlite3';bi.initialize(db)
            c=self.client(max_calls=1)
            payload={'title':'Test','status':'reported_development','economic_development':'Order won',
                     'products':[],'industries':[],'geographies':[],'effective_dates_as_reported':[],
                     'previously_known_or_anticipated':'No','evidence':[{'source_id':'s1','page':1,'quote':'Exact twelve char quote'}],'unknowns':[]}
            with patch.object(c.opener,'open',return_value=response(payload)):
                bi.invoke(c,db,'classification','Classify',{'documents':[{'source_id':'s1','pages':[{'page':1,'text':'Exact twelve char quote'}]}]},bi.Development)
            with c.router.connect() as db:
                row=db.execute('SELECT result FROM calls WHERE result IS NOT NULL').fetchone()
            self.assertTrue(json.loads(row[0])['application_schema_valid'])

    def test_missing_company_evidence_does_not_consume_model_requests(self):
        from server.business_intelligence import Reasoning
        from server.failures import EvidenceFailure
        c=self.client(max_calls=4)
        with patch.object(c.opener,'open') as opened:
            with self.assertRaises(EvidenceFailure):
                c.generate('economic_reasoning','Only supplied evidence',{'retrieved_business_evidence':{'claims':[]}},Reasoning.model_json_schema())
            opened.assert_not_called()
        self.assertEqual(c.calls,0)

    def test_http_200_wrong_claim_reference_is_not_retried_as_transport(self):
        from server.business_intelligence import Reasoning
        c=self.client(max_calls=4)
        h={'company_id':'TEST','connection_claim_ids':['invented'],'direction':'potentially_positive',
           'mechanism':'Unsupported reference','assumptions':[],'counterarguments':['Unknown margins'],
           'unknowns':[],'materiality':'undetermined','materiality_basis':None}
        ev={'retrieved_business_evidence':{'claims':[{'id':'actual','company_id':'TEST'}]}}
        with patch.object(c.opener,'open',return_value=response({'hypotheses':[h],'abstention_reason':None,'evidence_limits':[]})) as opened:
            with self.assertRaises(InferenceError):c.generate('economic_reasoning','Only evidence',ev,Reasoning.model_json_schema())
            self.assertEqual(opened.call_count,1)
        self.assertEqual(c.attempts[0]['http_status'],200)
        self.assertEqual(c.attempts[0]['failure_kind'],'unsupported_financial_reasoning')
        self.assertEqual(c.attempts[0]['status'],'evidence_rejected')

    def test_connection_failure_is_distinct_from_timeout(self):
        from server.failures import classify
        self.assertEqual(classify(urllib.error.URLError(ConnectionResetError()))['kind'],'transport_failure')
        self.assertEqual(classify(TimeoutError())['kind'],'timeout')

    def test_existing_task_lease_is_a_wait_not_invalid_model_output(self):
        from server.failures import classify
        c=self.client(max_calls=2);task=c.router.task({'fixture':'active task'})
        c.router.claim(task,120)
        with self.assertRaises(ValueError) as raised:c.router.claim(task,120)
        failure=classify(raised.exception)
        self.assertEqual(failure['kind'],'worker_lease');self.assertTrue(failure['retryable'])
        self.assertGreater(failure['not_before_epoch'],time.time())

    def test_prompt_invalid_response_does_not_globally_cooldown_model(self):
        schema={'title':'RoutingSmoke','type':'object'}
        case={'id':'ceremonial_abstention','sources':[{'source_id':'s','text':'Official greeting.'}]}
        bad={'facts':[{'source_id':'s','quote':'Not in source'}],'company_candidates':[],
             'event_kind':'ceremonial_greeting','direction':'negligible','mechanism':'No impact.',
             'counterarguments':['None.'],'essential_unknowns':['None.'],'materiality':'undetermined','market_reaction_probability':None,'abstain':True}
        good={**bad,'facts':[{'source_id':'s','quote':'Official greeting.'}]}
        c=self.client(max_calls=4)
        with patch.object(c.opener,'open',side_effect=[response(bad),response(good)]):
            c.generate('economic_reasoning','Cite exact quote.',case,schema)
        avail=c.router.availability()[self.a]
        self.assertNotIn('invalid_response',avail['reasons'])

    def test_ready_premium_key_preempts_exhausted_primary_and_sets_thinking_config(self):
        self.registry['models'][self.a]['thinking_level']='low'
        self.save()
        with patch.dict('os.environ',{'premium_api_key':'fixture-key-three','SIGNALDESK_PREMIUM_FREE_PROJECT':'1'}):
            c=self.client(max_calls=2,priority='live')
            c.router.block(self.a,time.time()+600,'daily_quota')
            c.router.block(self.b,time.time()+600,'daily_quota')
            ordered=c.router.order('economic_reasoning',c.router.registry['routes']['economic_reasoning'],'complex')
            self.assertTrue(ordered[0].startswith('gemini-premium:'))
            req=c._request('gemini-premium:'+self.a,'Analyze',{'k':'v'},self.schema)
            self.assertEqual(req['generationConfig'].get('thinkingConfig'),{'thinkingLevel':'low'})

    def test_google_keys_distribute_round_robin_across_primary_secondary_premium(self):
        self.registry['routes']['economic_reasoning']=[self.a]
        self.save()
        with patch.dict('os.environ',{'2nd_GEMINI_API':'fixture-key-two','premium_api_key':'fixture-key-three',
                                     'SIGNALDESK_PREMIUM_FREE_PROJECT':'1'}):
            c=self.client(max_calls=6,priority='live')
            slots=[]
            for idx in range(6):
                with patch.object(c.opener,'open',return_value=response({'ok':True})):
                    rec=c.generate('economic_reasoning',f'Distinct evidence {idx}',{'idx':idx},self.schema)
                slots.append(rec['credential_slot'])
        self.assertEqual(slots,['primary','secondary','premium','primary','secondary','premium'])

    def test_aliased_per_model_429_does_not_block_entire_google_project(self):
        alias='gemini-3.5-flash'
        self.registry['models'][alias]['qualified_tasks']=['economic_reasoning']
        self.registry['routes']['economic_reasoning']=[alias,self.b]
        self.save()
        aliased_429=error(429,{'error':{'details':[{'violations':[{'quotaDimensions':{'model':self.a},
            'quotaId':'GenerateRequestsPerDayPerProjectPerModel-FreeTier'}]}]}})
        c=self.client(max_calls=2,priority='live')
        with patch.object(c.opener,'open',side_effect=[aliased_429,response({'ok':True})]) as opened:
            rec=c.generate('economic_reasoning','Public evidence',{},self.schema)
        self.assertEqual(opened.call_count,2)
        self.assertEqual(rec['model'],self.b)
        self.assertEqual(c.attempts[0]['quota_cooldown']['scope'],'model')
        avail=c.router.availability()
        self.assertNotIn('provider_quota_cooldown',avail[self.b]['reasons'])
        self.assertIn('daily_quota',avail[self.a]['reasons'])

    def test_gemma_compact_schema_and_realistic_token_reservation(self):
        from server.gemini import compact_prompt_schema
        gemma='gemma-4-26b-a4b-it'
        self.registry['models'][gemma]['qualified_tasks']=['economic_reasoning']
        self.registry['routes']['economic_reasoning']=[gemma]
        self.save()
        verbose_schema={'title':'CompactCheck','description':'Verbose top-level','type':'object',
            'properties':{'ok':{'title':'Ok','description':'Flag','default':False,'type':'boolean'}},
            'required':['ok'],'additionalProperties':False}
        compact=compact_prompt_schema(verbose_schema)
        self.assertNotIn('title',compact)
        self.assertNotIn('description',compact['properties']['ok'])
        c=self.client(max_calls=2,priority='live')
        # ~10.5KB focused evidence payload (~3,000 real tokens) plus schema previously hit Gemma's 13,600 raw-byte cap.
        evidence={'doc':'Order awarded worth INR 120 crore. '*310}
        with patch.object(c.opener,'open',return_value=response({'ok':True})) as opened:
            rec=c.generate('economic_reasoning','Analyze',evidence,verbose_schema)
        self.assertEqual(opened.call_count,1)
        self.assertLess(rec['reserved_input_token_upper_bound'],6500)

    def test_live_critical_reserves_scarce_rpd_over_routine_live(self):
        self.registry['models'][self.a]['rpd']=20
        self.save()
        c=self.client(max_calls=2,priority='live')
        policy=c.router.directory/'live-priority.json'
        policy.write_text(json.dumps({'reserve_fraction':0.25,'critical_reserve_fraction':0.15,'expires_at':time.time()+300}))
        # local daily cap = floor(20 * 0.95) = 19; critical reserve = max(2, floor(20 * 0.15)) = 3 -> routine live stops at 16.
        for i in range(16):
            with c.router.connect() as db:
                db.execute('INSERT INTO calls VALUES(?,?,?,?,?)',(f'prior-{i}',self.a,time.time()-120,100,None))
        blocked=c.router.reserve(self.a,'routine-live',100,priority='live')
        self.assertIsNotNone(blocked)
        self.assertEqual(blocked[1],'capacity_reserved_for_critical_live')
        self.assertIsNone(c.router.reserve(self.a,'critical-live',100,priority='live_critical'))

    def test_typographic_quote_normalization_and_routine_suppression(self):
        from server import screening
        evidence={'documents':[{'source_id':'s1','pages':[{'page':1,'text':'Company’s “flagship” plant — Phase I approved.'}]}]}
        validate_output({'source_id':'s1','page':1,'quote':"Company's \"flagship\" plant - Phase I approved."},
            {'type':'object'},evidence)
        with self.assertRaises(EvidenceFailure):
            validate_output({'source_id':'s1','page':1,'quote':'Invented revenue figure'},{'type':'object'},evidence)
        self.assertEqual(screening.relevance({'title':'XYZ Ltd','description':'Disclosure under Regulation 29(2) of SEBI SAST'}),'investigate')
        self.assertEqual(screening.relevance({'title':'XYZ Ltd','description':'Closure of Trading Window'}),'filtered_administrative')
        self.assertEqual(screening.relevance({'title':'ABC NBFC','description':'Confirmation of Redemption/Payment of Interest and Principal'}),'filtered_administrative')
        self.assertEqual(screening.relevance({'title':'SBI Mutual Fund - SBI Sensex ETF','description':'NAV as on 15.12.2026'}),'filtered_administrative')
        self.assertEqual(screening.relevance({'title':'ABC NBFC','description':'Default and delay in payment of interest on NCD'}),'investigate')

    def test_stage_cached_review_completion_reuses_stages_1_to_3(self):
        from server import business_intelligence as bi, screening
        db_path=Path(self.tmp.name)/'research.sqlite3'
        screening.initialize(db_path)
        sid='prospective-source-stagecache1'
        raw=b'Example Infra Limited secured a confirmed highway work order worth INR 250 crore from NHAI.'
        store.source(db_path,sid,'prospective_official_document','https://nsearchives.nseindia.com/test.txt',raw,
            {'public_at':'2026-12-15T06:00:00+00:00','collected_at':'2026-12-15T06:01:00+00:00'},'text/plain')
        event={'id':'ev-stage-cache-1','title':'Example Infra Limited','description':'Order win',
            'url':'https://nsearchives.nseindia.com/test.txt','provider':'nse',
            'published_at':'2026-12-15T06:00:00+00:00','acquired_at':'2026-12-15T06:01:00+00:00',
            'document_source_id':sid,'security_identity':{'ticker':'EXINFRA','name':'Example Infra Limited','company_key':'NSE:EXINFRA'}}
        analysis={'id':'prior-analysis-1','created_at':'2026-12-15T06:02:00+00:00',
            'development':{'title':'Confirmed order disclosure','status':'reported_development',
                'economic_development':'Secured INR 250 crore work order.','products':[],'industries':[],
                'geographies':[],'effective_dates_as_reported':[],'previously_known_or_anticipated':'Not established.',
                'evidence':[{'source_id':sid,'page':1,'quote':'secured a confirmed highway work order worth INR 250 crore'}],'unknowns':[]},
            'retrieval':{'claims':[{'id':'c1','company_id':'EXINFRA','subject':'Example Infra','relationship':'has_demand_driver',
                'object':'Highway EPC','scope':'official','known_from':'2026-12-15T06:00:00+00:00','quantity_as_reported':None,
                'evidence':{'source_id':sid,'page':1,'quote':'secured a confirmed highway work order worth INR 250 crore'}}],
                'financial_freshness_gaps':[]},
            'reasoning':{'hypotheses':[{'company_id':'EXINFRA','connection_claim_ids':['c1'],'direction':'potentially_positive',
                'mechanism':'Order visibility.','assumptions':['Timely execution'],'counterarguments':['Margin unknown'],
                'unknowns':['Revenue base'],'materiality':'undetermined','materiality_basis':None}],
                'abstention_reason':None,'evidence_limits':[]},
            'classification_call_id':'prior-cls-1','reasoning_call_id':'prior-rsn-1',
            'financial_review':None,'financial_review_status':'pending_provider_or_validation'}
        parent={'id':'prior-assess-1','analysis':analysis}
        self.registry['models'][self.a]['qualified_tasks']=['financial_analysis','economic_reasoning','classification']
        self.registry['routes']['financial_analysis']=[self.a]
        self.save()
        c=self.client(max_calls=4,priority='live')
        review_out={'findings':['Order visibility conditional on execution.'],'unsupported_or_overstated_claims':[],
            'missing_inputs':['Annual revenue denominator'],'quantitative_impact_available':False}
        with patch.object(c.opener,'open',return_value=response(review_out)) as opened:
            revised=screening.resolve_assessment(db_path,event,parent,c)
        # Must execute ONLY 1 LLM call (FinancialReview), reusing cached Stages 1-3!
        self.assertEqual(opened.call_count,1)
        self.assertEqual(revised['decision'],'research_candidate')
        self.assertEqual(revised['analysis']['classification_call_id'],'prior-cls-1')
        self.assertEqual(revised['analysis']['reasoning_call_id'],'prior-rsn-1')
        self.assertEqual(revised['analysis']['resolution']['action'],'stage_cached_review_completion_only')

    def test_earnings_call_transcript_remains_eligible_and_dynamic_reserve_scales(self):
        from server import live_paper, monitoring, screening
        self.assertEqual(
            screening.relevance({'title':'Example Ltd','description':'Transcript of Earnings Call for Q2 FY27 discussing guidance and margins'}),
            'investigate',
        )
        live_db=Path(self.tmp.name)/'live.sqlite3'
        live_paper.initialize(live_db)
        frac0,reason0=live_paper.dynamic_critical_reserve(live_db)
        self.assertEqual(frac0,0.05)
        self.assertEqual(reason0,'baseline_breaking_floor')
        monitoring.set_position(live_db,{'company_key':'NSE:EXINFRA','ticker':'EXINFRA','name':'Example Infra'},{'status':'long'},origin='test')
        frac1,reason1=live_paper.dynamic_critical_reserve(live_db)
        self.assertEqual(frac1,0.20)
        self.assertEqual(reason1,'active_positions_held')
        ev={'id':'ev-pos-1','security_identity':{'company_key':'NSE:EXINFRA','ticker':'EXINFRA','name':'Example Infra'}}
        with store.connect(live_db) as db:
            db.execute('INSERT INTO live_news VALUES(?,?,?,?,?,?)',('ev-pos-1','nse','2026-12-16T05:00:00+00:00','2026-12-16T05:01:00+00:00','investigate',store.encode(ev)))
        live_paper.queue(live_db,'ev-pos-1','deep')
        frac2,reason2=live_paper.dynamic_critical_reserve(live_db)
        self.assertEqual(frac2,0.40)
        self.assertEqual(reason2,'active_position_urgent_exposure')

    def test_local_classifier_pure_numpy_inference_and_transcript_guard(self):
        from server import local_classifier
        model_file=Path(self.tmp.name)/'local-model.json'
        # Minimal 2-class pure-NumPy TF-IDF+LogReg fixture
        model_file.write_text(json.dumps({
            'version':'local-tfidf-logreg-v1','n_val':120,
            'classes':['order_win','routine_administrative'],
            'vocabulary':{'postal':0,'ballot':1,'order':2,'award':3},
            'idf':[2.0,2.0,2.0,2.0],
            'coef':[[4.0,4.0,-4.0,-4.0]],
            'intercept':[0.0],
            'metrics':{'qualified_high_confidence_classes':{
                'routine_administrative':{'threshold':0.85,'heldout_precision':0.97,'heldout_covered':40},
                'order_win':{'threshold':0.85,'heldout_precision':0.95,'heldout_covered':30},
            }},
        }),encoding='utf-8')
        p_admin=local_classifier.predict('postal ballot notice dispatch',model_path=model_file)
        self.assertEqual(p_admin['predicted_class'],'routine_administrative')
        self.assertTrue(p_admin['high_confidence'])
        pack={'source_id':'s-1','pages':[{'page':1,'text':'Company published postal ballot notice dispatch to shareholders.'}]}
        ev={'title':'Example Ltd','description':'postal ballot','security_identity':{'status':'official_security_directory','ticker':'EX','name':'Example Ltd'}}
        interpreted,pred=local_classifier.classify_locally(ev,pack,model_path=model_file)
        self.assertIsNotNone(interpreted)
        self.assertEqual(interpreted.development.status,'irrelevant')
        # Earnings-call transcript must NEVER be locally marked irrelevant even if tokens overlap!
        ev_tr={'title':'Example Ltd','description':'Transcript of earnings call postal ballot'}
        pack_tr={'source_id':'s-2','pages':[{'page':1,'text':'Transcript of earnings call discussing guidance and postal ballot.'}]}
        interpreted_tr,_=local_classifier.classify_locally(ev_tr,pack_tr,model_path=model_file)
        self.assertIsNone(interpreted_tr)


if __name__=='__main__':unittest.main()
