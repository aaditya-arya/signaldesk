"""Source-bound institutional targets, immutable revisions and explicit outcome coverage."""
import json
import re
from datetime import datetime,timezone
from urllib.parse import urlsplit
from pydantic import BaseModel,Field,ConfigDict
from . import research_store as store,business_intelligence as bi
from .public_research import utc
from .market_investigations import number

class Target(BaseModel):
 model_config=ConfigDict(extra='forbid')
 institution:str=Field(min_length=2,max_length=120)
 analyst:str|None=None
 previous_target:float|None=None
 revised_target:float=Field(gt=0)
 previous_recommendation:str|None=None
 revised_recommendation:str|None=None
 currency:str=Field(pattern='^(INR|USD)$')
 horizon_at:str|None=None
 horizon_as_reported:str|None=None
 assumptions:list[str]=Field(default_factory=list,max_length=8)
 valuation_methodology:str|None=None
 reasons:list[str]=Field(default_factory=list,max_length=8)
 source_quote:str=Field(min_length=15,max_length=2500)

def initialize(path):
 with store.connect(path) as db:
  db.executescript("""
  CREATE TABLE IF NOT EXISTS institutional_targets(
   id TEXT PRIMARY KEY,company_key TEXT,ticker TEXT,institution TEXT,published_at TEXT,
   source_id TEXT,status TEXT,payload TEXT);
  CREATE INDEX IF NOT EXISTS institutional_targets_company ON institutional_targets(company_key,institution,published_at);
  CREATE TABLE IF NOT EXISTS institutional_target_updates(
   id TEXT PRIMARY KEY,target_id TEXT,at TEXT,kind TEXT,payload TEXT);
  """)

def is_lead(event):
 text=event.get('title','')+' '+event.get('description','')
 return bool(re.search(r'\b(?:brokerages?|brokers?|analysts?|hsbc|citi|bernstein|kotak|hdfc securities|sbi securities|jefferies|morgan stanley|goldman sachs|nomura|ubs|motilal oswal|icici securities|nuvama|clsa|jpmorgan)\b',text,re.I)
  and re.search(r'\b(?:target|upgrade|downgrade|buy|sell|hold|outperform|underperform)\b',text,re.I))

def retain(path,record,*,identity,pack,reference=None,now=None):
 """Only supplied source text supports targets; extraction is never independent verification."""
 initialize(path);target=Target.model_validate(record)
 now=now or datetime.now(timezone.utc);published=utc(pack['public_at'])
 if published>now:raise ValueError('Future research publication')
 if identity.get('status')!='official_security_directory' or not identity.get('isin'):
  raise ValueError('Official company identity required')
 if urlsplit(pack['source_url']).scheme!='https':raise ValueError('HTTPS research source required')
 # Reconstruct from retained bytes rather than trusting caller-supplied page text.
 original=bi.read_source(path,pack['source_id'])
 if original['sha256']!=pack['source_sha256'] or original['url']!=pack['source_url']:
  raise ValueError('Research source provenance mismatch')
 source_metadata=original.get('metadata') or {}
 if isinstance(source_metadata,str):source_metadata=json.loads(source_metadata)
 expected=pack.get('expected_institution') or source_metadata.get('institution_as_reported')
 normalize_name=lambda name:re.sub(r'[^a-z0-9]','',name.casefold())
 if expected and normalize_name(target.institution)!=normalize_name(expected):
  raise ValueError('Extracted institution conflicts with original publisher attribution')
 source=bi.source_pack(original,pack['public_at'],max_pages=8,max_chars=24000)
 text=' '.join(p['text'] for p in source['pages'])
 quote=target.source_quote
 if quote not in text:raise ValueError('Exact original source quotation required')
 if target.institution.casefold() not in quote.casefold():raise ValueError('Institution absent from quoted evidence')
 values=[number(x) for x in re.findall(r'(?<![\w.])\d[\d,]*(?:\.\d+)?',quote.replace(',',''))]
 for value in (target.revised_target,target.previous_target):
  if value is not None and (number(value) is None or value not in values):
   raise ValueError('Target absent from source quotation')
 if target.horizon_at and utc(target.horizon_at)<=published:raise ValueError('Target horizon must follow publication')
 if target.horizon_at and not target.horizon_as_reported:raise ValueError('Source horizon wording required')
 if target.horizon_as_reported and target.horizon_as_reported not in text:raise ValueError('Horizon wording absent from source')
 if target.horizon_at and utc(target.horizon_at).date().isoformat() not in text:
  raise ValueError('Explicit calendar horizon required; preserve relative horizon wording with null horizon_at')
 value=target.model_dump()
 value.update(company_key=identity['isin'],ticker=identity['ticker'],company_name=identity['name'],
  published_at=published.isoformat(),source_id=pack['source_id'],source_sha256=pack['source_sha256'],
  source_url=pack['source_url'],source_authority=pack.get('source_authority','attributed_research_report_not_independently_verified'),
  original_report_url=pack.get('original_report_url'),currency_basis=pack.get('currency_basis','explicit_source_currency'),
  acquired_at=now.isoformat(),reference_price=None,implied_upside_pct=None,
  original_published_at=None if pack.get('publication_basis')=='publisher_date_only_lower_bound' else published.isoformat(),
  publication_date=pack.get('publication_date') or published.date().isoformat(),
  publication_time_status='date_only_exact_time_unknown' if pack.get('publication_basis')=='publisher_date_only_lower_bound' else 'source_timestamp',
  publication_basis=pack.get('publication_basis','source_timestamp'),
  investigation_status='pending',original_institutional_target=True)
 if reference and reference.get('at'):
  price=number(reference.get('price'))
  stamp=utc(reference['at'])
  if reference.get('company_key')==identity['isin'] and reference.get('currency')==target.currency and reference.get('source') and price and published<=stamp<=now and (now-stamp).total_seconds()<=180:
   value.update(reference_price=price,reference_at=stamp.isoformat(),
    reference_source=reference['source'],implied_upside_pct=(target.revised_target/price-1)*100)
 # Source-independent fingerprint groups syndicated copies, but preserves each sighting.
 canonical={k:value[k] for k in ('company_key','institution','published_at','previous_target','revised_target','previous_recommendation','revised_recommendation','currency','horizon_at')}
 canonical['institution']=canonical['institution'].casefold().strip()
 value['id']=store.fingerprint(canonical)
 with store.connect(path) as db:
  db.execute('BEGIN IMMEDIATE')
  existing=db.execute('SELECT id FROM institutional_targets WHERE id=?',(value['id'],)).fetchone()
  sighting=store.fingerprint([value['id'],pack['source_id']])
  db.execute('INSERT OR IGNORE INTO institutional_target_updates VALUES(?,?,?,?,?)',
   (sighting,value['id'],now.isoformat(),'source_sighting',store.encode({'source_id':pack['source_id'],'url':pack['source_url']})))
  if existing:return value['id']
  prior=db.execute('SELECT id FROM institutional_targets WHERE company_key=? AND lower(institution)=lower(?) AND published_at<? ORDER BY published_at DESC LIMIT 1',
   (identity['isin'],target.institution,published.isoformat())).fetchone()
  if prior:
   uid=store.fingerprint([prior[0],value['id'],'revision'])
   db.execute('INSERT OR IGNORE INTO institutional_target_updates VALUES(?,?,?,?,?)',
    (uid,prior[0],published.isoformat(),'revised',store.encode({'successor_id':value['id']})))
  db.execute('INSERT INTO institutional_targets VALUES(?,?,?,?,?,?,?,?)',
   (value['id'],value['company_key'],value['ticker'],value['institution'],value['published_at'],value['source_id'],'pending',store.encode(value)))
 return value['id']

def pending(path,limit=10):
 initialize(path)
 with store.connect(path,readonly=True) as db:
  return [json.loads(r[0]) for r in db.execute("""SELECT payload FROM institutional_targets
   WHERE status='pending' OR (status='review_required'
    AND COALESCE(json_extract(payload,'$.review_attempts'),1)<3
    AND COALESCE(json_extract(payload,'$.next_retry_epoch'),0)<=CAST(strftime('%s','now') AS REAL))
   ORDER BY published_at LIMIT ?""",(limit,))]

def investigate(path,eid,analysis):
 with store.connect(path) as db:
  row=db.execute('SELECT payload FROM institutional_targets WHERE id=?',(eid,)).fetchone()
  if not row:raise ValueError('Unknown target')
  value=json.loads(row[0]);value['independent_analysis']=analysis
  value['review_attempts']=value.get('review_attempts',1 if value.get('investigation_status')=='review_required' else 0)+1
  value['next_retry_epoch']=datetime.now(timezone.utc).timestamp()+900
  value['investigation_status']='reviewed' if analysis.get('financial_review_status')=='completed' else 'review_required'
  db.execute('UPDATE institutional_targets SET status=?,payload=? WHERE id=?',(value['investigation_status'],store.encode(value),eid))

def record_outcome(path,eid,*,kind,at,evidence):
 if kind not in ('achieved','missed','abandoned','coverage_missing'):raise ValueError('Unknown outcome')
 with store.connect(path) as db:
  row=db.execute('SELECT payload FROM institutional_targets WHERE id=?',(eid,)).fetchone()
  if not row:raise ValueError('Unknown target')
  target=json.loads(row[0]);when=utc(at)
  retained=bi.read_source(path,evidence.get('source_id',''))
  if not retained.get('sha256'):raise ValueError('Outcome evidence provenance missing')
  if when<utc(target['published_at']):raise ValueError('Outcome predates target')
  if not evidence.get('source_id'):raise ValueError('Retained outcome evidence required')
  if kind in ('achieved','missed'):
   if not target.get('horizon_at'):raise ValueError('No stated target horizon')
   if evidence.get('company_key')!=target['company_key'] or evidence.get('currency')!=target['currency']:
    raise ValueError('Outcome identity/currency mismatch')
   if kind=='achieved':
    quote_at=utc(evidence['price_at']);price=number(evidence.get('price'))
    if not utc(target['published_at'])<=quote_at<=utc(target['horizon_at']) or price is None or target['reference_price'] is None:
     raise ValueError('Dated same-horizon outcome and reference required')
    upward=target['revised_target']>=target['reference_price']
    if not (price>=target['revised_target'] if upward else price<=target['revised_target']):
     raise ValueError('Target not reached')
   elif (when<utc(target['horizon_at']) or evidence.get('complete_horizon_coverage') is not True
    or not evidence.get('coverage_start_at') or not evidence.get('coverage_end_at')
    or utc(evidence['coverage_start_at'])>utc(target['published_at'])
    or utc(evidence['coverage_end_at'])<utc(target['horizon_at'])):
    raise ValueError('A miss requires complete stated-horizon coverage')
  uid=store.fingerprint([eid,kind,at,evidence])
  db.execute('INSERT OR IGNORE INTO institutional_target_updates VALUES(?,?,?,?,?)',
   (uid,eid,utc(at).isoformat(),kind,store.encode(evidence)))
 return uid

def summary(path):
 if not path.exists():return {'status':'not_initialized'}
 with store.connect(path,readonly=True) as db:
  if not db.execute("SELECT 1 FROM sqlite_master WHERE name='institutional_targets'").fetchone():return {'status':'not_initialized'}
  lead_table=db.execute("SELECT 1 FROM sqlite_master WHERE name='institutional_research_leads'").fetchone()
  leads=[dict(r) for r in db.execute('SELECT state,reason,COUNT(*) n FROM institutional_research_leads GROUP BY state,reason')] if lead_table else []
  return {'status':'measured','leads':leads,'institutions':[dict(r) for r in db.execute('SELECT institution,status,COUNT(*) n FROM institutional_targets GROUP BY institution,status')],
   'outcomes':[dict(r) for r in db.execute('SELECT t.institution,u.kind,COUNT(DISTINCT u.target_id) n FROM institutional_target_updates u JOIN institutional_targets t ON t.id=u.target_id GROUP BY t.institution,u.kind')],
   'pending_horizons':[dict(r) for r in db.execute("SELECT institution,COUNT(*) n FROM institutional_targets WHERE json_extract(payload,'$.horizon_at') IS NULL GROUP BY institution")],
   'reliability':'Not calibrated; pending, revised and missing-coverage records retained in denominator'}


def audit_attributions(path):
 """Quarantine existing attribution mismatches without altering their original evidence."""
 initialize(path);rejected=[]
 normalize_name=lambda name:re.sub(r'[^a-z0-9]','',name.casefold())
 with store.connect(path,readonly=True) as db:
  rows=db.execute("SELECT id,payload FROM institutional_targets WHERE status!='quarantined_attribution' LIMIT 5000").fetchall()
 for row in rows:
  target=json.loads(row['payload'])
  original=bi.read_source(path,target['source_id'])
  metadata=original.get('metadata') or {}
  if isinstance(metadata,str):metadata=json.loads(metadata)
  expected=metadata.get('institution_as_reported')
  if not expected or normalize_name(target['institution'])==normalize_name(expected):continue
  evidence={'reason':'Extracted institution conflicts with publisher attribution',
   'extracted_institution':target['institution'],'publisher_attribution':expected,
   'source_id':target['source_id'],'source_sha256':original['sha256']}
  uid=store.fingerprint([row['id'],'attribution_rejected',evidence])
  with store.connect(path) as db:
   db.execute("UPDATE institutional_targets SET status='quarantined_attribution' WHERE id=?",(row['id'],))
   db.execute('INSERT OR IGNORE INTO institutional_target_updates VALUES(?,?,?,?,?)',
    (uid,row['id'],store.stamp(),'attribution_rejected',store.encode(evidence)))
  rejected.append({'id':row['id'],**evidence})
 return rejected
