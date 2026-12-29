from datetime import datetime,timedelta,timezone
import json
import pytest
from server import market_investigations as moves,institutional_research as ir
from server import research_store as store,business_intelligence as bi,news_importance,product

NOW=datetime(2026,12,28,9,tzinfo=timezone.utc)
def quote(price=100,*,symbol='NGJAN27',at=NOW,close=100):
 return {'exchange':'MCX','symbol':symbol,'expiry':'2027-01-25','last_price':price,
  'feed_time':at.isoformat(),'prev_close':close,'open':100,'volume':1000,'source':'verified test provider'}

def test_session_return_is_never_six_hour(tmp_path):
 p=tmp_path/'live.db'
 e=moves.observe(p,quote(93),asset='natural_gas',now=NOW)
 assert e
 c=next(x for x in e['changes'] if x['horizon']=='session')
 assert c['return_pct']==pytest.approx(-7)
 assert c['baseline_at'] is None
 assert not any(x['horizon']=='6h' for x in e['changes'])
 assert e['cause_status']=='unknown_pending_investigation'

def test_contracts_never_cross_and_repeat_is_deduplicated(tmp_path):
 p=tmp_path/'live.db'
 assert moves.observe(p,quote(100,symbol='DEC26'),asset='natural_gas',now=NOW) is None
 e=moves.observe(p,quote(93,symbol='JAN27',at=NOW+timedelta(minutes=5)),asset='natural_gas',now=NOW+timedelta(minutes=5))
 assert e and not any(x['horizon']=='5m' for x in e['changes'])
 assert moves.observe(p,quote(93,symbol='JAN27',at=NOW+timedelta(minutes=5)),asset='natural_gas',now=NOW+timedelta(minutes=5)) is None

@pytest.mark.parametrize('price',[float('nan'),float('inf'),0,-1,True])
def test_invalid_quotes_cannot_trigger(tmp_path,price):
 assert moves.observe(tmp_path/'live.db',quote(price),asset='natural_gas',now=NOW) is None

def test_future_and_stale_quotes_cannot_trigger(tmp_path):
 for at in (NOW+timedelta(minutes=1),NOW-timedelta(minutes=10)):
  assert moves.observe(tmp_path/'live.db',quote(90,at=at),asset='natural_gas',now=NOW) is None

def test_five_minute_has_dated_baseline(tmp_path):
 p=tmp_path/'live.db';before=NOW-timedelta(minutes=5)
 moves.observe(p,quote(100,at=before),asset='natural_gas',now=before)
 e=moves.observe(p,quote(98),asset='natural_gas',now=NOW)
 change=next(x for x in e['changes'] if x['horizon']=='5m')
 assert change['elapsed_seconds']==300
 assert change['baseline_at']==before.isoformat()
 assert change['return_pct']==pytest.approx(-2)

def test_unknown_history_uses_explicit_asset_floor():
 limit,basis=moves.threshold('gold','5m',[])
 assert limit==.5 and basis=='asset_floor_insufficient_history'
 assert moves.threshold('gold','5m',list(range(-10,10)))[0]>.5

def test_missing_market_cap_never_crashes_context(tmp_path):
 p=tmp_path/'market.db'
 with store.connect(p) as db:db.execute('CREATE TABLE old_schema(id TEXT)')
 identity={'isin':'INE000000001','status':'official_security_directory'}
 assert news_importance._dated_market_cap(p,identity,NOW.isoformat())==(None,'unavailable_market_cap_not_acquired')
 product.initialize(p)
 assert news_importance._dated_market_cap(p,identity,NOW.isoformat())[1]=='unavailable_no_point_in_time_market_cap_source'

def source_target(tmp_path):
 p=tmp_path/'research.db';bi.initialize(p)
 text='Jefferies raises target from INR 850 to INR 1150 on improved operating margins.'
 store.source(p,'report','institutional_report','https://www.business-standard.com/test-report',
  text.encode(),{'public_at':NOW.isoformat()},'text/plain')
 pack=bi.source_pack(bi.read_source(p,'report'),NOW.isoformat())
 identity={'status':'official_security_directory','isin':'INE000000001','ticker':'EXAMPLE','name':'Example Limited'}
 record={'institution':'Jefferies','previous_target':850,'revised_target':1150,'currency':'INR','source_quote':text}
 return p,pack,identity,record

def test_target_is_source_backed_and_copies_deduplicate(tmp_path):
 p,pack,identity,record=source_target(tmp_path)
 ref={'company_key':identity['isin'],'currency':'INR','price':900,'at':NOW.isoformat(),'source':'verified quote'}
 eid=ir.retain(p,record,identity=identity,pack=pack,reference=ref,now=NOW)
 assert ir.retain(p,record,identity=identity,pack=pack,reference=ref,now=NOW)==eid
 value=ir.pending(p)[0]
 assert value['implied_upside_pct']==pytest.approx(27.7777777)
 assert value['horizon_at'] is None
 assert value['revised_target']==1150
 with pytest.raises(ValueError,match='absent'):
  ir.retain(p,{**record,'revised_target':1500},identity=identity,pack=pack,now=NOW)

def test_reference_cannot_cross_currency_or_identity(tmp_path):
 p,pack,identity,record=source_target(tmp_path)
 ir.retain(p,record,identity=identity,pack=pack,reference={
  'company_key':identity['isin'],'currency':'USD','price':900,'at':NOW.isoformat(),'source':'quote'},now=NOW)
 assert ir.pending(p)[0]['reference_price'] is None

def test_unknown_horizon_is_not_scored_as_missed(tmp_path):
 p,pack,identity,record=source_target(tmp_path)
 eid=ir.retain(p,record,identity=identity,pack=pack,now=NOW)
 with pytest.raises(ValueError,match='No stated'):
  ir.record_outcome(p,eid,kind='missed',at=(NOW+timedelta(days=400)).isoformat(),
   evidence={'source_id':'report','company_key':identity['isin'],'currency':'INR','complete_horizon_coverage':True})

def test_invented_institution_rejected(tmp_path):
 p,pack,identity,record=source_target(tmp_path)
 with pytest.raises(ValueError,match='Institution absent'):
  ir.retain(p,{**record,'institution':'Invented Bank'},identity=identity,pack=pack,now=NOW)

def test_market_event_queue_survives_provider_failure_without_immediate_retry(tmp_path):
 p=tmp_path/'live.db'
 event=moves.observe(p,quote(93),asset='natural_gas',now=NOW)
 moves.complete(p,event['id'],state='blocked_provider',reason='timeout',result={'status':'timeout'})
 assert moves.pending(p)==[]
 with store.connect(p,readonly=True) as db:
  row=db.execute('SELECT payload FROM intelligence_market_events').fetchone()
 assert json.loads(row[0])['investigation']['attempts']==1

def test_warmer_disputed_forecast_never_says_colder():
 from server.telegram_formatter import render_commodity_alert
 item={'asset':'natural_gas','family':'weather','key':'weather:test','magnitude':-7,
  'direction':'mixed','model_agreement':{'severe_intensity_disagreement':True,'absolute_spread_pct':28},
  'forecast_period':{'start':'2027-01-02','end':'2027-01-06','metric':'hdd'},
  'per_model_provenance':{},'opposing_factors':[]}
 text=render_commodity_alert(item,now=NOW)
 assert 'Both models shifted warmer' in text
 assert 'Both models shifted colder' not in text

def test_deferred_superseded_weather_cannot_deliver(monkeypatch):
 from server import independent_intelligence as independent,commodity_alerts
 monkeypatch.setattr(commodity_alerts,'assess',lambda **kwargs:[])
 payload={'commodity_notice':{'key':'weather:old','asset':'natural_gas'},'text':'old direction'}
 assert independent.refresh_weather_payload(payload,now=NOW) is None

def test_market_discovery_is_internal_even_without_any_model_call(tmp_path,monkeypatch):
 from types import SimpleNamespace
 from server import independent_intelligence as independent,live_paper,commodity,commodity_market,operating_focus
 p=tmp_path/'live.db';live_paper.initialize(p)
 commodity_path=tmp_path/'commodity.db';commodity_path.touch()
 monkeypatch.setattr(commodity,'DB',commodity_path)
 monkeypatch.setattr(operating_focus,'commodities_enabled',lambda:True)
 monkeypatch.setattr(operating_focus,'equities_enabled',lambda:False)
 now=datetime.now(timezone.utc)
 q=quote(93,at=now);q['is_live']=True
 monkeypatch.setattr(commodity_market,'quote_snapshot',lambda *a,**k:{'quotes':{'natural_gas':q}})
 monkeypatch.setattr(live_paper,'controls',lambda *a,**k:{
  'collectors':True,'research':False,'telegram':True,'level1':True,'alert_preference':'highly_selective'})
 service=SimpleNamespace(path=p,memory_path=tmp_path/'memory.db',research_path=tmp_path/'research.db')
 independent.discover(service)
 with store.connect(p,readonly=True) as db:
  assert db.execute('SELECT COUNT(*) FROM live_alerts').fetchone()[0]==0
 assert len(moves.pending(p))==1

def test_public_report_discovery_preserves_date_precision_and_original_links():
 from server.institutional_sources import cards
 raw=b'<article><div><p>Buy Call Date:Dec 28, 2026</p><h2>Bajaj Finance</h2><p>Target 1,145</p><p>Price at Reco 1,080</p><a href="https://img.etimg.com/photo/123.cms">View Report</a><p>Brokerage: ICICI Direct</p></div></article>'
 rows=cards(raw)
 assert len(rows)==1
 assert rows[0]['publication_date']=='2026-12-28'
 assert rows[0]['target_as_reported']=='1,145'
 assert rows[0]['publication_time_status']=='date_only_exact_time_unknown'
 assert rows[0]['report_url']=='https://img.etimg.com/photo/123.cms'
 assert 'published_at' not in rows[0]

def test_report_index_does_not_follow_unapproved_hosts():
 from server.institutional_sources import cards
 raw=b'<div><p>Buy Call Date:Dec 28, 2026</p><h2>Example</h2><p>Target 1,145</p><a href="https://unapproved.example/report.pdf">View Report</a><p>Brokerage: Example</p></div>'
 assert cards(raw)==[]

def test_date_only_research_never_fabricates_exact_publication_time(tmp_path):
 p,pack,identity,record=source_target(tmp_path)
 pack.update(publication_basis='publisher_date_only_lower_bound',publication_date='2026-12-28',original_published_at=None)
 ir.retain(p,record,identity=identity,pack=pack,now=NOW)
 row=ir.pending(p)[0]
 assert row['original_published_at'] is None
 assert row['publication_time_status']=='date_only_exact_time_unknown'

def test_reacquisition_preserves_original_source_and_versions_real_changes(tmp_path):
 p=tmp_path/'sources.db';store.initialize(p)
 first={'public_at':NOW.isoformat(),'collected_at':NOW.isoformat(),'feed_event_id':'event-1'}
 sid=store.acquired_source(p,'same','filing','https://example.com/a',b'unchanged',first,'text/plain')
 later={**first,'collected_at':(NOW+timedelta(hours=1)).isoformat()}
 assert store.acquired_source(p,'same','filing','https://example.com/a',b'unchanged',later,'text/plain')==sid
 with store.connect(p,readonly=True) as db:
  original=json.loads(db.execute('SELECT metadata FROM research_sources WHERE id=?',(sid,)).fetchone()[0])
 assert original['collected_at']==NOW.isoformat()
 changed={**later,'public_at':(NOW-timedelta(days=1)).isoformat()}
 version=store.acquired_source(p,'same','filing','https://example.com/a',b'unchanged',changed,'text/plain')
 assert version!=sid
 assert store.acquired_source(p,'same','filing','https://example.com/a',b'unchanged',{**changed,'collected_at':NOW.isoformat()},'text/plain')==version
 assert store.acquired_source(p,'same','filing','https://example.com/b',b'unchanged',first,'text/plain')!=sid
 with pytest.raises(ValueError,match='changed'):
  store.source(p,sid,'filing','https://example.com/a',b'changed',first,'text/plain')


def test_equity_session_movements_remain_internal_research_triggers(tmp_path):
 p=tmp_path/'live.db'
 q={'exchange':'NSE','ticker':'EXAMPLE','ltp':94,'previous_close':100,
  'quoted_at':NOW.isoformat(),'source':'verified test quote','company_key':'INE000000001'}
 assert moves.observe(p,q,asset='equity',now=NOW) is not None
 q.update(ltp=89,quoted_at=(NOW+timedelta(minutes=1)).isoformat())
 assert moves.observe(p,q,asset='equity',now=NOW+timedelta(minutes=1)) is not None


def test_material_weather_thesis_survives_without_model_and_is_idempotent(tmp_path):
 from types import SimpleNamespace
 from server import independent_intelligence,research_theses
 service=SimpleNamespace(memory_path=tmp_path/'memory.db')
 item={'asset':'natural_gas','key':'weather:test','fresh':True,'family':'weather',
  'alert_category':'evolving_fundamental','facts':'Dated GFS run revised warmer.',
  'direction':'potentially_negative','why':'Heating demand may decrease.',
  'opposing_factors':['Storage and other models may offset the revision.']}
 independent_intelligence.persist_material_commodity_theses(service,[item])
 independent_intelligence.persist_material_commodity_theses(service,[item])
 active=research_theses.active(service.memory_path,subject_kind='commodity',asset='natural_gas')
 assert len(active)==1
 assert active[0]['original']['source_as_of'] is None
 assert active[0]['next_trigger_at']
 assert active[0]['original']['contradictory_evidence']==item['opposing_factors']


def test_scheduled_thesis_check_is_persistent_and_does_not_notify(tmp_path):
 from types import SimpleNamespace
 from server import independent_intelligence as independent,research_theses
 service=SimpleNamespace(memory_path=tmp_path/'memory.db')
 opened=NOW-timedelta(days=2)
 trigger,expiry=research_theses.bounded_expiry('natural_gas',opened.isoformat())
 research_theses.freeze(service.memory_path,subject_kind='commodity',subject_id='natural_gas',
  asset='natural_gas',catalyst='weather',event_key='past-material',opened_at=opened.isoformat(),
  expires_at=expiry,next_trigger_at=trigger,payload={'supporting_evidence':['Dated archived forecast']})
 assert independent.check_due_theses(service,now=NOW)==1
 assert independent.check_due_theses(service,now=NOW)==0
 row=research_theses.active(service.memory_path,subject_kind='commodity',asset='natural_gas',now=NOW)[0]
 assert row['updates'][0]['relation']=='insufficient_evidence'
 assert row['updates'][0]['external_delivery'] is False


def test_issuer_cannot_replace_source_attributed_institution(tmp_path):
 p,pack,identity,record=source_target(tmp_path)
 pack['expected_institution']='Motilal Oswal Financial Services'
 with pytest.raises(ValueError,match='conflicts with original publisher attribution'):
  ir.retain(p,record,identity=identity,pack=pack,now=NOW)


def test_legacy_wrong_institution_is_quarantined_without_rewriting_payload(tmp_path):
 p,pack,identity,record=source_target(tmp_path)
 eid=ir.retain(p,record,identity=identity,pack=pack,now=NOW)
 store.source(p,'original-report','institutional_original_report_via_publisher',
  'https://example.com/original-report',b'TCS issuer; Motilal Oswal Financial Services research.',
  {'institution_as_reported':'Motilal Oswal Financial Services'},'text/plain')
 with store.connect(p) as db:
  original=json.loads(db.execute('SELECT payload FROM institutional_targets WHERE id=?',(eid,)).fetchone()[0])
  original.update(institution='TCS',source_id='original-report')
  frozen=store.encode(original)
  db.execute('UPDATE institutional_targets SET institution=?,payload=? WHERE id=?',('TCS',frozen,eid))
 assert len(ir.audit_attributions(p))==1
 assert ir.audit_attributions(p)==[]
 with store.connect(p,readonly=True) as db:
  row=db.execute('SELECT status,payload FROM institutional_targets WHERE id=?',(eid,)).fetchone()
  assert row['status']=='quarantined_attribution'
  assert row['payload']==frozen
  assert db.execute("SELECT COUNT(*) FROM institutional_target_updates WHERE kind='attribution_rejected'").fetchone()[0]==1


def test_institutional_provider_failure_retries_later_with_bounded_attempts(tmp_path):
 p,pack,identity,record=source_target(tmp_path)
 eid=ir.retain(p,record,identity=identity,pack=pack,now=NOW)
 ir.investigate(p,eid,{'financial_review_status':'blocked','failure':{'failure_category':'InferenceError'}})
 assert ir.pending(p)==[]
 with store.connect(p) as db:
  value=json.loads(db.execute('SELECT payload FROM institutional_targets WHERE id=?',(eid,)).fetchone()[0])
  value['next_retry_epoch']=0
  db.execute('UPDATE institutional_targets SET payload=? WHERE id=?',(store.encode(value),eid))
 assert len(ir.pending(p))==1
 ir.investigate(p,eid,{'financial_review_status':'blocked'})
 ir.investigate(p,eid,{'financial_review_status':'blocked'})
 with store.connect(p) as db:
  value=json.loads(db.execute('SELECT payload FROM institutional_targets WHERE id=?',(eid,)).fetchone()[0])
  value['next_retry_epoch']=0
  db.execute('UPDATE institutional_targets SET payload=? WHERE id=?',(store.encode(value),eid))
 assert ir.pending(p)==[]
