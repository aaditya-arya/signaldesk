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
}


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

    Strictly respects point-in-time cutoff (``known_from <= cutoff``). Returns ranked
    company IDs along with exact matching claim IDs and quotes.
    """
    rpath = Path(research_path)
    if not rpath.exists():
        return []
    tokens = _tokenize_query(
        list(products or [])
        + list(industries or [])
        + list(geographies or [])
        + list(raw_materials or [])
        + list(mechanism_terms or [])
    )
    if not tokens:
        return []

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
                   LIMIT 120''',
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
        entry = by_company.setdefault(
            comp,
            {'company_id': comp, 'score': 0.0, 'matched_relationships': set(), 'claim_ids': [], 'claims': []},
        )
        # bm25 returns negative scores where more negative = stronger match
        entry['score'] += max(0.1, -float(h['rank']))
        entry['matched_relationships'].add(h['relationship'])
        if len(entry['claim_ids']) < 4:
            entry['claim_ids'].append(cid)
            entry['claims'].append({
                'id': cid,
                'relationship': h['relationship'],
                'object': claim.get('object'),
                'scope': claim.get('scope'),
                'known_from': known_raw,
                'quote': (claim.get('evidence') or {}).get('quote'),
            })

    ranked = sorted(by_company.values(), key=lambda x: (-x['score'], x['company_id']))[:limit]
    for r in ranked:
        r['score'] = round(r['score'], 3)
        r['matched_relationships'] = sorted(r['matched_relationships'])
    return ranked
