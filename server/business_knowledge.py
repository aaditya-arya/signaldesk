"""Sourced business relationships and bounded, conditional impact hypotheses.

This is a typed SQLite research graph, not autonomous economic reasoning,
independent verification, a market forecast, or an alert-delivery path.
"""
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

from . import research_store as store

ROOT=Path(__file__).resolve().parents[1]
DB=ROOT/'runtime/historical/epc.sqlite3'
OUTPUT=ROOT/'research/results/current/business_knowledge.json'
PREDICATES={'owns_subsidiary','operates_in','manufactures','delivers','consumes',
    'produces','supplies_to','buys_from','competes_with','subject_to','sells_in'}
DIMENSIONS={'subsidiaries':{'owns_subsidiary'},'products':{'manufactures','delivers'},
    'customers':{'supplies_to'},'suppliers':{'buys_from'},'competitors':{'competes_with'},
    'raw_materials':{'consumes','produces'},'regulations':{'subject_to'}}
RULES={
 'transmission_investment_plan':{'predicates':{'operates_in'},
    'direction':'Potentially positive for addressable demand; net financial impact undetermined',
    'mechanism':'Planned transmission investment could generate tenders for relevant businesses, conditional on implementation, eligibility and competitive awards.',
    'counterarguments':['A multi-year plan is not a company contract, budget disbursement or incremental revenue.',
        'The plan or its components may already have been anticipated.',
        'Competitive bidding, capacity constraints, execution delays and working-capital needs may offset demand.',
        'Domestic revenue exposure, procurement share and incremental contract margins are not established.']},
 'input_price_increase':{'predicates':{'consumes','produces'},
    'direction':'Depends on producer/consumer role; net financial impact undetermined',
    'mechanism':'Higher input prices may pressure consumers and raise producer realizations; pricing contracts, hedges, inventories and substitution can reverse the net effect.',
    'counterarguments':['Cost pass-through, hedging, inventory timing and geographic price differences are unknown.',
        'Revenue exposure, input share and spare capacity are not established.']},
 'input_price_decrease':{'predicates':{'consumes','produces'},
    'direction':'Depends on producer/consumer role; net financial impact undetermined',
    'mechanism':'Lower input prices may ease consumer costs and reduce producer realizations; pass-through and demand conditions can offset this.',
    'counterarguments':['Selling-price pass-through, inventory losses and demand weakness can offset lower costs.',
        'Input costs, revenue exposure and geography need separate evidence.']}
}


def initialize(path):
    store.initialize(path)
    with store.connect(path) as db:
        db.executescript('''
        CREATE TABLE IF NOT EXISTS research_business_entities(
          id TEXT PRIMARY KEY,type TEXT NOT NULL,name TEXT NOT NULL,payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS research_business_relationships(
          id TEXT PRIMARY KEY,subject TEXT NOT NULL REFERENCES research_business_entities,
          predicate TEXT NOT NULL,object TEXT NOT NULL REFERENCES research_business_entities,
          source_id TEXT NOT NULL REFERENCES research_sources,known_from TEXT NOT NULL,
          status TEXT NOT NULL,payload TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS business_relationship_subject ON research_business_relationships(subject,predicate);
        CREATE INDEX IF NOT EXISTS business_relationship_object ON research_business_relationships(object,predicate);
        CREATE TABLE IF NOT EXISTS research_business_developments(
          id TEXT PRIMARY KEY,source_id TEXT NOT NULL REFERENCES research_sources,
          public_at TEXT NOT NULL,payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS research_business_runs(
          id TEXT PRIMARY KEY,created_at TEXT NOT NULL,payload TEXT NOT NULL);
        ''')


def save_entity(path,entity):
    with store.connect(path) as db:
        old=db.execute('SELECT payload FROM research_business_entities WHERE id=?',(entity['id'],)).fetchone()
        if old and old[0]!=store.encode(entity):raise ValueError('Entity identity changed; add an explicitly versioned entity')
        db.execute('INSERT OR IGNORE INTO research_business_entities VALUES(?,?,?,?)',
            (entity['id'],entity['type'],entity['name'],store.encode(entity)))


def retained_text(source):
    if source['content_type']=='text/html':
        from bs4 import BeautifulSoup
        return [BeautifulSoup(source['content'],'html.parser').get_text(' ',strip=True)]
    from .fundamental import document_text
    return document_text(source['content'],source['content_type'])[1]


def make_relationship(spec,source,document):
    if spec['predicate'] not in PREDICATES:raise ValueError('Unknown relationship predicate')
    if spec['source_id']!=source['id'] or document['id']!=source['id']:raise ValueError('Relationship/source/document binding mismatch')
    if store.fingerprint(source['content'])!=source['sha256']:raise ValueError('Business source integrity failure')
    if not document.get('public_at'):raise ValueError('Unknown historical availability')
    quote=' '.join(spec['quote'].split())
    pages=retained_text(source)
    page=next((i+1 for i,p in enumerate(pages) if quote.casefold() in ' '.join(p.split()).casefold()),None)
    if page is None:raise ValueError('Quoted relationship is absent from original retained pages')
    result={**spec,'source_sha256':source['sha256'],'source_url':source['url'],'page':page,
        'quote':quote,'known_from':document['public_at'],'valid_from':None,'valid_to':None,
        'status':'source_supported_provisional','evidence_tier':'C','independently_verified':False,
        'ownership_fraction':None,'revenue_fraction':None,
        'temporal_caveat':'Documented at this historical release; continued validity and original posting/revision history are not independently verified.'}
    result['id']=store.fingerprint(result)
    return result


def save_relationship(path,relationship):
    with store.connect(path) as db:
        db.execute('INSERT OR IGNORE INTO research_business_relationships VALUES(?,?,?,?,?,?,?,?)',
            (relationship['id'],relationship['subject'],relationship['predicate'],relationship['object'],
             relationship['source_id'],relationship['known_from'],relationship['status'],store.encode(relationship)))


def snapshot(path):
    with store.connect(path,readonly=True) as db:
        return {'entities':[json.loads(r[0]) for r in db.execute('SELECT payload FROM research_business_entities ORDER BY id')],
            'relationships':[json.loads(r[0]) for r in db.execute('SELECT payload FROM research_business_relationships ORDER BY id')],
            'developments':[json.loads(r[0]) for r in db.execute('SELECT payload FROM research_business_developments ORDER BY public_at,id')]}


def active_relationships(graph,as_of,max_age_days=365):
    cutoff=datetime.fromisoformat(as_of);out=[]
    for r in graph['relationships']:
        known=datetime.fromisoformat(r['known_from'])
        if r['status']!='source_supported_provisional' or known>=cutoff:continue
        if r.get('valid_from') and datetime.fromisoformat(r['valid_from'])>cutoff:continue
        if r.get('valid_to') and datetime.fromisoformat(r['valid_to'])<=cutoff:continue
        if (cutoff-known).total_seconds()/86400>max_age_days:continue
        out.append(r)
    return out


def discover(graph,development,max_age_days=365):
    """Company -> at most two ownership edges -> specific exposed business.

    No traversal through common customer/peer links, no arbitrary propagation of
    sentiment, and no mixing a subsidiary's geography with unrelated parent products.
    """
    rule=RULES.get(development['event_type'])
    if not rule:return {'status':'unsupported_catalyst_type','candidates':[],'market_probability':None}
    edges=active_relationships(graph,development['public_at'],max_age_days)
    by_subject={}
    for r in edges:by_subject.setdefault(r['subject'],[]).append(r)
    entities={e['id']:e for e in graph['entities']};candidates=[]
    for company in [e for e in graph['entities'] if e['type']=='listed_company']:
        queue=[(company['id'],[])];paths=[]
        while queue:
            actor,path=queue.pop(0)
            for edge in by_subject.get(actor,[]):
                if edge['predicate']=='owns_subsidiary' and len(path)<2 and edge['object'] not in [company['id'],*[e['subject'] for e in path]]:
                    queue.append((edge['object'],path+[edge]))
                if edge['predicate'] not in rule['predicates'] or edge['object'] not in development['target_entities']:continue
                required=development.get('geographies',[])
                if required and not set(required)&set(edge.get('geographies',[])):continue
                paths.append(path+[edge])
        if not paths:continue
        predicates={p[-1]['predicate'] for p in paths}
        direction=rule['direction']
        if development['event_type'].startswith('input_price_'):
            up=development['event_type']=='input_price_increase'
            direction=('Mixed producer/consumer exposures; net direction undetermined' if len(predicates)>1 else
                'Potential cost pressure; net impact undetermined' if 'consumes' in predicates and up else
                'Potential realization pressure; net impact undetermined' if 'produces' in predicates and not up else
                'Potential benefit to costs or realizations; net impact undetermined')
        named=company['name'].casefold() in development.get('source_text_for_name_check','').casefold()
        item={'company_id':company['id'],'company':company['name'],'company_mentioned_in_catalyst':named,
            'connection_type':'via_subsidiary' if all(len(p)>1 for p in paths) else 'documented_business_activity',
            'paths':paths,'fundamental_direction':direction,'economic_transmission':rule['mechanism'],
            'connection_explanations':[' → '.join([entities[p[0]['subject']]['name']]+[
                e['predicate'].replace('_',' ')+' → '+entities[e['object']]['name'] for e in p]) for p in paths],
            'counterarguments':rule['counterarguments'],
            'financial_materiality':{'status':'undetermined','earnings_impact':None,'revenue_fraction':None,
                'reason':'No sourced mapping from this development to incremental company revenue, cost or contract profitability.'},
            'source_reliability':{'status':'retained_official_sources_with_exact_spans','independent_verification':False},
            'comparable_historical_evidence':{'status':'not_acquired_for_this_catalyst_family','matches':[]},
            'market_reaction_probability':None,'combined_confidence':None,'research_state':'hypothesis_only',
            'external_delivery':False,'predictive_alert_enabled':False,'real_trading':False}
        item['preview']=preview(development,item)
        candidates.append(item)
    return {'status':'research_hypotheses_only','as_of':development['public_at'],
        'relationship_max_age_days':max_age_days,'candidates':candidates,
        'caveat':'No path means insufficient mapped evidence, not no economic exposure. This dated replay is not proof of real-time detection or first policy disclosure.'}


def preview(development,candidate):
    return '\n'.join(['SignalDesk Intelligence - PAPER RESEARCH PREVIEW',
        candidate['company']+' - Potential business exposure','Research hypothesis; not a prediction or delivered alert.',
        'Catalyst: '+development['title'],'Economic transmission: '+candidate['economic_transmission'],
        'Company connection: '+'; '.join(candidate['connection_explanations']),
        'Potential impact: demand, revenue, costs or competitive position require financial quantification.',
        'Counterarguments: '+' '.join(candidate['counterarguments']),
        'Fundamental direction: '+candidate['fundamental_direction'],
        'Financial materiality: Undetermined','Comparable historical evidence: Not acquired for this catalyst family',
        'Market reaction probability: Unavailable','Source-supported relationships are provisional, not independently verified.',
        'Catalyst evidence: '+development.get('source_url','Isolated fixture only'),
        'Business evidence: '+'; '.join(sorted({r['source_url'] for p in candidate['paths'] for r in p}))])


def coverage(graph,as_of):
    active=active_relationships(graph,as_of);out=[]
    for company in [e for e in graph['entities'] if e['type']=='listed_company']:
        relationships=[r for r in active if r['subject']==company['id']]
        dimensions={k:sum(r['predicate'] in predicates for r in relationships) for k,predicates in DIMENSIONS.items()}
        dimensions['geographical_revenue']=0
        dimensions['documented_business_geographies']=len({g for r in relationships for g in r.get('geographies',[])})
        dimensions['industry_activity']=sum(r['predicate']=='operates_in' for r in relationships)
        out.append({'company_id':company['id'],'company':company['name'],'dimensions':dimensions,
            'unknown_dimensions':[k for k,v in dimensions.items() if not v],
            'note':'Zero means no eligible mapped evidence, not absence of the relationship. Geographic activity is not geographic revenue.'})
    return out


def write_report(graph,path=DB,output=OUTPUT):
    results=[{'development':{k:v for k,v in d.items() if k!='source_text_for_name_check'},
        'discovery':discover(graph,d)} for d in graph['developments']]
    as_of=graph['developments'][-1]['public_at'] if graph['developments'] else '2026-12-11T00:00:00+05:30'
    payload={'scope':'Initial curated, historical business-knowledge demonstration','paper_mode':True,
        'entities':graph['entities'],'relationships':graph['relationships'],'developments':results,
        'counts':{'entities':len(graph['entities']),'relationships':len(graph['relationships']),
            'listed_companies':sum(e['type']=='listed_company' for e in graph['entities']),
            'companies_with_relationships':len({r['subject'] for r in graph['relationships'] if r['subject'].startswith('company:')}),
            'real_developments':len(results),'hypotheses':sum(len(x['discovery']['candidates']) for x in results)},
        'coverage_as_of':as_of,'coverage':coverage(graph,as_of),
        'limitations':['Curated seed covers three companies; other universe entities have explicit knowledge gaps.',
            'Relationship extraction and catalyst classification are curated/deterministic, not autonomous LLM reasoning.',
            'No sourced competitor overlap, suppliers, geographic revenue fractions or regulatory-company mapping yet.',
            'Ownership percentage and full identity of LMG remain unresolved; do not assume 100% earnings exposure.',
            'Historical source dates are conservative availability assertions, not independently verified original postings.',
            'Historical activity does not establish continued exposure, capacity, margins or procurement eligibility.',
            'One dated policy report is not necessarily the first disclosure or an unanticipated market shock.',
            'Existing order-event experiments do not evaluate policy, trade, commodity, subsidiary or competitive-disruption predictions.',
            'No market outcome, comparable policy-event dataset, calibrated probability or independently verified alert is produced.'],
        'alert_delivery':False,'real_trading':False}
    payload['implementation_sha256']=store.fingerprint(Path(__file__).read_bytes())
    payload['snapshot_id']=store.fingerprint(payload)
    output.parent.mkdir(parents=True,exist_ok=True);output.write_text(json.dumps(payload,indent=2),encoding='utf-8')
    with store.connect(path) as db:db.execute('INSERT OR IGNORE INTO research_business_runs VALUES(?,?,?)',(payload['snapshot_id'],store.stamp(),store.encode(payload)))
    lines=['# Business knowledge and event-first discovery','',
        'Historical research demonstration, not a current stock recommendation, prediction or delivered alert.',
        '',f"Snapshot `{payload['snapshot_id']}`.",'',
        '| Measure | Count |','| --- | ---: |']+[f'| {k.replace("_"," ")} | {v} |' for k,v in payload['counts'].items()]
    for result in results:
        d=result['development'];lines+=['','## Real catalyst','',d['title'],'',f"Public timestamp asserted by the source: {d['public_at']}. [Official source]({d['source_url']}).",'',
            'The headline is mapped to a transmission-demand theme by an explicit curated rule. It is a multi-year plan, not a company contract. Its announced total is not company revenue.']
        for c in result['discovery']['candidates']:
            lines+=['',f"### {c['company']}",'',f"Named in catalyst: {c['company_mentioned_in_catalyst']}. Connection: {c['connection_type']}.",'',
                'Transmission hypothesis: '+c['economic_transmission'],'','Fundamental direction: '+c['fundamental_direction'],
                '','Financial materiality: undetermined. Historical policy comparables: not acquired. Market probability: unavailable.','',
                '| From | Relationship | To | Public by | Evidence |','| --- | --- | --- | --- | --- |']
            entities={e['id']:e for e in graph['entities']}
            for p in c['paths']:
                for edge in p:lines.append(f"| {entities[edge['subject']]['name']} | {edge['predicate']} | {entities[edge['object']]['name']} | {edge['known_from']} | [Page {edge['page']}]({edge['source_url']}) |")
            lines+=['','Counterarguments:']+['- '+x for x in c['counterarguments']]
            lines+=['','```text',c['preview'],'```']
    lines+=['','## Actual mapped relationships','',
        '| Subject | Relationship | Object | Source/page |','| --- | --- | --- | --- |']
    names={e['id']:e['name'] for e in graph['entities']}
    lines += [f"| {names[r['subject']]} | {r['predicate']} | {names[r['object']]} | [p. {r['page']}]({r['source_url']}) |" for r in graph['relationships']]
    lines+=['','Quotes, hashes, exact source IDs, scope, unknown ownership/revenue fractions and temporal qualifiers are retained in business_knowledge.json and SQLite. None is an independently approved fact.','',
        '## Coverage and gaps','',f'Coverage is evaluated at {as_of}; it is not a complete current company map.', '',
        '| Company | Eligible mapped dimensions | Unknown dimensions |','| --- | --- | --- |']
    lines += [f"| {r['company']} | {', '.join(k for k,v in r['dimensions'].items() if v) or 'None'} | {', '.join(r['unknown_dimensions'])} |" for r in payload['coverage']]
    lines+=['','## Limitations','']+['- '+x for x in payload['limitations']]
    lines+=['','Replay: `.venv\\Scripts\\python.exe -m tools.build_business_knowledge`. Acquisition is a separate explicit `--acquire-policy` option. The SQLite graph and this report do not alter the order-event experiment cohort, verified labels or alert gates.']
    output.with_name('BUSINESS_KNOWLEDGE.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    return payload


def current():
    return json.loads(OUTPUT.read_text(encoding='utf-8')) if OUTPUT.exists() else {'available':False,'scope':'Business knowledge has not been built'}
