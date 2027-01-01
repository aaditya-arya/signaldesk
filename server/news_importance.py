"""Selective, source-bound notification decisions. No numeric importance scores.

Acquisition, research eligibility and phone-notification eligibility are separate.
All policy thresholds are preferences, not empirically validated predictors.
"""
import html
import json
import math
import re
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from . import business_intelligence as bi, event_semantics as sem, research_store as store
from .notification_time import filing_publication_line
from .public_research import utc

VERSION = 'economic-importance-v6'
# Saved preference names remain compatible. None defines a financial ratio cutoff.
PREFERENCES = {'highly_selective': None, 'balanced': None, 'broad_research': None}


def compact(value):
    return ' '.join((value or '').split())


def normalize(value):
    return re.sub(r'[^a-z0-9]', '', value.lower().replace('limited', '').replace('ltd', ''))


def identity(event, pack):
    """Exact issuer name or explicit security code; never fuzzy company matching."""
    existing = event.get('security_identity') or {}
    if existing.get('status') == 'official_security_directory' and existing.get('ticker'):
        return {**existing, 'company_id': existing.get('company_id') or existing['ticker']}
    title = event['title']
    from .product import resolve_identity
    directory_identity=resolve_identity(event)
    if directory_identity:
        return {**directory_identity,'company_id':directory_identity['ticker']}
    text = '\n'.join(p['text'] for p in pack['pages'][:1])
    universe = json.loads((bi.ROOT/'research/universe.json').read_text())['companies']
    company = next((c for c in universe if normalize(c['name']) == normalize(title)), None)
    symbol = re.search(r'NSE\s+(?:Symbol|Code)\s*[:\-]?\s*([A-Z][A-Z0-9&-]{1,19})\b|\(Symbol:\s*([A-Z][A-Z0-9&-]{1,19})\)', text)
    code = next((v for v in symbol.groups() if v), None) if symbol else None
    if company and code and company['symbol'].removesuffix('-EQ') != code:
        return {'name': title, 'ticker': None, 'company_id': None, 'status': 'conflicting_security_identity'}
    return {'name': title, 'ticker': code or (company['symbol'].removesuffix('-EQ') if company else None),
            'company_id': company['id'] if company else None,
            'status': 'exact_research_universe' if company else 'official_filing_symbol' if code else 'unresolved_listed_identity'}


def _dated_market_cap(market_path, issuer_identity, cutoff):
    identity = issuer_identity or {}
    isin = identity.get('isin')
    if identity.get('status') != 'official_security_directory' or not isin or not cutoff:
        return None, 'unavailable_no_official_isin_identity'
    event_at = utc(cutoff)
    if not Path(market_path).is_file():
        return None, 'unavailable_market_database'
    with store.connect(market_path, readonly=True) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='market_cap_observations'").fetchone():
            return None, 'unavailable_market_cap_not_acquired'
        rows = [json.loads(row[0]) for row in db.execute(
            'SELECT payload FROM market_cap_observations WHERE isin=? AND period_end<=?',
            (isin, event_at.date().isoformat()))]
        validated = []
        for row in rows:
            try:
                acquired = utc(row['acquired_at'])
                value = row['average_market_cap_cr']
                period_end = date.fromisoformat(row['period_end'])
            except (KeyError, TypeError, ValueError):
                continue
            if (acquired > event_at or period_end > event_at.date() or
                    row.get('identity_matched') is not True or
                    row.get('measure') != 'six_month_average_full_market_cap' or
                    not isinstance(value, (int, float)) or isinstance(value, bool) or
                    not math.isfinite(value) or value < 0):
                continue
            url = row.get('source_url') or ''
            digest = row.get('source_sha256') or ''
            if (urlparse(url).hostname not in ('www.amfiindia.com', 'portal.amfiindia.com')
                    or urlparse(url).scheme != 'https' or not digest):
                continue
            source = db.execute(
                "SELECT url,acquired_at FROM product_sources WHERE kind='amfi_market_cap' AND sha256=?",
                (digest,)).fetchone()
            artifact = db.execute(
                'SELECT content FROM product_artifacts WHERE sha256=?', (digest,)).fetchone()
            if not source or not artifact or source['url'] != url or utc(source['acquired_at']) > event_at:
                continue
            if store.fingerprint(artifact['content']) != digest:
                continue
            validated.append(row)
    if not validated:
        return None, 'unavailable_no_point_in_time_market_cap_source'
    latest_period = max(row['period_end'] for row in validated)
    latest = [row for row in validated if row['period_end'] == latest_period]
    if len({row['average_market_cap_cr'] for row in latest}) != 1:
        return None, 'conflicting_dated_market_cap_observations'
    chosen = max(latest, key=lambda row: row['acquired_at'])
    return {
        'value_cr': chosen['average_market_cap_cr'],
        'measure': chosen['measure'],
        'period_end': chosen['period_end'],
        'source_url': chosen['source_url'],
        'source_sha256': chosen['source_sha256'],
        'acquired_at': chosen['acquired_at'],
        'current_market_cap_verified': False,
    }, 'dated_six_month_average_available_not_current'


def context(path, company_id, cutoff, *, issuer_identity=None, market_path=None):
    """Point-in-time, same-scope official revenue with exact numeric source span.

Source extraction remains provisional; a denominator is never invented or silently
borrowed from a similarly named company. Conflicting latest values defer delivery.
"""
    if not company_id or not cutoff:
        return {}
    context_metrics = (
        'annual_revenue_cr', 'quarterly_revenue_cr', 'pbt_cr', 'pat_cr',
        'quarterly_pat_cr', 'quarterly_ebitda_cr', 'quarterly_reported_ebitda_cr',
        'borrowings_cr', 'gross_debt_cr', 'net_debt_cr', 'cash_cr',
        'order_book_cr', 'order_book_including_L1_cr', 'order_book_excluding_L1_cr',
    )
    with store.connect(path, readonly=True) as db:
        rows = [json.loads(r[0]) for r in db.execute(
            "SELECT payload FROM research_facts WHERE company=? AND metric IN ("+
            ','.join('?' for _ in context_metrics)+')', (company_id, *context_metrics))]
    eligible = []
    excluded = {metric: 'unavailable' for metric in context_metrics}
    for f in rows:
        if not f.get('public_at') or not f.get('period_end') or not f.get('source_id'):
            continue
        try:
            public=utc(f['public_at']);event_at=utc(cutoff);period=datetime.fromisoformat(f['period_end']).date()
        except (TypeError,ValueError):
            continue
        metric = f.get('metric')
        if public > event_at or (event_at-public).days > 450 or period > public.date():
            continue
        if (event_at.date()-period).days > 630 or f.get('basis') != 'consolidated':
            continue
        value = f.get('value'); quote = f.get('evidence', '')
        if (not isinstance(value, (int, float)) or not math.isfinite(value)
                or f.get('unit') not in ('INR_crore', 'percent')):
            continue
        if f.get('extraction_method') in ('official_nse_xbrl_deterministic', 'official_nse_ixbrl_deterministic'):
            try:
                for sid in (f.get('component_source_ids') or [f['source_id']]):
                    bi.read_source(path, sid)
            except (ValueError, OSError):
                continue
            eligible.append(f)
            excluded[metric] = None
            continue
        try:
            source = bi.read_source(path, f['source_id'])
            pack = bi.source_pack(source, f['public_at'], max_pages=20, max_chars=65000, focus=quote)
        except (ValueError, OSError):
            continue
        if compact(quote).casefold() not in compact(' '.join(p['text'] for p in pack['pages'])).casefold():
            continue
        exact_number = re.sub(r'[\s,]', '', f'{value:g}')
        quoted_numbers = [re.sub(r'[\s,]', '', token) for token in
                          re.findall(r'(?<![A-Za-z])[-+]?\d[\d,]*(?:\.\d+)?', quote)]
        if exact_number not in quoted_numbers:
            continue
        eligible.append(f)
        excluded[metric] = None
    selected = {}
    conflicts = {}
    for metric in context_metrics:
        candidates = [f for f in eligible if f.get('metric') == metric]
        if not candidates:
            continue
        newest = max(f['period_end'] for f in candidates)
        latest = [f for f in candidates if f['period_end'] == newest]
        if len({f['value'] for f in latest}) != 1:
            conflicts[metric] = 'conflicting_latest_consolidated_values'
            excluded[metric] = conflicts[metric]
            continue
        chosen = max(latest, key=lambda f: utc(f['public_at']))
        selected[metric] = {k: chosen.get(k) for k in (
            'metric', 'value', 'unit', 'basis', 'period_end', 'public_at',
            'source_id', 'source_sha256', 'source_url', 'evidence',
            'extraction_method', 'evidence_tier', 'independently_verified',
        )}
        excluded[metric] = None
    if not selected and not conflicts:
        result = {}
    else:
        result = {
            'financial_facts': selected,
            'financial_coverage': {
                'available_metrics': sorted(selected),
                'missing_or_excluded_metrics': {k: v for k, v in excluded.items() if v},
                'conflicting_metrics': conflicts,
            },
            'scope': 'consolidated; point-in-time and source-retained',
            'verification': 'source/hash checked; extraction provisional and not independently verified',
            'market_cap_cr': None,
            'market_cap_status': 'unavailable_no_source-backed_point-in-time_market_cap_in_research_facts',
        }
        if 'annual_revenue_cr' in conflicts:
            result['conflict'] = 'Conflicting latest consolidated annual revenue'
        for metric, fact_row in selected.items():
            result[metric] = fact_row['value']
        if 'annual_revenue_cr' in selected:
            result['revenue_evidence'] = selected['annual_revenue_cr']
        if 'order_book_cr' in selected and 'annual_revenue_cr' in selected:
            result['order_book_to_revenue_pct'] = round(
                selected['order_book_cr']['value'] / selected['annual_revenue_cr']['value'] * 100, 3)
    if market_path:
        market_cap, market_cap_status = _dated_market_cap(market_path, issuer_identity, cutoff)
        result.update(
            market_cap_cr=None,
            dated_average_market_cap_cr=(market_cap or {}).get('value_cr'),
            dated_market_cap_context=market_cap,
            market_cap_status=market_cap_status,
        )
    return result


def assess(event, pack, fact, settings, *, financial_context=None, analysis=None):
    """Return a traceable decision; unknown significance never authorizes sending."""
    header = compact(event['title']+' '+event.get('description', ''))
    first = compact(pack['pages'][0]['text']) if pack.get('pages') else ''
    text = compact(' '.join(p['text'] for p in pack.get('pages', [])))
    issuer = identity(event, pack)
    result = {'version': VERSION, 'assessed_at': store.stamp(), 'decision': 'investigate',
        'reason': 'Economic significance has not been established.', 'issuer': issuer,
        'event_type': 'unclassified', 'significance': 'undetermined', 'novelty': 'unknown',
        'direction': 'uncertain', 'urgency': 'routine',
        'financial_materiality': 'undetermined', 'evidence_quality': 'publisher_report_not_independent_review' if event.get('source_authority')=='publisher_report' else 'official_source_not_independent_review',
        'evidence': [], 'unknowns': [], 'financial_context': financial_context or {},
        'what_happened': '', 'why_it_matters': '', 'risks': [],
        'market_reaction_probability': None, 'preference': settings.get('alert_preference', 'highly_selective')}

    def decide(decision, reason, event_type, pattern=None, *, significance=None, urgency=None, evidence_quality=None):
        result.update(decision=decision, reason=reason, event_type=event_type)
        if significance is not None:
            result['significance'] = significance
        elif decision == 'suppress':
            result['significance'] = 'negligible'
        elif decision == 'digest' and result['significance'] == 'undetermined':
            result['significance'] = 'low'
        elif decision == 'deliver' and result['significance'] == 'undetermined':
            mat_v = result.get('financial_materiality')
            result['significance'] = mat_v if mat_v in ('high', 'moderate') else 'moderate'
        if urgency is not None:
            result['urgency'] = urgency
        elif decision == 'deliver':
            result['urgency'] = 'breaking' if result['significance'] == 'high' else 'developing'
        elif decision == 'digest':
            result['urgency'] = 'digest'
        if evidence_quality is not None:
            result['evidence_quality'] = evidence_quality
        if pattern:
            for page in pack.get('pages', []):
                match = re.search(pattern, compact(page['text']), re.I)
                if match:
                    result['evidence'].append({'source_id': pack['source_id'], 'page': page['page'], 'quote': match[0]})
                    break
        return result

    from . import filing_evidence
    verified = filing_evidence.extract(pack)
    if verified and not (fact and fact.get('event_frame')):
        kind = verified['category']
        result.update(filing=verified, what_happened=verified['summary'],
                      unknowns=[verified['missing']] if verified['missing'] else [],
                      novelty='filing_update', direction='uncertain')
        if kind=='review':
            return decide('investigate',verified['missing'],kind)
        result['evidence']=[{'source_id':verified['source_id'],'page':verified['page'],
                            'sha256':verified['source_sha256'],'field':'filing','quote':verified.get('excerpt','')}]
        if kind in ('creditor_meeting','director_cessation','property_dispute'):
            return decide('digest','Procedural or governance change in an existing matter.',kind)
        if (not verified['source_id'] or not verified.get('source_sha256') or not issuer.get('name')
                or issuer['name'].isdecimal() or event.get('provider') not in ('bse','nse','nse_sast')):
            return decide('investigate','Source or company name requires verification.',kind)
        if kind == 'acquisition_schedule':
            return decide('investigate','Reconcile dated transactions with previous disclosures.',kind)
        result['next_test'] = verified['missing'] or 'Check for an amendment or a subsequent implementing disclosure.'
        result['counterevidence'] = []
        if kind == 'capacity_addition':
            result['why_it_matters']='The incremental capacity raises the production ceiling. Sales depend on utilisation.'
            result['next_test']='Check output and utilisation in the next operating report.'
            result['unknowns'].append('Plant utilisation and realised selling prices.')
        if kind == 'promoter_pledge':
            result['next_test']='Reconcile outstanding encumbrances with the next dated holding table.'
            if any('existing' in r['reason'].casefold() and 'additional' in r['reason'].casefold()
                   for r in verified['rows']):
                result['counterevidence'].append('The filing attributes the pledge to an existing margin shortfall.')
        if kind == 'merger_proceeding':
            result['next_test']='Check the effective date and new share allotment against the scheme.'
            result['unknowns'].append('Post-merger dilution and combined earnings.')
        if kind == 'letter_of_acceptance' and verified.get('prior_l1'):
            result['next_test']='Check execution milestones and payment terms against the earlier bid.'
        if kind == 'letter_of_intent':
            result['why_it_matters']='The scope remains conditional on formal terms.'
            result['next_test']='Check the signed contract for any change in scope or consideration.'
        if kind == 'joint_award':
            result['next_test']='Verify the listed partner’s attributable share before assessing materiality.'
        return decide('deliver','Reconciled filing disclosure.',kind,significance='moderate')

    # Cover letter and feed describe THIS publication. Old results/acquisitions
    # appended as annexures must not be treated as new developments today.
    cover = header+' '+first
    from .alert_quality import event_dates
    occurrence=event_dates(pack)
    result['event_dates']=occurrence
    if event.get('published_at') and occurrence:
        filing_day=utc(event['published_at']).date()
        ages=[(filing_day-date.fromisoformat(d['date'])).days for d in occurrence]
        if min(ages)>3:
            result.update(novelty='historical_event_republished',direction='uncertain',
                what_happened='Structured filing reports an event dated '+min(d['date'] for d in occurrence)+'.',
                unknowns=['First public disclosure time and any incremental amendment require verification.'])
            return decide('investigate','Recent upload describes an older event; not eligible as fresh news without verified incremental change.','historical_event_republished')
    if re.search(r'committee of creditors|\bCOC\b',first,re.I) and re.search(r'prior intimation|meeting.{0,80}scheduled|notice of.{0,70}meeting',first,re.I):
        result.update(novelty='procedural_notice',direction='uncertain')
        return decide('suppress','Routine creditors meeting notice in existing proceedings, not a new insolvency admission.','administrative_insolvency_notice')
    if event.get('provider')=='rbi' and re.search(r'minutes of.{0,60}monetary policy|monetary policy.{0,60}minutes',header,re.I):
        result.update(novelty='minutes_of_prior_decision',direction='uncertain')
        return decide('digest','Publication of meeting minutes is not a new policy-rate decision.','policy_minutes')
    if re.search(r'financial results|quarter.{0,25}ended|limited review',header+' '+first[:1500],re.I) and re.search(r'CIRP|insolvency',text,re.I):
        return decide('investigate','Results mention existing insolvency proceedings; verify current development instead of asserting a new admission.','results_with_existing_insolvency')
    if re.search(r'assigned|transferred',first,re.I) and re.search(r'asset reconstruction|secured lender|assignment agreement',first,re.I):
        return decide('investigate','Lender assignment is not a new insolvency admission; assess assignment terms and existing proceedings.','debt_assignment')
    classification_text=header+' '+compact((analysis or {}).get('development',{}).get('title','')+' '+(analysis or {}).get('development',{}).get('economic_development','')) if analysis else cover
    try:
        from . import local_sentiment
        result['sentiment_feature'] = local_sentiment.score_sentiment(classification_text)
    except Exception:
        pass
    # Director eligibility affirmations contain 'not debarred' in both prose
    # and XBRL tag names. They describe a person, not a business restriction.
    appointment = re.search(r'appointment of (?:a |an )?(?:director|independent director)|TypeOfChange[^\n]{0,90}: Appointment', cover, re.I)
    if appointment and (not analysis or re.search(r'not\s+debarred|neither.{0,30}debarred',cover,re.I)):
        return decide('suppress', 'Director appointment/eligibility disclosure; no incremental business restriction established.', 'administrative_personnel')
    unchanged = r'(?:contents?|financial results)\s+(?:of the financial results\s+)?remain\s+unchanged'
    if re.search(unchanged, cover, re.I):
        result['novelty'] = 'explicitly_unchanged'
        return decide('suppress', 'Explicitly unchanged resubmission; no new financial results.', 'unchanged_resubmission', unchanged)
    if re.search(r'final[_\s-]*revised|corrigendum|replaces?\s+the\s+word|typographical|inadvertent', cover+' '+event.get('url',''), re.I) and re.search(r'earlier|previous|intimation|\bl1\b|lowest', cover, re.I):
        result['novelty'] = 'repeat_clarification'
        return decide('digest', 'Clarification or wording correction of an earlier disclosure; establish incremental change before alert.', 'repeat_clarification', r'.{0,50}(?:clarification|revised|corrigendum|replaces|earlier).{0,160}')
    if re.search(r'clarification|resubmi|revised submission|rectified|machine.readable|searchable format', cover, re.I):
        comparison=event.get('financial_version_comparison') or {}
        if comparison.get('all_original_pages_exact_text_matches') and comparison.get('source_id') and comparison.get('clarification_source_sha256')==pack.get('source_sha256'):
            result['novelty']='financial_pages_repeat_original'
            return decide('digest','All acquired original financial pages repeat in this clarification; no incremental economic effect established by the new cover letter.',
                          'results_clarification',r'.{0,50}(?:clarification|system.related|procedural).{0,180}')
        result['unknowns'] = ['Original-versus-corrected financial figures have not been independently compared.']
        return decide('investigate', 'Clarification/correction is not a new results announcement; establish incremental changes first.',
                      'results_clarification', r'.{0,60}(?:clarification|resubmi|revised submission|rectified|machine.readable).{0,180}')
    if re.search(r'hearing|nclt|regional director', cover, re.I) and re.search(r'wholly[\s-]+owned subsidiar', cover, re.I) and re.search(r'amalgamat|merger|scheme of arrangement', cover, re.I):
        return decide('suppress', 'Procedural hearing notice for wholly-owned subsidiary merger; no incremental economics.', 'administrative_restructuring_notice', r'.{0,50}(?:hearing|wholly[\s-]+owned|scheme of arrangement).{0,150}')
    if re.search(r'extension of (?:period|directions)|further extend', header+' '+first, re.I) and re.search(r'sahakari|co.?operative', cover, re.I):
        result['unknowns'] = ['Material listed-company or systemic exposure is not established.']
        return decide('suppress', 'Existing cooperative-bank restrictions extended; no evidenced listed-company or systemic exposure.',
                      'restriction_extension', r'.{0,40}(?:further extend|further period|remain unchanged).{0,160}')
    restriction = r'\blicen[cs]e\b.{0,40}\b(?:cancelled|revoked)\b|\b(?:cancelled|revoked)\b.{0,40}\blicen[cs]e\b|\bprohibited from\b.{0,40}(?:lending|accepting deposits|operations)|\bcease\s+and\s+desist\b|\bimport\s+alert\b|\bwarning\s+letter\b|\bdebarred\b.{0,45}\bfrom\b.{0,35}(?:tender|bidding|procurement|participating|business|operations)'
    matches = list(re.finditer(restriction, classification_text, re.I))
    # A negated, lifted, or merely proposed action is not a current restriction.
    active = [m for m in matches if not re.search(r'\b(?:not|nor|never|no|without)\b.{0,55}$', classification_text[max(0,m.start()-65):m.start()], re.I)
              and not re.search(r'\b(?:not|no longer|withdrawn|lifted|proposed|may be)\b', m.group(0), re.I)]
    if active:
        restriction_quote = classification_text[max(0,active[0].start()-110):min(len(classification_text),active[0].end()+180)]
        result.update(direction='potentially_negative',novelty='operational_change_requires_scope_check',
            what_happened='The official disclosure describes an operational, regulatory, or licensing restriction.',
            why_it_matters='A binding restriction or import alert can affect the ability to conduct business, beyond any monetary fine.',
            risks=['Issuer identity, effective scope, duration and any earlier restriction must be corroborated.'])
        if issuer.get('ticker') and event.get('published_at') and event.get('publication_basis')!='official_date_only_conservative_bound' and event['provider'] in ('nse','bse','rbi') and not analysis:
            result.update(preliminary=True,financial_materiality='operational_exposure_not_yet_quantified')
            # A keyword alone cannot authorize a phone notification. Deep review
            # establishes who is restricted, scope, timing, and financial meaning.
            result['what_happened'] = restriction_quote
            return decide('investigate','Restriction language found; establish affected business, scope and whether the action is current before notification.',
                          'operational_restriction',re.escape(active[0].group(0)))
        decide('investigate','Operational or regulatory restriction identified; verify affected listed business and scope.',
               'operational_restriction',restriction)
        if not analysis:return result
    if re.search(r'monetary penalty|\bpenalty\b|\bfine\b', header+' '+first, re.I) and not re.search(r'\bno\s+penalty|\bnil\s+penalty', cover, re.I):
        result['direction'] = 'potentially_negative'
        total_cr = 0.0; matched_amt = False
        for num, unit in re.findall(r'(?:₹|Rs\.?|INR)\s*(\d[\d,]*(?:\.\d+)?)\s*(crores?|cr\b|lakhs?|lacs?)?', text, re.I):
            cleaned = num.replace(',', '').strip()
            if not cleaned:
                continue
            val = float(cleaned)
            u = (unit or '').lower()
            total_cr += val * (1.0 if u.startswith('cr') else 0.01 if u.startswith('la') else 1e-7)
            matched_amt = True
        if matched_amt:
            result['penalty_cr'] = round(total_cr, 6)
        if event.get('provider') in ('nse', 'bse') and matched_amt and total_cr <= 0.10:
            result['what_happened'] = f'Corporate disclosure reported a minor penalty/fine totaling INR {total_cr*100:,.2f} lakh.'
            return decide('digest', f'Minor monetary penalty (INR {total_cr*100:,.2f} lakh) without established operational restriction.',
                          'minor_monetary_penalty', r'.{0,45}(?:penalty|fine).{0,180}')
        result['unknowns'] = ['Listed security identity, financial denominator and incremental operational consequences need corroboration.']
        result['what_happened'] = 'Regulatory or statutory authority imposed a monetary penalty.'
        result['risks'] = ['The underlying compliance finding may matter beyond the monetary fine.']
        decide('investigate', 'Penalty amount alone does not establish material business impact; distinguish compliance findings from restrictions.',
               'monetary_penalty', r'.{0,45}(?:monetary penalty|penalty|fine).{0,180}')
        if not analysis:return result
    # Check structured semantic tribunal context BEFORE classifying NCLT mentions as insolvency!
    # Bare NCLT/NCLAT involvement (e.g., Sec 397/398 property dispute) does NOT establish insolvency.
    _frame = (fact or {}).get('event_frame') or sem.extract_event_frame(event, pack)
    _trib = _frame.get('tribunal_context') or {}
    if _trib.get('venue') in ('nclt', 'nclat') and not _trib.get('is_insolvency_ibc') and not re.search(r'wholly[\s-]+owned subsidiar', classification_text, re.I):
        claim_inr = _trib.get('claim_amount_inr')
        basis = _trib.get('legal_basis') or 'Non-insolvency tribunal proceeding'
        notice_rec = _trib.get('notice_received', True)
        amt_s = f' (disputed/book value ₹{claim_inr/1e5:,.2f} lakh)' if (claim_inr and claim_inr < 1e7) else (f' (₹{claim_inr/1e7:,.2f} Cr)' if claim_inr else '')
        result.update(direction='uncertain', event_type='tribunal_litigation_update', novelty='ongoing_tribunal_proceeding',
            tribunal_context=_trib,
            what_happened=f"{_trib['venue'].upper()} proceeding ({basis}){amt_s}." + ('' if notice_rec else ' Company has not yet received formal notice.'),
            why_it_matters='Non-insolvency tribunal litigation; not an IBC/CIRP insolvency proceeding.')
        # Minor claims (<= Rs 1 Cr) or unserved procedural notices go to digest, NOT breaking red alert.
        if (claim_inr is not None and claim_inr <= 1e7) or not notice_rec:
            result.update(financial_materiality='low', local_factual_complete=True)
            return decide('digest', f'Non-insolvency {_trib["venue"].upper()} dispute below materiality threshold or formal notice not received.',
                          'tribunal_litigation_update', significance='low', urgency='digest')
        return decide('investigate', f'Non-insolvency {_trib["venue"].upper()} dispute; verify financial exposure and procedural stage.',
                      'tribunal_litigation_update')
    # Ongoing multi-year moratorium NCD tranche default intimations (e.g., Reg 51(2)/57 citing 2018 NCLAT Moratorium)
    # are recurring administrative updates, NOT new insolvency admissions!
    if _trib.get('is_ongoing_moratorium_default'):
        result.update(direction='potentially_negative', event_type='ongoing_moratorium_default',
            novelty='recurring_moratorium_default', tribunal_context=_trib,
            financial_materiality='low', local_factual_complete=True,
            what_happened='Recurring NCD payment default notice under an existing NCLAT/IBC moratorium order.',
            why_it_matters='Routine tranche-level default filing for an issuer already under multi-year moratorium; not a new insolvency event.')
        return decide('digest', 'Recurring NCD default intimation under existing multi-year moratorium order.',
                      'ongoing_moratorium_default', significance='low', urgency='digest')
    if (_trib.get('is_insolvency_ibc')
            and not _trib.get('is_security_allotment')
            and not _trib.get('is_tax_or_regulatory_order')
            and not re.search(r'wholly[\s-]+owned subsidiar', classification_text, re.I)):
        result.update(direction='potentially_negative', event_type='insolvency_or_debt_event', novelty='solvency_proceeding_update',
            tribunal_context=_trib,
            what_happened='The official filing discloses insolvency (IBC/CIRP) or debt-payment default proceedings.',
            why_it_matters='Insolvency proceedings affect solvency, creditor claims, and equity continuity.')
        if not analysis:
            if (event['provider'] in ('nse','bse') and issuer.get('ticker')
                    and re.search(r'\b(?:admitted.{0,40}(?:cirp|insolvency)|commencement of cirp|corporate insolvency resolution process|default(?:ed)? in (?:re)?payment of (?:principal|interest|loan|debt)|unable to pay (?:its )?debts?)\b', cover, re.I)
                    and not re.search(r'\b(?:no default|not in default|dismissed|withdrawn|stayed|settled|not applicable|in case of default|additional interest)\b', cover, re.I)):
                result.update(preliminary=True, local_factual_complete=True, financial_materiality='high',
                    why_it_matters='Confirmed insolvency admission or payment default directly affects solvency and equity value.',
                    risks=['Resolution plan terms, stay orders and creditor recovery outcomes remain uncertain.'])
                return decide('deliver', 'Locally verified IBC/insolvency or default disclosure on listed issuer.',
                              'insolvency_or_debt_event', r'.{0,50}(?:admitted|cirp|insolvency|default).{0,150}')
            return decide('investigate', 'IBC/insolvency proceeding identified; verify claim size, debtor/creditor role, and order text.',
                          'insolvency_or_debt_event', r'.{0,50}(?:ibc|nclat|nclt|insolvency|cirp).{0,150}')
    if re.search(r'acqui', header, re.I) and re.search(r'step.down subsidiar|wholly owned subsidiar|internal restructur', cover, re.I):
        result['novelty'] = 'completion_or_group_ownership_change' if re.search(r'update|complet', header, re.I) else 'group_ownership_change'
        result['unknowns'] = ['Incremental ownership economics, consideration, earlier announcement and parent financial significance require comparison.']
        result['what_happened'] = 'A subsidiary ownership transaction was disclosed.'
        decide('investigate', 'Group acquisition/completion needs incremental economics; it is not automatically an internal transfer or a material new acquisition.',
               'group_acquisition_update', r'.{0,50}(?:completed the acquisition|step.down subsidiaries|wholly owned subsidiar).{0,150}')
        if not analysis:return result
    # Pre- & post-LLM gate 1: Localized single-store retail license suspension (e.g. MedPlus single pharmacy outlet)
    # Must not waste multiple LLM calls or trigger broad alerts unless chain-wide/manufacturing/material revenue impact exists.
    single_store_susp = bool(re.search(
        r'\bsuspension\s+of\s+drug\s+licen[cs]e\b|\b(?:single|specific|one)\s+(?:retail\s+)?(?:store|outlet|branch)\b.{0,120}\b(?:suspend|closure|closed|licen[cs]e)\b|\b(?:suspend|closure|licen[cs]e)\b.{0,120}\bstore\s+situated\s+at\b',
        classification_text + ' ' + cover[:1200], re.I))
    systemic_scope = bool(re.search(
        r'\b(?:all\s+stores|chain[- ]wide|multiple\s+stores|manufacturing\s+(?:plant|facility|unit)|warehouse|depot|central\s+licen[cs]e|usfda|import\s+alert|warning\s+letter)\b',
        classification_text + ' ' + cover[:1200], re.I))
    if single_store_susp and not systemic_scope:
        result.update(direction='potentially_negative', novelty='localized_operational_event',
            financial_materiality='negligible',
            what_happened='Localized single-store retail license suspension or temporary outlet restriction.',
            why_it_matters='A single retail store restriction typically has negligible consolidated impact unless part of a wider regulatory action.',
            risks=['Monitor only if repeated or escalated to multi-store/warehouse/chain-wide regulatory action.'])
        return decide('digest', 'Localized single-store license/outlet restriction without established systemic or consolidated materiality.',
                      'localized_store_restriction', r'.{0,40}(?:suspension of drug licen[cs]e|store situated at).{0,140}',
                      significance='negligible', urgency='digest', evidence_quality='official_source_localized_immaterial')
    # Pre- & post-LLM gate 2: Internal equity investment / rights issue into an existing wholly-owned subsidiary (e.g. Sky Gold)
    # Parent-to-100%-subsidiary capital transfer does not by itself establish incremental consolidated economic growth.
    wos_invest = bool(re.search(
        r'\b(?:investment|invest(?:ing|ed)?|rights\s+issue|subscri\w+|allotment|capital\s+infusion|infus\w+)\b.{0,140}\bwholly[- ]owned\s+subsidiar|'
        r'\bwholly[- ]owned\s+subsidiar.{0,140}\b(?:rights\s+issue|equity\s+shares|investment|capital\s+infusion)\b',
        classification_text + ' ' + cover[:1400], re.I))
    external_incremental = bool(re.search(
        r'\b(?:third[- ]party\s+acqui|acqui\w+\s+of\s+(?:a\s+)?new\s+(?:company|business|target)|greenfield\s+(?:plant|capacity|project)|debt\s+default|insolvency|external\s+strategic\s+investor)\b',
        classification_text + ' ' + cover[:1400], re.I))
    if wos_invest and not external_incremental:
        result.update(direction='uncertain', novelty='internal_capital_allocation',
            financial_materiality='low',
            what_happened='Internal equity investment or rights issue subscription in an existing wholly-owned subsidiary.',
            why_it_matters='Capital infusion into a wholly-owned subsidiary is an intra-group allocation and does not alone establish incremental consolidated revenue or profit.',
            risks=['Incremental return on capital, external growth use of proceeds, and parent liquidity impact are not established.'])
        return decide('digest', 'Internal wholly-owned subsidiary equity investment/rights issue without established incremental consolidated growth.',
                      'internal_subsidiary_investment', r'.{0,40}(?:wholly[- ]owned subsidiar).{0,140}',
                      significance='low', urgency='digest', evidence_quality='official_source_internal_transfer')
    # Pre- & post-LLM gate 3: Project execution / vessel / delivery milestone on an existing contract (e.g. Titagarh DSC A22)
    # Distinguish execution milestones from new contract awards!
    exec_milestone = bool(re.search(
        r'\b(?:delivery\s+of|delivered\s+(?:to|the)|handed\s+over|inducted\s+into|keel\s+laying|sea\s+trials?|yard\s+\d+|milestone\s+in\s+project\s+execution)\b',
        classification_text + ' ' + cover[:1200], re.I))
    new_award_signal = bool(re.search(
        r'\b(?:new\s+(?:order|contract)|awarded\s+(?:a\s+|an\s+)?(?:new\s+)?(?:order|contract)|letter\s+of\s+award|letter\s+of\s+acceptance|bagged|secured\s+(?:a\s+|an\s+)?(?:order|contract)|purchase\s+order\s+worth|work\s+order\s+worth)\b',
        classification_text + ' ' + cover[:1200], re.I))
    if exec_milestone and not new_award_signal:
        result.update(direction='potentially_positive', novelty='execution_milestone_existing_contract',
            financial_materiality='low',
            what_happened=compact((analysis or {}).get('development', {}).get('economic_development') or header)[:360],
            why_it_matters='Execution or delivery milestone on an existing contract confirms progress but does not represent a new contract award or incremental order book.',
            risks=['Already-awarded project execution is distinct from new business wins; margin and delivery schedule impact remain unquantified.'])
        return decide('digest', 'Project execution/delivery milestone on existing contract, not a new contract award.',
                      'project_execution_milestone', r'.{0,40}(?:delivery of|delivered to|handed over|yard \d+).{0,140}',
                      significance='low', urgency='digest')
    routine_personnel=r'appointment.{0,80}(?:non.executive|independent director|company secretary|internal auditor)|designation.{0,60}key managerial'
    if re.search(routine_personnel,header,re.I):
        return decide('suppress','Routine governance/personnel update; no incremental financial development established.','administrative')
    material_cover=re.search(r'approved.{0,90}(?:strategic investment|acquisition|dividend)|secured.{0,90}(?:order|contract)',cover,re.I)
    routine_trademark=bool(re.search(r'grant of trademark|trademark registration|trademark.{0,25}granted|certificates?.{0,40}registration.{0,15}trademarks?', header+' '+cover[:600], re.I)) and not re.search(r'acquisit.{0,45}(?:company|business|stake|equity|shares|entity|subsidiar|brand)', header, re.I)
    if re.search(r'daily.{0,35}buy[ -]?back|buy[ -]?back.{0,35}daily report|schedule of meet|schedule of.{0,35}(?:investor|analyst)',header,re.I) and not material_cover:
        return decide('suppress','Routine execution report or meeting schedule; no new capital-allocation decision or financial result established.','administrative')
    routine_ncd_redemption=bool(re.search(r'(?:redemption|repayment|maturity|confirmation of redemption/?payment of interest|certificate of interest payment|timely payment of interest).{0,60}(?:ncd|non[- ]convertible debenture|debenture|commercial paper|interest|principal)|(?:ncd|non[- ]convertible debenture|debenture).{0,60}(?:redemption|matured|maturity)', header+' '+cover[:600], re.I)) and not re.search(r'\b(?:default|delay in payment|unable to pay|insolvency|ibc|restructur\w*\s+of\s+debt)\b', classification_text, re.I)
    routine_compliance=bool(re.search(r'regulation\s+(?:39\s*\(\s*3\s*\)|57\s*\(\s*1\s*\)|74\s*\(\s*5\s*\))|asset/?liability management statement|reconciliation of share capital|statement of deviation|mutual fund.{0,40}\betf\b|liquid etf|sensex etf|\bnav\s+as\s+on\b|money market operations', header+' '+cover[:500], re.I)) and not re.search(r'\b(?:default|delay in payment|insolvency|ibc|order\s+(?:win|award|secured|received)|acquisit|buy[ -]?back|delisting|warning letter|import alert)\b', classification_text, re.I)
    if routine_trademark or routine_ncd_redemption or routine_compliance or (re.search(r'board meeting|employee.*allot|esop|exchange correspondence|trading window|newspaper publication', header, re.I) and not material_cover and not re.search(r'financial results|acquisition|dividend|buy[ -]?back|delisting|capital reduction|outcome.{0,35}board\s+meeting|order.*(?:won|secured)|default|licen[cs]e.*cancel|regulation\s*(?:7\s*\(\s*2\s*\)|29\s*\(\s*[12]\s*\)|31\s*\(\s*[12]\s*\))', header, re.I)):
        return decide('suppress', 'Administrative or routine scheduled disclosure without established incremental economics.', 'administrative')
    if not event.get('published_at') or event.get('publication_basis')=='official_date_only_conservative_bound':
        return decide('investigate', 'Publication time unresolved.', 'publication_unknown')
    if not analysis and issuer.get('ticker') and event['provider'] in ('nse','bse'):
        closure=r'(?:clos(?:e|ing|ure)|discontinu\w*|shut\w*|wind\w*\s+down)[^.!?]{0,220}(?:loss[ -]making|unprofitable|cash burn)|(?:loss[ -]making|unprofitable)[^.!?]{0,220}(?:clos(?:e|ing|ure)|discontinu\w*|shut\w*|wind\w*\s+down)'
        if re.search(closure,cover,re.I) and not re.search(r'propos|consider|evaluat|rumou?r|may\s+(?:close|discontinue)',cover,re.I):
            result.update(preliminary=True,direction='mixed',novelty='source_disclosed_operating_change',
                financial_materiality='savings_and_lost_revenue_not_yet_quantified',
                what_happened='The issuer disclosed closure or discontinuation of operations described in the source as loss-making or unprofitable.',
                why_it_matters='Exiting loss-making operations could reduce cash burn, while also reducing revenue or market presence. Net benefit depends on exit costs and the actual losses avoided.',
                risks=['Savings, exit costs and lost revenue have not yet been quantified.'])
            return decide('deliver','Source-supported loss-making-business exit; preliminary mixed economics, deeper analysis pending.','business_closure_restructuring',closure)
    if not fact and not analysis:
        return result
    result['what_happened'] = (fact or {}).get('summary', '')
    # Financial importance is event-specific: distinguish capital-outflow concessions from revenue order wins!
    if (fact or {}).get('category') == 'Concession or asset award (capital outflow)':
        out_cr = fact.get('outflow_value_cr')
        payable_to = fact.get('counterparty') or 'authority'
        period = fact.get('concession_period')
        result.update(
            event_type='concession_acquisition',
            novelty='asset_concession_outflow',
            direction='mixed',  # Upfront capital outflow vs long-term toll/asset rights — never automatically bullish!
            cashflow_direction='outflow',
            concession_details={
                'outflow_value_cr': out_cr,
                'payable_to': payable_to,
                'concession_period': period,
                'project_length': fact.get('project_length'),
                'bundle': fact.get('bundle'),
            },
            evidence=[{'source_id': pack['source_id'], 'quote': fact['source_quote']}],
            what_happened=fact.get('summary') or 'Awarded toll/infrastructure concession requiring upfront payment.',
            why_it_matters=(
                f"Requires upfront payment of ₹{out_cr:,.2f} Cr to {payable_to}"
                + (f" for a {period} concession." if period else ".")
                + " Net economic value depends on financing cost and realized traffic/toll cash flows."
                if out_cr else
                "Concession award requires capital outlay; financing and return profile require separate evaluation."
            ),
            risks=['Returns depend on traffic growth, tariff escalation, O&M costs, and debt funding terms for the upfront fee.'],
        )
        if not analysis and issuer.get('ticker') and event['provider'] in ('nse', 'bse') and out_cr and out_cr >= 50.0:
            mat_level = 'high' if out_cr >= 500.0 else 'moderate'
            result.update(preliminary=True, local_factual_complete=True, financial_materiality=mat_level)
            return decide('deliver', f'Locally verified concession acquisition requiring INR {out_cr:,.2f} Cr upfront outflow.', 'concession_acquisition')
        return result
    if (fact or {}).get('category') in ('Confirmed order disclosure', 'Contract cancellation disclosure'):
        attribution = fact.get('entity_attribution') or _frame.get('entity_attribution') or {}
        novelty_st = fact.get('novelty_stage') or _frame.get('novelty_stage') or {}
        is_jv = bool(attribution.get('jv_or_consortium'))
        jv_share_pct = attribution.get('attributable_share_pct')
        jv_share_undisclosed = bool(is_jv and jv_share_pct is None)
        prior_stage = novelty_st.get('prior_stage')
        prior_date = novelty_st.get('prior_disclosure_date')

        result.update(
            event_type='order_win' if 'Confirmed' in fact['category'] else 'order_cancellation',
            novelty='stage_progression_L1_to_LoA' if (prior_stage == 'lowest_bidder_L1') else ('stage_progression' if novelty_st.get('status') == 'stage_progression' else 'apparently_new'),
            entity_attribution=attribution,
            jv_share_undisclosed=jv_share_undisclosed,
            prior_disclosure_date=prior_date,
            prior_stage=prior_stage,
        )
        fc = financial_context or {}
        gross_amount = fact.get('order_value_cr')
        # Compute attributable amount ONLY when standalone or when JV/consortium share % is explicitly disclosed!
        amount = (
            round(gross_amount * (jv_share_pct / 100.0), 2)
            if (gross_amount and is_jv and jv_share_pct is not None)
            else (None if (is_jv and jv_share_pct is None) else gross_amount)
        )
        revenue = fc.get('annual_revenue_cr')
        foreign_amt = fact.get('foreign_order_amount')
        if not issuer['ticker']:
            result['unknowns'] = ['Listed issuer identity must be resolved.']
            return result
        order_quote = (fact.get('source_quote') or '')
        if re.search(r'\baggregate.{0,40}(?:previous|earlier)\b', order_quote, re.I):
            result['unknowns'] = ['Incremental order value versus earlier disclosures remains unresolved.']
            return result
        result['evidence'] = [{'source_id': pack['source_id'], 'quote': fact['source_quote']}]
        if amount and revenue:
            ratio = 100 * amount / revenue
            result['order_revenue_ratio_pct'] = ratio
            result['evidence'].append({'source_id': fc['revenue_evidence']['source_id'], 'quote': fc['revenue_evidence']['evidence']})
            result['why_it_matters'] = f'Order equals {ratio:.1f}% of consolidated annual revenue (INR {revenue:,.0f} Cr).'
        elif jv_share_undisclosed and gross_amount:
            # NEVER divide 100% gross JV value by standalone revenue!
            result['order_revenue_ratio_pct'] = None
            jv_lbl = attribution.get('jv_name') or 'JV/consortium'
            result['unknowns'].append(f"Attributable share in {jv_lbl} is undisclosed; gross contract value is INR {gross_amount:,.2f} Cr.")
            result['why_it_matters'] = (
                f"LoA confirmed for {jv_lbl} (gross contract INR {gross_amount:,.2f} Cr; company's attributable share undisclosed)."
                + (f" Previously disclosed as {prior_stage.replace('_', ' ')} on {prior_date}." if prior_date and prior_stage else "")
            )
        elif amount:
            result['why_it_matters'] = f'Confirmed order worth INR {amount:,.2f} Cr' + (f" from {fact['counterparty']}." if fact.get('counterparty') else '.')
        elif foreign_amt:
            result['why_it_matters'] = f"Confirmed order worth {foreign_amt['raw']}" + (f" from {fact['counterparty']}." if fact.get('counterparty') else '.')
        else:
            result['unknowns'].append('Unambiguous order value remains unavailable in the filing cover.')
            result['why_it_matters'] = 'Confirmed contract disclosure; value requires further verification.'
        result['risks'] = ['Execution timeline, margins and working-capital terms are not yet established.']
        if prior_date and prior_stage:
            result['risks'].insert(0, f"Stage progression: prior {prior_stage.replace('_', ' ')} was disclosed on {prior_date}; LoA confirmation removes award uncertainty rather than adding brand-new backlog.")
        result['direction'] = 'potentially_positive' if result['event_type'] == 'order_win' else 'potentially_negative'
        # Guard: "Further to our earlier announcement" without an explicit L1->LoA stage progression has unresolved incremental value!
        if not analysis and re.search(r'\bfurther\s+to\s+our\s+earlier\s+announcement\b|\bin\s+continuation\s+to\s+our\s+earlier\b', cover, re.I) and not (prior_date and prior_stage):
            result.update(novelty='incremental_change_unresolved', unknowns=['Incremental order value versus earlier announcement remains unresolved.'])
            return decide('investigate', 'References earlier announcement without established incremental change or L1-to-LoA progression.', result['event_type'])
        # Guard: Unattributed consortium order without disclosed share % or explicit LoA
        if not analysis and jv_share_undisclosed and not re.search(r'\bletter\s+of\s+(?:award|acceptance)|\bloa\b', cover, re.I):
            result.update(novelty='gross_consortium_share_undisclosed', unknowns=['Attributable company share of the gross consortium/JV order is undisclosed.'])
            return decide('investigate', 'Gross JV/consortium contract lacks attributable company share or formal LoA confirmation.', result['event_type'])
        # Immediate factual delivery WITHOUT waiting for Gemini or remote financial-context fetch!
        milestone = re.search(r'\b(?:largest(?:[ -]ever)?\s+(?:single\s+)?(?:order|contract)|first\s+(?:ever\s+)?(?:order|contract)\s+in\b)', text, re.I)
        if not analysis and milestone and event['provider'] in ('nse','bse'):
            result.update(preliminary=True, local_factual_complete=True, financial_materiality='high')
            return decide('deliver', 'Confirmed source-explicit business milestone delivered immediately.', result['event_type'])
        if not analysis and event['provider'] in ('nse','bse'):
            check_amt = amount if amount is not None else (gross_amount if jv_share_undisclosed else None)
            if amount and revenue:
                ratio = 100 * amount / revenue
                large_cap_material = (revenue >= 10000 and (ratio >= 3.0 or amount >= 500))
                mid_small_material = (revenue < 10000 and (ratio >= 5.0 or amount >= 50))
                if large_cap_material or mid_small_material:
                    mat_level = 'high' if (ratio >= 15.0 or amount >= 500) else 'moderate'
                    result.update(preliminary=True, local_factual_complete=True, financial_materiality=mat_level)
                    return decide('deliver', f'Locally verified {result["event_type"]} (INR {amount:,.2f} Cr; {ratio:.1f}% of consolidated annual revenue).', result['event_type'])
                if ratio < 1.5 and amount < 25:
                    result.update(financial_materiality='low', local_factual_complete=True)
                    return decide('digest', f'Small confirmed contract ({ratio:.2f}% of revenue, INR {amount:,.2f} Cr).', result['event_type'])
            elif check_amt and check_amt >= 25.0:
                mat_level = 'undetermined' if jv_share_undisclosed else ('high' if check_amt >= 250.0 else 'moderate')
                result.update(preliminary=True, local_factual_complete=True, financial_materiality=mat_level)
                reason_s = (
                    f'Locally verified JV/consortium {result["event_type"]} (gross INR {check_amt:,.2f} Cr; attributable share undisclosed).'
                    if jv_share_undisclosed else
                    f'Locally verified {result["event_type"]} (INR {check_amt:,.2f} Cr); delivered immediately without waiting for financial-context retrieval or LLM.'
                )
                return decide('deliver', reason_s, result['event_type'])
            elif foreign_amt and foreign_amt.get('value_million', 0) >= 3.0:
                mat_level = 'high' if foreign_amt['value_million'] >= 30.0 else 'moderate'
                result.update(preliminary=True, local_factual_complete=True, financial_materiality=mat_level)
                return decide('deliver', f'Locally verified {result["event_type"]} ({foreign_amt["raw"]}); delivered immediately.', result['event_type'])
        if not analysis:
            result['reason'] = 'Confirmed contract retained for event-specific economics; below immediate factual threshold.'
            return result
    # Proposed promoter sale for Minimum Public Shareholding (MPS) compliance — NEVER an executed acquisition!
    if not analysis and (fact or {}).get('category') == 'Proposed promoter sale (MPS compliance)' and event['provider'] in ('nse', 'bse') and issuer.get('ticker'):
        sh = fact.get('shares')
        pct_eq = fact.get('pct_change')
        result.update(
            event_type='proposed_promoter_sale_mps',
            novelty='proposed_regulatory_divestment',
            direction='mixed',
            what_happened=fact.get('summary') or '',
            evidence=[{'source_id': pack['source_id'], 'quote': fact['source_quote']}],
            insider_details={
                'person_name': fact.get('person_name'),
                'person_role': 'Promoter',
                'action': 'disposal',
                'mode': 'open_market',
                'stage': 'proposed',
                'shares': sh,
                'pct_change': pct_eq,
                'mps_target_pct': 25.0,
                'statutory_disclosure': True,
                'allegation_of_unlawful_insider_trading': False,
            },
            financial_materiality='low' if (pct_eq is not None and pct_eq < 1.0) else 'undetermined',
            local_factual_complete=True,
        )
        if pct_eq is not None and pct_eq < 1.0:
            return decide('digest', f'Proposed promoter MPS sale (~{pct_eq:.2f}% equity) below material alert threshold.', 'proposed_promoter_sale_mps')
        return decide('investigate', 'Proposed promoter MPS sale; execution and actual share quantity remain pending.', 'proposed_promoter_sale_mps')
    # Immediate factual delivery for SEBI PIT Regulation 7(2) / Form C disclosed insider transactions
    if not analysis and (fact or {}).get('category') == 'SEBI PIT insider transaction disclosure' and event['provider'] in ('nse', 'bse') and issuer.get('ticker'):
        action = fact.get('transaction_action') or 'unknown'
        mode = fact.get('transaction_mode') or 'unspecified'
        role = (fact.get('person_role') or '').lower()
        val_inr = fact.get('transaction_value_inr')
        shares = fact.get('shares')
        hist = fact.get('insider_history') or {}
        repeated = bool(hist.get('repeated_insider_activity'))
        is_key_insider = bool(re.search(r'promoter|cfo|chief\s+financial|ceo|chief\s+executive|managing\s+director|whole[- ]?time\s+director|director|kmp', role))
        result.update(
            event_type='insider_transaction',
            novelty='repeated_insider_activity' if repeated else 'statutory_insider_disclosure',
            direction='potentially_positive' if action == 'acquisition' else 'potentially_negative' if action == 'disposal' else 'uncertain',
            what_happened=fact.get('summary') or '',
            evidence=[{'source_id': pack['source_id'], 'quote': fact['source_quote']}],
            insider_details={
                'person_name': fact.get('person_name'), 'person_role': fact.get('person_role'),
                'action': action, 'mode': mode, 'shares': shares,
                'value_inr': val_inr, 'tx_date': fact.get('transaction_date'),
                'pre_holding_pct': fact.get('pre_holding_pct'),
                'post_holding_pct': fact.get('post_holding_pct'),
                'statutory_disclosure': True, 'allegation_of_unlawful_insider_trading': False,
                'insider_history': hist,
            },
            risks=['Statutory SEBI PIT disclosure of a legal transaction; not an allegation of unlawful insider trading and not a guarantee of future stock performance.'],
        )
        # Exclude non-market ESOP exercises, gifts, transmissions, off-market transfers from immediate alerts
        if mode in ('esop', 'gift_or_transmission', 'off_market', 'allotment'):
            result.update(financial_materiality='low', local_factual_complete=True)
            return decide('digest', f'Non-market SEBI PIT disclosure ({mode}); retained internally.', 'insider_transaction')
        # Open-market / on-market promoter, director, CFO, CEO, MD, KMP purchase or sale
        qualifies_value = bool(val_inr is not None and val_inr >= 500_000)  # >= INR 5 lakh
        qualifies_repeat = bool(repeated and ((val_inr is not None and val_inr >= 200_000) or (shares is not None and shares >= 2000)))
        qualifies_qty_no_val = bool(val_inr is None and is_key_insider and mode == 'open_market' and shares is not None and shares >= 5000)
        if action in ('acquisition', 'disposal') and (mode in ('open_market', 'unspecified')) and is_key_insider and (qualifies_value or qualifies_repeat or qualifies_qty_no_val):
            mat_level = 'high' if ((val_inr and val_inr >= 10_000_000) or (repeated and action == 'acquisition')) else 'moderate'
            why_parts = []
            if mode == 'open_market':
                why_parts.append(f"Open-market {action} by {fact.get('person_role') or 'company insider'}")
            else:
                why_parts.append(f"Disclosed {action} by {fact.get('person_role') or 'company insider'}")
            if repeated:
                cnt = hist.get('same_person_90d_count', 2)
                tot_sh = hist.get('same_person_90d_shares')
                why_parts.append(f"repeated activity ({cnt} filings in 90d" + (f", {tot_sh:,} shares cumulative)" if tot_sh else ")"))
            result.update(preliminary=True, local_factual_complete=True, financial_materiality=mat_level,
                          why_it_matters='; '.join(why_parts) + '.')
            return decide('deliver', f'Locally verified statutory SEBI PIT {action} by {fact.get("person_role") or "insider"} delivered immediately.', 'insider_transaction')
        result.update(financial_materiality='low', local_factual_complete=True)
        return decide('digest', 'SEBI PIT disclosure below immediate materiality threshold; retained for insider history tracking.', 'insider_transaction')
    # Immediate factual delivery for SEBI SAST Reg 29(1)/(2) & Promoter Pledge Reg 31(1)/(2)
    if not analysis and (fact or {}).get('category') in ('SAST shareholding disclosure', 'Promoter pledge disclosure') and event['provider'] in ('nse', 'bse', 'nse_sast') and issuer.get('ticker'):
        action = fact.get('transaction_action') or 'unknown'
        mode = fact.get('transaction_mode') or 'unspecified'
        pct = fact.get('pct_change')
        promoter = bool(fact.get('is_promoter'))
        ev_t = 'promoter_pledge' if fact['category'] == 'Promoter pledge disclosure' else 'sast_shareholding'
        result.update(
            event_type=ev_t,
            novelty='statutory_sast_disclosure',
            direction='potentially_positive' if action in ('acquisition', 'pledge_release') else 'potentially_negative' if action in ('disposal', 'pledge_invocation', 'pledge_creation') else 'uncertain',
            what_happened=fact.get('summary') or '',
            evidence=[{'source_id': pack['source_id'], 'quote': fact['source_quote']}],
            insider_details={
                'person_name': fact.get('person_name'),
                'person_role': fact.get('person_role') or ('Promoter' if promoter else 'Substantial Shareholder'),
                'action': action, 'mode': mode, 'shares': fact.get('shares'),
                'pct_change': pct,
                'existing_pledge_shares': fact.get('existing_pledge_shares'),
                'pre_encumbered_pct': fact.get('pre_encumbered_pct'),
                'post_encumbered_pct': fact.get('post_encumbered_pct'),
                'lender_name': fact.get('lender_name'),
                'pledge_reason': fact.get('pledge_reason'),
                'pre_holding_pct': fact.get('pre_holding_pct'),
                'post_holding_pct': fact.get('post_holding_pct'),
                'tx_date': fact.get('transaction_date'),
                'statutory_disclosure': True, 'allegation_of_unlawful_insider_trading': False,
                'insider_history': fact.get('insider_history') or {},
            },
            risks=['Statutory SEBI SAST disclosure of a shareholding change; does not by itself establish operational performance.'],
        )
        if mode in ('inter_se', 'preferential_or_allotment'):
            result.update(financial_materiality='low', local_factual_complete=True)
            return decide('digest', f'Non-open-market SAST disclosure ({mode}); retained internally.', ev_t)
        if ev_t == 'promoter_pledge':
            # Strict materiality: verified invocation OR >= 1.0% total equity change (0.01% additions go to digest!)
            if action == 'pledge_invocation' or (pct is not None and pct >= 1.0):
                result.update(
                    preliminary=True, local_factual_complete=True,
                    financial_materiality='high' if (action == 'pledge_invocation' or (pct and pct >= 5.0)) else 'moderate',
                    why_it_matters=f'Promoter pledge {action.replace("pledge_", "")} disclosed under SEBI SAST Regulation 31.',
                )
                return decide('deliver', f'Locally verified material promoter pledge {action.replace("pledge_", "")}.', ev_t)
            result.update(financial_materiality='low', local_factual_complete=True)
            return decide('digest', f'Minor promoter pledge {action.replace("pledge_", "")} ({pct if pct is not None else "unknown"}% equity); retained internally.', ev_t)
        if ev_t == 'sast_shareholding' and mode == 'open_market' and action in ('acquisition', 'disposal') and pct and pct >= 0.5:
            mat_level = 'high' if (pct >= 2.0 or (promoter and pct >= 1.0)) else 'moderate'
            result.update(preliminary=True, local_factual_complete=True, financial_materiality=mat_level,
                          why_it_matters=f'Open-market {action} of {pct:.2f}% equity disclosed under SEBI SAST Regulation 29.')
            return decide('deliver', f'Locally verified open-market SAST {action} ({pct:.2f}%).', ev_t)
        result.update(financial_materiality='low', local_factual_complete=True)
        return decide('digest', 'SAST shareholding disclosure below immediate alert threshold; retained internally.', ev_t)
    # Immediate factual delivery for Commercial Production / Plant Commissioning / Capacity Expansion
    if not analysis and (fact or {}).get('category') == 'Commercial production disclosure' and event['provider'] in ('nse', 'bse') and issuer.get('ticker'):
        cap = fact.get('capacity_change')
        ev_t = 'capacity_expansion' if (cap and cap.get('before') is not None and cap.get('after') is not None) else 'commercial_production'
        result.update(
            preliminary=True, local_factual_complete=True, direction='potentially_positive',
            novelty='commercial_production_commenced', financial_materiality='moderate',
            capacity_change=cap,
            what_happened=fact.get('summary') or fact.get('source_quote') or '',
            why_it_matters='Commencement of commercial production or new facility commissioning expands operating capacity.',
            risks=['Capacity utilization ramp-up, margins and demand realization remain to be seen.'],
            evidence=[{'source_id': pack['source_id'], 'quote': fact['source_quote']}],
        )
        return decide('deliver', 'Locally verified commencement of commercial production / capacity commissioning.', ev_t)
    # Immediate factual delivery for Confirmed Active Regulatory Restriction (USFDA, import alert, licence cancellation, debarment)
    if not analysis and (fact or {}).get('category') == 'Regulatory restriction disclosure' and event['provider'] in ('nse', 'bse', 'rbi') and issuer.get('ticker'):
        result.update(
            preliminary=True, local_factual_complete=True, direction='potentially_negative',
            novelty='active_regulatory_restriction', financial_materiality='high',
            what_happened=fact.get('source_quote') or fact.get('summary') or '',
            why_it_matters='Binding regulatory restrictions, import alerts or licence revocations can directly impact operations.',
            risks=['Exact revenue exposure, remediation timeline and appeal status require follow-up review.'],
            evidence=[{'source_id': pack['source_id'], 'quote': fact['source_quote']}],
        )
        return decide('deliver', 'Locally verified active regulatory/operational restriction.', 'operational_restriction')
    # Immediate factual delivery for Confirmed CEO/MD/CFO/Auditor Resignation or Fraud
    if not analysis and (fact or {}).get('category') == 'Governance or auditor disclosure' and event['provider'] in ('nse', 'bse') and issuer.get('ticker'):
        result.update(
            preliminary=True, local_factual_complete=True, direction='potentially_negative',
            novelty='material_governance_event', financial_materiality='high',
            what_happened=fact.get('summary') or fact.get('source_quote') or '',
            why_it_matters='Key executive/auditor exit or governance/fraud disclosure is a material corporate risk signal.',
            risks=['Transition plan, stated resignation reason and financial impact require detailed inspection.'],
            evidence=[{'source_id': pack['source_id'], 'quote': fact['source_quote']}],
        )
        return decide('deliver', 'Locally verified key leadership/auditor exit or governance disclosure.', 'governance_exit')
    # Immediate factual delivery for Approved Buyback / Delisting
    if not analysis and (fact or {}).get('category') == 'Capital allocation disclosure' and event['provider'] in ('nse', 'bse') and issuer.get('ticker'):
        result.update(
            preliminary=True, local_factual_complete=True, direction='mixed',
            novelty='approved_capital_allocation', financial_materiality='moderate',
            what_happened=fact.get('source_quote') or fact.get('summary') or '',
            why_it_matters='Board-approved buyback or delisting directly alters capital structure and minority shareholder terms.',
            risks=['Offer price, acceptance ratio and regulatory/shareholder approvals remain key variables.'],
            evidence=[{'source_id': pack['source_id'], 'quote': fact['source_quote']}],
        )
        return decide('deliver', 'Locally verified board-approved buyback/delisting disclosure.', 'capital_allocation')
    # Local factual delivery for confirmed definitive controlling/material acquisitions (excluding internal step-down transfers)
    if (not analysis and (fact or {}).get('category') == 'Acquisition disclosure'
            and event['provider'] in ('nse','bse') and issuer.get('ticker')
            and not re.search(r'step.down subsidiar|wholly owned subsidiar.{0,40}internal|inter.?se transfer|proposed|intends to|exploring|non[- ]binding', cover, re.I)):
        controlling = bool(re.search(r'\b(?:100\s*%|wholly[- ]owned|controlling\s+stake|majority\s+stake|(?:5[1-9]|[6-9]\d)\s*%)\b', cover, re.I))
        deal_cr = fact.get('deal_value_cr')
        if deal_cr is None:
            deal_amts = [float(m[0].replace(',','')) for m in re.findall(r'(?:₹|INR|Rs\.?)\s*([\d,]+(?:\.\d+)?)\s*(crores?|cr)\b', cover, re.I)]
            deal_cr = deal_amts[0] if len(set(deal_amts)) == 1 else None
        usd_amts = [fact['foreign_deal_amount']['raw']] if fact.get('foreign_deal_amount') else re.findall(r'(?:USD|US\$|\$)\s*[\d,]+(?:\.\d+)?\s*(?:million|mn|billion|bn)?\b', cover, re.I)
        fc = financial_context or {}
        rev = fc.get('annual_revenue_cr')
        scale_sig = bool((deal_cr and rev and (100 * deal_cr / rev >= 5.0)) or (deal_cr and deal_cr >= 25.0))
        raw_summary = (fact.get('summary') or '').strip()
        has_concrete_summary = bool(raw_summary and raw_summary.lower() != 'the company published an acquisition-related disclosure.')
        has_disclosed_value = bool(deal_cr is not None or usd_amts)
        if (controlling or scale_sig) and (has_disclosed_value or (controlling and has_concrete_summary)):
            result.update(
                preliminary=True, local_factual_complete=True, direction='mixed',
                novelty='definitive_acquisition_disclosure',
                financial_materiality='high' if ((deal_cr and rev and 100*deal_cr/rev >= 15.0) or (deal_cr and deal_cr >= 250.0)) else 'moderate',
                what_happened=fact.get('summary') or 'The issuer disclosed a definitive acquisition or controlling stake transaction.',
                why_it_matters=(f'Disclosed consideration INR {deal_cr:,.2f} Cr' + (f' ({100*deal_cr/rev:.1f}% of consolidated annual revenue). ' if rev else '. ')) if deal_cr else 'Controlling acquisition changes business mix and capital allocation.',
                risks=['Integration execution, valuation multiple, funding structure and target profitability remain to be evaluated.'],
                evidence=[{'source_id': pack['source_id'], 'quote': fact['source_quote']}],
            )
            return decide('deliver', 'Locally verified definitive controlling/material acquisition delivered immediately.', 'acquisition_disclosure')
    # Local factual delivery for confirmed financial results with unambiguous large YoY revenue/profit move
    if (not analysis and (fact or {}).get('category') == 'Financial results disclosure'
            and event['provider'] in ('nse','bse') and issuer.get('ticker')
            and not re.search(r'to consider|notice of.*board meeting|scheduled|resubmi|clarification', cover, re.I)):
        yoy = re.search(r'\b(revenue|income from operations|net profit|pat|ebitda)\b.{0,45}\b(grew|rose|jumped|increased|surged|up|fell|declined|dropped|decreased|down)\b.{0,20}\b(\d{2,3}(?:\.\d+)?)\s*%\s*(?:y-?o-?y|year[- ]on[- ]year)', cover, re.I)
        if yoy and float(yoy.group(3)) >= 25.0:
            up = yoy.group(2).lower() in ('grew', 'rose', 'jumped', 'increased', 'surged', 'up')
            result.update(
                preliminary=True, local_factual_complete=True,
                direction='potentially_positive' if up else 'potentially_negative',
                novelty='reported_financial_results',
                financial_materiality='high' if float(yoy.group(3)) >= 40.0 else 'moderate',
                what_happened=f'Official financial results report {yoy.group(1)} {yoy.group(2)} {yoy.group(3)}% YoY.',
                why_it_matters='Material year-on-year financial performance change reported in official results. Factual disclosure verified locally; not a market prediction.',
                risks=['One-off items, margins, cash flows and forward guidance require full statement inspection.'],
                evidence=[{'source_id': pack['source_id'], 'quote': fact['source_quote']}],
            )
            return decide('deliver', f'Locally verified financial results ({yoy.group(1)} {yoy.group(2)} {yoy.group(3)}% YoY); no generative LLM required.', 'financial_results')
    # High-impact national policy can clear a fast gate with a concrete original
    # change; generic policy words, MPC minutes, individual-bank boilerplate and proposals cannot.
    if (event['provider'] == 'rbi' and re.search(r'monetary policy|repo rate|policy rate', header, re.I)
            and not re.search(r'\bminutes\b', header + ' ' + first[:300], re.I)):
        change = re.search(r'(?:reduce[ds]?|increase[ds]?|cut|raise[ds]?).{0,70}(?:repo rate|policy rate).{0,130}(?:basis points|per cent|%)', first, re.I)
        if change:
            result.update(novelty='explicit_rate_change', direction='mixed', financial_materiality='systemic_rate_change_company_impact_unknown',
                what_happened='RBI announced a change in its policy interest rate.',
                why_it_matters='A policy-rate change can affect borrowing costs, asset yields and funding costs across the economy.',
                risks=['Company effects depend on repricing, funding mix and prior expectations.'])
            return decide('deliver', 'Explicit national policy-rate change; no company-specific earnings or stock reaction is inferred.', 'monetary_policy_change', re.escape(change[0]))
    if analysis:
        development_text=(analysis.get('development') or {}).get('economic_development','')
        cited_ids=re.findall(r'prospective-source-[a-f0-9]+',development_text)
        if any(sid!=pack['source_id'] for sid in cited_ids):
            result.update(novelty='cross_source_summary_conflict',direction='uncertain')
            return decide('investigate','Current development summary mixes other filings; reconcile original-source facts before delivery.','source_scope_conflict')
        if analysis.get('development',{}).get('status') not in ('final_rule','implementation','reported_development'):
            result['reason']='Ambiguous, proposed or irrelevant development lacks established incremental significance.'
            return result
        hypotheses = analysis.get('reasoning', {}).get('hypotheses', [])
        # Headlines are not company names. Resolve exact, source-cited direct
        # company mentions to directory identities before formatting the alert.
        if not issuer.get('ticker'):
            from .product import resolve_identity
            hids={h['company_id'] for h in hypotheses};matches={}
            for mention in analysis.get('news_company_mentions',[]):
                if mention.get('connection')!='direct':continue
                name=mention.get('company_name','')
                resolved=resolve_identity({'title':name,'company_name':name})
                if resolved and resolved.get('ticker') in hids:matches[resolved['isin']]=resolved
            if len(matches)==1:
                resolved=next(iter(matches.values()))
                issuer={**resolved,'company_id':resolved['ticker']};result['issuer']=issuer
        known_listed={c['id'] for c in json.loads((bi.ROOT/'research/universe.json').read_text())['companies']} | {'icici_bank','lic_housing_finance'}
        if issuer.get('ticker') and issuer.get('status') in ('official_security_directory','exact_research_universe','official_filing_symbol'):
            known_listed.add(issuer['ticker'])
        from . import product
        if product.DB.exists():
            with store.connect(product.DB,readonly=True) as db:
                known_listed.update(r[0] for r in db.execute("SELECT ticker FROM securities WHERE status='current'"))
        # Filter to verified listed securities rather than blocking the ENTIRE analysis when one mention is unlisted!
        unresolved=[h['company_id'] for h in hypotheses if h['company_id'] not in known_listed]
        if unresolved:
            hypotheses=[h for h in hypotheses if h['company_id'] in known_listed]
            result['excluded_unlisted_hypotheses']=unresolved
            if not hypotheses:
                result['reason']='Resolve listed security identities before sending company-specific indirect hypotheses.'
                result['unknowns']=['Unresolved security mapping: '+', '.join(unresolved)]
                return result
        review = analysis.get('financial_review') or {}
        retrieval = analysis.get('retrieval', {})
        if hypotheses and analysis.get('financial_review_status') == 'completed' and not review.get('unsupported_or_overstated_claims'):
            active_hypotheses = [h for h in hypotheses if h['direction'] not in ('negligible', 'undetermined')]
            if active_hypotheses:
                h0 = active_hypotheses[0]
                mat = h0.get('materiality', 'undetermined')
                directions = {h['direction'] for h in active_hypotheses}
                resolved_dir = next(iter(directions)) if len(directions) == 1 else 'mixed'
                financial_unknowns=['Current financial context incomplete: '+compact(str(gap))[:180] for gap in retrieval.get('financial_freshness_gaps',[])]
                dev_text = compact(analysis['development'].get('economic_development', ''))
                watch_blob = compact(' '.join([
                    h0.get('mechanism', ''),
                    ' '.join(h0.get('counterarguments') or []),
                    ' '.join(h0.get('unknowns') or []),
                    str(h0.get('materiality_basis') or ''),
                ]))
                # Post-investigation quality gate 1: Reject truncated/incomplete monetary quotes (e.g., "...Purchase Order is Rs.")
                truncated_currency = bool(re.search(r'(?:Rs\.?|INR|₹|USD)\s*\.?\s*$', dev_text))
                if truncated_currency:
                    result.update(direction=resolved_dir, novelty='incomplete_extraction',
                        financial_materiality='undetermined', what_happened=dev_text,
                        risks=['Extracted monetary quote is truncated/missing the actual value; blocked from Telegram delivery.'])
                    return decide('digest', 'Incomplete or truncated financial figure in extracted summary (e.g. missing order value).',
                                  'incomplete_financial_extraction', significance='undetermined', urgency='digest',
                                  evidence_quality='official_source_incomplete_text')
                # Post-investigation quality gate 2: Never deliver alerts whose own analysis/critique concludes negligible or immaterial impact
                self_immaterial = bool(
                    mat in ('negligible', 'low')
                    or re.search(r'\b(?:is\s+negligible|negligible\s+(?:relative|impact|effect)|immaterial|not\s+materially\s+impact|relatively\s+small|minimal\s+financial\s+impact|insignificant\s+impact)\b', watch_blob, re.I)
                )
                if self_immaterial:
                    result.update(direction=resolved_dir, novelty='low_materiality_development',
                        financial_materiality='negligible' if 'negligible' in watch_blob.lower() else 'low',
                        what_happened=dev_text, why_it_matters=h0['mechanism'],
                        risks=h0['counterarguments'], unknowns=h0.get('unknowns', [])+financial_unknowns)
                    return decide('digest', 'Post-investigation importance gate suppressed low/negligible financial materiality development.',
                                  'immaterial_corporate_development', significance='negligible' if 'negligible' in watch_blob.lower() else 'low',
                                  urgency='digest')
                # Post-investigation quality gate 3: PIB/RBI indirect catalysts require genuine policy/economic impact (not routine execution milestones)
                if event['provider'] in ('pib', 'rbi') and not re.search(r'penalty|extension', header, re.I):
                    policy_or_material = (
                        mat in ('high', 'moderate')
                        or bool(re.search(r'\b(?:policy|repo\s+rate|tariff|duty|safeguard|anti[- ]dumping|cabinet\s+approv|outlay|scheme|pli|subsidy|export\s+(?:ban|duty|restrict)|import\s+(?:ban|duty|restrict)|budget|auction|gst|rbi\s+direction)\b', classification_text, re.I))
                    )
                    if not policy_or_material:
                        result.update(direction=resolved_dir, novelty='non_policy_government_release',
                            financial_materiality='low', what_happened=dev_text, why_it_matters=h0['mechanism'],
                            risks=h0['counterarguments'])
                        return decide('digest', 'Government press release lacks established policy shift or material new economic catalyst.',
                                      'routine_government_release', significance='low', urgency='digest')
                    result.update(direction='mixed' if len(directions) > 1 else resolved_dir,
                        novelty='source_supported_development',
                        financial_materiality=mat,
                        what_happened=dev_text,
                        why_it_matters=h0['mechanism'], risks=h0['counterarguments'],
                        evidence=analysis['development']['evidence'],unknowns=h0.get('unknowns',[])+financial_unknowns)
                    return decide('deliver', 'Source-connected indirect mechanism passed automated critique; conditional exposure, no quantified materiality.', 'indirect_economic_catalyst',
                                  significance=mat if mat in ('high', 'moderate') else 'moderate')
                # Allow NSE/BSE and reputable non-order corporate developments to qualify when event-specific significance holds.
                # IMPORTANT: use word boundaries (\bclos(?:ure|ing)\b) so "disclosure" NEVER triggers business_closure_restructuring!
                is_order_or_po = bool(re.search(r'\b(?:purchase\s+order|work\s+order|letter\s+of\s+award|letter\s+of\s+acceptance|contract\s+award|order\s+(?:win|received|secured|bagged))\b', classification_text + ' ' + dev_text, re.I))
                is_real_closure = bool(re.search(r'\b(?:plant|factory|unit|business|operations?|division)\s+(?:closure|closing|shutdown|discontinu\w*)\b|\b(?:closure|closing|discontinu\w*)\s+of\s+(?:plant|factory|unit|business|operations?|division)\b|\b(?:corporate|debt)\s+restructuring\b', classification_text, re.I))
                # For purchase orders / contracts without verified amount or high/moderate materiality, do not deliver unquantified minor POs
                if is_order_or_po:
                    has_numeric_amt = bool(re.search(r'(?:Rs\.?|INR|₹|USD|\$)\s*\d[\d,]*(?:\.\d+)?|\b\d[\d,]*(?:\.\d+)?\s*(?:crores?|cr\b|lakhs?|million|billion)\b', dev_text + ' ' + watch_blob, re.I))
                    if not has_numeric_amt and mat not in ('high', 'moderate'):
                        result.update(direction=resolved_dir, novelty='unquantified_contract',
                            financial_materiality='undetermined', what_happened=dev_text,
                            why_it_matters=h0['mechanism'], risks=['Order value is missing or unquantified; withheld from broad alert.'])
                        return decide('digest', 'Order/purchase-order disclosure lacks a verified numeric order value or established materiality.',
                                      'contract_development', significance='undetermined', urgency='digest',
                                      evidence_quality='official_source_unquantified')
                # Open-ended qualification: ANY completed, critique-passed economic investigation
                # (even for unseen event types outside hardcoded categories!) qualifies for delivery/shadow review.
                open_ended_material = (
                    mat in ('high', 'moderate')
                    or bool((h0.get('mechanism') or '').strip() and len(h0.get('mechanism', '').strip()) >= 35
                            and not re.search(r'\b(?:no\s+material|immaterial|negligible|minimal\s+impact)\b', watch_blob, re.I))
                )
                corporate_material = (
                    open_ended_material
                    or result['event_type'] in ('operational_restriction', 'insolvency_or_debt_event', 'concession_acquisition')
                    or is_real_closure
                )
                if corporate_material and not re.search(r'extension', header, re.I):
                    from .alert_quality import detect_filing_contradictions, extract_loan_agreements
                    raw_blob = dev_text + '\n' + text[:12000]
                    loans = extract_loan_agreements(raw_blob)
                    contradictions = detect_filing_contradictions(raw_blob)
                    is_loan = bool(loans) or bool(re.search(r'\binter[- ]corporate\s+loan\b', classification_text + ' ' + dev_text, re.I))
                    ev_type = result['event_type'] if result['event_type'] != 'unclassified' else (
                        'inter_corporate_loan' if is_loan
                        else 'contract_development' if is_order_or_po
                        else 'earnings_update' if re.search(r'financial results|quarterly results|earnings|net profit', classification_text, re.I)
                        else 'acquisition_disclosure' if re.search(r'acquisit|merger|demerger', classification_text, re.I) and not routine_trademark
                        else 'funding_cost_change' if re.search(r'fixed deposits|deposit rates|funding costs', classification_text, re.I)
                        else 'capital_return_consideration' if re.search(r'buy[ -]?back|capital reduction', classification_text, re.I)
                        else 'debt_redemption' if routine_ncd_redemption
                        else 'business_closure_restructuring' if is_real_closure
                        else 'material_corporate_development'
                    )
                    # Unverified denominator guard: NEVER claim 'high' materiality or 'in excess of annual revenue'
                    # when no sourced annual_revenue_cr exists in financial_context!
                    fc_here = financial_context or {}
                    has_rev_denom = bool(fc_here.get('annual_revenue_cr'))
                    clean_risks = list(h0['counterarguments'])
                    if not has_rev_denom:
                        clean_risks = [
                            r for r in clean_risks
                            if not re.search(r'\bin\s+excess\s+of\s+annual\s+revenue\b|\bexceeds?\s+annual\s+revenue\b', r, re.I)
                        ]
                        if not clean_risks:
                            clean_risks = ['Financial significance relative to cash balance and annual revenue requires verified financial statements.']
                        if mat == 'high' and ev_type not in ('operational_restriction', 'insolvency_or_debt_event'):
                            mat = 'undetermined'
                            financial_unknowns.append('Annual revenue / cash balance denominator unavailable; materiality marked under review.')
                    if contradictions:
                        for c in contradictions[:2]:
                            clean_risks.insert(0, c['summary'])
                        if mat == 'high':
                            mat = 'undetermined'
                    why_text = h0['mechanism']
                    if is_loan and loans:
                        total_loan_cr = sum(a['amount_cr'] for a in loans if a.get('amount_cr'))
                        loan_bits = ['Interest income if drawn and repaid as agreed']
                        if any(a.get('security') == 'unsecured' for a in loans):
                            loan_bits.append('unsecured credit/repayment exposure')
                        if any(a.get('equity_conversion_option') for a in loans):
                            loan_bits.append('potential equity conversion changing debt into illiquid private equity')
                        if any(a.get('related_party_or_subsidiary') for a in loans):
                            loan_bits.append('intra-group subsidiary capital allocation')
                        if len(loans) > 1 and total_loan_cr:
                            why_text = f"Combined commitment up to ₹{total_loan_cr:,.2f} Cr across {len(loans)} loan agreements: " + '; '.join(loan_bits) + '.'
                        elif why_text and _is_repetitive(why_text, dev_text, issuer['name']):
                            why_text = 'Key economics: ' + '; '.join(loan_bits) + '.'
                    result.update(direction=resolved_dir, novelty='source_supported_development',
                        financial_materiality=mat if mat != 'undetermined' else 'undetermined',
                        what_happened=dev_text,
                        why_it_matters=why_text, risks=clean_risks,
                        unknowns=h0.get('unknowns', [])+financial_unknowns,
                        evidence=analysis['development']['evidence'],
                        loan_agreements=loans,
                        filing_contradictions=contradictions)
                    return decide('deliver', f'Source-supported {ev_type.replace("_", " ")} passed automated financial critique and event-specific significance checks.', ev_type,
                                  significance=mat if mat in ('high', 'moderate') else 'moderate')
        result['reason'] = 'Completed reasoning does not establish notification importance, current exposure or incremental economics.'
    return result


def direction_badge(direction):
    if direction in ('positive','potentially_positive'):
        return '🟢'
    if direction in ('negative','potentially_negative'):
        return '🔴'
    if direction=='mixed':
        return '🟡'
    return '⚪'


def evaluator_names(path, analysis):
    fields={'classification_call_id':'Classification','reasoning_call_id':'Analysis','financial_review_call_id':'Review'}
    calls={role:analysis[field] for field,role in fields.items() if analysis.get(field)}
    if not calls:
        return []
    placeholders=','.join('?' for _ in calls)
    with store.connect(path,readonly=True) as db:
        rows={row['id']:row for row in db.execute(
            f'SELECT id,model,payload FROM research_generative_calls WHERE id IN ({placeholders})',tuple(calls.values()))}
    names={}
    for role,call_id in calls.items():
        row=rows.get(call_id)
        if not row:
            continue
        record=json.loads(row['payload'])
        model=row['model']
        prefix,separator,name=model.partition(':')
        if not separator:
            name=model
        if prefix=='groq' or record.get('provider')=='groq':
            label=f'Groq {name}'
        elif prefix=='gemini-premium' or record.get('credential_slot')=='premium':
            label=f'{name} via Google (key 3)'
        elif prefix=='gemini-secondary' or record.get('credential_slot')=='secondary':
            label=f'{name} via Google (key 2)'
        else:
            label=f'{name} via Google'
        names.setdefault(label,[]).append(role)
    return [f'{"/".join(roles)}: {name}' for name,roles in names.items()]


def substantive_words(value, issuer):
    filler={'the','and','for','company','total','consideration','through','involving','via','from','reported'}
    value=value.casefold().replace(issuer.casefold(),'') if issuer else value.casefold()
    return set(re.findall(r'[a-z0-9]{2,}',value))-filler-{'in','of','on','by','an','as','to','at','it'}


def _is_repetitive(candidate, summary, issuer_name):
    cand_w = substantive_words(candidate, issuer_name)
    sum_w = substantive_words(summary, issuer_name)
    if not cand_w:
        return True
    if not sum_w:
        return False
    shared = len(cand_w & sum_w)
    return cand_w <= sum_w or (shared / len(cand_w) >= 0.50) or (shared / len(sum_w) >= 0.45)


def render(event, assessment, fact=None, analysis=None, *, evaluators=()):
    """Telegram HTML, escaped complete sentences; never slices mid-sentence or mid-tag."""
    from .telegram_formatter import render_equity_alert
    assessment = dict(assessment)
    withheld = assessment['decision'] != 'deliver'
    review = (analysis or {}).get('financial_review') or {}
    hypotheses = (analysis or {}).get('reasoning', {}).get('hypotheses', [])
    if withheld and hypotheses and analysis.get('financial_review_status') == 'completed' and not review.get('unsupported_or_overstated_claims'):
        h = hypotheses[0]
        assessment.update(
            what_happened=analysis['development']['economic_development'],
            why_it_matters=h['mechanism'],
            risks=h['counterarguments'],
            unknowns=h['unknowns'],
            direction=h['direction'],
        )
    return render_equity_alert(event, assessment, fact, analysis)
