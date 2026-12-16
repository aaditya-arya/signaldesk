"""Auditable descriptive retrieval. Scores below are heuristics, never probabilities."""
import math
import re
from collections import Counter, defaultdict
from datetime import datetime

FINANCIAL_FIELDS = (
    ('materiality_pct', 'order/revenue', 2),
    ('backlog_to_annual_revenue', 'backlog/revenue', 1),
    ('net_debt_to_annual_revenue', 'net debt/revenue', 1),
    ('annual_ebitda_margin_pct', 'company EBITDA margin', 1),
)
POLICY = {
    'version': 'coverage-memory-v2', 'minimum_financial_dimensions': 4,
    'total_dimensions': 10, 'total_weight': 13, 'missing_distance': 1,
    'evidence_weights': {'financial_coverage': .45, 'source_reference': .20,
                         'fresh_context': .15, 'independent_research_review': .20},
    'diversity': 'Greedy score / (1 + previously selected events from company)',
    'decay_half_life_days': 730, 'sensitivity_half_lives_days': [None, 365, 730],
    'score_meaning': 'Fixed, unevaluated research heuristics; no calibrated confidence',
}


def evidence_quality(row):
    coverage = sum(row['features'].get(f) is not None for f, _, _ in FINANCIAL_FIELDS) / 4
    components = {'financial_coverage': coverage,
                  'source_reference': float(bool(row['event'].get('source_sha256') and row['event'].get('source_url'))),
                  'fresh_context': coverage * float(not any(f.startswith('stale_') for f in row.get('flags', []))),
                  'independent_research_review': float(row.get('research_verified', False))}
    return {'score': sum(POLICY['evidence_weights'][k] * v for k, v in components.items()),
            'components': components, 'is_probability': False,
            'caveat': 'Source reference means retained citation, not independent verification. Financial definitions may differ.'}


def comparables(rows, subject, limit=5, cross_company=True, include_incomplete=False, half_life_days=730):
    e = subject['event']; cutoff = e['public_lower']
    if not cutoff:
        return []
    candidates = []
    for row in rows:
        other = row['event']; outcome = row['outcomes'].get('1D')
        if row['id'] == subject['id'] or other['identity_key'] == e['identity_key']:
            continue
        if cross_company and other['company'] == e['company']:
            continue
        if row['eligibility'] not in ('provisional', 'research_verified'):
            continue
        if not outcome or outcome['outcome_public_after'] >= cutoff or not other['public_at'] or other['public_at'] >= cutoff:
            continue
        if other['kind'] != e['kind'] or other['contract_status'] != e['contract_status']:
            continue
        if other.get('event_class') != e.get('event_class'):
            continue
        family = lambda s: 'transmission' in s or s == 'power_epc'
        if e['segment'] != other['segment'] and not (family(e['segment']) and family(other['segment'])):
            continue
        terms = lambda value: Counter(re.findall(r'[a-z]{3,}', value.lower()))
        a, b = terms(e['economic_development']), terms(other['economic_development'])
        cosine = sum(a[t]*b[t] for t in a)/(math.sqrt(sum(v*v for v in a.values())*sum(v*v for v in b.values())) or 1)
        embedded, other_embedded = (r.get('semantic_assistance', {}).get('embedding') for r in (subject, row))
        method = 'semantic_word_overlap'
        if embedded is not None and other_embedded is not None:
            cosine = sum(x*y for x, y in zip(embedded, other_embedded)); method = 'pretrained_sentence_cosine'
        # All dimension distances are in [0,1]; deleting any field replaces its
        # contribution by the maximum, without changing the denominator.
        dimensions = [(method, 1-max(0, min(1, cosine)), 2, True),
                      ('business_segment', 0 if e['segment'] == other['segment'] else .35, 2, True)]
        explanation = ['Same event type and confirmation class', 'Same segment' if e['segment'] == other['segment'] else 'Transmission/power EPC family; segment mix differs']
        financial = 0
        for field, label, weight in (*FINANCIAL_FIELDS, ('rally_20d_pct', 'pre-event market context', 1)):
            x, y = subject['features'].get(field), row['features'].get(field)
            known = x is not None and y is not None
            dimensions.append((label, abs(x-y)/(1+abs(x)+abs(y)) if known else 1., weight, known))
            if known:
                financial += int(field != 'rally_20d_pct')
                explanation.append(f'{label}: subject {x:.3f}, comparator {y:.3f}')
        for key, label in [('market_pre20_return_pct', 'market conditions (prior 20 sessions)'), ('industry_pre20_return_pct', 'industry conditions (prior 20 sessions)')]:
            x, y = subject.get('pre_context', {}).get(key), row.get('pre_context', {}).get(key)
            known = x is not None and y is not None
            dimensions.append((label, abs(x-y)/(1+abs(x)+abs(y)) if known else 1., 1, known))
        x, y = e.get('duration_months'), other.get('duration_months')
        known = bool(x and y)
        dimensions.append(('execution duration and contract economics', abs(x-y)/max(x,y) if known else 1., 1, known))
        observed = [(label, d, w) for label, d, w, known in dimensions if known]
        distance = sum(d*w for _, d, w, _ in dimensions)/POLICY['total_weight']
        raw_distance = sum(d*w for _, d, w in observed)/sum(w for _, _, w in observed)
        quality = evidence_quality(row); subject_quality = evidence_quality(subject)
        fresh = not any(f.startswith('stale_') for r in (subject,row) for f in r.get('flags', []))
        eligible = financial == 4 and fresh
        age = (datetime.fromisoformat(cutoff)-datetime.fromisoformat(other['public_at'])).total_seconds()/86400
        decay = 2**(-age/half_life_days) if half_life_days else 1.
        weight = (1-distance)*min(quality['score'],subject_quality['score'])*decay
        candidates.append({'id':row['id'], 'company':other['company'], 'date':other['pdf_date'], 'title':other['title'],
            'source_url':other['source_url'], 'source_sha256':other['source_sha256'], 'distance':distance,
            'raw_distance':raw_distance, 'missing_penalty_contribution':sum(w for _,_,w,k in dimensions if not k)/13,
            'distance_is_probability':False, 'dimensions_used':len(observed), 'total_dimensions':10,
            'financial_dimensions_compared':financial, 'financial_coverage':financial/4,
            'financial_comparable_eligible':eligible, 'evidence_quality':quality,
            'evidence_weight':weight, 'time_decay_weight':decay, 'age_days':age,
            'explanation':explanation, 'missing_dimensions':[label for label,_,_,k in dimensions if not k],
            'exclusion_reasons':([] if financial==4 else ['requires_all_four_financial_dimensions'])+([] if fresh else ['stale_financial_context']),
            'outcome':outcome, 'eligibility':row['eligibility'], 'probability':None, 'method':method+'+coverage_memory_v2'})
    remaining = [r for r in candidates if include_incomplete or r['financial_comparable_eligible']]
    selected = []; company_counts = Counter()
    while remaining and len(selected)<limit:
        best = min(remaining, key=lambda r:(not r['financial_comparable_eligible'], -r['evidence_weight']/(1+company_counts[r['company']]), r['distance'], r['id']))
        best['diversified_rank_score'] = best['evidence_weight']/(1+company_counts[best['company']])
        selected.append(best); remaining.remove(best); company_counts[best['company']]+=1
    return selected


def memory_statistics(matches):
    weights = [m['evidence_weight'] for m in matches]; total = sum(weights)
    company_weights = defaultdict(float)
    for m in matches:
        company_weights[m['company']] += m['evidence_weight']
    ess = lambda values: sum(values)**2/sum(v*v for v in values) if any(values) else 0.
    return {'events':len(matches), 'companies':len(company_weights),
            'effective_event_sample_size':ess(weights), 'effective_company_sample_size':ess(list(company_weights.values())),
            'company_weight_shares':{k:v/total for k,v in company_weights.items()} if total else {},
            'largest_company_weight_share':max(company_weights.values())/total if total else None,
            'warning':'Descriptive weighted sample size; correlated events are not independent evidence.'}


def memory_audit(rows, subject):
    matches = comparables(rows, subject, limit=len(rows), include_incomplete=True)
    audits = []
    for original in matches:
        candidate = next(r for r in rows if r['id']==original['id'])
        for field, _, _ in FINANCIAL_FIELDS:
            if candidate['features'].get(field) is None:
                continue
            altered = {**candidate, 'features':{**candidate['features'], field:None}}
            deleted = comparables([altered], subject, include_incomplete=True)[0]
            audits.append({'comparator_id':original['id'], 'removed_feature':field,
                           'original_penalized_distance':original['distance'], 'ablated_penalized_distance':deleted['distance'],
                           'distance_did_not_improve':deleted['distance']>=original['distance']-1e-12,
                           'weight_did_not_increase':deleted['evidence_weight']<=original['evidence_weight']+1e-12})
    return {'policy':POLICY, 'subject_id':subject['id'], 'candidates':matches,
            'real_record_feature_deletion_checks':audits,
            'deletion_invariance_passed':all(x['distance_did_not_improve'] and x['weight_did_not_increase'] for x in audits) if audits else None,
            'time_decay_sensitivity':[{ 'half_life_days':h, 'selected_ids':[m['id'] for m in comparables(rows,subject,half_life_days=h)],
                                       **memory_statistics(comparables(rows,subject,half_life_days=h))} for h in (None,365,730)],
            'scope':'Feature-deletion diagnostics on real inputs, not additional observations or evaluated predictions.'}


def volume_context(event, stock, sessions):
    days = [d for d in sessions if event.get('public_lower') and d<event['public_lower'][:10]][-25:]
    result = {'protocol':'pre-event-volume-v1', 'status':'insufficient_aligned_history',
              'last_session_vs_prior20_median':None, 'last5_mean_vs_previous20_mean':None,
              'surge_ge_3x':None, 'extreme_ge_5x':None, 'last_day':days[-1] if days else None,
              'price_source_ids':[], 'feature_cutoff':'All 25 sessions strictly before earliest possible announcement date',
              'caveat':'Unadjusted traded share volume; corporate actions can change units. Activity is not a directional signal.'}
    if len(days)!=25 or any(d not in stock or stock[d]['bar']['volume']<=0 for d in days):
        return result
    import statistics
    volumes = [stock[d]['bar']['volume'] for d in days]
    ratio = volumes[-1]/statistics.median(volumes[-21:-1])
    result.update(status='provisional_unadjusted', last_session_vs_prior20_median=ratio,
                  last5_mean_vs_previous20_mean=statistics.mean(volumes[-5:])/statistics.mean(volumes[:-5]),
                  surge_ge_3x=ratio>=3, extreme_ge_5x=ratio>=5,
                  days=days, volumes=volumes, price_source_ids=sorted({stock[d]['source_id'] for d in days}))
    return result
