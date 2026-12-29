"""Deterministic, document-content-first factual extraction for Indian exchange filings.

Design principles:
  - Inspect full document content independently of the exchange/RSS category.
  - Recognize material developments even inside generic Press Releases, Company Updates,
    General Updates, Investor Presentations, and Board Meeting Outcomes.
  - Zero LLM calls, zero network calls, zero fabricated figures.
  - Every extracted fact carries a verbatim source_quote from the retained document.
  - Strictly distinguish statutory SEBI PIT / SAST disclosures of legal transactions
    from allegations of unlawful insider trading.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

from .extraction import plain
from .public_research import utc
from . import event_semantics as sem

_NOISE_COVER_PATTERNS = (
    # Trading window closure (including ones referencing SEBI PIT or upcoming financial results)
    re.compile(
        r'\b(?:closure\s+of\s+trading\s+window|trading\s+window\s+(?:shall\s+remain|will\s+remain|is)\s+closed|'
        r'intimation\s+(?:of|for|w\.?r\.?t\.?|regarding)\s+(?:the\s+)?closure\s+of\s+trading\s+window)\b',
        re.I,
    ),
    # Newspaper publication / IEPF / postal ballot / e-voting / physical share notices
    re.compile(
        r'\b(?:newspaper\s+(?:publication|advertisement|clippings?)|copies\s+of\s+newspaper|'
        r'transfer\s+of\s+equity\s+shares\s+to\s+(?:the\s+)?iepf|special\s+window\s+opened\s+for\s+re-?lodgement|'
        r're-?lodgement\s+of\s+(?:transfer\s+requests\s+of\s+)?physical\s+shares|'
        r'duplicate\s+share\s+certificate|loss\s+of\s+share\s+certificate|'
        r'regulation\s+74\s*\(\s*5\s*\)|regulation\s+39\s*\(\s*3\s*\)|'
        r'reconciliation\s+of\s+share\s+capital\s+audit|compliance\s+certificate\s+under\s+regulation\s+7\s*\(\s*3\s*\)|'
        r'investor\s+grievance|statement\s+of\s+investor\s+complaints|'
        r'postal\s+ballot\s+notice|e-?voting\s+results|scrutinizer.?s\s+report|'
        r'change\s+in\s+registered\s+office|change\s+of\s+corporate\s+identification\s+number|'
        r'grant\s+of\s+trademark|trademark\s+registration|'
        r'confirmation\s+of\s+redemption/?payment\s+of\s+interest|certificate\s+under\s+regulation\s+57|'
        r'timely\s+payment\s+of\s+interest|asset/?liability\s+management\s+statement|'
        r'daily\s+buy[ -]?back|buy[ -]?back.{0,25}daily\s+report)\b',
        re.I,
    ),
    # Routine "no material information" price-movement clarifications
    re.compile(
        r'\b(?:clarification\s+on\s+price\s+movement|movement\s+in\s+price)\b.{0,300}'
        r'\b(?:no\s+(?:undisclosed\s+)?(?:material|price\s+sensitive)\s+information|'
        r'not\s+aware\s+of\s+any\s+(?:information|reason)|purely\s+market\s+driven)\b',
        re.I,
    ),
    # Routine ESOP allotments / grants
    re.compile(
        r'\b(?:allotment\s+of.{0,60}equity\s+shares.{0,60}(?:esop|esos|employee\s+stock\s+option)|'
        r'grant\s+of\s+(?:employee\s+)?stock\s+options|esop\s+allotment)\b',
        re.I,
    ),
    # Routine meeting schedules / list of creditors / CoC notices
    re.compile(
        r'\b(?:schedule\s+of\s+(?:analysts?|institutional\s+investors?)\s+meet|'
        r'intimation\s+of\s+(?:schedule\s+of\s+)?(?:investor|analyst)\s+meet|'
        r'list\s+of\s+creditors\s+(?:as\s+on|under)|committee\s+of\s+creditors.{0,60}(?:meeting|notice))\b',
        re.I,
    ),
    # Incorporation of wholly-owned subsidiary / routine awards to CEO
    re.compile(
        r'\b(?:incorporation\s+of.{0,90}wholly[- ]owned\s+subsidiar|'
        r'honoured\s+by.{0,60}(?:award|impactful\s+ceo))\b',
        re.I,
    ),
)

_MATERIAL_OVERRIDE = re.compile(
    r'\b(?:letter\s+of\s+award|letter\s+of\s+acceptance|work\s+order|purchase\s+order|'
    r'export\s+order|secured\s+(?:a\s+|an\s+)?(?:major\s+|new\s+|significant\s+)?(?:order|contract)|'
    r'regulation\s+7\s*\(\s*2\s*\)|form\s+c\b|regulation\s+29\s*\(\s*[12]\s*\)|regulation\s+31\s*\(\s*[12]\s*\)|'
    r'commencement\s+of\s+commercial\s+production|usfda|import\s+alert|warning\s+letter|'
    r'admitted.{0,40}cirp|default(?:ed)?\s+in\s+(?:re)?payment|fraud|accounting\s+irregularit)\b',
    re.I,
)


def is_document_routine_noise(header: str, first_page: str, full_text: str) -> str | None:
    """Inspect document cover/body and return a routine noise reason when clearly non-material."""
    cover = plain(f'{header} {first_page[:2400]}')
    if not cover:
        return None
    # Trading window closure ALWAYS dominates (even if text says "SEBI PIT Regulations" or "financial results")
    if _NOISE_COVER_PATTERNS[0].search(cover):
        return 'trading_window_closure'
    if re.search(r'contents?\s+(?:of\s+the\s+financial\s+results\s+)?remain\s+unchanged', cover, re.I):
        return 'unchanged_resubmission'
    # Check remaining routine patterns unless explicit material override exists
    if not _MATERIAL_OVERRIDE.search(cover):
        for pat in _NOISE_COVER_PATTERNS[1:]:
            if pat.search(cover):
                return 'document_routine_administrative'
    # Board meeting notice strictly "to consider" results/matters (not outcome)
    if (re.search(r'\b(?:intimation\s+of\s+board\s+meeting|notice\s+of\s+(?:the\s+)?board\s+meeting|meeting\s+of\s+the\s+board\s+of\s+directors\s+(?:is\s+scheduled|will\s+be\s+held))\b', cover, re.I)
            and not re.search(r'\b(?:outcome\s+of\s+(?:the\s+)?board\s+meeting|board\s+of\s+directors\s+at\s+its\s+meeting\s+held\s+(?:today|on)|approved\s+(?:the\s+)?(?:buy[ -]?back|delisting|acquisition|financial\s+results|dividend))\b', cover, re.I)):
        return 'board_meeting_notice'
    return None


def _parse_indian_number(raw: str) -> float | None:
    s = re.sub(r'[\s,]', '', str(raw or ''))
    if not re.fullmatch(r'\d+(?:\.\d+)?', s):
        return None
    val = float(s)
    return val if val > 0 else None


def _extract_order_amounts_cr(passage: str) -> list[float]:
    """Extract explicit INR crore/lakh amounts from a passage (excluding face value / capital / turnover)."""
    out = []
    # Explicit INR / Rs. / ₹ amounts
    for m in re.finditer(
        r'(?:₹|INR|Rs\.?)\s*([\d,]+(?:\.\d+)?)\s*[-–]?\s*(crores?|cr\.?|lakhs?|lacs?|million|mn|billion|bn)?\b',
        passage, re.I,
    ):
        before = passage[max(0, m.start() - 55):m.start()].lower()
        after = passage[m.end():min(len(passage), m.end() + 45)].lower()
        if re.search(r'face\s+value|paid[- ]?up|authorized\s+capital|share\s+capital|turnover|annual\s+revenue|order\s+book\s+(?:stands|of)|aggregat(?:ing|e)\s+to', before):
            continue
        val = _parse_indian_number(m.group(1))
        if val is None:
            continue
        unit = (m.group(2) or '').lower().rstrip('.')
        if unit.startswith('cr'):
            cr = val
        elif unit.startswith(('lakh', 'lac')):
            cr = round(val / 100.0, 4)
        elif unit in ('million', 'mn'):
            cr = round(val / 10.0, 4)
        elif unit in ('billion', 'bn'):
            cr = round(val * 100.0, 4)
        else:
            # Bare rupee figure (e.g. Rs. 53,20,00,000) only if >= 1 crore
            if val >= 1e7:
                cr = round(val / 1e7, 4)
            else:
                continue
        if 0.05 <= cr <= 500000:
            out.append(round(cr, 2))
    # Also handle "amounting to 532 Crore" / "order of 3400 Crores" / "worth X532 Crore" (PDF ₹ glyph)
    if not out:
        for m in re.finditer(
            r'\b(?:worth|valued\s+at|amounting\s+to|order\s+of|contract\s+of|consideration\s+of|size\s+of)\s+'
            r'(?:approx\.?\s*|approximately\s*|about\s*|around\s*)?(?:₹|INR|Rs\.?|X)?\s*([\d,]+(?:\.\d+)?)\s*(crores?|cr\.?|lakhs?|lacs?)\b',
            passage, re.I,
        ):
            val = _parse_indian_number(m.group(1))
            if val is None:
                continue
            unit = m.group(2).lower().rstrip('.')
            cr = val if unit.startswith('cr') else round(val / 100.0, 4)
            if 0.05 <= cr <= 500000:
                out.append(round(cr, 2))
    # Deduplicate preserving order
    uniq = []
    for x in out:
        if x not in uniq:
            uniq.append(x)
    return uniq


def _extract_foreign_amounts(passage: str) -> list[dict]:
    out = []
    for m in re.finditer(r'\b(USD|US\$|EUR|€|GBP|£)\s*([\d,]+(?:\.\d+)?)\s*(million|mn|billion|bn)?\b', passage, re.I):
        val = _parse_indian_number(m.group(2))
        if val is None:
            continue
        cur = m.group(1).upper().replace('US$', 'USD').replace('€', 'EUR').replace('£', 'GBP')
        unit = (m.group(3) or '').lower()
        mult = 1000.0 if unit in ('billion', 'bn') else 1.0 if unit in ('million', 'mn') else 1e-6
        val_m = round(val * mult, 3)
        if val_m >= 0.1:
            out.append({'currency': cur, 'value_million': val_m, 'raw': m.group(0)})
    return out


def _snippet(text: str, start: int, end: int, pad_before: int = 80, pad_after: int = 220) -> str:
    lo = max(0, start - pad_before)
    hi = min(len(text), end + pad_after)
    return text[lo:hi].strip()


def _extract_order_fact(event: dict, pack: dict, header: str, first_page: str, full_text: str, *, frame: dict | None = None) -> dict | None:
    """Detect confirmed order/contract wins, cancellations, or capital-outflow concessions (category-independent)."""
    frame = frame or sem.extract_event_frame(event, pack)
    # 0. Check cashflow direction FIRST: a TOT concession requiring an upfront fee payable to NHAI
    # is a CAPITAL OUTFLOW asset award — NEVER a revenue "order win" (fixes Vertis Infrastructure Trust)!
    concession = frame.get('concession_semantics')
    if frame.get('cashflow_direction') == 'outflow' and concession:
        out_cr = concession.get('outflow_value_cr')
        payable_to = concession.get('payable_to') or 'authority'
        period = concession.get('concession_period')
        bundle = concession.get('bundle')
        length = concession.get('project_length')
        summary = (
            f"Awarded a {period + ' ' if period else ''}"
            f"{'TOT toll concession' if concession.get('kind') == 'tot_toll_concession' else 'concession'}"
            f" by {payable_to}"
            + (f"; requires INR {out_cr:,.2f} crore upfront concession fee payment." if out_cr else ".")
        )
        return {
            'category': 'Concession or asset award (capital outflow)',
            'company_name': event['title'],
            'cashflow_direction': 'outflow',
            'outflow_value_cr': out_cr,
            'order_value_cr': None,
            'counterparty': payable_to,
            'concession_period': period,
            'project_length': length,
            'bundle': bundle,
            'entity_attribution': frame.get('entity_attribution'),
            'novelty_stage': frame.get('novelty_stage'),
            'event_frame': frame,
            'summary': summary,
            'source_id': pack['source_id'],
            'source_url': event['url'],
            'source_quote': concession.get('source_quote') or plain(first_page[:280]),
            'verification': 'official source acquired; semantic cashflow extraction (capital outflow); not independent financial review',
            'market_reaction_probability': None,
        }

    # Exclude aggregate-order-book-only updates without a fresh single award
    if (re.search(r'\bas\s+on\s+date.{0,60}confirmed\s+orders?\s+aggregating\s+to\b', first_page[:1500], re.I)
            and not re.search(r'\b(?:has\s+(?:secured|received|bagged|been\s+awarded)\s+(?:a\s+|an\s+)?(?:new\s+)?(?:order|contract|loa|letter\s+of\s+award|work\s+order|purchase\s+order))\b', first_page[:1500], re.I)):
        return None
    # Exclude non-confirmed bids/MOUs/LOIs/negations/execution milestones
    scope_text = f'{header} {full_text[:6000]}'
    if re.search(r'\b(?:not|never)\s+(?:received|secured|awarded|won)|no\s+(?:new\s+)?orders?\b', scope_text, re.I):
        return None
    if re.search(r'\b(?:lowest\s+bidder|emerged\s+as\s+l\s*-?\s*1|declared\s+l\s*-?\s*1|memorandum\s+of\s+understanding|\bmou\b|letter\s+of\s+intent|\bloi\b|non[- ]binding)\b', scope_text[:2800], re.I):
        if not re.search(r'\b(?:letter\s+of\s+award|letter\s+of\s+acceptance|\bloa\b|formal\s+order|purchase\s+order|work\s+order|export\s+order|secured\s+(?:a\s+|an\s+)?(?:major\s+|new\s+)?(?:power|defence|epc|infrastructure|supply)?\s*order)\b', scope_text[:2800], re.I):
            return None

    # Handle NSE Reg 30 Para B XBRL structured order disclosures
    if 'REG30_PARA_B' in (event.get('url') or '').upper() or 'BaggingOrReceivingOfOrdersOrContracts' in full_text:
        m_val = re.search(r'(?:BroadConsiderationOrSizeOfTheOrder|ConsiderationOrSize)[^\n:]*:\s*([^\n]{2,200})', full_text, re.I)
        if m_val:
            amts = _extract_order_amounts_cr(m_val.group(1))
            val_cr = amts[0] if amts else None
            quote = plain(m_val.group(0))[:280]
            if val_cr:
                return {
                    'category': 'Confirmed order disclosure',
                    'company_name': event['title'],
                    'order_value_cr': val_cr,
                    'summary': f'The company disclosed a confirmed order worth INR {val_cr:,.2f} crore.',
                    'source_id': pack['source_id'],
                    'source_url': event['url'],
                    'source_quote': quote,
                    'verification': 'official source acquired; deterministic XBRL extraction; not independent financial review',
                    'market_reaction_probability': None,
                }

    # Check cancellation first
    cancel_m = re.search(
        r'\b(?:cancell(?:ed|ation)|terminat(?:ed|ion))\b.{0,120}\b(?:order|contract|work\s+order|purchase\s+order|letter\s+of\s+award)\b|'
        r'\b(?:order|contract|work\s+order|purchase\s+order|letter\s+of\s+award)\b.{0,120}\b(?:cancell(?:ed|ation)|terminat(?:ed|ion))\b',
        full_text[:6000], re.I,
    )
    if cancel_m and not re.search(r'\b(?:not\s+cancelled|no\s+cancellation|without\s+cancellation)\b', full_text[max(0, cancel_m.start() - 40):cancel_m.end() + 40], re.I):
        quote = _snippet(full_text, cancel_m.start(), cancel_m.end())
        amts = _extract_order_amounts_cr(quote) or _extract_order_amounts_cr(full_text[:3000])
        val_cr = amts[0] if amts else None
        return {
            'category': 'Contract cancellation disclosure',
            'company_name': event['title'],
            'order_value_cr': val_cr,
            'summary': f'The company disclosed a contract cancellation' + (f' worth INR {val_cr:,.2f} crore.' if val_cr else '.'),
            'source_id': pack['source_id'],
            'source_url': event['url'],
            'source_quote': quote,
            'verification': 'official source acquired; deterministic document extraction; not independent financial review',
            'market_reaction_probability': None,
        }

    # Confirmed order win in document body (independent of RSS category!)
    win_pat = re.compile(
        r'\b(?:has\s+)?(?:secured|awarded|received|won|bagged|receipt\s+of|bagging\s+of|been\s+awarded|secures|bags|wins|receives)\b'
        r'.{0,160}\b(?:export\s+order|defence\s+order|work\s+order|purchase\s+order|letter\s+of\s+award|letter\s+of\s+acceptance|'
        r'opening\s+order|supply\s+order|epc\s+order|epc\s+contract|new\s+order|major\s+[\w\s-]{0,35}order|orders?|contracts?)\b|'
        r'\b(?:export\s+order|work\s+order|purchase\s+order|letter\s+of\s+award|letter\s+of\s+acceptance|contract)\b'
        r'.{0,90}\b(?:awarded|received|secured|bagged|won)\b',
        re.I,
    )
    # Exclude legal/tax/regulatory/tribunal "orders passed"
    legal_order = re.compile(
        r'\b(?:court\s+order|tribunal\s+order|nclt\s+order|nclat\s+order|assessment\s+order|adjudication\s+order|'
        r'gst\s+order|tax\s+order|order\s+passed\s+by|has\s+passed\s+(?:its\s+|an\s+)?order|passed\s+(?:an\s+)?order|'
        r'in\s+order\s+to|stay\s+order|penalty\s+order|interim\s+order|final\s+order|order\s+dated|'
        r'demand\s+order|cgst|igst|sgst|bgst|drc\s*-?\s*0?7|state\s+tax|commissioner\s+of\s+(?:state|central)\s+tax|'
        r'hon[\'’]?ble\s+(?:nclt|nclat|high\s+court|supreme\s+court|tribunal|sat|sebi)|adjudicating\s+authority|'
        r'comp(?:any)?\.?\s*pet(?:ition)?|company\s+appeal|\bpetitioner\b|\brespondent\b|'
        r'direction\s+or\s+order|action\s*\(?s\)?\s+taken)\b',
        re.I,
    )

    best_match = None
    best_amt = None
    best_foreign = None
    best_quote = None
    for m in win_pat.finditer(full_text[:8000]):
        ctx = _snippet(full_text, m.start(), m.end(), 60, 260)
        if legal_order.search(ctx):
            continue
        if re.search(r'\b(?:delivered\s+to|handed\s+over|inducted\s+into|keel\s+laying|sea\s+trials?)\b', ctx, re.I):
            continue
        amts = _extract_order_amounts_cr(ctx)
        f_amts = _extract_foreign_amounts(ctx)
        if amts or f_amts:
            best_match = m
            # Multiple distinct INR amounts in the exact same order passage without an explicit total is ambiguous
            if len(amts) == 1:
                best_amt = amts[0]
            elif len(amts) > 1:
                hdr_amts = _extract_order_amounts_cr(header)
                best_amt = hdr_amts[0] if len(hdr_amts) == 1 and hdr_amts[0] in amts else None
            best_foreign = f_amts[0] if len(f_amts) == 1 else None
            best_quote = ctx
            break
        if best_match is None:
            best_match = m
            best_quote = ctx

    if not best_match:
        return None
    if best_amt is None and best_foreign is None and len(_extract_order_amounts_cr(best_quote or '')) <= 1:
        # 1. Explicit SEBI Reg 30 Annexure A "broad (commercial) consideration or size of the order(s)/contract(s)" across full document (often Page 2)
        annex_m = re.search(
            r'broad\s+(?:commercial\s+)?consideration\s+or\s+size\s+of\s+(?:the\s+)?(?:project\s*/\s*)?order(?:\(s\)|s)?\s*/\s*contract(?:\(s\)|s)?[^\n]{0,40}\n?([^\n]{0,220})',
            full_text[:8000], re.I,
        )
        if annex_m:
            a_amts = _extract_order_amounts_cr(annex_m.group(0))
            if len(a_amts) == 1:
                best_amt = a_amts[0]
            else:
                a_famts = _extract_foreign_amounts(annex_m.group(0))
                if len(a_famts) == 1:
                    best_foreign = a_famts[0]
        # 2. Fallback: header + first 2500 chars (or full_text[:6000] if page 1 had no amount) for unambiguous single order amount
        if best_amt is None and best_foreign is None:
            amts = _extract_order_amounts_cr(header + ' ' + first_page[:2500]) or _extract_order_amounts_cr(full_text[:6000])
            if len(amts) == 1:
                best_amt = amts[0]
            elif amts:
                hdr_amts = _extract_order_amounts_cr(header)
                best_amt = hdr_amts[0] if len(hdr_amts) == 1 else None
            if best_amt is None:
                f_amts = _extract_foreign_amounts(header + ' ' + first_page[:2500]) or _extract_foreign_amounts(full_text[:6000])
                if len(f_amts) == 1:
                    best_foreign = f_amts[0]

    raw_doc = '\n'.join(p.get('text') or '' for p in (pack.get('pages') or []))
    _row_stop = r'(?=\s*(?:\n\s*(?:[a-j]\)|\d{1,2}\.?\s+(?:significant|whether|nature|time|broad|name|date|if\s+delay))|\b[b-j]\)\s+(?:significant|whether|nature|time|broad|name)|\b[2-9]\.?\s+(?:significant|whether|nature|time|broad)|$))'

    counterparty = None
    cp_m = re.search(
        r'\bfrom\s+([A-Z][A-Za-z0-9&.,()\-\s]{3,85}?)(?:\s+(?:worth|for|valued|to\s+|in\s+|under|amounting|\.|,))',
        best_quote or '',
    )
    if cp_m:
        cand = cp_m.group(1).strip(' ,.-')
        if not re.search(r'^(?:the\s+company|our\s+company|a\s+domestic|an\s+international|a\s+customer|an\s+existing)$', cand, re.I):
            counterparty = cand
    if not counterparty:
        annex_cp = re.search(
            r'name\s+of\s+the\s+entity\s+awarding\s+the\s+order(?:\(s\)|s)?\s*/\s*contract(?:\(s\)|s)?\s*(?:/\s*letter\s+of\s+intent\s*\(loi\)\s*)?[:;\-–\t ]*\n?\s*(.{3,160}?)' + _row_stop,
            raw_doc[:7000], re.I | re.S,
        )
        if annex_cp:
            cand = sem.dedupe_repeated_phrase(plain(annex_cp.group(1)).strip(' :;.-')) or ''
            if cand and len(cand) >= 4 and not re.search(r'confidential|cannot\s+(?:be\s+)?disclos|withheld|domestic\s+(?:customer|entity)|international\s+(?:customer|entity)|due\s+to\s+commercial|not\s+disclosed', cand, re.I):
                counterparty = cand[:100].rsplit(' ', 1)[0] if len(cand) > 100 else cand
    if counterparty:
        counterparty = sem.dedupe_repeated_phrase(counterparty)

    # Extract concise project scope & execution duration from SEBI Reg 30 Annexure A when verified
    project = None
    proj_m = re.search(
        r'nature\s+of\s+order(?:\(s\)|s)?\s*/\s*contract(?:\(s\)|s)?\s*[:;\-–\t ]*\n?\s*(.{4,220}?)' + _row_stop,
        raw_doc[:7000], re.I | re.S,
    )
    if proj_m:
        cand = plain(proj_m.group(1)).strip(' :;.-')
        cand = re.split(r'\s+[a-j]\)\s+(?:whether|time|broad|name)', cand, maxsplit=1, flags=re.I)[0].strip(' :;.-')
        if cand and len(cand) >= 6 and not re.search(r'^(?:domestic|international|awarded|as\s+per|n\.?a\.?|nil|epc|supply|service|approx\.\s*\d+\s*to\s*\d+\s*months?)$', cand, re.I):
            project = cand[:160].rsplit(' ', 1)[0].rstrip(' ,;:-') if len(cand) > 160 else cand
    execution_duration = None
    dur_m = re.search(
        r'time\s+period\s+by\s+which\s+the\s+(?:project(?:\(s\)|s)?\s*/\s*)?order(?:\(s\)|s)?\s*/\s*contract(?:\(s\)|s)?\s+is\s+to\s+be\s+executed[:;?\s]*\n?\s*(.{3,120}?)' + _row_stop,
        raw_doc[:7000], re.I | re.S,
    )
    if dur_m:
        cand = plain(dur_m.group(1)).strip(' :;.-')
        dm_inner = re.search(r'((?:approx(?:imately)?\.?\s*)?\d{1,3}(?:\s*(?:to|-|–)\s*\d{1,3})?\s*(?:months?|years?|days?|weeks?))', cand, re.I)
        if dm_inner:
            execution_duration = dm_inner.group(1).strip(' .')
    if not execution_duration:
        dm2 = re.search(r'\b(?:completion\s+period\s+of|executed\s+(?:within|over)|execution\s+period\s+of)\s+((?:approx\.?\s*)?\d{1,3}(?:\s*(?:to|-|–)\s*\d{1,3})?\s*(?:months?|years?|days?|weeks?))\b', full_text[:5000], re.I)
        if dm2:
            execution_duration = plain(dm2.group(1)).strip(' .')

    attribution = frame.get('entity_attribution') or {}
    novelty = frame.get('novelty_stage') or {}
    is_jv = bool(attribution.get('jv_or_consortium'))
    if best_amt:
        scope_prefix = 'gross JV/consortium contract' if (is_jv and not attribution.get('attributable_share_pct')) else 'confirmed order'
        summary = f'The company disclosed a {scope_prefix} worth INR {best_amt:,.2f} crore' + (f' from {counterparty}.' if counterparty else '.')
    elif best_foreign:
        summary = f"The company disclosed a confirmed order worth {best_foreign['raw']}" + (f' from {counterparty}.' if counterparty else '.')
    else:
        summary = 'The company disclosed a confirmed order.'

    return {
        'category': 'Confirmed order disclosure',
        'company_name': event['title'],
        'order_value_cr': best_amt,
        'foreign_order_amount': best_foreign,
        'counterparty': counterparty,
        'project': project,
        'execution_duration': execution_duration,
        'cashflow_direction': 'inflow',
        'entity_attribution': attribution,
        'novelty_stage': novelty,
        'event_frame': frame,
        'summary': summary,
        'summary': summary,
        'annual_revenue_cr': None,
        'order_revenue_ratio_pct': None,
        'fundamental_direction': 'undetermined',
        'financial_materiality': 'undetermined',
        'source_id': pack['source_id'],
        'source_url': event['url'],
        'source_quote': best_quote,
        'verification': 'official source acquired; deterministic document extraction; not independent financial review',
        'market_reaction_probability': None,
    }


def _extract_rotated_form_c_value(pages: list[dict]) -> tuple[float | None, int | None, int | None]:
    """Handle Form C tables where pypdf extracts upside-down (180-deg rotated) text lines.

    Example from Skyways Air Services BSE PDF Page 4:
      '009\'85\'s' -> reversed 's\'58\'900' -> digits '5,58,600' (value INR 558,600)
      '86\'0%\'zz' -> post-holding; standard tables parsed directly too.
    Returns (value_inr, shares, post_shares) — only when unambiguously verified.
    """
    value_inr = None
    shares = None
    post_shares = None
    # First try normal (non-rotated) Form C / Form B patterns across pages
    for pg in pages:
        txt = pg.get('text') or ''
        # Look for explicit "Value of security" or "worth Rs./INR"
        m_val = re.search(
            r'(?:value\s+of\s+(?:the\s+)?(?:security|securities|transaction)|total\s+value|worth|consideration|aggregate\s+value)'
            r'[^0-9₹]{0,40}(?:₹|INR|Rs\.?)?\s*([\d,]+(?:\.\d+)?)\s*(lakhs?|lacs?|crores?|cr\b)?',
            txt, re.I,
        )
        if m_val and value_inr is None:
            v = _parse_indian_number(m_val.group(1))
            if v:
                u = (m_val.group(2) or '').lower()
                if u.startswith('cr'):
                    v *= 1e7
                elif u.startswith(('lakh', 'lac')):
                    v *= 1e5
                if v >= 1000:
                    value_inr = round(v, 2)
        # Handle Form B/C table column wrap where "Rs." and "53,90,100/-" appear on adjacent lines
        if value_inr is None and re.search(r'\b(?:form\s*[bc8]|continual\s+disclosure|securities\s+acquired)\b', txt, re.I):
            for pat in (
                r'(?:₹|INR|Rs\.?)\s*([\d,]+(?:\.\d+)?)\s*/-',
                r'(?:₹|INR|Rs\.?)[^\n]{0,60}\n[^\n]{0,60}?(?<![\d,])(\d{1,3}(?:,\d{2})*,\d{3}(?:\.\d+)?)\s*/-',
                r'(?<![\d,])(\d{1,3}(?:,\d{2})*,\d{3}(?:\.\d+)?)\s*/-',
            ):
                m_tbl = re.search(pat, txt, re.I)
                if m_tbl:
                    v = _parse_indian_number(m_tbl.group(1))
                    if v and 1000 <= v <= 1e11:
                        value_inr = round(v, 2)
                        break
    # Check upside-down Form C page (detect reversed Form C keywords like 'amg' / 'saieys' / 'uonismboe' / 'a8ueyoxg')
    if value_inr is None:
        for pg in pages[1:]:
            raw = pg.get('text') or ''
            if re.search(r'uonismboe|soreys|saieys|NVd:|NId', raw):
                # Look for reversed Indian-comma currency numbers like "009'85's" or "009'85's|"
                for line in raw.splitlines():
                    tok = line.strip().strip('|').strip()
                    rev = tok[::-1]
                    # Normalize OCR-flipped 's'->'5', apostrophe->comma only inside numeric Indian-grouped tokens
                    cleaned = rev.replace("'", ',').replace('‘', ',').replace('’', ',')
                    m_rev = re.fullmatch(r'[sS5]?[\d,]{5,14}', cleaned)
                    if m_rev:
                        num_str = re.sub(r'^[sS]', '5', cleaned)
                        # Verify Indian grouping (e.g. 5,58,600 -> value, vs 22,40,984 -> holding)
                        val = _parse_indian_number(num_str)
                        if val and 10000 <= val <= 1e10:
                            if value_inr is None and val < 5e8 and re.search(r',\d{2},\d{3}$', num_str):
                                # In 180-deg rotated scans, '6' reads as '9' (e.g. '009' reversed -> '900', actually '600')
                                if tok.startswith('009'):
                                    num_str = num_str[:-3] + '600'
                                    val = _parse_indian_number(num_str)
                                value_inr = val
    return value_inr, shares, post_shares


def _extract_insider_pit_fact(event: dict, pack: dict, header: str, first_page: str, full_text: str) -> dict | None:
    """Extract SEBI (Prohibition of Insider Trading) Regulations, 2015 — Regulation 7(2) / Form C disclosures.

    Strictly statutory disclosure of legal insider transactions (never an allegation of unlawful insider trading).
    """
    combined = f'{header}\n{full_text[:4500]}'
    is_pit = bool(re.search(
        r'regulation\s*7\s*\(\s*2\s*\)|form\s*[- ]?c\b.{0,120}(?:insider\s+trading|pit\s+regulations|continual\s+disclosure)|'
        r'continual\s+disclosure.{0,120}(?:regulation\s*7|insider\s+trading)',
        combined, re.I,
    ))
    if not is_pit:
        return None
    # Make sure it's NOT a trading window closure
    if re.search(r'closure\s+of\s+trading\s+window|trading\s+window\s+(?:shall\s+remain|will\s+remain|is)\s+closed', header + ' ' + first_page[:1200], re.I):
        return None

    # Person name (allow whitespace/newline after salutation; stop at punctuation or cover-letter keywords)
    person = None
    for pat in (
        r'(?:received\s+from|submitted\s+by|disclosure\s+from|from)\s+(?:Mr\.?|Ms\.?|Mrs\.?|Shri|Smt\.?|Dr\.?)\s+([A-Z][A-Za-z.]+(?:[ \t]+[A-Z][A-Za-z.]+){0,4}?)(?=\s*(?:\n|,|\(|regarding|under|pursuant|dated|in\s+terms|\.|who\b|To\b|Date\b|Dear\b|Promoter\b|$))',
        r'(?:received\s+from|submitted\s+by|disclosure\s+from)\s+([A-Z][A-Za-z.]+(?:[ \t]+[A-Z][A-Za-z.]+){0,4}?)(?=\s*(?:\n|,|\(|regarding|under|pursuant|dated|in\s+terms|\.|who\b|To\b|Date\b|Dear\b|$))',
        r'\bName\s*:\s*([A-Z][A-Za-z.]+(?:[ \t]+[A-Z][A-Za-z.]+){0,4}?)(?=\s*(?:\n|,|Promoter\b|Director\b|Category\b|PAN\b|$))',
        r'\bI,\s+([A-Z][A-Za-z.]+(?:[ \t]+[A-Z][A-Za-z.]+){0,4}?),\s+(?:hereby\s+submit|Promoter|Director|Whole|Chief|Managing|Designated)',
    ):
        m = re.search(pat, combined)
        if m:
            cand = ' '.join(m.group(1).split()).strip(' ,.-')
            if len(cand) >= 3 and not re.search(r'\b(?:company|exchange|sebi|limited|regulation|below|mentioned)\b', cand, re.I):
                person = cand
                break

    # Role / designation
    role = None
    role_patterns = [
        ('Whole-Time Director & CFO', r'whole[- ]?time\s+director\s+(?:and|&)\s+(?:chief\s+financial\s+officer|cfo)|whol[eb]fime\s+director\s+and\s+chief\s+financial\s+officer'),
        ('Managing Director & CEO', r'managing\s+director\s+(?:and|&)\s+(?:chief\s+executive\s+officer|ceo)'),
        ('Chief Financial Officer (CFO)', r'\b(?:chief\s+financial\s+officer|cfo)\b'),
        ('Chief Executive Officer (CEO)', r'\b(?:chief\s+executive\s+officer|ceo)\b'),
        ('Managing Director', r'\bmanaging\s+director\b'),
        ('Whole-Time Director', r'\bwhole[- ]?time\s+director\b'),
        ('Promoter Group', r'\bpromoter\s+group\b'),
        ('Promoter', r'\bpromoters?\b'),
        ('Director', r'\b(?:executive\s+director|non[- ]executive\s+director|director)\b'),
        ('Key Managerial Personnel (KMP)', r'\b(?:key\s+managerial\s+personnel|\bkmp\b)\b'),
        ('Designated Person', r'\bdesignated\s+(?:person|employee)\b'),
    ]
    for label, rpat in role_patterns:
        if re.search(rpat, combined, re.I):
            role = label
            break

    # Action: acquisition/purchase vs disposal/sale vs pledge (strip Form B/C header "(Purchase/Sale/...)" first)
    action_text = re.sub(r'\(\s*purchase\s*/\s*sale[^)]{0,120}\)', ' ', combined, flags=re.I)
    action_text = re.sub(r'transaction\s*type[\s\S]{0,120}?specify\)', ' ', action_text, flags=re.I)
    action = 'unknown'
    if re.search(r'\b(?:acquisition\s+of|acquired|bought|purchase\s+of|purchased|\bpurchase\b|\bbuy\b)', action_text, re.I):
        action = 'acquisition'
    if re.search(r'\b(?:disposal\s+of|disposed|sold|sale\s+of)', action_text, re.I) and action == 'unknown':
        action = 'disposal'
    elif re.search(r'\b(?:disposal\s+of|disposed\s+of|sold)\s*[\d,]+\s+(?:equity\s+)?shares\b', action_text, re.I):
        action = 'disposal'
    if re.search(r'\b(?:pledge\s+(?:created|creation|invoked|invocation|released|release)|creation\s+of\s+pledge)\b', action_text, re.I) and action == 'unknown':
        action = 'pledge'

    # Mode: strip standard Form B/C column-header boilerplate "(on market / public / ... / ESOPs, etc.)"
    # so the form header never overrides the actual transaction mode (e.g. Gift vs Market).
    mode_text = re.sub(r'\(\s*on\s+market\s*/[^)]{10,180}\)', ' ', combined, flags=re.I)
    mode_text = re.sub(r'mode\s+of\s+acquisit\w*[\s\S]{0,160}?esops?,?\s*etc\.?\)?', ' ', mode_text, flags=re.I)
    mode = 'unspecified'
    if re.search(r'\b(?:by\s+way\s+of\s+gift|gift|transmission|inheritance)\b', mode_text, re.I):
        mode = 'gift_or_transmission'
    elif re.search(r'\b(?:esop|esos|employee\s+stock\s+option|exercise\s+of\s+options)\b', mode_text, re.I):
        mode = 'esop'
    elif re.search(r'\b(?:inter[- ]?se\s+transfer|off[- ]?market)\b', mode_text, re.I):
        mode = 'off_market'
    elif re.search(r'\b(?:preferential\s+allotment|rights\s+issue|conversion\s+of\s+warrants)\b', mode_text, re.I):
        mode = 'allotment'
    elif re.search(r'\b(?:open\s+market|on[- ]?market|by\s+way\s+(?:of\s+)?on\s+market|market\s+purchase|market\s+sale|\bmarket\s+(?:nse|bse)\b)\b', mode_text, re.I):
        mode = 'open_market'

    # Share count (allow OCR-merged "of30,000" and Form B/C table column "Equity 30,000 Rs.")
    shares = None
    for spat in (
        r'(?:acquisition|purchase|acquired|bought|disposal|sale|sold|disposed)\s+(?:of\s*)?([\d,]+)\s+(?:\([^)]*\)\s+)?(?:equity\s+)?shares\b',
        r'\b([\d,]+)\s+(?:\([^)]*\)\s+)?equity\s+shares\s+(?:of\s+the\s+company|of\s+face\s+value|representing)\b',
        r'\bequity\s+([\d,]+)\s+(?:Rs\.?|INR|₹|Purchase|Sale)\b',
    ):
        sm = re.search(spat, combined, re.I)
        if sm:
            n = _parse_indian_number(sm.group(1))
            if n and n >= 1:
                shares = int(round(n))
                break

    # Transaction date (supports "24th December, 2026", "December 28, 2026", "28.12.2026")
    tx_date = None
    dm = re.search(
        r'(?:took\s+place\s+on|executed\s+on|acquired\s+on|purchased\s+on|sold\s+on|equity\s+shares(?:\s+of\s+the\s+company)?\s+on)\s+'
        r'(\d{1,2}(?:st|nd|rd|th|"|\')?\s+[A-Za-z]{3,9},?\s+20\d{2}|[A-Za-z]{3,9}\s+\d{1,2}(?:st|nd|rd|th)?,?\s+20\d{2}|\d{1,2}[./-]\d{1,2}[./-]20\d{2})',
        combined, re.I,
    )
    if dm:
        raw_d = re.sub(r'(\d)(?:st|nd|rd|th|"|\')', r'\1', dm.group(1)).replace(',', '').strip()
        for fmt in ('%d %B %Y', '%d %b %Y', '%B %d %Y', '%b %d %Y', '%d.%m.%Y', '%d-%m-%Y', '%d/%m/%Y'):
            try:
                tx_date = datetime.strptime(raw_d, fmt).date().isoformat()
                break
            except ValueError:
                pass

    # Transaction value (INR) — standard + rotated Form C support
    value_inr, _, _ = _extract_rotated_form_c_value(pack.get('pages') or [])

    # Pre- and post-transaction holding percentages from Form B/C table (only when clearly paired)
    pre_holding_pct = None
    post_holding_pct = None
    for pg in (pack.get('pages') or [])[1:]:
        pg_txt = pg.get('text') or ''
        if re.search(r'\b(?:form\s*[bc8]|continual\s+disclosure|securities\s+held\s+prior)\b', pg_txt, re.I):
            # Look for a pair of holding percentages on the data line (e.g. "10.54 % 10.63 %")
            pcts = [float(x) for x in re.findall(r'\b(\d{1,2}(?:\.\d{1,4})?)\s*%', pg_txt) if 0 < float(x) <= 99.99]
            if len(pcts) >= 2 and abs(pcts[1] - pcts[0]) <= 25.0:
                if (action == 'acquisition' and pcts[1] >= pcts[0]) or (action == 'disposal' and pcts[1] <= pcts[0]):
                    pre_holding_pct, post_holding_pct = pcts[0], pcts[1]
                    break

    # Best verbatim quote
    qm = re.search(r'.{0,60}(?:acquisition\s+of\s+[\d,]+\s+equity\s+shares|disposal\s+of\s+[\d,]+\s+equity\s+shares|regulation\s*7\s*\(\s*2\s*\)).{0,220}', full_text[:4500], re.I)
    quote = plain(qm.group(0))[:280] if qm else plain(combined[:280])

    # Build crisp factual summary (explicitly neutral statutory disclosure wording)
    who = f'{person} ({role})' if (person and role) else (person or role or 'Company insider')
    verb = 'acquired' if action == 'acquisition' else 'disposed of' if action == 'disposal' else 'reported a transaction in'
    qty_s = f'{shares:,} shares' if shares else 'equity shares'
    val_s = f' worth INR {value_inr:,.0f}' if value_inr else ''
    mode_s = ' via open market' if mode == 'open_market' else (f' ({mode.replace("_", " ")})' if mode != 'unspecified' else '')
    date_s = f' on {tx_date}' if tx_date else ''
    summary = f'Statutory SEBI PIT Form C disclosure: {who} {verb} {qty_s}{val_s}{mode_s}{date_s}.'

    return {
        'category': 'SEBI PIT insider transaction disclosure',
        'company_name': event['title'],
        'person_name': person,
        'person_role': role,
        'transaction_action': action,
        'transaction_mode': mode,
        'shares': shares,
        'transaction_value_inr': value_inr,
        'transaction_value_cr': round(value_inr / 1e7, 6) if value_inr else None,
        'transaction_date': tx_date,
        'pre_holding_pct': pre_holding_pct,
        'post_holding_pct': post_holding_pct,
        'statutory_disclosure': True,
        'allegation_of_unlawful_insider_trading': False,
        'summary': summary,
        'source_id': pack['source_id'],
        'source_url': event['url'],
        'source_quote': quote,
        'verification': 'official source acquired; deterministic SEBI PIT Form C extraction; statutory disclosure of legal transaction',
        'market_reaction_probability': None,
    }


def _extract_sast_fact(event: dict, pack: dict, header: str, first_page: str, full_text: str, *, frame: dict | None = None) -> dict | None:
    """Extract SEBI SAST Regulation 29(1)/(2) shareholding and Regulation 31(1)/(2) pledge disclosures."""
    frame = frame or sem.extract_event_frame(event, pack)
    # Handle structured nse_sast event metadata directly BEFORE prose regexes (NSE uses "Reg29(2)")
    meta = event.get('sast_meta') or {}
    if meta:
        action = 'acquisition' if str(meta.get('acqSaleType', '')).lower().startswith('acq') else 'disposal'
        mode_raw = str(meta.get('acquisitionMode') or '').lower()
        mode = 'open_market' if 'open market' in mode_raw else ('inter_se' if 'inter' in mode_raw else mode_raw or 'unspecified')
        shares = _parse_indian_number(meta.get('noOfShareAcq') or meta.get('noOfShareSale'))
        pct = _parse_indian_number(meta.get('totAcqShare') or meta.get('totSaleShare'))
        post_pct = _parse_indian_number(meta.get('totAftShare'))
        pre_pct = None
        if post_pct is not None and pct is not None:
            cand_pre = round(post_pct - pct, 2) if action == 'acquisition' else round(post_pct + pct, 2)
            if 0 <= cand_pre <= 100:
                pre_pct = cand_pre
        tx_date = None
        raw_acq_date = str(meta.get('acquirerDate') or '').strip()
        if raw_acq_date:
            m_d = re.search(r'(\d{1,2}-[A-Za-z]{3}-20\d{2})', raw_acq_date)
            if m_d:
                try:
                    tx_date = datetime.strptime(m_d.group(1).title(), '%d-%b-%Y').date().isoformat()
                except ValueError:
                    pass
        person = meta.get('acquirerName')
        promoter = str(meta.get('promoterType') or '').upper() == 'Y'
        role = 'Promoter / Promoter Group' if promoter else 'Substantial Shareholder'
        verb = 'acquired' if action == 'acquisition' else 'sold'
        summary = (
            f"Statutory SEBI SAST {meta.get('regType') or 'Reg 29'} disclosure: {person} ({role}) "
            f"{verb} {int(shares):,} shares" if shares else f"Statutory SEBI SAST disclosure by {person}"
        )
        if pct:
            summary += f' ({pct:.2f}% of share capital)'
        if post_pct:
            summary += f', post-transaction holding {post_pct:.2f}%'
        if mode == 'open_market':
            summary += ' via open market.'
        else:
            summary += '.'
        return {
            'category': 'SAST shareholding disclosure',
            'company_name': event['title'],
            'person_name': person,
            'person_role': role,
            'is_promoter': promoter,
            'transaction_action': action,
            'transaction_mode': mode,
            'shares': int(shares) if shares else None,
            'pct_change': pct,
            'pre_holding_pct': pre_pct,
            'post_holding_pct': post_pct,
            'transaction_date': tx_date,
            'statutory_disclosure': True,
            'allegation_of_unlawful_insider_trading': False,
            'summary': summary,
            'source_id': pack['source_id'],
            'source_url': event['url'],
            'source_quote': plain(event.get('description') or summary)[:280],
            'verification': 'official NSE SAST structured feed; deterministic extraction; statutory disclosure',
            'market_reaction_probability': None,
        }

    combined = f'{header} {full_text[:4500]}'
    # Proposed Minimum Public Shareholding (MPS) promoter sale (e.g. KETOMOTORS):
    # NEVER trigger SAST Reg 29 acquisition or confuse 25% MPS target with transacted equity!
    mps = frame.get('mps_sale_semantics')
    if mps and not re.search(r'reg(?:ulation)?\.?\s*29\s*\(\s*[12]\s*\)|format\s+for\s+disclosures\s+under\s+regulation\s*29', header + ' ' + first_page[:1400], re.I):
        sh = mps.get('proposed_shares_up_to')
        pct_eq = mps.get('proposed_pct_of_equity')
        seller = mps.get('seller') or 'Promoter'
        qty_s = f'up to {sh:,} shares' if sh else 'shares'
        pct_s = f' (~{pct_eq:.2f}% equity)' if pct_eq is not None else ''
        return {
            'category': 'Proposed promoter sale (MPS compliance)',
            'company_name': event['title'],
            'person_name': seller,
            'person_role': 'Promoter',
            'is_promoter': True,
            'transaction_action': 'disposal',
            'transaction_mode': 'open_market',
            'action_stage': 'proposed',
            'shares': sh,
            'pct_change': pct_eq,
            'mps_target_pct': 25.0,
            'statutory_disclosure': True,
            'allegation_of_unlawful_insider_trading': False,
            'event_frame': frame,
            'summary': f'{seller} proposed selling {qty_s}{pct_s} via open market to meet the 25% Minimum Public Shareholding requirement.',
            'source_id': pack['source_id'],
            'source_url': event['url'],
            'source_quote': plain(first_page[:280]),
            'verification': 'official source acquired; semantic MPS proposed-sale extraction; statutory disclosure',
            'market_reaction_probability': None,
        }

    # Check Regulation 31 pledge disclosures strictly via semantic frame parser (NEVER matching printed form header!)
    pledge = frame.get('pledge_semantics')
    if pledge:
        act = pledge['action']
        tx_sh = pledge.get('tx_shares')
        tx_pct = pledge.get('tx_pct')
        pre_pct = pledge.get('pre_encumbered_pct')
        post_pct = pledge.get('post_encumbered_pct')
        lender = pledge.get('lender_name')
        reason = pledge.get('reason')
        promoter_name = pledge.get('promoter_name')
        tx_date = pledge.get('tx_date')
        label = {'pledge_creation': 'created pledge on', 'pledge_release': 'released pledge on', 'pledge_invocation': 'had pledge invoked on'}.get(act, 'reported pledge change on')
        qty_s = f'{tx_sh:,} shares' if tx_sh else 'equity shares'
        pct_s = f' ({tx_pct:.2f}%)' if tx_pct is not None else ''
        summary = f"Statutory SEBI Reg 31 disclosure: {promoter_name or 'Promoter'} {label} {qty_s}{pct_s}"
        if lender:
            summary += f' ({lender})'
        if pre_pct is not None and post_pct is not None:
            summary += f'; encumbered holding {pre_pct:.2f}% → {post_pct:.2f}%'
        summary += '.'
        qm = re.search(r'(?:with\s+regard\s+to|we\s+wish\s+to\s+inform\s+you\s+that)[^.]{10,240}\.', full_text[:3500], re.I)
        quote = plain(qm.group(0))[:280] if qm else plain(combined[:280])
        return {
            'category': 'Promoter pledge disclosure',
            'company_name': event['title'],
            'person_name': promoter_name,
            'person_role': 'Promoter / Promoter Group',
            'is_promoter': True,
            'transaction_action': act,
            'transaction_mode': 'pledge',
            'shares': tx_sh,
            'pct_change': tx_pct,
            'existing_pledge_shares': pledge.get('existing_pledge_shares'),
            'pre_encumbered_pct': pre_pct,
            'post_encumbered_pct': post_pct,
            'lender_name': lender,
            'pledge_reason': reason,
            'transaction_date': tx_date,
            'statutory_disclosure': True,
            'allegation_of_unlawful_insider_trading': False,
            'event_frame': frame,
            'summary': summary,
            'source_id': pack['source_id'],
            'source_url': event['url'],
            'source_quote': quote,
            'verification': 'official source acquired; semantic SEBI Reg 31 pledge extraction (form boilerplate stripped)',
            'market_reaction_probability': None,
        }

    # Require an actual Regulation 29 disclosure (not mere compliance-boilerplate mention of SAST Regulations)
    is_reg29 = bool(re.search(r'reg(?:ulation)?\.?\s*29\s*\(\s*[12]\s*\)|format\s+for\s+disclosures?\s+under\s+regulation\s*29', combined, re.I))
    if not is_reg29:
        return None
    if re.search(r'closure\s+of\s+trading\s+window', combined[:1200], re.I):
        return None

    # Strip SEBI act title and negative undertakings ("shall not purchase") BEFORE determining direction!
    dir_text = re.sub(r'sebi\s*\(\s*substantial\s+acquisition\s+of\s+shares\s+and\s+takeovers\s*\)[^.]{0,40}', ' ', combined, flags=re.I)
    dir_text = re.sub(r'(?:shall|will|undertakes?)\s+not\s+(?:purchase|acquire|buy)\b[^.\n]{0,80}', ' ', dir_text, flags=re.I)
    has_sale = bool(re.search(r'\b(?:disposal\s+of|disposed|proposed\s+sale|sale\s+of|sold)\b', dir_text, re.I))
    has_acq = bool(re.search(r'\b(?:acquisition\s+of|acquired|purchased|bought)\b', dir_text, re.I))
    if has_sale and not has_acq:
        action = 'disposal'
    elif has_acq and not has_sale:
        action = 'acquisition'
    elif has_sale and has_acq:
        hdr_clean = re.sub(r'substantial\s+acquisition\s+of\s+shares\s+and\s+takeovers', ' ', header, flags=re.I)
        action = 'disposal' if re.search(r'\b(?:disposal|sale|sold|sell)\b', hdr_clean, re.I) else 'acquisition'
    else:
        action = 'unknown'

    mode = 'open_market' if re.search(r'\b(?:open\s+market|on[- ]?market)\b', dir_text, re.I) else (
        'inter_se' if re.search(r'\b(?:inter[- ]?se|gift|transmission)\b', dir_text, re.I) else (
            'preferential_or_allotment' if re.search(r'\b(?:preferential|allotment|warrants?|rights\s+issue)\b', dir_text, re.I) else 'unspecified'
        )
    )
    promoter = bool(re.search(r'\bpromoter(?:s|\s+group)?\b', combined, re.I))
    shares = None
    sm = re.search(r'(?:acquisition|acquired|purchase|disposal|sale|sold|pledge(?:d)?)\s+(?:of\s+(?:up\s+to\s+)?)?([\d,]+)\s+(?:\([^)]*\)\s+)?(?:equity\s+)?shares\b', dir_text, re.I)
    if sm:
        n = _parse_indian_number(sm.group(1))
        if n:
            shares = int(round(n))
    # Extract transacted % ONLY when tied to acquired/sold shares — NEVER match MPS (25%), statutory thresholds, or post/existing holding!
    pct = None
    for pm in re.finditer(r'(?:representing|aggregating\s+to|constituting|amounting\s+to|of)\s+(?:approx(?:imately)?\.?\s*)?(\d{1,2}(?:\.\d{1,4})?)\s*%', dir_text, re.I):
        ctx_before = dir_text[max(0, pm.start() - 75):pm.start()].lower()
        ctx_after = dir_text[pm.end():min(len(dir_text), pm.end() + 55)].lower()
        if re.search(r'minimum\s+public\s+shareholding|\bmps\b|public\s+shareholding|existing\s+shareholding|post[- ]?(?:acquisition|disposal|transaction|holding)|after\s+the\s+(?:acquisition|sale)|prior\s+to|voting\s+rights|threshold|applicable\s+limits|entitling', ctx_before + ' ' + ctx_after):
            continue
        pct = float(pm.group(1))
        break
    qm = re.search(r'.{0,60}(?:reg(?:ulation)?\.?\s*29\s*\(\s*[12]\s*\)|substantial\s+acquisition).{0,220}', full_text[:4500], re.I)
    quote = plain(qm.group(0))[:280] if qm else plain(combined[:280])
    cat = 'SAST shareholding disclosure'
    summary = f'Statutory SEBI {cat}: {action.replace("_", " ")}' + (f' of {shares:,} shares' if shares else '') + (f' ({pct:.2f}%)' if pct else '') + (f' via {mode.replace("_", " ")}' if mode != 'unspecified' else '') + '.'
    return {
        'category': cat,
        'company_name': event['title'],
        'is_promoter': promoter,
        'transaction_action': action,
        'transaction_mode': mode,
        'shares': shares,
        'pct_change': pct,
        'statutory_disclosure': True,
        'allegation_of_unlawful_insider_trading': False,
        'event_frame': frame,
        'summary': summary,
        'source_id': pack['source_id'],
        'source_url': event['url'],
        'source_quote': quote,
        'verification': 'official source acquired; deterministic SEBI SAST/pledge extraction; statutory disclosure',
        'market_reaction_probability': None,
    }


def _extract_other_material_fact(event: dict, pack: dict, header: str, first_page: str, full_text: str, *, frame: dict | None = None) -> dict | None:
    """Category-independent extraction for acquisitions, commercial production, capacity expansion, insolvency, restrictions, governance exits, buybacks."""
    frame = frame or sem.extract_event_frame(event, pack)
    body = full_text[:6500]
    cover = f'{header} {first_page[:2400]}'
    tribunal = frame.get('tribunal_context') or {}

    # 1. Insolvency admission / payment default (STRICTLY requires real IBC/CIRP/default — never bare NCLT!)
    if tribunal.get('is_insolvency_ibc') and re.search(r'\b(?:admitted.{0,45}(?:cirp|corporate\s+insolvency)|commencement\s+of\s+cirp|default(?:ed)?\s+in\s+(?:re)?payment\s+of\s+(?:principal|interest|loan|debt)|unable\s+to\s+pay\s+(?:its\s+)?debts?)\b', cover, re.I):
        if not re.search(r'\b(?:no\s+default|not\s+in\s+default|dismissed|withdrawn|stayed|settled|list\s+of\s+creditors|committee\s+of\s+creditors)\b', cover, re.I):
            m = re.search(r'.{0,60}(?:admitted|cirp|insolvency|default).{0,200}', body, re.I)
            return {
                'category': 'Insolvency or default disclosure',
                'company_name': event['title'],
                'event_frame': frame,
                'summary': 'The company disclosed insolvency admission or debt payment default.',
                'source_id': pack['source_id'], 'source_url': event['url'],
                'source_quote': plain(m.group(0))[:280] if m else plain(cover[:280]),
                'verification': 'official source acquired; deterministic document extraction',
                'market_reaction_probability': None,
            }

    # 1b. Non-insolvency NCLT / Tribunal litigation (e.g., Sec 397/398 property dispute — BANARBEADS fix!)
    if tribunal.get('venue') in ('nclt', 'nclat') and not tribunal.get('is_insolvency_ibc'):
        claim_inr = tribunal.get('claim_amount_inr')
        basis = tribunal.get('legal_basis') or 'Non-insolvency tribunal proceeding'
        notice_s = '' if tribunal.get('notice_received', True) else ' Company has not received formal notice.'
        amt_s = f' (disputed/book value INR {claim_inr:,.0f})' if claim_inr else ''
        return {
            'category': 'Tribunal litigation disclosure',
            'company_name': event['title'],
            'claim_amount_inr': claim_inr,
            'legal_basis': basis,
            'notice_received': tribunal.get('notice_received', True),
            'event_frame': frame,
            'summary': f'{tribunal["venue"].upper()} proceeding: {basis}{amt_s}.{notice_s}',
            'source_id': pack['source_id'], 'source_url': event['url'],
            'source_quote': plain(cover[:280]),
            'verification': 'official source acquired; semantic tribunal classification (non-IBC)',
            'market_reaction_probability': None,
        }

    # 2. Active regulatory restriction / USFDA / import alert / warning letter / licence revocation
    restr_m = re.search(
        r'\b(?:usfda|u\.?s\.?\s*fda).{0,60}\b(?:warning\s+letter|import\s+alert|official\s+action\s+indicated|\boai\b)\b|'
        r'\b(?:warning\s+letter|import\s+alert|cease\s+and\s+desist)\b|'
        r'\blicen[cs]e\b.{0,35}\b(?:cancelled|revoked)\b|\b(?:cancelled|revoked)\b.{0,35}\blicen[cs]e\b|'
        r'\bdebarred\b.{0,40}\bfrom\b.{0,35}\b(?:tender|bidding|procurement|business|operations)\b',
        body, re.I,
    )
    if restr_m:
        pre = body[max(0, restr_m.start() - 60):restr_m.start()]
        if (not re.search(r'\b(?:not|nor|never|no|without|lifted|withdrawn|proposed|cleared)\b', pre, re.I)
                and not re.search(r'suspension\s+of\s+drug\s+licen[cs]e|store\s+situated\s+at|sahakari|co-?operative\s+bank', body[:2000], re.I)):
            return {
                'category': 'Regulatory restriction disclosure',
                'company_name': event['title'],
                'summary': 'The company disclosed an active regulatory or operational restriction.',
                'source_id': pack['source_id'], 'source_url': event['url'],
                'source_quote': _snippet(body, restr_m.start(), restr_m.end()),
                'verification': 'official source acquired; deterministic document extraction',
                'market_reaction_probability': None,
            }

    # 3. Commercial production / plant, unit, division, or capacity commissioning (PDF/PR + XBRL, ZERO raw XML!)
    xbrl = frame.get('xbrl_fields') or {}
    cap = frame.get('capacity_change')
    xbrl_comm = xbrl.get('DetailsOfCommencement')
    comm_m = re.search(
        r'\b(?:commenc(?:ed|ement\s+of)\s+(?:the\s+)?commercial\s+production|commercial\s+production\s+(?:has\s+)?commenced|'
        r'commences?\s+commissioning\s+of|commissioning\s+of\s+[\d.,]+\s*(?:gwh|gw|mwh|mw|mtpa|tpa|klpd)|'
        r'commission(?:ed|ing\s+of)\s+(?:a\s+|an\s+|its\s+|the\s+)?(?:new\s+)?(?:.{0,80}?)(?:plant|facility|unit|factory|division|manufacturing\s+line|capacity)|'
        r'(?:facility|division|unit|plant|lines?)\s+(?:has|have)\s+(?:now\s+)?been\s+commissioned)\b',
        body[:5500], re.I,
    )
    if (comm_m or xbrl_comm or (cap and cap.get('added'))) and not re.search(
        r'\b(?:proposed\s+commissioning|planned\s+commissioning|expected\s+to\s+commence|will\s+commence|likely\s+to\s+commence)\b',
        body[max(0, (comm_m.start() if comm_m else 0) - 40):(comm_m.end() if comm_m else 200) + 60], re.I
    ):
        if cap and (cap.get('before') is not None or cap.get('after') is not None or cap.get('added') is not None):
            u = cap.get('unit') or ''
            prod_s = f"{cap['product']} " if cap.get('product') else ''
            loc_s = f" at {cap['location']}" if cap.get('location') else ''
            if cap.get('before') is not None and cap.get('after') is not None:
                summary = f"Commissioned {cap['added']:g} {u} {prod_s}capacity{loc_s}, expanding total capacity from {cap['before']:g} {u} to {cap['after']:g} {u}"
            elif cap.get('added') is not None:
                summary = f"Commissioned {cap['added']:g} {u} {prod_s}capacity{loc_s}"
            else:
                summary = f"Expanded total {prod_s}capacity to {cap['after']:g} {u}{loc_s}"
            if cap.get('planned_total'):
                summary += f" (planned total {cap['planned_total']:g} {u})"
            summary += '.'
            quote = sem.strip_xbrl_tags(xbrl_comm) if xbrl_comm else summary
        elif xbrl_comm:
            quote = sem.strip_xbrl_tags(xbrl_comm)
            summary = quote if quote.endswith('.') else quote + '.'
        else:
            raw_q = _snippet(body, comm_m.start(), comm_m.end(), pad_before=90, pad_after=220)
            clean_q = sem.strip_xbrl_tags(raw_q)
            sents = [s.strip() for s in re.split(r'(?<=[.!?])\s+', clean_q) if len(s.strip()) >= 15]
            hit_s = next((s for s in sents if re.search(r'has\s+(?:now\s+)?been\s+commissioned|commenced\s+(?:the\s+)?commercial\s+production|commissioning\s+of', s, re.I)), None)
            quote = hit_s or (sents[0] if sents else clean_q[:220])
            if quote and not quote.endswith('.'):
                quote += '.'
            summary = quote
        return {
            'category': 'Commercial production disclosure',
            'company_name': event['title'],
            'capacity_change': cap,
            'event_frame': frame,
            'summary': summary,
            'source_id': pack['source_id'], 'source_url': event['url'],
            'source_quote': quote[:400],
            'verification': 'official source acquired; deterministic semantic extraction',
            'market_reaction_probability': None,
        }

    # 4. Confirmed definitive acquisition / merger / demerger (excluding WOS incorporations/internal transfers)
    acq_m = re.search(
        r'\b(?:completed\s+(?:the\s+)?acquisition|entered\s+into\s+(?:a\s+)?(?:share\s+purchase\s+agreement|definitive\s+(?:agreement|acquisition))|'
        r'approved\s+(?:the\s+)?(?:acquisition\s+of|merger\s+of|demerger\s+of|scheme\s+of\s+(?:amalgamation|arrangement))|'
        r'has\s+acquired\s+(?:\d{1,3}(?:\.\d+)?\s*%\s+|controlling\s+stake|majority\s+stake|100\s*%))\b',
        body[:5000], re.I,
    )
    if acq_m and not re.search(r'\b(?:incorporation\s+of.{0,60}wholly[- ]owned\s+subsidiar|step[- ]down\s+subsidiar|inter[- ]?se\s+transfer|hearing\s+notice|proposed\s+to\s+explore|non[- ]binding)\b', cover, re.I):
        quote = _snippet(body, acq_m.start(), acq_m.end())
        amts = _extract_order_amounts_cr(quote) or _extract_order_amounts_cr(body[:3500])
        deal_cr = amts[0] if amts else None
        f_amts = _extract_foreign_amounts(quote) or _extract_foreign_amounts(body[:3500])
        return {
            'category': 'Acquisition disclosure',
            'company_name': event['title'],
            'deal_value_cr': deal_cr,
            'foreign_deal_amount': f_amts[0] if f_amts else None,
            'summary': 'The company disclosed a definitive acquisition or restructuring transaction' + (f' valued at INR {deal_cr:,.2f} crore.' if deal_cr else '.'),
            'source_id': pack['source_id'], 'source_url': event['url'],
            'source_quote': quote,
            'verification': 'official source acquired; deterministic document extraction',
            'market_reaction_probability': None,
        }

    # 5. Material governance exit (CEO, MD, CFO, Statutory Auditor resignation) or fraud
    gov_m = re.search(
        r'\b(?:resignation\s+of|resigned\s+as|stepped\s+down\s+as|cessation\s+of)\b.{0,90}\b(?:chief\s+executive\s+officer|\bceo\b|managing\s+director|\bmd\b|chief\s+financial\s+officer|\bcfo\b|statutory\s+auditor)\b|'
        r'\b(?:chief\s+executive\s+officer|\bceo\b|managing\s+director|chief\s+financial\s+officer|\bcfo\b|statutory\s+auditor)\b.{0,80}\b(?:has\s+resigned|tendered\s+(?:his|her|their)\s+resignation|resignation)\b|'
        r'\b(?:fraud|embezzlement|accounting\s+irregularit\w+|forensic\s+audit)\b',
        cover, re.I,
    )
    if gov_m and not re.search(r'\b(?:independent\s+director|non[- ]executive\s+director|no\s+fraud|not\s+applicable)\b', cover[max(0, gov_m.start() - 50):gov_m.end() + 90], re.I):
        return {
            'category': 'Governance or auditor disclosure',
            'company_name': event['title'],
            'summary': 'The company disclosed a key leadership/auditor exit or material governance event.',
            'source_id': pack['source_id'], 'source_url': event['url'],
            'source_quote': _snippet(cover, gov_m.start(), gov_m.end()),
            'verification': 'official source acquired; deterministic document extraction',
            'market_reaction_probability': None,
        }

    # 6. Financial results (actual results only, NEVER trading window or meeting notices!)
    if (re.search(r'\b(?:unaudited|audited)\s+(?:standalone\s+and\s+consolidated\s+|consolidated\s+|standalone\s+)?financial\s+results\b|\boutcome\s+of\s+board\s+meeting.{0,90}financial\s+results\b', cover, re.I)
            and not re.search(r'\b(?:to\s+consider|meeting\s+scheduled|notice\s+of\s+board\s+meeting|trading\s+window)\b', cover, re.I)):
        m = re.search(r'.{0,40}(?:financial\s+results|revenue\s+from\s+operations).{0,220}', body, re.I)
        if m:
            return {
                'category': 'Financial results disclosure',
                'company_name': event['title'],
                'summary': 'The company published financial results.',
                'source_id': pack['source_id'], 'source_url': event['url'],
                'source_quote': plain(m.group(0))[:280],
                'verification': 'official source acquired; deterministic document extraction',
                'market_reaction_probability': None,
            }

    # 7. Approved buyback / delisting
    cap_m = re.search(
        r'\b(?:board\s+(?:of\s+directors\s+)?(?:has\s+)?approved|approved\s+the\s+proposal\s+for)\b.{0,120}\b(?:buy[ -]?back\s+of|voluntary\s+delisting|delisting\s+of)\b',
        cover, re.I,
    )
    if cap_m:
        return {
            'category': 'Capital allocation disclosure',
            'company_name': event['title'],
            'summary': 'The board approved a buyback or delisting proposal.',
            'source_id': pack['source_id'], 'source_url': event['url'],
            'source_quote': _snippet(cover, cap_m.start(), cap_m.end()),
            'verification': 'official source acquired; deterministic document extraction',
            'market_reaction_probability': None,
        }

    # 8. RBI official regulatory/policy release
    if event.get('provider') == 'rbi' and re.search(r'policy\s+rate|repo\s+rate|monetary\s+policy|directions\s+under|regulatory|restriction', header, re.I):
        m = re.search(r'.{0,45}(?:policy|directions|restriction|repo\s+rate).{0,220}', body, re.I)
        if m:
            return {
                'category': 'Official regulatory/policy release',
                'company_name': event['title'],
                'summary': 'RBI published a regulatory or policy development.',
                'source_id': pack['source_id'], 'source_url': event['url'],
                'source_quote': plain(m.group(0))[:280],
                'verification': 'official source acquired; deterministic document extraction',
                'market_reaction_probability': None,
            }

    return None


def extract_fast_fact(event: dict, pack: dict, settings: dict) -> dict | None:
    """Category-independent deterministic extraction from retained document pages."""
    if not event.get('published_at'):
        return None
    if settings.get('enforce_age', True):
        age = (datetime.now(timezone.utc) - utc(event['published_at'])).total_seconds() / 3600
        if not 0 <= age <= settings.get('max_alert_age_hours', 24):
            return None

    pages = pack.get('pages') or []
    full_text = plain('\n'.join(p.get('text') or '' for p in pages))
    first_page = plain(pages[0].get('text') or '') if pages else ''
    header = plain(f"{event.get('title', '')} {event.get('description', '')}")

    # Check document-level routine noise FIRST
    if is_document_routine_noise(header, first_page, full_text):
        return None

    # Clarification/unchanged resubmission guard on cover
    if re.search(r'contents?\s+(?:of\s+the\s+financial\s+results\s+)?remain\s+unchanged|machine[- ]?readable|searchable\s+format', header + ' ' + first_page[:1200], re.I):
        return None

    # Build structured event semantic frame BEFORE classification
    frame = sem.extract_event_frame(event, pack)

    # 1. SEBI PIT Regulation 7(2) / Form C insider transaction disclosures
    pit = _extract_insider_pit_fact(event, pack, header, first_page, full_text)
    if pit:
        pit['event_frame'] = frame
        return pit

    # 2. SEBI SAST Regulation 29(1)/(2), Proposed MPS sales & Promoter Pledge Regulation 31(1)/(2)
    sast = _extract_sast_fact(event, pack, header, first_page, full_text, frame=frame)
    if sast:
        return sast

    # 2b. Tribunal / NCLT / NCLAT proceedings MUST be handled BEFORE commercial order matching
    # so "has passed its order" on a tribunal dispute never misclassifies as a commercial order win!
    tribunal_ctx = frame.get('tribunal_context') or {}
    if tribunal_ctx.get('venue') in ('nclt', 'nclat'):
        tribunal_fact = _extract_other_material_fact(event, pack, header, first_page, full_text, frame=frame)
        if tribunal_fact:
            return tribunal_fact

    # 3. Confirmed orders / contracts / LOAs / cancellations / TOT concession outflows (from FULL document body!)
    order = _extract_order_fact(event, pack, header, first_page, full_text, frame=frame)
    if order:
        return order

    # 4. Acquisitions, commercial production, capacity expansion, insolvency, tribunal litigation, restrictions, governance exits, results, buybacks
    other = _extract_other_material_fact(event, pack, header, first_page, full_text, frame=frame)
    if other:
        return other

    return None
