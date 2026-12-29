"""Personal monitoring and source-backed catalyst revisions in the live workspace."""
import json
import math
import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import research_store as store
from .public_research import utc

POSITION_STATES = ('watching', 'long', 'short', 'exited', 'archived')
ACTIVE = ('long', 'short')
IST = ZoneInfo('Asia/Kolkata')


def position_performance(position, quote):
    """Marked comparison only; no price, execution or profitability is invented."""
    if not quote or quote.get('price') is None or not position.get('entry_price'):
        return {'change_pct':None,'unrealized_pnl':None,'reason':'Entry or observed price unavailable'}
    if position.get('entry_date') and str(quote.get('observed_at',''))[:10]<position['entry_date']:
        return {'change_pct':None,'unrealized_pnl':None,'reason':'Price observation predates entry'}
    entry=position['entry_price'];price=quote['price']
    multiplier=-1 if position.get('status')=='short' else 1
    difference=(price-entry)*multiplier
    return {'change_pct':difference/entry*100,'unrealized_pnl':difference*position['quantity'] if position.get('quantity') else None,
            'reason':'Marked price comparison before brokerage, taxes and slippage; not realized profit'}


def marked_positions(path):
    from .live_paper import get
    from .volume_shockers import snapshot as scanner_snapshot
    positions=snapshot(path)['positions']
    quotes=get(path,'personal_position_quotes',{}).get('quotes',{})
    retained={r['ticker']:r for r in scanner_snapshot().get('rows',[])}
    result=[]
    for p in positions:
        quote=quotes.get(p['ticker'])
        fallback=retained.get(p['ticker'])
        if fallback and (not quote or utc(fallback['observed_at'])>utc(quote['observed_at'])):
            quote={'price':fallback['price'],'observed_at':fallback['observed_at'],'mode':fallback.get('data_mode','historical_replay'),'source':fallback.get('volume_source') or 'SmartAPI quote'}
        if quote:
            quote=dict(quote)
            quote['stale']=(datetime.now(timezone.utc)-utc(quote['observed_at'])).total_seconds()>180
        result.append({**p,'quote':quote,'performance':position_performance(p,quote)})
    return result


def refresh_position_quotes(path, client_factory):
    from .live_paper import get,put
    from .market_schedule import is_nse_trading_day
    import time
    local=datetime.now(IST)
    if not is_nse_trading_day(local.date()) or not (9,15)<=(local.hour,local.minute)<(15,30):return
    previous=get(path,'personal_position_quotes',{})
    if time.time()-previous.get('epoch',0)<60:return
    positions=[p for p in snapshot(path)['positions'] if p['status'] in ('watching',*ACTIVE) and not p.get('commodity_contract')]
    if not positions:return
    from .product import DB
    with store.connect(DB,readonly=True) as db:
        securities=[dict(r) for r in db.execute("SELECT ticker,token,exchange,isin FROM securities WHERE status='current' AND token IS NOT NULL")]
    targets=[]
    for p in positions:
        found=next((s for s in securities if s['isin']==p['company_key'] and s['exchange']=='NSE'),None)
        if found:targets.append(found)
    # Rotate positions when a watchlist exceeds one provider batch.
    offset=previous.get('offset',0)%max(1,len(targets));batch=(targets[offset:]+targets[:offset])[:50]
    if not batch:return
    try:
        raw=client_factory().quotes({'NSE':[x['token'] for x in batch]})
        quotes=previous.get('quotes',{});lookup={str(x['token']):x['ticker'] for x in batch}
        for q in raw.get('fetched',[]):
            ticker=lookup.get(str(q.get('symbolToken')))
            if ticker and float(q.get('ltp') or 0)>0:
                quotes[ticker]={'price':float(q['ltp']),'observed_at':store.stamp(),'mode':'live','source':'SmartAPI FULL quote'}
        put(path,'personal_position_quotes',{'quotes':quotes,'epoch':time.time(),'offset':offset+len(batch),'error':None})
    except Exception as exc:
        from .smartapi import sanitized
        put(path,'personal_position_quotes',{**previous,'epoch':time.time(),'error':sanitized(str(exc))[:200]})
RULES = {
    'contract': (('cancelled', r'\b(?:tender|contract|letter of award)\b[^.]{0,65}\b(?:cancelled|terminated)\b'),
                 ('realization_reported', r'\b(?:received payment|recognized revenue)\b[^.]{0,80}\b(?:project|contract)\b'),
                 ('execution_started', r'\b(?:commenced execution|execution has commenced|commenced construction)\b'),
                 ('agreement_signed', r'\b(?:signed|executed)\b[^.]{0,45}\b(?:contract|project agreement)\b'),
                 ('awarded', r'\b(?:received|receipt of|awarded)\b[^.]{0,60}\b(?:letter of award|work order|letter of acceptance)\b|\bcontract has been awarded to (?:us|the company)\b'),
                 ('lowest_bidder', r'\b(?:declared|emerged|identified|intimation of emerging)\b[^.]{0,90}\b(?:lowest bidder|l\s*[-–]?\s*1(?:\s+bidder)?)\b'),
                 ('bid_submitted', r'\b(?:submitted|submission of)\b[^.]{0,40}\b(?:our |the |a )?bid\b')),
    'acquisition': (('cancelled', r'\b(?:terminated|called off)\b[^.]{0,70}\b(?:acquisition|merger|share purchase)\b'),
                    ('completed', r'\b(?:completed|completion of|closed)\b[^.]{0,70}\b(?:acquisition|merger)\b'),
                    ('announced', r'\b(?:entered into|signed|executed)\b[^.]{0,65}\b(?:share purchase agreement|merger agreement)\b')),
    'capacity': (('commissioned', r'\b(?:commissioned|commenced commercial production)\b[^.]{0,80}\b(?:plant|facility|capacity|unit|project)\b'),
                 ('announced', r'\b(?:approved|announced)\b[^.]{0,75}\b(?:capacity expansion|new plant|new manufacturing facility)\b')),
    'regulatory': (('approved', r'\b(?:received|granted)\b[^.]{0,55}\b(?:regulatory approval|marketing authorisation|usfda approval)\b'),
                   ('pending_approval', r'\b(?:submitted|filed)\b[^.]{0,65}\b(?:application for regulatory approval|drug application)\b')),
    'refinancing': (('repaid', r'\b(?:fully repaid|completed repayment|redeemed in full)\b[^.]{0,70}\b(?:debt|loan|debentures|bonds?)\b'),
                    ('announced', r'\b(?:approved|signed|agreed)\b[^.]{0,55}\b(?:refinancing|refinance)\b')),
    'restructuring': (('savings_reported', r'\b(?:realized|realised|achieved)\b[^.]{0,50}\b(?:cost savings)\b[^.]{0,75}\b(?:restructuring|closure)\b'),
                      ('announced', r'\b(?:approved|decided to|announced)\b[^.]{0,70}\b(?:business closure|discontinue operations|restructuring plan)\b')),
    'policy': (('implemented', r'\b(?:implemented|came into force)\b[^.]{0,70}\b(?:policy|tariff|scheme|rule)\b'),
               ('announced', r'\b(?:announced|approved)\b[^.]{0,70}\b(?:policy|tariff|government scheme)\b')),
}
TERMINAL = {'cancelled', 'realization_reported', 'completed', 'commissioned', 'approved', 'repaid', 'savings_reported', 'implemented'}


def initialize(db):
    db.executescript('''
      CREATE TABLE IF NOT EXISTS monitor_positions(company_key TEXT PRIMARY KEY,status TEXT NOT NULL,payload TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS monitor_position_revisions(id INTEGER PRIMARY KEY,company_key TEXT NOT NULL,at TEXT NOT NULL,payload TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS monitor_catalysts(id TEXT PRIMARY KEY,company_key TEXT NOT NULL,family TEXT NOT NULL,reference TEXT,status TEXT NOT NULL,published_at TEXT NOT NULL,payload TEXT NOT NULL);
      CREATE UNIQUE INDEX IF NOT EXISTS monitor_project_ref ON monitor_catalysts(company_key,family,reference) WHERE reference IS NOT NULL;
      CREATE TABLE IF NOT EXISTS monitor_catalyst_events(event_id TEXT PRIMARY KEY,catalyst_id TEXT NOT NULL,published_at TEXT NOT NULL,payload TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS monitor_catalyst_revisions(id INTEGER PRIMARY KEY,catalyst_id TEXT NOT NULL,at TEXT NOT NULL,payload TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS monitor_thesis_updates(company_key TEXT NOT NULL,event_id TEXT NOT NULL,at TEXT NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(company_key,event_id));
      CREATE TABLE IF NOT EXISTS monitor_dossiers(company_key TEXT PRIMARY KEY,payload TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS monitor_telegram_updates(id INTEGER PRIMARY KEY,reply TEXT NOT NULL);
    ''')


def rows(db, sql, args=()):
    return [json.loads(r[0]) for r in db.execute(sql, args)]


def set_position(path, identity, updates, *, origin, db=None):
    if db is None:
        with store.connect(path) as conn:
            conn.execute('BEGIN IMMEDIATE')
            return set_position(path, identity, updates, origin=origin, db=conn)
    key = identity['company_key']
    existing = rows(db, 'SELECT payload FROM monitor_positions WHERE company_key=?', (key,))
    value = dict(existing[0]) if existing else {'status': 'watching', 'priority': 'normal', 'thesis': ''}
    text_fields = {'thesis': 4000, 'holding_period': 100, 'invalidation': 1500}
    numeric = {'entry_price', 'quantity', 'position_size'}
    if set(updates) - {'status', 'priority', 'entry_date', *text_fields, *numeric}:
        raise ValueError('Unknown monitoring field')
    for name, item in updates.items():
        if name in text_fields and (not isinstance(item, str) or len(item) > text_fields[name]):
            raise ValueError(f'Invalid {name}')
        if name in numeric and item is not None and (type(item) not in (int, float) or not 0 < item <= 1e15 or not math.isfinite(item)):
            raise ValueError(f'{name} must be positive')
        if name == 'entry_date' and item is not None:
            if not isinstance(item, str) or date.fromisoformat(item).isoformat() != item:
                raise ValueError('Use YYYY-MM-DD for entry date')
    value.update(updates)
    if value['status'] not in POSITION_STATES or value['priority'] not in ('high', 'normal', 'low'):
        raise ValueError('Unknown monitoring status or priority')
    value.update(company_key=key, ticker=identity['ticker'], name=identity['name'])
    if identity.get('commodity_contract'):
        value['commodity_contract']=identity['commodity_contract']
    if existing and value == existing[0]:
        return value
    value.update(updated_at=store.stamp(), origin=origin)
    db.execute('INSERT OR REPLACE INTO monitor_positions VALUES(?,?,?)', (key, value['status'], store.encode(value)))
    db.execute('INSERT INTO monitor_position_revisions(company_key,at,payload) VALUES(?,?,?)', (key, value['updated_at'], store.encode(value)))
    return value


def project_reference(text):
    refs = set()
    for match in re.finditer(r'\b(?:tender|project|package|bid|nit)\s*(?:reference|ref\.?|id|no\.?|number)\s*[:#-]?\s*([A-Z0-9][A-Z0-9/._-]{4,70})', text, re.I):
        ref = match[1].rstrip('.').upper()
        if re.search(r'\d', ref) and ref not in ('REGULATION30',):
            refs.add(ref)
    return next(iter(refs)) if len(refs) == 1 else None


def lookup_project(text):
    reference=project_reference(text)
    if reference:return reference
    # A distinctive official project name can anchor a single-scope filing.
    # Multi-package references remain separate unless an exact ID is available.
    if re.search(r'\b(?:two|three|four|multiple|several|[2-9])\b[^.]{0,40}\bpackages\b',text,re.I):
        return None
    projects={m[1].upper() for m in re.finditer(r'\b([A-Z][a-zA-Z]{4,})\s+(?:Hydroelectric Power|Pumped Storage|Thermal Power) Project\b',text)}
    return 'NAMED:'+next(iter(projects)) if len(projects)==1 else None


def disclosure(pack):
    # Inspect the official cover. Annexed biographies and old disclosures can
    # contain real milestone phrases that describe a different event.
    if not pack.get('pages'):
        return None
    text = ' '.join(pack['pages'][0]['text'].split())
    reference = lookup_project(text)
    for family, stages in RULES.items():
        for stage, pattern in stages:
            for match in re.finditer(pattern, text, re.I):
                start = max(0, match.start() - 65)
                left = re.split(r'(?<=[.;])\s', text[start:match.start()])[-1]
                left = re.sub(
                    r'(?:^|[^.;]*\b)(?:further\s+to|in\s+continuation\s+of|with\s+reference\s+to|pursuant\s+to|our|the)?\s*'
                    r'\b(?:earlier|previous|previously)\s+'
                    r'(?:intimation|letter|communication|disclosure|announcement|filing|update|correspondence|submission)s?\b[^,;:]*[,;:]\s*',
                    '', left, flags=re.I)
                if re.search(r'\b(?:not|never|yet to|expected|earlier|previously|if)\b', left, re.I):
                    continue
                quote = text[max(0, match.start()-120):match.end()+125].strip()
                return family, stage, reference, quote
    return None


def importance(family, stage, tracked, active):
    components = {'business_consequence': .30 if family in ('contract','regulatory','refinancing') else .24,
                  'lifecycle_significance': .18 if stage in ('lowest_bidder','announced','bid_submitted','pending_approval') else .28,
                  'monitoring_relevance': .20 if active else .10 if tracked else 0,
                  'materiality': 0, 'time_sensitivity': 0}
    return {'score': round(sum(components.values()),2), 'components': components,
            'rationale': 'Stage, business consequence and monitoring relevance. Financial magnitude and deadline urgency require separate evidence.',
            'method': 'explicit_prioritization_weights_v1'}


def observe(path, event, pack):
    identity = event.get('security_identity') or {}
    key = identity.get('company_key')
    if not (key and event.get('published_at') and event.get('provider') in ('nse','bse') and pack.get('source_sha256')):
        return None
    if event.get('publication_basis') == 'official_date_only_conservative_bound':
        return None
    found = disclosure(pack)
    if not found:
        return None
    family, stage, ref, quote = found
    published = utc(event['published_at']).isoformat()
    with store.connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        old_link = rows(db, 'SELECT payload FROM monitor_catalyst_events WHERE event_id=?', (event['id'],))
        if old_link:
            return old_link[0]
        prior = rows(db, 'SELECT payload FROM monitor_catalysts WHERE company_key=? AND family=? AND reference=?', (key,family,ref)) if ref else []
        previous = prior[0] if prior else None
        cid = previous['id'] if previous else store.fingerprint([key,family,ref or event['id']])
        active = db.execute("SELECT 1 FROM monitor_positions WHERE company_key=? AND status IN ('long','short')", (key,)).fetchone() is not None
        tracked = bool(previous and previous.get('tracked'))
        current = previous['stage'] if previous else None
        order = {name: len(RULES[family])-i for i,(name,_) in enumerate(RULES[family])}
        advances = (not previous or (published > previous['published_at'] and current not in TERMINAL
                    and order[stage] > order[current]))
        status = 'cancelled' if stage=='cancelled' else 'resolved' if stage in TERMINAL else 'confirmed' if stage in ('awarded','agreement_signed','execution_started') else 'pending'
        evidence = {'source_id':pack['source_id'],'source_sha256':pack['source_sha256'], 'source_url':event['url'],
                    'published_at':published,'publication_basis':event.get('publication_basis'),'quote':quote}
        row = {'id':cid,'company_key':key,'ticker':identity['ticker'],'name':identity['name'],'family':family,
               'reference':ref,'stage':stage,'status':status,'prior_stage':current,'source_event_id':event['id'],
               'original_event_id':previous['original_event_id'] if previous else event['id'],
               'original_evidence':previous['original_evidence'] if previous else evidence,
               'published_at':published,'evidence':evidence,'direction':'uncertain',
               'economic_mechanism': {'contract':'Order book, revenue timing, execution and working capital',
                   'acquisition':'Purchase economics, integration and financing', 'capacity':'Output, utilization and capital requirements',
                   'regulatory':'Market access, conditions and implementation', 'refinancing':'Financing cost, maturity and liquidity',
                   'restructuring':'Savings, exit costs and lost revenue', 'policy':'Policy exposure and implementation'}.get(family),
               'evidence_confidence':'official_disclosure_stage_source_checked',
               'expected_next': 'Award or cancellation' if stage=='lowest_bidder' else 'Next official implementation or resolution filing',
               'invalidation_conditions':['Official cancellation or superseding disclosure'],
               'counterarguments':['Separate project identity, final terms and financial significance require corroboration.'],
               'confirmed_future_dates':[], 'tracked':tracked, 'priority':previous.get('priority','normal') if previous else 'normal',
               'last_checked_at':store.stamp(), 'next_check_at':(datetime.now(timezone.utc)+timedelta(hours=24)).isoformat(),
               'importance':importance(family,stage,tracked,active)}
        result = {**row,'advanced':advances,'notice_warranted':(advances and stage!='bid_submitted' and (tracked or active))}
        db.execute('INSERT INTO monitor_catalyst_events VALUES(?,?,?,?)', (event['id'],cid,published,store.encode(result)))
        if advances:
            db.execute('INSERT OR REPLACE INTO monitor_catalysts VALUES(?,?,?,?,?,?,?)', (cid,key,family,ref,status,published,store.encode(row)))
            db.execute('INSERT INTO monitor_catalyst_revisions(catalyst_id,at,payload) VALUES(?,?,?)',(cid,store.stamp(),store.encode(row)))
        return result


def set_catalyst(path, catalyst_id, tracked, priority):
    if type(tracked) is not bool or priority not in ('high','normal','low'):
        raise ValueError('Invalid catalyst control')
    with store.connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        values = rows(db, 'SELECT payload FROM monitor_catalysts WHERE id=?', (catalyst_id,))
        if not values:
            raise ValueError('No source-backed catalyst for this notice')
        value = values[0]
        active = bool(db.execute("SELECT 1 FROM monitor_positions WHERE company_key=? AND status IN ('long','short')", (value['company_key'],)).fetchone())
        value.update(tracked=tracked, priority=priority, importance=importance(value['family'],value['stage'],tracked,active))
        db.execute('UPDATE monitor_catalysts SET payload=? WHERE id=?', (store.encode(value),catalyst_id))
        db.execute('INSERT INTO monitor_catalyst_revisions(catalyst_id,at,payload) VALUES(?,?,?)',(catalyst_id,store.stamp(),store.encode(value)))
        return value


def snapshot(path, *, company_key=None):
    clause, args = (' WHERE company_key=?',(company_key,)) if company_key else ('',())
    with store.connect(path, readonly=True) as db:
        state={key:rows(db, f'SELECT payload FROM {table}{clause} ORDER BY {sort} DESC LIMIT 100',args)
                for key,table,sort in (('positions','monitor_positions','rowid'), ('catalysts','monitor_catalysts','published_at'),
                    ('thesis_updates','monitor_thesis_updates','at'), ('dossiers','monitor_dossiers','rowid'))}
        for value in state['catalysts']:
            value['history']=rows(db,'SELECT payload FROM monitor_catalyst_events WHERE catalyst_id=? ORDER BY published_at DESC LIMIT 15',(value['id'],))
        return state


def upcoming(path):
    from . import product
    state = snapshot(path)
    keys = {p['company_key'] for p in state['positions'] if p['status'] in (*ACTIVE,'watching')}
    keys |= {c['company_key'] for c in state['catalysts'] if c['tracked'] and c['status'] not in ('resolved','cancelled')}
    return [e for e in product.calendar() if e['company_key'] in keys and e.get('source_url') and e.get('source_sha256')]


def active_position(path, company_key):
    if not company_key:return None
    with store.connect(path,readonly=True) as db:
        record=rows(db,"SELECT payload FROM monitor_positions WHERE company_key=? AND status IN ('long','short')",(company_key,))
    return record[0] if record else None


def related_positions(path, research_path, event):
    """Prior source-backed counterparty names inform queue priority."""
    from . import business_intelligence as bi
    identity=event.get('security_identity') or {}
    def normalize(value):
        value=re.sub(r'[^a-z0-9 ]',' ',value.lower())
        return re.sub(r'\b(?:limited|ltd|private|pvt|inc|plc)\b',' ',value).split()
    name_parts=normalize(identity.get('name',''))
    if sum(map(len,name_parts))<7 or not event.get('published_at'):return []
    with store.connect(path,readonly=True) as db:
        active=rows(db,"SELECT payload FROM monitor_positions WHERE status IN ('long','short')")
    if not active:return []
    cutoff=utc(event['published_at']); matches=set()
    with store.connect(research_path,readonly=True) as db:
        for pos in active:
            if pos['ticker']==identity.get('ticker'):continue
            claims=rows(db,'SELECT payload FROM research_generated_claims WHERE company=? AND known_from<=? ORDER BY known_from DESC LIMIT 40',(pos['ticker'],cutoff.isoformat()))
            for claim in claims:
                if claim.get('relationship') not in ('competes_with','supplies_to','buys_from','owns_subsidiary'):continue
                if normalize(str(claim.get('object') or ''))!=name_parts:continue
                if claim.get('effective_to') and str(claim['effective_to'])[:10]<cutoff.date().isoformat():continue
                cite=claim.get('evidence') or {}
                try:
                    raw=bi.read_source(research_path,cite['source_id'])
                    if not cite.get('quote') or raw['sha256']!=claim.get('source_sha256'):continue
                except (ValueError,OSError,KeyError):continue
                matches.add(pos['company_key'])
    return sorted(matches)


def official_identity(symbol):
    from . import product
    raw=symbol.strip().upper()
    exchange, _, raw = raw.partition(':') if ':' in raw else ('','',raw)
    if exchange not in ('','NSE','BSE'):
        raise ValueError('Use an official ticker, ISIN, NSE:TICKER or BSE:SCRIPCODE')
    with store.connect(product.DB,readonly=True) as db:
        matches=db.execute("""SELECT DISTINCT isin FROM securities WHERE status='current'
            AND (ticker=? OR isin=? OR id=? OR upper(name)=?) AND (?='' OR exchange=?)""",(raw,raw,'BSE:'+raw,raw,exchange,exchange)).fetchall()
    if len(matches)>1:
        raise ValueError('Ticker is ambiguous. Confirm the issuer by sending its ISIN or an exchange-qualified ticker.')
    if not matches:
        raise ValueError('Ticker or ISIN is absent from the current official directory.')
    identity=product.resolve_identity({'isin':matches[0][0],'title':''})
    if not identity:raise ValueError('Official identity could not be confirmed')
    return identity


def record_thesis_evidence(path, event, analysis):
    identity = event.get('security_identity') or {}
    key = identity.get('company_key')
    if not key or not event.get('source_sha256'):
        return
    hypotheses = [h for h in analysis.get('reasoning',{}).get('hypotheses',[]) if h.get('company_id')==identity.get('ticker')]
    if len(hypotheses)!=1 or hypotheses[0].get('materiality') not in ('high','moderate'):
        return
    hyp = hypotheses[0]
    with store.connect(path) as db:
        positions=rows(db,"SELECT payload FROM monitor_positions WHERE company_key=? AND status IN ('long','short','watching')",(key,))
        if not positions:
            return
        pos=positions[0]
        # A fundamental direction does not determine whether the user's
        # particular thesis is helped or hurt. Keep that distinction explicit.
        value={'company_key':key,'ticker':pos['ticker'],'event_id':event['id'],'at':store.stamp(),
               'status':'review_against_original_thesis','direction':hyp.get('direction'),'mechanism':hyp.get('mechanism'),
               'risks':hyp.get('counterarguments',[]),'unknowns':hyp.get('unknowns',[]),'source_url':event['url'],
               'source_sha256':event['source_sha256'],'published_at':event['published_at'],'thesis_revision_at':pos['updated_at']}
        db.execute('INSERT OR IGNORE INTO monitor_thesis_updates VALUES(?,?,?,?)',(key,event['id'],value['at'],store.encode(value)))


def company_dossier(path, research_path, identity, acquisition):
    from . import business_intelligence as bi, product
    from tools.complete_intelligence_cycles import comparable_memory, price_series
    key=identity['company_key']; ticker=identity['ticker']; cutoff=store.stamp()
    state=snapshot(path,company_key=key)
    with store.connect(research_path,readonly=True) as db:
        facts=rows(db,'SELECT payload FROM research_facts WHERE company=? AND public_at<=? ORDER BY public_at DESC LIMIT 100',(ticker,cutoff))
        claims=rows(db,'SELECT payload FROM research_generated_claims WHERE company=? AND known_from<=? ORDER BY known_from DESC LIMIT 35',(ticker,cutoff))
    fact_groups={}
    for fact in facts:
        try:
            for sid in fact.get('component_source_ids') or [fact['source_id']]:
                bi.read_source(research_path,sid)
        except (ValueError, OSError, KeyError):
            continue
        group=(fact['metric'], fact.get('basis'),fact.get('period_days'),fact.get('unit'))
        trend=fact_groups.setdefault(group,[])
        if len(trend)<4 and not any(f.get('period_end')==fact.get('period_end') for f in trend):
            trend.append(fact)
    updates=state['thesis_updates'][:8]
    scenarios={'supportive':[x for x in updates if x['direction']=='potentially_positive'],
               'adverse':[x for x in updates if x['direction']=='potentially_negative'],
               'mixed_or_uncertain':[x for x in updates if x['direction'] not in ('potentially_positive','potentially_negative')]}
    catalysts=state['catalysts'][:8]; history=[]
    if updates or catalysts:
        anchor=(updates or catalysts)[0]
        title=anchor.get('mechanism') or anchor.get('economic_mechanism') or ''
        quote=(anchor.get('evidence') or {}).get('quote','')
        query={'event_source':{'public_at':cutoff,'source_id':(anchor.get('evidence') or {}).get('source_id')},
               'development':{'title':title,'economic_development':quote,'products':[],'industries':[]},
               'reasoning':{'hypotheses':[{'company_id':ticker}]}}
        history=comparable_memory(query,[],price_series(research_path),path=research_path)
    present={f['metric'] for series in fact_groups.values() for f in series}
    expected={'annual_revenue_cr','ebitda_cr','pat_cr','debt_cr','cash_cr','operating_cash_flow_cr','interest_expense_cr','order_book_cr','capex_cr'}
    value={'as_of':cutoff,'company':identity,'financial_trends':list(fact_groups.values()),'business_claims':claims,
           'upcoming':product.calendar(company_key=key),'tracked_developments':catalysts,'thesis_changes':updates,
           'financial_scenarios':scenarios,'historical_precedents':history,'missing_metrics':sorted(expected-present),
           'acquisition':acquisition,'conclusion':'Cash flow, valuation and execution can diverge from the headline. Exact causes of price changes require separate evidence.'}
    with store.connect(path) as db:
        db.execute('INSERT OR REPLACE INTO monitor_dossiers VALUES(?,?)',(key,store.encode(value)))
    return value

