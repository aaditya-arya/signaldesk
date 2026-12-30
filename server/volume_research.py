"""Resumable issuer-only evidence acquisition; replay briefs cannot send Telegram."""
import json
import re
import time
from datetime import datetime,timedelta,timezone
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo
from . import volume_shockers as vs, research_store as store, business_intelligence as bi

MATERIAL = re.compile(r'order|contract|award|financial results|earnings|acquisit|merger|restructur|closure|expan|capacity|debt|default|rating|investor.*presentation|annual report|transcript|analyst.*meet',re.I)
ADMIN = re.compile(r'trading window|loss of share|duplicate.*certificate|newspaper|postal ballot|voting result|regulation 74|compliance certificate|daily.*buy.?back|schedule of meet|schedule of.{0,35}(?:investor|analyst)|intimation of.{0,35}(?:investor|analyst).{0,20}meet',re.I)

PRICE_QUERY = re.compile(r'(?:clarif\w*|verification|increase|movement).{0,45}(?:price|volume)|(?:price|volume).{0,30}(?:movement|clarification|spurt)',re.I)

def public_time(row):
    for key in ('an_dt','exchdisstime','dt'):
        for fmt in ('%d-%b-%Y %H:%M:%S','%d-%b-%Y %H:%M','%Y-%m-%d %H:%M:%S'):
            try:return datetime.strptime(row.get(key,''),fmt).replace(tzinfo=ZoneInfo('Asia/Kolkata')).astimezone(timezone.utc).isoformat()
            except (ValueError,TypeError):pass
    return None

def state_path(ticker):return vs.CACHE/'research'/f'{ticker}.json'

def load(ticker):
    try:return json.loads(state_path(ticker).read_text(encoding='utf-8-sig'))
    except (OSError,ValueError):return {'ticker':ticker,'indices':{},'documents':{},'analyses':{},'errors':[],'requests':0}

def brief_path(ticker,session):return vs.CACHE/'briefs'/f'{ticker}-{session}.json'

def research_one(path, row, *, allow_llm=True):
    from .public_research import PublicResearch
    from . import news_importance as importance
    from .gemini import Gemini
    started=time.perf_counter();ticker=row['ticker'];cutoff=row['research_cutoff'];state=load(ticker)
    if state.get('retry_after',0)>time.time():return None
    cutoff_dt=datetime.fromisoformat(cutoff)
    acq=PublicResearch(path,max_requests=3)
    financial_requests=0
    state['cutoff']=cutoff
    settings={'alert_preference':'highly_selective','max_alert_age_hours':24,'min_order_cr':0}
    try:
        # A failed index request must not hide evidence already retained locally.
        # Reuse frozen analyses rather than spending model requests on them again.
        with store.connect(vs.ROOT/'runtime/live-paper.sqlite3',readonly=True) as db:
            retained=db.execute("SELECT payload FROM live_news WHERE json_extract(payload,'$.security_identity.ticker')=? AND published_at<=? ORDER BY published_at DESC LIMIT 80",(ticker,cutoff)).fetchall()
        for item in retained:
            event=json.loads(item[0]);sid=event.get('document_source_id')
            if not sid:continue
            try:bi.read_source(path,sid)
            except ValueError:continue
            lead={'title':event.get('description') or event['title'],'published_at':event['published_at'],'url':event['url'],
                  'source_id':sid,'cache_reused':True,'material_candidate':True,'administrative':False}
            state['documents'].setdefault(lead['url'],lead)
            a=(event.get('assessment') or {}).get('analysis')
            if a:
                key=store.fingerprint([sid,cutoff])
                if key not in state['analyses']:
                    source=bi.read_source(path,sid)
                    pack=bi.source_pack(source,lead['published_at'],max_pages=8,max_chars=16000)
                    context=importance.context(path,ticker,lead['published_at'])
                    decision=importance.assess(event,pack,event.get('fast_fact'),settings,financial_context=context,analysis=a)
                    state['analyses'][key]={'source':lead,'financial_context':context,'importance':decision,'analysis':a,
                        'requests':0,'models':[],'status':'reused_frozen_assessment_not_independent_validation',
                        'original_analysis_created_at':a.get('created_at'),'reused':True}
        # Recent material news first, followed by yearly slices. Each successful
        # index and acquired document persists, so reappearance reuses the archive.
        for bucket in range(3):
            key=f'{cutoff[:10]}:{bucket}'
            if key in state['indices']:continue
            end=cutoff_dt-timedelta(days=365*bucket);begin=end-timedelta(days=365)
            url='https://www.nseindia.in/api/corporate-announcements?'+urlencode({'index':'equities','symbol':ticker,'from_date':begin.strftime('%d-%m-%Y'),'to_date':end.strftime('%d-%m-%Y')})
            try:raw,ctype=acq.fetch(url)
            except Exception as exc:
                state['errors']=(state['errors']+[{'at':store.stamp(),'error':str(exc)[:200],'stage':'index'}])[-10:]
                if not state['documents']:raise
                break
            values=json.loads(raw)
            if not isinstance(values,list):raise ValueError('Official index did not return an announcement list')
            leads=[]
            for item in values:
                if item.get('symbol') and item['symbol']!=ticker:continue
                pub=public_time(item);title=(item.get('desc') or '')+' '+(item.get('attchmntText') or '')
                link=(item.get('attchmntFile') or '').strip()
                if not pub or pub>cutoff or not link.startswith('https://'):continue
                leads.append({'title':title.strip(),'published_at':pub,'url':link,'administrative':bool(ADMIN.search(title)),'material_candidate':bool(MATERIAL.search(title))})
            state['indices'][key]={'source':url,'sha256':store.fingerprint(raw),'acquired_at':store.stamp(),'leads':leads}
            break
        leads=[x for index in state['indices'].values() for x in index['leads'] if x['published_at']<=cutoff]
        leads=sorted({x['url']:x for x in leads}.values(),key=lambda x:x['published_at'],reverse=True)
        candidates=[x for x in leads if (x['material_candidate'] or PRICE_QUERY.search(x['title'])) and not ADMIN.search(x['title']) and x['url'] not in state['documents']]
        def evidence_order(doc):
            recent=(cutoff_dt-datetime.fromisoformat(doc['published_at'])).days<=7
            return (recent and bool(PRICE_QUERY.search(doc['title'])),doc['published_at'])
        candidates.sort(key=evidence_order,reverse=True)
        if candidates and acq.requests<acq.max_requests:
            lead=candidates[0]
            with store.connect(path,readonly=True) as db:
                cached=db.execute('SELECT id FROM research_sources WHERE url=? LIMIT 1',(lead['url'],)).fetchone()
            if cached:
                source=bi.read_source(path,cached[0]);lead['source_id']=source['id'];lead['cache_reused']=True
            else:
                raw,ctype=acq.fetch(lead['url'])
                sid='volume-company-'+store.fingerprint([ticker,lead['published_at'],store.fingerprint(raw)])[:28]
                store.source(path,sid,'shortlisted_issuer_official_document',lead['url'],raw,
                             {'company':ticker,'public_at':lead['published_at'],'availability_basis':'official_exchange_index_timestamp','collected_at':store.stamp()},ctype)
                lead.update(source_id=sid,cache_reused=False)
            state['documents'][lead['url']]=lead
        docs=sorted([d for d in state['documents'].values() if d['published_at']<=cutoff],key=lambda x:x['published_at'],reverse=True)
        # Refresh dated financials once per observation day, then reuse extracted
        # source-scoped facts. This is issuer work, never a market-wide LLM pass.
        if state.get('financial_checked_date')!=cutoff[:10]:
            from .public_research import acquire_nse_financials
            financial_client=PublicResearch(path,max_requests=2)
            try:
                state['financial_acquisition']=acquire_nse_financials(path,ticker,cutoff=cutoff,max_requests=2,client=financial_client)
            except Exception as exc:
                state['financial_acquisition']={'error':str(exc)[:200]}
            financial_requests=financial_client.requests
            state['financial_checked_date']=cutoff[:10]
        settings={'alert_preference':'highly_selective','max_alert_age_hours':24,'min_order_cr':0}
        analysed=[]
        for doc in sorted(docs,key=evidence_order,reverse=True):
            key=store.fingerprint([doc['source_id'],cutoff])
            previous=state['analyses'].get(key)
            retry_temporary=bool(previous and previous.get('failure',{}).get('retryable') and previous.get('retry_count',0)<1 and time.time()-previous.get('attempt_epoch',time.time())>=900)
            if previous and not (allow_llm and (previous.get('status')=='source_acquired_pending_supported_analysis' or retry_temporary)):continue
            source=bi.read_source(path,doc['source_id'])
            pack=bi.source_pack(source,doc['published_at'],max_pages=8,max_chars=16000,focus='revenue profit loss debt contracts execution restructuring risks management outlook',enable_ocr=True,max_ocr_pages=1)
            event={'id':key,'provider':'nse','title':doc['title'],'description':'','url':doc['url'],'published_at':doc['published_at'],
                   'publication_basis':'official_exchange_index_timestamp','security_identity':{'ticker':ticker,'name':row['name']}}
            context=importance.context(path,ticker,doc['published_at'])
            initial=importance.assess(event,pack,None,settings,financial_context=context)
            entry={'source':doc,'financial_context':context,'importance':initial,'analysis':None,'requests':0,'models':[],
                   'status':'suppressed_administrative' if initial['decision']=='suppress' else 'source_acquired_pending_supported_analysis'}
            entry['attempt_epoch']=time.time()
            entry['retry_count']=(previous.get('retry_count',0)+1) if retry_temporary else 0
            if previous and retry_temporary:entry['original_failed_attempt']=previous
            client=None
            if allow_llm and initial['decision']!='suppress':
                client=Gemini(max_calls=4,timeout=35,max_retries=0,minimum_interval=1,priority='research')
                try:
                    analysis=bi.analyze(client,path,pack,financial_review=True,knowledge_cutoff=doc['published_at'],
                                        direct_company_ids=[ticker],financial_context=context)
                    entry.update(analysis=analysis,status='reviewed' if analysis.get('financial_review_status')=='completed' else 'review_required')
                    if (analysis.get('financial_review') or {}).get('unsupported_or_overstated_claims'):
                        entry['status']='critique_flagged'
                    entry['importance']=importance.assess(event,pack,None,settings,financial_context=context,analysis=analysis)
                except Exception as exc:
                    from .failures import classify
                    failure=classify(exc)
                    entry.update(status='analysis_blocked',error=str(exc)[:240],failure_kind=failure.get('kind'),failure=failure)
                entry['requests']=len(client.attempts)
                entry['models']=[{'model':a.get('model'),'status':a.get('status'),'role':a.get('role')} for a in client.attempts]
                try:
                    from .model_router import RouterState
                    outcome_st='validated_useful' if entry.get('status')=='reviewed' and (entry.get('importance') or {}).get('decision')=='deliver' else 'validated_suppressed'
                    RouterState(bi.ROOT/'runtime/inference/gemini').finalize_attempts(client.attempts,outcome_st,event_id=key,useful=outcome_st=='validated_useful')
                except Exception:
                    pass
            entry['coverage']={k:v for k,v in pack.items() if k not in ('pages',)}
            entry['source_excerpts']=[]
            for page in pack.get('pages',[]):
                for match in re.finditer(r'[^\n.]{0,100}\b(?:revenue|profit|loss|order book|cash flow|debt|capacity|contract|margin)\b[^\n.]{0,200}',page['text'],re.I):
                    quote=match[0].strip()
                    if len(quote)>35:
                        entry['source_excerpts'].append({'page':page['page'],'quote':quote,'source_id':pack['source_id']})
                    if len(entry['source_excerpts'])>=4:break
                if len(entry['source_excerpts'])>=4:break
            entry['evidence_excerpt']=pack['pages'][0]['text'][:1200] if pack.get('pages') else None
            state['analyses'][key]=entry;analysed.append(entry)
            break
        entries=sorted([e for e in state['analyses'].values() if e['source']['published_at']<=cutoff],key=lambda x:x['source']['published_at'],reverse=True)
        brief={'ticker':ticker,'name':row['name'],'session':row['session'],'cutoff':cutoff,'data_mode':row['data_mode'],
               'market_observation':{'price_change_pct':row['price_change_pct'],'relative_volume':row.get('relative_volume'),'lane':row['lane']},
               'causality_warning':'Price/volume activity does not establish which disclosure caused the move. No reason is invented when evidence is missing.',
               'developments':entries[:6],'available_documents':docs,'index_count':len(state['indices']),
               'index_candidates':len(leads),'administrative_suppressed':sum(x['administrative'] for x in leads),
               'unknowns':['Document review is progressive, not a complete archive audit.','LLM historical replay may contain pretrained future knowledge; this is not a clean predictive backtest.','Contract value is not realized revenue or contract profit.'],
               'requests_this_pass':{'public':acq.requests+financial_requests,'llm':sum(e['requests'] for e in analysed)},
               'processing_seconds':round(time.perf_counter()-started,3),'updated_at':store.stamp(),
               'telegram_decision':'historical_replay_suppressed' if row['data_mode']=='historical_replay' else 'existing_evidence_and_importance_gates_required',
               'preview':'Research pending: no supported financial conclusion yet.'}
        eligible=[e for e in entries if e['importance']['decision']=='deliver' and e.get('analysis') and e['analysis'].get('financial_review_status')=='completed']
        if eligible:
            e=eligible[0];i=e['importance']
            brief['preview']=f"{ticker} — {i['direction']}\nPublished: {e['source']['published_at']}\n{i.get('what_happened','')}\nWhy it matters: {i.get('why_it_matters','')}\nMateriality: {i['financial_materiality']}\nRisks: {'; '.join(i.get('risks',[]))}\n{e['source']['url']}"
        elif entries:
            i=entries[0]['importance'];brief['preview']=f"SUPPRESSED — {i['reason']}\n{i.get('what_happened') or entries[0]['source']['title']}\n{entries[0]['source']['url']}"
        state['requests']+=acq.requests
        state['retry_after']=time.time()+300
        vs.atomic(brief_path(ticker,row['session']),brief)
    except Exception as exc:
        state['errors']=(state['errors']+[{'at':store.stamp(),'error':str(exc)[:240]}])[-10:]
        state['retry_after']=time.time()+900
        brief={'ticker':ticker,'cutoff':cutoff,'developments':[],'available_documents':[],
               'error':str(exc)[:240],'preview':'Suppressed: evidence acquisition unavailable; no financial conclusion invented.',
               'telegram_decision':'historical_replay_suppressed' if row['data_mode']=='historical_replay' else 'evidence_unavailable',
               'processing_seconds':round(time.perf_counter()-started,3),'requests_this_pass':{'public':acq.requests,'llm':0}}
        vs.atomic(brief_path(ticker,row['session']),brief)
    vs.atomic(state_path(ticker),state)
    return brief

def tick(path):
    from .live_paper import controls
    if not controls(vs.ROOT/'runtime/live-paper.sqlite3')['research']:return
    state=vs.snapshot()
    select=vs.selection_predicate(state=state)
    shortlist=[r for r in state.get('rows',[]) if r.get('lane') and select(r)]
    shortlist.sort(key=lambda r:(brief_path(r['ticker'],r['session']).exists(),-(r.get('relative_volume') or 0)*r['price_change_pct']))
    for row in shortlist:
        if load(row['ticker']).get('retry_after',0)<=time.time():return research_one(path,row)
