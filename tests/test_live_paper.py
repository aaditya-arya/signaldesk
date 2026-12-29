"""Local operational fixtures. Telegram and public requests are always mocked."""
import json
import tempfile
import time
import unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
from server import live_paper as live, research_store as store


class LivePaperTests(unittest.TestCase):
    def setUp(self):
        # Generic queue and delivery fixtures have no live scanner identities.
        # Explicitly exercise scanner mode in the commodity integration case below.
        mode=patch.object(live.volume_shockers,'enabled',return_value=False)
        mode.start();self.addCleanup(mode.stop)
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'live.sqlite3'
        scope=patch.object(live.operating_focus,'mode',return_value='equities_only')
        scope.start();self.addCleanup(scope.stop)
        with patch.object(live.operating_focus,'equities_enabled',return_value=True):
            self.service=live.LivePaper(path=self.path,research_path=Path(self.temp.name)/'research.sqlite3')

    def test_no_predictive_delivery_or_unknown_controls(self):
        for updates in ({'level3':True},{'real_trading':True},{'daily_alert_limit':-1},{'telegram':'yes'}):
            with self.assertRaises(ValueError):live.controls(self.path,updates)
        with self.assertRaises(ValueError):live.enqueue_alert(self.path,'e',3,'forbidden')

    def test_start_initializes_the_inventory_workers_database(self):
        commodity_path=Path(self.temp.name)/'commodity.sqlite3'
        with patch.object(live.operating_focus,'mode',return_value='commodities_only'), \
                patch.object(live.operating_focus,'commodities_enabled',return_value=True), \
                patch.object(live.commodity,'DB',commodity_path), patch.object(self.service,'start_worker'), \
                patch.object(self.service,'supervise_workers'):
            self.service.start()
        try:
            self.assertTrue(commodity_path.is_file())
            self.assertIn('commodity_crude',self.service.worker_specs)
        finally:
            self.service.stop()
            self.service.lock_handle.close()

    def test_notification_shows_only_original_publication_in_ist(self):
        event={'provider':'bse','publication_basis':'publisher_feed_assertion_not_independently_verified',
               'published_at':'2026-12-15T11:18:00+00:00','original_published_at':'2026-12-14T10:59:33+00:00',
               'acquired_at':'2026-12-15T11:01:47+00:00','document_acquired_at':'2026-12-15T11:02:21+00:00'}
        decision={'decision':'deliver','issuer':{'name':'Fixture','ticker':'FIXTURE'},'direction':'neutral',
                  'event_type':'order_win','what_happened':'Source facts','reason':'Fixture',
                  'why_it_matters':'','risks':[],'unknowns':[]}
        body=live.level1_text(event,None,decision)
        self.assertIn('📅 14 Dec · 4:29 PM IST',body)
        self.assertNotIn('15 Dec',body)
        self.assertNotIn('4:48 PM IST',body)
        self.assertNotIn('Sent ',body)
        event['publication_basis']='official_date_only_conservative_bound'
        self.assertNotIn('📅',live.level1_text(event,None,decision))

    def test_rate_limit_notice_waits_and_is_deduplicated_across_restart(self):
        start=time.time()
        with (
            patch.object(live,'RouterState') as router,
            patch('server.model_capacity.blocked_routes',return_value={'financial_analysis':{'fixture':{}}}),
            patch('server.model_capacity.incident_text',return_value='Consolidated fixture') as text,
            patch.dict('os.environ',{'SIGNALDESK_DELIVERY_HOLD':'0'}),
        ):
            for step in range(0,300,30):
                with patch('server.live_paper.time.time',return_value=start+step):
                    self.service.check_model_capacity()
            text.assert_not_called()
            recreated=live.LivePaper(path=self.path,research_path=self.service.research_path)
            for step in (300,330,360):
                with patch('server.live_paper.time.time',return_value=start+step):
                    recreated.check_model_capacity()
            text.assert_called_once()
            router.return_value.availability.assert_called()
        with store.connect(self.path,readonly=True) as db:
            rows=db.execute('SELECT level,state,payload FROM live_alerts').fetchall()
        self.assertEqual(len(rows),1)
        self.assertEqual((rows[0]['level'],rows[0]['state']),(0,'held_internal_market_trigger'))
        self.assertEqual(json.loads(rows[0]['payload'])['text'],'Consolidated fixture')
        with (
            patch.object(live,'RouterState'),
            patch('server.model_capacity.blocked_routes',return_value={}),
            patch('server.live_paper.telegram_send') as send,
        ):
            recreated.deliver()
            send.assert_not_called()

    def test_persistent_queue_deduplicates_and_claims_once(self):
        a=live.queue(self.path,'e','deep');self.assertEqual(a,live.queue(self.path,'e','deep'))
        first=live.claim(self.path,'deep');self.assertEqual(first['id'],a)
        self.assertIsNone(live.claim(self.path,'deep'))
        live.finish(self.path,first,'pending','quota',delay=100)
        self.assertIsNone(live.claim(self.path,'deep'))

    def test_successful_no_economic_development_abstention_is_not_requeued(self):
        event={'id':'administrative-abstention-fixture','provider':'nse','title':'Fixture greeting',
            'description':'Fixture only','url':'https://nsearchives.nseindia.in/fixture.txt',
            'published_at':store.stamp(),'acquired_at':store.stamp(),'feed_source_sha256':'fixture'}
        with store.connect(self.path) as db:
            db.execute('INSERT INTO live_news VALUES(?,?,?,?,?,?)',(event['id'],'nse',event['published_at'],event['acquired_at'],'investigate',store.encode(event)))
        live.queue(self.path,event['id'],'deep')
        (Path(self.temp.name)/'runtime').mkdir(exist_ok=True)
        result={'id':'fixture-session','started_at':store.stamp(),'completed_at':store.stamp(),'model_calls':0,'actual_model_attempts':[],
                'assessments':[{'decision':'abstain','decision_reason':'No evidenced economic development','analysis':None}]}
        with patch('server.live_paper.capacity',return_value={'fixture':{'qualified_tasks':['economic_reasoning'],'not_before_epoch':0}}), \
             patch('server.screening.run_session',return_value=result),patch('server.live_paper.ROOT',Path(self.temp.name)):
            self.service.deep()
        with store.connect(self.path,readonly=True) as db:
            row=db.execute("SELECT state,payload FROM live_jobs WHERE stage='deep'").fetchone()
        self.assertEqual(row['state'],'completed')
        self.assertFalse(json.loads(row['payload'])['automatic_retry'])

    def test_free_capacity_reserve_protects_live_work_from_bulk_requests(self):
        from server.model_router import RouterState,REGISTRY
        directory=Path(self.temp.name)/'router';registry=json.loads(REGISTRY.read_text())
        model='gemini-3.6-flash';registry['models'][model].update(rpd=4,rpm=100,tpm=1000000)
        config=Path(self.temp.name)/'registry.json';config.write_text(json.dumps(registry))
        router=RouterState(directory,config)
        (directory/'live-priority.json').write_text(json.dumps({'reserve_fraction':.25,'expires_at':time.time()+120}))
        self.assertIsNone(router.reserve(model,'one',1))
        self.assertIsNone(router.reserve(model,'two',1))
        self.assertEqual(router.reserve(model,'bulk',1)[1],'capacity_reserved_for_live_research')
        self.assertIsNone(router.reserve(model,'live',1,priority='live'))

    def test_fast_order_requires_no_generative_model_and_invents_no_denominator(self):
        event={'provider':'nse','title':'Test issuer','description':'Order secured','published_at':datetime.now(timezone.utc).isoformat(),'url':'https://nsearchives.nseindia.in/test.pdf'}
        pack={'source_id':'fixture','pages':[{'text':'The company has secured orders worth INR 1,200 crores for transmission projects.'}]}
        result=live.factual_news(event,pack,live.DEFAULTS)
        self.assertEqual(result['order_value_cr'],1200);self.assertIsNone(result['annual_revenue_cr'])
        self.assertIsNone(result['market_reaction_probability'])
        pack['pages'][0]['text']='The company has not received any orders worth INR 1,200 crores.'
        self.assertIsNone(live.factual_news(event,pack,live.DEFAULTS))

    def test_ambiguous_amount_is_not_a_verified_order_value(self):
        event={'provider':'nse','title':'Issuer','description':'Order secured','published_at':store.stamp(),'url':'https://nsearchives.nseindia.in/x.pdf'}
        result=live.factual_news(event,{'source_id':'s','pages':[{'text':'The company has secured orders of INR 500 crores and INR 700 crores.'}]},live.DEFAULTS)
        self.assertIsNone(result['order_value_cr'])

    def test_duplicate_document_urls_do_not_duplicate_delivery(self):
        first=live.enqueue_alert(self.path,'url-one',1,'fixture',dedupe_key='same-document-hash')
        second=live.enqueue_alert(self.path,'url-two',1,'fixture',dedupe_key='same-document-hash')
        self.assertEqual(first,second)

    def test_dedupe_delivery_even_after_service_recreation(self):
        live.enqueue_alert(self.path,'connectivity-fixture',0,'test fixture')
        live.enqueue_alert(self.path,'connectivity-fixture',0,'test fixture')
        with patch('server.live_paper.telegram_send',return_value={'status':'sent','message_id':1}) as send:
            self.service.deliver()
            recreated=live.LivePaper(path=self.path,research_path=self.service.research_path)
            recreated.deliver();send.assert_called_once()

    def test_commodity_overtakes_ordinary_pending_news(self):
        from server import news_importance as importance
        gate={'version':importance.VERSION,'decision':'deliver','preference':'highly_selective'}
        now=store.stamp()
        with store.connect(self.path) as db:
            db.execute('INSERT INTO live_news VALUES(?,?,?,?,?,?)',('stock','nse',now,now,'retained','{}'))
        live.enqueue_alert(self.path,'stock',1,'Equity alert',importance_decision=gate)
        live.enqueue_alert(self.path,'crude',2,'Commodity alert',importance_decision=gate,
            commodity_notice={'key':'inventory:fixture','asset':'crude_oil','as_of':now})
        with patch.object(live.volume_shockers,'selection_predicate',return_value=lambda _:False), patch('server.live_paper.telegram_send',return_value={'status':'sent','message_id':101}) as send:
            self.service.deliver()
        send.assert_called_once_with('Commodity alert',parse_mode='HTML')
        with store.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM alert_followups").fetchone()[0],1)

    def test_active_equity_risk_precedes_a_routine_commodity_release(self):
        from server import news_importance as imp
        now=store.stamp()
        gate={'version':imp.VERSION,'decision':'deliver','preference':'highly_selective',
              'financial_materiality':'high','direction':'potentially_negative'}
        with store.connect(self.path) as db:
            event={'security_identity':{'company_key':'NSE:FIX'},'acquired_at':now,'published_at':now}
            db.execute('INSERT INTO live_news VALUES(?,?,?,?,?,?)',('risk','nse',now,now,'retained',store.encode(event)))
            db.execute('INSERT INTO monitor_positions VALUES(?,?,?)',('NSE:FIX','long','{}'))
        live.enqueue_alert(self.path,'crude',2,'Commodity alert',importance_decision=gate,
            commodity_notice={'key':'inventory:fixture','asset':'crude_oil','as_of':now})
        live.enqueue_alert(self.path,'risk',2,'Equity position risk',importance_decision=gate)
        with patch('server.live_paper.telegram_send',return_value={'status':'sent','message_id':102}) as send:
            self.service.deliver()
        self.assertIn('Equity position risk',send.call_args.args[0])

    def test_telegram_names_only_the_models_used_by_accepted_stages(self):
        from server import news_importance as importance
        analysis={'reasoning_call_id':'reason','financial_review_call_id':'review'}
        with store.connect(self.service.research_path) as db:
            for call,model in [('reason','gemini-secondary:gemini-3.6-flash'),
                               ('review','groq:openai/gpt-oss-120b'),('failed','gemma-4-31b-it')]:
                db.execute('INSERT INTO research_generative_calls VALUES(?,?,?,?,?)',
                    (call,store.stamp(),'fixture',model,'{}'))
        names=importance.evaluator_names(self.service.research_path,analysis)
        self.assertIn('Analysis: gemini-3.6-flash via Google (key 2)',names)
        self.assertIn('Review: Groq openai/gpt-oss-120b',names)
        self.assertNotIn('gemma-4-31b-it',' '.join(names))
        gate={'decision':'deliver','issuer':{'name':'Fixture','ticker':'FIX'},'direction':'potentially_negative',
              'event_type':'earnings_update','what_happened':'Revenue fell.', 'reason':'Fixture',
              'why_it_matters':'Operating leverage can weigh on margins.','risks':[],'unknowns':[]}
        text=importance.render({},gate,analysis=analysis,evaluators=names)
        self.assertIn('🔴',text)
        # Telegram messages stay clean and omit AI model-name clutter
        self.assertNotIn('AI ·',text)
        self.assertNotIn('gemini-3.6-flash',text)
        self.assertNotIn('gemma-4-31b-it',text)
        self.assertIn('Revenue fell.',text)
        self.assertNotIn('Potential impact',text)
        self.assertNotIn('Historical research pending',text)

    def test_unknown_delivery_receipt_is_never_automatically_retried(self):
        live.enqueue_alert(self.path,'test',0,'test fixture')
        with patch('server.live_paper.telegram_send',return_value={'status':'delivery_unknown'}) as send:
            self.service.deliver();self.service.deliver();send.assert_called_once()

    def test_process_delivery_hold_never_sends_without_specific_authorization(self):
        from server import news_importance as imp
        event='paper-alert-fixture';pub=store.stamp()
        gate={'version':imp.VERSION,'decision':'deliver','preference':'highly_selective'}
        with store.connect(self.path) as db:
            db.execute('INSERT INTO live_news VALUES(?,?,?,?,?,?)',(event,'nse',pub,pub,'retained','{}'))
        alert=live.enqueue_alert(self.path,event,2,'Software fixture only',importance_decision=gate)
        live.enqueue_alert(self.path,'unapproved-connectivity',0,'Software fixture only')
        with patch.dict('os.environ',{'SIGNALDESK_DELIVERY_HOLD':'1'}),patch('server.live_paper.telegram_send',return_value={'status':'sent'}) as send:
            self.service.deliver();send.assert_not_called()
            self.service.authorize_delivery(alert)
            self.service.deliver();self.service.deliver();send.assert_called_once()
        self.assertNotIn(alert,self.service.authorized_delivery_ids)

    def test_pausing_telegram_does_not_drop_pending_messages(self):
        live.enqueue_alert(self.path,'test',0,'test fixture');live.controls(self.path,{'telegram':False})
        with patch('server.live_paper.telegram_send') as send:self.service.deliver();send.assert_not_called()
        with store.connect(self.path,readonly=True) as db:self.assertEqual(db.execute('SELECT state FROM live_alerts').fetchone()[0],'pending')

    def test_disabled_level_does_not_block_connectivity_and_other_levels(self):
        live.controls(self.path,{'level1':False})
        live.enqueue_alert(self.path,'blocked',1,'test fixture');live.enqueue_alert(self.path,'connectivity',0,'test fixture')
        with patch('server.live_paper.telegram_send',return_value={'status':'sent','message_id':1}) as send:
            self.service.deliver();send.assert_called_once()
        with store.connect(self.path,readonly=True) as db:self.assertEqual(db.execute("SELECT state FROM live_alerts WHERE level=1").fetchone()[0],'pending')

    def test_intraday_observation_uses_only_complete_contiguous_future_bars(self):
        from tools.observe_prospective import intraday_outcome
        from datetime import timedelta
        task={'company_id':'KEC','entry_not_before':'2026-12-11T03:45:00+00:00','costs_bps':[50]}
        start=datetime(2026,12,11,3,45,tzinfo=timezone.utc);series={'KEC-EQ':{},'Nifty 50':{}}
        for i in range(6):
            at=(start+timedelta(minutes=5*i)).isoformat()
            for symbol in series:series[symbol][at]=[{'bar':{'open':100,'close':101},'source_id':'fixture'}]
        result=intraday_outcome(task,series,start+timedelta(minutes=29))
        self.assertEqual(result['status'],'pending_intraday_completion')
        result=intraday_outcome(task,series,start+timedelta(minutes=30))
        self.assertAlmostEqual(result['excess_return_pct'],0)
        del series['KEC-EQ'][start.isoformat()]
        self.assertEqual(intraday_outcome(task,series,start+timedelta(minutes=31))['status'],'pending_aligned_intraday_data')

    def test_maintain_defers_historical_while_fresh_jobs_pending(self):
        live.controls(self.path,{'historical':True})
        now=store.stamp()
        with store.connect(self.path) as db:
            db.execute('INSERT INTO live_news VALUES(?,?,?,?,?,?)',('fresh-ev-1','nse',now,now,'investigate','{}'))
        live.queue(self.path,'fresh-ev-1','fast')
        with patch('tools.observe_prospective.run',return_value={'checked_at':'2026-12-12T00:00:00+00:00','results':[]}), \
             patch.object(self.service,'acquire_pending_prices'), \
             patch.object(self.service,'historical') as hist, \
             patch.object(self.service,'historical_document') as hdoc:
            self.service.maintain()
            hist.assert_not_called();hdoc.assert_not_called()

    def test_screening_call_budget_guard_preserves_analyze_headroom(self):
        from server import business_intelligence as bi,screening
        screening.initialize(self.service.research_path)
        ev_url='https://nsearchives.nseindia.in/fixture-sunpharma-acq.txt'
        ev_id=store.fingerprint(ev_url)
        pub='2026-12-10T09:00:00+00:00'
        quote='Sun Pharmaceutical Industries Limited executed definitive agreements to acquire an international dermatology specialty business.'
        sid='prospective-source-'+store.fingerprint([ev_url,'fix'])[:24]
        store.source(self.service.research_path,sid,'prospective_official_document',ev_url,quote.encode('utf-8'),
                     {'public_at':pub,'collected_at':pub,'feed_event_id':ev_id},'text/plain')
        pack=bi.source_pack(bi.read_source(self.service.research_path,sid),pub,max_chars=9000,max_pages=6)
        resume_file=Path(self.temp.name)/'resume.json'
        resume_file.write_text(json.dumps({
            'id':'res-1','feeds':[{'provider':'nse','status':'acquired_index','acquired_at':pub,'items':[
                {'title':'Sun Pharmaceutical Industries Limited','description':'Acquisition','url':ev_url,'publication_assertion':pub}
            ]}],
            'events':[{'id':ev_id,'provider':'nse','title':'Sun Pharmaceutical Industries Limited','description':'Acquisition',
                       'url':ev_url,'published_at':pub,'screen_status':'investigate'}],
            'assessments':[],
        }),encoding='utf-8')
        fake_client=type('FakeClient',(),{'max_calls':3,'attempts':[],'calls':1})()
        item=screening.Interpreted(
            event_id=sid,
            development=bi.Development(title='Sun Pharma acquisition',status='reported_development',
                economic_development='Acquisition disclosure',products=['dermatology'],industries=['Pharmaceuticals'],
                geographies=['Global'],effective_dates_as_reported=[],previously_known_or_anticipated='No',unknowns=[],
                evidence=[bi.Citation(source_id=sid,page=1,quote=quote[:120])]),
            company_mentions=[screening.Mention(company_name='Sun Pharmaceutical Industries Limited',connection='direct',
                evidence=bi.Citation(source_id=sid,page=1,quote=quote[:120]))],
        )
        batch_out=screening.BatchInterpretation(items=[item])
        call_rec={'id':'call-cls-1','model':'gemini-3.5-flash-lite','created_at':pub,'output':{'items':[item.model_dump()]}}
        def fake_invoke(client,path,task,prompt,payload,schema):
            client.attempts.append(call_rec)
            return batch_out,'call-cls-1'
        def fake_analyze(client,path,p,**kwargs):
            self.assertLess(len(client.attempts),client.max_calls)
            return {'id':'ana-1','created_at':pub,'development':{'event_type':'corporate_acquisition'},
                    'reasoning':{'hypotheses':[{'company_id':'SUNPHARMA','direction':'potentially_positive','materiality':'undetermined','rationale':'Acquisition disclosed.'}],
                                 'abstention_reason':None},
                    'financial_review_status':'completed','financial_review':{'unsupported_or_overstated_claims':[]}}
        with patch('server.gemini.Gemini',return_value=fake_client), \
             patch('server.business_intelligence.invoke',side_effect=fake_invoke), \
             patch('server.public_research.acquire_company_knowledge') as acq_kn, \
             patch('server.business_intelligence.extract_profile') as ext_prof, \
             patch('server.business_intelligence.analyze',side_effect=fake_analyze), \
             patch('tools.complete_intelligence_cycles.comparable_memory',return_value=[]), \
             patch('tools.complete_intelligence_cycles.price_series',return_value={}):
            res=screening.run_session(path=self.service.research_path,results=Path(self.temp.name)/'out',
                                      max_requests=1,max_documents=1,max_calls=3,providers=('nse',),feed_limit=1,resume=resume_file)
            acq_kn.assert_called_once()
            self.assertIsNone(acq_kn.call_args.kwargs['llm_client'])
            ext_prof.assert_not_called()
            self.assertEqual(res['assessments'][0]['decision'],'research_candidate')
            with store.connect(self.service.research_path,readonly=True) as db:
                cnt=db.execute("SELECT COUNT(*) FROM research_generated_claims WHERE company='SUNPHARMA'").fetchone()[0]
                self.assertEqual(cnt,1)


if __name__=='__main__':unittest.main()
