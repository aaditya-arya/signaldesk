"""Isolated small-sample experiments. Never changes verified eligibility or alerts."""
import json
import math
import re
import statistics
from collections import Counter
from datetime import datetime
from urllib.parse import urlparse

from . import research_store as store
from .research_memory import comparables

CORE = ('annual_revenue_cr', 'net_debt_including_acceptances_cr',
        'order_book_excluding_L1_cr', 'annual_ebitda_margin_pct')
TIERS = {'A': 'Independently verified', 'B': 'Automatically corroborated',
         'C': 'Provisional', 'D': 'Unreliable or unresolved for learning'}


def official(url):
    return urlparse(url).hostname in ('www.nseindia.com', 'www.nseindia.in',
        'nsearchives.nseindia.com', 'nsearchives.nseindia.in')


def publication_audit(root, sources):
    """Verify ledger pointers against original metadata and retained attachment bytes."""
    path = root / 'runtime/historical/epc-corroboration.json'
    ledger = json.loads(path.read_text()) if path.exists() else {}
    hashes = {s['sha256']: s for s in sources.values()}
    corroborated = {}; comparisons = []; metadata_cache = {}; text_cache = {}
    for batch in ledger.get('financial_sources', []):
        original = hashes.get(batch['issuer_source_sha256'])
        if not original or store.fingerprint(original['content']) != original['sha256']:
            continue
        matches = []
        for candidate in batch.get('candidate_records', []):
            if not candidate.get('attachment') or not candidate.get('metadata_source_sha256'): continue
            attachment = candidate['attachment']; source = sources.get(attachment['id'])
            metadata = hashes.get(candidate['metadata_source_sha256'])
            if not source or not metadata or not official(source['url']) or not official(metadata['url']):
                continue
            if store.fingerprint(source['content']) != attachment['sha256'] or store.fingerprint(metadata['content']) != metadata['sha256']:
                continue
            if metadata['sha256'] not in metadata_cache:
                payload = json.loads(metadata['content'])
                metadata_cache[metadata['sha256']] = {str(r.get('seq_id')): r for r in payload if isinstance(r, dict)}
            record = metadata_cache[metadata['sha256']].get(str(candidate['exchange_record_id']))
            if not record or record.get('symbol') != batch['company'] or record.get('attchmntFile') != attachment['url']:
                continue
            stamp = datetime.strptime(record['exchdisstime'], '%d-%b-%Y %H:%M:%S').isoformat() + '+05:30'
            if stamp != candidate['exchange_published_at']:
                continue
            item = {'exchange_published_at': stamp, 'exchange_record_id': record['seq_id'],
                    'attachment_url': source['url'], 'attachment_sha256': source['sha256'],
                    'metadata_source_sha256': metadata['sha256'], 'metadata_source_url': metadata['url'],
                    'exact_quoted_fact_ids': candidate.get('exact_quoted_fact_ids', [])}
            matches.append(item)
            # An exact retained quotation establishes automatic corroboration,
            # never independent interpretation. The source binding must also match.
            for f in batch['facts']:
                if f['id'] in item['exact_quoted_fact_ids']:
                    from .fundamental import document_text
                    if source['sha256'] not in text_cache:
                        text_cache[source['sha256']]=re.sub(r'[^a-z0-9]','',document_text(source['content'],source['content_type'])[0].lower())
                    quote=re.sub(r'[^a-z0-9]','',f['evidence'].lower())
                    if len(quote)>=10 and quote in text_cache[source['sha256']]:
                        corroborated[f['id']] = {**item, 'issuer_source_sha256': original['sha256'],
                            'claim_value':f['value'],'claim_metric':f['metric']}
        if matches:
            comparisons.append({'company': batch['company'], 'issuer_source_sha256': original['sha256'],
                'issuer_url': original['url'], 'stored_day': batch['public_day'], 'exchange_records': matches})
    target = next((c for c in comparisons if c['company'] == 'KEC' and c['stored_day'] == '2024-11-04'), None)
    date_issue = {'status': 'not_established'}
    if target:
        press = next((c for c in target['exchange_records'] if c['exchange_record_id'] == '106044209'), None)
        from .research import text
        issuer_body=text(hashes[target['issuer_source_sha256']]['content'],hashes[target['issuer_source_sha256']]['content_type'])[0]
        if press and re.search(r'Mumbai,\s*November\s+0?4,\s*2024',issuer_body,re.I):
            date_issue = {**target, 'status': 'resolved_source_date_supported',
                'url_date_hint': '2024-11-05', 'issuer_dateline': '2024-11-04',
                'exchange_press_release': press, 'stored_public_at': '2024-11-04T23:59:59.999999+05:30',
                'interpretation': 'Original exchange record and release dateline support 4 November. URL slug is not publication evidence. Stored end-of-day is later than dissemination and is a conservative bound, not exact posting time. No timezone conversion correction is warranted.',
                'independently_verified': False}
    return corroborated, comparisons, date_issue


def assign_tiers(rows, root, sources):
    proof, comparisons, issue = publication_audit(root, sources)
    claim_states = {}; excluded = Counter()
    for row in rows:
        conflicts = []
        # An absent/range amount is missing information, not contradictory evidence.
        # Such disclosures remain C for qualitative use, with no invented exact value.
        conflicting_flags={'issuer_identity_not_found','document_publication_date_missing',
            'index_document_date_disagreement','order_amount_not_grounded',
            'repeat_or_incremental_scope_requires_review','official_price_mismatch','ocr_required',
            'publication_unknown','possible_duplicate','not_a_confirmed_contract_event'}
        conflicts.extend(f for f in row['flags'] if f in conflicting_flags)
        if not row['event'].get('public_lower'):conflicts.append('publication_unknown')
        if row['event'].get('order_value_cr') is not None and row['event']['order_value_cr'] <= 0:
            conflicts.append('nonpositive_amount')
        fact_states = {}
        for name, fact in row['facts'].items():
            p = proof.get(fact['id']); source = sources.get(fact['source_id'])
            integrity = bool(source and store.fingerprint(source['content']) == fact['source_sha256'])
            valid = integrity and fact.get('basis') in ('consolidated', 'standalone') and math.isfinite(fact['value'])
            if p and p['claim_value'] != fact['value']:valid=False;conflicts.append('corroborated_value_conflict:'+name)
            if name == 'annual_revenue_cr': valid = valid and fact['value'] > 0
            if not valid:conflicts.append('invalid_financial_evidence:'+name)
            bound = max(fact['public_at'], p['exchange_published_at'][:10] + 'T23:59:59.999999+05:30') if p else fact['public_at']
            timely = bool(row['event']['public_lower'] and bound < row['event']['public_lower'])
            if not timely: conflicts.append('financial_availability_not_before_event:' + name)
            reviewed = fact['id'] in row.get('independently_reviewed_fact_ids', [])
            tier = 'D' if not valid or not timely else 'A' if reviewed else 'B' if p and p['issuer_source_sha256'] == fact['source_sha256'] else 'C'
            fact_states[name] = {'tier': tier, 'fact_id': fact['id'], 'effective_available_upper': bound,
                'stored_public_at': fact['public_at'], 'official_evidence': p,
                'independent_review': reviewed, 'automatic_checks_are_independent_review': False}
            # Count each selected version once; a conflict is retained conservatively.
            old = claim_states.get(fact['id'])
            if old is None or tier == 'D': claim_states[fact['id']] = tier
        core_known = all(name in fact_states for name in CORE)
        core_proven = core_known and all(fact_states[n]['tier'] in ('A', 'B') for n in CORE)
        action = row.get('source_corroboration', {}).get('corporate_action_window', {})
        if action.get('observed_actions'):conflicts.append('unadjusted_corporate_action_in_holding_window')
        action_clean=action.get('no_action_in_reported_window',False)
        event_proven = bool(row.get('source_corroboration', {}).get('exchange_identity_corroborated'))
        prices = row.get('primary_price_corroboration', {}).get('all_four_legs_match', False)
        calendar = row.get('calendar_corroboration', {}).get('status') == 'matches_base_calendar'
        fresh = not any(f.startswith('stale_') for f in row['flags'])
        # Action exception checks remain visible; no adjusted-price claim is made.
        tier = 'D' if conflicts else 'A' if row['research_verified'] else 'B' if core_proven and event_proven and prices and calendar and fresh and action_clean else 'C'
        reasons = conflicts or ([n for n, ok in [('financial_core_complete', core_known), ('financial_core_corroborated', core_proven),
            ('exchange_event_identity', event_proven), ('four_official_price_legs', prices), ('base_calendar', calendar), ('non_stale_context', fresh), ('no_reported_action_in_window',action_clean)] if not ok])
        complete = core_known and fresh and not row['features']['missing'] and bool(row['outcomes'].get('1D')) and 'outside_requested_window' not in row['flags']
        row['experimental_evidence'] = {'tier': tier, 'meaning': TIERS[tier], 'reasons': reasons,
            'financial_facts': fact_states, 'complete_experimental_inputs': complete,
            'experimental_model_eligible': tier != 'D' and complete,
            'verified_training_eligibility_unchanged': row['eligible_for_training'],
            'corporate_actions': action, 'adjusted_prices_independently_verified': False}
        excluded.update(reasons)
    retention=[]
    for company in sorted({r['event']['company'] for r in rows}):
        group=[r for r in rows if r['event']['company']==company]
        retention.append({'company':company,'parsed_document_records':len(group),
            'existing_provisional_events':sum(r['eligibility']!='raw' for r in group),
            'tier_counts':dict(Counter(r['experimental_evidence']['tier'] for r in group)),
            'missing_or_range_amount_records':sum(r['event'].get('order_value_cr') is None for r in group),
            'flag_counts':dict(Counter(f for r in group for f in r['flags'])),
            'complete_experimental_records':sum(r['experimental_evidence']['experimental_model_eligible'] for r in group)})
    return {'policy': 'evidence-tiers-v1', 'definitions': TIERS,
        'event_counts': dict(Counter(r['experimental_evidence']['tier'] for r in rows)),
        'selected_fact_version_counts': dict(Counter(claim_states.values())),
        'complete_experimental_counts': dict(Counter(r['experimental_evidence']['tier'] for r in rows if r['experimental_evidence']['experimental_model_eligible'])),
        'restriction_counts': dict(excluded), 'date_discrepancy_audit': issue,
        'classification_retention_audit':retention,
        'publication_comparisons': comparisons,
        'limitations': ['B is automated corroboration, not independent verification or operational permission.',
          'B prices remain unadjusted and base calendars can miss special sessions. Action completeness remains unresolved.',
          'C records enter explicitly labeled exploratory experiments and sensitivity analyses only.',
          'D excludes learning while retaining source documents and any separately usable financial facts.']}


def split(rows, protocol, held_company=None):
    ordered = sorted(rows, key=lambda r: (r['event']['public_lower'], r['id']))
    days = sorted({r['event']['public_lower'][:10] for r in ordered})
    if len(days) < 2: return [], [], [], None
    cutoff = days[min(len(days)-1, max(1, int(len(days)*protocol['chronological_train_day_fraction'])))]
    train = []; test = []; purged = []
    for r in ordered:
        if r['event']['public_lower'][:10] < cutoff:
            if r['outcomes']['1D']['outcome_public_after'][:10] >= cutoff: purged.append(r)
            elif not held_company or r['event']['company'] != held_company: train.append(r)
        elif not held_company or r['event']['company'] == held_company: test.append(r)
    return train, test, purged, cutoff


def value(row, name):
    if name == 'log_order_revenue':
        x = row['features'].get('materiality_pct'); return math.log1p(x/100) if x is not None and x >= 0 else None
    if name == 'relative_volume': return row.get('volume_context', {}).get('last_session_vs_prior20_median')
    if name == 'debt_change': return row['features'].get('optional_model_inputs', {}).get('debt_change_to_annual_revenue')
    return row['features'].get(name)


def correlation(pairs):
    if len(pairs) < 4: return None
    xs, ys = zip(*pairs)
    if len(set(xs)) < 2 or len(set(ys)) < 2: return None
    mx, my = statistics.mean(xs), statistics.mean(ys)
    return sum((x-mx)*(y-my) for x,y in pairs)/math.sqrt(sum((x-mx)**2 for x in xs)*sum((y-my)**2 for y in ys))


def ranks(values):
    return [1 + sum(x < v for x in values) + (sum(x == v for x in values)-1)/2 for v in values]


def describe(rows, protocol):
    result = {}
    for name, threshold in [('materiality_pct', protocol['order_revenue_group_threshold_pct']),
                            ('relative_volume', protocol['relative_volume_group_threshold']), ('debt_change', 0)]:
        usable = [(r, value(r,name)) for r in rows if value(r,name) is not None and r['outcomes'].get('1D')]
        pairs = [(x,r['outcomes']['1D']['excess_return_pct']) for r,x in usable]
        xs,ys = zip(*pairs) if pairs else ([],[])
        groups = {}
        for label, predicate in [('above_threshold',lambda v:v>threshold if name=='debt_change' else v>=threshold),
                                 ('other',lambda v:v<=threshold if name=='debt_change' else v<threshold)]:
            selected = [r for r,x in usable if predicate(x)]; returns = [r['outcomes']['1D']['excess_return_pct'] for r in selected]
            groups[label] = {'n':len(selected),'mean_excess_return_pp':statistics.mean(returns) if returns else None,
                'median_excess_return_pp':statistics.median(returns) if returns else None,
                'positive_fraction':sum(x>0 for x in returns)/len(returns) if returns else None,
                'ids':[r['id'] for r in selected]}
        result[name] = {'n':len(pairs), 'missing':len(rows)-len(pairs), 'pearson':correlation(pairs),
            'spearman':correlation(list(zip(ranks(xs),ranks(ys)))) if pairs else None,
            'threshold':threshold,'groups':groups,
            'within_company_pearson':{c:correlation([(x,r['outcomes']['1D']['excess_return_pct']) for r,x in usable if r['event']['company']==c]) for c in sorted({r['event']['company'] for r,x in usable})},
            'confidence_interval':None,'inference':'Descriptive only; repeated issuers/events and tiny issuer count invalidate naive independent-event confidence intervals.'}
    result['companies'] = [{ 'company':c,'n':len(g),'positive_fraction':sum(r['outcomes']['1D']['label'] for r in g)/len(g),
        'mean_excess_return_pp':statistics.mean(r['outcomes']['1D']['excess_return_pct'] for r in g)}
        for c in sorted({r['event']['company'] for r in rows})
        for g in [[r for r in rows if r['event']['company']==c]]]
    return result


def memory_score(pool, row):
    # No precomputed full-dataset neighbors: frozen train pool, past outcomes only.
    neighbors = comparables(pool, row, limit=5, cross_company=True)
    rate = (sum(r['outcomes']['1D']['label'] for r in pool)+1)/(len(pool)+2)
    weight = sum(m['evidence_weight'] for m in neighbors)
    p = (sum(m['evidence_weight']*m['outcome']['label'] for m in neighbors)+2*rate)/(weight+2)
    return p, neighbors


def assess(predictions, protocol):
    if not predictions: return None
    n=len(predictions); bins=[]
    for lo,hi in [(0,.5),(.5,1.00000001)]:
        g=[r for r in predictions if lo<=r['p']<hi]
        if g: bins.append({'n':len(g),'mean_probability':statistics.mean(r['p'] for r in g),'observed_rate':statistics.mean(r['label'] for r in g)})
    selected=[r for r in predictions if r['p']>=protocol['probability_threshold']]
    positive=sum(r['label'] for r in predictions)
    tp=sum(r['label']==1 for r in selected)
    return {'n':n,'positive_labels':positive,'negative_labels':n-positive,
        'accuracy':sum((r['p']>=.5)==bool(r['label']) for r in predictions)/n,
        'precision':tp/len(selected) if selected else None,'recall':tp/positive if positive else None,
        'brier':statistics.mean((r['p']-r['label'])**2 for r in predictions),
        'exploratory_uncalibrated_ece_two_bins':sum(b['n']*abs(b['mean_probability']-b['observed_rate']) for b in bins)/n,
        'reliability_bins':bins,'alert_coverage_for_hypothetical_threshold':len(selected)/n,
        'hypothetical_long_trades':len(selected),
        'mean_selected_excess_return_pp':statistics.mean(r['excess_return_pp'] for r in selected) if selected else None,
        'mean_selected_stock_return_after_cost_pct':{str(cost):statistics.mean(r['stock_return_pct']-cost/100 for r in selected) if selected else None for cost in protocol['round_trip_cost_bps']},
        'portfolio_drawdown':None,'cost_limitation':'Mean overlapping event-level long returns, not a realizable portfolio, hedged excess profit or executable strategy. No spread/impact model; no alerts sent.',
        'uncertainty':'Tiny, concentrated, provisionally labeled test set; no independently validated accuracy or probability calibration.'}


def evaluate_fold(rows, protocol, held_company=None):
    train,test,purged,cutoff=split(rows,protocol,held_company)
    result={'held_company':held_company,'train_ids':[r['id'] for r in train],'test_ids':[r['id'] for r in test],
        'purged_ids':[r['id'] for r in purged],'test_start_day':cutoff,
        'train_companies':sorted({r['event']['company'] for r in train}),
        'test_companies':sorted({r['event']['company'] for r in test}),'models':{}}
    reasons=[]
    if len(train)<protocol['minimum_training_rows']:reasons.append('fewer_than_8_training_rows')
    if len(test)<protocol['minimum_test_rows']:reasons.append('fewer_than_4_test_rows')
    if len({r['outcomes']['1D']['label'] for r in train})<2:reasons.append('training_has_only_one_class')
    if reasons:return {**result,'status':'insufficient_experimental_sample','reasons':reasons}
    import numpy as np
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression
    specs={'logistic_order_size':['log_order_revenue'],
        'logistic_financial_health':['log_order_revenue','net_debt_to_annual_revenue','annual_ebitda_margin_pct'],
        'logistic_volume_debt_change':['log_order_revenue','relative_volume','debt_change'],
        'logistic_size_plus_memory':['log_order_revenue','historical_memory']}
    rate=(sum(r['outcomes']['1D']['label'] for r in train)+1)/(len(train)+2)
    train_memory={}
    for row in train:
        available=[r for r in train if r['id']!=row['id'] and r['outcomes']['1D']['outcome_public_after']<row['event']['public_lower']]
        train_memory[row['id']]=memory_score(available,row)[0]
    test_memory={r['id']:memory_score(train,r) for r in test}
    memory_audit=[]
    for row in test:
        memory_audit.append({'id':row['id'],'matches':[{'id':m['id'],'company':m['company'],'outcome_public_after':m['outcome']['outcome_public_after'],'source_url':m['source_url']} for m in test_memory[row['id']][1]]})
    def vector(row,names,training):
        return [(train_memory[row['id']] if training else test_memory[row['id']][0]) if n=='historical_memory' else value(row,n) if value(row,n) is not None else np.nan for n in names]
    methods=['constant_rate','historical_similarity','company_rate',*specs]
    for name in methods:
        if name=='constant_rate': probabilities=[rate]*len(test); fitted=None
        elif name=='historical_similarity': probabilities=[test_memory[r['id']][0] for r in test];fitted=None
        elif name=='company_rate':
            probabilities=[];fitted=None
            for row in test:
                peers=[r for r in train if r['event']['company']==row['event']['company']]
                probabilities.append((sum(r['outcomes']['1D']['label'] for r in peers)+2*rate)/(len(peers)+2))
        else:
            names=specs[name]
            model=make_pipeline(SimpleImputer(strategy='median',add_indicator=True,keep_empty_features=True),StandardScaler(),
                LogisticRegression(C=protocol['logistic_C'],max_iter=protocol['logistic_max_iter'],random_state=protocol['seed'],solver='lbfgs'))
            model.fit([vector(r,names,True) for r in train],[r['outcomes']['1D']['label'] for r in train])
            probabilities=model.predict_proba([vector(r,names,False) for r in test])[:,1].tolist()
            imputer,scaler,reg=model.steps[0][1],model.steps[1][1],model.steps[2][1]
            fitted={'feature_names':names,'imputation_statistics':[float(v) for v in imputer.statistics_],
                'missing_indicator_columns':imputer.indicator_.features_.tolist(), 'scaler_means':scaler.mean_.tolist(),
                'scaler_scales':scaler.scale_.tolist(),'standardized_coefficients':reg.coef_[0].tolist(),'intercept':float(reg.intercept_[0]),
                'interpretation':'Penalized associations, not causal effects; all preprocessing fitted only on training rows.'}
        predictions=[{'id':r['id'],'company':r['event']['company'],'tier':r['experimental_evidence']['tier'],
            'p':float(p),'label':r['outcomes']['1D']['label'],'excess_return_pp':r['outcomes']['1D']['excess_return_pct'],
            'stock_return_pct':r['outcomes']['1D']['stock_return_pct']} for r,p in zip(test,probabilities)]
        result['models'][name]={'status':'experimental_only','metrics':assess(predictions,protocol),'predictions':predictions,'fit':fitted}
    result.update(status='experimental_only',memory_audit=memory_audit,
        memory_coverage=sum(bool(x['matches']) for x in memory_audit)/len(test),calibration_model_fitted=False)
    return result


def run_experiments(report, rows, root):
    protocol=json.loads((root/'research/experimental-protocol.json').read_text())
    eligible=[r for r in rows if r['experimental_evidence']['experimental_model_eligible']]
    sensitivity=[r for r in eligible if r['experimental_evidence']['tier'] in protocol['sensitivity_evidence_tiers']]
    pairwise=[r for r in rows if r['experimental_evidence']['tier']!='D' and r['outcomes'].get('1D')]
    results={'status':'experimental_only','protocol':protocol,'protocol_sha256':store.fingerprint(protocol),
        'implementation_sha256':store.fingerprint(__import__('pathlib').Path(__file__).read_bytes()),
        'cohort':{'n':len(eligible),'tier_counts':dict(Counter(r['experimental_evidence']['tier'] for r in eligible)),
            'company_counts':dict(Counter(r['event']['company'] for r in eligible)), 'ids':[r['id'] for r in eligible]},
        'descriptive_complete_cohort':describe(eligible,protocol),
        'descriptive_pairwise_available_sensitivity':{'n':len(pairwise),'results':describe(pairwise,protocol),
            'caveat':'Pairwise fields can be missing or stale; each question has a different denominator. Never a model-training cohort.'},
        'chronological':evaluate_fold(eligible,protocol),
        'company_holdouts':[evaluate_fold(eligible,protocol,c) for c in sorted({r['event']['company'] for r in eligible})],
        'corroborated_only_sensitivity':{'n':len(sensitivity),'result':evaluate_fold(sensitivity,protocol)},
        'independently_verified_validation_rows':report.get('counts',{}).get('completed_verified_training_labels',0),
        'validated_track_unchanged':True,'external_predictions':False,'real_trading':False,
        'limitations':['The 120-label threshold is a validated-track engineering safeguard, not a scientific minimum for fitting.',
          'Only two issuers have complete financial coverage; event-level observations are dependent and selection is not representative.',
          'No independently verified test labels exist. These are real fits and held-out exploratory measurements, not validated performance.',
          'Specifications and descriptive questions were chosen after observing earlier descriptive evidence; no external preregistration or untouched scientific confirmation set.',
          'No fitted calibration, boosted trees, hyperparameter search or automatic best-model selection.',
          'Missing data are explicit; median imputation and scaling are fitted only on training rows.',
          'All prices remain provisionally unadjusted; corporate-action completeness, original publication revisions and canonical contract lifecycle can still bias results.',
          'No causal inference, event independence assumption, reliable confidence interval, portfolio drawdown or live tradability claim.']}
    results['experiment_id']=store.fingerprint(results)
    return results
