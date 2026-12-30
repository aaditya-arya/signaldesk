"""Generalizable entity resolution and 7-category classification for Indian equity research.

Prevents non-companies (macro concepts, regulators, ministries, quoted analysts/brokerages,
foreign firms, and unlisted Indian companies) from becoming fake ``DISCOVERED_*`` tickers,
while resolving listed Indian companies via official exchange identities, sourced renames,
unambiguous single-ISIN prefixes, and auditable subsidiary/brand aliases.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import product, research_store as store

ROOT = Path(__file__).resolve().parents[1]
ALIASES_FILE = ROOT / 'research/verified_entity_aliases.json'

CATEGORIES = (
    'listed_indian_company',
    'listed_company_alias',
    'listed_subsidiary_or_division',
    'unlisted_indian_company',
    'international_company',
    'industry_or_macro_event',
    'quoted_commentator_or_irrelevant',
)

_MACRO_OR_INSTITUTION_RE = re.compile(
    r'\b(?:'
    r'market|benchmark|forward\s+premiums?|exchange\s+rate|inflation|gdp|cpi|wpi|repo\s+rate|'
    r'reserve\s+bank\s+of\s+india|\brbi\b(?:\s+data)?|sebi|irdai|trai|cerc|dgtr|cbic|gst\s+council|'
    r'ministry\s+of|department\s+of|government\s+of\s+india|central\s+bureau\s+of|directorate\s+of|'
    r'indian\s+railways?|national\s+highways?\s+authority|\bnhai\b|\bisro\b|\bdrdo\b|\bcsir\b|'
    r'nabard|national\s+bank\s+for\s+agriculture|national\s+scheduled\s+castes|'
    r'central\s+institute\s+of|mineral\s+exploration\s+consultancy|'
    r'co-?operative\s+bank|sahakari\s+bank|sahakara\s+bank|pattana\s+sahakara|urban\s+co-?op|'
    r'district\s+central\s+co-?operative|'
    r'scheme\b|pl[iI]\s+scheme|e-?drive\s+scheme|addiction\s+treatment\s+facility|'
    r'channel\s+partners?|super\s+agents?|regular\s+agents?'
    r')\b',
    re.I,
)

_QUOTED_COMMENTATOR_RE = re.compile(
    r'\b(?:'
    r'treasury\s+advisors?|trusteeship|wealth\s+advisors?|research\s+advisors?|'
    r'investment\s+advisors?|&?\s*company\b|chartered\s+accountants?|'
    r'enrich\s+money|finrex|kcm\s+trade|pace\s+360|blackrock\s+amc|asset\s+management|'
    r'jm\s+financial\s+services|geojit\s+investments?|motilal\s+oswal\s+wealth|'
    r'ratings?\s+limited|\bcrisil\b|\bicra\b|\bcare\s+ratings\b'
    r')\b',
    re.I,
)

_INTERNATIONAL_SUFFIX_RE = re.compile(
    r'(?:\b(?:inc\.?|incorporated|corp\.?|corporation|plc|n\.?v\.?|s\.?a\.?|s\.?e\.?|a\.?g\.?|gmbh|b\.?v\.?|co\.,?\s*ltd\.?|pte\.?\s*ltd\.?)\s*$|'
    r'^\s*(?:prysmian|tkh\s+group|sk\s+hynix|samsung|aramco|saudi\s+aramco|alphabet|google|meta\s+platforms|'
    r'standard\s+chartered|radisson(?:\s+hotel\s+group)?|realme|apple|microsoft|nvidia|amazon|tesla|'
    r'usa\s+rare\s+earth|byd|catl|huawei|tsmc|intel|amd|qualcomm|boeing|airbus|toyota|volkswagen)\b)',
    re.I,
)

_UNLISTED_GROUP_OR_CONGLOMERATE_RE = re.compile(
    r'^(?:adani\s+group|tata|tata\s+group|reliance\s+group|godrej\s+enterprises(?:\s+group)?|'
    r'bajaj\s+group|mahindra\s+group|birla\s+group|hinduja\s+group)$',
    re.I,
)

_UNLISTED_PRIVATE_RE = re.compile(
    r'\b(?:private\s+limited|pvt\.?\s*ltd\.?|llp|partners\s+llp|technologies\s+private)\b',
    re.I,
)

_QUOTE_CONTEXT_RE_TMPL = (
    r'(?:said|according\s+to|noted|expects?|believes?|analysts?\s+at|strategists?\s+at|'
    r'economists?\s+at|head\s+of\s+(?:research|commodities|forex|macro)\s+at|director\s+at|'
    r'vp\s+at|founder\s+(?:of|at)|ceo\s+(?:of|at)|spokesperson\s+(?:for|at))'
)


def _norm_key(name: str) -> str:
    s = str(name or '').replace('&', ' and ').casefold()
    s = re.sub(r'^the\s+', '', s.strip())
    s = re.sub(r'\b(?:private\s+limited|pvt\.?\s*ltd\.?|limited|ltd\.?|inc\.?|llc|llp)\b', '', s)
    return re.sub(r'[^a-z0-9]', '', s)


def load_verified_aliases(path: Path = ALIASES_FILE) -> dict[str, dict]:
    p = Path(path)
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    out: dict[str, dict] = {}
    for row in (data.get('aliases') or []):
        k = _norm_key(row.get('alias') or '')
        if k and row.get('parent_ticker'):
            out[k] = row
    return out


def _appears_only_as_commentator(name: str, text: str) -> bool:
    if not name or not text or len(name) < 3:
        return False
    escaped = re.escape(name.strip())
    hits = list(re.finditer(escaped, text, re.I))
    if not hits:
        return False
    attr_re = re.compile(_QUOTE_CONTEXT_RE_TMPL, re.I)
    for m in hits:
        win = text[max(0, m.start() - 55):min(len(text), m.end() + 55)]
        if not attr_re.search(win):
            return False
    return True


def classify_entity(
    name: str,
    event: dict | None = None,
    *,
    research_path: Path | None = None,
    market_path: Path = product.DB,
    article_text: str = '',
) -> dict:
    """Classify an entity mention into one of 7 explicit categories without unsafe fuzzy matching."""
    raw = ' '.join(str(name or '').split()).strip(' ,;:.')
    if not raw or len(raw) < 2:
        return {'name': raw, 'category': 'quoted_commentator_or_irrelevant', 'resolved_ticker': None, 'basis': 'empty_name'}

    ev = event or {}
    # 0. Exact verified official filing issuer match (NSE/BSE filing where ticker is already confirmed)
    si = ev.get('security_identity') or {}
    if ev.get('provider') in ('nse', 'bse') and si.get('ticker'):
        si_norm = _norm_key(si.get('name') or '')
        raw_norm = _norm_key(raw)
        if raw_norm and si_norm and (raw_norm == si_norm or raw_norm == _norm_key(ev.get('title') or '') or
                                     (len(raw_norm) >= 6 and (si_norm.startswith(raw_norm) or raw_norm.startswith(si_norm)))):
            return {
                'name': raw,
                'category': 'listed_indian_company',
                'resolved_ticker': si['ticker'],
                'company_key': si.get('company_key') or si.get('isin'),
                'basis': 'official_filing_issuer_match',
            }

    # 1. Explicit non-company macro / regulator / government / scheme / cooperative bank entities
    if _MACRO_OR_INSTITUTION_RE.search(raw):
        return {
            'name': raw,
            'category': 'industry_or_macro_event',
            'resolved_ticker': None,
            'basis': 'macro_regulator_institution_or_coop_pattern',
        }

    # 2. Quoted commentator / trustee / advisor / rating agency (unless it IS the official filing issuer)
    if _QUOTED_COMMENTATOR_RE.search(raw):
        return {
            'name': raw,
            'category': 'quoted_commentator_or_irrelevant',
            'resolved_ticker': None,
            'basis': 'commentator_trustee_or_advisor_pattern',
        }
    if article_text and _appears_only_as_commentator(raw, article_text):
        return {
            'name': raw,
            'category': 'quoted_commentator_or_irrelevant',
            'resolved_ticker': None,
            'basis': 'appears_only_in_quote_attribution_context',
        }

    # 3. Verified sourced subsidiary / division / brand / manager aliases
    aliases = load_verified_aliases()
    ak = _norm_key(raw)
    if ak in aliases:
        entry = aliases[ak]
        pt = entry['parent_ticker']
        rel = entry.get('relation') or 'alias'
        resolved = product.resolve_identity({'ticker': pt, 'title': pt}, path=market_path) if Path(market_path).exists() else None
        if rel in ('subsidiary', 'division', 'unit', 'reit_manager', 'invit_manager', 'joint_venture', 'group_reference'):
            cat = 'listed_subsidiary_or_division'
        elif rel in ('official_ticker',):
            cat = 'listed_indian_company'
        else:
            cat = 'listed_company_alias'
        return {
            'name': raw,
            'category': cat,
            'resolved_ticker': (resolved or {}).get('ticker') or pt,
            'company_key': (resolved or {}).get('company_key'),
            'via_subsidiary': raw if cat == 'listed_subsidiary_or_division' else None,
            'alias_relation': rel,
            'basis': entry.get('basis') or 'verified_entity_aliases',
        }

    # 4. International companies (checked BEFORE directory prefix so foreign names don't collide)
    if _INTERNATIONAL_SUFFIX_RE.search(raw) and not re.search(r'\bindia\b', raw, re.I):
        return {
            'name': raw,
            'category': 'international_company',
            'resolved_ticker': None,
            'basis': 'international_entity_pattern',
        }

    # 5. Official exchange security directory (exact ISIN/ticker/name, parenthetical ticker, unambiguous prefix, official rename)
    if Path(market_path).exists():
        hit = product.resolve_identity({'title': raw, 'description': ev.get('description') or ''}, path=market_path)
        if hit and hit.get('ticker') and hit.get('status') == 'official_security_directory':
            mb = hit.get('match_basis') or ''
            if hit.get('matched_via_alias') or mb in ('unambiguous_official_name_prefix', 'parenthetical_exact_ticker'):
                return {
                    'name': raw,
                    'category': 'listed_company_alias',
                    'resolved_ticker': hit['ticker'],
                    'company_key': hit.get('company_key'),
                    'basis': mb or 'official_rename_or_symbol_alias',
                }
            return {
                'name': raw,
                'category': 'listed_indian_company',
                'resolved_ticker': hit['ticker'],
                'company_key': hit.get('company_key'),
                'basis': 'official_security_directory_exact',
            }

    # 6. Research DB owns_subsidiary lookup (point-in-time verified parent link)
    if research_path and Path(research_path).exists():
        try:
            with store.connect(research_path, readonly=True) as db:
                rows = db.execute("SELECT company, payload FROM research_generated_claims WHERE json_extract(payload,'$.relationship')='owns_subsidiary'").fetchall()
            for row in rows:
                cl = json.loads(row['payload'] or '{}')
                if _norm_key(cl.get('object') or '') == ak and not str(row['company']).startswith('DISCOVERED_'):
                    return {
                        'name': raw,
                        'category': 'listed_subsidiary_or_division',
                        'resolved_ticker': row['company'],
                        'via_subsidiary': raw,
                        'basis': 'verified_owns_subsidiary_claim',
                    }
        except Exception:
            pass

    # 7. Broad multi-entity conglomerates / Indian private debt-only or unlisted startups
    if _UNLISTED_GROUP_OR_CONGLOMERATE_RE.search(raw):
        return {
            'name': raw,
            'category': 'industry_or_macro_event',
            'resolved_ticker': None,
            'basis': 'broad_conglomerate_group_not_single_ticker',
        }
    if _INTERNATIONAL_SUFFIX_RE.search(raw):
        return {
            'name': raw,
            'category': 'international_company',
            'resolved_ticker': None,
            'basis': 'international_entity_pattern',
        }
    if _UNLISTED_PRIVATE_RE.search(raw) or (si.get('ticker', '').isdecimal() and str(si.get('ticker', '')).startswith('97')):
        return {
            'name': raw,
            'category': 'unlisted_indian_company',
            'resolved_ticker': None,
            'basis': 'unlisted_private_or_debt_only_issuer',
        }

    # Unlisted Indian brand/startup or unmapped entity
    return {
        'name': raw,
        'category': 'unlisted_indian_company',
        'resolved_ticker': None,
        'basis': 'no_unique_official_exchange_identity',
    }
