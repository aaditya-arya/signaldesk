"""Market-wide product views over retained sources. Imports start no workers.

The security directory, available quotes, financial knowledge and learning cohort
are different coverages. No quote or corporate event is invented when absent.
"""
import csv
import io
import json
import re
import sqlite3
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from . import business_intelligence as bi, research_store as store
from .public_research import utc

ROOT=bi.ROOT
DB=ROOT/'runtime/market.sqlite3'
LIVE=ROOT/'runtime/live-paper.sqlite3'
IST=ZoneInfo('Asia/Kolkata')
SOURCES={
 'nse_equities':'https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv',
 'nse_sme':'https://nsearchives.nseindia.com/emerge/corporates/content/SME_EQUITY_L.csv',
 'nse_symbolchange':'https://nsearchives.nseindia.com/content/equities/symbolchange.csv',
 'nse_namechange':'https://nsearchives.nseindia.com/content/equities/namechange.csv',
 'master_fresh':'https://margincalculator.angelone.in/OpenAPI_File/files/OpenAPIScripMaster.json',
 'nse_meetings':'https://www.nseindia.in/api/corporate-board-meetings?index=equities',
 'nse_actions_future':'https://www.nseindia.in/api/corporates-corporateActions?index=equities',
}


def initialize(path=DB):
    with store.connect(path) as db:
        db.execute('PRAGMA journal_mode=WAL')
        db.executescript('''
        CREATE TABLE IF NOT EXISTS product_sources(kind TEXT PRIMARY KEY,acquired_at TEXT,url TEXT,sha256 TEXT,payload TEXT);
        CREATE TABLE IF NOT EXISTS product_artifacts(sha256 TEXT PRIMARY KEY,content BLOB);
        CREATE TABLE IF NOT EXISTS securities(id TEXT PRIMARY KEY,exchange TEXT,ticker TEXT,isin TEXT,name TEXT,token TEXT,series TEXT,status TEXT,payload TEXT);
        CREATE INDEX IF NOT EXISTS securities_name ON securities(name);
        CREATE INDEX IF NOT EXISTS securities_isin ON securities(isin);
        CREATE TABLE IF NOT EXISTS security_aliases(alias_norm TEXT PRIMARY KEY,isin TEXT NOT NULL,alias_raw TEXT,effective_date TEXT,basis TEXT,source_url TEXT);
        CREATE TABLE IF NOT EXISTS corporate_calendar(id TEXT PRIMARY KEY,company_key TEXT,event_date TEXT,kind TEXT,payload TEXT);
        CREATE TABLE IF NOT EXISTS market_cap_observations(isin TEXT,period_end TEXT,source_sha256 TEXT,payload TEXT,PRIMARY KEY(isin,period_end,source_sha256));
        CREATE TABLE IF NOT EXISTS market_quotes(id TEXT PRIMARY KEY,company_key TEXT,quoted_at TEXT,acquired_at TEXT,payload TEXT);
        CREATE TABLE IF NOT EXISTS market_quote_samples(id TEXT,quoted_at TEXT,value REAL,PRIMARY KEY(id,quoted_at));
        CREATE TABLE IF NOT EXISTS product_state(key TEXT PRIMARY KEY,payload TEXT);
        ''')


def state(key,value=None,path=DB):
    with store.connect(path) as db:
        if value is not None:db.execute('INSERT OR REPLACE INTO product_state VALUES(?,?)',(key,store.encode(value)))
        row=db.execute('SELECT payload FROM product_state WHERE key=?',(key,)).fetchone()
    return json.loads(row[0]) if row else {}


def retain(kind,url,raw,*,acquired_at=None,path=DB):
    sha=store.fingerprint(raw);at=acquired_at or store.stamp()
    with store.connect(path) as db:
        db.execute('INSERT OR IGNORE INTO product_artifacts VALUES(?,?)',(sha,raw))
        db.execute('INSERT OR REPLACE INTO product_sources VALUES(?,?,?,?,?)',(kind,at,url,sha,store.encode({'status':'acquired','bytes':len(raw)})))
    return sha


def fetch(url,maximum=80000000):
    with urlopen(Request(url,headers={'User-Agent':'SignalDesk/1.0 (financial-research-client)','Accept':'application/json,text/csv,*/*;q=0.8'}),timeout=25) as response:
        if response.url.split('/')[2]!=url.split('/')[2]:raise ValueError('Unexpected source redirect; review required')
        raw=response.read(maximum+1)
    if len(raw)>maximum:raise ValueError('Source size bound exceeded')
    return raw


def csv_rows(raw):
    return [{k.strip().replace('_',' '):v.strip() for k,v in r.items() if k} for r in csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))]


def validate_source(kind,raw):
    """Reject HTML/error bodies before replacing the last valid snapshot."""
    if kind in ('master_fresh','nse_meetings','nse_actions_future'):
        rows=json.loads(raw)
        if not isinstance(rows,list) or any(not isinstance(r,dict) for r in rows):raise ValueError('Unexpected source schema')
        required={'master_fresh':{'exch_seg','symbol','token'},'nse_meetings':{'bm_symbol','bm_date'},'nse_actions_future':{'symbol','exDate'}}[kind]
        if kind=='master_fresh' and not rows:raise ValueError('Empty instrument master')
        if rows and not required.issubset(rows[0]):raise ValueError('Required source fields absent')
    else:
        rows=csv_rows(raw)
        if kind=='nse_symbolchange':required={'NAME OF THE COMPANY','OLD SYMBOL','NEW SYMBOL'}
        elif kind=='nse_namechange':required={'SYMBOL','OLD NAME OF THE COMPANY','NEW NAME OF THE COMPANY'}
        else:required={'FinInstrmTp','ISIN','FinInstrmId'} if kind=='bse_equity_bhavcopy' else {'SYMBOL','NAME OF COMPANY','ISIN NUMBER'}
        if not rows or not required.issubset(rows[0]):raise ValueError('Invalid official security CSV')
    return raw


def normalize(name):
    s=str(name or '').replace('&',' and ').casefold()
    s=re.sub(r'^the\s+','',s.strip())
    s=re.sub(r'\s*-\s*\$\s*$','',s)
    s=re.sub(r'\b(?:private\s+limited|pvt\.?\s*ltd\.?|limited|ltd\.?|corporation|corp\.?)\b','',s)
    return re.sub('[^a-z0-9]','',s)


def _relax(name):
    s=str(name or '').replace('&',' and ')
    s=re.sub(r'\(\s*india\s*\)','',s,flags=re.I)
    s=re.sub(r'^the\s+','',s.strip(),flags=re.I)
    s=re.sub(r'\s*-\s*\$\s*$','',s)
    s=re.sub(r'\b(?:india|private|pvt\.?|limited|ltd\.?|corporation|corp\.?)\b','',s,flags=re.I)
    return re.sub('[^a-z0-9]','',s.casefold())


def _name_words(name):
    s=str(name or '').replace('&',' and ').casefold()
    s=re.sub(r'^the\s+','',s.strip())
    s=re.sub(r'\b(?:private|pvt|limited|ltd|india|indian|the|of|and|for|co|corp|corporation|holdings|inc|llp|plc)\b',' ',s)
    return [w for w in re.findall(r'[a-z0-9]{2,}',s) if not w.isdigit()]


def build_aliases(*,path=DB):
    initialize(path);added=0
    with store.connect(path,readonly=True) as db:
        sources=[dict(r) for r in db.execute("SELECT s.*,a.content FROM product_sources s JOIN product_artifacts a USING(sha256) WHERE kind IN ('nse_symbolchange','nse_namechange')")]
        by_ticker={r['ticker']:r['isin'] for r in db.execute("SELECT ticker,isin FROM securities WHERE exchange='NSE' AND status='current'")}
        all_tickers={r[0] for r in db.execute("SELECT ticker FROM securities WHERE status='current'")}
    aliases={}
    for source in sources:
        for item in csv_rows(source['content']):
            if source['kind']=='nse_symbolchange':
                new_sym=item.get('NEW SYMBOL','').strip().upper();old_sym=item.get('OLD SYMBOL','').strip().upper()
                isin=by_ticker.get(new_sym)
                if isin and old_sym and old_sym not in all_tickers:
                    aliases[old_sym.casefold()]=(isin,old_sym,date(item.get('EFFECTIVE DATE','')),'nse_symbolchange',source['url'])
            elif source['kind']=='nse_namechange':
                sym=item.get('SYMBOL','').strip().upper();old_name=item.get('OLD NAME OF THE COMPANY','').strip()
                isin=by_ticker.get(sym)
                key=normalize(old_name)
                if isin and key:
                    aliases[key]=(isin,old_name,date(item.get('EFFECTIVE DATE','')),'nse_namechange',source['url'])
    with store.connect(path) as db:
        for k,(isin,raw,eff,basis,url) in aliases.items():
            db.execute('INSERT OR REPLACE INTO security_aliases VALUES(?,?,?,?,?,?)',(k,isin,raw,eff,basis,url))
            added+=1
    return {'aliases':added}


def build_directory(master,*,path=DB):
    initialize(path);lookup={}
    for row in master:
        if row.get('exch_seg') in ('NSE','BSE') and not row.get('instrumenttype'):
            lookup[(row['exch_seg'],row['symbol'])]=str(row['token'])
    rows=[]
    with store.connect(path,readonly=True) as db:
        sources=[dict(r) for r in db.execute("SELECT s.*,a.content FROM product_sources s JOIN product_artifacts a USING(sha256) WHERE kind IN ('nse_equities','nse_sme','bse_equity_bhavcopy')")]
    for source in sources:
        for item in csv_rows(source['content']):
            bse=source['kind']=='bse_equity_bhavcopy'
            if bse:
                # UDiFF STK is a traded equity security, not the whole BSE list.
                if item.get('FinInstrmTp')!='STK':continue
                ticker=item.get('TckrSymb','');isin=item.get('ISIN','');name=item.get('FinInstrmNm','')
                exchange_code=item.get('FinInstrmId');series=item.get('SctySrs','')
                mapped=lookup.get(('BSE',ticker));token=mapped if mapped==exchange_code else None
                if not isin.startswith('INE'):continue
            else:
                ticker=item.get('SYMBOL','');isin=item.get('ISIN NUMBER','');name=item.get('NAME OF COMPANY','');series=item.get('SERIES','EQ')
                token=lookup.get(('NSE',ticker+'-'+series))
            if not ticker or not re.fullmatch(r'IN[A-Z0-9]{10}',isin):continue
            exchange='BSE' if bse else 'NSE';sid=exchange+':'+(str(exchange_code) if bse else ticker+':'+series)
            value={'id':sid,'company_key':isin,'exchange':exchange,'ticker':ticker,'isin':isin,'name':name,'token':token,'series':series,
              'segment':'SME' if source['kind']=='nse_sme' else 'mainboard_or_traded_equity',
              'identity_basis':source['kind'],'source_url':source['url'],'source_sha256':source['sha256'],'acquired_at':source['acquired_at'],
              'listing_status':'present_in_current_official_list' if not bse else 'traded_in_official_session_file',
              'historical_aliases_verified':False,'inactive_and_demerger_history':'not established by current snapshot'}
            rows.append(value)
    if not rows:raise ValueError('No valid official equity rows; existing directory retained')
    represented={r['exchange'] for r in rows}
    with store.connect(path) as db:
        for exchange in represented:db.execute("UPDATE securities SET status='not_in_latest_snapshot' WHERE exchange=?",(exchange,))
        for r in rows:db.execute('INSERT OR REPLACE INTO securities VALUES(?,?,?,?,?,?,?,?,?)',
            (r['id'],r['exchange'],r['ticker'],r['isin'],r['name'],r['token'],r['series'],'current',store.encode(r)))
    return {'official_equity_rows':len(rows),'current_isin_groups':len({r['isin'] for r in rows}),
            'by_exchange':dict(Counter(r['exchange'] for r in rows)),
            'broker_cash_candidates_checked':sum(1 for r in master if r.get('exch_seg') in ('NSE','BSE') and not r.get('instrumenttype')),
            'note':'ISIN groups are current security identities, not a historical demerger/issuer master. Broker cash rows alone are not admitted as verified equities.'}


def search(query='',*,limit=30,offset=0,path=DB):
    initialize(path);query=query.strip()[:120];pattern='%'+query.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%'
    clause="status='current' AND (name LIKE ? ESCAPE '\\' OR ticker LIKE ? ESCAPE '\\' OR isin LIKE ? ESCAPE '\\')"
    with store.connect(path,readonly=True) as db:
        total=db.execute('SELECT COUNT(DISTINCT isin) FROM securities WHERE '+clause,(pattern,)*3).fetchone()[0]
        keys=[r[0] for r in db.execute('SELECT isin FROM securities WHERE '+clause+' GROUP BY isin ORDER BY MIN(name) LIMIT ? OFFSET ?',(pattern,pattern,pattern,min(100,max(1,limit)),max(0,offset)))]
        items=[]
        for key in keys:
            listings=[json.loads(r[0]) for r in db.execute("SELECT payload FROM securities WHERE isin=? AND status='current' ORDER BY exchange",(key,))]
            primary=next((r for r in listings if r['exchange']=='NSE'),listings[0]);items.append({**primary,'listings':listings})
    return {'items':items,'total':total,'offset':offset,'query':query}


_IDENTITY_CACHE = {}


def _load_identity_index(path):
    p = Path(path)
    st = p.stat()
    key = str(p.resolve())
    sig = (st.st_mtime_ns, st.st_size)
    cached = _IDENTITY_CACHE.get(key)
    if cached and cached['sig'] == sig:
        return cached
    with store.connect(p, readonly=True) as db:
        rows = [json.loads(r[0]) for r in db.execute(
            "SELECT payload FROM securities WHERE status IN ('current','not_in_latest_snapshot') ORDER BY status='current' DESC, exchange='NSE' DESC, exchange, ticker"
        )]
        has_aliases = bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='security_aliases'").fetchone())
        alias_rows = {r['alias_norm']: dict(r) for r in db.execute('SELECT * FROM security_aliases')} if has_aliases else {}
    by_isin, by_ticker, by_bse_id, by_norm, by_relax, by_word, bse_long = {}, {}, {}, {}, {}, {}, []
    for r in rows:
        isin = r['isin']
        by_isin.setdefault(isin, []).append(r)
        by_ticker.setdefault(r['ticker'].upper(), []).append(r)
        by_bse_id.setdefault(r['id'], []).append(r)
        nk = normalize(r['name'])
        if nk:
            by_norm.setdefault(nk, []).append(r)
        rk = _relax(r['name'])
        if len(rk) >= 4:
            by_relax.setdefault(rk, []).append(r)
        words = _name_words(r['name'])
        if words:
            by_word.setdefault(words[0], []).append((words, r))
        if r['exchange'] == 'BSE' and len(r['name']) >= 28 and len(nk) >= 8:
            bse_long.append((nk, r))
    # Load optional auditable verified aliases (subsidiaries, divisions, brand aliases, REIT/InvIT managers)
    verified_aliases = {}
    alias_file = ROOT / 'research/verified_entity_aliases.json'
    if alias_file.is_file():
        try:
            for item in (json.loads(alias_file.read_text(encoding='utf-8')).get('aliases') or []):
                ak = normalize(item.get('alias') or '')
                if ak and item.get('parent_ticker'):
                    verified_aliases[ak] = item
        except (OSError, ValueError):
            pass
    idx = {
        'sig': sig, 'by_isin': by_isin, 'by_ticker': by_ticker, 'by_bse_id': by_bse_id,
        'by_norm': by_norm, 'by_relax': by_relax, 'by_word': by_word, 'bse_long': bse_long,
        'alias_rows': alias_rows, 'verified_aliases': verified_aliases,
    }
    _IDENTITY_CACHE[key] = idx
    return idx


def resolve_identity(event,*,path=DB):
    if not Path(path).exists():return None
    title=(event.get('title') or '').strip();desc=(event.get('description') or '').strip()
    # BSE index titles append the numeric scrip code to the issuer name.  The
    # downloaded BSE trading directory may be unavailable, but an exact
    # normalized name can still resolve to a sourced NSE/ISIN identity.
    suffix = None
    code = (event.get('ticker') or '').strip().upper()
    if event.get('provider') == 'bse':
        suffix=re.search(r'\s*\((\d{6})\)\s*$',title)
        if suffix and code and code != suffix[1]:
            return None
        if suffix and code == suffix[1]:
            title=title[:suffix.start()].strip()
    direct=re.sub(r'^Reserve Bank of India imposes monetary penalty on\s+','',title,flags=re.I).strip()
    direct_head=re.split(r'\s+(?:-|—|\||:)\s+',direct,maxsplit=1)[0].strip()
    idx=_load_identity_index(path)
    def pick(cands,extra=None):
        if not cands:return None
        current=[r for r in cands if r.get('status','current')=='current'] or cands
        isins={r['isin'] for r in current}
        if len(isins)!=1:return None
        r=next((x for x in current if x['exchange']=='NSE'),current[0])
        out={'name':r['name'],'ticker':r['ticker'],'company_key':r['isin'],'isin':r['isin'],
             'exchange':r['exchange'],'instrument_token':r['token'],'status':'official_security_directory',
             'source_url':r['source_url'],'source_sha256':r['source_sha256']}
        if r.get('status')=='not_in_latest_snapshot':
            out['listing_snapshot_note']='Retained official exchange ISIN absent from latest single-day UDiFF snapshot'
        if extra:out.update(extra)
        return out
    # 1. Explicit ISIN
    isin=event.get('isin')
    if not isin:
        m=re.search(r'\b(INE[A-Z0-9]{9})\b',title+' '+desc)
        if m:isin=m[1]
    if isin:
        hit=pick(idx['by_isin'].get(isin))
        if hit:return hit
    # 2. Explicit ticker or BSE scrip code
    code=(event.get('ticker') or '').strip().upper()
    if code:
        hit=pick((idx['by_ticker'].get(code) or [])+(idx['by_bse_id'].get(f'BSE:{code}') or []))
        if hit:return hit
    # 3. Standalone uppercase symbol in title or explicit (NSE/BSE/Symbol: X) tag
    if re.fullmatch(r'[A-Z][A-Z0-9&-]{1,19}',direct):
        hit=pick(idx['by_ticker'].get(direct))
        if hit:return hit
    tag=re.search(r'\((?:NSE|BSE|Symbol)\s*[:\-]\s*([A-Z][A-Z0-9&-]{1,19})\)',title+' '+desc)
    if tag:
        hit=pick(idx['by_ticker'].get(tag[1]))
        if hit:return hit
    # 3b. Parenthetical exact ticker e.g. "Bharat Electronics (BEL)" — verified with name word overlap!
    ptag=re.search(r'^([^()]{3,80})\(([A-Z][A-Z0-9&-]{1,15})\)\s*$',direct)
    if ptag:
        lead_words=set(_name_words(ptag[1]))
        cands=idx['by_ticker'].get(ptag[2]) or []
        hit=pick(cands,{'match_basis':'parenthetical_exact_ticker'})
        if hit and lead_words and (lead_words & set(_name_words(hit['name']))):
            return hit
    # 4. Exact normalized company name (NSE + BSE, ampersand-safe, leading-"The"-safe)
    for candidate in (direct,direct_head):
        key=normalize(candidate)
        if not key:continue
        hit=pick(idx['by_norm'].get(key))
        if hit:return hit
    # 5. Relaxed legal suffix / BSE 30-char truncated prefix match (only when unambiguous single ISIN)
    for candidate in (direct,direct_head):
        rkey=_relax(candidate);nkey=normalize(candidate)
        if len(rkey)<4:continue
        hit=pick(idx['by_relax'].get(rkey))
        if hit:return hit
        if len(nkey)>=8:
            hit=pick([r for nk,r in idx['bse_long'] if nkey.startswith(nk)])
            if hit:return hit
    # 5b. Unambiguous single-ISIN ordered word-prefix match (requires >=2 significant words)
    qwords=_name_words(direct_head)
    if len(qwords)>=2:
        matched=[]
        for cwords,r in idx['by_word'].get(qwords[0],()):
            if len(cwords)>=len(qwords) and cwords[:len(qwords)]==qwords:
                matched.append(r)
        hit=pick(matched,{'match_basis':'unambiguous_official_name_prefix'})
        if hit:return hit
    # 6. Official sourced historical rename / symbol-change alias
    alias_rows=idx['alias_rows']
    for k in (direct.casefold(),normalize(direct),normalize(direct_head)):
        if k in alias_rows:
            a=alias_rows[k]
            hit=pick(idx['by_isin'].get(a['isin']),{
                'matched_via_alias':a['alias_raw'],'alias_basis':a['basis'],
                'alias_effective_date':a['effective_date'],
                'rename_or_demerger_note':'Matched sourced historical rename/symbol change; verify pre/post-effective-date entity continuity.'})
            if hit:return hit
    # 6b. Verified sourced brand/subsidiary/manager alias map
    valiases=idx['verified_aliases']
    for k in (normalize(direct),normalize(direct_head)):
        if k in valiases:
            va=valiases[k]
            pt=str(va['parent_ticker']).strip().upper()
            cands=(idx['by_ticker'].get(pt) or [])+(idx['by_bse_id'].get(f'BSE:{pt}') or [])
            extra={'matched_via_alias':va['alias'],'alias_basis':va.get('basis'),
                   'match_basis':'verified_entity_alias',
                   'alias_relation':va.get('relation')}
            if va.get('relation') in ('subsidiary','division','unit','reit_manager','invit_manager','joint_venture','group_reference'):
                extra['via_subsidiary']=va['alias']
            hit=pick(cands,extra)
            if hit:return hit
    # The BSE corporate index itself supplies a name and scrip code even when
    # the separately downloaded security directory is unavailable. Keep this
    # lower-confidence identity distinct from a sourced ISIN or broker token.
    source_url = event.get('url') or ''
    host = (urlparse(source_url).hostname or '').lower()
    if (event.get('provider') == 'bse' and suffix and code == suffix[1]
            and host in ('bseindia.com', 'www.bseindia.com')
            and event.get('feed_source_sha256')):
        return {'name': title, 'ticker': code, 'company_key': f'BSE:{code}',
                'isin': None, 'exchange': 'BSE', 'instrument_token': None,
                'status': 'official_bse_index_identity_without_directory_match',
                'source_url': source_url,
                'source_sha256': event['feed_source_sha256']}
    return None


_GENERIC_PRODUCT_TERMS={'steel','iron','metal','metals','power','energy','india','indian','limited','ltd','company','industries','industrial','enterprise','enterprises','products','services','service','systems','system','solutions','global','group','corp','corporation','projects','infra','infrastructure','capital','finance','financial','holdings','agro','chemicals','chemical','pharma','pharmaceutical','engineering','technologies','technology','electronics','electric','electrical','auto','motors','consumer','retail','textiles','mills','trading','Exports','exports','imports','cold','rolled','flat','sheet','series','plant','unit'}


def discover_by_product_terms(text_or_terms,*,limit=2,path=DB):
    """Discover listed companies whose official directory name explicitly matches specialized multi-word or distinctive product terms."""
    if not Path(path).exists():return []
    raw=' '.join(text_or_terms) if isinstance(text_or_terms,(list,tuple,set)) else str(text_or_terms or '')
    words=[w.lower() for w in re.findall(r'[A-Za-z]{3,}',raw)]
    phrases=[];singles=[]
    for i in range(len(words)-1):
        a,b=words[i],words[i+1]
        if a not in _GENERIC_PRODUCT_TERMS or b not in _GENERIC_PRODUCT_TERMS:
            ph=f'{a} {b}'
            if not (a in _GENERIC_PRODUCT_TERMS and b in _GENERIC_PRODUCT_TERMS):
                phrases.append(ph)
    for w in words:
        if len(w)>=5 and w not in _GENERIC_PRODUCT_TERMS and w not in {'construction','manufacturing','equipment','scheme','domestic','imported','dumping','market','sector','prices','price','margin'}:
            singles.append(w)
    if not phrases and not singles:return []
    with store.connect(path,readonly=True) as db:
        rows=[json.loads(r[0]) for r in db.execute("SELECT payload FROM securities WHERE status='current' ORDER BY exchange='NSE' DESC,exchange,ticker")]
    by_isin={}
    for r in rows:
        nm_lower=' '+re.sub(r'[^a-z0-9]+',' ',r['name'].lower()).strip()+' '
        ph_hits=sum(1 for p in set(phrases) if f' {p} ' in nm_lower)
        s_hits=sum(1 for s in set(singles) if f' {s} ' in nm_lower)
        score=ph_hits*4+s_hits
        if score<=0:continue
        isin=r['isin']
        prev=by_isin.get(isin)
        if not prev or score>prev[0] or (score==prev[0] and r['exchange']=='NSE' and prev[1]['exchange']!='NSE'):
            by_isin[isin]=(score,r)
    ranked=sorted(by_isin.values(),key=lambda x:(-x[0],x[1]['exchange']!='NSE',x[1]['ticker']))
    return [{'ticker':r['ticker'],'name':r['name'],'isin':r['isin'],'company_key':r['isin'],'exchange':r['exchange'],
             'match_score':sc,'status':'official_security_directory_product_name_match'} for sc,r in ranked[:limit]]


def date(value):
    if not value or value=='-':return None
    for fmt in ('%d-%b-%Y','%d-%m-%Y','%Y-%m-%d'):
        try:return datetime.strptime(value,fmt).date().isoformat()
        except ValueError:pass
    return None


def build_calendar(*,path=DB):
    initialize(path);events={}
    with store.connect(path,readonly=True) as db:
        sources=[dict(r) for r in db.execute("SELECT s.*,a.content FROM product_sources s JOIN product_artifacts a USING(sha256) WHERE kind IN ('nse_meetings','nse_actions_future')")]
        known={r[0]:r[1] for r in db.execute("SELECT ticker,isin FROM securities WHERE exchange='NSE' AND status='current'")}
    for source in sources:
        rows=json.loads(source['content'])
        if not isinstance(rows,list):continue
        for row in rows:
            meeting=source['kind']=='nse_meetings';ticker=row.get('bm_symbol') if meeting else row.get('symbol')
            # Government interest payments and debt are not equity calendar events.
            if ticker not in known:continue
            day=date(row.get('bm_date') if meeting else row.get('exDate'))
            if not day:continue
            purpose=(row.get('bm_purpose') or row.get('subject') or '')
            description=row.get('bm_desc') or purpose
            kind=next((kind for pattern,kind in [(r'dividend','dividend_consideration' if meeting else 'dividend'),(r'financial results','results'),(r'bonus','bonus_consideration' if meeting else 'bonus'),(r'split','split'),(r'buy.?back','buyback'),(r'rights','rights'),(r'fund.?rais','fund_raising'),(r'annual general|\bagm\b','agm')] if re.search(pattern,purpose+' '+description,re.I)), 'board_meeting' if meeting else 'corporate_action')
            key=store.fingerprint([known[ticker],day,kind]);previous=events.get(key)
            value={'id':key,'company_key':known[ticker],'ticker':ticker,'name':row.get('sm_name') or row.get('comp') or ticker,
                'event_date':day,'kind':kind,'purpose':purpose,'description':description,
                'date_type':'meeting_date' if meeting else 'ex_date','record_date':None if meeting else date(row.get('recDate')),
                'announcement_at':row.get('bm_timestamp') if meeting else row.get('caBroadcastDate'),
                'payment_date':None,'dividend_amount':None,'source_url':row.get('attachment') or source['url'],
                'source_sha256':source['sha256'],'acquired_at':source['acquired_at'],'references':[],'status':'scheduled_not_completed'}
            if not meeting and kind=='dividend':
                amount=re.search(r'(?:Rs\.?|INR|₹)\s*([\d.]+)\s*(?:Per Share|per equity share)',purpose,re.I)
                if amount:value['dividend_amount']=float(amount[1])
            if previous:value['references']=previous['references']+[{'url':previous['source_url'],'purpose':previous['purpose']}]
            events[key]=value
    with store.connect(path) as db:
        # This is an upcoming snapshot, not evidence that removed events occurred.
        db.execute('DELETE FROM corporate_calendar')
        for e in events.values():db.execute('INSERT INTO corporate_calendar VALUES(?,?,?,?,?)',(e['id'],e['company_key'],e['event_date'],e['kind'],store.encode(e)))
    return {'events':len(events),'by_kind':dict(Counter(e['kind'] for e in events.values()))}


def calendar(*,company_key=None,start=None,end=None,path=DB):
    initialize(path);start=start or datetime.now(IST).date().isoformat()
    with store.connect(path,readonly=True) as db:
        rows=[json.loads(r[0]) for r in db.execute('SELECT payload FROM corporate_calendar WHERE event_date>=? ORDER BY event_date,company_key',(start,))]
    return [r for r in rows if (not company_key or r['company_key']==company_key) and (not end or r['event_date']<=end)]


def event_summary(e,job=None):
    imp=((job or {}).get('payload') or {}).get('importance') or e.get('importance') or {};fact=e.get('fast_fact') or {};analysis=((job or {}).get('payload') or {}).get('assessment',{}).get('analysis') or {}
    issuer=e.get('security_identity') or imp.get('issuer') or {};desc=re.sub(r'\s*\|SUBJECT:.*','',e.get('description',''),flags=re.I)
    category=(imp.get('event_type') if imp.get('event_type') not in (None,'unclassified') else None) or next((kind for pattern,kind in [(r'order|contract','order'),(r'acqui','acquisition'),(r'penalty|regulat|restriction','regulatory'),(r'litig|tax|gst','litigation'),(r'financial results','results'),(r'dividend','dividend'),(r'policy|investment|expenditure','policy'),(r'capacity|factory','capacity')] if re.search(pattern,e['title']+' '+desc,re.I)),'announcement')
    routine=imp.get('decision') in ('suppress','digest') or e.get('status','').startswith('filtered_')
    hypotheses=analysis.get('reasoning',{}).get('hypotheses',[])
    flagged=bool((analysis.get('financial_review') or {}).get('unsupported_or_overstated_claims'))
    reviewed=analysis.get('financial_review_status')=='completed' and not flagged
    useful=reviewed and any(h['direction'] not in ('negligible','undetermined') for h in hypotheses)
    directions={h['direction'] for h in hypotheses if h['direction'] not in ('negligible','undetermined')}
    direction=(next(iter(directions)) if len(directions)==1 else 'mixed' if directions else 'uncertain') if reviewed else imp.get('direction','uncertain')
    abstained=bool(analysis.get('reasoning',{}).get('abstention_reason')) or ((job or {}).get('state')=='completed' and not hypotheses)
    status='routine' if routine else 'material' if imp.get('decision')=='deliver' else 'hypothesis' if useful else 'critique_flagged' if flagged else 'pending_critique' if hypotheses and not reviewed else 'abstained' if abstained else 'retained_uncertain' if (job or {}).get('state')=='completed' else 'investigating' if e.get('document_source_id') else 'awaiting_document'
    return {**e,'importance':imp,'company_name':issuer.get('name') or e['title'],'ticker':issuer.get('ticker'),'company_key':issuer.get('company_key'),
        'headline':analysis.get('development',{}).get('title') or imp.get('what_happened') or (desc.split('. ')[0]+'.' if desc else e['title']),
        'category':category,'routine':routine,'research_status':status,'fundamental_direction':direction,
        'significance':imp.get('financial_materiality','undetermined'),'why_it_matters':imp.get('why_it_matters') or (hypotheses[0]['mechanism'] if hypotheses else ''),
        'risks':imp.get('risks') or (hypotheses[0]['counterarguments'] if hypotheses else []),'analysis':analysis or None,
        'investigation_reason':(job or {}).get('reason'),'hypotheses_count':len(hypotheses),'useful_hypothesis':useful,'abstained':abstained,
        'financial_facts':{k:fact[k] for k in ('order_value_cr','annual_revenue_cr','order_revenue_ratio_pct') if fact.get(k) is not None}}


def effective_jobs(jobs):
    selected={j['event_id']:j for j in jobs if j['stage']=='deep'}
    for j in jobs:
        if j['stage']=='resolution' and j['state']=='completed' and j['payload'].get('assessment'):
            selected[j['event_id']]=j
    return selected


def event_progress(event,jobs,item,settings,*,now=None,own_override=None,stage_pending=None,stage_durations=None):
    """Measured checkpoints, never a time-based invented completion percentage."""
    now=now or datetime.now(timezone.utc)
    own=own_override if own_override is not None else {j['stage']:j for j in jobs if j['event_id']==event['id']}
    correction=own.get('resolution');job=correction if correction and correction['state'] in ('pending','running','failed') else own.get('deep') or own.get('fast')
    payload=(job or {}).get('payload') or {};phase=payload.get('phase');state=(job or {}).get('state')
    status=item['research_status'];eta=None
    labels={'document':('Reading filing',1),'classification':('Identifying the development',2),'facts':('Extracting financial facts',2),
        'reasoning':('Analyzing business impact',3),'critique':('Reviewing financial evidence',4),
        'evidence_refresh':('Resolving missing evidence',4),'history':('Comparing historical developments',5)}
    text,step=labels.get(phase,('Queued for financial analysis',3 if event.get('document_source_id') else 1))
    elapsed=max(0,(now-utc(payload['started_at'])).total_seconds()) if payload.get('started_at') else None
    blockers=[]
    if not settings.get('research',True) and (job or {}).get('stage')!='fast' and state in ('pending','running'):
        text='Research paused';blockers=['Resume research through the existing operating controls.']
    elif state=='running':
        if (job or {}).get('lease',0)<now.timestamp():text='Interrupted work awaiting reclaim';blockers=['Worker lease expired; elapsed time is not an active completion estimate.']
        else:
            if stage_durations is not None:
                durations=stage_durations.get(job['stage'],[])
            else:
                durations=[]
                for j in jobs:
                    v=j['payload'];start=v.get('started_at');end=v.get('completed_at')
                    if j['stage']==job['stage'] and j['state']=='completed' and start and end:
                        durations.append(max(0,(utc(end)-utc(start)).total_seconds()))
                durations.sort()
            if len(durations)>=5 and elapsed is not None:
                high=durations[min(len(durations)-1,int(len(durations)*.9))]
                if high>elapsed:
                    eta={'low_seconds':max(0,durations[len(durations)//4]-elapsed),'high_seconds':high-elapsed,
                        'measured_n':len(durations),'basis':'Observed active-job duration range, excludes future quota and evidence waits; not a deadline'}
    elif state=='pending':
        text='Correction queued' if (job or {}).get('stage')=='resolution' else 'Waiting to investigate' if event.get('document_source_id') else 'Waiting for document'
        if (job or {}).get('due',0)>now.timestamp():text='Waiting for retry';blockers=[job.get('reason') or 'Provider or evidence retry scheduled.']
    elif state=='failed':
        failure=payload.get('failure') or {}
        labels={'citation_validation_failed':'Source citation rejected','invalid_schema':'Invalid model response',
            'missing_company_evidence':'Company evidence unavailable','unsupported_financial_reasoning':'Unsupported financial reasoning',
            'timeout':'Provider request timed out','transport_failure':'Provider connection failed'}
        text=labels.get(failure.get('kind'),'Evidence repair blocked' if (job or {}).get('stage')=='resolution' else 'Investigation blocked')
        blockers=[job.get('reason') or 'Bounded attempt failed; original evidence retained.']
    elif status=='critique_flagged':text='Evidence problems found';step=4
    elif status=='pending_critique':text='Financial review pending';step=4
    elif status in ('routine','abstained','hypothesis','material','retained_uncertain'):
        text={'routine':'Routine / retained','abstained':'Abstained: insufficient exposure','hypothesis':'Reviewed provisional hypothesis','material':'Alert eligible','retained_uncertain':'Narrow conclusion retained'}[status];step=5
    if status=='critique_flagged' and state!='running':
        blockers.extend((item.get('analysis',{}).get('financial_review') or {}).get('unsupported_or_overstated_claims',[])[:2])
    wait=max(0,(job or {}).get('due',0)-now.timestamp()) if state=='pending' else None
    queued_tasks=stage_pending.get((job or {}).get('stage'),0) if stage_pending is not None else sum(j['state']=='pending' and j['stage']==(job or {}).get('stage') for j in jobs)
    return {'label':text,'step':step,'steps':['Collected','Filing','Facts','Analysis','Review','Decision'],
        'phase':phase,'state':state or status,'elapsed_seconds':elapsed,'estimate':eta,
        'timing_note':None if eta else 'Completion time unavailable: too few relevant timings, unusually slow work, queue/provider waits or evidence gaps.',
        'retry_after_seconds':wait,'queued_tasks':queued_tasks,
        'blockers':blockers,'detail':payload.get('phase_detail'),'phase_history':payload.get('phase_history',[]),
        'correction_attempted':bool(correction),'correction_state':(correction or {}).get('state')}


def news(*,limit=100,offset=0,filter='all',query='',company_key=None,live_path=LIVE):
    if not Path(live_path).exists():return {'items':[],'total':0}
    with store.connect(live_path,readonly=True) as db:
        rows=[{**json.loads(r['payload']),'status':r['status']} for r in db.execute('SELECT payload,status FROM live_news ORDER BY published_at DESC')]
        jobs=[{**dict(r),'payload':json.loads(r['payload'])} for r in db.execute("SELECT * FROM live_jobs WHERE stage IN ('fast','deep','resolution')")]
        row=db.execute("SELECT payload FROM live_state WHERE key='controls'").fetchone();settings=json.loads(row[0]) if row else {}
    selected=effective_jobs(jobs)
    items=[]
    events={e['id']:e for e in rows}
    for e in rows:
        item=event_summary(e,selected.get(e['id']))
        if company_key and item['company_key']!=company_key:continue
        if query and query.casefold() not in (' '.join([item['company_name'],item['ticker'] or '',item['headline']])).casefold():continue
        if filter=='important' and (item['routine'] or item['research_status'] in ('abstained','awaiting_document')):continue
        if filter=='routine' and not item['routine']:continue
        if filter=='positive' and item['fundamental_direction']!='potentially_positive':continue
        if filter=='negative' and item['fundamental_direction'] not in ('potentially_negative','negative'):continue
        if filter=='policy' and item['provider'] not in ('pib','rbi'):continue
        if filter=='orders' and item['category'] not in ('order','order_win','order_cancellation'):continue
        if filter=='hypotheses' and not item['useful_hypothesis']:continue
        if filter=='critique' and item['research_status'] not in ('critique_flagged','pending_critique'):continue
        if filter=='abstentions' and not item['abstained']:continue
        if filter=='investigating' and item['research_status']!='investigating':continue
        items.append(item)
    page=items[max(0,offset):max(0,offset)+min(200,max(1,limit))]
    by_event={};stage_pending=Counter();stage_durations={}
    for j in jobs:
        by_event.setdefault(j['event_id'],{})[j['stage']]=j
        if j['state']=='pending':stage_pending[j['stage']]+=1
        elif j['state']=='completed':
            v=j['payload'];start=v.get('started_at');end=v.get('completed_at')
            if start and end:stage_durations.setdefault(j['stage'],[]).append(max(0,(utc(end)-utc(start)).total_seconds()))
    for durations in stage_durations.values():durations.sort()
    now=datetime.now(timezone.utc)
    for item in page:
        event=events[item['id']]
        item['progress']=event_progress(event,jobs,item,settings,now=now,own_override=by_event.get(event['id'],{}),stage_pending=stage_pending,stage_durations=stage_durations)
    return {'items':page,'total':len(items),'offset':offset}


_PIPELINE_CACHE={'at':0.0,'value':None}


def pipeline(*,live_path=LIVE):
    if not Path(live_path).exists():return {'collected':0,'stages':[]}
    use_cache=Path(live_path)==LIVE
    if use_cache and _PIPELINE_CACHE['value'] is not None and (time.monotonic()-_PIPELINE_CACHE['at'])<5.0:
        return _PIPELINE_CACHE['value']
    with store.connect(live_path,readonly=True) as db:
        news_rows=db.execute("""SELECT id, status, acquired_at,
            json_extract(payload,'$.document_source_id') IS NOT NULL AS has_doc,
            json_extract(payload,'$.fast_fact') IS NOT NULL AS has_fact,
            json_extract(payload,'$.security_identity') IS NOT NULL AS has_id,
            json_extract(payload,'$.importance.decision') AS imp_decision,
            json_extract(payload,'$.screen_status') AS screen_status
            FROM live_news""").fetchall()
        job_rows=db.execute("""SELECT event_id, stage, state,
            json_extract(payload,'$.completed_at') AS completed_at,
            json_extract(payload,'$.assessment.analysis_completed_at') AS analysis_completed_at,
            json_extract(payload,'$.assessment.decision') AS decision,
            json_extract(payload,'$.assessment') IS NOT NULL AS has_assessment,
            json_extract(payload,'$.assessment.analysis.financial_review_status') AS review_status,
            json_array_length(json_extract(payload,'$.assessment.analysis.reasoning.hypotheses')) AS hyp_n,
            json_array_length(json_extract(payload,'$.assessment.analysis.financial_review.unsupported_or_overstated_claims')) AS unsup_n
            FROM live_jobs WHERE stage IN ('fast','deep','resolution')""").fetchall()
    selected={}
    for j in job_rows:
        if j['stage']=='deep':selected[j['event_id']]=j
    for j in job_rows:
        if j['stage']=='resolution' and j['state']=='completed' and j['has_assessment']:
            selected[j['event_id']]=j
    collected=len(news_rows);documents=0;extracted_facts=0;identified_news=0;eligible=0
    useful=0;abstained=0;critique_flagged=0;pending_critique=0
    events_acq={}
    now=datetime.now(timezone.utc)
    ages=[]
    for r in news_rows:
        eid=r['id'];events_acq[eid]=r['acquired_at']
        if r['has_doc']:documents+=1
        if r['has_fact']:extracted_facts+=1
        if r['has_id']:identified_news+=1
        imp_dec=r['imp_decision']
        if imp_dec=='deliver':eligible+=1
        routine=(r['status'] in ('filtered_administrative','filtered_technical_commentary','duplicate_already_collected')
                 or r['screen_status'] in ('filtered_administrative','filtered_technical_commentary','duplicate_already_collected')
                 or imp_dec in ('suppress','digest'))
        j=selected.get(eid)
        if j and j['state'] in ('pending','running') and r['acquired_at']:
            ages.append(max(0,(now-utc(r['acquired_at'])).total_seconds()))
        hyp_n=j['hyp_n'] or 0 if j else 0
        reviewed=bool(j and j['review_status']=='completed')
        flagged=bool(j and (j['unsup_n'] or 0)>0)
        is_useful=bool(hyp_n and reviewed and not flagged)
        is_abstained=bool(j and j['decision']=='abstain')
        if is_useful:useful+=1
        if is_abstained:abstained+=1
        if not routine and imp_dec!='deliver' and not is_useful:
            if flagged:critique_flagged+=1
            elif hyp_n and not reviewed:pending_critique+=1
    completed_deep=0;pending_deep=0;completed_last_hour=0;corrections=Counter()
    latencies={}
    stage_secs={'fast':[],'deep':[]}
    for j in job_rows:
        st=j['stage'];state=j['state']
        if st=='resolution':corrections[state]+=1
        if st=='deep':
            if state=='completed':
                completed_deep+=1
                if j['analysis_completed_at'] and (now-utc(j['analysis_completed_at'])).total_seconds()<=3600:
                    completed_last_hour+=1
            elif state=='pending':
                pending_deep+=1
        if st in stage_secs and state=='completed':
            at=j['completed_at'] or j['analysis_completed_at']
            acq=events_acq.get(j['event_id'])
            if acq and at:
                stage_secs[st].append(max(0,(utc(at)-utc(acq)).total_seconds()))
    for st,seconds in stage_secs.items():
        ordered=sorted(seconds)
        latencies[st]={'measured_n':len(ordered),'median_seconds':ordered[len(ordered)//2] if ordered else None,
            'p95_seconds':ordered[min(len(ordered)-1,int(len(ordered)*.95))] if ordered else None}
    result={'collected':collected,'documents':documents,'extracted_facts':extracted_facts,'completed_investigations':completed_deep,
        'useful_hypotheses':useful,'abstentions':abstained,'critique_flagged':critique_flagged,'pending_critique':pending_critique,'selected_alerts':eligible,
        'identified_news':identified_news,'pending':pending_deep,
        'oldest_queue_seconds':max(ages) if ages else 0,'completed_last_hour':completed_last_hour,
        'latency':latencies,'useful_is_provisional_not_verified':True,
        'corrections':dict(corrections),
        'stages':[{'key':k,'label':label,'count':n} for k,label,n in [('collected','Collected',collected),('documents','Documents',documents),('facts','Facts extracted',extracted_facts),('investigations','Investigations completed',completed_deep),('useful','Reviewed hypotheses',useful),('alerts','Alert eligible',eligible)]]}
    if use_cache:
        _PIPELINE_CACHE.update(at=time.monotonic(),value=result)
    return result


def profile(company_key,*,path=DB):
    initialize(path)
    with store.connect(path,readonly=True) as db:
        listings=[json.loads(r[0]) for r in db.execute('SELECT payload FROM securities WHERE isin=? ORDER BY exchange',(company_key,))]
        quotes=[json.loads(r[0]) for r in db.execute('SELECT payload FROM market_quotes WHERE company_key=?',(company_key,))]
    if not listings:return None
    c=next((c for c in listings if c['exchange']=='NSE'),listings[0]);universe=json.loads((ROOT/'research/universe.json').read_text())['companies']
    research_id=next((r['id'] for r in universe if r['id']==c['ticker'] or normalize(r['name'])==normalize(c['name'])),None)
    financials=[];claims=[];comparables=[]
    if bi.DB.exists():
        with store.connect(bi.DB,readonly=True) as db:
            if research_id:financials=[json.loads(r[0]) for r in db.execute('SELECT payload FROM research_facts WHERE company=? ORDER BY public_at DESC',(research_id,))]
            claims=[json.loads(r[0]) for r in db.execute('SELECT payload FROM research_generated_claims WHERE company IN (?,?)',(research_id or c['ticker'],c['ticker']))]
        w=ROOT/'research/results/current/workbench.json'
        if w.exists():
            work=json.loads(w.read_text(encoding='utf-8'));comparables=[r for r in work.get('events',[]) if r.get('company')==research_id][:10]
    latest={}
    for f in financials:
        key=f['metric']+':'+f.get('basis','unknown')
        if key not in latest:latest[key]=f
    return {'company':c,'listings':listings,'quotes':quotes,'news':news(company_key=company_key,limit=30)['items'],
        'events':calendar(company_key=company_key,path=path),'financials':list(latest.values()),'business_claims':claims,
        'historical_events':comparables,'research_company_id':research_id,
        'business_description':next((r.get('object') for r in claims if r.get('relationship') in ('operates_in','manufactures')),None),
        'financial_status':'Historical sourced research; dates/scopes retained, not current independently verified financials' if financials else 'Not yet acquired',
        'competitors':[c for c in claims if c.get('relationship')=='competes_with']}


def overview(*,path=DB):
    initialize(path)
    with store.connect(path,readonly=True) as db:
        quotes=[json.loads(r[0]) for r in db.execute('SELECT payload FROM market_quotes')]
        companies=db.execute("SELECT COUNT(DISTINCT isin) FROM securities WHERE status='current'").fetchone()[0]
        exchanges=dict(db.execute("SELECT exchange,COUNT(*) FROM securities WHERE status='current' GROUP BY exchange").fetchall())
        sources=[{k:r[k] for k in ('kind','acquired_at','url','sha256')} for r in db.execute('SELECT * FROM product_sources')]
        bse_source=db.execute("SELECT s.*,a.content FROM product_sources s JOIN product_artifacts a USING(sha256) WHERE s.kind='bse_equity_bhavcopy'").fetchone()
        samples={q['id']:[{'at':r[0],'value':r[1]} for r in db.execute('SELECT quoted_at,value FROM market_quote_samples WHERE id=? ORDER BY quoted_at DESC LIMIT 80',(q['id'],))][::-1] for q in quotes if q.get('role')=='index'}
    bse_traded_isins=set()
    if bse_source:
        bse_traded_isins={
            row.get('ISIN') for row in csv_rows(bse_source['content'])
            if row.get('FinInstrmTp')=='STK' and re.fullmatch(r'IN[A-Z0-9]{10}',row.get('ISIN',''))
        }
    source_state=state('sources',path=path)
    bse_session=(source_state.get('results',{}).get('bse_equity_bhavcopy') or {})
    equities=[q for q in quotes if q.get('role')=='equity' and q.get('percent_change') is not None]
    p=pipeline();latest=max((q.get('acquired_at','') for q in quotes),default=None)
    return {'as_of':store.stamp(),'indices':[q for q in quotes if q.get('role')=='index'],
        'sectors':[q for q in quotes if q.get('role')=='sector_index'],'quote_samples':samples,
        'gainers':sorted((q for q in equities if q['percent_change']>0),key=lambda q:q['percent_change'],reverse=True)[:8],
        'losers':sorted((q for q in equities if q['percent_change']<0),key=lambda q:q['percent_change'])[:8],
        'volume_shockers':[q for q in equities if q.get('relative_volume') is not None],
        'market_status':state('market',path=path),'latest_market_acquisition':latest,'market_quotes_n':len(quotes),
        'coverage':{'directory_isin_groups':companies,'exchange_rows':exchanges,'quoted_equities':len(equities),
            'identified_live_news':p.get('identified_news',0),'historical_universe':12,'sources':sources,
            'exchange_universe_coverage':{
                'nse_official_listings':{
                    'status':'snapshot_available' if any(s['kind'] in ('nse_equities','nse_sme') for s in sources) else 'unavailable',
                    'coverage':'Official NSE mainboard and SME listing snapshots; source and acquisition times are shown separately.',
                },
                'bse_full_listing_universe':{
                    'status':'not_acquired',
                    'coverage':'No complete official BSE listing-directory feed is retained; no full-universe claim is made.',
                },
                'bse_traded_session_file':{
                    'status':bse_session.get('status','unavailable'),
                    'session_date':bse_session.get('session_date'),
                    'distinct_traded_equity_isins':len(bse_traded_isins),
                    'coverage':'Only STK equities appearing in the latest available official BSE UDiFF Bhavcopy; not the full BSE listed universe.',
                    'source_sha256':bse_source['sha256'] if bse_source else None,
                    'acquired_at':bse_source['acquired_at'] if bse_source else None,
                },
                'company_name_matching':'Not used as a substitute for official exchange/security identity coverage.',
            },
            'fundamental_company_count':len({r['company'] for r in _financial_companies()}),
            'limitations':['BSE coverage depends on successfully acquired official equity sources; broker cash rows alone are excluded.',
                'Market movers describe the quoted subset, not the whole market.','Current security lists do not establish historical name/demerger continuity.']},
        'pipeline':p,'calendar':calendar(path=path)[:8],'news':news(filter='important',limit=6)['items'],
        'predictions_validated':False,'real_trading':False}


def refresh_market(*,path=DB,master=None,client=None):
    """One login and <=2 read-only quote batches; explicitly a market subset."""
    from .smartapi import SmartAPI,load_env,sanitized
    initialize(path);load_env(ROOT/'.env');diagnostics=[]
    try:
        if master is None:
            with store.connect(path,readonly=True) as db:
                row=db.execute("SELECT a.content FROM product_sources s JOIN product_artifacts a USING(sha256) WHERE kind='master_fresh'").fetchone()
            if not row:raise ValueError('Acquire the directory and instrument master first')
            master=json.loads(row[0])
        client=client or SmartAPI(base='https://apiconnect-v2.angelone.in',observer=diagnostics.append)
        targets=[]
        names={'Nifty 50':'index','SENSEX':'index','Nifty Bank':'sector_index','Nifty IT':'sector_index','Nifty Pharma':'sector_index','Nifty Infra':'sector_index','Nifty Auto':'sector_index','Nifty Energy':'sector_index'}
        for name,role in names.items():
            matches=[r for r in master if r.get('exch_seg') in ('NSE','BSE') and r.get('symbol','').casefold()==name.casefold()]
            if len(matches)==1:targets.append({**matches[0],'role':role,'company_key':None})
        with store.connect(path,readonly=True) as db:
            securities=[dict(r) for r in db.execute("SELECT * FROM securities WHERE status='current' AND token IS NOT NULL AND exchange IN ('NSE','BSE') ORDER BY ticker")]
        cursor=state('quote_rotation',path=path).get('offset',0)%max(1,len(securities))
        active_keys={e.get('company_key') for e in news(limit=100)['items']}
        selected=[r for r in securities if r['isin'] in active_keys][:20]+(securities[cursor:]+securities[:cursor])[:60]
        for r in selected:
            if any(t.get('exch_seg')==r['exchange'] and str(t['token'])==r['token'] for t in targets):continue
            targets.append({'exch_seg':r['exchange'],'token':r['token'],'symbol':r['ticker'],'role':'equity','company_key':r['isin']})
        targets=targets[:100];count=0;unfetched=[]
        for offset in range(0,len(targets),50):
            batch=targets[offset:offset+50];tokens={}
            for t in batch:tokens.setdefault(t['exch_seg'],[]).append(t['token'])
            raw=client.quotes(tokens);at=store.stamp();retain('quote_batch_'+str(offset//50),'https://apiconnect-v2.angelone.in/rest/secure/angelbroking/market/v1/quote',store.encode(raw).encode(),path=path)
            unfetched.extend(raw.get('unfetched',[]))
            for q in raw.get('fetched',[]):
                t=next((t for t in batch if str(t['token'])==str(q.get('symbolToken')) and t['exch_seg']==q.get('exchange')),None)
                if not t:continue
                stamp=q.get('exchFeedTime') or q.get('exchTradeTime')
                try:quoted=datetime.strptime(stamp,'%d-%b-%Y %H:%M:%S').replace(tzinfo=IST).astimezone(timezone.utc).isoformat()
                except (TypeError,ValueError):quoted=None
                value={'id':t['exch_seg']+':'+str(t['token']),'company_key':t['company_key'],'ticker':t['symbol'],
                    'role':t['role'],'exchange':t['exch_seg'],'ltp':q.get('ltp'),'previous_close':q.get('close'),
                    'percent_change':q.get('percentChange'),'net_change':q.get('netChange'),'volume':q.get('tradeVolume'),
                    'relative_volume':None,'quoted_at':quoted,'acquired_at':at,'timestamp_as_reported':stamp,
                    'source':'SmartAPI FULL quote','raw':q,
                    'freshness':'timestamp_unknown' if not quoted else 'recent_quote_not_latency_guarantee' if (utc(at)-utc(quoted)).total_seconds()<120 else 'latest_available_provider_quote_not_live',
                    'price_is_not_a_prediction':True}
                with store.connect(path) as db:
                    db.execute('INSERT OR REPLACE INTO market_quotes VALUES(?,?,?,?,?)',(value['id'],t['company_key'],quoted,at,store.encode(value)))
                    if quoted and isinstance(q.get('ltp'),(float,int)):db.execute('INSERT OR IGNORE INTO market_quote_samples VALUES(?,?,?)',(value['id'],quoted,q['ltp']))
                count+=1
        state('quote_rotation',{'offset':cursor+60},path=path)
        result={'status':'acquired','checked_at':store.stamp(),'quotes_returned':count,'targets_requested':len(targets),
            'unfetched_count':len(unfetched),'scope':'Rotating quote subset plus indices and news identities; not full-market gainers/losers.',
            'diagnostics':diagnostics,'next_attempt_epoch':time.time()+120}
    except Exception as exc:
        result={'status':'unavailable','checked_at':store.stamp(),'reason':sanitized(str(exc))[:350],
            'diagnostics':diagnostics,'previous_quotes_retained_explicitly':True,'next_attempt_epoch':time.time()+300}
    state('market',result,path=path);return result


def refresh_sources(*,path=DB):
    """Bounded daily official refresh. Walks back up to 10 calendar days for BSE UDiFF Bhavcopy on weekends/holidays."""
    initialize(path);results={}
    for kind,url in SOURCES.items():
        try:retain(kind,url,validate_source(kind,fetch(url)),path=path);results[kind]={'status':'acquired'}
        except Exception as exc:results[kind]={'status':'unavailable','reason':str(exc)[:150]}
    # BSE publishes UDiFF Bhavcopy only on trading days after market close; walk back up to 10 days on weekends/holidays.
    bse_acquired = False
    bse_last_err = None
    today_ist = datetime.now(IST).date()
    for offset in range(0, 10):
        probe_day = today_ist - timedelta(days=offset)
        if probe_day.weekday() >= 5:
            continue
        day_str = probe_day.strftime('%Y%m%d')
        url = f'https://www.bseindia.com/download/BhavCopy/Equity/BhavCopy_BSE_CM_0_0_0_{day_str}_F_0000.CSV'
        try:
            raw = validate_source('bse_equity_bhavcopy', fetch(url))
            retain('bse_equity_bhavcopy', url, raw, path=path)
            results['bse_equity_bhavcopy'] = {
                'status': 'acquired', 'session_date': probe_day.isoformat(),
                'coverage': 'traded session equities (latest available official BSE UDiFF Bhavcopy)',
            }
            bse_acquired = True
            break
        except Exception as exc:
            bse_last_err = str(exc)[:150]
    if not bse_acquired:
        results['bse_equity_bhavcopy'] = {'status': 'unavailable', 'reason': bse_last_err or 'No recent BSE Bhavcopy found'}
    with store.connect(path,readonly=True) as db:row=db.execute("SELECT content FROM product_sources JOIN product_artifacts USING(sha256) WHERE kind='master_fresh'").fetchone()
    if row:results['directory']=build_directory(json.loads(row[0]),path=path)
    results['aliases']=build_aliases(path=path)
    results['calendar']=build_calendar(path=path)
    result={'checked_at':store.stamp(),'results':results,'next_attempt_epoch':time.time()+86400}
    state('sources',result,path=path);return result


def _financial_companies():
    if not bi.DB.exists():return []
    with store.connect(bi.DB,readonly=True) as db:return [dict(r) for r in db.execute('SELECT DISTINCT company FROM research_facts')]
