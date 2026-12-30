"""Retained economic runs -> dated external memory, observed outcomes and abstention.

Outcome arithmetic observes real source-bound bars; it does not infer causality,
independent verification, strategy profitability or a calibrated probability.
"""
import argparse
import json
import re
import math
import time as clock_time
from datetime import datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from typing import Literal
from pydantic import Field

from server import business_intelligence as bi, research_store as store

MEMORY = bi.ROOT/'runtime/active-research/external-memory.json'
OUTPUT = bi.RESULTS/'intelligence_cycles.json'
COMPARABILITY=bi.ROOT/'runtime/active-research/comparability-assessments.json'
IST = ZoneInfo('Asia/Kolkata')


class Comparison(bi.Closed):
    subject_source_id:str
    prior_event_id:str
    relation:Literal['same_mechanism','same_policy_chain','context_only','unrelated']
    explanation:str


class Comparability(bi.Closed):
    comparisons:list[Comparison]=Field(max_length=20)


def assess_comparability(client):
    current=json.loads(OUTPUT.read_text(encoding='utf-8'))
    pairs=[]
    for cycle in current['cycles']:
        for prior in cycle.get('historical_candidates',cycle['historical_comparisons']):
            if not prior.get('development'):continue
            pairs.append({'subject_source_id':cycle['source']['source_id'],'prior_event_id':prior['event_id'],
                'subject_development':cycle['development'],'prior_development':prior['development'],
                'subject_public_at':cycle['source']['public_at'],'prior_public_at':prior['public_at']})
    value,cid=bi.invoke(client,bi.DB,'economic_reasoning',
        '''Assess historical comparability for EVERY supplied subject/prior pair.
Use only supplied source-grounded event interpretations; return the exact IDs.
Different economic mechanisms are unrelated even if both mention India, growth, government,
industry, financial markets or positive sentiment. Distinguish the same mechanism,
linked proposal/final disclosures of one policy, weak context/anticipation, and unrelated.
Context-only material is not an independent matched event. Ceremonial greetings are not
financial shocks. Explain limitations. Outcomes and expected labels are intentionally
withheld so candidates cannot be selected for favorable returns. No probability or
company-beneficiary prediction.''',{'pairs':pairs},Comparability)
    supplied={(p['subject_source_id'],p['prior_event_id']) for p in pairs}
    returned={(p.subject_source_id,p.prior_event_id) for p in value.comparisons}
    if supplied!=returned or len(value.comparisons)!=len(pairs):
        raise ValueError('Comparability output must cover supplied pairs exactly once')
    result={'created_at':store.stamp(),'call_id':cid,'inputs':pairs,'output':value.model_dump(),
        'independently_verified':False,'method':'automated_semantic_check_not_independent_economic_validation',
        'outcomes_supplied_to_model':False}
    COMPARABILITY.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    return result


def vetted_memory(candidates,analysis):
    if not COMPARABILITY.exists():return []
    review=json.loads(COMPARABILITY.read_text(encoding='utf-8'))
    rows=[]
    for candidate in candidates:
        pair=next((p for p in review['inputs'] if p['subject_source_id']==analysis['event_source']['source_id'] and p['prior_event_id']==candidate['event_id']),None)
        if not pair or store.fingerprint(pair['subject_development'])!=store.fingerprint(analysis['development']) or store.fingerprint(pair['prior_development'])!=store.fingerprint(candidate.get('development')):continue
        assessment=next(p for p in review['output']['comparisons'] if p['subject_source_id']==pair['subject_source_id'] and p['prior_event_id']==pair['prior_event_id'])
        if assessment['relation']=='unrelated':continue
        rows.append({**candidate,'semantic_assessment':assessment,'comparability_call_id':review['call_id'],
            'distinct_same_mechanism_event_candidate':assessment['relation']=='same_mechanism',
            'statistical_independence_established':False})
    return rows
HISTORY = [
    {'id':'rbi-april-2025','url':'https://www.rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid=60177',
     'public_at':'2025-04-09T23:59:59+05:30','required_text':'6.00',
     'publication_basis':'Official governor statement date, conservative end of IST day, not exact first release'},
    {'id':'connected-vehicles-proposal-2024','url':'https://www.govinfo.gov/content/pkg/FR-2024-09-26/html/2024-21903.htm',
     'public_at':'2024-09-26T23:59:59-04:00','required_text':'proposed',
     'publication_basis':'Federal Register issue date; prior announcement and policy-chain overlap must be considered'},
    {'id':'transmission-earlier-context-2024','url':'https://www.pib.gov.in/PressReleseDetailm.aspx?PRID=2017271&lang=2&reg=48',
     'public_at':'2024-04-05T19:17:00+05:30','required_text':'500 GW',
     'publication_basis':'Original government posted date/time; prior planning context, not necessarily a new investment shock'},
]


def acquire_prices(symbols):
    """Explicit small fresh acquisition for discovered stable bank identities only."""
    from server.smartapi import SmartAPI,resolve,load_env,MASTER
    if not symbols or len(symbols)>2 or any(x not in {'ICICIBANK-EQ','LICHSGFIN-EQ'} for x in symbols):
        raise ValueError('This bounded study permits only the two newly discovered bank/HFC instruments')
    load_env(bi.ROOT/'.env')
    report={'created_at':store.stamp(),'attempts':[],'series':[],'errors':[],
        'cache_fallback':False,'instrument_master_reuse':'explicit_retained_master',
        'price_start':'2024-03-01','price_end':'2025-07-31'}
    out=bi.ROOT/'runtime/active-research'/('market-acquisition-'+store.fingerprint(report)[:12]+'.json')
    def save():out.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    def observer(record):report['attempts'].append(record);save()
    try:
        master_bytes=(bi.ROOT/'runtime/angel-instrument-master.json').read_bytes()
        master=json.loads(master_bytes)
        report['master_sha256']=store.artifact(bi.DB,MASTER,master_bytes,'application/json')
        api=SmartAPI(base='https://apiconnect-v2.angelone.in',observer=observer)
        for symbol in symbols:
            identity=resolve(master,'NSE',symbol)
            clock_time.sleep(4)
            bars=api.candles('NSE',identity['token'],'ONE_DAY',datetime(2024,3,1,tzinfo=IST),datetime(2025,7,31,23,59,tzinfo=IST))
            if not bars:raise ValueError('Provider returned no historical prices')
            batch=store.fingerprint({'identity':identity,'bars':bars,'acquired_at':report['attempts'][-1]['at']})
            sid='active-prices-'+symbol+'-'+batch[:16]
            content={'identity':identity,'rows':bars,'diagnostic':report['attempts'][-1],
                'fresh_acquisition':True,'adjustment':'unknown'}
            digest=store.source(bi.DB,sid,'fresh_market',api.base+'/rest/secure/angelbroking/historical/v1/getCandleData',
                store.encode(content).encode(),{'symbol':symbol,'batch':batch,'fresh':True},'application/json')
            with store.connect(bi.DB) as db:
                for raw in bars:
                    bar=dict(zip(['timestamp','open','high','low','close','volume'],raw))
                    if any(not isinstance(bar[k],(int,float)) or not math.isfinite(bar[k]) or bar[k]<=0 for k in ['open','high','low','close']):
                        raise ValueError('Invalid fresh historical bar; transaction aborted')
                    day=datetime.fromisoformat(raw[0]).astimezone(IST).date().isoformat()
                    row={'symbol':symbol,'day':day,'bar':bar,'source_id':sid,'source_sha256':digest,'adjustment':'unknown'}
                    db.execute('INSERT INTO research_prices VALUES(?,?,?,?)',(batch,symbol,day,store.encode(row)))
            report['series'].append({'symbol':symbol,'identity':identity,'source_id':sid,'sha256':digest,'bars':len(bars),'batch':batch})
            save()
    except Exception as exc:
        report['errors'].append({'type':type(exc).__name__,'message':str(exc)[:900]})
    report['completed_at']=store.stamp();save()
    print(json.dumps({'fresh_price_series':report['series'],'failures':report['errors'],'cache_fallback':False},ensure_ascii=True),flush=True)
    return report


def acquire_history():
    from tools.epc_backfill import Acquisition, ALLOWED
    from bs4 import BeautifulSoup
    ALLOWED.update({'www.govinfo.gov','www.rbi.org.in'})
    client=Acquisition(bi.DB)
    records=json.loads(MEMORY.read_text(encoding='utf-8')) if MEMORY.exists() else []
    for spec in HISTORY:
        if any(r['id']==spec['id'] and r.get('source_id') for r in records):continue
        result={**spec,'collected_at':store.stamp()}
        try:
            content,ctype,reused=client.fetch(spec['url'],reuse=False)
            body=BeautifulSoup(content,'html.parser').get_text(' ',strip=True)
            if spec['required_text'].casefold() not in body.casefold():
                raise ValueError('Expected original source content absent; possible access challenge, not a historical event')
            sid='external-history-'+store.fingerprint(content)[:24]
            store.source(bi.DB,sid,'external_historical_development',spec['url'],content,
                {'public_at':spec['public_at'],'publication_basis':spec['publication_basis']},ctype)
            result.update(source_id=sid,source_sha256=store.fingerprint(content),acquisition='fresh_public_request',reused=reused,
                text=body[:100000],status='source_retained_unclassified')
        except Exception as exc:
            result.update(status='acquisition_failed',error_type=type(exc).__name__,message=str(exc)[:500])
        records.append(result)
        MEMORY.parent.mkdir(parents=True,exist_ok=True)
        MEMORY.write_text(json.dumps(records,indent=2,ensure_ascii=False),encoding='utf-8')
        print(json.dumps({'history':spec['id'],'status':result['status']},ensure_ascii=True),flush=True)


def classify_history(client):
    records=json.loads(MEMORY.read_text(encoding='utf-8'))
    for row in records:
        if not row.get('source_id') or row.get('development'):continue
        try:
            pack=bi.source_pack(bi.read_source(bi.DB,row['source_id']),row['public_at'],max_chars=14000,
                focus=row['id'].replace('-',' '))
            value,cid=bi.invoke(client,bi.DB,'classification',
                '''Interpret this earlier official development. Preserve proposal/final/implementation
status and previously known information. Return 1-3 short verbatim quotes copied exactly from
supplied pages/blocks. State economic scope and effective dates without company predictions.
Do not treat earlier policy plans as confirmed company orders.''',{'documents':[pack]},bi.Development)
            for cite in value.evidence:bi.check_citation(cite,[pack])
            row.update(development=value.model_dump(),classification_call_id=cid,status='classified_provisional')
        except Exception as exc:
            row['classification_failure']={'type':type(exc).__name__,'message':str(exc)[:500]}
        MEMORY.write_text(json.dumps(records,indent=2,ensure_ascii=False),encoding='utf-8')
        print(json.dumps({'history':row['id'],'status':row['status'],'classified':bool(row.get('development'))}),flush=True)


def resume_study(client):
    """Fixed bounded work list, not a collector. No expected company/direction labels."""
    from server import active_research
    for packet_path in sorted((bi.ROOT/'runtime/active-research').glob('*-dated-pack.json')):
        packet=json.loads(packet_path.read_text(encoding='utf-8'))
        try:
            selections=[json.loads(p.read_text(encoding='utf-8')) for p in (bi.ROOT/'runtime/active-research').glob('*-selection-*.json')]
            selected=next(c for selection in selections for c in selection['candidates'] if c['source_url']==packet['pack']['source_url'])
            original=bi.read_source(bi.DB,packet['pack']['source_id'])
            if original['sha256']!=packet['pack']['source_sha256']:raise ValueError('Selected active source hash changed')
            retained=bi.ROOT/'runtime/inference/profiles'/(selected['company_id']+'-'+store.fingerprint([packet['pack']])+'.json')
            if retained.exists():
                print(json.dumps({'stage':'active_profile','company':selected['company_id'],'status':'explicit_retained_profile_reuse'}),flush=True)
                continue
            result=bi.extract_profile(client,bi.DB,selected['company_id'],[packet['pack']],
                research_focus='Disclosed floating rate loan assets, borrowing costs, interest repricing, funding mix and financial sensitivity. Short exact quotes; do not assume rate cuts are positive for lenders.')
            active_research.write('extraction','india-repo-june-2025',{'company_id':selected['company_id'],
                'call_id':result['call_id'],'accepted_claims':len(result['claims']),
                'rejected_claims':result['rejected_claims'],'date_assertion':packet['date_assertion']})
        except Exception as exc:print(json.dumps({'stage':'active_profile','status':'blocked','reason':str(exc)}),flush=True)
    classify_history(client)
    events=json.loads((bi.ROOT/'research/business-intelligence-study.json').read_text())['events']
    for event_id in ['india-repo-june-2025','india-flat-steel-safeguard-2025','external-development-2024-09-14']:
        event=next(e for e in events if e['id']==event_id)
        pack=bi.source_pack(bi.read_source(bi.DB,event['source_id']),event['public_at'],max_chars=18000)
        retained=None
        if event_id=='india-repo-june-2025':
            with store.connect(bi.DB,readonly=True) as db:
                records=[json.loads(r[0]) for r in db.execute("SELECT payload FROM research_generative_calls WHERE role='classification' ORDER BY created_at DESC")]
            for record in records:
                if not record.get('application_schema_valid'):continue
                original=json.loads(record['request']['contents'][0]['parts'][0]['text'])['documents'][0]
                if original['source_id']==event['source_id']:
                    try:
                        for cite in record['output']['evidence']:bi.check_citation(cite,[original])
                    except ValueError:continue
                    retained,pack=record,original
                    break
        try:
            result=bi.analyze(client,bi.DB,pack,classification_record=retained)
            print(json.dumps({'event':event_id,'analysis_id':result['id'],'hypotheses':len(result['reasoning']['hypotheses']),'status':'analysis_executed_not_independently_verified'}),flush=True)
        except Exception as exc:print(json.dumps({'event':event_id,'status':'blocked','reason':str(exc)[:900]}),flush=True)


def price_series(path, *, symbols=None):
    series={}
    originals={}
    sym_set=set(symbols) if symbols is not None else None
    with store.connect(path,readonly=True) as db:
        if sym_set is not None:
            if not sym_set:return series
            ph=','.join('?' for _ in sym_set)
            query=f"SELECT payload,batch FROM research_prices WHERE json_extract(payload,'$.symbol') IN ({ph}) ORDER BY json_extract(payload,'$.source_id'), batch"
            cursor=db.execute(query,tuple(sorted(sym_set)))
        else:
            cursor=db.execute("SELECT payload,batch FROM research_prices ORDER BY json_extract(payload,'$.source_id'), batch")
        for item in cursor:
            row=json.loads(item[0]);row['batch']=item[1]
            if sym_set is not None and row.get('symbol') not in sym_set:continue
            sid=row['source_id']
            if sid not in originals:
                if len(originals)>=4:
                    originals.pop(next(iter(originals)))
                original=bi.read_source(path,sid)
                body=json.loads(original['content'])
                originals[sid]=(original['sha256'],{r[0]:r for r in body['rows']})
            digest,raw=originals[sid]
            bar=row['bar']
            expected=[bar[k] for k in ['timestamp','open','high','low','close','volume']]
            if row['source_sha256']!=digest or raw.get(bar['timestamp'])!=expected:
                raise ValueError('Normalized price bar does not match its retained original source')
            variants=series.setdefault(row['symbol'],{}).setdefault(row['day'],[])
            variants.append(row)
    originals.clear()
    return series


def observe(series,symbol,public_at,holding_sessions=5):
    if not 1<=holding_sessions<=60:raise ValueError('Holding sessions must be between 1 and 60')
    cutoff=datetime.fromisoformat(public_at).astimezone(IST)
    market='Nifty 50'
    if symbol not in series:return {'status':'unavailable','reason':'No retained price series for this historical company identity','symbol':symbol}
    if market not in series:return {'status':'unavailable','reason':'No retained benchmark series'}
    # Conservative daily-bar observation: next session strictly after event's IST day.
    # This misses any intraday announcement reaction rather than trading before knowledge.
    market_days=sorted(series[market])
    possible=[d for d in market_days if d>cutoff.date().isoformat()]
    if len(possible)<holding_sessions:return {'status':'unavailable','reason':'Insufficient subsequent sessions'}
    days=possible[:holding_sessions];entry,exit=days[0],days[-1]
    points={}
    for name in (symbol,market):
        for day in days:
            values=series[name].get(day,[])
            if not values:return {'status':'unavailable','reason':'Missing aligned stock/benchmark daily bar','symbol':name,'day':day}
            unique={store.encode(v['bar']) for v in values}
            if len(unique)!=1:return {'status':'unavailable','reason':'Conflicting retained price versions','symbol':name,'day':day}
            points[(name,day)]=values[0]
            if any(isinstance(values[0]['bar'][k],bool) or not math.isfinite(values[0]['bar'][k]) or values[0]['bar'][k]<=0 for k in ['open','high','low','close']):
                return {'status':'unavailable','reason':'Invalid OHLC price','symbol':name,'day':day}
    if any(points[(symbol,d)]['bar']['volume']<=0 for d in days):
        return {'status':'unavailable','reason':'Zero stock volume in observation window'}
    legs={}
    for name in (symbol,market):
        start,end=points[(name,entry)],points[(name,exit)]
        legs[name]={'entry_open':start['bar']['open'],'exit_close':end['bar']['close'],
            'return_pct':100*(end['bar']['close']/start['bar']['open']-1),
            'entry_source_id':start['source_id'],'exit_source_id':end['source_id'],
            'entry_sha256':start['source_sha256'],'exit_sha256':end['source_sha256'],
            'batch_ids':sorted({points[(name,d)]['batch'] for d in days})}
    return {'status':'provisional_real_bars_adjustment_unverified','symbol':symbol,'benchmark':market,
        'holding_sessions':holding_sessions,'entry_day':entry,'exit_day':exit,
        'outcome_available_at':datetime.combine(datetime.fromisoformat(exit).date(),time(15,30),IST).isoformat(),
        'legs':legs,'excess_return_pp':legs[symbol]['return_pct']-legs[market]['return_pct'],
        'assumed_long_return_after_50bps_cost_pct':legs[symbol]['return_pct']-.5,
        'cost_scenario':'Illustrative 50bps round trip only, not instrument-specific costs or a recommended trade',
        'acquisition_mode':'explicit_retained_actual_broker_data_reuse_not_fresh_acquisition',
        'corporate_action_adjustments':'unknown','independently_verified':False,
        'interpretation':'Descriptive observation; not causation, an executable strategy, or an order-training label'}


def _mechanism_bucket(text):
    t = (text or '').lower()
    for bucket, pat in [
        ('cancellation', r'cancel.*order|order.*cancel|terminat.*contract'),
        ('business_closure', r'clos(?:e|ure|ing)\b.{0,90}\b(?:business|plant|facility|operations)|(?:discontin|cessation of operations|shut down|wind down|operating footprint|exit.{0,30}(?:market|operations|cities))'),
        ('refinancing', r'\brefinanc|debt repayment|loan repayment|redeem.{0,45}\b(?:debentures|bonds)'),
        ('order_or_ppa', r'\bppa\b|power purchase|\bmw\b|order\s+(?:win|award|secured|received|bagged|worth)|work order|\bloi\b|\bloa\b|\bepc\b|solar rooftop|contract\s+(?:award|secured|worth)'),
        ('insolvency_debt', r'\bibc\b|\bnclat\b|\bnclt\b|insolvency|\bcirp\b|winding up|debt default'),
        ('regulatory_restriction', r'cease\s+and\s+desist|import alert|warning letter|\busfda\b|licen[cs]e.{0,25}(?:cancel|revok)|debarred|section\s+45l|section\s+30a|monetary penalty'),
        ('acquisition_merger', r'\bacquisit|\bacquire\b|merger|amalgamat|demerger|stake\s+purchase'),
        ('earnings_results', r'financial results|quarterly results|\bpat\b|\bebitda\b|net profit|revenue.{0,20}(?:rose|jumped|grew|fell|dropped|declin)'),
        ('monetary_policy', r'repo rate|monetary policy|\bmpc\b|\bsdf\b|\bmsf\b|policy rate'),
        ('trade_tariff', r'anti.?dumping|safeguard duty|\bdgtr\b|import duty|tariff|export restriction|connected vehicle'),
        ('commodity_input', r'\bcopper\b|\batf\b|aviation turbine|crude oil|commodity price|cable.*price\s+(?:hike|cut)|price\s+(?:hike|cut)'),
        ('government_policy', r'cabinet|national electricity plan|manufacturing scheme|outlay|\bpli\b|ministry of'),
    ]:
        if re.search(pat, t):
            return bucket
    return 'other'


def comparable_memory(analysis,memory,series,*,path=None):
    cutoff=datetime.fromisoformat(analysis['event_source']['public_at'])
    subj_companies={h['company_id'] for h in analysis.get('reasoning',{}).get('hypotheses',[])}
    # Fast indexed MiniLM ONNX semantic + mechanism + stage + scale retrieval when persistent DB is supplied.
    if path is not None:
        try:
            from server import semantic_index
            indexed = semantic_index.search_historical(analysis, epc_path=Path(path), external_memory=memory, limit=5)
            if indexed is not None:
                shortlist = []
                seen_sha = set()
                for item in indexed:
                    sha = item.get('source_sha256') or item['source_id']
                    if sha in seen_sha:
                        continue
                    seen_sha.add(sha)
                    item.setdefault('interpretation', 'MiniLM semantic + mechanism matched prior development; comparability remains provisional')
                    item.setdefault('outcomes', [])
                    item.setdefault('same_policy_chain_caveat', 'Related disclosures and duplicate events are not independent samples')
                    shortlist.append(item)
                    if len(shortlist) >= 3:
                        break
                if shortlist and any(row['companies'] for row in shortlist):
                    vendor_symbols = company_symbols()
                    for row in shortlist:
                        for company_id in row['companies']:
                            symbol = vendor_symbols.get(company_id)
                            if not symbol or any(o.get('holding_sessions')==5 and o.get('company_id')==company_id for o in row['outcomes']):
                                continue
                            if callable(series):
                                series = series()
                            value = observe(series, symbol, row['public_at'])
                            value.update(company_id=company_id, comparable_event_id=row['event_id'])
                            if value.get('outcome_available_at') and datetime.fromisoformat(value['outcome_available_at']) >= cutoff:
                                value = {'status':'excluded','reason':'Comparable outcome was not yet observable before the subject event'}
                            row['outcomes'].append(value)
                return shortlist
        except Exception:
            pass
    memory=list(memory)
    if path is not None:
        from server.historical_library import candidates
        memory.extend(candidates(path,analysis['event_source']['public_at'], text=' '.join([
            analysis['development']['title'],analysis['development']['economic_development']])))
        knowledge=analysis.get('knowledge_cutoff') or analysis['event_source']['public_at']
        with store.connect(path,readonly=True) as db:
            rows=db.execute("SELECT payload FROM research_prospective_assessments WHERE completed_at<? AND json_extract(payload,'$.analysis') IS NOT NULL ORDER BY completed_at DESC",(knowledge,)).fetchall()
        seen=set()
        for row in rows:
            assessment=json.loads(row[0]);previous=assessment['analysis'];source=previous['event_source']
            if assessment['event_id'] in seen or not assessment.get('news_publication_at'):continue
            if str(assessment['event_id']).startswith('replay-test') or 'REPLAYED_HISTORICAL_TEST_NOT_PROSPECTIVE' in row[0]:continue
            seen.add(assessment['event_id'])
            if source['source_id']==analysis['event_source']['source_id']:continue
            memory.append({'id':assessment['event_id'],'public_at':assessment['news_publication_at'],
                'source_id':source['source_id'],'source_sha256':source['source_sha256'],'url':source['source_url'],
                'development':previous['development'],'memory_kind':'frozen_observational_news_including_abstentions',
                'companies':[h['company_id'] for h in previous.get('reasoning',{}).get('hypotheses',[])],
                'assessment_id':assessment['id'],'assessment_available_at':assessment['analysis_completed_at']})
    dev=analysis['development']
    subj_text=' '.join([dev['title'],dev['economic_development'],*dev['products'],*dev['industries']])
    subj_bucket=_mechanism_bucket(subj_text)
    subj_companies={h['company_id'] for h in analysis.get('reasoning',{}).get('hypotheses',[])}
    stop={'limited','company','india','indian','private','market','markets','financial','business','report','reported','official','disclosure','regulation'}
    query={w for w in re.findall(r'[a-z]{4,}', subj_text.lower()) if w not in stop}
    results=[]
    for row in memory:
        if not row.get('source_id') or datetime.fromisoformat(row['public_at'])>=cutoff:continue
        if row['source_id']==analysis['event_source'].get('source_id') or (
            row.get('source_sha256') and row['source_sha256']==analysis['event_source'].get('source_sha256')):continue
        if str(row.get('id','')).startswith('replay-test') or 'REPLAYED_HISTORICAL_TEST_NOT_PROSPECTIVE' in store.encode(row):continue
        text=' '.join(row.get('development',{}).get(k,'') for k in ['title','economic_development']) or row.get('text','')[:12000]
        if re.search(r'\binsider trading\b|\bpit regulations?\b|regulation 7\(2\)|regulation 29\(|\bsast\b|trading window|loss of share|duplicate share|postal ballot',text,re.I):
            continue
        cand_bucket=_mechanism_bucket(text)
        cand_companies=set(row.get('companies') or [])
        same_company=bool(subj_companies & cand_companies)
        if not same_company and (subj_bucket=='other' or cand_bucket!=subj_bucket):
            continue
        tokens={w for w in re.findall(r'[a-z]{4,}',text.lower()) if w not in stop}
        overlap=len(query & tokens)/max(1,len(query|tokens))
        min_score=0.06 if same_company and cand_bucket==subj_bucket else 0.08 if cand_bucket==subj_bucket else 0.14
        if overlap<min_score:continue
        # Rank explicit economic drivers above headline overlap. A field
        # missing on either side contributes no positive evidence.
        dimensions={'mechanism_family':cand_bucket==subj_bucket and cand_bucket!='other','same_issuer':same_company}
        for label,pattern in {'losses_or_cash_burn':r'loss.making|unprofitable|cash burn|operating loss',
                'cost_savings':r'cost sav|cost reduc|fixed costs', 'working_capital':r'working capital|cash conversion',
                'operating_exposure':r'production|capacity|utilization|operating footprint', 'contract_execution':r'execution period|months|milestone',
                'interest_cost':r'interest expense|borrowing cost|maturity', 'conditional_terms':r'conditional|subject to|pending approval',
                'trade_measure':r'anti.?dumping|safeguard\s+duty|import\s+duty|tariff|customs\s+duty'}.items():
            dimensions[label]=bool(re.search(pattern,subj_text,re.I) and re.search(pattern,text,re.I))
        basis=(analysis.get('financial_context') or {}).get('order_revenue_ratio_pct')
        ratio=(row.get('financial_features') or {}).get('order_revenue_ratio_pct')
        dimensions['comparable_financial_scale']=bool(isinstance(basis,(int,float)) and isinstance(ratio,(int,float)) and basis>0 and ratio>0 and .5<=ratio/basis<=2)
        dimensions['product_exposure']=any(len(p)>=5 and re.search(r'(?<!\w)'+re.escape(p)+r'(?!\w)',text,re.I) for p in dev['products'])
        coverage=sum(dimensions.values())
        substantive=any(dimensions[k] for k in dimensions if k not in ('mechanism_family','same_issuer','contract_execution','conditional_terms'))
        if not same_company and (not dimensions['mechanism_family'] or not substantive):continue
        score=round(.45*overlap+.055*coverage+.10*dimensions['mechanism_family'],6)
        results.append({'event_id':row['id'],'source_url':row['url'],'source_id':row['source_id'],
            'source_sha256':row['source_sha256'],'public_at':row['public_at'],'development':row.get('development'),
            'mechanism_bucket':cand_bucket,'retrieval_score':score,
            'companies':sorted(cand_companies),'outcome_identity_version':2,
            'matched_dimensions':[k for k,v in dimensions.items() if v],
            'method':'mechanism_exposure_terms_and_evidence_coverage',
            'interpretation':'Mechanism-matched prior development; event identity and financial comparability remain provisional',
            'outcomes':list(row.get('outcomes') or []),'memory_kind':row.get('memory_kind','retained_external_history'),
            'same_policy_chain_caveat':'Related disclosures and duplicate events are not independent samples'})
    ranked=sorted(results,key=lambda r:(-r['retrieval_score'],r['event_id']))
    seen=set(); unique=[]
    for row in ranked:
        if row['source_sha256'] in seen:continue
        seen.add(row['source_sha256']);unique.append(row)
    shortlist=unique[:3]
    if subj_companies and len(shortlist)==3 and all(subj_companies.intersection(row['companies']) for row in shortlist):
        peer=next((row for row in unique[3:] if row['companies'] and not subj_companies.intersection(row['companies'])),None)
        if peer:
            shortlist[2]=peer
    if not any(row['companies'] for row in shortlist):
        return shortlist
    vendor_symbols=company_symbols()
    for row in shortlist:
        # Resolve prices only for the comparable issuer and the selected events.
        for company_id in row['companies']:
            symbol=vendor_symbols.get(company_id)
            if not symbol or any(o.get('holding_sessions')==5 and o.get('company_id')==company_id for o in row['outcomes']):
                continue
            if callable(series):
                series=series()
            value=observe(series,symbol,row['public_at'])
            value.update(company_id=company_id,comparable_event_id=row['event_id'])
            if value.get('outcome_available_at') and datetime.fromisoformat(value['outcome_available_at'])>=cutoff:
                value={'status':'excluded','reason':'Comparable outcome was not yet observable before the subject event'}
            row['outcomes'].append(value)
    return shortlist


def company_symbols():
    companies=json.loads((bi.ROOT/'research/universe.json').read_text())['companies']
    result={**{c['id']:c['symbol'] for c in companies},'icici_bank':'ICICIBANK-EQ',
        'lic_housing_finance':'LICHSGFIN-EQ'}
    from server import product
    if product.DB.exists():
        with store.connect(product.DB,readonly=True) as db:
            rows=db.execute("SELECT exchange,ticker,series,isin FROM securities WHERE status='current' AND token IS NOT NULL ORDER BY exchange='NSE' DESC,series='EQ' DESC").fetchall()
        for row in rows:
            # Current identity only; NSE preferred, BSE fallback for BSE-only equities.
            if row['exchange']=='NSE':
                result.setdefault(row['ticker'],row['ticker']+'-'+row['series'])
            else:
                result.setdefault(row['ticker'],row['ticker'])
    return result


def rate_sensitivity_scenario(loan_book_fraction,rate_change_bps):
    if not 0<=loan_book_fraction<=1 or not math.isfinite(rate_change_bps):
        raise ValueError('Invalid loan-book fraction or rate change')
    return {'scenario_not_verified_earnings_impact':True,
        'loan_book_fraction_assumption':loan_book_fraction,'benchmark_change_bps':rate_change_bps,
        'annualized_gross_yield_change_on_loan_book_bps':loan_book_fraction*rate_change_bps,
        'assumptions':['Instant full loan-rate pass-through','Unchanged standalone domestic loan balances and repricing mix',
            'No deposit/funding repricing offsets included','No credit, liquidity, hedging, tax or volume response'],
        'net_earnings_impact':None,'company_earnings_materiality':None}


def sourced_rate_scenarios(analysis):
    scenarios=[]
    for cite in analysis['development']['evidence']:
        quote=' '.join(cite['quote'].split())
        change=re.search(r'repo rate.{0,80}?(?:reduc\w*|cut).{0,25}?(\d+(?:\.\d+)?)\s*(?:basis points|bps)',quote,re.I)
        if not change:continue
        for claim in analysis['retrieval']['claims']:
            share=re.search(r'(\d+(?:\.\d+)?)%\s+had interest rates linked to the repo rate',claim['evidence']['quote'],re.I)
            if not share:continue
            scenario=rate_sensitivity_scenario(float(share[1])/100,-float(change[1]))
            scenarios.append({**scenario,'company_id':claim['company_id'],'source_claim_id':claim['id'],
                'loan_book_mix_quote':claim['evidence'],'loan_book_mix_source_url':claim['source_url'],
                'policy_change_quote':cite,'financial_period_caveat':'Historical disclosed standalone domestic loan-book mix held constant as a scenario; not total assets or measured event-day loan composition'})
        break
    return scenarios


def build():
    with store.connect(bi.DB,readonly=True) as db:
        analyses=[json.loads(r[0]) for r in db.execute('SELECT payload FROM research_economic_analyses ORDER BY created_at')]
    series=price_series(bi.DB)
    memory=json.loads(MEMORY.read_text(encoding='utf-8')) if MEMORY.exists() else []
    latest={a['event_source']['source_id']:a for a in analyses}
    cycles=[]
    for analysis in latest.values():
        historical_candidates=comparable_memory(analysis,memory,series)
        history=vetted_memory(historical_candidates,analysis)
        outcomes=[{'company_id':h['company_id'],**observe(series,company_symbols().get(h['company_id'],h['company_id']),analysis['event_source']['public_at'])}
            for h in analysis['reasoning']['hypotheses']]
        counter=analysis.get('financial_review',{}).get('unsupported_or_overstated_claims',[])
        cycles.append({'analysis_id':analysis['id'],'development':analysis['development'],
            'source':analysis['event_source'],'actual_calls':{'classification':analysis['classification_call_id'],
                'reasoning':analysis['reasoning_call_id'],'financial_critique':analysis['financial_review_call_id']},
            'hypotheses':analysis['reasoning']['hypotheses'],'abstention':analysis['reasoning']['abstention_reason'],
            'financial_critique':analysis['financial_review'],'historical_candidates':historical_candidates,
            'historical_comparisons':history,
            'deterministic_financial_scenarios':sourced_rate_scenarios(analysis),
            'subsequent_outcomes':outcomes,
            'confidence_assessment':{'decision':'retain_and_observe','evidence_state':'provisional',
                'net_fundamental_direction':'unconfirmed_when_assumptions_or_critic_flags_remain',
                'financial_materiality':'undetermined','market_reaction_probability':None,
                'earlier_same_mechanism_candidates':sum(h['distinct_same_mechanism_event_candidate'] for h in history),
                'earlier_related_or_context_disclosures':sum(not h['distinct_same_mechanism_event_candidate'] for h in history),
                'critic_flags':len(counter),'independent_reasoning_validation':None,
                'why':'Executed reasoning and criticism do not establish causal exposure, verified earnings impact or predictive accuracy'},
            'external_delivery':False,'real_trading':False})
        if not analysis['reasoning']['hypotheses']:
            cycles[-1]['confidence_assessment']['decision']='abstain'
    reference_path=bi.ROOT/'research/runtime-control-reference.json'
    control_checks=[]
    if reference_path.exists():
        reference=json.loads(reference_path.read_text(encoding='utf-8'))
        for expected in reference['cases']:
            cycle=next((c for c in cycles if c['source']['source_id']==expected['source_id']),None)
            if not cycle:
                control_checks.append({'event_id':expected['event_id'],'status':'not_executed'})
                continue
            analysis=next(a for a in analyses if a['id']==cycle['analysis_id'])
            control_checks.append({'event_id':expected['event_id'],'analysis_id':cycle['analysis_id'],
                'reference_prepared_before_output':reference['prepared_at']<analysis['created_at'],
                'company_hypotheses':len(cycle['hypotheses']),
                'abstained_from_unsupported_company_impact':not cycle['hypotheses'] and bool(cycle['abstention']),
                'reference_constraint':expected['expected_constraint'],
                'reference_independent_expert_gold':False,'direction_accuracy':None,'discovery_precision':None})
    result={'created_at':store.stamp(),'unique_analyzed_developments':len(cycles),'analysis_run_versions':len(analyses),
        'cycles':cycles,'historical_memory':[{k:v for k,v in x.items() if k!='text'} for x in memory],
        'control_checks':control_checks,
        'quality_limitations':['Initial automotive wording refers to other BIS-regulated jurisdictions beyond the US scope established by the cited rule; independent scope review is needed.',
            'Source-grounding checks establish quote presence, not complete semantic entailment.',
            'The semantic memory assessment is automated and outcome-blinded, not independent expert validation.',
            'Reference controls are coding-agent-prepared; independent gold discovery/direction metrics remain undefined.',
            'Only one earlier same-mechanism event is presently retrieved for the rate-cut case; no historical success probability is defensible.'],
        'independently_verified_labels':0,'external_delivery':False,'real_trading':False}
    OUTPUT.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps({'unique_cycles':len(cycles),'provisional_observed_outcomes':sum(o['status'].startswith('provisional') for c in cycles for o in c['subsequent_outcomes'])},indent=2))
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--acquire-history',action='store_true')
    parser.add_argument('--acquire-prices',nargs='+')
    parser.add_argument('--resume-study',action='store_true',help='Explicit bounded inference using Gemini 3.6 for the remaining study stages; respects persisted quota cooldown')
    parser.add_argument('--max-calls',type=int,default=14);args=parser.parse_args()
    if args.acquire_history:acquire_history()
    if args.acquire_prices:acquire_prices(args.acquire_prices)
    if args.resume_study:
        from server.gemini import Gemini
        resume_study(Gemini(max_calls=args.max_calls,max_output_tokens=6144))
    build()
