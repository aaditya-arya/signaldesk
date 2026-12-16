"""Bounded offline evaluation of existing intelligence functions; never starts services.

Historical replay is not prospective validation. Raw inputs, cutoffs, calls and
assessments are frozen before a separate outcome-reveal command is permitted.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import time
from urllib.request import Request, urlopen

from server import business_intelligence as bi, research_store as store, screening, news_importance as importance
from server.public_research import acquire_company_knowledge, utc
from server.gemini import Gemini
from server.failures import classify

ROOT=Path(__file__).resolve().parents[1]
WORK=ROOT/'runtime/real-market-evaluation'
OUT=ROOT/'research/results/real-market-2026-12-12'
SETTINGS={'alert_preference':'highly_selective','min_order_cr':100,'max_alert_age_hours':24,'level1':False,'level2':True,'level3':False}


def save(path, value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf8')


def acquire():
    """Selection uses metadata/category and dates, never prices or later returns."""
    OUT.mkdir(parents=True,exist_ok=True)
    dest=OUT/'manifest.json'
    if dest.exists():raise ValueError('Manifest already frozen; use its existing cases')
    rows=json.loads((WORK/'nse-index-20261116-20261211.json').read_text(encoding='utf8'))
    cases=[]
    def nse(cid,category,symbol,desc,day):
        r=next(r for r in sorted(rows,key=lambda r:r['sort_date']) if r['symbol']==symbol and desc.lower() in r['desc'].lower() and r['sort_date'].startswith(day) and r.get('attchmntFile','').endswith('.pdf'))
        pub,basis=screening.publication(r['an_dt'],'nse',store.stamp())
        cases.append({'id':cid,'test_category':category,'title':r['sm_name'],'description':r['desc']+' '+r['attchmntText'],
            'url':r['attchmntFile'],'public_at':pub,'publication_basis':basis,'provider':'nse','publisher_symbol':symbol,
            'publisher_record':{k:v for k,v in r.items() if k not in ('voiceSummary','voiceUrl')}})
    cases.append({'id':'01','test_category':'business_closure','title':'Exclusive: Swiggy Instamart Plans To Exit 10 Cities Amid Business Restructuring',
        'description':'Original publisher report; anonymous-source plans and attributed company statements require separate evidential treatment.',
        'url':'https://inc42.com/buzz/swiggy-instamart-plans-to-exit-10-cities-amid-business-restructuring/',
        'public_at':'2026-12-08T18:29:59+00:00','publication_basis':'conservative_end_of_publication_day_IST; HTML published 16:32:59 and modified 17:23:36 IST; archived bytes unavailable',
        'provider':'journalism','pre_acquired_file':'swiggy-original.html'})
    nse('02','order_A','MANINDS','Bagging','2026-12-02')
    nse('03','order_B','LT','Bagging','2026-12-01')
    cases.append({'id':'04','test_category':'competitor_trade_restriction','title':'Final findings: Halo Isobutene-Isoprene Rubber imports',
        'description':'DGTR final findings concerning imports from China PR, Singapore and the United States of America.',
        'url':'https://www.dgtr.gov.in/sites/default/files/2026-12/Final%20Finding%20%28HIIR%29%20-%20NCV%20%281%29.pdf',
        'public_at':'2026-12-02T18:29:59+00:00','publication_basis':'DGTR official index date 02 Dec 2026; conservative end of day IST',
        'provider':'government','pre_acquired_file':'restriction.pdf'})
    cases.append({'id':'05','test_category':'commodity_pricing','title':'Domestic Natural Gas Price for December 2026',
        'description':'PPAC monthly domestic natural gas pricing notification.',
        'url':'https://ppac.gov.in/download.php?file=importantnews/1796060435_Dom_Gas_price_Dec_2026.pdf',
        'public_at':'2026-11-30T18:29:59+00:00','publication_basis':'document date 30 Nov 2026; date-only bound, upload timing not independently archived',
        'provider':'government','pre_acquired_file':'commodity.pdf'})
    nse('06','earnings','HEADSUP','Integrated Filing','2026-12-02')
    nse('07','debt','DMART','General Updates','2026-12-07')
    cases.append({'id':'08','test_category':'government_policy','title':'Monetary Policy Committee Resolution December 2 to 4, 2026',
        'description':'RBI monetary policy statement.',
        'url':'https://www.rbi.org.in/scripts/BS_PressReleaseDisplay.aspx?prid=64116',
        'public_at':'2026-12-04T18:29:59+00:00','publication_basis':'official document date; conservative end-of-day IST; intraday release time not independently archived',
        'provider':'rbi','pre_acquired_file':'rbi-policy.html'})
    nse('09','acquisition','AXISCADES','Acquisition','2026-12-01')
    nse('10','administrative','COFORGE','Trading Window','2026-12-05')
    errors=[]
    for case in cases:
        try:
            if case.get('pre_acquired_file'):
                raw=(WORK/case['pre_acquired_file']).read_bytes();ctype='application/pdf' if raw.startswith(b'%PDF') else 'text/html'
                origin='fresh_public_HTTP_acquisition_stored_before_manifest'
            else:
                with urlopen(Request(case['url'],headers={'User-Agent':'SignalDesk research/1.0'}),timeout=30) as response:
                    raw=response.read();ctype=response.headers.get_content_type()
                origin='fresh_public_HTTP_acquisition'
            file=OUT/'sources'/(case['id']+('.pdf' if raw.startswith(b'%PDF') else '.html'));file.parent.mkdir(exist_ok=True)
            file.write_bytes(raw)
            case.update(source_file=str(file.relative_to(ROOT)),source_sha256=hashlib.sha256(raw).hexdigest(),content_type=ctype,
                acquisition_origin=origin,acquired_at=store.stamp())
        except Exception as exc:case['acquisition_error']=type(exc).__name__+': '+str(exc)[:200];errors.append(case['id'])
    manifest={'frozen_at':store.stamp(),'selection':'User-required Swiggy case plus distinct development types, named issuer/date metadata; no returns used. Ordinary results and routine repayment included. Category labels never sent as expected answers.',
        'mode':'historical_replay_not_prospective_or_independent_prediction_validation','cases':cases,
        'constraints':{'maximum_provider_calls':64,'max_calls_per_case':8,'automatic_correction_reruns':0,'external_delivery':False,'service_start':False},
        'acquisition_errors':errors}
    save(dest,manifest);print('Frozen manifest',len(cases),'acquisition errors',errors,flush=True)


def workspace(case):
    """Copy only dated knowledge and its source bytes. Never mutate production."""
    path=WORK/f"case-{case['id']}.sqlite3"
    screening.initialize(path)
    with store.connect(bi.DB,readonly=True) as source,store.connect(path) as target:
        if target.execute("SELECT 1 FROM research_meta WHERE key='evaluation_base_copied'").fetchone():return path
        source_ids=set()
        for table,date in [('research_generated_claims','known_from'),('research_facts','public_at')]:
            for r in source.execute(f'SELECT * FROM {table} WHERE {date} IS NOT NULL'):
                if utc(r[date])>utc(case['public_at']):continue
                p=json.loads(r['payload']);sid=r['source_id'] if table=='research_generated_claims' else p.get('source_id')
                if sid:source_ids.add(sid)
                source_ids.update(p.get('component_source_ids') or [])
                # Claims carry a foreign-key source, so add them after source copying.
        for sid in sorted(source_ids):
            s=source.execute('SELECT * FROM research_sources WHERE id=?',(sid,)).fetchone()
            if s:
                a=source.execute('SELECT * FROM research_artifacts WHERE sha256=?',(s['sha256'],)).fetchone()
                target.execute('INSERT OR IGNORE INTO research_artifacts VALUES(?,?,?)',tuple(a))
                target.execute('INSERT OR IGNORE INTO research_sources VALUES(?,?,?,?,?)',tuple(s))
        for table,date in [('research_generated_claims','known_from'),('research_facts','public_at')]:
            for r in source.execute(f'SELECT * FROM {table} WHERE {date} IS NOT NULL'):
                if utc(r[date])<=utc(case['public_at']):target.execute(f"INSERT OR IGNORE INTO {table} VALUES({','.join('?' for _ in r)})",tuple(r))
        for r in source.execute('SELECT * FROM research_prices WHERE day<?',(case['public_at'][:10],)):
            target.execute('INSERT OR IGNORE INTO research_prices VALUES(?,?,?,?,?)',tuple(r)) if len(r)==5 else target.execute('INSERT OR IGNORE INTO research_prices VALUES(?,?,?,?)',tuple(r))
        target.execute("INSERT INTO research_meta VALUES('evaluation_base_copied',?)",(store.encode({'cutoff':case['public_at']}),))
    return path


def price_evidence(path):
    """Retain original receipts needed to validate copied historical bars."""
    with store.connect(path) as target,store.connect(bi.DB,readonly=True) as source:
        ids={json.loads(r[0]).get('source_id') for r in target.execute('SELECT payload FROM research_prices')}
        for sid in ids:
            if not sid or target.execute('SELECT 1 FROM research_sources WHERE id=?',(sid,)).fetchone():continue
            s=source.execute('SELECT * FROM research_sources WHERE id=?',(sid,)).fetchone()
            if not s:raise ValueError('Historical price evidence is absent from original database')
            a=source.execute('SELECT * FROM research_artifacts WHERE sha256=?',(s['sha256'],)).fetchone()
            target.execute('INSERT OR IGNORE INTO research_artifacts VALUES(?,?,?)',tuple(a))
            target.execute('INSERT OR IGNORE INTO research_sources VALUES(?,?,?,?,?)',tuple(s))


def run(case_id=None):
    from .complete_intelligence_cycles import comparable_memory,price_series
    from server.product import resolve_identity,discover_by_product_terms
    from server.live_paper import factual_news
    manifest=json.loads((OUT/'manifest.json').read_text(encoding='utf8'))
    cases=manifest['cases']
    if (OUT/'supplemental-manifest.json').exists():
        cases=cases+json.loads((OUT/'supplemental-manifest.json').read_text(encoding='utf8'))['cases']
    if case_id:cases=[c for c in cases if c['id']==case_id]
    for case in cases:
        recovery=OUT/f"source-recovery-{case['id']}.json"
        if recovery.exists():
            receipt=json.loads(recovery.read_text(encoding='utf8'))
            case={**case,'original_acquisition_error':case.get('acquisition_error'),'source_recovery':receipt,
                'source_file':receipt['source_file'],'source_sha256':receipt['sha256'],'content_type':receipt['content_type']}
            case.pop('acquisition_error',None)
        resultfile=OUT/'cases'/f"{case['id']}.json"
        if resultfile.exists():print(case['id'],'already frozen; skipped',flush=True);continue
        used=sum(json.loads(p.read_text(encoding='utf8')).get('provider_requests',0) for p in (OUT/'cases').glob('*.json')) if (OUT/'cases').exists() else 0
        if used>=64:print('Overall call ceiling reached',flush=True);break
        started=store.stamp();clock=time.monotonic();result={'case_id':case['id'],'started_at':started,'mode':manifest['mode'],'input':case,'no_outcomes_revealed':True}
        client=None
        try:
            if case.get('acquisition_error'):raise ValueError(case['acquisition_error'])
            path=workspace(case)
            price_evidence(path)
            raw=(ROOT/case['source_file']).read_bytes();sid='real-market-'+case['id']+'-'+case['source_sha256'][:20]
            store.source(path,sid,'historical_evaluation_document',case['url'],raw,{'public_at':case['public_at'],'provenance':case['provider'],'replay_not_prospective':True},case['content_type'])
            pack=bi.source_pack(bi.read_source(path,sid),case['public_at'],max_chars=16000,max_pages=8)
            save(OUT/'packs'/f"{case['id']}.json",pack)
            result['source_pack']=pack
            event={'id':store.fingerprint(case['url']),'title':case['title'],'description':case['description'],'url':case['url'],
                'provider':case['provider'],'published_at':case['public_at'],'acquired_at':started,'source_sha256':case['source_sha256'],
                'document_source_id':sid,'historical_replay':True}
            result['relevance']=screening.relevance(event)
            if result['relevance'].startswith('filtered'):
                result['assessment']=screening.freeze(path,event,decision='filtered',reason=result['relevance'])
                result['suppression_reason']=result['relevance'];continue
            if not pack['pages']:raise ValueError('No extractable source text; existing pipeline has no OCR stage for this scanned document')
            client=Gemini(max_calls=min(8,64-used),timeout=45,max_retries=1,max_output_tokens=6144)
            interpretation,cid=bi.invoke(client,path,'classification',screening.INTERPRET,{'documents':[pack]},screening.BatchInterpretation)
            item=next(i for i in interpretation.items if i.event_id==sid)
            for cite in item.development.evidence:bi.check_citation(cite,[pack])
            direct=[];knowledge=[];discovery=[]
            for mention in item.company_mentions:
                bi.check_citation(mention.evidence,[pack])
                if mention.connection!='direct':continue
                identity=resolve_identity({'title':mention.company_name,'description':''})
                if identity and identity.get('ticker'):
                    company=identity['ticker'];direct.append(company)
                    knowledge.append(acquire_company_knowledge(path,company,cutoff=case['public_at'],llm_client=client if client.max_calls-client.calls>=5 else None,max_requests=4))
                    if client.max_calls-client.calls>=4:
                        try:bi.extract_profile(client,path,company,[pack])
                        except Exception as exc:result.setdefault('profile_failures',[]).append(classify(exc))
            if not direct:
                discovery=discover_by_product_terms([item.development.title,*item.development.products],limit=2)
                for candidate in discovery:
                    knowledge.append(acquire_company_knowledge(path,candidate['ticker'],cutoff=case['public_at'],llm_client=None,max_requests=3))
            result.update(company_mentions=item.model_dump()['company_mentions'],direct_company_ids=direct,knowledge_acquisition=knowledge,product_discovery=discovery)
            financial=importance.context(path,direct[0],case['public_at']) if direct else {}
            result['financial_context']=financial
            record=next((r for r in client.attempts if r['id']==cid),None)
            if record is None:
                with store.connect(path,readonly=True) as db:record=json.loads(db.execute('SELECT payload FROM research_generative_calls WHERE id=?',(cid,)).fetchone()[0])
            analysis=bi.analyze(client,path,pack,classification_record=record,knowledge_cutoff=case['public_at'],allow_pending_review=True,
                company_mentions=item.model_dump()['company_mentions'],direct_company_ids=direct,financial_context=financial or None)
            analysis['analysis_mode']='historical_replay_controlled_inputs_not_prospective'
            memorypath=ROOT/'runtime/active-research/external-memory.json'
            memory=json.loads(memorypath.read_text(encoding='utf8')) if memorypath.exists() else []
            analysis['historical_memory_candidates']=comparable_memory(analysis,memory,price_series(path),path=path)
            review=analysis.get('financial_review') or {};hyp=analysis['reasoning']['hypotheses']
            decision='abstain' if not hyp else 'retain_pending_critique' if analysis['financial_review_status']!='completed' else 'retain_critique_flagged' if review.get('unsupported_or_overstated_claims') else 'research_candidate'
            result['assessment']=screening.freeze(path,event,decision=decision,reason='Historical replay; not a prospective or independently verified prediction',analysis=analysis)
            fact=factual_news(event,pack,SETTINGS);gate=importance.assess(event,pack,fact,SETTINGS,financial_context=financial,analysis=analysis)
            result.update(fast_fact=fact,importance=gate,telegram_preview=importance.render(event,gate,fact,analysis),preview_only=True,
                leakage_checks={'future_retrieved_claims':[c['id'] for c in analysis['retrieval']['claims'] if utc(c['known_from'])>utc(case['public_at'])],
                    'historical_outcome_labels_hidden_during_reasoning':True,'pretraining_contamination_cannot_be_excluded':True})
        except Exception as exc:result['failure']=classify(exc)
        finally:
            result.update(frozen_at=store.stamp(),processing_seconds=round(time.monotonic()-clock,3),provider_requests=client.calls if client else 0,
                model_attempts=[{k:v for k,v in a.items() if k not in ('request','response','input_evidence','output')} for a in (client.attempts if client else [])])
            save(resultfile,result)
            resultfile.with_suffix('.sha256').write_text(hashlib.sha256(resultfile.read_bytes()).hexdigest(),encoding='ascii')
            print(case['id'],'frozen',result.get('assessment',{}).get('decision',result.get('failure')),result['provider_requests'],'requests',result['processing_seconds'],'seconds',flush=True)


def finalize(case_id):
    """Repair evaluation post-processing only; retain all original model outputs."""
    from .complete_intelligence_cycles import comparable_memory,price_series
    from server.live_paper import factual_news
    file=OUT/'cases'/f'{case_id}.json';result=json.loads(file.read_text(encoding='utf8'))
    if result.get('failure',{}).get('message')!='Source not retained':raise ValueError('Not an eligible evaluation post-processing failure')
    case=result['input'];path=WORK/f'case-{case_id}.sqlite3';price_evidence(path)
    with store.connect(path,readonly=True) as db:
        matches=[json.loads(r[0]) for r in db.execute('SELECT payload FROM research_economic_analyses')]
    analysis=next(a for a in matches if a['event_source']['source_url']==case['url'])
    analysis['analysis_mode']='historical_replay_controlled_inputs_not_prospective'
    memory=json.loads((ROOT/'runtime/active-research/external-memory.json').read_text(encoding='utf8'))
    analysis['historical_memory_candidates']=comparable_memory(analysis,memory,price_series(path),path=path)
    pack=result['source_pack'];started=result['started_at'];event={'id':store.fingerprint(case['url']),'title':case['title'],'description':case['description'],'url':case['url'],'provider':case['provider'],'published_at':case['public_at'],'acquired_at':started,'source_sha256':case['source_sha256'],'document_source_id':pack['source_id'],'historical_replay':True}
    h=analysis['reasoning']['hypotheses'];review=analysis.get('financial_review') or {}
    decision='abstain' if not h else 'retain_pending_critique' if analysis['financial_review_status']!='completed' else 'retain_critique_flagged' if review.get('unsupported_or_overstated_claims') else 'research_candidate'
    result['assessment']=screening.freeze(path,event,decision=decision,reason='Historical replay; existing model output recovered after evaluation receipt-copy error',analysis=analysis)
    fact=factual_news(event,pack,SETTINGS);gate=importance.assess(event,pack,fact,SETTINGS,financial_context=result.get('financial_context'),analysis=analysis)
    result.update(importance=gate,telegram_preview=importance.render(event,gate,fact,analysis),preview_only=True,
        leakage_checks={'future_retrieved_claims':[c['id'] for c in analysis['retrieval']['claims'] if utc(c['known_from'])>utc(case['public_at'])],'historical_outcome_labels_hidden_during_reasoning':True,'pretraining_contamination_cannot_be_excluded':True})
    old=OUT/'harness-errors'/f'{case_id}-missing-price-source.json';old.parent.mkdir(exist_ok=True);old.write_bytes(file.read_bytes())
    result['postprocessing_recovery']={'original':str(old.relative_to(ROOT)),'original_sha256':hashlib.sha256(old.read_bytes()).hexdigest(),'new_provider_requests':0,'original_error':result.pop('failure')}
    result['frozen_at']=store.stamp();save(file,result);file.with_suffix('.sha256').write_text(hashlib.sha256(file.read_bytes()).hexdigest(),encoding='ascii')
    print(case_id,'recovered existing analysis; zero new provider requests',decision,flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=['acquire','run','finalize']);parser.add_argument('--case')
    args=parser.parse_args()
    if args.action=='acquire':acquire()
    elif args.action=='finalize':finalize(args.case)
    else:run(args.case)


if __name__=='__main__':main()
