"""Selective, source-bound notification decisions. No numeric importance scores.

Acquisition, research eligibility and phone-notification eligibility are separate.
All policy thresholds are preferences, not empirically validated predictors.
"""
import html
import json
import re
from datetime import datetime, timezone
from urllib.parse import urlparse

from . import business_intelligence as bi, research_store as store
from .notification_time import filing_publication_line
from .public_research import utc

VERSION = 'economic-importance-v5'
# Saved preference names remain compatible. None defines a financial ratio cutoff.
PREFERENCES = {'highly_selective': None, 'balanced': None, 'broad_research': None}


def compact(value):
    return ' '.join((value or '').split())


def normalize(value):
    return re.sub(r'[^a-z0-9]', '', value.lower().replace('limited', '').replace('ltd', ''))


def identity(event, pack):
    """Exact issuer name or explicit security code; never fuzzy company matching."""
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


def context(path, company_id, cutoff):
    """Point-in-time, same-scope official revenue with exact numeric source span.

Source extraction remains provisional; a denominator is never invented or silently
borrowed from a similarly named company. Conflicting latest values defer delivery.
"""
    if not company_id or not cutoff:
        return {}
    with store.connect(path, readonly=True) as db:
        rows = [json.loads(r[0]) for r in db.execute(
            "SELECT payload FROM research_facts WHERE company=? AND metric='annual_revenue_cr'", (company_id,))]
    eligible = []
    for f in rows:
        if not f.get('public_at') or not f.get('period_end') or not f.get('source_id'):
            continue
        try:
            public=utc(f['public_at']);event_at=utc(cutoff);period=datetime.fromisoformat(f['period_end']).date()
        except (TypeError,ValueError):
            continue
        if public > event_at or (event_at-public).days > 450 or period > public.date():
            continue
        if (event_at.date()-period).days > 630 or f.get('basis') != 'consolidated':
            continue
        value = f.get('value'); quote = f.get('evidence', '')
        if not isinstance(value, (int, float)) or value <= 0 or f.get('unit') != 'INR_crore':
            continue
        if f.get('extraction_method') in ('official_nse_xbrl_deterministic', 'official_nse_ixbrl_deterministic'):
            try:
                for sid in (f.get('component_source_ids') or [f['source_id']]):
                    bi.read_source(path, sid)
            except (ValueError, OSError):
                continue
            eligible.append(f)
            continue
        try:
            source = bi.read_source(path, f['source_id'])
            pack = bi.source_pack(source, f['public_at'], max_pages=20, max_chars=65000, focus=quote)
        except (ValueError, OSError):
            continue
        if compact(quote).casefold() not in compact(' '.join(p['text'] for p in pack['pages'])).casefold():
            continue
        amounts = [float(n.replace(',', '')) for n in re.findall(r'(?:Rs\.?|INR|₹)\s*([\d,]+(?:\.\d+)?)\s*(?:cr|crore)', quote, re.I)]
        if value not in amounts:
            continue
        eligible.append(f)
    if not eligible:
        return {}
    newest = max(f['period_end'] for f in eligible)
    latest = [f for f in eligible if f['period_end'] == newest]
    if len({f['value'] for f in latest}) != 1:
        return {'conflict': 'Conflicting latest consolidated annual revenue'}
    f = max(latest, key=lambda v: utc(v['public_at']))
    return {'annual_revenue_cr': f['value'], 'revenue_evidence': f,
            'scope': 'consolidated', 'verification': 'source_span_checked_provisional_not_independent'}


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

    # Cover letter and feed describe THIS publication. Old results/acquisitions
    # appended as annexures must not be treated as new developments today.
    cover = header+' '+first
    classification_text=header+' '+compact((analysis or {}).get('development',{}).get('title','')+' '+(analysis or {}).get('development',{}).get('economic_development','')) if analysis else cover
    try:
        from . import local_sentiment
        result['sentiment_feature'] = local_sentiment.score_sentiment(classification_text)
    except Exception:
        pass
    # Director eligibility affirmations contain 'not debarred' in both prose
    # and XBRL tag names. They describe a person, not a business restriction.
    appointment = re.search(r'appointment of (?:a |an )?(?:director|independent director)|TypeOfChange[^\n]{0,90}: Appointment', cover, re.I)
    if appointment and not analysis:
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
        result['direction'] = 'negative'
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
    if re.search(r'\b(?:ibc|nclat|nclt|insolvency|cirp|resolution professional|winding up)\b', classification_text, re.I) and not re.search(r'wholly[\s-]+owned subsidiar', classification_text, re.I):
        result.update(direction='potentially_negative', event_type='insolvency_or_debt_event', novelty='solvency_proceeding_update',
            what_happened='The official filing discloses insolvency or debt-resolution proceedings.',
            why_it_matters='Insolvency proceedings affect solvency, creditor claims, and equity continuity.')
        if not analysis:
            if (event['provider'] in ('nse','bse') and issuer.get('ticker')
                    and re.search(r'\b(?:admitted|commencement of cirp|corporate insolvency resolution process|default(?:ed)? in (?:re)?payment|unable to pay)\b', cover, re.I)
                    and not re.search(r'\b(?:no default|not in default|dismissed|withdrawn|stayed|settled)\b', cover, re.I)):
                result.update(preliminary=True, local_factual_complete=True, financial_materiality='high',
                    why_it_matters='Confirmed insolvency admission or payment default directly affects solvency and equity value. Factual disclosure verified locally; not a market prediction.',
                    risks=['Resolution plan terms, stay orders and creditor recovery outcomes remain uncertain.'])
                return decide('deliver', 'Locally verified insolvency/default disclosure on listed issuer; no generative LLM required.',
                              'insolvency_or_debt_event', r'.{0,50}(?:admitted|cirp|insolvency|default).{0,150}')
            return decide('investigate', 'Insolvency proceeding identified; verify claim size, debtor/creditor role, and order text.',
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
    routine_trademark=bool(re.search(r'grant of trademark|trademark registration|trademark.{0,25}granted', header+' '+cover[:600], re.I)) and not re.search(r'acquisit.{0,45}(?:company|business|stake|equity|shares|entity|subsidiar|brand)', header, re.I)
    routine_ncd_redemption=bool(re.search(r'(?:redemption|repayment|maturity|confirmation of redemption/?payment of interest|certificate of interest payment|timely payment of interest).{0,60}(?:ncd|non[- ]convertible debenture|debenture|commercial paper|interest|principal)|(?:ncd|non[- ]convertible debenture|debenture).{0,60}(?:redemption|matured|maturity)', header+' '+cover[:600], re.I)) and not re.search(r'\b(?:default|delay in payment|unable to pay|insolvency|ibc|restructur\w*\s+of\s+debt)\b', classification_text, re.I)
    routine_compliance=bool(re.search(r'regulation\s+(?:29\s*\(\s*[12]\s*\)|31\s*\(\s*[12]\s*\)|10\s*\(\s*6\s*\)|7\s*\(\s*2\s*\)|39\s*\(\s*3\s*\)|57\s*\(\s*1\s*\)|74\s*\(\s*5\s*\))|asset/?liability management statement|reconciliation of share capital|statement of deviation|mutual fund.{0,40}\betf\b|liquid etf|sensex etf|\bnav\s+as\s+on\b|money market operations', header+' '+cover[:500], re.I)) and not re.search(r'\b(?:default|delay in payment|insolvency|ibc|order\s+(?:win|award|secured|received)|acquisit|buy[ -]?back|delisting|warning letter|import alert)\b', classification_text, re.I)
    if routine_trademark or routine_ncd_redemption or routine_compliance or (re.search(r'board meeting|employee.*allot|esop|exchange correspondence|trading window|newspaper publication', header, re.I) and not material_cover and not re.search(r'financial results|acquisition|dividend|buy[ -]?back|delisting|capital reduction|outcome.{0,35}board\s+meeting|order.*(?:won|secured)|default|licen[cs]e.*cancel', header, re.I)):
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
    # Financial importance is event-specific: order/revenue is used only for orders.
    if (fact or {}).get('category') in ('Confirmed order disclosure', 'Contract cancellation disclosure'):
        result.update(event_type='order_win' if 'Confirmed' in fact['category'] else 'order_cancellation', novelty='apparently_new')
        if re.search(r'further to (?:our|the) (?:earlier|previous)|previously (?:announced|disclosed)|already (?:announced|disclosed)', cover, re.I):
            result.update(novelty='incremental_change_unresolved',reason='Prior disclosure referenced; establish incremental order value before notification.')
            return result
        fc = financial_context or {}
        amount = fact.get('order_value_cr'); revenue = fc.get('annual_revenue_cr')
        if not issuer['ticker']:
            result['unknowns'] = ['Listed issuer identity must be resolved.']
            return result
        # Joint ventures, consortium shares and multi-year recognition require a
        # separate economics check, even when an impressive headline value exists.
        if re.search(r'consortium|joint venture|including.*(?:subsidiar|associate)|aggregate.*(?:previous|earlier)', cover, re.I):
            result['unknowns'] = ['Attributable issuer share or incremental group scope remains unresolved.']
            return result
        result['evidence'] = [{'source_id': pack['source_id'], 'quote': fact['source_quote']}]
        if amount and revenue:
            ratio = 100*amount/revenue
            result['order_revenue_ratio_pct'] = ratio
            result['evidence'].append({'source_id': fc['revenue_evidence']['source_id'], 'quote': fc['revenue_evidence']['evidence']})
            result['why_it_matters'] = f'The disclosed order equals {ratio:.1f}% of reported consolidated annual revenue.'
        else:
            result['unknowns'].append('Comparable annual revenue or an unambiguous attributable order value remains unknown; no ratio or earnings impact is assumed.')
            result['why_it_matters'] = 'The development changes the disclosed contract pipeline. Financial magnitude and profitability require further context.'
        result['risks'] = ['Contract profitability, execution timing and payment terms may limit the eventual financial benefit.']
        result['direction'] = 'potentially_positive' if result['event_type'] == 'order_win' else 'potentially_negative'
        # A source-explicit business milestone can justify a bounded preliminary
        # notice without waiting for a revenue denominator or generative research.
        milestone = re.search(r'\b(?:largest(?:[ -]ever)?\s+(?:single\s+)?(?:order|contract)|first\s+(?:ever\s+)?(?:order|contract)\s+in\b)', text, re.I)
        if not analysis and milestone and event['provider'] in ('nse','bse'):
            result.update(preliminary=True, local_factual_complete=True, financial_materiality='issuer_reported_business_milestone_not_earnings_estimate')
            result['why_it_matters'] += ' The issuer describes this as a business milestone; that characterization is not independent verification of profitability.'
            return decide('deliver', 'Confirmed source-explicit business milestone; preliminary facts with financial impact still under research.', result['event_type'])
        if not analysis and event['provider'] in ('nse','bse') and amount and revenue:
            ratio = 100*amount/revenue
            # Event- and scale-aware factual materiality (no single universal % across all company sizes/industries).
            large_cap_material = (revenue >= 10000 and (ratio >= 5.0 or (amount >= 1000 and ratio >= 2.0)))
            mid_small_material = (revenue < 10000 and (ratio >= 10.0 or (result['event_type'] == 'order_cancellation' and ratio >= 5.0)))
            if large_cap_material or mid_small_material:
                mat_level = 'high' if (ratio >= 20.0 or amount >= 1000) else 'moderate'
                result.update(preliminary=True, local_factual_complete=True, financial_materiality=mat_level)
                result['why_it_matters'] += ' Factual corporate disclosure verified locally; not a market prediction or earnings forecast.'
                return decide('deliver', f'Locally verified {result["event_type"]} ({ratio:.1f}% of consolidated annual revenue); no generative LLM required.', result['event_type'])
            if ratio < 1.5 and amount < 50:
                result.update(financial_materiality='low', local_factual_complete=True)
                return decide('digest', f'Small confirmed contract ({ratio:.2f}% of revenue, INR {amount:,.2f} Cr); retained for observation without deep LLM spend.', result['event_type'])
        if not analysis:
            result['reason'] = 'Confirmed contract retained for event-specific economics; no mandatory order/revenue percentage applies.'
            return result
    # Local factual delivery for confirmed definitive controlling acquisitions (excluding internal step-down transfers)
    if (not analysis and (fact or {}).get('category') == 'Acquisition disclosure'
            and event['provider'] in ('nse','bse') and issuer.get('ticker')
            and not re.search(r'step.down subsidiar|wholly owned subsidiar.{0,40}internal|inter.?se transfer|proposed|intends to|exploring|non[- ]binding', cover, re.I)):
        controlling = bool(re.search(r'\b(?:100\s*%|wholly[- ]owned|controlling\s+stake|majority\s+stake|(?:5[1-9]|[6-9]\d)\s*%)\b', cover, re.I))
        deal_amts = [float(m[0].replace(',','')) for m in re.findall(r'(?:₹|INR|Rs\.?)\s*([\d,]+(?:\.\d+)?)\s*(crores?|cr)\b', cover, re.I)]
        usd_amts = re.findall(r'(?:USD|US\$|\$)\s*[\d,]+(?:\.\d+)?\s*(?:million|mn|billion|bn)?\b', cover, re.I)
        fc = financial_context or {}
        rev = fc.get('annual_revenue_cr')
        deal_cr = deal_amts[0] if len(set(deal_amts)) == 1 else None
        scale_sig = bool(deal_cr and rev and (100 * deal_cr / rev >= 5.0))
        raw_summary = (fact.get('summary') or '').strip()
        has_concrete_summary = bool(raw_summary and raw_summary.lower() != 'the company published an acquisition-related disclosure.')
        has_disclosed_value = bool(deal_cr is not None or usd_amts)
        if (controlling or scale_sig) and has_disclosed_value and has_concrete_summary:
            result.update(
                preliminary=True, local_factual_complete=True, direction='mixed',
                novelty='definitive_acquisition_disclosure',
                financial_materiality='high' if (deal_cr and rev and 100*deal_cr/rev >= 15.0) else 'moderate',
                what_happened=fact.get('summary') or 'The issuer disclosed a definitive acquisition or controlling stake transaction.',
                why_it_matters=(f'Disclosed consideration INR {deal_cr:,.2f} Cr ({100*deal_cr/rev:.1f}% of consolidated annual revenue). ' if (deal_cr and rev) else '')
                    + 'Controlling acquisitions change business mix and capital allocation. Factual corporate disclosure verified locally; not a market prediction.',
                risks=['Integration execution, valuation multiple, funding structure and target profitability remain to be evaluated.'],
                evidence=[{'source_id': pack['source_id'], 'quote': fact['source_quote']}],
            )
            return decide('deliver', 'Locally verified definitive controlling/material acquisition; no generative LLM required.', 'acquisition_disclosure')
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
    # change; generic policy words, individual-bank boilerplate and proposals cannot.
    if event['provider'] == 'rbi' and re.search(r'monetary policy|repo rate|policy rate', header, re.I):
        change = re.search(r'(?:reduce[ds]?|increase[ds]?|cut|raise[ds]?).{0,70}(?:repo rate|policy rate).{0,130}(?:basis points|per cent|%)', first, re.I)
        if change:
            result.update(novelty='explicit_rate_change', direction='mixed', financial_materiality='systemic_rate_change_company_impact_unknown',
                what_happened='RBI announced a change in its policy interest rate.',
                why_it_matters='A policy-rate change can affect borrowing costs, asset yields and funding costs across the economy.',
                risks=['Company effects depend on repricing, funding mix and prior expectations.'])
            return decide('deliver', 'Explicit national policy-rate change; no company-specific earnings or stock reaction is inferred.', 'monetary_policy_change', re.escape(change[0]))
    if analysis:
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
        unresolved=[h['company_id'] for h in hypotheses if h['company_id'] not in known_listed]
        if unresolved:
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
                corporate_material = (
                    mat in ('high', 'moderate')
                    or result['event_type'] in ('operational_restriction', 'insolvency_or_debt_event')
                    or is_real_closure
                    or bool(re.search(r'financial results|earnings|net profit|revenue.{0,30}(?:rose|jumped|grew|fell|dropped)|acquisit|merger|demerger|\bppa\b|power purchase|import alert|warning letter|cease.{0,10}desist|insolvency|\bibc\b|refinanc|debt repay|cash burn|competitor|raw material|commodity|commercial production|buy[ -]?back', classification_text, re.I))
                )
                if corporate_material and not re.search(r'extension', header, re.I):
                    ev_type = result['event_type'] if result['event_type'] != 'unclassified' else (
                        'contract_development' if is_order_or_po
                        else 'earnings_update' if re.search(r'financial results|quarterly results|earnings|net profit', classification_text, re.I)
                        else 'acquisition_disclosure' if re.search(r'acquisit|merger|demerger', classification_text, re.I) and not routine_trademark
                        else 'funding_cost_change' if re.search(r'fixed deposits|deposit rates|funding costs', classification_text, re.I)
                        else 'capital_return_consideration' if re.search(r'buy[ -]?back|capital reduction', classification_text, re.I)
                        else 'debt_redemption' if routine_ncd_redemption
                        else 'business_closure_restructuring' if is_real_closure
                        else 'material_corporate_development'
                    )
                    result.update(direction=resolved_dir, novelty='source_supported_development',
                        financial_materiality=mat if mat != 'undetermined' else (h0.get('materiality_basis') or 'event_specific_corporate_catalyst'),
                        what_happened=dev_text,
                        why_it_matters=h0['mechanism'], risks=h0['counterarguments'],
                        unknowns=h0.get('unknowns', [])+financial_unknowns,
                        evidence=analysis['development']['evidence'])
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
    """Telegram HTML, escaped complete fields; never slice rendered HTML tags."""
    esc = lambda s, n=550: html.escape(compact(str(s))[:n], quote=True)
    assessment=dict(assessment)
    withheld=assessment['decision']!='deliver'
    review=(analysis or {}).get('financial_review') or {}
    hypotheses=(analysis or {}).get('reasoning',{}).get('hypotheses',[])
    if withheld and hypotheses and analysis.get('financial_review_status')=='completed' and not review.get('unsupported_or_overstated_claims'):
        h=hypotheses[0]
        assessment.update(what_happened=analysis['development']['economic_development'],
            why_it_matters=h['mechanism'],risks=h['counterarguments'],unknowns=h['unknowns'],direction=h['direction'])
    issuer = assessment['issuer']; direction = assessment['direction']
    indirect = assessment['event_type'] == 'indirect_economic_catalyst'
    kind=assessment['event_type'].replace('_',' ').capitalize()
    lines=[f"{direction_badge(direction)} <b>{esc(issuer['name'],150)}"+(f" | {esc(issuer['ticker'])}" if issuer['ticker'] else '')+'</b>',
           f"{esc(kind)} · {esc(direction.replace('_',' '))} fundamental impact"]
    if assessment.get('preliminary'):
        lines.append('<b>PRELIMINARY INFORMATION</b>')
    lines.extend([filing_publication_line(event),''])
    summary=assessment['what_happened'] or assessment['reason']
    order=(fact or {}).get('order_value_cr')
    if not analysis and order and assessment['event_type'] in ('order_win','order_cancellation'):
        action='reported a new order' if assessment['event_type']=='order_win' else 'reported an order cancellation'
        summary=f"The company {action} worth ₹{order:,.2f} Cr."
    lines.extend(['<b>What happened</b>',esc(summary,420)])
    figures=[]
    if order and not any(re.sub(r'[,.\s]','',value) in re.sub(r'[,.\s]','',summary) for value in (f'{order:g}',f'{order:.2f}')):
        figures.append(f"Order ₹{order:,.2f} Cr")
    fc = assessment.get('financial_context') or {}
    ratio=assessment.get('order_revenue_ratio_pct')
    if ratio is not None and fc.get('annual_revenue_cr'):
        figures.append(f"Consolidated annual revenue ₹{fc['annual_revenue_cr']:,.2f} Cr")
        if f'{ratio:.1f}%' not in assessment['why_it_matters']:
            figures.append(f"Order/revenue {ratio:.1f}%")
    if assessment.get('penalty_cr'):
        figures.append(f"Penalty ₹{assessment['penalty_cr']*100:,.2f} lakh")
    if figures:
        lines.append(' · '.join(figures))
    if analysis and indirect:
        lines.append('<b>Potential exposure</b> · '+esc(' · '.join(h['company_id'] for h in hypotheses[:3])))
    why=assessment['why_it_matters']
    if why and _is_repetitive(why, summary, issuer['name']):
        alternatives=[h.get('materiality_basis') for h in hypotheses if h.get('direction')==direction]
        why=next((basis for basis in alternatives if basis and not _is_repetitive(basis, summary, issuer['name'])),'')
    if why:
        lines += ['', '<b>Why it matters</b>',esc(why,450)]
    comparisons = (analysis or {}).get('historical_memory_candidates') or (analysis or {}).get('historical_market_comparables') or []
    for comp in comparisons:
        outcome=next((o for o in comp.get('outcomes') or [] if o.get('excess_return_pp') is not None
                      and comp.get('outcome_identity_version')==2 and o.get('company_id') in comp.get('companies',[])
                      and o.get('comparable_event_id')==comp.get('event_id') and o.get('holding_sessions')==5),None)
        if outcome:
            title=(comp.get('development') or {}).get('title') or 'Prior event'
            date=(comp.get('public_at') or '')[:10]
            lines += ['', '<b>Historical comparison</b>',
                      esc(f"{title} · {date} · {outcome['company_id']} 5-session excess {outcome['excess_return_pp']:+.2f} pp (provisional)",300)]
            break
    watch=next(iter(assessment['risks'] or assessment['unknowns']),None)
    if watch:
        lines += ['', '<b>Watch</b> · '+esc(watch,280)]
    if withheld:
        lines += ['', '<i>Local preview only</i> · '+esc(assessment['reason'],280)]
    url = event.get('url', '')
    if urlparse(url).scheme == 'https':
        label='View publisher report' if event.get('source_authority')=='publisher_report' else 'View official source'
        lines += ['', '<a href="'+html.escape(url, quote=True)+'">'+label+'</a>']
    text = '\n'.join(lines)
    if len(text.encode('utf-16-le'))//2 > 3900:
        raise ValueError('Notification exceeds conservative Telegram length bound')
    return text
