"""User correction: silent market triggers, independent news and commodity delivery."""
import json,time
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
from unittest.mock import patch
import pytest
from server import live_paper as live,research_store as store,notification_policy as policy,business_intelligence as bi
from server import independent_intelligence as independent,market_investigations as moves,research_theses
from server.telegram_formatter import repair_company_header,render_equity_alert,render_commodity_alert

def equity_finding_fixture(tmp_path,*,known_days_ago=1,materiality='high',status='completed',
                           unsupported=None,identity_status='official_security_directory'):
 research=tmp_path/'research.db';bi.initialize(research)
 now=datetime.now(timezone.utc);known=now-timedelta(days=known_days_ago)
 quote='Example Limited reported revenue of INR 100 crore for the latest quarter.'
 store.source(research,'recent-company-filing','company_disclosure',
  'https://exchange.example/filing.pdf',quote.encode(),{'public_at':known.isoformat()},'text/plain')
 source=bi.read_source(research,'recent-company-filing')
 pack=bi.source_pack(source,known.isoformat())
 evidence={'source_id':pack['source_id'],'page':1,'quote':quote}
 claim={'id':'claim-1','company_id':'INE000000001','source_id':pack['source_id'],
  'known_from':known.isoformat(),'evidence':evidence}
 analysis={'financial_review_status':status,
  'financial_review':{'unsupported_or_overstated_claims':unsupported or []},
  'event_source':{'source_id':'market-observation'},
  'retrieval':{'claims':[claim]},
  'reasoning':{'hypotheses':[{'company_id':'INE000000001','connection_claim_ids':['claim-1'],
   'direction':'potentially_positive','materiality':materiality,
   'materiality_basis':'Disclosed value compared with sourced annual revenue.'}]}}
 event={'at':now.isoformat(),'ticker':'EXAMPLE','company_key':'INE000000001'}
 identity={'status':identity_status,'ticker':'EXAMPLE','isin':'INE000000001',
  'company_key':'INE000000001','name':'Example Limited'}
 return research,analysis,event,identity

def test_old_producers_and_pending_price_only_rows_are_blocked(tmp_path):
 p=tmp_path/'live.db';live.initialize(p)
 payload={'text':'Unusual market movement. Cause unknown; investigation queued.',
  'importance':{'event_type':'market_reaction'}}
 with store.connect(p) as db:
  db.execute('INSERT INTO live_alerts VALUES(?,?,?,?,?,?,?,?)',
   ('legacy','event',1,'pending',time.time(),0,store.stamp(),store.encode(payload)))
  assert db.execute("SELECT state FROM live_alerts WHERE id='legacy'").fetchone()[0]==policy.HOLD
  db.execute("UPDATE live_alerts SET state='retry' WHERE id='legacy'")
  assert db.execute("SELECT state FROM live_alerts WHERE id='legacy'").fetchone()[0]==policy.HOLD
  assert json.loads(db.execute("SELECT payload FROM live_alerts WHERE id='legacy'").fetchone()[0])['notification_suppression_reason']

@pytest.mark.parametrize('kind',['weather','earnings_update','monetary_policy_change','institutional_research'])
def test_verified_independent_developments_need_no_market_move(tmp_path,kind):
 p=tmp_path/'live.db';live.initialize(p)
 gate={'event_type':kind,'decision':'deliver','evidence':[{'source_id':'actual-source'}],
  'reason':'Additional investigation queued separately.'}
 eid=live.enqueue_alert(p,'independent-'+kind,1,'Verified material development.',importance_decision=gate,
  commodity_notice={'asset':'natural_gas','key':'weather:independent'} if kind=='weather' else None)
 with store.connect(p,readonly=True) as db:
  assert db.execute('SELECT state FROM live_alerts WHERE id=?',(eid,)).fetchone()[0]=='pending'

def test_actual_legal_investigation_is_not_an_internal_processing_state():
 assert policy.suppression_reason({'text':'Regulator investigation pending; a verified plant closure was announced.',
  'importance':{'event_type':'operational_restriction','evidence':[{'source_id':'filing'}]}}) is None

@pytest.mark.parametrize('payload',[
 {'text':'Investigation queued.'},
 {'text':'Investigation pending.'},
 {'text':'Cause unknown.'},
 {'text':'Stock up 5%'},
 {'text':'Awaiting AI response.'},
 {'text':'Cause unknown; investigation queued.'},
 {'text':'Provider unavailable','capacity_notice':{'roles':['reasoning']}},
 {'text':'Volume crossed a threshold','commodity_notice':{'is_technical':True}},
])
def test_raw_states_and_technical_only_messages_stay_internal(payload):
 assert policy.suppression_reason(payload)

def test_numeric_bse_header_uses_verified_name_but_never_guesses():
 issuer={'ticker':'530703','name':'Verified Widgets Limited','status':'official_security_directory'}
 payload={'text':'<b>530703 \u00b7 New order</b>','importance':{'issuer':issuer}}
 assert repair_company_header(payload)['text']=='<b>Verified Widgets \u00b7 New order</b>'
 issuer['status']='unresolved'
 assert repair_company_header(payload)['text']==payload['text']

def test_renderer_uses_verified_bse_company_name():
 assessment={'issuer':{'ticker':'530703','name':'Verified Widgets Limited','status':'official_bse_index_identity_without_directory_match'},
  'direction':'potentially_positive','event_type':'order_win','decision':'deliver',
  'financial_materiality':'high','what_happened':'A dated contract was awarded.',
  'financial_context':{'annual_revenue_cr':1000}}
 text=render_equity_alert({'title':'Verified Widgets'},assessment,now=datetime.now(timezone.utc))
 assert 'Verified Widgets' in text.splitlines()[0]
 assert '530703' not in text.splitlines()[0]

def test_commodity_material_update_delivers_during_nse_hours_and_old_price_alerts_do_not_consume_budget(tmp_path,monkeypatch):
 from server import news_importance as imp
 class Monday(datetime):
  @classmethod
  def now(cls,tz=None):
   value=cls(2026,12,28,6,0,tzinfo=timezone.utc)
   return value.astimezone(tz) if tz else value.replace(tzinfo=None)
 now=Monday.now(timezone.utc).isoformat()
 p=tmp_path/'live.db'
 monkeypatch.setattr(live.operating_focus,'mode',lambda:'unified')
 monkeypatch.setattr(live.operating_focus,'equities_enabled',lambda:True)
 service=live.LivePaper(path=p,research_path=tmp_path/'research.db')
 settings={**live.DEFAULTS,'telegram':True,'level1':True,'level2':True,'collectors':True,
  'commodity_daily_alert_limit':1,'daily_alert_limit':20}
 monkeypatch.setattr(live,'controls',lambda *a,**k:settings)
 monkeypatch.setattr(live,'datetime',Monday)
 monkeypatch.delenv('SIGNALDESK_DELIVERY_HOLD',raising=False)
 monkeypatch.delenv('SIGNALDESK_DEPLOYED_AT',raising=False)
 monkeypatch.setattr(live.volume_shockers,'selection_predicate',lambda **k:lambda _:True)
 monkeypatch.setattr(independent,'refresh_weather_payload',lambda payload,**k:payload)
 gate={'version':imp.VERSION,'decision':'deliver','preference':settings['alert_preference']}
 with store.connect(p) as db:
  legacy={'importance':{'event_type':'market_reaction'},'commodity_notice':{'asset':'natural_gas'}}
  db.execute('INSERT INTO live_alerts VALUES(?,?,?,?,?,?,?,?)',('old','old',1,'sent',0,1,now,store.encode(legacy)))
  db.execute('INSERT INTO live_delivery_log(alert_id,at,status,payload) VALUES(?,?,?,?)',('old',now,'sent','{}'))
 live.enqueue_alert(p,'new-weather',2,'Fresh verified weather revision.',importance_decision=gate,
  commodity_notice={'asset':'natural_gas','key':'weather:new','as_of':now,
   'alert_category':'evolving_fundamental','urgency':'developing'})
 with patch('server.live_paper.telegram_send',return_value={'status':'sent','message_id':123}) as send:
  service.deliver()
  assert send.call_count==1
  assert send.call_args.args[0]=='Fresh verified weather revision.'

def test_ng_weather_and_market_observations_link_to_earlier_assessment_without_notification(tmp_path):
 p=tmp_path/'live.db';live.initialize(p)
 service=SimpleNamespace(path=p,memory_path=tmp_path/'memory.db')
 old=datetime.now(timezone.utc)-timedelta(hours=12)
 message={'text':'Retained compact NG weather revision.','source':'https://example.com/weather',
  'commodity_notice':{'asset':'natural_gas','key':'weather:earlier','as_of':old.isoformat()}}
 with store.connect(p) as db:
  db.execute('INSERT INTO live_alerts VALUES(?,?,?,?,?,?,?,?)',('weather-old','weather-old',2,'sent',0,1,old.isoformat(),store.encode(message)))
  db.execute('INSERT INTO live_delivery_log(alert_id,at,status,payload) VALUES(?,?,?,?)',('weather-old',old.isoformat(),'sent','{}'))
 now=datetime.now(timezone.utc)
 quote={'exchange':'MCX','symbol':'NATURALGAS25JAN27FUT','expiry':'2027-01-25',
  'last_price':93,'prev_close':100,'source':'verified quote','feed_time':now.isoformat()}
 event=moves.observe(p,quote,asset='natural_gas',now=now)
 independent.restore_delivered_ng_weather(service)
 current={ 'asset':'natural_gas','key':'weather:later','family':'weather','fresh':True,
  'alert_category':'evolving_fundamental','facts':'A later dated forecast revised warmer.',
  'direction':'potentially_negative','why':'Heating demand may fall.','as_of':now.isoformat()}
 independent.persist_material_commodity_theses(service,[current])
 independent.persist_material_commodity_theses(service,[current])
 prior=next(t for t in research_theses.active(service.memory_path,subject_kind='commodity',asset='natural_gas')
  if t['original'].get('source_alert_id')=='weather-old')
 kinds={u['development_kind'] for u in prior['updates']}
 assert kinds=={'market_observation','weather_revision'}
 assert all(u['causal_link']=='not_established' and u['external_delivery'] is False for u in prior['updates'])
 assert prior['original']['prospective_training_eligible'] is False
 with store.connect(p,readonly=True) as db:
  assert db.execute('SELECT COUNT(*) FROM live_alerts').fetchone()[0]==1

def test_market_investigation_only_qualifies_recent_critique_passed_finding(tmp_path):
 research,analysis,event,identity=equity_finding_fixture(tmp_path)
 finding=independent.verified_market_finding(research,analysis,event,identity)
 assert finding
 assert finding['source']['url']=='https://exchange.example/filing.pdf'
 assert finding['claim']['evidence']['quote'].startswith('Example Limited reported')

@pytest.mark.parametrize('changes',[
 {'known_days_ago':8},
 {'materiality':'undetermined'},
 {'status':'pending_provider_or_validation'},
 {'unsupported':['Unsupported revenue impact']},
 {'identity_status':'unresolved'},
])
def test_market_investigation_rejects_stale_unreviewed_or_unverified_finding(tmp_path,changes):
 research,analysis,event,identity=equity_finding_fixture(tmp_path,**changes)
 assert independent.verified_market_finding(research,analysis,event,identity) is None

def test_market_investigation_does_not_accept_price_observation_as_explanation(tmp_path):
 research,analysis,event,identity=equity_finding_fixture(tmp_path)
 with store.connect(research) as db:
  db.execute("UPDATE research_sources SET kind='verified_market_observation' WHERE id='recent-company-filing'")
 assert independent.verified_market_finding(research,analysis,event,identity) is None


def test_stale_numeric_header_can_use_a_verified_nonnumeric_identity():
 payload={'text':'<b>530703 \u00b7 New order</b>','importance':{'issuer':{'ticker':'530703'}}}
 event={'security_identity':{'ticker':'VERIFIED','name':'Verified Widgets Limited','status':'official_security_directory'}}
 with patch('server.product.resolve_identity',return_value=event['security_identity']):
  result=repair_company_header(payload,event)
 assert result['text'].startswith('<b>Verified Widgets')
