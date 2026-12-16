"""Additional source-scoped financial candidates, not independent approvals."""
import re
from datetime import date
from . import research_store as store

NUMBER=r'(-?[\d,]+(?:\.\d+)?)'


def fact(source,metric,value,unit,basis,period,pub,evidence,page,definition,original_unit='INR_crore'):
    result={'company':source['metadata']['company'],'metric':metric,'value':value,'unit':unit,'basis':basis,
      'period_end':period,'public_at':pub,'source_id':source['id'],'source_sha256':source['sha256'],'source_url':source['url'],
      'collected_at':source.get('collected_at'),'evidence':evidence,'page':page,'definition':definition,
      'original_unit':unit if unit=='percent' else original_unit,'conversion_to_INR_crore':None if unit=='percent' else .1 if original_unit=='INR_million' else 1,
      'verification':'provisional_source_scoped_extraction','historical_posting_verified':False,'extraction_method':'scoped_financial_pages_v2'}
    result['id']=store.fingerprint(result)
    return result


def period_for(quarter,fy):
    year=2000+int(fy)
    month={1:6,2:9,3:12,4:3}[int(quarter)]
    return date(year if int(quarter)==4 else year-1,month,30 if month in (6,9) else 31).isoformat()


def skipper_candidates(source,pub):
    import pymupdf
    result=[]
    with pymupdf.open(stream=source['content'],filetype='pdf') as document:
        cover=' '.join(document[0].get_text().split())
        for i,page in enumerate(document):
            if i>=60:break
            flat=' '.join(page.get_text().split())
            heading=re.search(r'(Consolidated |Standalone )?Financial Performance\s*[\u2010-\u2015-]?\s*(12\s*M|Q[1-4]|H1|9\s*M)\s*F[Yy][\W_]*(\d{2})',flat,re.I)
            if heading and re.search(r'Rs\s+in\s+M(?:n|illion)',flat,re.I):
                scope=(heading[1] or '').strip().lower() or 'unresolved'
                duration=heading[2].replace(' ','').upper();fy=heading[3]
                annual=duration=='12M';quarter=duration.startswith('Q')
                if not (annual or quarter):continue
                period=f'20{fy}-03-31' if annual else period_for(duration[1],fy)
                if period>=pub[:10]:continue
                prefix='annual_' if annual else 'quarterly_'
                definitions=[('revenue_cr',r'\bRevenues\s+'+NUMBER,'Reported revenue'),
                  ('operating_ebitda_ex_forex_jv_cr',r'Operating EBITDA\s*\(without\s*(?:Forex|forex)\s*&\s*JV\s*\)\s*'+NUMBER,'Operating EBITDA excluding forex and JV; not reported company EBITDA or contract margin'),
                  ('reported_ebitda_cr',r'\bReported EBITDA\s+'+NUMBER,'Reported EBITDA per presentation')]
                for metric,pattern,definition in definitions:
                    m=re.search(pattern,flat,re.I)
                    if m:result.append(fact(source,prefix+metric,float(m[1].replace(',',''))/10,'INR_crore',scope,period,pub,m[0],i+1,definition,'INR_million'))
                margin=re.search(r'% of Revenue\s*'+NUMBER+r'\s*%',flat,re.I)
                if margin:result.append(fact(source,prefix+'operating_ebitda_ex_forex_jv_margin_pct',float(margin[1]),'percent',scope,period,pub,margin[0],i+1,'Operating EBITDA excluding forex/JV divided by revenue'))
            # Debt is gross, and is standalone only when the page says so.
            debt=re.search(r'(Standalone )?Debt Details\s*(\d{2})\.(\d{2})\.(20\d{2})',flat,re.I)
            if debt:
                period=f'{debt[4]}-{debt[3]}-{debt[2]}'
                if period>=pub[:10]:continue
                basis='standalone' if debt[1] else 'unresolved'
                for metric,pattern in [('gross_debt_cr',r'Gross Debt Level\s+'+NUMBER),('gross_debt_including_acceptances_cr',r'Gross Debt\s*\+\s*Acceptances\s+'+NUMBER)]:
                    m=re.search(pattern,flat,re.I)
                    if m:result.append(fact(source,metric,float(m[1].replace(',',''))/10,'INR_crore',basis,period,pub,m[0],i+1,'Gross borrowings, not net debt; page-specific acceptances definition','INR_million'))
            cash=re.search(r'Cash Flow\s*&\s*Utilization\s*12\s*M\s*FY[\W_]*(\d{2})',flat,re.I)
            if cash:
                period=f'20{cash[1]}-03-31'
                if period>=pub[:10]:continue
                for metric,label in [('management_cash_flow_from_operations_cr','Cash Flow from Operations'),('management_working_capital_changes_cr','Working Capital Changes')]:
                    m=re.search(label+r'\s*Rs\s*'+NUMBER+r'\s*million',flat,re.I)
                    if m:result.append(fact(source,metric,float(m[1].replace(',',''))/10,'INR_crore','unresolved',period,pub,m[0],i+1,'Management cash-flow utilization graphic; scope/sign and statutory operating-cash-flow reconciliation unresolved','INR_million'))
    return result


def quarterly_release_candidates(source,body,pub):
    company=source['metadata']['company'];flat=' '.join(body.split());result=[]
    if company not in ('BAJEL','TRANSRAILL'):return result
    scope='standalone' if company=='BAJEL' else 'consolidated'
    section=re.search(r'(?:'+scope+r' Financial Performance|Financial Performance\s*\('+scope+r'[^)]*\))(.+)',flat,re.I)
    if not section:return result
    table=section[1];head=table[:500]
    columns=re.findall(r'\b(Q[1-4]|FY)\s*(?:FY)?[\W_]*(\d{2})',head,re.I)
    quarter=next(((q,fy) for q,fy in columns if q.upper().startswith('Q')),None)
    if not quarter:return result
    q,fy=quarter;period=period_for(q[1],fy)
    if period>=pub[:10]:return result
    # FY-first tables put current quarter after current FY, prior FY and YoY.
    fy_first=bool(re.search(r'\bFY\s*[\W_]*\d{2}',head[:head.upper().find('Q') if 'Q' in head.upper() else 0],re.I))
    column=3 if fy_first else 0
    for metric,label in [('quarterly_revenue_cr','Revenue from Operations'),('quarterly_ebitda_cr','EBITDA'),('quarterly_pat_cr',r'(?<!Operating )Profit After Tax'),('quarterly_operating_pat_ex_exceptional_cr','Operating Profit After Tax')]:
        m=re.search(r'\b'+label+r'\*?\s*(?:\(Includes other income\))?\s+((?:-?[\d,]+(?:\.\d+)?%?\s+){1,8})',table,re.I)
        if not m:continue
        values=re.findall(r'-?[\d,]+(?:\.\d+)?%?',m[1])
        if len(values)<=column or '%' in values[column]:continue
        value=float(values[column].replace(',',''))
        result.append(fact(source,metric,value,'INR_crore',scope,period,pub,m[0],None,'Quarterly release table; EBITDA definition includes other income where stated'))
    return result


def kec_quarterly_candidates(source,body,pub):
    flat=' '.join(body.split());section=re.search(r'Consolidated Financial Performance',flat,re.I)
    if not section:return []
    nearby=flat[max(0,section.start()-400):section.end()+200]
    quarter=re.search(r'\bQ([1-4])\s*FY[\W_]*(\d{2})',nearby,re.I)
    if not quarter:return []
    period=period_for(quarter[1],quarter[2])
    if period>=pub[:10]:return []
    data=flat[section.end():section.end()+2400];result=[]
    for metric,label in [('quarterly_revenue_cr','Revenue'),('quarterly_ebitda_cr','EBITDA'),('quarterly_pat_cr','PAT')]:
        match=re.search(r'\b'+label+r'\*?\s*:\s*Rs\.?\s*'+NUMBER+r'\s*crore',data,re.I)
        if match:result.append(fact(source,metric,float(match[1].replace(',','')),'INR_crore','consolidated',period,pub,match[0],None,'First consolidated current-quarter column; comparatives and standalone values excluded'))
    margin=re.search(r'EBITDA Margin(?:\s*\([^)]*\))?\*?\s*:\s*'+NUMBER+r'\s*%',data,re.I)
    if margin:result.append(fact(source,'quarterly_ebitda_margin_pct',float(margin[1]),'percent','consolidated',period,pub,margin[0],None,'Consolidated current-quarter EBITDA margin, not contract margin'))
    return result


def trailing_revenue(facts,event):
    candidates=[f for f in facts if f['company']==event['company'] and f['metric']=='quarterly_revenue_cr' and f['basis']=='consolidated' and f['public_at']<event['public_lower'] and f['period_end']<event['public_lower'][:10]]
    latest={}
    for f in sorted(candidates,key=lambda f:(f['period_end'],f['public_at'],f['id'])):latest[f['period_end']]=f
    selected=[latest[k] for k in sorted(latest)[-4:]]
    if len(selected)!=4 or any(not 70<=(date.fromisoformat(b['period_end'])-date.fromisoformat(a['period_end'])).days<=100 for a,b in zip(selected,selected[1:])):
        return {'value_cr':None,'status':'four_consecutive_original_quarters_missing','source_fact_ids':[]}
    if (date.fromisoformat(event['public_lower'][:10])-date.fromisoformat(selected[-1]['period_end'])).days>200:
        return {'value_cr':None,'status':'four_quarter_history_stale','as_of_period_end':selected[-1]['period_end'],'source_fact_ids':[f['id'] for f in selected]}
    return {'value_cr':sum(f['value'] for f in selected),'status':'provisional_sum_of_four_consecutive_quarters','source_fact_ids':[f['id'] for f in selected],'source_facts':selected,'as_of_period_end':selected[-1]['period_end'],'is_annual_reported_revenue':False}


def quarterly_developments(event,facts):
    """Fixed next-four calendar-quarter endpoints, with explicit missing reports."""
    if not event.get('public_lower'):return []
    day=date.fromisoformat(event['public_lower'][:10]);ends=[]
    for year in range(day.year,day.year+2):
        for month,last in [(3,31),(6,30),(9,30),(12,31)]:
            end=date(year,month,last)
            if end>day:ends.append(end)
    rows=[]
    for horizon,end in enumerate(sorted(ends)[:4],1):
        reported=[f for f in facts if f['company']==event['company'] and f['metric'].startswith('quarterly_') and f['period_end']==end.isoformat() and f['public_at']>event['public_at']]
        first={}
        for f in sorted(reported,key=lambda f:(f['public_at'],f['id'])):first.setdefault((f['metric'],f['basis']),f)
        measures=[]
        for (metric,basis),current in first.items():
            previous=[f for f in facts if f['company']==event['company'] and f['metric']==metric and f['basis']==basis and f['public_at']<current['public_at'] and 350<=(end-date.fromisoformat(f['period_end'])).days<=380]
            prior=min(previous,key=lambda f:(f['public_at'],f['id'])) if previous else None
            measures.append({'metric':metric,'basis':basis,'reported_fact':current,'prior_year_same_quarter_fact':prior,
                             'absolute_change':current['value']-prior['value'] if prior else None,
                             'change_percentage_points':current['value']-prior['value'] if prior and current['unit']=='percent' else None,
                             'yoy_change_pct':(current['value']/prior['value']-1)*100 if prior and prior['value']>0 and current['unit']!='percent' else None,
                             'reason_if_growth_unknown':'original_prior_year_same_quarter_extraction_missing' if not prior else 'nonpositive_baseline_percent_growth_undefined' if prior['value']<=0 else None})
        rows.append({'quarter_horizon':horizon,'period_end':end.isoformat(),'status':'provisional_report_available' if measures else 'report_extraction_missing',
                     'measures':measures,'contract_attribution':False,'market_training_label':False})
    return rows


def standalone_context(event,facts):
    cutoff=event.get('public_lower')
    selected={}
    if cutoff:
        for f in sorted(facts,key=lambda f:(f['period_end'],f['public_at'],f['id'])):
            if f['company']==event['company'] and f['basis']=='standalone' and f['public_at']<cutoff and f['period_end']<cutoff[:10]:selected[f['metric']]=f
    return {'facts':selected,'used_in_consolidated_model':False,
      'interpretation':'Separate standalone descriptive evidence. Never substituted for consolidated inputs; debt, tax and contract economics still require review.'}
