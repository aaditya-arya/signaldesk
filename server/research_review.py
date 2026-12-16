"""Mechanical checks and shared evidence tasks. Never independent attestation."""
from datetime import datetime
from . import research_store as store


def attach_corroboration(rows,root,sources,price_checks):
    import json,re
    from datetime import timedelta
    path=root/'runtime/historical/epc-corroboration.json'
    ledger=json.loads(path.read_text()) if path.exists() else {'events':[]}
    checks={e['event_id']:e for e in ledger['events']}
    calendars={}
    for source in sources.values():
        if source['kind']!='exchange_calendar':continue
        import pymupdf
        with pymupdf.open(stream=source['content'],filetype='pdf') as document:
            flat=' '.join(' '.join(p.get_text().split()) for p in document)
        year=source['metadata'].get('company')
        holidays=set()
        for match in re.finditer(r'([A-Za-z]+\s+\d{1,2},?\s+20\d{2})\s+(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)',flat):
            try:holidays.add(datetime.strptime(match[1].replace(',',''),'%B %d %Y').date().isoformat())
            except ValueError:pass
        if holidays:calendars[str(year)]={'holidays':holidays,'source_sha256':source['sha256'],'source_url':source['url']}
    for row in rows:
        e=row['event'];entry=checks.get(row['id'])
        expected=store.fingerprint({k:e[k] for k in ('source_sha256','company','pdf_date','order_value_cr')})
        valid=bool(entry and entry.get('source_event_binding')==expected)
        row['source_corroboration']=entry if valid else {'exchange_identity_corroborated':False,'status':'not_checked_or_source_binding_changed'}
        outcome=row['outcomes'].get('1D')
        prices=[c for c in price_checks['checks'] if c['event_id']==row['id']]
        expected_legs={(instrument,day,field) for instrument in (e.get('symbol','').removesuffix('-EQ'),'Nifty 50') for day,field in ((outcome['entry_day'],'open'),(outcome['exit_day'],'close'))} if outcome else set()
        actual_legs={(c['instrument'],c['day'],c['field']) for c in prices}
        row['primary_price_corroboration']={'expected_fields':4,'matched_fields':sum(c['matches'] for c in prices),
            'all_four_legs_match':len(prices)==4 and actual_legs==expected_legs and all(c['matches'] for c in prices),'checks':prices,
            'independent_research_review':False,'corporate_action_adjusted':False}
        result={'status':'calendar_not_available','expected_sessions':[],'source_sha256':[],'scope':'Base annual exchange circular; ad-hoc closures and special sessions require independent exception review'}
        if outcome and e.get('public_at'):
            current=datetime.fromisoformat(e['public_at']).date();expected_days=[];refs=set()
            for _ in range(40):
                current+=timedelta(days=1)
                year=str(current.year)
                if year not in calendars:break
                refs.add(calendars[year]['source_sha256'])
                if current.weekday()<5 and current.isoformat() not in calendars[year]['holidays']:expected_days.append(current.isoformat())
                if len(expected_days)==2:break
            if len(expected_days)==2:
                result.update(status='matches_base_calendar' if expected_days==[outcome['entry_day'],outcome['exit_day']] else 'calendar_exception_or_alignment_requires_review',expected_sessions=expected_days,source_sha256=sorted(refs))
        row['calendar_corroboration']=result
    quotes={fid for batch in ledger.get('financial_sources',[]) for candidate in batch.get('candidate_records',[]) for fid in candidate.get('exact_quoted_fact_ids',[])}
    quotes &= {f['id'] for r in rows for f in r['facts'].values()}
    return {'exchange_documents_exactly_corroborated':sum(r['source_corroboration'].get('exchange_identity_corroborated',False) for r in rows),
        'primary_outcomes_with_four_official_price_legs':sum(r['primary_price_corroboration']['all_four_legs_match'] for r in rows),
        'primary_outcomes_matching_base_calendar':sum(r['calendar_corroboration']['status']=='matches_base_calendar' for r in rows),
        'calendar_years':sorted(calendars),'ledger_sha256':store.fingerprint(ledger),
        'financial_fact_quotes_corroborated_in_exchange_copies':len(quotes),
        'financial_source_comparisons':ledger.get('financial_sources',[]),
        'status':'deterministic_source_corroboration_not_independent_financial_review'}


def separate_assessments(row,materiality_threshold=15):
    materiality=row['features'].get('materiality_pct')
    verified=row.get('fundamental_verified',False) or row.get('research_verified',False)
    source=row.get('source_corroboration',{})
    result={'source_reliability':{'status':'exchange_document_corroborated' if source.get('exchange_identity_corroborated') else 'independent_research_reviewed' if verified else 'unverified',
              'numeric_confidence':None},
        'fundamental_significance':{'order_to_annual_revenue_pct':materiality,'verified':verified,'earnings_impact':None},
        'historical_evidence_quality':row['memory_statistics'],
        'market_prediction_probability':row['market_reaction_prediction'],'combined_confidence':None}
    enabled=verified and materiality is not None and materiality>=materiality_threshold and row['event'].get('event_class')=='confirmed_order_candidate'
    alert={'status':'paper_information_only' if enabled else 'withheld_pending_verified_material_event',
       'type':'fundamental_research','paper_only':True,'external_delivery':False,'predictive_probability':None,
       'minimum_order_to_annual_revenue_pct':materiality_threshold,
       'message':f"Verified material corporate event: {row['event']['company']}; order/revenue {materiality:.2f}%. Fundamental research information; no validated directional probability." if enabled else None,
       'predictive_alert_enabled':False}
    return result,alert


def review_plan(rows, facts, sources):
    integrity={s['sha256']:store.fingerprint(s['content'])==s['sha256'] for s in sources.values()}
    tasks={}
    for fact in facts:
        key=(fact['company'],fact['period_end'],fact['basis'],fact['source_sha256'])
        task=tasks.setdefault(key,{'id':store.fingerprint(key),'company':key[0],'period_end':key[1], 'basis':key[2],
             'source_sha256':key[3],'source_url':fact['source_url'],'facts':[],'dependent_event_ids':set(),
             'independent_review_complete':False,'required_intervention':'Check cited statement once: values, units, scope, original release date and debt/backlog definitions. Reuse only for these exact fact versions.'})
        task['facts'].append({k:fact[k] for k in ('id','metric','value','unit','evidence')})
        task['dependent_event_ids'].update(r['id'] for r in rows if any(f['id']==fact['id'] for f in r['facts'].values()))
    for task in tasks.values():
        task['dependent_event_ids']=sorted(task['dependent_event_ids'])
        task['mechanical_checks']={'retained_source_hash_matches':integrity.get(task['source_sha256'],False),
          'explicit_units_and_basis':all(f['unit'] in ('INR_crore','percent') for f in task['facts']) and task['basis'] in ('consolidated','standalone')}
    waterfall=[];current=list(rows)
    stages=[('parsed_documents',lambda r:True),('economic_identity_date_and_amount',lambda r:r['eligibility']!='raw'),
       ('complete_aligned_outcome',lambda r:bool(r['outcomes'].get('1D'))),
       ('complete_point_in_time_features',lambda r:not r['features']['missing']),
       ('non_stale_context',lambda r:not any(f.startswith('stale_') for f in r['flags'])),
       ('liquidity',lambda r:bool(r['pre_context'].get('median_turnover_proxy_inr')) and 100000/r['pre_context']['median_turnover_proxy_inr']<=.01),
       ('independent_research_verification',lambda r:r['research_verified'])]
    for name,predicate in stages:
        before=len(current);current=[r for r in current if predicate(r)]
        waterfall.append({'stage':name,'remaining':len(current),'excluded_at_stage':before-len(current)})
    return {'automatic_checks_are_independent_verification':False,
      'deterministic_checks':{'retained_artifacts_checked':len(integrity),'source_integrity_failures':sum(not v for v in integrity.values()),
        'future_financial_fact_violations':sum(f['public_at']>=r['event']['public_lower'] for r in rows for f in r['facts'].values()),
        'date_disagreements':sum('index_document_date_disagreement' in r['flags'] for r in rows),
        'repeated_document_disclosures':sum('possible_duplicate' in r['flags'] for r in rows)},
      'financial_statement_batches':sorted(tasks.values(),key=lambda t:(-len(t['dependent_event_ids']),t['company'],t['period_end'],t['id'])),
      'verification_waterfall':waterfall,
      'external_checks_pending':['Exchange identity and original dissemination timestamp per announcement',
        'Corporate-action adjustment and official exchange calendars once per issuer/date range',
        'Unresolved contract lifecycle and financial definition exceptions'],
      'minimum_intervention':'An independent reviewer can complete shared financial-source checks once per batch; no self-review is accepted. Separate exchange/calendar/action evidence is still needed.'}


def business_developments(row, facts):
    """Subsequent reports are outcomes only, never decision-time features."""
    event=row['event']; cutoff=event.get('public_at')
    if not cutoff:return {'status':'event_date_unknown','observations':[]}
    later=[f for f in facts if f['company']==event['company'] and f['period_end']>cutoff[:10] and f['public_at']>cutoff]
    # Choose each metric's first following reported period, not the best result.
    chosen={}
    for f in sorted(later,key=lambda f:(f['period_end'],f['public_at'],f['id'])):
        chosen.setdefault((f['metric'],f['basis']),f)
    observations=[]
    for (metric,basis),fact in chosen.items():
        before=[f for f in facts if f['company']==event['company'] and f['metric']==metric and f['basis']==basis and f['public_at']<event['public_lower']]
        baseline=max(before,key=lambda f:(f['period_end'],f['public_at'],f['id'])) if before else None
        observations.append({'metric':metric,'basis':basis,'subsequent_fact':fact,'baseline_fact':baseline,
            'change':fact['value']-baseline['value'] if baseline else None,
            'percent_change':(fact['value']/baseline['value']-1)*100 if baseline and baseline['value']>0 else None,
            'days_to_period_end':(datetime.fromisoformat(fact['period_end'])-datetime.fromisoformat(cutoff[:10])).days,
            'verification':'provisional_extraction','contract_attribution':False})
    return {'status':'subsequent_company_reports_available' if observations else 'no_subsequent_compatible_extraction',
       'observations':observations,'is_market_training_label':False,
       'caveat':'Company-level subsequent reported developments, not contract conversion or causal impact. Period lengths can differ; annual facts are not quarterly growth. Quarterly standardized coverage remains incomplete.'}
