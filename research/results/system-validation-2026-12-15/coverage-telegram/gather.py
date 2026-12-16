import json,sqlite3,hashlib,re
from pathlib import Path
from datetime import datetime,timezone
from collections import Counter
ROOT=Path.cwd();OUT=ROOT/'research/results/system-validation-2026-12-15/coverage-telegram'
def db(path):
 c=sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True);c.row_factory=sqlite3.Row;return c
def save(name,value):
 (OUT/name).write_text(json.dumps(value,indent=2,ensure_ascii=False),encoding='utf-8')
market=db('runtime/market.sqlite3');live=db('runtime/live-paper.sqlite3');research=db('runtime/historical/epc.sqlite3')
capstate=json.loads(market.execute("SELECT payload FROM product_state WHERE key='market_cap_universe'").fetchone()[0]);capstate.pop('unmatched_companies',None)
period=market.execute('SELECT MAX(period_end) FROM market_cap_observations').fetchone()[0]
caps={r['isin']:json.loads(r['payload']) for r in market.execute('SELECT isin,payload FROM market_cap_observations WHERE period_end=?',(period,))}
eligible={k:v for k,v in caps.items() if v['average_market_cap_cr']>=1000}
securities=[dict(r) for r in market.execute("SELECT isin,ticker,exchange,name FROM securities WHERE status='current'")]
byisin={};byid={}
for r in securities:
 byisin.setdefault(r['isin'],[]).append(r)
 for k in [r['isin'],r['ticker']]:byid[k]=r['isin']
u=json.loads(Path('research/universe.json').read_text())['companies']
for c in u:
 if c.get('isin'):byid[c['id']]=c['isin']
 else:
  for r in securities:
   if c.get('symbol','').removesuffix('-EQ')==r['ticker']:byid[c['id']]=r['isin'];break
news=[json.loads(r[0]) for r in live.execute('SELECT payload FROM live_news')]
newsis={e.get('security_identity',{}).get('isin') for e in news}
docis={e.get('security_identity',{}).get('isin') for e in news if e.get('document_source_id')}
facts=[(r['company'],json.loads(r['payload'])) for r in research.execute('SELECT company,payload FROM research_facts')]
finis={byid[c] for c,f in facts if c in byid}
rev={byid[c] for c,f in facts if c in byid and f.get('metric')=='annual_revenue_cr'}
histis={byid[r[0]] for r in research.execute('SELECT DISTINCT company FROM research_events') if r[0] in byid}
for file in ['runtime/historical/catalysts.sqlite3','research/results/live-learning/general-catalysts.sqlite3']:
 if Path(file).is_file():
  h=db(file)
  for r in h.execute('SELECT DISTINCT company FROM catalyst_index') if h.execute("SELECT 1 FROM sqlite_master WHERE name='catalyst_index'").fetchone() else []:
   if r[0] in byid:histis.add(byid[r[0]])
  for r in h.execute("SELECT DISTINCT json_extract(payload,'$.company_id') FROM catalyst_records"):
   if r[0] in byid:histis.add(byid[r[0]])
  h.close()
summary={'as_of':datetime.now(timezone.utc).isoformat(),'market_cap_baseline':capstate,'eligible_dated_average':len(eligible),
 'directory_matches_now':len(set(eligible)&set(byisin)),'companies_with_observed_intake':len(set(eligible)&newsis),
 'companies_with_documents':len(set(eligible)&docis),'companies_with_retained_financial_facts':len(set(eligible)&finis),
 'companies_with_retained_annual_revenue':len(set(eligible)&rev),'companies_with_retained_historical_records_or_index_candidates':len(set(eligible)&histis),
 'current_cap_universe_count':None,'individual_company_news_access_proven':None,
 'directory_unique_isins':len(byisin),'financial_context_qualifier':'Retained facts are a presence measure. Financial freshness/scope at each event still requires individual eligibility checks.',
 'history_qualifier':'Includes raw index candidates, not necessarily eligible comparable events.'}
save('coverage.json',summary)
save('eligible-company-evidence.json',[{**row,'directory_match':isin in byisin,'retained_news':isin in newsis,'document':isin in docis,'financial_fact':isin in finis,'annual_revenue':isin in rev,'historical_record_or_candidate':isin in histis} for isin,row in eligible.items()])
receipts=[dict(r) for r in live.execute("""SELECT l.id AS receipt_id,l.at,l.payload AS receipt,a.id AS alert_id,a.event_id,a.level,a.payload AS alert,n.payload AS event
 FROM live_delivery_log l JOIN live_alerts a ON a.id=l.alert_id LEFT JOIN live_news n ON n.id=a.event_id
 WHERE l.status='sent' AND a.level>0 ORDER BY l.id DESC LIMIT 25""")]
for row in receipts:
 for field in ['receipt','alert','event']:row[field]=json.loads(row[field]) if row[field] else None
save('telegram-receipts.json',receipts)
print(json.dumps(summary,indent=2))
print('Telegram review sample',len(receipts),'all sent',live.execute("SELECT COUNT(*) FROM live_delivery_log WHERE status='sent'").fetchone()[0])
for r in receipts:
 a=r['alert'];e=r['event'] or {};g=a.get('importance') or {}
 print(r['receipt_id'],r['at'],g.get('issuer',{}).get('ticker'),g.get('event_type'),g.get('what_happened','')[:110])
