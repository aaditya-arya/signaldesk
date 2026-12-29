"""Deterministic presentation, sentence-safe condensation, and disclosure-novelty safeguards."""
import re
from datetime import date
from decimal import Decimal, InvalidOperation


def fix_currency_glitches(text):
    """Repair garbled rupee glyph extractions (e.g., PDF bullet '•1,800 crore' -> '₹1,800 crore')."""
    text = str(text or '')
    text = re.sub(r'[•·]\s*(\d[\d,]*(?:\.\d+)?\s*(?:crores?|cr\b|lakhs?|lacs?))', r'₹\1', text, flags=re.I)
    return text


def compact_money(text):
    # Repair PDF bullet-rupee glitches first, then format explicit raw INR values into Cr / lakh.
    text = fix_currency_glitches(text)
    pattern = r'(?P<currency>INR|Rs\.?|₹)\s*(?P<number>\d[\d,]*(?:\.\d+)?)(?![\d,.])(?P<unit>\s*(?:crores?|cr\b|lakhs?|lacs?|million|billion))?'
    def convert(m):
        if m['unit']:
            return m[0]
        try:
            value = Decimal(m['number'].replace(',', ''))
        except InvalidOperation:
            return m[0]
        if value < 100000:
            return m[0]
        divisor, label = (Decimal(10000000), 'Cr') if value >= 10000000 else (Decimal(100000), 'lakh')
        scaled = f'{value/divisor:,.2f}'.rstrip('0').rstrip('.')
        return f'₹{scaled} {label}'
    return re.sub(pattern, convert, text, flags=re.I)


def complete_sentences(text, max_chars=360):
    """Condense text cleanly at sentence boundaries; NEVER cut a word or sentence in half.

    Fixes the Neueon/SWSOLAR/Shyam Metalics mid-sentence Telegram truncation defect permanently.
    """
    cleaned = ' '.join(compact_money(str(text or '')).split()).strip()
    if not cleaned:
        return ''
    if len(cleaned) <= max_chars:
        if cleaned[-1] not in '.!?':
            cleaned += '.'
        return cleaned
    # Split on sentence boundaries while protecting abbreviations like Rs., Ltd., No., Pvt., Dr., Mr.
    protected = re.sub(r'\b(Rs|Ltd|Pvt|No|Dr|Mr|Mrs|Ms|Co|Inc|Corp|vs|approx|est)\.', r'\1<DOT>', cleaned, flags=re.I)
    protected = re.sub(r'(\d)\.(\d)', r'\1<DEC>\2', protected)
    raw_sentences = [s.replace('<DOT>', '.').replace('<DEC>', '.').strip()
                     for s in re.split(r'(?<=[.!?])\s+', protected) if s.strip()]
    selected = []
    total = 0
    for sent in raw_sentences:
        if sent and sent[-1] not in '.!?':
            sent += '.'
        projected = total + len(sent) + (1 if selected else 0)
        if projected <= max_chars:
            selected.append(sent)
            total = projected
        elif not selected:
            # First sentence alone exceeds max_chars: trim cleanly at a clause boundary (semicolon/comma) or whole word, never mid-word!
            budget = max(40, max_chars - 1)
            cut = sent[:budget]
            clause = max(cut.rfind('; '), cut.rfind(', '))
            if clause >= budget * 0.55:
                cut = cut[:clause].rstrip(' ,;:')
            else:
                space = cut.rfind(' ')
                if space >= 30:
                    cut = cut[:space].rstrip(' ,;:-')
            selected.append(cut.rstrip('.') + '.')
            break
        else:
            break
    return ' '.join(selected)


def extract_loan_agreements(text):
    """Detect one or multiple inter-corporate loan agreements in a disclosure (e.g. Neueon regression)."""
    cleaned = ' '.join(str(text or '').split())
    sentences = re.split(r'(?<=[.!?])\s+(?=[A-Z])', cleaned)
    agreements = []
    seen_keys = set()
    for sent in sentences:
        if not re.search(r'\b(?:inter[- ]corporate\s+loan|loan\s+agreement|grant\s+an?\s+(?:unsecured\s+|secured\s+)?loan)\b', sent, re.I):
            continue
        amt_m = re.search(r'(?:up\s+to\s+)?(?:₹|INR|Rs\.?)\s*([\d,]+(?:\.\d+)?)\s*(crores?|cr\b|lakhs?|lacs?)', sent, re.I)
        rate_m = re.search(r'(\d+(?:\.\d+)?)\s*%\s*(?:p\.?a\.?|per\s+annum|annual)?', sent, re.I)
        tenure_m = re.search(r'(\d+)\s*[- ]?(months?|years?)', sent, re.I)
        unsecured = bool(re.search(r'\bunsecured\b', sent, re.I))
        secured = bool(re.search(r'\bsecured\b', sent, re.I)) and not unsecured
        convertible = bool(re.search(r'\bconvers(?:ion|ible)\b.{0,40}\bequity\b|\bequity\s+shares\b', sent, re.I))
        related = bool(re.search(r'\b(?:wholly[- ]owned\s+subsidiar\w*|subsidiar\w*|related\s+part\w*|group\s+compan\w*|associate\b)', sent, re.I))
        commitment_only = bool(re.search(r'\bup\s+to\b', sent, re.I))
        borrower_m = re.search(r'\bwith\s+(?:its\s+wholly[- ]owned\s+subsidiary,?\s+)?([A-Z][A-Za-z0-9 &.,()-]{2,70}?)(?:\s*\(Borrower\)|\s+for\s+up\s+to|\s+for\s+(?:₹|INR|Rs)|\s+to\s+grant)', sent)
        amount_cr = None
        if amt_m:
            val = float(amt_m.group(1).replace(',', ''))
            unit = amt_m.group(2).lower()
            amount_cr = val if unit.startswith('cr') else round(val / 100.0, 4)
        borrower = borrower_m.group(1).strip(' ,') if borrower_m else None
        dedup_key = ((borrower or '').lower(), round(amount_cr, 2) if amount_cr is not None else None, float(rate_m.group(1)) if rate_m else None)
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)
        agreements.append({
            'borrower': borrower,
            'amount_cr': amount_cr,
            'is_maximum_commitment': commitment_only,
            'interest_rate_pct': float(rate_m.group(1)) if rate_m else None,
            'tenure': f"{tenure_m.group(1)} {tenure_m.group(2)}" if tenure_m else None,
            'security': 'unsecured' if unsecured else ('secured' if secured else 'unspecified'),
            'equity_conversion_option': convertible,
            'related_party_or_subsidiary': related,
        })
    return agreements


_WORD_NUMS = {
    'zero': 0, 'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6,
    'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10, 'eleven': 11, 'twelve': 12,
    'thirteen': 13, 'fourteen': 14, 'fifteen': 15, 'sixteen': 16, 'seventeen': 17,
    'eighteen': 18, 'nineteen': 19, 'twenty': 20, 'thirty': 30, 'forty': 40,
    'fifty': 50, 'sixty': 60, 'seventy': 70, 'eighty': 80, 'ninety': 90,
}


def _parse_simple_number_words(phrase: str) -> float | None:
    """Parse simple English cardinal number words (0..999, optional 'point ...') for contradiction checks."""
    cleaned = re.sub(r'\b(?:percent|per\s*cent|rupees|only|crores?|lakhs?|months?|years?|days?)\b', ' ', phrase, flags=re.I)
    tokens = [t for t in re.split(r'[\s-]+', cleaned.strip().lower()) if t and t != 'and']
    if not tokens:
        return None
    if 'point' in tokens:
        idx = tokens.index('point')
        whole = _parse_simple_number_words(' '.join(tokens[:idx]))
        frac_toks = tokens[idx + 1:]
        if whole is None or not frac_toks or not all(t in _WORD_NUMS and _WORD_NUMS[t] < 10 for t in frac_toks):
            return None
        return float(f"{int(whole)}.{''.join(str(_WORD_NUMS[t]) for t in frac_toks)}")
    total = 0
    current = 0
    for tok in tokens:
        if tok == 'hundred':
            current = (current or 1) * 100
        elif tok in _WORD_NUMS:
            current += _WORD_NUMS[tok]
        else:
            return None
    total += current
    return float(total)


def detect_filing_contradictions(text: str) -> list[dict]:
    """Detect internal contradictions inside corporate filings (e.g. Neueon XBRL regression).

    Catches:
      1. Numerical vs written-word mismatches: e.g. '10.10% (Fifteen Percent)' or '24 (Twelve) months'.
      2. Reversed XBRL lender/borrower XML tags vs narrative '(Lender)' / '(Borrower)' roles.
      3. Sanctioned maximum limit ('Up to Rs. X Crore') simultaneously reported as full outstanding on execution day.
    """
    src = str(text or '')
    findings: list[dict] = []
    seen: set[tuple] = set()

    # 1. Numerical vs parenthetical written words (rates, tenures, amounts)
    for m in re.finditer(r'(\d+(?:\.\d+)?)\s*(%?)\s*\(\s*([A-Za-z][A-Za-z\s-]{2,45}?)\s*\)', src):
        num_val = float(m.group(1))
        has_pct = bool(m.group(2))
        words_raw = m.group(3).strip()
        parsed_words = _parse_simple_number_words(words_raw)
        if parsed_words is None:
            continue
        if abs(num_val - parsed_words) > 0.05:
            kind = 'rate_mismatch' if (has_pct or 'percent' in words_raw.lower()) else 'numeric_vs_words_mismatch'
            key = (kind, m.group(1), words_raw.lower())
            if key not in seen:
                seen.add(key)
                findings.append({
                    'kind': kind,
                    'excerpt': m.group(0),
                    'numeric_value': num_val,
                    'written_value': parsed_words,
                    'summary': f"Filing text contradicts itself: '{m.group(0)}' ({num_val:g} vs written {parsed_words:g}).",
                })

    # 2. XBRL <DetailsOfTheLender> / <DetailsOfTheBorrower> inversion vs narrative roles
    lender_tag = re.search(r'DetailsOfTheLender[^>]*>\s*([^<]+?)\s*<', src, re.I)
    borrower_tag = re.search(r'DetailsOfTheBorrower[^>]*>\s*([^<]+?)\s*<', src, re.I)
    narr_lender = re.search(r'\bby\s+([A-Z][A-Za-z0-9 &.,-]{2,60}?)\s*\(Lender\)', src)
    narr_borrower = re.search(r'\bwith\s+([A-Z][A-Za-z0-9 &.,-]{2,60}?)\s*(?:\([^)]*\)\s*)?\(Borrower\)', src)
    if lender_tag and borrower_tag and narr_lender and narr_borrower:
        xl = ' '.join(lender_tag.group(1).split()).lower()
        xb = ' '.join(borrower_tag.group(1).split()).lower()
        nl = ' '.join(narr_lender.group(1).split()).lower()
        nb = ' '.join(narr_borrower.group(1).split()).lower()
        if (xl == nb and xb == nl) or (nb in xl and nl in xb):
            key = ('lender_borrower_reversed', xl, xb)
            if key not in seen:
                seen.add(key)
                findings.append({
                    'kind': 'lender_borrower_reversed',
                    'narrative_lender': narr_lender.group(1).strip(),
                    'narrative_borrower': narr_borrower.group(1).strip(),
                    'xbrl_lender': lender_tag.group(1).strip(),
                    'xbrl_borrower': borrower_tag.group(1).strip(),
                    'summary': (
                        f"Filing contradicts itself on lender/borrower roles: narrative names "
                        f"{narr_lender.group(1).strip()} as Lender, while structured XBRL tags name "
                        f"{lender_tag.group(1).strip()} as Lender."
                    ),
                })

    # 3. 'Up to' tranche limit reported as 100% already outstanding on execution day
    sanctioned_m = re.search(r'AmountOfTheLoanGrantedOrTaken[^>]*>\s*(\d+)\s*<', src, re.I)
    outstanding_m = re.search(r'AmountOfTheOutstandingLoan[^>]*>\s*(\d+)\s*<', src, re.I)
    if sanctioned_m and outstanding_m and re.search(r'\bup\s+to\s+(?:₹|INR|Rs\.?)\s*\d|\bdisbursable\s+in\s+one\s+or\s+more\s+tranches\b', src, re.I):
        if int(sanctioned_m.group(1)) > 0 and int(outstanding_m.group(1)) == int(sanctioned_m.group(1)):
            key = ('tranche_vs_outstanding', sanctioned_m.group(1))
            if key not in seen:
                seen.add(key)
                findings.append({
                    'kind': 'tranche_vs_outstanding',
                    'summary': 'Filing describes an "up to" tranche-disbursable limit yet reports 100% as immediately outstanding on execution day.',
                })

    return findings


def event_dates(pack):
    text='\n'.join(p['text'] for p in pack.get('pages',[]))
    found=[]
    for match in re.finditer(r'(DateOfOccurrenceOfEventOrInformation|DateOfBaggingOrReceivingOfOrdersOrContracts|DateOfAwardOfOrdersOrContracts)\s*(?:\[[^\]]*\])?\s*:\s*(\d{4}-\d{2}-\d{2})',text):
        try:date.fromisoformat(match[2]);found.append({'field':match[1],'date':match[2]})
        except ValueError:pass
    return found
