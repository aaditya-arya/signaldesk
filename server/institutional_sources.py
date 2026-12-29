"""Public institutional report discovery, independent of incoming news feeds."""
import json,re,time
from datetime import datetime,timezone
from urllib.parse import urljoin,urlsplit
from zoneinfo import ZoneInfo
from bs4 import BeautifulSoup
from . import research_store as store,institutional_research as ir
INDEX='https://economictimes.indiatimes.com/markets/stock-recos/newrecos/all?filter=2369'
IST=ZoneInfo('Asia/Kolkata')

def cards(raw):
 soup=BeautifulSoup(raw,'html.parser');found={}
 for heading in soup.find_all(['h2','h3']):
  node=heading
  for _ in range(8):
   if node.parent is None:break
   node=node.parent
   text=node.get_text(' ',strip=True)
   links=[a for a in node.find_all('a',href=True) if a.get_text(' ',strip=True).casefold()=='view report']
   if len(links)!=1 or 'Brokerage:' not in text or 'Call Date:' not in text:continue
   date=re.search(r'Call Date:\s*([A-Za-z]{3}\s+\d{1,2},\s*\d{4})',text)
   target=re.search(r'\bTarget\s+([\d,]+(?:\.\d+)?)',text)
   broker=re.search(r'Brokerage:\s*(.+)$',text)
   if not date or not target or not broker:break
   try:day=datetime.strptime(date[1],'%b %d, %Y').date()
   except ValueError:break
   url=urljoin(INDEX,links[0]['href'])
   if urlsplit(url).scheme!='https' or urlsplit(url).hostname not in ('img.etimg.com','economictimes.indiatimes.com'):break
   recommendation=re.search(r'\b(Buy|Sell|Hold|Neutral)\s+Call Date:',text,re.I)
   record={'company_name':heading.get_text(' ',strip=True),'report_url':url,
    'recommendation_as_reported':recommendation[1] if recommendation else None,
    'publication_date':day.isoformat(),'institution_as_reported':broker[1].strip(),
    'target_as_reported':target[1],'source_quote':text,'index_url':INDEX,
    'publication_time_status':'date_only_exact_time_unknown'}
   record['id']=store.fingerprint([url,record['publication_date']])
   found[record['id']]=record
   break
 return list(found.values())

def initialize(path):
 ir.initialize(path)
 with store.connect(path) as db:
  db.execute("""CREATE TABLE IF NOT EXISTS institutional_research_leads(
   id TEXT PRIMARY KEY,discovered_at TEXT,state TEXT,reason TEXT,payload TEXT)""")

def collect(service,*,force=False):
 from .live_paper import controls,get,put,queue
 from .public_research import PublicResearch
 from . import product,business_intelligence as bi
 if not controls(service.path)['collectors']:return
 previous=get(service.path,'institutional_source',{})
 if not force and previous.get('next_attempt_epoch',0)>time.time():return
 initialize(service.research_path);now=datetime.now(timezone.utc)
 # Source request budget is independent of generative model capacity.
 state={'last_attempt_at':now.isoformat(),'next_attempt_epoch':time.time()+900,'source_url':INDEX}
 try:
  acq=PublicResearch(service.research_path,max_requests=3)
  raw,ctype=acq.fetch(INDEX)
  sid='institutional-index-'+store.fingerprint(raw)[:24]
  sid=store.acquired_source(service.research_path,sid,'institutional_public_index',INDEX,raw,
   {'collected_at':now.isoformat(),'publication_time_status':'individual_report_date_only'},ctype or 'text/html')
  leads=cards(raw);acquired=0;fresh=0;unresolved=0
  with store.connect(service.research_path) as db:
   for lead in leads:
    db.execute('INSERT OR IGNORE INTO institutional_research_leads VALUES(?,?,?,?,?)',
     (lead['id'],now.isoformat(),'discovered','public_index_lead_not_original_research',store.encode({**lead,'index_source_id':sid})))
  for lead in leads:
   age=(now.astimezone(IST).date()-datetime.fromisoformat(lead['publication_date']).date()).days
   if not 0<=age<=3:continue
   fresh+=1
   with store.connect(service.research_path,readonly=True) as db:
    saved=db.execute('SELECT state FROM institutional_research_leads WHERE id=?',(lead['id'],)).fetchone()
   if saved and saved[0] not in ('discovered','report_unavailable'):continue
   _ALIASES = {
    'hcl tech': 'HCL Technologies Limited', 'ril': 'Reliance Industries Limited',
    'interglobe': 'InterGlobe Aviation Limited', 'grasim inds.': 'Grasim Industries Limited',
    'grasim inds': 'Grasim Industries Limited', 'l&t': 'Larsen & Toubro Limited',
    'm&m': 'Mahindra & Mahindra Limited', 'sbi': 'State Bank of India',
    'adani ent.': 'Adani Enterprises Limited', 'adani ent': 'Adani Enterprises Limited',
    'adani ports sez': 'Adani Ports and Special Economic Zone Limited',
    'tata consumer': 'Tata Consumer Products Limited',
   }
   lookup_name = _ALIASES.get(lead['company_name'].strip().lower(), lead['company_name'])
   identity=product.resolve_identity({'title':lookup_name})
   if not identity:
    unresolved+=1
    with store.connect(service.research_path) as db:
     db.execute("UPDATE institutional_research_leads SET state='identity_unresolved',reason='Exact official security-directory match missing' WHERE id=?",(lead['id'],))
    continue
   # Retain the index's attributed numeric target even if the linked report is unavailable.
   # Indian NSE/BSE equity identity supplies the INR denomination; the basis is explicit.
   bound=datetime.fromisoformat(lead['publication_date']).replace(tzinfo=IST).astimezone(timezone.utc).isoformat()
   try:
    index_pack=bi.source_pack(bi.read_source(service.research_path,sid),bound,max_pages=8,max_chars=24000)
    index_pack.update(publication_basis='publisher_date_only_lower_bound',
     original_published_at=None,publication_date=lead['publication_date'],
     source_authority='publisher_index_attribution_not_original_report',
     original_report_url=lead['report_url'],
     currency_basis='INR_from_verified_NSE_BSE_equity_identity_and_Indian_index_scope')
    ir.retain(service.research_path,{
     'institution':lead['institution_as_reported'],
     'revised_target':float(lead['target_as_reported'].replace(',','')),
     'currency':'INR','revised_recommendation':lead.get('recommendation_as_reported'),'source_quote':lead['source_quote']},
     identity=identity,pack=index_pack,now=now)
   except Exception as exc:
    with store.connect(service.research_path) as db:
     db.execute("UPDATE institutional_research_leads SET reason=? WHERE id=?",
      ('Index target not retained: '+type(exc).__name__+': '+str(exc)[:160],lead['id']))
   if acq.requests>=acq.max_requests:continue
   try:
    content,report_type=acq.fetch(lead['report_url'])
    if not content.startswith(b'%PDF'):raise ValueError('Original report link did not return a PDF')
    rid='institutional-report-'+store.fingerprint(content)[:24]
    # Date is a lower bound for internal ordering; exact publication time stays unknown.
    bound=datetime.fromisoformat(lead['publication_date']).replace(tzinfo=IST).astimezone(timezone.utc).isoformat()
    rid=store.acquired_source(service.research_path,rid,'institutional_original_report_via_publisher',lead['report_url'],content,
     {'publication_date':lead['publication_date'],'original_published_at':None,
      'publication_basis':'publisher_date_only_lower_bound','collected_at':now.isoformat(),
      'index_source_id':sid,'institution_as_reported':lead['institution_as_reported']},'application/pdf')
    pack=bi.source_pack(bi.read_source(service.research_path,rid),bound,max_pages=6,max_chars=18000)
    pack['publication_basis']='publisher_date_only_lower_bound'
    pack['original_published_at']=None;pack['publication_date']=lead['publication_date']
    event={**lead,'id':lead['id'],'title':lead['company_name']+' institutional research',
     'description':lead['institution_as_reported']+' target '+lead['target_as_reported'],
     'url':lead['report_url'],'published_at':bound,'original_published_at':None,
     'publication_basis':'publisher_date_only_lower_bound','acquired_at':now.isoformat(),
     'security_identity':identity,'document_source_id':rid,'provider':'institutional_public_index'}
    with store.connect(service.path) as db:
     db.execute('INSERT OR IGNORE INTO live_news VALUES(?,?,?,?,?,?)',
      (event['id'],event['provider'],bound,now.isoformat(),'institutional_research_source_acquired',store.encode(event)))
    queue(service.path,event['id'],'institutional',payload={'pack':pack})
    with store.connect(service.research_path) as db:
     db.execute("UPDATE institutional_research_leads SET state='report_acquired',reason='Original report retained; extraction queued',payload=? WHERE id=?",
      (store.encode({**lead,'source_id':rid,'index_source_id':sid}),lead['id']))
    acquired+=1
   except Exception as exc:
    with store.connect(service.research_path) as db:
     db.execute("UPDATE institutional_research_leads SET state='report_unavailable',reason=? WHERE id=?",(type(exc).__name__+': '+str(exc)[:180],lead['id']))
  state.update(status='acquired_index',last_success_at=now.isoformat(),reports_discovered=len(leads),
   recent_leads=fresh,reports_acquired=acquired,identities_unresolved=unresolved,
   missing_evidence=['Exact report publication times unavailable on index; never replaced with acquisition time'])
 except Exception as exc:
  state.update(status='source_unavailable',failure_category=type(exc).__name__,reason=str(exc)[:200],
   last_success_at=previous.get('last_success_at'))
 put(service.path,'institutional_source',state)
