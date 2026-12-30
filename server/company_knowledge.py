"""Indexed point-in-time company business knowledge for direct & indirect exposure discovery.

Maintains a compact SQLite FTS5 index inside ``epc.sqlite3`` (zero extra RAM on a 2 GB host)
over existing ``research_generated_claims`` and ``research_facts`` — built incrementally as
documents are ingested, never via expensive full-universe LLM loops.

Enables Engine 2 to answer: when an external event arrives (tariff, trade rule, commodity
shock, policy change, competitor disruption) naming NO Indian company, which listed Indian
companies have source-backed exposure strictly known BEFORE the event timestamp?
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path

from . import business_intelligence as bi, research_store as store
from .public_research import utc

_STOP = {
    'the', 'and', 'for', 'with', 'from', 'that', 'this', 'have', 'has', 'had', 'will', 'into',
    'about', 'under', 'their', 'limited', 'ltd', 'company', 'india', 'indian', 'group', 'new',
    'its', 'are', 'was', 'were', 'been', 'being', 'such', 'may', 'can', 'not', 'all', 'also',
    'more', 'than', 'only', 'other', 'which', 'over', 'after', 'before', 'between', 'during',
    'market', 'shares', 'share', 'price', 'prices', 'stock', 'stocks', 'growth', 'revenue',
    'profit', 'business', 'report', 'reported', 'today', 'year', 'quarter', 'announced',
    'expected', 'million', 'billion', 'crore', 'percent', 'sector', 'industry', 'global',
}

_REL_WEIGHT = {
    'consumes': 1.45,
    'supplies_to': 1.35,
    'buys_from': 1.35,
    'produces': 1.30,
    'manufactures': 1.30,
    'sells_in': 1.25,
    'subject_to': 1.25,
    'owns_subsidiary': 1.20,
    'competes_with': 1.20,
    'has_capacity': 1.15,
    'operates_in': 1.00,
    'has_demand_driver': 0.90,
    'agreed_to_acquire': 0.85,
    'reports_financial': 0.70,
}

_DIM_BY_REL = {
    'produces': 'products_and_services',
    'manufactures': 'products_and_services',
    'operates_in': 'revenue_segments',
    'sells_in': 'geographic_exposure',
    'consumes': 'raw_materials_and_commodities',
    'supplies_to': 'customers_and_suppliers',
    'buys_from': 'customers_and_suppliers',
    'owns_subsidiary': 'subsidiaries_and_jvs',
    'agreed_to_acquire': 'subsidiaries_and_jvs',
    'competes_with': 'competitors',
    'has_capacity': 'manufacturing_capacity',
    'subject_to': 'regulations_and_government',
    'reports_financial': 'financial_health',
    'has_demand_driver': 'currency_and_demand_drivers',
}

_RAW_MATERIAL_TERMS = (
    'crude oil', 'brent crude', 'aviation turbine fuel', 'atf', 'natural gas', 'lng',
    'coking coal', 'thermal coal', 'iron ore', 'stainless steel', 'aluminium', 'alumina',
    'bauxite', 'copper', 'zinc', 'lithium', 'polysilicon', 'solar cell', 'solar module',
    'gold', 'silver', 'palm oil', 'naphtha', 'ethylene', 'polypropylene', 'bitumen',
    'cotton', 'rubber', 'sugar', 'ethanol', 'active pharmaceutical ingredient',
)

_GEO_EXPORT_RE = re.compile(
    r'([^.]{0,90}\b(?:exports?(?:\s+sales?)?|revenue\s+(?:from|across)|operations?\s+in|sales?\s+(?:in|across)|presence\s+in|markets?\s+(?:in|of))\b'
    r'[^.]{0,90}\b(?:united\s+states|\busa?\b|north\s+america|europe(?:an\s+union)?|\beu\b|'
    r'middle\s+east|saudi\s+arabia|\buae\b|africa|china|japan|southeast\s+asia|uk|united\s+kingdom|germany)\b[^.]{0,50}\.)',
    re.I,
)

_REGULATION_RE = re.compile(
    r'([^.]{0,80}\b(?:usfda|u\.?s\.?\s*fda|dgtr|anti[- ]dumping|safeguard\s+duty|customs\s+duty|'
    r'pli\s+scheme|production\s+linked\s+incentive|sebi|rbi|irdai|cerc|trai|nhai|pm\s+e-?drive|'
    r'export\s+duty|import\s+duty|tariff)\b[^.]{0,90}\.)',
    re.I,
)

_FX_EXPOSURE_RE = re.compile(
    r'([^.]{0,80}\b(?:foreign\s+exchange|currency\s+risk|forex|usd\s*/\s*inr|dollar[- ]denominated|'
    r'hedg(?:ed|ing)|unhedged|import\s+of\s+raw\s+materials?)\b[^.]{0,90}\.)',
    re.I,
)

_SUBSIDIARY_JV_RE = re.compile(
    r'\b((?:[A-Z][A-Za-z0-9&.\-]+\s+){1,5}(?:Private\s+Limited|Pvt\.?\s*Ltd\.?|Limited|Ltd\.?|LLP|LLC|Inc\.?|BV|GmbH))'
    r'\s*(?:,?\s*(?:is\s+)?(?:a\s+|its\s+)?(?:wholly[- ]owned\s+subsidiary|step[- ]down\s+subsidiary|subsidiary|joint\s+venture))'
    r'|\b(?:wholly[- ]owned\s+subsidiary|step[- ]down\s+subsidiary|subsidiary|joint\s+venture)\s+(?:is|named|called)\s+'
    r'((?:[A-Z][A-Za-z0-9&.\-]+\s+){1,5}(?:Private\s+Limited|Pvt\.?\s*Ltd\.?|Limited|Ltd\.?|LLP|LLC|Inc\.?|BV|GmbH))',
)


def initialize(db: sqlite3.Connection) -> None:
    """Create lightweight FTS5 company knowledge index (idempotent)."""
    db.executescript('''
    CREATE VIRTUAL TABLE IF NOT EXISTS company_knowledge_fts USING fts5(
        claim_id UNINDEXED,
        company_id UNINDEXED,
        relationship UNINDEXED,
        known_from UNINDEXED,
        text_blob,
        tokenize = 'porter ascii'
    );
    CREATE TABLE IF NOT EXISTS company_knowledge_meta(
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
    ''')


def _tokenize_query(terms: list[str]) -> list[str]:
    out = []
    seen = set()
    for raw in terms:
        for w in re.findall(r'[a-zA-Z0-9]{3,}', str(raw or '').lower()):
            if w in _STOP or w.isdigit() or w in seen:
                continue
            seen.add(w)
            out.append(w)
    return out[:24]


def rebuild_index(research_path: Path | str, *, force: bool = False) -> dict:
    """Incrementally sync ``research_generated_claims`` into ``company_knowledge_fts``."""
    rpath = Path(research_path)
    if not rpath.exists():
        return {'indexed': 0, 'status': 'missing_db'}
    with store.connect(rpath) as db:
        initialize(db)
        total_claims = db.execute('SELECT COUNT(*) FROM research_generated_claims').fetchone()[0]
        indexed_cnt = db.execute('SELECT COUNT(*) FROM company_knowledge_fts').fetchone()[0]
        if not force and indexed_cnt >= total_claims and total_claims > 0:
            return {'indexed': 0, 'total': indexed_cnt, 'status': 'up_to_date'}

        existing = (
            set() if force else
            {r[0] for r in db.execute('SELECT claim_id FROM company_knowledge_fts')}
        )
        if force:
            db.execute('DELETE FROM company_knowledge_fts')

        rows = db.execute('SELECT id, company, known_from, payload FROM research_generated_claims').fetchall()
        batch = []
        for r in rows:
            cid = r['id']
            if cid in existing:
                continue
            try:
                p = json.loads(r['payload'] or '{}')
            except ValueError:
                continue
            blob = ' '.join(
                str(x or '')
                for x in (
                    p.get('subject'),
                    p.get('relationship'),
                    p.get('object'),
                    p.get('scope'),
                    (p.get('evidence') or {}).get('quote'),
                )
            ).strip()
            if not blob:
                continue
            batch.append((cid, r['company'], p.get('relationship') or '', r['known_from'] or '', blob))
        if batch:
            db.executemany(
                'INSERT INTO company_knowledge_fts(claim_id, company_id, relationship, known_from, text_blob) VALUES(?,?,?,?,?)',
                batch,
            )
        db.execute(
            "INSERT OR REPLACE INTO company_knowledge_meta VALUES('last_sync_at', ?)",
            (store.stamp(),),
        )
        return {'indexed': len(batch), 'total': indexed_cnt + len(batch), 'status': 'synced'}


def _save_det_claim(db, company_id: str, subject: str, relationship: str, obj: str, scope: str,
                    source_id: str, source_url: str, source_sha256: str, known_from: str,
                    page_num: int, quote: str, economic_relevance: str) -> bool:
    q = ' '.join(str(quote or '').split()).strip()[:500]
    o = ' '.join(str(obj or '').split()).strip()[:160]
    if len(q) < 16 or not o:
        return False
    row = {
        'subject': subject,
        'relationship': relationship,
        'object': o,
        'scope': scope,
        'quantity_as_reported': None,
        'economic_relevance': economic_relevance,
        'evidence': {'source_id': source_id, 'page': page_num, 'quote': q},
        'company_id': company_id,
        'call_id': 'deterministic-profile-extractor',
        'source_sha256': source_sha256,
        'source_url': source_url,
        'known_from': known_from,
        'effective_from': None,
        'effective_to': None,
        'evidence_tier': 'B',
        'confidence': 'deterministic_official_filing_excerpt',
        'status': 'deterministic_exact_span_not_llm_verified',
        'independently_verified': False,
    }
    if bi.claim_issues(row):
        return False
    row['id'] = store.fingerprint(row)
    cur = db.execute(
        'INSERT OR IGNORE INTO research_generated_claims VALUES(?,?,?,?,?)',
        (row['id'], company_id, source_id, known_from, store.encode(row)),
    )
    return bool(cur.rowcount)


def extract_deterministic_profile_claims(
    research_path: Path | str,
    company_id: str,
    pack: dict,
    *,
    subject_name: str | None = None,
    max_new: int = 12,
) -> dict:
    """Extract source-backed, verbatim-quoted business exposure claims with ZERO LLM calls."""
    if not company_id or str(company_id).startswith('DISCOVERED_'):
        return {'saved': 0, 'skipped': 'invalid_company_id'}
    known_from = pack.get('public_at')
    sid = pack.get('source_id')
    if not known_from or not sid or not (pack.get('pages') or []):
        return {'saved': 0, 'skipped': 'missing_source_or_time'}
    subject = subject_name or company_id
    surl = pack.get('source_url') or ''
    ssha = pack.get('source_sha256') or ''
    saved = 0
    seen_keys: set[tuple[str, str]] = set()
    with store.connect(research_path) as db:
        for pg in (pack.get('pages') or [])[:12]:
            if saved >= max_new:
                break
            pnum = int(pg.get('page') or 1)
            raw_txt = ' '.join(str(pg.get('text') or '').split())
            if len(raw_txt) < 40:
                continue
            low = raw_txt.lower()
            # 1. Raw material / commodity consumption
            for mat in _RAW_MATERIAL_TERMS:
                if saved >= max_new:
                    break
                if mat in low and ('consumes', mat) not in seen_keys:
                    idx = low.find(mat)
                    q = raw_txt[max(0, idx - 80):min(len(raw_txt), idx + len(mat) + 120)]
                    if re.search(r'\b(?:raw\s+materials?|inputs?|fuels?|feedstocks?|costs?|consum\w*|procure\w*|purchase\w*|import\w*|price\s+volatility|manufactur\w*|refin\w*|smelt\w*|crushing)\b', q, re.I):
                        if _save_det_claim(db, company_id, subject, 'consumes', mat, 'official filing disclosure',
                                           sid, surl, ssha, known_from, pnum, q, 'input_cost_or_commodity_exposure'):
                            seen_keys.add(('consumes', mat)); saved += 1
            # 2. Subsidiaries / joint ventures
            for m in _SUBSIDIARY_JV_RE.finditer(raw_txt):
                if saved >= max_new:
                    break
                ent = (m.group(1) or m.group(2) or '').strip(' ,.')
                if len(ent) < 5 or re.search(r'^(?:the|this|a|an|our)\b', ent, re.I):
                    continue
                if ('owns_subsidiary', ent.lower()) not in seen_keys:
                    q = raw_txt[max(0, m.start() - 30):min(len(raw_txt), m.end() + 70)]
                    if _save_det_claim(db, company_id, subject, 'owns_subsidiary', ent, 'official filing corporate structure',
                                       sid, surl, ssha, known_from, pnum, q, 'subsidiary_or_jv_exposure'):
                        seen_keys.add(('owns_subsidiary', ent.lower())); saved += 1
            # 3. Geographic / export exposure
            for m in _GEO_EXPORT_RE.finditer(raw_txt):
                if saved >= max_new:
                    break
                q = m.group(1).strip()
                geo_hit = re.search(r'(united\s+states|north\s+america|european\s+union|europe|middle\s+east|saudi\s+arabia|\buae\b|africa|china|japan|southeast\s+asia|united\s+kingdom|\buk\b|germany)', q, re.I)
                if not geo_hit:
                    continue
                geo = geo_hit.group(1)
                if ('sells_in', geo.lower()) not in seen_keys:
                    if _save_det_claim(db, company_id, subject, 'sells_in', geo, 'official filing geographic disclosure',
                                       sid, surl, ssha, known_from, pnum, q, 'geographic_revenue_or_export_exposure'):
                        seen_keys.add(('sells_in', geo.lower())); saved += 1
            # 4. Regulations & government scheme dependencies
            for m in _REGULATION_RE.finditer(raw_txt):
                if saved >= max_new:
                    break
                q = m.group(1).strip()
                reg_hit = re.search(r'(usfda|u\.?s\.?\s*fda|dgtr|anti[- ]dumping|safeguard\s+duty|customs\s+duty|pli\s+scheme|production\s+linked\s+incentive|sebi|rbi|irdai|cerc|trai|nhai|pm\s+e-?drive|export\s+duty|import\s+duty|tariff)', q, re.I)
                if not reg_hit:
                    continue
                reg = reg_hit.group(1)
                if ('subject_to', reg.lower()) not in seen_keys:
                    if _save_det_claim(db, company_id, subject, 'subject_to', reg, 'official filing regulatory disclosure',
                                       sid, surl, ssha, known_from, pnum, q, 'regulatory_or_policy_dependency'):
                        seen_keys.add(('subject_to', reg.lower())); saved += 1
            # 5. Currency / FX hedging exposure
            for m in _FX_EXPOSURE_RE.finditer(raw_txt):
                if saved >= max_new:
                    break
                q = m.group(1).strip()
                if ('has_demand_driver', 'fx_exposure') not in seen_keys:
                    if _save_det_claim(db, company_id, subject, 'has_demand_driver', 'foreign exchange and currency exposure',
                                       'official filing FX/hedging disclosure', sid, surl, ssha, known_from, pnum, q, 'currency_and_hedging_exposure'):
                        seen_keys.add(('has_demand_driver', 'fx_exposure')); saved += 1
    return {'saved': saved, 'company_id': company_id, 'source_id': sid}


def build_company_profile(research_path: Path | str, company_id: str, *, cutoff: str | None = None) -> dict:
    """Return structured, source-backed 11-dimension company profile strictly up to ``cutoff``."""
    rpath = Path(research_path)
    if not rpath.exists() or not company_id:
        return {'company_id': company_id, 'dimensions': {}, 'claim_count': 0}
    cutoff_dt = utc(cutoff) if cutoff else None
    dims: dict[str, list[dict]] = {}
    total = 0
    with store.connect(rpath, readonly=True) as db:
        rows = db.execute('SELECT known_from, payload FROM research_generated_claims WHERE company=?', (company_id,)).fetchall()
        for r in rows:
            try:
                cl = json.loads(r['payload'] or '{}')
                kd = utc(cl.get('known_from') or r['known_from'])
                if cutoff_dt and kd > cutoff_dt:
                    continue
            except (TypeError, ValueError):
                continue
            rel = cl.get('relationship') or 'operates_in'
            dim = _DIM_BY_REL.get(rel, 'revenue_segments')
            dims.setdefault(dim, []).append({
                'relationship': rel,
                'object': cl.get('object'),
                'scope': cl.get('scope'),
                'quantity': cl.get('quantity_as_reported'),
                'known_from': cl.get('known_from') or r['known_from'],
                'source_url': cl.get('source_url'),
                'confidence': cl.get('confidence') or cl.get('status'),
                'economic_relevance': cl.get('economic_relevance'),
                'quote': ((cl.get('evidence') or {}).get('quote') or '')[:260],
            })
            total += 1
        has_facts = bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='research_facts'").fetchone())
        if has_facts:
            for r in db.execute('SELECT payload FROM research_facts WHERE company=? LIMIT 15', (company_id,)):
                try:
                    f = json.loads(r[0] or '{}')
                    if cutoff_dt and f.get('public_at') and utc(f['public_at']) > cutoff_dt:
                        continue
                    dims.setdefault('financial_health', []).append({
                        'metric': f.get('metric'), 'value': f.get('value'), 'unit': f.get('unit'),
                        'period_end': f.get('period_end'), 'basis': f.get('basis'),
                        'known_from': f.get('public_at'), 'source_id': f.get('source_id'),
                    })
                except (TypeError, ValueError):
                    continue
    return {
        'company_id': company_id,
        'claim_count': total,
        'covered_dimensions': sorted(dims.keys()),
        'dimensions': {k: v[:6] for k, v in dims.items()},
    }


def enrich_active_companies(research_path: Path | str, live_path: Path | str, *, max_companies: int = 80) -> dict:
    """Progressively enrich profiles for active listed companies from already-retained official filings (0 LLM calls)."""
    rpath, lpath = Path(research_path), Path(live_path)
    if not rpath.exists() or not lpath.exists():
        return {'companies_processed': 0, 'claims_added': 0, 'status': 'missing_db'}
    active: list[tuple[str, str, str, str]] = []
    seen_sids: set[str] = set()
    with store.connect(lpath, readonly=True) as ldb:
        rows = ldb.execute(
            """SELECT acquired_at, payload FROM live_news
               WHERE provider IN ('nse','bse')
                 AND json_extract(payload,'$.document_source_id') IS NOT NULL
                 AND json_extract(payload,'$.security_identity.ticker') IS NOT NULL
               ORDER BY acquired_at DESC LIMIT 600"""
        ).fetchall()
    seen_tickers: dict[str, int] = {}
    for r in rows:
        ev = json.loads(r['payload'] or '{}')
        si = ev.get('security_identity') or {}
        tk = si.get('ticker')
        sid = ev.get('document_source_id')
        if not tk or not sid or str(tk).isdecimal() or str(tk).startswith('DISCOVERED_') or sid in seen_sids:
            continue
        if seen_tickers.get(tk, 0) >= 2:
            continue
        if len(seen_tickers) >= max_companies and tk not in seen_tickers:
            continue
        seen_tickers[tk] = seen_tickers.get(tk, 0) + 1
        seen_sids.add(sid)
        active.append((tk, si.get('name') or tk, sid, ev.get('published_at') or r['acquired_at']))

    claims_added = 0
    docs_scanned = 0
    for tk, name, sid, pub in active:
        try:
            src = bi.read_source(rpath, sid)
            pack = bi.source_pack(src, pub, max_pages=10, max_chars=24000)
            res = extract_deterministic_profile_claims(rpath, tk, pack, subject_name=name, max_new=8)
            claims_added += int(res.get('saved') or 0)
            docs_scanned += 1
        except Exception:
            continue
    sync_res = rebuild_index(rpath) if claims_added else {'indexed': 0}
    return {
        'companies_processed': len(seen_tickers),
        'docs_scanned': docs_scanned,
        'claims_added': claims_added,
        'fts_indexed': sync_res.get('indexed', 0),
    }


def find_exposed_companies(
    research_path: Path | str,
    *,
    mechanism_terms: list[str] | None = None,
    products: list[str] | None = None,
    industries: list[str] | None = None,
    geographies: list[str] | None = None,
    raw_materials: list[str] | None = None,
    cutoff: str | None = None,
    limit: int = 8,
    max_age_days: int = 730,
) -> list[dict]:
    """Find source-backed listed Indian companies potentially exposed to an external/indirect event.

    Strictly respects point-in-time cutoff (``known_from <= cutoff``) and NEVER uses
    hardcoded sector rules (e.g. crude->aviation). Every hit cites exact source-backed claims.
    """
    rpath = Path(research_path)
    if not rpath.exists():
        return []
    tokens = _tokenize_query(
        list(raw_materials or [])
        + list(products or [])
        + list(industries or [])
        + list(geographies or [])
        + list(mechanism_terms or [])
    )
    if not tokens:
        return []
    tok_set = set(tokens)
    high_spec_set = set(_tokenize_query(list(raw_materials or []) + list(products or [])))

    cutoff_dt = None
    if cutoff:
        try:
            cutoff_dt = utc(cutoff)
        except ValueError:
            cutoff_dt = None

    fts_query = ' OR '.join(f'"{t}"' for t in tokens[:18])
    try:
        rebuild_index(rpath)
        with store.connect(rpath, readonly=True) as db:
            hits = db.execute(
                '''SELECT claim_id, company_id, relationship, known_from, bm25(company_knowledge_fts) AS rank
                   FROM company_knowledge_fts
                   WHERE company_knowledge_fts MATCH ?
                   ORDER BY rank
                   LIMIT 160''',
                (fts_query,),
            ).fetchall()
            if not hits:
                return []
            claim_ids = [h['claim_id'] for h in hits]
            placeholders = ','.join('?' for _ in claim_ids)
            claim_rows = {
                r['id']: json.loads(r['payload'])
                for r in db.execute(
                    f'SELECT id, payload FROM research_generated_claims WHERE id IN ({placeholders})',
                    tuple(claim_ids),
                )
            }
    except sqlite3.Error:
        return []

    by_company: dict[str, dict] = {}
    for h in hits:
        cid = h['claim_id']
        comp = h['company_id']
        if not comp or str(comp).startswith('DISCOVERED_'):
            continue
        claim = claim_rows.get(cid)
        if not claim:
            continue
        known_raw = claim.get('known_from') or h['known_from']
        if not known_raw:
            continue
        try:
            known_dt = utc(known_raw)
        except ValueError:
            continue
        if cutoff_dt:
            if known_dt > cutoff_dt:
                continue
            if (cutoff_dt - known_dt).days > max_age_days:
                continue
        if bi.claim_issues(claim):
            continue
        rel = h['relationship'] or ''
        claim_blob = ' '.join(str(x or '') for x in (claim.get('object'), claim.get('scope'), (claim.get('evidence') or {}).get('quote'))).lower()
        claim_toks = set(_tokenize_query([claim_blob]))
        matched = tok_set & claim_toks
        # Require specific economic overlap: >=2 distinctive tokens OR 1 high-specificity input/product token on a direct exposure relation!
        strong_single = bool(matched & high_spec_set and rel in ('consumes', 'produces', 'manufactures', 'supplies_to', 'buys_from', 'subject_to', 'owns_subsidiary'))
        if len(matched) < 2 and not strong_single:
            continue
        entry = by_company.setdefault(
            comp,
            {
                'company_id': comp, 'score': 0.0, 'matched_relationships': set(),
                'exposure_dimensions': set(), 'matched_terms': set(), 'claim_ids': [], 'claims': [],
            },
        )
        weight = _REL_WEIGHT.get(rel, 1.0)
        entry['score'] += max(0.1, -float(h['rank'])) * weight
        entry['matched_relationships'].add(rel)
        entry['exposure_dimensions'].add(_DIM_BY_REL.get(rel, 'revenue_segments'))
        entry['matched_terms'].update(matched)
        if len(entry['claim_ids']) < 4:
            entry['claim_ids'].append(cid)
            entry['claims'].append({
                'id': cid,
                'relationship': rel,
                'object': claim.get('object'),
                'scope': claim.get('scope'),
                'known_from': known_raw,
                'source_url': claim.get('source_url'),
                'confidence': claim.get('confidence') or claim.get('status'),
                'quote': (claim.get('evidence') or {}).get('quote'),
            })

    ranked = sorted(by_company.values(), key=lambda x: (-x['score'], x['company_id']))[:limit]
    for r in ranked:
        r['score'] = round(r['score'], 3)
        r['matched_relationships'] = sorted(r['matched_relationships'])
        r['exposure_dimensions'] = sorted(r['exposure_dimensions'])
        r['matched_terms'] = sorted(r['matched_terms'])[:10]
    return ranked
