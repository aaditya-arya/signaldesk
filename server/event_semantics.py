"""Deterministic event semantic frame extracted BEFORE classification or alert rendering.

Answers core economic questions from the source document without LLM calls or
company-specific exceptions:
  - Who is acting? Who is receiving or affected?
  - Is the event proposed, approved, executed, completed, or an ongoing proceeding?
  - Is money entering (inflow) or leaving (outflow) the listed company?
  - Is the disclosed amount attributable to the listed entity or a JV / consortium?
  - Is this a brand-new development or a stage progression (e.g. L1 -> LoA)?
  - What does every extracted numeric figure actually represent?
  - Is an NCLT filing actually insolvency/IBC, or a non-insolvency dispute/merger?
  - For Reg 31 pledge disclosures, what is the actual event (creation / release /
    invocation) strictly separated from printed form-header boilerplate and existing
    encumbrances?

Every material semantic tag stays traceable to verbatim document wording.
"""
from __future__ import annotations

import re
from datetime import datetime

from .extraction import plain

# Reg 31 printed form boilerplate that appears in EVERY creation, release, AND invocation filing.
_REG31_HEADER_BOILERPLATE = re.compile(
    r'disclosure\s+by\s+the\s+promoter\s*\(?s\)?\s+to\s+the\s+stock\s+exchanges[\s\S]{0,420}?regulations?,?\s*2011\.?|'
    r'encumbrance\s+of\s+shares\s*[/|I]\s*invocation\s+of\s+encumbrance\s*[/|I]\s*release\s+of\s+encumbrance|'
    r'name\s+of\s+the\s+promoter\s+or\s+pac\s+on\s+whose\s+shares\s+encumbrance\s+(?:was|has\s+been)\s+created\s*[/|lI]\s*(?:invoked|released)\s*[/|lI]\s*(?:released|invoked)(?:\s*\(\s*tick[^)]*\))?|'
    r'type\s+of\s+event\s*\(\s*creation\s*[/|lI]\s*release\s*[/|lI]\s*invocation\s*\)|'
    r'date\s+of\s+creation\s*[/|lI]\s*invocation\s*[/|lI]?\s*release\s+of\s+encumbrance|'
    r'details\s+of\s+the\s+creation\s*[/|lI]\s*(?:release|invocation)(?:\s*[/|lI]\s*release)?\s+of\s+encumbrance|'
    r'\{\s*creation\s*\[?\(?2\)?[\s\S]{0,120}?invocation\s*\[?\(?1\)?[\s\S]{0,30}?\}|'
    r'\(\s*creation\s*\[?\(?2\)?[\s\S]{0,120}?invocation\s*\[?\(?[1l]\)?[\s\S]{0,40}\)',
    re.I,
)


def parse_indian_number(raw: str | float | int | None) -> float | None:
    if raw is None:
        return None
    s = re.sub(r'[\s,]', '', str(raw))
    if not re.fullmatch(r'\d+(?:\.\d+)?', s):
        return None
    try:
        val = float(s)
        return val if val >= 0 else None
    except ValueError:
        return None


def dedupe_repeated_phrase(text: str | None) -> str | None:
    """Collapse repeated multi-column table strings like 'Foo Ltd. Foo Ltd' -> 'Foo Ltd.'."""
    if not text:
        return None
    s = plain(text).strip(' :;.,-–')
    if not s:
        return None
    # Split exact duplicate halves separated by whitespace/period/semicolon
    parts = [p.strip(' ,.;') for p in re.split(r'\s{2,}|\.\s+|\s*;\s*', s) if p.strip(' ,.;')]
    if len(parts) >= 2:
        norm = lambda x: re.sub(r'[^a-z0-9]', '', x.lower())
        deduped = []
        seen = set()
        for p in parts:
            k = norm(p)
            if k and k not in seen:
                seen.add(k)
                deduped.append(p)
        if len(deduped) == 1:
            return deduped[0] + ('.' if s.endswith('.') and not deduped[0].endswith('.') else '')
    # Also handle single-space duplication: "ABC Corp Ltd ABC Corp Ltd"
    words = s.split()
    n = len(words)
    if n >= 4 and n % 2 == 0:
        half = n // 2
        left = re.sub(r'[^a-z0-9]', '', ' '.join(words[:half]).lower())
        right = re.sub(r'[^a-z0-9]', '', ' '.join(words[half:]).lower())
        if left and left == right:
            return ' '.join(words[:half])
    return s


def parse_xbrl_fields(full_text: str) -> dict[str, str]:
    """Parse projected XBRL lines ('TagName [contextRef=...]: value') into clean dict."""
    fields: dict[str, str] = {}
    if '[contextRef=' not in (full_text or ''):
        return fields
    for line in (full_text or '').splitlines():
        m = re.match(r'^\s*([A-Za-z][A-Za-z0-9_]{2,})\s*\[[^\]]*\]\s*:\s*(.+?)\s*$', line)
        if not m:
            continue
        key, val = m.group(1), plain(m.group(2)).strip()
        if not val or val.upper() in ('NOTLISTED', 'NA', 'N/A', 'NIL', '-'):
            continue
        if key not in fields:
            fields[key] = val
    return fields


def strip_xbrl_tags(text: str) -> str:
    """Remove any raw projected XBRL tags from prose strings."""
    if not text:
        return ''
    s = re.sub(r'\b[A-Za-z][A-Za-z0-9_]{6,}\s*\[contextRef=[^\]]+\]\s*:?\s*[^\n.;]*', ' ', str(text))
    s = re.sub(r'\[contextRef=[^\]]+\]', ' ', s)
    return plain(s).strip(' ,;:-')


def _parse_amount_cr(raw_num: str, unit: str | None) -> float | None:
    val = parse_indian_number(raw_num)
    if val is None or val <= 0:
        return None
    u = (unit or '').lower().rstrip('.')
    if u.startswith('cr'):
        return round(val, 2)
    if u.startswith(('lakh', 'lac')):
        return round(val / 100.0, 4)
    if u in ('million', 'mn'):
        return round(val / 10.0, 4)
    if u in ('billion', 'bn'):
        return round(val * 100.0, 4)
    if val >= 1e5:
        return round(val / 1e7, 4)
    return None


def _parse_date_iso(raw_date: str | None) -> str | None:
    if not raw_date:
        return None
    cleaned = re.sub(r'(\d)(?:st|nd|rd|th)', r'\1', raw_date.strip(), flags=re.I)
    cleaned = cleaned.replace(',', ' ')
    cleaned = ' '.join(cleaned.split())
    for fmt in ('%d %B %Y', '%d %b %Y', '%B %d %Y', '%b %d %Y', '%d-%m-%Y', '%d.%m.%Y', '%d/%m/%Y', '%Y-%m-%d'):
        try:
            return datetime.strptime(cleaned, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def _extract_action_stage(header: str, first_page: str) -> str:
    cover = f'{header} {first_page[:2200]}'
    if re.search(
        r'\b(?:proposed\s+(?:sale|acquisition|investment|merger|demerger|divestment|allotment|fund\s*rais\w*)|'
        r'intention\s+to\s+(?:sell|acquire|invest|divest)|propos(?:es|ing)\s+to\s+(?:sell|acquire|invest|divest|raise)|'
        r'non[- ]binding|memorandum\s+of\s+understanding|\bmou\b|letter\s+of\s+intent|\bloi\b|'
        r'to\s+consider\s+(?:and\s+approve)?)\b',
        cover, re.I,
    ):
        return 'proposed'
    if re.search(r'\b(?:has\s+(?:now\s+)?been\s+commissioned|commenced\s+(?:the\s+)?commercial|completed\s+(?:the\s+)?acquisition|transaction\s+(?:has\s+been\s+)?completed|debt\s+cleared|pledge\s+released|release\s+of\s+pledge)\b', cover, re.I):
        return 'completed'
    if re.search(r'\b(?:received\s+(?:a\s+|the\s+)?(?:letter\s+of\s+(?:award|acceptance)|loa|order|work\s+order|purchase\s+order)|created\s+pledge|has\s+acquired|has\s+sold|executed\s+(?:the\s+)?(?:agreement|contract))\b', cover, re.I):
        return 'executed'
    if re.search(r'\b(?:board\s+(?:of\s+directors\s+)?(?:has\s+)?approved|approved\s+the\s+(?:proposal|acquisition|buy[ -]?back|delisting|capex|expansion))\b', cover, re.I):
        return 'approved'
    if re.search(r'\b(?:company\s+application|execution\s+petition|hearing|appeal|arbitration|litigation|pending\s+before|show\s+cause\s+notice)\b', cover, re.I):
        return 'ongoing_proceeding'
    return 'unclear'


def _extract_cashflow_direction(header: str, first_page: str, full_text: str) -> tuple[str, dict | None]:
    """Distinguish revenue/contract inflows from capital/concession-fee outflows."""
    scope = f'{header}\n{first_page[:3500]}\n{full_text[:4500]}'
    # Explicit upfront concession fee / Toll-Operate-Transfer (TOT) / payment payable to authority
    outflow_m = re.search(
        r'(?:shall\s+be\s+required\s+to\s+pay|required\s+to\s+pay|agrees?\s+to\s+pay|will\s+pay|payable\s+to|payment\s+of)'
        r'[^.]{0,90}?(?:upfront\s+)?(?:concession\s+fee|premium|lease\s+fee|bid\s+amount|consideration|amount)\s*(?:of\s*)?'
        r'(?:₹|INR|Rs\.?)\s*([\d,]+(?:\.\d+)?)\s*(crores?|cr\.?|lakhs?|lacs?)?\b(?:\s*\([^)]*\))?(?:\s+to\s+([A-Z][A-Za-z&.,()\-\s]{2,60}?))?(?:[.,\n]|$)',
        scope, re.I,
    )
    is_tot = bool(re.search(r'\btoll\s+operate\s+transfer\b|\btot\s+(?:bundle|mode|basis|project|concession)\b', scope, re.I))
    if outflow_m or (is_tot and re.search(r'\bconcession\s+fee\b|\bupfront\b', scope, re.I)):
        outflow_cr = None
        to_entity = None
        quote = None
        if outflow_m:
            outflow_cr = _parse_amount_cr(outflow_m.group(1), outflow_m.group(2))
            to_entity = dedupe_repeated_phrase(outflow_m.group(3)) if outflow_m.group(3) else None
            quote = plain(outflow_m.group(0))[:280]
        else:
            fee_m = re.search(r'concession\s+fee[^.]{0,90}?(?:₹|INR|Rs\.?)\s*([\d,]+(?:\.\d+)?)\s*(crores?|cr\.?|lakhs?|lacs?)?', scope, re.I)
            if fee_m:
                outflow_cr = _parse_amount_cr(fee_m.group(1), fee_m.group(2))
                quote = plain(fee_m.group(0))[:280]
        period_m = re.search(r'concession\s+period\s+(?:shall\s+be\s+)?(?:for\s+a\s+period\s+of\s+|of\s+)?(\d{1,2}\s*years?)', scope, re.I)
        length_m = re.search(r'project\s+length\s*[:\-]?\s*([\d,]+(?:\.\d+)?\s*km)', scope, re.I)
        bundle_m = re.search(r'\b(TOT\s+Bundle\s*\d+)\b', scope, re.I)
        return 'outflow', {
            'kind': 'tot_toll_concession' if is_tot else 'concession_fee_outflow',
            'outflow_value_cr': outflow_cr,
            'payable_to': to_entity or ('NHAI' if re.search(r'\bnhai\b|national\s+highways?\s+authority', scope, re.I) else None),
            'concession_period': period_m.group(1) if period_m else None,
            'project_length': length_m.group(1) if length_m else None,
            'bundle': bundle_m.group(1) if bundle_m else None,
            'source_quote': quote,
        }

    # Explicit revenue inflow order/EPC contracts
    if re.search(
        r'\b(?:accepted\s+epc\s+price|epc\s+contract|work\s+order|purchase\s+order|supply\s+order|export\s+order|'
        r'contract\s+value|order\s+(?:value|size)|received\s+(?:an?\s+)?(?:order|loa|letter\s+of\s+acceptance|letter\s+of\s+award))\b',
        scope, re.I,
    ):
        return 'inflow', None

    # Generic capex/investment outflow
    if re.search(r'\b(?:capital\s+expenditure|capex\s+of|investment\s+of|outlay\s+of|cost\s+of\s+(?:acquisition|project|expansion))\b', scope, re.I):
        return 'outflow', None

    return 'unclear', None


def _extract_entity_attribution(header: str, first_page: str, full_text: str) -> dict:
    """Detect whether an award/contract belongs to a JV, consortium, SPV, or standalone entity."""
    scope = f'{header}\n{first_page[:2800]}'
    # Match named JV like "ABL – SAM India JV" or "XYZ-ABC Joint Venture"
    jv_name_m = re.search(
        r'\b([A-Z][A-Za-z0-9&.]*(?:\s*[-–]\s*[A-Z][A-Za-z0-9&.]+(?:\s+[A-Z][A-Za-z0-9&.]+){0,2})\s+(?:JV|Joint\s+Venture|Consortium))\b',
        scope,
    )
    is_jv = bool(jv_name_m or re.search(r'\b(?:joint\s+venture|\bjv\b)\b', scope, re.I))
    is_consortium = bool(re.search(r'\bconsortium\b', scope, re.I))
    is_spv = bool(re.search(r'\b(?:special\s+purpose\s+vehicle|\bspv\b)\b', scope, re.I))
    share_m = re.search(
        r'(?:company.?s\s+share|our\s+share|attributable\s+share|participating\s+interest|share\s+in\s+(?:the\s+)?(?:jv|joint\s+venture|consortium))'
        r'[^.\n]{0,40}?(\d{1,3}(?:\.\d+)?)\s*%',
        full_text[:6000], re.I,
    )
    share_pct = float(share_m.group(1)) if (share_m and 0 < float(share_m.group(1)) <= 100) else None
    if is_jv:
        structure = 'joint_venture'
    elif is_consortium:
        structure = 'consortium'
    elif is_spv:
        structure = 'spv'
    elif re.search(r'\b(?:wholly[- ]owned\s+subsidiar|step[- ]down\s+subsidiar|subsidiar(?:y|ies))\b', scope, re.I):
        structure = 'subsidiary'
    else:
        structure = 'standalone'
    return {
        'structure': structure,
        'jv_or_consortium': structure in ('joint_venture', 'consortium'),
        'jv_name': plain(jv_name_m.group(1)) if jv_name_m else None,
        'attributable_share_pct': share_pct,
    }


def _extract_novelty_stage(header: str, first_page: str) -> dict:
    """Detect stage progressions such as L1 -> LoA citing an earlier announcement date."""
    scope = f'{header} {first_page[:2200]}'
    cont_m = re.search(
        r'(?:in\s+continuation\s+(?:to|of)|further\s+to|reference\s+to)\s+(?:our|the)?\s*(?:earlier\s+|previous\s+)?'
        r'(?:announcement|intimation|disclosure|letter)[^.]{0,180}?'
        r'(?:dated|on)\s+(\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]{3,9},?\s+20\d{2}|[A-Za-z]{3,9}\s+\d{1,2}(?:st|nd|rd|th)?,?\s+20\d{2}|\d{1,2}[./-]\d{1,2}[./-]20\d{2})',
        scope, re.I,
    )
    prior_date = _parse_date_iso(cont_m.group(1)) if cont_m else None
    prior_stage = None
    if re.search(r'\b(?:lowest\s+bidder|emerged\s+as\s+(?:the\s+)?l\s*-?\s*1|\bl\s*-?\s*1\b)\b', scope, re.I):
        prior_stage = 'lowest_bidder_L1'
    elif re.search(r'\b(?:letter\s+of\s+intent|\bloi\b)\b', scope, re.I):
        prior_stage = 'LOI'
    elif re.search(r'\b(?:memorandum\s+of\s+understanding|\bmou\b)\b', scope, re.I):
        prior_stage = 'MOU'
    elif re.search(r'\b(?:board\s+approval|proposed|earlier\s+intimation)\b', scope, re.I):
        prior_stage = 'prior_intimation'
    if cont_m or (prior_stage and re.search(r'\b(?:letter\s+of\s+acceptance|letter\s+of\s+award|\bloa\b|received\s+(?:the\s+)?order)\b', scope, re.I)):
        return {
            'status': 'stage_progression',
            'prior_stage': prior_stage,
            'prior_disclosure_date': prior_date,
        }
    return {'status': 'new', 'prior_stage': None, 'prior_disclosure_date': None}


def _extract_tribunal_context(header: str, first_page: str, full_text: str) -> dict:
    """Strictly distinguish actual IBC/insolvency proceedings from general NCLT litigation,
    tax/regulatory tribunal orders, NCD allotment boilerplate, and ongoing multi-year moratoriums."""
    def _strip_sidebars(txt: str) -> str:
        return re.sub(r'(?:related\s+stor(?:y|ies)|also\s+read|read\s+more)\s*:[^\n.]*', ' ', txt or '', flags=re.I)

    def _strip_allotment_default_boilerplate(txt: str) -> str:
        # SEBI NCD / Debenture Allotment Annexure always includes a mandatory template question:
        # "Delay in payment of interest / principal ... or default in payment of interest / principal:
        #  Not Applicable / Nil / In case of default ... additional interest of 2% p.a."
        # Strip this boilerplate BEFORE scanning for actual payment defaults!
        s = re.sub(
            r'delay\s+in\s+payment\s+of\s+interest\s*/\s*principal[\s\S]{0,180}?'
            r'default\s+in\s+payment\s+of\s+interest\s*/\s*principal[\s\S]{0,280}?'
            r'(?:not\s+applicable|\bnil\b|\bn\.?a\.?\b|none|in\s+case\s+of\s+default[\s\S]{0,220}?(?:additional\s+interest|coupon\s+rate|defaulting\s+period|payable)|(?=\b1[0-9]\s+details\s+of|\n\s*1[0-9]\.))',
            ' ',
            txt or '',
            flags=re.I,
        )
        s = re.sub(r'\bin\s+case\s+of\s+default\b[^.\n]{0,200}', ' ', s, flags=re.I)
        s = re.sub(r'\bevent\s+of\s+default\b[^.\n]{0,160}', ' ', s, flags=re.I)
        s = re.sub(r'\bdefault(?:ed)?\s+in\s+(?:re)?payment\s+of\s+(?:interest|principal)(?:\s*/\s*(?:principal|interest))?\s*[:\-]?\s*(?:not\s+applicable|\bnil\b|\bn\.?a\.?\b|none)\b', ' ', s, flags=re.I)
        return s

    cover = _strip_sidebars(f'{header}\n{first_page[:3000]}')
    body = _strip_sidebars(f'{cover}\n{full_text[:5000]}')
    body_for_ibc = _strip_allotment_default_boilerplate(body)
    cover_for_ibc = _strip_allotment_default_boilerplate(cover)

    is_security_allotment = bool(re.search(
        r'\ballotment\s+of\s+(?:secured|unsecured|redeemable|non[- ]?convertible\s+debentures|\bncds?\b|securities|equity\s+shares|warrants|commercial\s+paper)\b|'
        r'TypeOfEvent[^:\n]*:\s*Allotment\s+of\s+Securities|'
        r'ALTERATION_OF_CAPITAL_AND_FUND_RAISING',
        cover, re.I,
    ))

    is_tax_or_regulatory_order = bool(re.search(
        r'\b(?:income\s+tax\s+appellate\s+tribunal|\bitat\b|commissioner\s+of\s+income\s+tax|\bcit\s*\(\s*a\s*\)|'
        r'income\s+tax\s+(?:authorities|department|proceedings?|demand|order)|assessment\s+year\s+20\d{2}|'
        r'gst\s+(?:appellate|authority|department|demand|order)|customs,?\s+excise\s+and\s+service\s+tax|\bcestat\b|'
        r'adjudicating\s+(?:officer|authority)|appellate\s+authority\s+under|securities\s+appellate\s+tribunal|\bsat\b)\b|'
        r'\breceipt\s+of\s+(?:an?\s+)?order\s+from\s+(?:the\s+)?(?:hon[\'’]?ble\s+)?(?:income\s+tax|gst|customs|excise|tax|deputy|assistant|joint|additional|commissioner|tribunal|court|sebi|rbi)\b',
        cover, re.I,
    ))

    venue = None
    if re.search(r'\bnclt\b|national\s+company\s+law\s+tribunal', body, re.I):
        venue = 'nclt'
    elif re.search(r'\bnclat\b|national\s+company\s+law\s+appellate\s+tribunal', body, re.I):
        venue = 'nclat'
    elif re.search(r'\b(?:income\s+tax\s+appellate\s+tribunal|\bitat\b|\bcestat\b|\bsat\b)\b', body, re.I):
        venue = 'tax_or_regulatory_tribunal'
    elif re.search(r'\b(?:high\s+court|supreme\s+court|district\s+court|arbitral\s+tribunal)\b', body, re.I):
        venue = 'court'

    # True insolvency / debt-default indicators ONLY (never bare NCLT/NCLAT, never NCD allotment boilerplate!)
    strict_cirp_markers = bool(re.search(
        r'\b(?:admitted\s+(?:into|to|under)\s+(?:cirp|corporate\s+insolvency)|commencement\s+of\s+cirp|'
        r'corporate\s+insolvency\s+resolution\s+process|interim\s+resolution\s+professional|'
        r'liquidation\s+(?:order|proceedings?|process)|winding\s+up\s+(?:petition|order)|'
        r'section\s+(?:7|9|10)\s+of\s+(?:the\s+)?(?:ibc|insolvency))\b',
        body_for_ibc, re.I,
    ))
    ibc_markers = bool(strict_cirp_markers or (not is_security_allotment and re.search(
        r'\b(?:insolvency\s+and\s+bankruptcy\s+code|\bibc\b|\bcirp\b|resolution\s+professional|'
        r'default(?:ed)?\s+in\s+(?:re)?payment\s+of\s+(?:principal|interest|loan|debt|dues)|'
        r'unable\s+to\s+(?:pay|service)\s+(?:its\s+)?(?:debts?|obligations?))\b',
        body_for_ibc, re.I,
    )))

    # Ongoing multi-year moratorium recurring NCD tranche default (e.g., Reg 51(2)/57 notice citing prior NCLAT Moratorium Order)
    is_ongoing_moratorium_default = bool(
        re.search(r'\bmoratorium\s+order\b|prohibited\s+from\s+making\s+payments\s+to\s+all\s+its\s+creditors|interim\s+distribution\s+process', body, re.I)
        and re.search(r'regulation\s+51\s*\(\s*2\s*\)|regulation\s+57|non[- ]?convertible\s+debentures|\bncds?\b', body, re.I)
    )

    legal_basis = None
    if is_tax_or_regulatory_order:
        legal_basis = 'Tax / regulatory tribunal order'
    elif re.search(r'section\s*397\s*/?\s*398', body, re.I):
        legal_basis = 'Companies Act 1956 Sec 397/398 (oppression/mismanagement)'
    elif re.search(r'section\s*241\s*/?\s*242', body, re.I):
        legal_basis = 'Companies Act 2013 Sec 241/242 (oppression/mismanagement)'
    elif re.search(r'amalgamat|scheme\s+of\s+arrangement|demerger', cover, re.I):
        legal_basis = 'Corporate restructuring / scheme'
    elif is_ongoing_moratorium_default:
        legal_basis = 'Ongoing moratorium NCD default intimation'
    elif ibc_markers:
        legal_basis = 'IBC / insolvency or debt default'
    elif re.search(r'\bproperty|execution\s+petition|clarification\s+application|ex[- ]director\b', body, re.I):
        legal_basis = 'Non-insolvency property / civil dispute'

    claim_inr = None
    # Detect explicit book value / claim amount like "value in books Rs. 2210381" or "claim of Rs. 5 crore"
    cm = re.search(
        r'(?:value\s+in\s+books|present\s+value|claim(?:ed)?\s+(?:amount|of|value)|amount\s+involved|dispute\s+of)\s*[:\-]?\s*'
        r'(?:₹|INR|Rs\.?)\s*([\d,]+(?:\.\d+)?)\s*(crores?|cr\.?|lakhs?|lacs?)?',
        body, re.I,
    )
    if cm:
        v = parse_indian_number(cm.group(1))
        if v:
            u = (cm.group(2) or '').lower()
            if u.startswith('cr'):
                claim_inr = v * 1e7
            elif u.startswith(('lakh', 'lac')):
                claim_inr = v * 1e5
            else:
                claim_inr = v

    return {
        'venue': venue,
        'is_insolvency_ibc': bool(ibc_markers and not is_tax_or_regulatory_order and not (legal_basis and 'oppression' in legal_basis.lower())),
        'is_security_allotment': is_security_allotment,
        'is_tax_or_regulatory_order': is_tax_or_regulatory_order,
        'is_ongoing_moratorium_default': is_ongoing_moratorium_default,
        'legal_basis': legal_basis,
        'claim_amount_inr': round(claim_inr, 2) if claim_inr else None,
        'notice_received': not bool(re.search(r'no\s+notice(?:/order)?\s+received|has\s+not\s+recei(?:pt|ved)\s+(?:any\s+|formal\s+)?(?:notice|order|copy)', body, re.I)),
    }


def _extract_capacity_change(
    header: str,
    first_page: str,
    full_text: str,
    xbrl: dict[str, str],
    *,
    company_name: str | None = None,
) -> dict | None:
    """Extract clean before -> after capacity expansion details from PDF/PR or XBRL."""
    scope = f'{header}\n{first_page}\n{full_text[:7000]}'
    if xbrl.get('DetailsOfCommencement'):
        scope = xbrl['DetailsOfCommencement'] + '\n' + scope

    unit_pat = r'(GWh|GW|MWh|MW|MTPA|MMTPA|KTPA|TPA|KLPD|million\s+units|lakh\s+units)'
    # Total capacity increased to X (comprising Y new and existing Z)
    after_m = re.search(
        r'total\s+(?:[\w\-]+\s+){0,5}capacity\s+has\s+increased\s+to\s+(?:approx(?:imately)?\.?\s*)?([\d,]+(?:\.\d+)?)\s*' + unit_pat +
        r'(?:[^.]{0,120}?existing\s+(?:[\w\-]+\s+){0,3}?([\d,]+(?:\.\d+)?)\s*' + unit_pat + r')?',
        scope, re.I,
    )
    planned_m = re.search(
        r'(?:total\s+capacity|capacity)\s+(?:is\s+expected\s+to\s+reach|will\s+reach|planned\s+at)\s+(?:approx(?:imately)?\.?\s*)?([\d,]+(?:\.\d+)?)\s*' + unit_pat,
        scope, re.I,
    )
    added_m = re.search(
        r'commission(?:ed|ing\s+of)\s+(?:a\s+|its\s+|the\s+|lines\s+with\s+(?:an?\s+)?(?:annual\s+)?capacity\s+of\s+)?'
        r'([\d,]+(?:\.\d+)?)\s*' + unit_pat,
        scope, re.I,
    )
    before_m = re.search(
        r'(?:existing|from)\s+(?:capacity\s+(?:of\s+)?)?([\d,]+(?:\.\d+)?)\s*' + unit_pat,
        scope, re.I,
    )
    if not (after_m or added_m):
        return None
    norm_unit = lambda u: {'gwh': 'GWh', 'gw': 'GW', 'mwh': 'MWh', 'mw': 'MW', 'mtpa': 'MTPA', 'mmtpa': 'MMTPA', 'ktpa': 'KTPA', 'tpa': 'TPA', 'klpd': 'KLPD'}.get((u or '').lower().strip(), u or '')
    after = float(after_m.group(1).replace(',', '')) if after_m else None
    unit = norm_unit(after_m.group(2)) if after_m else norm_unit(added_m.group(2))
    before = float(after_m.group(3).replace(',', '')) if (after_m and after_m.group(3)) else (float(before_m.group(1).replace(',', '')) if before_m else None)
    added = float(added_m.group(1).replace(',', '')) if added_m else (round(after - before, 3) if (after is not None and before is not None and after > before) else None)
    planned = float(planned_m.group(1).replace(',', '')) if planned_m else None

    loc_m = re.search(r'\bat\s+(?:its\s+)?(?:manufacturing\s+facility\s+at\s+)?([A-Z][A-Za-z\s,]{2,45}?(?:Plant|facility|Madhya\s+Pradesh|Gujarat|Maharashtra|Tamil\s+Nadu|Karnataka|Telangana|Uttar\s+Pradesh|Andhra\s+Pradesh|Haryana|Rajasthan|Odisha|Bihar))', scope)

    # Strip the listed company name & legal corporate titles BEFORE matching product terms
    # so e.g. "Fujiyama Power Systems Limited" never yields Product: "Power"!
    prod_scope = scope
    if company_name:
        clean_co = re.sub(r'\s*\(\d{5,7}\)\s*$', '', str(company_name)).strip()
        if len(clean_co) >= 4:
            prod_scope = re.sub(re.escape(clean_co), ' ', prod_scope, flags=re.I)
        co_stem = re.sub(r'\b(?:private\s+limited|limited|ltd\.?|india)\b', '', clean_co, flags=re.I).strip()
        if len(co_stem) >= 5:
            prod_scope = re.sub(re.escape(co_stem), ' ', prod_scope, flags=re.I)
    prod_scope = re.sub(
        r'\b[A-Z][A-Za-z0-9&.\-]{2,}(?:\s+[A-Z][A-Za-z0-9&.\-]{2,}){0,3}\s+(?:Systems?|Limited|Ltd\.?|Corp(?:oration)?|Infra(?:structure)?|Projects?|Solutions?|Enterprises?|Industries)\b',
        ' ',
        prod_scope,
    )
    specific_prod_re = re.compile(
        r'\b(lithium[- ]ion\s+batter(?:y|ies)|battery\s+packs?|battery\s+cells?|solar\s+cells?|'
        r'solar\s+modules?|solar\s+panels?|green\s+hydrogen|electrolyzers?|semiconductors?|'
        r'inverters?|transformers?|formulations?|active\s+pharmaceutical\s+ingredients?)\b',
        re.I,
    )
    generic_prod_re = re.compile(
        r'\b(steel|cement|textiles?|polymers?|chemicals?|fertilizers?|aluminium|copper|'
        r'power(?!\s+(?:systems?|limited|ltd\.?|corp(?:oration)?|infra(?:structure)?|grid|india|projects?|solutions?|energy\s+limited)))\b',
        re.I,
    )
    prod_m = specific_prod_re.search(prod_scope) or generic_prod_re.search(prod_scope)
    product = None
    if prod_m:
        raw_p = plain(prod_m.group(1)).strip()
        low_p = raw_p.lower()
        if 'lithium' in low_p and 'batter' in low_p:
            product = 'Lithium-ion battery'
        elif low_p.startswith('solar cell'):
            product = 'Solar cell'
        elif low_p.startswith('solar module'):
            product = 'Solar module'
        elif low_p.startswith('solar panel'):
            product = 'Solar panel'
        elif low_p.startswith('battery pack'):
            product = 'Battery pack'
        elif low_p.startswith('battery cell'):
            product = 'Battery cell'
        else:
            product = raw_p[0].upper() + raw_p[1:] if len(raw_p) > 1 else raw_p.upper()
    return {
        'unit': unit,
        'added': added,
        'before': before,
        'after': after,
        'planned_total': planned,
        'location': plain(loc_m.group(1)).strip(' ,.') if loc_m else xbrl.get('NameOfUnitOrDivisionOfTheCompany'),
        'product': product,
    }


def _extract_pledge_semantics(header: str, first_page: str, full_text: str) -> dict | None:
    """Parse SEBI SAST Reg 31 pledge disclosures WITHOUT matching form-header boilerplate."""
    combined = f'{header}\n{full_text[:6000]}'
    if not re.search(r'reg(?:ulation)?\.?\s*31\s*\(\s*[12]\s*\)|reg(?:ulation)?\.?\s*31\s+of\s+sebi|release\s+of\s+pledge|created\s+pledge|creation\s+of\s+pledge|invocation\s+of\s+pledge', combined, re.I):
        return None
    if re.search(r'closure\s+of\s+trading\s+window', combined[:1200], re.I):
        return None

    # Strip ALL printed Reg 31 form titles and table column headers BEFORE inspecting event type!
    cover_clean = _REG31_HEADER_BOILERPLATE.sub(' ', f'{header}\n{first_page[:2800]}')
    # Also drop line like "Release/Invocation/Creation" slash-separated options
    cover_clean = re.sub(r'\b(?:creation|release|invocation)\s*[/|lI]\s*(?:creation|release|invocation)(?:\s*[/|lI]\s*(?:creation|release|invocation))?\b', ' ', cover_clean, flags=re.I)

    action = 'unclear'
    if re.search(r'\b(?:release\s+of\s+(?:pledge|encumbrance)|pledge\s+(?:has\s+been\s+)?released|released\s+(?:the\s+)?pledge)\b', cover_clean, re.I):
        action = 'pledge_release'
    elif re.search(r'\b(?:creat(?:ed|ion\s+of)\s+(?:a\s+|additional\s+)?(?:pledge|encumbrance)|pledge\s+(?:has\s+been\s+)?created|has\s+created\s+pledge)\b', cover_clean, re.I):
        action = 'pledge_creation'
    elif re.search(r'\b(?:invocation\s+of\s+(?:pledge|encumbrance)|pledge\s+(?:has\s+been\s+)?invoked|shares\s+(?:have\s+been\s+)?invoked)\b', cover_clean, re.I):
        action = 'pledge_invocation'

    # If cover letter wasn't explicit, inspect the ACTUAL table data rows (after header stripped)
    page2_raw = full_text[len(first_page):] if len(full_text) > len(first_page) else full_text
    page2_clean = _REG31_HEADER_BOILERPLATE.sub(' ', page2_raw)
    page2_clean = re.sub(r'\b(?:creation|release|invocation)\s*[/|lI]\s*(?:creation|release|invocation)(?:\s*[/|lI]\s*(?:creation|release|invocation))?\b', ' ', page2_clean, flags=re.I)

    row_actions = set()
    for m in re.finditer(r'\b(Creation|Release|Invocation)\s+\d{1,2}[./-]\d{1,2}[./-]20\d{2}\b', page2_clean, re.I):
        row_actions.add(m.group(1).lower())
    if action == 'unclear' and len(row_actions) == 1:
        action = 'pledge_' + next(iter(row_actions))
    if action == 'unclear':
        return None

    # Extract transaction shares STRICTLY from the active event phrase — NEVER "existing pledge of X"!
    tx_shares = None
    existing_shares = None
    ex_m = re.search(r'(?:in\s+addition\s+to\s+(?:the\s+)?existing\s+pledge\s+of|existing\s+pledge\s+of)\s*([\d,]+)\s+(?:equity\s+)?shares', cover_clean, re.I)
    if ex_m:
        existing_shares = int(round(parse_indian_number(ex_m.group(1)) or 0)) or None

    tx_patterns = (
        r'(?:created\s+pledge\s+on|creation\s+of\s+pledge\s+(?:on|of)|release\s+of\s+pledge\s+(?:on|of)|pledge\s+released\s+(?:on|of)|invocation\s+of\s+pledge\s+(?:on|of)|pledge\s+invoked\s+(?:on|of))\s*([\d,]+)\s+(?:equity\s+)?shares',
        r'(?:with\s+regard\s+to\s+(?:release|creation|invocation)\s+of\s+pledge\s+of)\s*([\d,]+)\s+(?:equity\s+)?shares',
    )
    for pat in tx_patterns:
        tm = re.search(pat, cover_clean, re.I)
        if tm:
            n = parse_indian_number(tm.group(1))
            if n and n >= 1:
                tx_shares = int(round(n))
                break

    # Extract table pre/tx/post encumbered percentages & totals (supports both Ramco & Gayatri layouts)
    pre_pct = None
    post_pct = None
    tx_pct = None
    pre_shares = None
    post_shares = None
    lender = None
    reason = None
    tx_date = None
    promoter_name = None

    # Promoter from cover
    pm = re.search(r'we\s+wish\s+to\s+inform\s+you\s+that,?\s+((?:M/s\.?\s*)?[A-Z][A-Za-z0-9&.,\s]{2,55}?)\s+has\s+(?:created|released|invoked)', cover_clean, re.I)
    if pm:
        promoter_name = re.sub(r'^M/s\.?\s*', '', plain(pm.group(1)), flags=re.I).strip(' ,.')
    if not promoter_name:
        pm2 = re.search(r'on\s+behalf\s+of\s+promoters?.*?\(([A-Z][A-Za-z.\s]{2,40})\)', cover_clean, re.I | re.S)
        if pm2:
            promoter_name = plain(pm2.group(1)).strip(' ,.')

    # Lender from cover ("in favour of M/s. TATA Capital Limited") or table (exclude Reg 31 headers like "Promoter Holding" or "Share Capital")
    _BAD_LENDER = re.compile(r'\b(?:promoter|holding|shareholding|share\s+capital|voting\s+capital|total\s+share|equity\s+share|target\s+company|encumbrance|company\s+secretary|regulation|disclosure|event|details|pledge|date|post\s+event|pre\s+event|name\s+of\s+the)\b', re.I)
    lm = re.search(r'in\s+favour\s+of\s+(?:M/s\.?\s*)?([A-Z][A-Za-z0-9&.\s]{2,55}?)(?=\s+on\s+\d|\s*,|\s*\.|\s*\n|$)', cover_clean, re.I)
    if lm:
        cand_l = plain(lm.group(1)).strip(' ,.')
        if cand_l and not _BAD_LENDER.search(cand_l):
            lender = cand_l
    if not lender:
        lender_scope = re.sub(
            r'\b(?:promoter\s+holding(?:\s*\(\d+\))?|post\s+event\s+holding(?:\s+of)?|pre[- ]?event\s+holding|name\s+of\s+the\s+lender|target\s+company|encumbered\s+shares|shareholding\s+pattern|total\s+share\s+capital|share\s+capital|voting\s+capital)\b',
            ' ',
            page2_clean,
            flags=re.I,
        )
        lm2_re = re.compile(
            r'([A-Z][A-Za-z&.,]{1,}(?:\s+[A-Z][A-Za-z&.,]{1,}){0,5}\s+(?:Bank|Capital|Finance|Finserve|Financial\s+Services|Trusteeship|Trust|NBFC|Credit|Housing\s+Finance)(?:\s+(?:Limited|Ltd\.?))?)'
        )
        for lm2 in lm2_re.finditer(plain(lender_scope)):
            cand_l = plain(lm2.group(1)).strip(' ,.')
            if len(cand_l) >= 5 and not _BAD_LENDER.search(cand_l):
                lender = cand_l
                break

    # Date from table row or cover
    dm = re.search(r'(?:Creation|Release|Invocation)\s+(\d{1,2}[./-]\d{1,2}[./-]20\d{2})', page2_clean, re.I)
    if not dm:
        dm = re.search(r'\bon\s+(\d{1,2}[./-]\d{1,2}[./-]20\d{2})\b', cover_clean)
    if dm:
        tx_date = _parse_date_iso(dm.group(1))

    # Reason from table (e.g., "Debt Cleared", "Security for loan", "Additional")
    if re.search(r'\bdebt\s+cleared\b', page2_clean, re.I):
        reason = 'Debt cleared'
    elif re.search(r'\badditional\s+(?:security|pledge|collateral)|security\s+for\b', page2_clean, re.I):
        reason = 'Additional loan security'

    # TOTAL row parsing (Gayatri format): TOTAL <held> <held%> <pre_enc> <pre_enc%> NA... <tx_enc> <tx_enc%> <post_enc> <post_enc%>
    tot_m = re.search(
        r'\bTOTAL\s+([\d,]+)\s+(\d+(?:\.\d+)?)\s+([\d,]+)\s+(\d+(?:\.\d+)?)(?:\s+NA)+\s+([\d,]+)\s+(\d+(?:\.\d+)?)\s+([\d,]+)\s+(\d+(?:\.\d+)?)',
        page2_clean, re.I,
    )
    if tot_m:
        pre_shares = int(tot_m.group(3).replace(',', ''))
        pre_pct = float(tot_m.group(4))
        if tx_shares is None:
            tx_shares = int(tot_m.group(5).replace(',', ''))
        tx_pct = float(tot_m.group(6))
        post_shares = int(tot_m.group(7).replace(',', ''))
        post_pct = float(tot_m.group(8))
    else:
        # Single-row layout (Ramco format): <held> <held%> <pre> <pre%> Creation <date> Pledge <reason> <tx> <tx%> <lender> <post> <post%>
        row_m = re.search(
            r'([\d,]{4,})\s+(\d{1,2}(?:\.\d+)?)\s+([\d,]+)\s+(\d{1,2}(?:\.\d+)?)\s+(?:Creation|Release|Invocation)\s+\d{1,2}[./-]\d{1,2}[./-]20\d{2}\s+'
            r'.{0,60}?\s+([\d,]+)\s+(\d{1,2}(?:\.\d+)?)\s+.{0,60}?\s+([\d,]+)(?:\s*,?\s*(\d{1,2}(?:\.\d+)?))?',
            page2_clean, re.I,
        )
        if row_m:
            pre_shares = int(row_m.group(3).replace(',', ''))
            pre_pct = float(row_m.group(4))
            if tx_shares is None:
                tx_shares = int(row_m.group(5).replace(',', ''))
            tx_pct = float(row_m.group(6))
            post_shares = int(row_m.group(7).replace(',', ''))
            if row_m.group(8):
                post_pct = float(row_m.group(8))
            elif pre_shares and post_shares and pre_pct:
                post_pct = round(pre_pct * (post_shares / pre_shares), 2)

    if tx_pct is None and pre_pct is not None and post_pct is not None:
        tx_pct = round(abs(post_pct - pre_pct), 2)

    return {
        'action': action,
        'promoter_name': promoter_name,
        'lender_name': lender,
        'reason': reason,
        'tx_date': tx_date,
        'tx_shares': tx_shares,
        'tx_pct': tx_pct,
        'existing_pledge_shares': existing_shares,
        'pre_encumbered_shares': pre_shares,
        'pre_encumbered_pct': pre_pct,
        'post_encumbered_shares': post_shares,
        'post_encumbered_pct': post_pct,
    }


def _extract_mps_sale_semantics(header: str, first_page: str, full_text: str) -> dict | None:
    """Detect proposed Minimum Public Shareholding (MPS) promoter sales cleanly."""
    scope = f'{header}\n{first_page[:2800]}\n{full_text[:4500]}'
    if not re.search(r'minimum\s+public\s+shareholding|\bmps\b', scope, re.I):
        return None
    if not re.search(r'\b(?:proposed\s+sale|intention\s+to\s+sell|proposing\s+to\s+sell|sell\s+(?:a\s+portion|up\s+to))\b', scope, re.I):
        return None
    seller_m = re.search(r'name\s+of\s+the\s+promoter\s+proposing\s+to\s+sell\s*[\[:|I]?\s*([A-Z][A-Za-z0-9&.,\s]{2,60}?)(?=\s*(?:\n|purpose|\||\]|$))', scope, re.I)
    if not seller_m:
        seller_m = re.search(r'informed\s+by\s+its\s+promoter,?\s+([A-Z][A-Za-z0-9&.,\s]{2,60}?),\s+of\s+its\s+intention', scope, re.I)
    shares_m = re.search(r'(?:proposed\s+sale\s+of|sell)\s+(?:up\s+to\s+)?([\d,]+)\s+(?:equity\s+)?shares', scope, re.I)
    total_m = re.search(r'total\s+paid[- ]?up\s+equity\s+share\s+capital[^0-9]{0,30}([\d,]+)\s+shares', scope, re.I)
    tx_shares = int(round(parse_indian_number(shares_m.group(1)) or 0)) or None if shares_m else None
    total_shares = int(round(parse_indian_number(total_m.group(1)) or 0)) or None if total_m else None
    pct = round(tx_shares / total_shares * 100.0, 2) if (tx_shares and total_shares and tx_shares < total_shares) else None
    if pct is None:
        rep_m = re.search(r'representing\s+(?:approx(?:imately)?\.?\s*)?(\d{1,2}(?:\.\d{1,4})?)\s*%\s+of\s+(?:the\s+)?total', scope, re.I)
        if rep_m:
            pct = round(float(rep_m.group(1)), 2)
    return {
        'seller': plain(seller_m.group(1)).strip(' ,.|[]') if seller_m else None,
        'proposed_shares_up_to': tx_shares,
        'total_shares': total_shares,
        'proposed_pct_of_equity': pct,
        'mps_target_pct': 25.0,
        'stage': 'proposed',
        'method': 'open_market_mps_compliance',
    }


def extract_event_frame(event: dict, pack: dict | None) -> dict:
    """Build a structured, source-grounded semantic frame BEFORE classification."""
    pages = (pack or {}).get('pages') or []
    raw_doc = '\n'.join(p.get('text') or '' for p in pages)
    first_page = plain(pages[0].get('text') or '') if pages else ''
    full_text = plain(raw_doc)
    header = plain(f"{event.get('title', '')} {event.get('description', '')}")

    xbrl = parse_xbrl_fields(raw_doc)
    action_stage = _extract_action_stage(header, first_page)
    cashflow_dir, concession = _extract_cashflow_direction(header, first_page, full_text)
    attribution = _extract_entity_attribution(header, first_page, full_text)
    novelty = _extract_novelty_stage(header, first_page)
    tribunal = _extract_tribunal_context(header, first_page, full_text)
    capacity = _extract_capacity_change(header, first_page, raw_doc, xbrl, company_name=event.get('title'))
    pledge = _extract_pledge_semantics(header, first_page, raw_doc)
    mps_sale = _extract_mps_sale_semantics(header, first_page, full_text)

    numeric_claims = []
    if concession and concession.get('outflow_value_cr'):
        numeric_claims.append({'role': 'upfront_concession_outflow_cr', 'value': concession['outflow_value_cr'], 'unit': 'INR_Cr'})
    if mps_sale:
        if mps_sale.get('proposed_shares_up_to'):
            numeric_claims.append({'role': 'proposed_mps_sale_shares', 'value': mps_sale['proposed_shares_up_to'], 'unit': 'shares'})
        if mps_sale.get('proposed_pct_of_equity') is not None:
            numeric_claims.append({'role': 'proposed_mps_sale_pct', 'value': mps_sale['proposed_pct_of_equity'], 'unit': 'percent'})
        numeric_claims.append({'role': 'statutory_mps_target_pct', 'value': 25.0, 'unit': 'percent'})
    if pledge:
        if pledge.get('tx_shares'):
            numeric_claims.append({'role': 'pledge_transacted_shares', 'value': pledge['tx_shares'], 'unit': 'shares'})
        if pledge.get('existing_pledge_shares'):
            numeric_claims.append({'role': 'existing_pledge_shares_context', 'value': pledge['existing_pledge_shares'], 'unit': 'shares'})
    if tribunal.get('claim_amount_inr'):
        numeric_claims.append({'role': 'tribunal_claim_or_book_value_inr', 'value': tribunal['claim_amount_inr'], 'unit': 'INR'})
    if capacity:
        if capacity.get('added') is not None:
            numeric_claims.append({'role': 'capacity_added', 'value': capacity['added'], 'unit': capacity['unit']})
        if capacity.get('before') is not None and capacity.get('after') is not None:
            numeric_claims.append({'role': 'capacity_before_after', 'before': capacity['before'], 'after': capacity['after'], 'unit': capacity['unit']})

    return {
        'action_stage': action_stage,
        'cashflow_direction': cashflow_dir,
        'entity_attribution': attribution,
        'novelty_stage': novelty,
        'tribunal_context': tribunal,
        'concession_semantics': concession,
        'capacity_change': capacity,
        'pledge_semantics': pledge,
        'mps_sale_semantics': mps_sale,
        'xbrl_fields': xbrl,
        'numeric_claims': numeric_claims,
    }
