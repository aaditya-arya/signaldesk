"""Read-only, bounded current production evidence; never reads credentials."""
import hashlib,json,sqlite3
from datetime import datetime,timedelta,timezone
from pathlib import Path
ROOT=Path('/opt/signaldesk')
NOW=datetime.now(timezone.utc)
CUTOFF=(NOW-timedelta(hours=48)).isoformat()
def inspect(relative):
 p=ROOT/relative
 if not p.is_file(): return {'missing':True}
 out={}
 with sqlite3.connect(p.as_uri()+'?mode=ro',uri=True,timeout=5) as db:
  db.row_factory=sqlite3.Row
  tables=[r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
  for t in tables:
   if not any(s in t for s in ('news','jobs','alert','deliver','assess','analys','forecast','context_versions','calls','securities','theses','facts','quote','screen')) or not t.replace('_','').isalnum(): continue
   cols=[r[1] for r in db.execute(f'PRAGMA table_info("{t}")')]
   item={'columns':cols,'count':db.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]}
   tc=next((c for c in ('acquired_at','created_at','assessed_at','at','public_at','published_at','issued_at','quoted_at','opened_at') if c in cols),None)
   where,args=('',[])
   if tc:
    where=f' WHERE "{tc}">=?';args=[NOW.timestamp()-172800 if t=='calls' else CUTOFF]
    item['last_48h']=db.execute(f'SELECT COUNT(*) FROM "{t}"{where}',args).fetchone()[0]
   for g in ('status','state','provider','stage','exchange','asset','model','reason'):
    if g in cols:item['by_'+g]=[dict(r) for r in db.execute(f'SELECT "{g}",COUNT(*) n FROM "{t}"{where} GROUP BY "{g}" ORDER BY n DESC LIMIT 30',args)]
   n=100 if t in ('live_news','live_jobs','live_alerts','live_delivery_log','commodity_alert_ledger') else 15
   if t=='securities':n=0
   selected=','.join('"'+c+'"' for c in cols if c not in ('content','request','response','raw','embedding','vector'))
   item['recent']=[dict(r) for r in db.execute(f'SELECT {selected} FROM "{t}"{where} ORDER BY rowid DESC LIMIT ?',args+[n])]
   for r in item['recent']:
    for k,v in list(r.items()):
     if isinstance(v,str) and k in ('payload','result','frozen_payload'):
      try:r[k]=json.loads(v)
      except ValueError:r[k]=v[:12000]
   out[t]=item
  if 'live_state' in tables:out['selected_state']={r[0]:json.loads(r[1]) for r in db.execute("SELECT key,payload FROM live_state WHERE key IN ('controls','market','commodity_ai_error','telegram_delivery_capacity') OR key LIKE 'source:%'")}
  if 'commodity_source_state' in tables:out['ai_state']={r[0]:json.loads(r[1]) for r in db.execute("SELECT key,payload FROM commodity_source_state WHERE key LIKE 'commodity_ai:%'")}
 return out
files=('live_paper','commodity_ai','news_importance','screening','public_research','business_intelligence','research_theses','commodity_market')
out={'observed_at':NOW.isoformat(),'cutoff':CUTOFF,'hashes':{f:hashlib.sha256((ROOT/'server'/f'{f}.py').read_bytes()).hexdigest() for f in files if (ROOT/'server'/f'{f}.py').is_file()}}
for p in ('runtime/live-paper.sqlite3','runtime/commodity.sqlite3','runtime/market.sqlite3','runtime/historical/epc.sqlite3','runtime/intelligence-memory.sqlite3','runtime/inference/gemini/router.sqlite3'):
 try:out[p]=inspect(p)
 except Exception as e:out[p]={'error_type':type(e).__name__,'error':str(e)[:250]}
print(json.dumps(out,default=str))
