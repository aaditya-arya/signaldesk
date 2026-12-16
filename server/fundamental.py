"""Grounded multi-issuer exploratory intelligence, isolated from operational training.

Financial significance is a set of sourced ratios, never a reaction probability.
Unknowns and reconstruction assumptions are carried into every comparison.
"""
import io
import json
import math
import re
import statistics
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from xml.etree import ElementTree

from . import research_store as store
from .research_memory import comparables, memory_statistics, memory_audit, volume_context, POLICY as MEMORY_POLICY
from .research_review import review_plan, business_developments, attach_corroboration, separate_assessments
from .financial_evidence import skipper_candidates, quarterly_release_candidates, kec_quarterly_candidates, trailing_revenue, quarterly_developments, standalone_context
from .research import text, day_start, day_end, point_in_time_facts, pre_context, engineered_features

ROOT=Path(__file__).resolve().parents[1]
DB=ROOT/'runtime/historical/epc.sqlite3'
RESULTS=ROOT/'research/results/current'
MONTHS={m:i for i,m in enumerate('january february march april may june july august september october november december'.split(),1)}
MONTH_PATTERN='|'.join(MONTHS)
NUM=r'([\d,]+(?:\.\d+)?)'
CURRENCY=r'(?:Rs\.?|INR|₹)\s*'
MONEY=CURRENCY+NUM+r'\s*(?:crores?|cr)\b'
ALIASES={'KEC':r'KEC\s+INTERNATIONAL','KPIL':r'KALPATARU','TECHNOE':r'TECHNO\s+ELECTRIC','SKIPPER':r'SKIPPER','BAJEL':r'BAJEL','TRANSRAILL':r'TRANSRAIL','POWERMECH':r'POWER\s+MECH','NCC':r'\bNCC\b','HGINFRA':r'H\.?\s*G\.?\s*INFRA','PNCINFRA':r'PNC\s+INFRA','IRCON':r'IRCON','LT':r'LARSEN|L&T'}
CHECKS=('identity','publication','financial_basis','financial_values','price_alignment','corporate_actions','calendar')


def dates(value):
    """Explicit years only. Filename/upload folder is never publication evidence."""
    matches=[]
    patterns=[(rf'\b({MONTH_PATTERN})\s+(\d{{1,2}})(?:st|nd|rd|th)?\s*,?\s*(20\d{{2}})',(3,1,2)),
              (rf'\b(\d{{1,2}})(?:st|nd|rd|th)?\s*[- ]?\s*({MONTH_PATTERN})\s*[, -]?\s*(20\d{{2}})',(3,2,1)),
              (r'\b(20\d{2})-(\d{2})-(\d{2})\b',(1,2,3)),
              (r'\b(\d{1,2})[./-](\d{1,2})[./-](20\d{2})\b',(3,2,1))]
    for pattern,order in patterns:
        for m in re.finditer(pattern,value,re.I):
            fields=[m[i].lower() for i in order]
            try:
                parsed=date(int(fields[0]),MONTHS[fields[1]] if fields[1] in MONTHS else int(fields[1]),int(fields[2]))
                matches.append((m.start(),parsed.isoformat(),m[0]))
            except ValueError:pass
    return sorted(set(matches))


def document_text(content,content_type):
    if content.startswith(b'%PDF'):
        # Bound automatic extraction to the first 12 pages. Original full bytes remain reviewable.
        try:
            import pymupdf
            with pymupdf.open(stream=content,filetype='pdf') as pdf:
                pages=[pdf[i].get_text() for i in range(min(len(pdf),12))]
        except ImportError:
            from pypdf import PdfReader
            pdf=PdfReader(io.BytesIO(content))
            pages=[page.extract_text() or '' for page in pdf.pages[:12]]
        return '\n\f\n'.join(pages),pages
    if 'wordprocessingml' in content_type or content.startswith(b'PK'):
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            info=z.getinfo('word/document.xml')
            if info.file_size>8_000_000:raise ValueError('DOCX XML exceeds bounded parser size')
            root=ElementTree.fromstring(z.read(info))
        ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        wp='{'+ns['w']+'}p';wt='{'+ns['w']+'}t'
        def paragraph_text(element):
            pieces=[]
            for child in element:
                if child.tag==wp:continue  # Text-box paragraphs are handled once, separately.
                if child.tag==wt:pieces.append(child.text or '')
                elif child.tag in ('{'+ns['w']+'}tab','{'+ns['w']+'}br'):pieces.append(' ')
                else:pieces.append(paragraph_text(child))
            return ''.join(pieces)
        paragraphs=[paragraph_text(p) for p in root.findall('.//w:p',ns)]
        return '\n'.join(paragraphs),paragraphs
    raise ValueError('Unsupported evidence format')


def evidence_match(pattern,body):
    m=re.search(pattern,body,re.I)
    return (float(m[1].replace(',','')),m[0]) if m else (None,None)


def extract_document(source,candidate):
    body,pages=document_text(source['content'],source['content_type'])
    flat=' '.join(body.split())
    intro=re.split(r'About (?:KEC|Kalpataru|Skipper|Transrail|Bajel|Techno)',flat,flags=re.I)[0]
    head=intro[:6500]
    ds=dates(head[:2300])
    # Dateline in the actual press release is stronger than a reporting-period mention.
    for dateline in re.finditer(r'(?:Mumbai|Kolkata|Hyderabad|New Delhi)\s*[,|:]\s*.{0,90}',intro,re.I):
        if dates(dateline[0]):ds=dates(dateline[0]);break
    pdf_day=ds[0][1] if ds else None
    index_ds=dates(candidate.get('index_date_assertion',''))
    index_day=index_ds[0][1] if index_ds else None
    pub=max(d for d in [pdf_day,index_day] if d) if pdf_day or index_day else None
    flags=[]
    if not re.search(ALIASES[candidate['company']],flat,re.I):flags.append('issuer_identity_not_found')
    if not pdf_day:flags.append('document_publication_date_missing')
    if pdf_day and index_day and pdf_day!=index_day:flags.append('index_document_date_disagreement')
    if len(flat)<150:flags.append('ocr_required')
    subject=next((x for x in re.split(r'(?<=[.!?])\s+',head) if re.search(r'\b(?:secured|awarded|wins|received|bagged|cancelled|terminated|amended)\b',x,re.I)),None)
    semantic_span=re.search(r'\b(?:secured|awarded|wins|received|bagged|cancelled|terminated|amended)\b',head,re.I)
    if semantic_span:
        # Keep quoted local context across abbreviations such as Rs. and approx.
        subject=head[max(0,semantic_span.start()-160):min(len(head),semantic_span.end()+650)]
    order_language=bool(re.search(r'(?:secured|awarded|wins|won|received|bagged|cancel|terminat|amend).{0,160}(?:orders?|contracts?|letter of award|letter of acceptance)|(?:orders?|contracts?).{0,160}(?:secured|awarded|received|bagged|cancel|terminat|amend)',head,re.I))
    # A financial release can describe order inflows; do not create duplicate order events from it.
    financial_release=bool(re.search(r'financial (?:results|performance)|announc(?:es|ed).{0,30}results|earnings(?: press)? release|investor presentation',head[:2000],re.I))
    kind='cancellation' if re.search(r'(?:cancelled|terminated).{0,100}(?:order|contract)|(?:order|contract).{0,100}(?:cancelled|terminated)',head,re.I) else 'amendment' if re.search(r'(?:contract|order).{0,80}amend|amend.{0,80}(?:contract|order)',head,re.I) else 'win'
    if re.search(r'cancell?ation|cancelled|terminated|annulled',candidate['title']+' '+(subject or ''),re.I):kind='cancellation'
    event=None
    guidance=bool(re.search(r'\b(?:eyes|targets?|guidance|aims|plans|expects|outlook)\b.{0,100}\b(?:orders?|inflows?|FY\d{2})\b',candidate['title'],re.I))
    non_contract=bool(re.search(r'(?:tax|assessment|judicial|court) order|show cause notice|cancellation of.{0,25}(?:meeting|conference)',candidate['title']+' '+(subject or ''),re.I))
    if order_language and not financial_release:
        title_amounts=[(float(m[1].replace(',','')),m[0]) for m in re.finditer(MONEY,candidate['title'],re.I)]
        # Ground in the disclosed order sentence/header, not the largest number anywhere in the PDF.
        order_amounts=[]
        # Classification tables state ranges for every order category, not this contract's value.
        amount_head=re.split(r'\*?\s*Project Classification',head,flags=re.I)[0]
        for m in re.finditer(MONEY,amount_head,re.I):
            context=head[max(0,m.start()-180):m.end()+70]
            range_amount=bool(re.search(r'(?:\+|and above|\s+to\s+(?:Rs|INR|[\d]))',head[m.start():m.end()+25],re.I))
            if not range_amount and re.search(r'order|contract|award',context,re.I) and not re.search(r'(?:order book|order intake|order inflow|backlog).{0,90}$',head[max(0,m.start()-90):m.start()],re.I):order_amounts.append((float(m[1].replace(',','')),m[0],context))
        if len(title_amounts)==1:
            amount=title_amounts[0][0]
            match=next((v for v in order_amounts if v[0]==amount),None)
            if not match:flags.append('order_amount_not_grounded')
        else:
            match=order_amounts[0] if order_amounts else None
            amount=match[0] if match else None
            if not match:flags.append('order_amount_unknown_or_range')
        if re.search(r'in continuation|previously announced|already announced|earlier disclosed',head,re.I):flags.append('repeat_or_incremental_scope_requires_review')
        classification_text=subject or head[:1800]
        conditional=bool(re.search(r'letter of intent|memorandum of understanding|\bMoU\b|declared.{0,35}(?:L1|lowest bidder)|emerged.{0,35}(?:L1|lowest bidder)|subject to',classification_text,re.I))
        event_class='management_guidance' if guidance else 'non_contract_development' if non_contract else 'cancellation' if kind=='cancellation' else 'amendment' if kind=='amendment' else 'mou' if re.search(r'memorandum of understanding|\bMoU\b',classification_text,re.I) else 'l1_status' if re.search(r'\bL1\b|lowest bidder',classification_text,re.I) else 'letter_of_intent' if re.search(r'letter of intent',classification_text,re.I) else 'conditional_award' if conditional else 'confirmed_order_candidate'
        if guidance or non_contract:
            flags.append('not_a_confirmed_contract_event');amount=None;match=None
        duration=re.search(r'(?:execut(?:ion|ed)|complet(?:ion|ed)|deliver(?:y|ed)|period).{0,100}?\b(\d{1,4})\)?\s*(months?|years?|days?)\b',head,re.I)
        duration_months=int(duration[1])*(12 if duration and duration[2].lower().startswith('year') else 1) if duration else None
        duration_days=int(duration[1]) if duration and duration[2].lower().startswith('day') else None
        if duration_days:duration_months=None
        if duration_months and not 1<=duration_months<=120:duration_months=None
        event={'id':source['id'],'company':candidate['company'],'symbol':candidate['symbol'],'industry':'infrastructure_EPC', 'segment':candidate['segment'],
               'kind':kind,'event_class':event_class,'contract_status':event_class if guidance or non_contract else 'conditional' if conditional else 'confirmed_candidate','order_value_cr':amount,'duration_months':duration_months,'duration_days':duration_days,
               'title':candidate['title'],'economic_development':(subject or head[:450])[:1200],
               'source_id':source['id'],'source_url':source['url'],'source_sha256':source['sha256'],'archive_source_id':candidate['archive_source_id'],
               'pdf_date':pdf_day,'archive_date':index_day,'public_at':day_end(pub).isoformat() if pub else None,
               'public_lower':day_start(min(d for d in [pdf_day,index_day] if d)).isoformat() if pub else None,
               'publication_precision':'issuer_asserted_date_only','reconstructed_at':source.get('collected_at'),
               'document_identity':source['sha256'],'announcement_identity':store.fingerprint([source['sha256'],pdf_day]),
               'underlying_contract_identity':None,'contract_identity_status':'not_resolved_from_document',
               'canonical_key':store.fingerprint([candidate['company'],pdf_day,amount,kind,store.fingerprint(flat.encode())]),
               'identity_key':store.fingerprint([candidate['company'],pdf_day,store.fingerprint(flat.encode())]),
               'evidence':{'amount':match[2] if match else None,'duration':duration[0] if duration and (duration_months or duration_days) else None,'date_candidates':ds,'page_count':len(pages),'text_sha256':store.fingerprint(body.encode())},
               'semantic_method':'grounded_patterns_v1','flags':flags}
    return event,extract_financial_candidates(source,flat,pub),{'id':source['id'],'company':candidate['company'],'text':body,'pages':len(pages),'flags':flags,
           'public_at':day_end(pub).isoformat() if pub else None,'publication_rule':'release_dateline_then_conservative_archive_upper_bound'}


def extract_financial_candidates(source,flat,pub):
    """Narrow KPIL consolidated-release templates; other formats abstain pending review.

    Scope and original release date are mandatory. No quarterly revenue becomes annual revenue.
    """
    company=source['metadata']['company']
    if not pub:return []
    if company in ('BAJEL','TRANSRAILL'):
        # Only explicit full-year release layouts. Standalone candidates remain
        # standalone and are excluded by the consolidated feature protocol.
        ended=re.search(r'(?:year|year and quarter) ended\s+(.{0,48})',flat,re.I)
        period=dates(ended[1])[0][1] if ended and dates(ended[1]) else None
        if not period or period[5:]!='03-31' or period>=pub:return []
        fy=period[2:4];basis='standalone' if company=='BAJEL' else 'consolidated'
        if not re.search(basis+r' (?:revenue|financial)',flat,re.I):return []
        candidates=[]
        def add(metric,pattern,unit='INR_crore',definition=None):
            value,span=evidence_match(pattern,flat)
            if value is None:return
            fact={'company':company,'metric':metric,'value':value,'unit':unit,'basis':basis,'period_end':period,
              'public_at':day_end(pub).isoformat(),'collected_at':source.get('collected_at'),'source_id':source['id'],
              'source_sha256':source['sha256'],'source_url':source['url'],'evidence':span,
              'verification':'provisional_template_extraction','historical_posting_verified':False,
              'extraction_method':'explicit_annual_release_v1','definition':definition or metric}
            fact['id']=store.fingerprint(fact);candidates.append(fact)
        if company=='BAJEL':
            add('annual_revenue_cr',r'standalone revenue from operations of\s*'+MONEY+r'\s*for FY'+fy)
            add('annual_ebitda_margin_pct',r'For the full year FY'+fy+r'.{0,150}?EBITDA margin expanding to\s*([\d.]+)%','percent','Standalone EBITDA includes other income as reported; not operating margin or contract margin')
        else:
            prefix=r'Consolidated Financial Performance:.{0,150}?Revenue from Operations\s+'
            add('annual_revenue_cr',prefix+NUM)
            # Avoid capturing a quarter column or prior-year value: the first
            # EBITDA value after the FY-first table header is the current FY.
            add('annual_ebitda_cr',r'Consolidated Financial Performance:.{0,300}?\bEBITDA\s+'+NUM)
            add('annual_operating_cash_flow_cr',r'generated operating cash flows of\s*'+MONEY)
            add('order_book_including_L1_cr',r'Order Book including L1 as on March 31, '+period[:4]+r' increased to\s*'+MONEY,definition='Un-executed order book INCLUDING L1; never aliased to confirmed backlog excluding L1')
        return candidates
    if company!='KPIL':return []
    financial=bool(re.search(r'financial (?:results|performance)|announces.*results|FY\d\d Results',flat[:1800],re.I))
    if not financial:return []
    scoped=re.search(r'CONSOLIDATED FINANCIAL HIGHLIGHTS',flat,re.I)
    section=re.split(r'STANDALONE FINANCIAL',flat[scoped.end():],flags=re.I)[0] if scoped else re.split(r'STANDALONE FINANCIAL',flat,flags=re.I)[0]
    if not scoped and 'CONSOLIDATED' not in section.upper():return []
    periods=dates(flat[:2500])
    reporting=re.search(r'(?:ended|ending)\s+(.{0,48})',flat,re.I)
    period=dates(reporting[1])[0][1] if reporting and dates(reporting[1]) else None
    if not period or period>=pub:return []
    patterns={
      'net_debt_cr':r'Net Debt\s*(?:stand(?:s)?(?: at)?|of|at|as on.{0,35}?at)\s*'+MONEY,
      'order_book_cr':r'(?:Consolidated )?Order Book(?: as on.{0,40}?)?\s*(?:at (?:all.time|record) high of|stands at|stood at|of|at|stands|was at)\s*'+MONEY,
    }
    annual=bool(re.search(r'(?:Annual consolidated revenue|Yearly Performance|Full Year Performance|Full Year ended)',flat,re.I)) and period[5:]=='03-31'
    if annual:
        patterns['annual_revenue_cr']=r'annual consolidated revenue\s*(?:of|at|to)?\s*'+MONEY
        yearly=re.search(r'(?:Yearly|Full Year) Performance(.+)',section,re.I)
        annual_section=yearly[1] if yearly else section
        if not re.search(patterns['annual_revenue_cr'],section,re.I):
            patterns['annual_revenue_cr']=r'Revenue for FY\d{2}\s*(?:stands at|at|of)\s*'+MONEY
        patterns['annual_ebitda_margin_pct']=r'EBITDA Margin\s*(?:at|of|stands at)?\s*([\d.]+)\s*%\s*for FY\d{2}'
        patterns['annual_order_intake_cr']=r'Total order inflows in FY\d{2}(?: order inflows)?\s*(?:stands at|of|at)\s*'+MONEY
    facts=[]
    for metric,pattern in patterns.items():
        value,span=evidence_match(pattern,section)
        if metric=='annual_revenue_cr' and value is None:
            value,span=evidence_match(r'Revenue for FY\d{2}\s*(?:stands at|at|of)\s*'+MONEY,annual_section)
            if value is None and yearly:
                value,span=evidence_match(r'\bRevenue\s+stands at\s*'+MONEY,annual_section[:1200])
            if value is None:value,span=evidence_match(r'annual consolidated revenue\s*(?:of|at|to)?\s*'+MONEY,flat)
        if metric=='net_debt_cr' and value is None:
            value,span=evidence_match(r'\bNet Debt As on\s+\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]+\s+20\d{2}\s+down by\s+[\d.]+%\s+YoY\s+to\s*'+MONEY,section)
        if metric=='annual_ebitda_margin_pct' and value is None and yearly:
            value,span=evidence_match(r'EBITDA Margin\s*(?:at|of|stands at)?\s*([\d.]+)\s*%',annual_section)
        if value is None and metric in ('order_book_cr','annual_order_intake_cr'):
            # Group order-book section can follow standalone highlights. Retain its explicit evidence and basis caveat.
            value,span=evidence_match(pattern,flat)
        if metric=='annual_order_intake_cr' and value is None:
            value,span=evidence_match(r'Total order inflows\s+of\s*'+MONEY+r'\s*for FY\d{2}',flat)
        if value is None:continue
        if metric=='annual_ebitda_margin_pct' and not 0<=value<=100:continue
        fact={'company':'KPIL','metric':metric,'value':value,'unit':'percent' if metric.endswith('_pct') else 'INR_crore','basis':'consolidated',
              'period_end':period,'public_at':day_end(pub).isoformat(),'collected_at':source.get('collected_at'),'source_id':source['id'],'source_sha256':source['sha256'],
              'source_url':source['url'],'evidence':span,'verification':'provisional_template_extraction','historical_posting_verified':False}
        fact['extraction_method']='consolidated_release_templates_v2'
        fact['id']=store.fingerprint(fact)
        facts.append(fact)
    return facts


def market_outcomes(event,series):
    if not event['public_at']:return {}
    days=sorted(series.get('Nifty 50',{}))
    available=[d for d in days if d>event['public_at'][:10]]
    if not available:return {}
    start=days.index(available[0]);result={}
    # 1D is retained only as a compatibility key for existing review/evaluation
    # code; its explicit display label describes the actual two-session interval.
    for name,offset in [('ENTRY_SESSION',0),('1D',1),('5D',4),('20D',19),('60D',59)]:
        if start+offset>=len(days):continue
        entry,exit=days[start],days[start+offset]
        stock=series.get(event['symbol'],{});benchmark=series.get('Nifty 50',{})
        selected=days[start:start+offset+1]
        if any(d not in stock or stock[d]['bar']['volume']<=0 for d in selected):continue
        s0,s1=stock[entry]['bar']['open'],stock[exit]['bar']['close']
        b0,b1=benchmark[entry]['bar']['open'],benchmark[exit]['bar']['close']
        sr,br=(s1/s0-1)*100,(b1/b0-1)*100
        result[name]={'protocol_version':'market-outcomes-v2','display_label':'Entry open to next-session close (2 sessions)' if name=='1D' else f'{offset+1}-session holding return (entry open to final close)',
                      'holding_sessions':offset+1,'status':'provisional_unadjusted','benchmark':'Nifty 50','entry_day':entry,'exit_day':exit,'stock_entry_open':s0,'stock_exit_close':s1,
                      'benchmark_entry_open':b0,'benchmark_exit_close':b1,'stock_return_pct':sr,'benchmark_return_pct':br,'excess_return_pct':sr-br,
                      'label':int((1 if event['kind']!='cancellation' else -1)*(sr-br)>0),'label_is_verified':False,
                      'outcome_public_after':day_end(exit).isoformat(),'price_sources':{event['symbol']:stock[entry]['source_id'],'Nifty 50':benchmark[entry]['source_id']},
                      'prices':{event['symbol']:{'entry_open':s0,'exit_close':s1},'Nifty 50':{'entry_open':b0,'exit_close':b1}},
                      'long_cost_scenarios_pct':{str(bps):sr-bps/100 for bps in (20,50,100)}}
        sector=series.get('Nifty Infra',{})
        if all(d in sector for d in selected):
            sector_return=(sector[exit]['bar']['close']/sector[entry]['bar']['open']-1)*100
            result[name]['alternative_benchmark']={'protocol':'nifty-infra-excess-v1','benchmark':'Nifty Infra','benchmark_return_pct':sector_return,
              'stock_minus_sector_return_pct':sr-sector_return,'source_ids':sorted({sector[d]['source_id'] for d in selected}),
              'status':'provisional_unadjusted_broker_records','used_as_primary_training_label':False,
              'caveat':'Broad infrastructure proxy; business-segment fit and adjustment verification remain incomplete.'}
    return result


def historical_context(event,previous,facts):
    cutoff=event['public_lower']
    eligible=[r for r in previous if r['event']['public_at']<cutoff and r['event']['order_value_cr'] is not None]
    same=[r for r in eligible if r['event']['company']==event['company']]
    # Only comparable T&D-family peers, not every diversified/road/rail contractor.
    family=lambda s:'transmission' in s or s=='power_epc'
    peers=[r for r in eligible if r['event']['company']!=event['company'] and family(r['event']['segment']) and family(event['segment'])]
    values=[r['event']['order_value_cr'] for r in same]
    amount=event['order_value_cr']
    window=[r for r in same if (datetime.fromisoformat(cutoff)-datetime.fromisoformat(r['event']['public_at'])).days<=365]
    similar_size=[r for r in window if amount and .75*amount<=r['event']['order_value_cr']<=1.25*amount]
    peer_values=[r['event']['order_value_cr'] for r in peers]
    def percentile(v):return 100*sum(x<=amount for x in v)/len(v) if v and amount is not None else None
    return {'prior_company_orders':len(values),'prior_365d_orders':len(window),'similar_size_orders_prior_365d':len(similar_size),
            'prior_company_median_order_cr':statistics.median(values) if values else None,'company_order_percentile':percentile(values),
            'prior_other_company_orders':len(peer_values),'industry_order_percentile':percentile(peer_values),
            'coverage_warning':'Observed collected announcements only; incomplete archives cannot establish true order frequency. Percentiles are descriptive, not calibrated probabilities.'}



def build():
    manifest=json.loads((ROOT/'runtime/historical/epc-sources.json').read_text(encoding='utf-8'))
    sources={s['id']:s for s in store.sources(DB)}
    with store.connect(DB,readonly=True) as db:
        receipts={r['sha256']:r['collected_at'] for r in db.execute('SELECT sha256,MIN(collected_at) AS collected_at FROM research_receipts GROUP BY sha256')}
    for s in sources.values():s['collected_at']=receipts[s['sha256']]
    series={}
    prices=json.loads((ROOT/'runtime/historical/epc-prices.json').read_text())
    check_file=ROOT/'runtime/historical/epc-price-checks.json'
    price_checks=json.loads(check_file.read_text()) if check_file.exists() else {'checks':[],'errors':[]}
    with store.connect(DB,readonly=True) as db:
        for symbol,info in prices['series'].items():
            series[symbol]={r['day']:json.loads(r['payload']) for r in db.execute('SELECT day,payload FROM research_prices WHERE batch=? AND symbol=?',(info['batch'],symbol))}
            original=json.loads(sources[info['source_id']]['content'])['rows']
            expected=[dict(zip(['timestamp','open','high','low','close','volume'],bar)) for bar in original]
            actual=[v['bar'] for _,v in sorted(series[symbol].items())]
            if store.fingerprint(expected)!=store.fingerprint(actual):raise ValueError('Normalized prices differ from retained fresh broker source: '+symbol)
    facts=[];events=[];errors=[];documents=[]
    for doc in manifest['documents']:
        source=sources[doc['source_id']]
        if store.fingerprint(source['content'])!=source['sha256']:raise ValueError('Artifact corruption')
        try:
            event,ff,document=extract_document(source,doc)
            if doc['company']=='SKIPPER' and re.search(r'financial results|financial performance|investor presentation',document['text'][:1800],re.I):
                if document['public_at']:ff.extend(skipper_candidates(source,document['public_at']))
            if doc['company'] in ('BAJEL','TRANSRAILL'):
                if document['public_at']:ff.extend(quarterly_release_candidates(source,document['text'],document['public_at']))
            documents.append(document);facts.extend(ff)
            if event:events.append(event)
        except Exception as error:errors.append({'id':doc['source_id'],'reason':str(error)[:250]})
    # Explicit, hashed import of the previous original-release evidence; never current financial data.
    old=ROOT/'runtime/historical/research.sqlite3'
    imported=[]
    if old.exists():
        old_sources={s['id']:s for s in store.sources(old)}
        with store.connect(old,readonly=True) as db:
            old_facts=[json.loads(r[0]) for r in db.execute('SELECT payload FROM research_facts')]
        for fact in old_facts:
            if any(f['id']==fact['id'] for f in facts):continue
            source=old_sources[fact['source_id']]
            store.source(DB,source['id'],source['kind'],source['url'],source['content'],source['metadata'],source['content_type'])
            imported.append(source['sha256']);facts.append(fact)
        # Two narrow annual order-intake patterns: reject YTD headlines and preserve release dates/basis.
        for source in old_sources.values():
            if source['kind']!='financial':continue
            body,_=text(source['content'],source['content_type'])
            original=next((f for f in facts if f['source_id']==source['id']),None)
            if original:
                facts.extend(kec_quarterly_candidates({**source,'collected_at':original.get('collected_at')},body,original['public_at']))
            if 'year-ended-31-march' not in source['url']:continue
            match=re.search(r'Order Intake:\s*FY\d{2} Order intake of\s*'+MONEY,body,re.I)
            previous=next((f for f in facts if f['source_id']==source['id'] and f['metric']=='annual_revenue_cr'),None)
            if match and previous:
                fact={**previous,'metric':'annual_order_intake_cr','value':float(match[1].replace(',','')),'evidence':match[0]}
                fact['id']=store.fingerprint([source['id'],'annual_order_intake_cr',fact['value']]);facts.append(fact)
    store.save_rows(DB,'research_facts',facts)
    # Alias metrics only in the feature view, preserving exact extracted basis/wording in source records.
    normalized=[]
    aliases={'net_debt_cr':'net_debt_including_acceptances_cr','order_book_cr':'order_book_excluding_L1_cr'}
    for f in facts:normalized.append({**f,'reported_metric':f['metric'],'metric':aliases.get(f['metric'],f['metric'])})
    rows=[];seen=set()
    universe=manifest['universe']
    for event in sorted(events,key=lambda e:(e['public_at'] or '',e['id'])):
        flags=list(event['flags'])
        optional_financial_warnings=[]
        checked=[c for c in price_checks['checks'] if c['event_id']==event['id']]
        if any(not c['matches'] for c in checked):flags.append('official_price_mismatch')
        if not event['public_at']:flags.append('publication_unknown')
        elif not universe['start']<=event['public_at'][:10]<=universe['end']:flags.append('outside_requested_window')
        if event['identity_key'] in seen:flags.append('possible_duplicate')
        seen.add(event['identity_key'])
        selected=point_in_time_facts(normalized,event) if event['public_lower'] else {}
        ctx=pre_context(event,series.get(event['symbol'],{}),sorted(series.get('Nifty 50',{}))) if event['public_lower'] else {'rally_20d_pct':None,'median_turnover_proxy_inr':None,'status':'publication_unknown'}
        if event['public_lower']:
            ctx['market_pre20_return_pct']=pre_context(event,series.get('Nifty 50',{}),sorted(series.get('Nifty 50',{})))['rally_20d_pct']
            # Index volume is not used as a liquidity gate. Compute prior return directly on aligned sessions.
            before=[d for d in sorted(series.get('Nifty 50',{})) if d<event['public_lower'][:10]][-21:]
            for symbol,key in [('Nifty 50','market_pre20_return_pct'),('Nifty Infra','industry_pre20_return_pct')]:
                ctx[key]=((series[symbol][before[-1]]['bar']['close']/series[symbol][before[0]]['bar']['close']-1)*100 if len(before)==21 and all(d in series.get(symbol,{}) for d in before) else None)
        feat=engineered_features(event,selected,ctx)
        revenue=selected.get('annual_revenue_cr',{}).get('value')
        backlog=selected.get('order_book_excluding_L1_cr',{}).get('value')
        intake=selected.get('annual_order_intake_cr',{}).get('value')
        amount=event['order_value_cr'];duration=event['duration_months']
        feat.update(annualized_order_to_revenue_pct=(amount/(duration/12)/revenue*100 if amount is not None and revenue and duration else None),
                    order_to_backlog_pct=amount/backlog*100 if amount is not None and backlog else None,
                    book_to_bill=intake/revenue if intake is not None and revenue else None)
        trends={}
        if event['public_lower']:
            for metric in ('net_debt_including_acceptances_cr','annual_ebitda_margin_pct','order_book_excluding_L1_cr'):
                known=[f for f in normalized if f['company']==event['company'] and f['metric']==metric and f['public_at']<event['public_lower']]
                latest_by_period={}
                for f in sorted(known,key=lambda f:f['public_at']):latest_by_period[f['period_end']]=f
                ordered=[latest_by_period[p] for p in sorted(latest_by_period)]
                if len(ordered)>=2:
                    old,new=ordered[-2:]
                    trends[metric]={'change':new['value']-old['value'],'from_period':old['period_end'],'to_period':new['period_end'],
                      'from_value':old['value'],'to_value':new['value'],'source_urls':[old['source_url'],new['source_url']],
                      'caveat':'Sequential reported periods, not necessarily year-on-year; seasonality and definition changes require review.'}
        for f in selected.values():
            max_age=550 if f['metric'].startswith('annual_') else 200
            if (datetime.fromisoformat(event['public_lower']).date()-date.fromisoformat(f['period_end'])).days>max_age:
                # Newly inspected business-outcome/quarterly fields are not
                # mandatory model inputs. Preserve their warnings separately
                # rather than silently changing the existing eligibility cohort.
                (optional_financial_warnings if f['metric'].startswith(('quarterly_','management_')) else flags).append('stale_'+f['metric'])
        severe={'not_a_confirmed_contract_event','issuer_identity_not_found','document_publication_date_missing','index_document_date_disagreement','order_amount_not_grounded','order_amount_unknown_or_range','repeat_or_incremental_scope_requires_review','official_price_mismatch','ocr_required','publication_unknown','possible_duplicate','outside_requested_window'}
        provisional=not severe.intersection(flags)
        outcomes=market_outcomes(event,series) if provisional else {}
        unknown=['contract-specific margin','payment milestones','incremental vs replacement revenue','earnings revision','competitor contract profitability','cash-flow position']
        if duration is None:unknown.append('execution duration')
        for metric in ('annual_revenue_cr','net_debt_including_acceptances_cr','order_book_excluding_L1_cr','annual_ebitda_margin_pct'):
            if metric not in selected:unknown.append(metric)
        gates=['publication_or_dissemination_not_independently_verified','independent_financial_review_pending','corporate_action_adjustments_unverified','canonical_identity_review_pending']
        if not outcomes.get('1D'):gates.append('complete_market_reaction_missing')
        if any(f.startswith('stale_') for f in flags):gates.append('stale_financial_context')
        if any(k not in selected for k in ('annual_revenue_cr','net_debt_including_acceptances_cr','order_book_excluding_L1_cr','annual_ebitda_margin_pct')):
            gates.append('missing_contemporaneous_financial_context')
        turnover=ctx.get('median_turnover_proxy_inr')
        if not turnover or 100000/turnover>.01:gates.append('liquidity_gate_failed_or_unknown')
        row={'id':event['id'],'event':event,'facts':selected,'features':feat,'pre_context':ctx,'outcomes':outcomes,'flags':sorted(set(flags)),'optional_financial_warnings':optional_financial_warnings,
             'eligibility':'provisional' if provisional else 'raw','research_verified':False,'operational_verified':False,'eligible_for_training':False,'training_exclusions':gates,
             'operational_exclusions':['source_usage_terms_not_confirmed_for_operational_use','live_input_availability_not_verified','validated_model_not_available'],
             'official_price_spot_checks':checked,'financial_trends':trends,'fundamental_significance':{'order_to_annual_revenue_pct':feat['materiality_pct'],'annualized_order_to_revenue_pct':feat['annualized_order_to_revenue_pct'],
               'order_to_backlog_pct':feat['order_to_backlog_pct'],'book_to_bill':feat['book_to_bill'],'interpretation':'Sourced descriptive ratios; incomplete contract economics prevent a verified earnings-impact estimate.',
               'company_margin_is_contract_margin':False,'earnings_scenario':None,'unknown_facts':unknown},
             'market_reaction_prediction':{'probability':None,'status':'abstain','reason':'No eligible calibrated multi-company model'},'delivery':'paper_only'}
        row['historical_context']=historical_context(event,[r for r in rows if r['eligibility']=='provisional'],selected) if event['public_lower'] else {}
        row['volume_context']=volume_context(event,series.get(event['symbol'],{}),sorted(series.get('Nifty 50',{})))
        row['market_cap_context']={'category':'unknown','status':'historical_classification_not_acquired','source_url':'https://www.amfiindia.com/otherdata/categorisation-of-stocks','as_of':None,'caveat':'Requires dated classification published before the event; no present-day category backfilled into history.'}
        # Optional unknowns are encoded with explicit indicators, not asserted as financial zeros.
        # The pre-existing mandatory feature/review gates are preserved.
        duration_years=(duration/12 if duration else event.get('duration_days',0)/365 if event.get('duration_days') else None)
        debt_change=trends.get('net_debt_including_acceptances_cr',{}).get('change')
        optional={'duration_years':duration_years,'conditional_event':float(event['contract_status']=='conditional'),'amendment_event':float(event['kind']=='amendment'),'annualized_materiality':feat['annualized_order_to_revenue_pct']/100 if feat['annualized_order_to_revenue_pct'] is not None else None,
                  'pre_event_relative_volume':row['volume_context']['last_session_vs_prior20_median'],
                  'pre_event_volume_5v20':row['volume_context']['last5_mean_vs_previous20_mean'],
                  'book_to_bill':feat['book_to_bill'],'debt_change_to_annual_revenue':debt_change/revenue if debt_change is not None and revenue else None,
                  'prior_company_order_percentile':row['historical_context'].get('company_order_percentile') if row['historical_context'].get('prior_company_orders',0)>=5 else None,
                  'prior_industry_order_percentile':row['historical_context'].get('industry_order_percentile') if row['historical_context'].get('prior_other_company_orders',0)>=10 else None}
        feat['optional_model_inputs']=optional
        feat['names']=list(feat['names']);feat['values']=list(feat['values'])
        for name,v in optional.items():
            feat['names'].extend([name,name+'_unknown']);feat['values'].extend([v if v is not None else 0.,float(v is None)])
        rows.append(row)
    semantic_file=ROOT/'runtime/historical/epc-semantics.json'
    semantics=json.loads(semantic_file.read_text()) if semantic_file.exists() else None
    for row in rows:
        assisted=semantics['entries'].get(row['id']) if semantics else None
        if assisted and assisted['text_sha256']==store.fingerprint(row['event']['economic_development'].encode()):
            row['semantic_assistance']=assisted
            row['event']['semantic_method']='pretrained_encoder_assisted_grounded_patterns_v1'
    # Reviews are evidence-bound and append-only. A rebuild with changed evidence invalidates them.
    with store.connect(DB) as db:
        db.execute('CREATE TABLE IF NOT EXISTS research_reviews(id TEXT PRIMARY KEY,created_at TEXT NOT NULL,payload TEXT NOT NULL)')
        reviews=[json.loads(r[0]) for r in db.execute('SELECT payload FROM research_reviews ORDER BY created_at')]
    reviewed={}
    fundamentally_reviewed={}
    independent_fact_reviews={}
    active_facts={f['id']:f for f in facts}
    for review in reviews:
        for item in review.get('events',[]):
            (fundamentally_reviewed if review.get('target')=='fundamental_verified' else reviewed)[item['id']]=(item,review)
        if review.get('target')=='financial_facts_verified':
            for batch in review['financial_source_reviews']:
                for fid,digest in batch['fact_bindings'].items():
                    if fid in active_facts and store.fingerprint(active_facts[fid])==digest:independent_fact_reviews[fid]=review['id']
    for row in rows:
        row['independently_reviewed_fact_ids']=[f['id'] for f in row['facts'].values() if f['id'] in independent_fact_reviews]
        item,review=reviewed.get(row['id'],(None,None))
        evidence_binding=store.fingerprint({'event':row['event'],'facts':row['facts'],'outcomes':row['outcomes'],'flags':row['flags']})
        if item and item.get('evidence_binding')==evidence_binding and row['eligibility']=='provisional':
            row.update(eligibility='research_verified',research_verified=True,eligible_for_training=True,review_id=review['id'])
            row['outcomes']['1D'].update(label_is_verified=True,verification_scope='historical_research_only')
            row['training_exclusions']=[]
        item_f,review_f=fundamentally_reviewed.get(row['id'],(None,None))
        fundamental_binding=store.fingerprint({'event':row['event'],'annual_revenue':row['facts'].get('annual_revenue_cr')})
        row['fundamental_verified']=row['research_verified'] or bool(item_f and item_f.get('evidence_binding')==fundamental_binding and row['facts'].get('annual_revenue_cr',{}).get('id') in independent_fact_reviews and 'stale_annual_revenue_cr' not in row['flags'] and row['eligibility'] in ('provisional','research_verified'))
        if item_f and row['fundamental_verified']:row['fundamental_review_id']=review_f['id']
    for row in rows:
        row['comparables']=comparables(rows,row)
        row['memory_statistics']=memory_statistics(row['comparables'])
        row['incomplete_comparables']=[m for m in comparables(rows,row,limit=len(rows),include_incomplete=True) if not m['financial_comparable_eligible']][:5]
        row['business_developments']=business_developments(row,facts)
        row['trailing_revenue']=trailing_revenue(facts,row['event']) if row['event']['public_lower'] else {'value_cr':None,'status':'publication_unknown'}
        ttm=row['trailing_revenue']['value_cr']
        row['fundamental_significance']['order_to_trailing_revenue_pct']=row['event']['order_value_cr']/ttm*100 if ttm and row['event']['order_value_cr'] is not None else None
        row['quarterly_business_outcomes']=quarterly_developments(row['event'],facts)
        row['standalone_financial_context']=standalone_context(row['event'],facts)
    corroboration=attach_corroboration(rows,ROOT,sources,price_checks)
    from .research_experiments import assign_tiers
    experimental_evidence=assign_tiers(rows,ROOT,sources)
    ready_for_review=[r for r in rows if r['eligibility']=='provisional' and not r['features']['missing'] and not any(f.startswith('stale_') for f in r['flags']) and r['outcomes'].get('1D')]
    review_ready_summary={'events':len(ready_for_review),'companies':len({r['event']['company'] for r in ready_for_review}),
       'shared_financial_statement_batches':len({(f['company'],f['period_end'],f['basis'],f['source_sha256']) for r in ready_for_review for f in r['facts'].values()}),
       'exact_exchange_document_matches':sum(r['source_corroboration'].get('exchange_identity_corroborated',False) for r in ready_for_review),
       'official_primary_price_outcomes':sum(r['primary_price_corroboration']['all_four_legs_match'] for r in ready_for_review),
       'base_calendar_matches':sum(r['calendar_corroboration']['status']=='matches_base_calendar' for r in ready_for_review),
       'independently_reviewed_financial_facts':len(independent_fact_reviews),
       'independently_reviewed_events':sum(r['research_verified'] for r in rows),'model_sample_minimum':120}
    for row in rows:
        row['separate_assessments'],row['research_alert']=separate_assessments(row)
    valid=[r for r in rows if r['eligibility'] in ('provisional','research_verified')]
    matched=[r for r in valid if r['outcomes'].get('1D')]
    review_queue=Counter(g for r in rows for g in r['training_exclusions'])
    import importlib.metadata as metadata
    packages={}
    for package in ('catboost','lightgbm','scikit-learn','sentence-transformers'):
        try:packages[package]=metadata.version(package)
        except metadata.PackageNotFoundError:packages[package]=None
    models={name:{'status':'blocked_eligibility','out_of_sample_predictions':0,'accuracy':None,'precision':None,'recall':None,'brier':None,'calibration_error':None,'after_cost_performance':None} for name in ('constant_rate','fundamental_rules','historical_similarity','logistic_interactions','catboost','lightgbm')}
    reasons=[f"Independently research-reviewed events: {sum(r['research_verified'] for r in rows)}; other calculated outcomes remain provisional.",
             'Original publication availability and canonical identity require independent review.',
             'Corporate-action adjustment and session-calendar review are incomplete.',
             'Contemporaneous financial context is incomplete across issuers; debt definitions differ and are preserved in cited facts.',
             'Strict minimum: 120 eligible labels, 3 eligible companies, 20 event days, purged 50/20/20 train/calibration/test minima with both classes.']
    verified=[r for r in rows if r['research_verified']]
    verified_facts={f['id'] for r in verified for f in r['facts'].values()}|set(independent_fact_reviews)
    counts={'announcements_collected':len(manifest['documents']),'raw_index_records':len(manifest['candidates']),
            'priority_announcement_candidates':sum(c['priority'] and not c.get('outside_title_window',False) for c in manifest['candidates']), 'unique_corporate_events_provisional':len({r['event']['identity_key'] for r in valid}),
            'parsed_order_events':len(rows),'verified_financial_facts':len(verified_facts),'extracted_financial_facts':len(facts),'completed_verified_training_labels':len(verified),
            'provisional_1D_reactions':len(matched),'companies_with_events':len({r['event']['company'] for r in valid}),
            'companies_with_documents':len({d['company'] for d in manifest['documents']}),'configured_companies':len(universe['companies']),
            'business_segments':len({r['event']['segment'] for r in valid}),'industry_families':1 if valid else 0,
            'events_with_cross_company_matches':sum(bool(r['comparables']) for r in valid),'verified_comparable_events':len({c['id'] for r in valid for c in r['comparables'] if c['eligibility']=='research_verified'}),
            'earliest_event_date':min((r['event']['pdf_date'] for r in valid),default=None),'latest_event_date':max((r['event']['pdf_date'] for r in valid),default=None),
            'fresh_price_bars':sum(i['rows'] for i in prices['series'].values()),'fresh_price_series':len(prices['series'])}
    counts.update(verified_unique_corporate_events=len(verified),verified_price_outcomes=sum(o.get('label_is_verified',False) for r in rows for o in r['outcomes'].values()),
                  complete_non_stale_financial_feature_records=sum(not r['features']['missing'] and not any(f.startswith('stale_') for f in r['flags']) for r in valid))
    counts.update(companies_with_financial_candidates=len({f['company'] for f in facts}),
       quarterly_financial_candidates=sum(f['metric'].startswith('quarterly_') for f in facts),
       unresolved_financial_scope_candidates=sum(f['basis']=='unresolved' for f in facts),
       paper_informational_research_alerts=sum(r['research_alert']['status']=='paper_information_only' for r in rows),
       independently_evaluated_predictions=0)
    counts['independently_verified_fundamental_events']=sum(r['fundamental_verified'] for r in rows)
    counts['verified_unique_corporate_events']=len({r['event']['identity_key'] for r in rows if r['fundamental_verified']})
    counts['unique_financial_claims']=len({(f['company'],f['metric'],f['basis'],f['period_end'],f['value'],f['unit']) for f in facts})
    financial_coverage=[{'company':company,'candidate_versions':sum(f['company']==company for f in facts),
        'consolidated_versions':sum(f['company']==company and f['basis']=='consolidated' for f in facts),
        'standalone_versions':sum(f['company']==company and f['basis']=='standalone' for f in facts),
        'unresolved_scope_versions':sum(f['company']==company and f['basis']=='unresolved' for f in facts),
        'metrics':sorted({f['metric'] for f in facts if f['company']==company})} for company in sorted({f['company'] for f in facts})]
    diagnostics={'raw_state_events':sum(r['eligibility']=='raw' for r in rows),
       'events_with_complete_mandatory_features':sum(not r['features']['missing'] for r in valid),
       'non_stale_complete_feature_events_with_1D_outcomes':sum(not r['features']['missing'] and not any(f.startswith('stale_') for f in r['flags']) and bool(r['outcomes'].get('1D')) for r in valid),
       'independent_review_batches':len(reviews),'extraction_and_quality_flags':dict(Counter(f for r in rows for f in r['flags']))}
    limitations=reasons+['Issuer archives are incomplete and not exchange-wide censuses; 1,000 priority candidates is a target, not an achieved count.',
      'Outcome protocol v2 adds entry-session return and uses 5/20/60 actual holding sessions. Compatibility key 1D explicitly means entry open to next-session close (2 sessions). Older protocols must not be pooled. Intraday dissemination delays are not modeled.',
      'Returns use unadjusted SmartAPI daily records. Splits, bonuses, dividends and demergers can distort them; all labels remain provisional.',
      'Nifty 50 remains the primary label benchmark. Separate Nifty Infra comparisons are provisional broad-sector proxies. The old pilot averaged market/sector returns; protocols must not be pooled.',
      'Observed reactions do not identify causal impact; overlapping news, earnings, market conditions and survivorship/selection bias remain.',
      'Grounded extraction is narrow and can miss or misclassify mixed orders, ranges, conditions and duration. Independent reviewer approval is not automated.',
      'Net debt including acceptances (KEC) and reported net debt (KPIL) differ; cross-company health comparisons are approximate and explicitly cited.',
      'No assumed company-wide margin is applied to a contract. Cash-flow and contract profitability verification remain incomplete.',
      'No validated reaction probability, predictive accuracy, calibration curve or strategy performance is available. Cost figures attached to outcomes are mechanical long-only scenarios, not backtested model returns.',
      'Complete mandatory financial contexts remain concentrated in KEC/KPIL. Skipper, Bajel and Transrail candidates add sourced financial knowledge but do not resolve every mandatory definition. Standalone debt, gross debt, unresolved scope and including-L1 backlog cannot fill incompatible consolidated/net-debt/excluding-L1 features. Power Mech and NCC financial coverage is still missing.',
      'The generic pretrained encoder and prototype labels have not been financially validated. Its historical training-corpus cutoff is not independently certified; semantic assistance does not establish point-in-time model availability.',
      'Only a subset of configured archives and available periods was acquired. A disclosed small official-PDF supplement is not an exhaustive or representative historical sample. No dedicated BSE historical adapter was added.',
      'Public documents are collected for personal research; crawler policies are honored. Operational usage, redistribution and provider licensing require confirmation.']
    limitations.extend(['Historical small/midcap classification has not been acquired; current volume context does not establish market-cap coverage or predictive value.',
       'Repeated walk-forward origins and estimated market-model abnormal returns remain unimplemented. Separate sector comparisons do not establish validated sector-adjusted training performance.',
       'Fixed next-four-quarter outcomes and sourced YoY comparisons are available where original reports exist; broad quarterly coverage, statutory cash flow, working capital and contract-specific backlog conversion remain incomplete. Company results are not causal contract labels.',
       'Paper informational research alerts are implemented but no real event has been independently approved to generate one. External delivery and predictive alerts remain disabled.',
       'Daily next-session outcomes can miss the immediate response to intraday announcements. Actual NSE dissemination evidence is exposed where corroborated; no intraday execution claim is made.'])
    by_company=[]
    for company in universe['companies']:
        rr=[r for r in rows if r['event']['company']==company['id']]
        by_company.append({**company,'documents':sum(d['company']==company['id'] for d in manifest['documents']),
          'raw_candidates':sum(c['company']==company['id'] for c in manifest['candidates']), 'events':len(rr),'provisional_events':sum(r['eligibility']=='provisional' for r in rr),
          'reactions':sum(bool(r['outcomes'].get('1D')) for r in rr),'financial_facts':sum(f['company']==company['id'] for f in facts),
          'complete_non_stale_feature_events':sum(r['eligibility']!='raw' and not r['features']['missing'] and not any(f.startswith('stale_') for f in r['flags']) for r in rr),
          'research_verified_labels':sum(r['research_verified'] for r in rr),
          'fresh_price_rows':prices['series'].get(company['symbol'],{}).get('rows',0)})
    distribution=Counter(r['event']['company'] for r in valid)
    total=sum(distribution.values())
    concentration={'event_counts':dict(distribution),'top_two_share':sum(sorted(distribution.values(),reverse=True)[:2])/total if total else None,
       'company_herfindahl':sum((n/total)**2 for n in distribution.values()) if total else None,
       'effective_number_of_companies':total**2/sum(n*n for n in distribution.values()) if total else 0,
       'companies_with_complete_financial_context':sum(c['complete_non_stale_feature_events']>0 for c in by_company),
       'warning':'Event-weighted descriptive coverage; not a representative universe. Training and held-out issuer coverage must be reported separately.'}
    volume_priority={'protocol':'pre-event-volume-v1','thresholds_fixed_not_optimized':[3,5],
       'events_with_25_prior_sessions':sum(r['volume_context']['status']=='provisional_unadjusted' for r in valid),
       'events_ge_3x_last_session_volume':sum(r['volume_context']['surge_ge_3x'] is True for r in valid),
       'events_ge_5x_last_session_volume':sum(r['volume_context']['extreme_ge_5x'] is True for r in valid),
       'historical_cap_categories':{'unknown':len(valid),'small_cap':0,'mid_cap':0,'large_cap':0},
       'priority':'Expand small/midcap financial-event coverage, including unusually active stocks; retain normal-volume controls and failed/delisted coverage.',
       'limitations':['No point-in-time AMFI classifications acquired; small/midcap coverage cannot yet be established.', 'Volume is provisional, unadjusted, and strictly pre-announcement; no directional inference or candlestick patterns.']}
    example=next((r for r in valid if r['event']['company']=='KEC' and r['event']['pdf_date']=='2025-01-24'),None)
    memory_checks=memory_audit(rows,example) if example else {'status':'requested_example_unavailable'}
    report={'schema':'fundamental-workbench-v2','built_at':store.stamp(),'execution_mode':'offline_replay_of_explicit_retained_acquisitions_no_server_or_delivery','paper_mode':True,'counts':counts,'coverage':by_company,'eligibility_diagnostics':diagnostics,
            'company_concentration':concentration,'volume_and_size_priority':volume_priority,'memory_audit':memory_checks,'memory_policy':MEMORY_POLICY,
            'review_plan':review_plan(rows,facts,sources),
            'source_corroboration':corroboration,
            'financial_coverage':financial_coverage,
            'review_ready_summary':review_ready_summary,
            'extraction_audit':[{'id':r['id'],'company':r['event']['company'],'date':r['event']['pdf_date'],'archive_date':r['event']['archive_date'],'title':r['event']['title'],'event_class':r['event']['event_class'],'amount_cr':r['event']['order_value_cr'],'eligibility':r['eligibility'],'flags':r['flags'],'source_url':r['event']['source_url'],'document_identity':r['event']['document_identity'],'announcement_identity':r['event']['announcement_identity'],'underlying_contract_identity':None} for r in rows if (r['event']['company']=='KPIL' and r['event']['pdf_date']=='2026-05-20') or (r['event']['company']=='BAJEL' and r['event']['pdf_date']=='2026-10-26') or (r['event']['company']=='HGINFRA' and r['event']['pdf_date'] in ('2022-12-29','2024-03-08'))],
            'semantic_model':{k:v for k,v in semantics.items() if k!='entries'} if semantics else {'status':'not_run','method':'grounded_patterns_and_word_overlap','probability':None},
            'models':models,'packages':packages,'official_price_checks':price_checks,'training_blockers':reasons,'limitations':limitations,'review_batches':[{'reason':r,'events':n,'required_checks':list(CHECKS)} for r,n in review_queue.most_common()],
            'eligibility_levels':{'raw':'Collection and inspection','provisional':'Explicit exploratory analysis only','research_verified':'Independent evidence/price review; eligible for historical experiments subject to sample gates','operational_verified':'Separate validated timing, sources, model and paper-alert controls; research approval alone is insufficient'},
            'acquisition':{'fresh_prices':prices,'smartapi_initial_diagnostic':json.loads((ROOT/'runtime/historical/smartapi-diagnostic.json').read_text()) if (ROOT/'runtime/historical/smartapi-diagnostic.json').exists() else None,'source_errors':manifest['errors'],'extraction_errors':errors,'document_reuses_explicit':manifest.get('explicit_document_reuses',0),'selection':manifest['selection']},
            'leakage_checks':{'financial_fact_cutoff_violations':sum(f['public_at']>=r['event']['public_lower'] for r in valid for f in r['facts'].values()),
              'comparator_outcome_cutoff_violations':sum(c['outcome']['outcome_public_after']>=r['event']['public_lower'] for r in valid for c in r['comparables']),
              'pre_event_price_cutoff_violations':sum(bool(r['pre_context'].get('last_price_day') and r['pre_context']['last_price_day']>=r['event']['public_lower'][:10]) for r in valid),
              'entry_day_cutoff_violations':sum(o['entry_day']<=r['event']['public_at'][:10] for r in valid for o in r['outcomes'].values()),
              'artifact_integrity_violations':sum(store.fingerprint(s['content'])!=s['sha256'] for s in sources.values()),
              'ttm_financial_cutoff_violations':sum(f['public_at']>=r['event']['public_lower'] for r in valid for f in r['trailing_revenue'].get('source_facts',[])),
              'ttm_stale_context_violations':sum(bool(r['trailing_revenue'].get('value_cr') is not None and (date.fromisoformat(r['event']['public_lower'][:10])-date.fromisoformat(r['trailing_revenue']['as_of_period_end'])).days>200) for r in valid),
              'quarterly_business_outcome_period_violations':sum(q['period_end']<=r['event']['public_at'][:10] for r in valid for q in r['quarterly_business_outcomes']),
              'independent_historical_availability_verified':False},
            'provenance':{'manifest_sha256':store.fingerprint(manifest),'price_manifest_sha256':store.fingerprint(prices),'implementation_sha256':store.fingerprint(Path(__file__).read_bytes()),'memory_implementation_sha256':store.fingerprint((ROOT/'server/research_memory.py').read_bytes()),'review_implementation_sha256':store.fingerprint((ROOT/'server/research_review.py').read_bytes()),'imported_prior_financial_source_sha256':sorted(set(imported))}}
    report['provenance']['review_submission_implementation_sha256']=store.fingerprint((ROOT/'tools/review_research.py').read_bytes())
    report['provenance']['financial_evidence_implementation_sha256']=store.fingerprint((ROOT/'server/financial_evidence.py').read_bytes())
    report['provenance']['corroboration_implementation_sha256']=store.fingerprint((ROOT/'tools/corroborate_research.py').read_bytes())
    report['experimental_evidence']=experimental_evidence
    report['provenance']['experimental_evidence_implementation_sha256']=store.fingerprint((ROOT/'server/research_experiments.py').read_bytes())
    report['build_id']=store.fingerprint({'rows':rows,'report':{k:v for k,v in report.items() if k!='built_at'}})
    RESULTS.mkdir(parents=True,exist_ok=True)
    (RESULTS/'workbench.json').write_text(json.dumps({'report':report,'events':rows},indent=2,ensure_ascii=False),encoding='utf-8')
    (RESULTS/'scorecard.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    # Source payloads stay in SQLite; the text cache supports evidence inspection/embedding without re-downloading.
    (ROOT/'runtime/historical/epc-text.json').write_text(json.dumps(documents,ensure_ascii=False),encoding='utf-8')
    with store.connect(DB) as db:
        identity=report['build_id']
        db.execute('INSERT OR IGNORE INTO research_builds VALUES(?,?,?,?,?)',(identity,report['provenance']['manifest_sha256'],store.fingerprint({'version':'market-outcomes-v2','benchmark':'Nifty 50','horizon_offsets':[0,1,4,19,59],'memory_policy':MEMORY_POLICY,'gates':CHECKS}),report['built_at'],store.encode(report)))
        for row in rows:db.execute('INSERT OR IGNORE INTO research_snapshots VALUES(?,?,?)',(identity,row['id'],store.encode(row)))
        db.execute('INSERT OR IGNORE INTO research_runs VALUES(?,?,?)',(identity,report['built_at'],store.encode(report)))
        db.execute('CREATE TABLE IF NOT EXISTS research_reviews(id TEXT PRIMARY KEY,created_at TEXT NOT NULL,payload TEXT NOT NULL)')
    report['physical_database_statistics']=store.statistics(DB)
    return report,rows


def workbench():
    path=RESULTS/'workbench.json'
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'report':None,'events':[]}
