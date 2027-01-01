"""Independent price/volume triggers. Exact instruments, dated evidence, no model dependency."""
import json
import math
from datetime import datetime,timedelta,timezone
from statistics import median
from zoneinfo import ZoneInfo
from . import research_store as store
from .public_research import utc

HORIZONS={'5m':300,'15m':900,'1h':3600,'6h':21600}
FLOORS={'equity':(1,1.5,2.5,4,5),'natural_gas':(1.2,1.8,3,5,5),
 'crude_oil':(.8,1.2,2,3,3),'gold':(.5,.75,1.2,2,2),'silver':(.8,1.2,2,3,3)}
IST=ZoneInfo('Asia/Kolkata')

def initialize(path):
 with store.connect(path) as db:
  db.executescript("""
  CREATE TABLE IF NOT EXISTS intelligence_market_samples(
   instrument TEXT,at TEXT,session TEXT,price REAL,volume REAL,payload TEXT,PRIMARY KEY(instrument,at));
  CREATE INDEX IF NOT EXISTS intelligence_market_sample_time ON intelligence_market_samples(at);
  CREATE TABLE IF NOT EXISTS intelligence_market_events(
   id TEXT PRIMARY KEY,instrument TEXT,asset TEXT,at TEXT,state TEXT,reason TEXT,payload TEXT);
  CREATE INDEX IF NOT EXISTS intelligence_market_pending ON intelligence_market_events(state,at);
  CREATE TABLE IF NOT EXISTS intelligence_market_checks(
   instrument TEXT PRIMARY KEY,at TEXT,status TEXT,payload TEXT);
  """)

def number(v,positive=True):
 try:
  n=float(v)
  return n if not isinstance(v,bool) and math.isfinite(n) and (n>0 if positive else n>=0) else None
 except (ValueError,TypeError,OverflowError):return None

def normalize(q,asset,now):
 exchange=q.get('exchange');symbol=q.get('symbol') or q.get('ticker')
 at=utc(q.get('feed_time') or q.get('quoted_at') or '')
 price=number(q.get('last_price') if 'last_price' in q else q.get('ltp'))
 if asset not in FLOORS or exchange not in ('MCX','NSE','BSE') or not symbol or not q.get('source'):
  raise ValueError('Unverified instrument or source')
 if asset!='equity' and (exchange!='MCX' or not q.get('expiry') or q['expiry']<at.astimezone(IST).date().isoformat()):
  raise ValueError('Exact unexpired MCX contract required')
 if price is None or not -15<=(now-at).total_seconds()<=180:
  raise ValueError('Invalid price or stale/future timestamp')
 return {'instrument':exchange+':'+symbol,'asset':asset,'exchange':exchange,'symbol':symbol,
  'expiry':q.get('expiry'),'company_key':q.get('company_key'),'ticker':q.get('ticker') or symbol,
  'at':at.isoformat(),'session':at.astimezone(IST).date().isoformat(),'price':price,
  'volume':number(q.get('volume'),False),'previous_close':number(q.get('prev_close') or q.get('previous_close')),
  'open':number(q.get('open') or (q.get('raw') or {}).get('open')),
  'source':q['source'],'source_url':q.get('source_url'),'observed_at':now.isoformat()}

def threshold(asset,horizon,history):
 floor=FLOORS[asset][list(HORIZONS).index(horizon) if horizon in HORIZONS else 4]
 if len(history)<20:return floor,'asset_floor_insufficient_history'
 center=median(history);mad=median(abs(x-center) for x in history)
 return max(floor,abs(center)+4*1.4826*mad),'historical_median_mad'

def observe(path,quote,*,asset='equity',now=None):
 initialize(path);now=now or datetime.now(timezone.utc)
 key=str(quote.get('exchange',''))+':'+str(quote.get('symbol') or quote.get('ticker') or asset)
 try:q=normalize(quote,asset,now)
 except (ValueError,TypeError) as exc:
  with store.connect(path) as db:
   db.execute('INSERT OR REPLACE INTO intelligence_market_checks VALUES(?,?,?,?)',
    (key,now.isoformat(),'missing_evidence',store.encode({'reason':str(exc)})))
  return None
 at=utc(q['at']);key=q['instrument'];changes=[];missing=[]
 with store.connect(path) as db:
  db.execute('BEGIN IMMEDIATE')
  prior=db.execute('SELECT MAX(at) FROM intelligence_market_samples WHERE instrument=?',(key,)).fetchone()[0]
  if prior and utc(prior)>=at:return None
  rows=[dict(r) for r in db.execute('SELECT * FROM intelligence_market_samples WHERE instrument=? AND at>=? AND at<? ORDER BY at',
   (key,(at-timedelta(days=35)).isoformat(),q['at']))]
  same=[r for r in rows if r['session']==q['session']]
  for horizon,seconds in HORIZONS.items():
   wanted=at-timedelta(seconds=seconds);tol=min(180,max(30,seconds*.1))
   candidates=[r for r in same if abs((utc(r['at'])-wanted).total_seconds())<=tol]
   if not candidates:missing.append(horizon+': insufficient same-session samples');continue
   base=min(candidates,key=lambda r:abs((utc(r['at'])-wanted).total_seconds()))
   pct=(q['price']/base['price']-1)*100
   historical=[]
   # One return per prior session at the same local time prevents poll-count bias.
   for session in sorted({r['session'] for r in rows if r['session']!=q['session']}):
    old=[r for r in rows if r['session']==session]
    ends=[r for r in old if abs((utc(r['at']).astimezone(IST).hour*60+utc(r['at']).astimezone(IST).minute)-
     (at.astimezone(IST).hour*60+at.astimezone(IST).minute))<=3]
    if not ends:continue
    end=ends[-1];target=utc(end['at'])-timedelta(seconds=seconds)
    starts=[r for r in old if abs((utc(r['at'])-target).total_seconds())<=tol]
    if starts:
     start=min(starts,key=lambda r:abs((utc(r['at'])-target).total_seconds()))
     historical.append((end['price']/start['price']-1)*100)
   limit,basis=threshold(asset,horizon,historical)
   changes.append({'horizon':horizon,'return_pct':pct,'baseline_price':base['price'],'baseline_at':base['at'],
    'elapsed_seconds':(at-utc(base['at'])).total_seconds(),'threshold_pct':limit,'threshold_basis':basis,
    'historical_sessions':len(historical),'material':abs(pct)>=limit})
  if q['previous_close']:
   for horizon,value in [('session',q['price']),('opening_gap',q['open'])]:
    if value:
     pct=(value/q['previous_close']-1)*100;limit=FLOORS[asset][4]
     changes.append({'horizon':horizon,'return_pct':pct,'baseline_price':q['previous_close'],
      'baseline_at':None,'baseline_basis':'provider_previous_close_not_six_hour','threshold_pct':limit,
      'threshold_basis':'asset_floor','material':abs(pct)>=limit})
  else:missing.append('previous close unavailable')
  # Compare cumulative volume only at comparable local times, one sample per session.
  volume_by_session={}
  for r in rows:
   local=utc(r['at']).astimezone(IST)
   if r['session']!=q['session'] and r['volume'] is not None and (local.hour,local.minute)==(at.astimezone(IST).hour,at.astimezone(IST).minute):
    volume_by_session[r['session']]=r['volume']
  vols=list(volume_by_session.values())
  ratio=q['volume']/median(vols) if len(vols)>=20 and median(vols)>0 and q['volume'] is not None else None
  if ratio is None:missing.append('20 comparable historical volume sessions unavailable')
  material=[r for r in changes if r['material']]
  if ratio is not None and ratio>=3:material.append({'horizon':'volume','relative_volume':ratio,'material':True})
  payload={**q,'trigger':'market','changes':changes,'relative_volume':ratio,'volume_evidence':{'numerator':q['volume'],'denominator':median(vols) if len(vols)>=20 else None,
    'session_count':len(vols),'basis':'same minute cumulative median','sessions':volume_by_session,'window_end':q['at']},'missing_evidence':missing,
   'cause_status':'unknown_pending_investigation','causal_claim':None}
  db.execute('INSERT INTO intelligence_market_samples VALUES(?,?,?,?,?,?)',
   (key,q['at'],q['session'],q['price'],q['volume'],store.encode(q)))
  db.execute('INSERT OR REPLACE INTO intelligence_market_checks VALUES(?,?,?,?)',
   (key,now.isoformat(),'material_move' if material else 'no_material_event',store.encode(payload)))
  db.execute('DELETE FROM intelligence_market_samples WHERE at<?',((now-timedelta(days=45)).isoformat(),))
  if not material:return None
  strongest=max(material,key=lambda x:abs(x.get('return_pct',0))/x.get('threshold_pct',1))
  sign=1 if strongest.get('return_pct',0)>=0 else -1
  previous=db.execute('SELECT payload FROM intelligence_market_events WHERE instrument=? AND at>=? ORDER BY at DESC LIMIT 1',
   (key,(at-timedelta(hours=1)).isoformat())).fetchone()
  if previous:
   old=json.loads(previous[0])
   if old['direction_sign']==sign and abs(q['price']/old['price']-1)*100<max(.5,FLOORS[asset][0]):return None
  payload.update(material_changes=material,direction_sign=sign)
  payload['id']=store.fingerprint([key,q['at'],'independent_market'])
  db.execute('INSERT OR IGNORE INTO intelligence_market_events VALUES(?,?,?,?,?,?,?)',
   (payload['id'],key,asset,q['at'],'pending','verified_movement_cause_unknown',store.encode(payload)))
  return payload

def pending(path,limit=10):
 initialize(path)
 with store.connect(path,readonly=True) as db:
  return [json.loads(r[0]) for r in db.execute("""SELECT payload FROM intelligence_market_events WHERE state='pending' OR (state IN ('blocked_provider','blocked_evidence_or_provider')
   AND COALESCE(json_extract(payload,'$.investigation.attempts'),0)<3
   AND COALESCE(json_extract(payload,'$.investigation.next_retry_epoch'),0)<=CAST(strftime('%s','now') AS REAL))
   ORDER BY at LIMIT ?""",(limit,))]

def complete(path,eid,*,state,reason,result=None):
 with store.connect(path) as db:
  row=db.execute('SELECT payload FROM intelligence_market_events WHERE id=?',(eid,)).fetchone()
  if not row:raise ValueError('Unknown market event')
  value=json.loads(row[0])
  if result is not None:
   previous=value.get('investigation') or {}
   result={**result,'attempts':previous.get('attempts',0)+1,
    'next_retry_epoch':datetime.now(timezone.utc).timestamp()+900}
   value['investigation']=result
  db.execute('UPDATE intelligence_market_events SET state=?,reason=?,payload=? WHERE id=?',(state,reason,store.encode(value),eid))

def summary(path):
 if not path.exists():return {'status':'not_initialized'}
 with store.connect(path,readonly=True) as db:
  if not db.execute("SELECT 1 FROM sqlite_master WHERE name='intelligence_market_events'").fetchone():return {'status':'not_initialized'}
  investigations=[]
  for row in db.execute('SELECT id,instrument,asset,at,state,reason,payload FROM intelligence_market_events ORDER BY at DESC LIMIT 30'):
   entry=dict(row);entry['evidence']=json.loads(entry.pop('payload'));investigations.append(entry)
  return {'status':'measured','investigations':investigations,'events':[dict(r) for r in db.execute('SELECT asset,state,COUNT(*) n,MIN(at) oldest FROM intelligence_market_events GROUP BY asset,state')],
   'checks':[dict(r) for r in db.execute('SELECT instrument,at,status,payload FROM intelligence_market_checks ORDER BY at DESC LIMIT 100')]}
