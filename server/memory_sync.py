"""Non-blocking adapters from operational evidence into compact research memory."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from . import intelligence_memory as memory, research_store as store

ROOT=Path(__file__).resolve().parents[1]
DEFAULT=ROOT/'runtime/intelligence-memory.sqlite3'


def _existing_source_usable(path: Path, source_id: str, frozen: str) -> bool:
    """Reuse an already-frozen immutable source row when its timestamps precede the new freeze."""
    with memory.connect(path) as db:
        row = db.execute('SELECT published_at, acquired_at FROM memory_sources WHERE id=?', (source_id,)).fetchone()
    if not row:
        return False
    try:
        return max(memory.instant(row['published_at']), memory.instant(row['acquired_at'])) <= memory.instant(frozen)
    except ValueError:
        return False


def equity_assessment(
    path: Path,
    event: dict,
    assessment: dict,
    company_id: str,
    *,
    recovered_sha256: str | None = None,
    payload_basis: str = 'original_document_hash',
) -> dict:
    """Copy only source-backed information available when the original decision froze."""
    frozen = assessment.get('frozen_at') or assessment.get('analysis_completed_at') or assessment.get('completed_at')
    analysis = assessment.get('analysis') or {}
    source = analysis.get('event_source') or {}
    published = event.get('published_at') or assessment.get('news_publication_at')
    acquired = event.get('document_acquired_at') or event.get('acquired_at')
    url = source.get('source_url') or event.get('url')
    sha = source.get('source_sha256') or event.get('source_sha256') or recovered_sha256
    if not all((frozen, published, acquired, url, sha)):
        return {'status': 'skipped_missing_source_or_time'}
    if max(memory.instant(published), memory.instant(acquired)) > memory.instant(frozen):
        return {'status': 'skipped_evidence_after_freeze'}
    memory.initialize(path)
    event_id = 'equity:' + str(assessment['id'])
    decision = assessment.get('decision') or 'unknown'
    dev = analysis.get('development') or {}
    catalyst = dev.get('event_type') or event.get('category') or decision or 'unclassified'
    candidate_source_id = memory.fingerprint([url, sha])
    if _existing_source_usable(path, candidate_source_id, frozen):
        source_id = candidate_source_id
    else:
        with memory.connect(path) as db:
            ex = db.execute('SELECT id FROM memory_sources WHERE id=?', (candidate_source_id,)).fetchone()
        if ex:
            # Existing immutable source has a later acquired_at than this older freeze;
            # keep both immutable without rewriting history.
            alt_id = memory.fingerprint([url, sha, acquired])
            source_id = alt_id if _existing_source_usable(path, alt_id, frozen) else memory.add_source(path, {
                'id': alt_id, 'url': url, 'sha256': sha, 'published_at': published,
                'acquired_at': acquired, 'provider': event.get('provider'),
                'payload_basis': payload_basis,
            })
        else:
            source_id = memory.add_source(path, {
                'url': url, 'sha256': sha, 'published_at': published,
                'acquired_at': acquired, 'provider': event.get('provider'),
                'payload_basis': payload_basis,
            })
    memory.add_event(path, {
        'id': event_id, 'subject_kind': 'company', 'subject_id': company_id,
        'catalyst': catalyst, 'published_at': published, 'acquired_at': acquired,
        'source_event_id': event.get('id'),
        'independent_cluster_id': event.get('identity') or event.get('id'),
    })
    memory.attach_source(path, event_id, source_id)
    hypotheses = (analysis.get('reasoning') or {}).get('hypotheses') or []
    hypothesis = next((h for h in hypotheses if h.get('company_id') == company_id), {})
    assessment_kind = (
        'ai_analyzed' if analysis
        else ('screening_filtered_without_document' if payload_basis == 'feed_index_hash_document_not_downloaded'
              else 'deterministic_or_screening')
    )
    mechanism = hypothesis.get('mechanism') or dev.get('economic_development') or event.get('title')
    assessment_id = memory.freeze_assessment(path, event_id, frozen, {
        'id': 'equity:' + str(assessment['id']),
        'decision': decision,
        'assessment_kind': assessment_kind,
        'development_title': dev.get('title') or event.get('title'),
        'payload_basis': payload_basis,
        'direction': hypothesis.get('direction'),
        'mechanism': mechanism,
        'confidence_basis': 'provisional_source_and_financial_review' if analysis else 'screening_or_deterministic_record',
        'review_status': analysis.get('financial_review_status'),
        'alternative_explanations': hypothesis.get('counterarguments') or [],
        'financial_materiality': hypothesis.get('materiality'),
        'market_probability': None,
        'verified_training_eligible': False,
        'original_assessment_hash': memory.fingerprint(assessment),
    }, [source_id])
    return {'status': 'frozen', 'event_id': event_id, 'assessment_id': assessment_id, 'assessment_kind': assessment_kind}


def commodity_ledger(path: Path, row: dict) -> dict:
    frozen=row['captured_at'];payload=json.loads(row['payload'])
    drivers=[]
    for driver in payload.get('drivers') or []:
        published=driver.get('source_time')
        urls=driver.get('sources') or []
        if not published or not urls or memory.instant(published)>memory.instant(frozen):continue
        drivers.append((driver,published,urls[0]))
    if not drivers:return {'status':'skipped_no_dated_source'}
    memory.initialize(path)
    public=min((published for _,published,_ in drivers),key=memory.instant)
    event_id='commodity:'+row['id']
    first=drivers[0][0]
    event={'id':event_id,'subject_kind':'commodity','subject_id':row['asset'],
           'contract_id':row['mcx_symbol'],'catalyst':first.get('family') or row['category'],
           'published_at':public,'acquired_at':frozen,
           'independent_cluster_id':memory.fingerprint([row['asset'],first.get('event_key') or first.get('family'),public])}
    memory.add_event(path,event)
    source_ids=[]
    for driver,published,url in drivers:
        # The ledger holds a dated extracted driver, not the original HTTP body.
        sid=memory.add_source(path,{'url':url,'sha256':memory.fingerprint(driver),
            'published_at':published,'acquired_at':frozen,
            'provider':'commodity_source_pipeline','bounded_excerpt':str(driver.get('fact') or '')[:4000],
            'hash_basis':'frozen_extracted_driver_not_original_document'})
        memory.attach_source(path,event_id,sid);source_ids.append(sid)
    aid=memory.freeze_assessment(path,event_id,frozen,{
        'id':event_id,'direction':row['direction'],'mechanism':first.get('mechanism'),
        'confidence_basis':payload.get('basis'),'drivers':[
            {'event_key':d.get('event_key'),'direction':d.get('direction'),
             'source_time':p,'family':d.get('family')} for d,p,_ in drivers],
        'alternative_explanations':payload.get('opposing_factors') or [],
        'invalidation_conditions':payload.get('unknowns') or [],
        'contract_id':row['mcx_symbol'],'market_probability':None,
        'verified_training_eligible':False,
        'original_ledger_hash':memory.fingerprint(payload)},source_ids)
    return {'status':'frozen','event_id':event_id,'assessment_id':aid}


def sync_commodity(path: Path, commodity_path: Path, *, limit=50) -> dict:
    memory.initialize(path)
    with store.connect(commodity_path,readonly=True) as db:
        rows=[dict(r) for r in db.execute('''SELECT id,asset,captured_at,direction,category,mcx_symbol,payload
            FROM commodity_assessment_ledger ORDER BY captured_at DESC LIMIT ?''',(limit,))]
        has_outcomes=bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='commodity_outcome_horizons'").fetchone())
        outcomes=[dict(r) for r in db.execute("""SELECT assessment_id,horizon,observed_at,payload
            FROM commodity_outcome_horizons WHERE status='observed'
            ORDER BY observed_at DESC LIMIT 1000""")] if has_outcomes else []
    with memory.connect(path) as db:
        known={r['id'] for r in db.execute("SELECT id FROM memory_assessments WHERE id LIKE 'commodity:%'")}
        known_outcomes={(r['assessment_id'],r['horizon']) for r in db.execute("SELECT assessment_id,horizon FROM memory_outcomes WHERE assessment_id LIKE 'commodity:%'")}
    frozen=skipped=observed=0
    for row in rows:
        aid='commodity:'+row['id']
        if aid in known:
            frozen+=1
            continue
        result=commodity_ledger(path,row)
        if result['status']=='frozen':
            frozen+=1
            known.add(aid)
        else:
            skipped+=1
    for row in outcomes:
        aid='commodity:'+row['assessment_id']
        if aid not in known:continue
        if (aid,row['horizon']) in known_outcomes:
            observed+=1
            continue
        value=json.loads(row['payload'])
        at=value.get('target_bar_at') or value.get('target_at')
        measured=row['observed_at']
        if not at or not measured or value.get('return_pct') is None:continue
        memory.add_outcome(path,aid,row['horizon'],{
            'observed_at':at,'measured_at':measured,'return_pct':value['return_pct'],
            'mfe_pct':value.get('mfe_pct'),'mae_pct':value.get('mae_pct'),
            'raw_candles_sha256':value.get('raw_candles_sha256'),
            'contract':value.get('contract'),'evidence_status':'experimental_unadjusted',
            'overlap':value.get('duplicate_event_cluster'),
            'rollover_proximity':value.get('rollover_proximity')})
        known_outcomes.add((aid,row['horizon']))
        observed+=1
    return {'frozen_assessments_seen':frozen,'skipped_missing_dated_source':skipped,
            'observed_horizons_seen':observed,'verified_training_labels_added':0}


def sync_equity(path: Path, research_path: Path, *, limit: int = 300) -> dict:
    """Idempotently sync frozen equity assessments AND observed outcomes into intelligence-memory.sqlite3."""
    rpath = Path(research_path)
    if not rpath.is_file():
        return {'assessments_synced': 0, 'outcomes_synced': 0, 'status': 'missing_research_db'}
    memory.initialize(path)
    with store.connect(rpath, readonly=True) as db:
        has_ass = bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='research_prospective_assessments'").fetchone())
        if not has_ass:
            return {'assessments_synced': 0, 'outcomes_synced': 0, 'status': 'missing_tables'}
        ass_rows = db.execute(
            """SELECT id, event_id, completed_at, payload
               FROM research_prospective_assessments
               WHERE json_extract(payload, '$.analysis') IS NOT NULL
               ORDER BY completed_at ASC
               LIMIT ?""",
            (limit,),
        ).fetchall()
        has_out = bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='research_prospective_outcomes'").fetchone())
        out_rows = db.execute(
            """SELECT assessment_id, state, payload
               FROM research_prospective_outcomes
               WHERE state != 'pending_future_market_data'
                 AND (json_extract(payload, '$.observation') IS NOT NULL
                      OR json_extract(payload, '$.observed_outcome') IS NOT NULL)
               LIMIT 5000"""
        ).fetchall() if has_out else []
        # Also load ALL assessments referenced by observed outcomes (even if outside LIMIT or without $.analysis)
        out_aids = sorted({str(r['assessment_id']) for r in out_rows})
        seen_ids = {str(r['id']) for r in ass_rows}
        extra_aids = [aid for aid in out_aids if aid not in seen_ids]
        extra_ass_rows = []
        for i in range(0, len(extra_aids), 200):
            chunk = extra_aids[i:i + 200]
            ph = ','.join('?' for _ in chunk)
            extra_ass_rows.extend(db.execute(
                f'SELECT id, event_id, completed_at, payload FROM research_prospective_assessments WHERE id IN ({ph})',
                tuple(chunk),
            ).fetchall())
        has_rs = bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='research_sources'").fetchone())
        # Pre-resolve legitimate document sha256 from research_sources (NEVER invent hashes!)
        recovered_by_sid: dict[str, str] = {}
        recovered_by_url: dict[str, str] = {}
        if has_rs:
            all_rows_for_lookup = list(ass_rows) + list(extra_ass_rows)
            doc_sids = set()
            urls_needing_sha = set()
            for r in all_rows_for_lookup:
                ap = json.loads(r['payload'] or '{}')
                ev = ap.get('original_news') or {}
                src = (ap.get('analysis') or {}).get('event_source') or {}
                if not (src.get('source_sha256') or ev.get('source_sha256')):
                    if ev.get('document_source_id'):
                        doc_sids.add(str(ev['document_source_id']))
                    if src.get('source_url') or ev.get('url'):
                        urls_needing_sha.add(str(src.get('source_url') or ev.get('url')))
            sid_list = sorted(doc_sids)
            for i in range(0, len(sid_list), 200):
                chunk = sid_list[i:i + 200]
                ph = ','.join('?' for _ in chunk)
                for rr in db.execute(f"SELECT id, sha256 FROM research_sources WHERE id IN ({ph}) AND sha256 IS NOT NULL AND sha256!=''", tuple(chunk)):
                    recovered_by_sid[str(rr['id'])] = str(rr['sha256'])
            url_list = sorted(urls_needing_sha)
            for i in range(0, len(url_list), 200):
                chunk = url_list[i:i + 200]
                ph = ','.join('?' for _ in chunk)
                for rr in db.execute(f"SELECT url, sha256 FROM research_sources WHERE url IN ({ph}) AND sha256 IS NOT NULL AND sha256!=''", tuple(chunk)):
                    recovered_by_url.setdefault(str(rr['url']), str(rr['sha256']))

    with memory.connect(path) as db:
        known_ass = {r['id'] for r in db.execute("SELECT id FROM memory_assessments WHERE id LIKE 'equity:%'")}
        known_out = {(r['assessment_id'], r['horizon']) for r in db.execute("SELECT assessment_id, horizon FROM memory_outcomes WHERE assessment_id LIKE 'equity:%'")}

    synced_ass = 0
    synced_out = 0
    skipped = 0
    skip_reasons: dict[str, int] = {}
    outcome_ass_kinds: dict[str, int] = {}
    out_aid_set = set(out_aids)
    for row in sorted(list(ass_rows) + list(extra_ass_rows), key=lambda r: str(r['completed_at'] or '')):
        raw_id = str(row['id'])
        aid = 'equity:' + raw_id
        if aid in known_ass:
            continue
        try:
            ass = json.loads(row['payload'] or '{}')
            if not ass.get('id'):
                ass['id'] = raw_id
            if not ass.get('completed_at') and row['completed_at']:
                ass['completed_at'] = row['completed_at']
            event = ass.get('original_news') or {}
            analysis = ass.get('analysis') or {}
            src = analysis.get('event_source') or {}
            hyps = (analysis.get('reasoning') or {}).get('hypotheses') or []
            company_id = (
                (hyps[0].get('company_id') if hyps else None)
                or (event.get('security_identity') or {}).get('ticker')
                or (event.get('security_identity') or {}).get('company_key')
                or 'unknown'
            )
            url = src.get('source_url') or event.get('url') or ''
            existing_sha = src.get('source_sha256') or event.get('source_sha256')
            recovered_sha = None
            basis = 'original_document_hash'
            if not existing_sha:
                dsid = str(event.get('document_source_id') or '')
                if dsid and dsid in recovered_by_sid:
                    recovered_sha = recovered_by_sid[dsid]
                    basis = 'recovered_research_sources_doc_hash'
                elif url and url in recovered_by_url:
                    recovered_sha = recovered_by_url[url]
                    basis = 'recovered_research_sources_url_hash'
                elif event.get('feed_source_sha256'):
                    recovered_sha = str(event['feed_source_sha256'])
                    basis = 'feed_index_hash_document_not_downloaded'
            res = equity_assessment(path, event, ass, company_id, recovered_sha256=recovered_sha, payload_basis=basis)
            if res.get('status') == 'frozen':
                known_ass.add(aid)
                synced_ass += 1
                if raw_id in out_aid_set:
                    k = res.get('assessment_kind') or 'unknown'
                    outcome_ass_kinds[k] = outcome_ass_kinds.get(k, 0) + 1
            else:
                skipped += 1
                sk = res.get('status') or 'skipped'
                skip_reasons[sk] = skip_reasons.get(sk, 0) + 1
        except Exception as exc:
            skipped += 1
            ek = f'{type(exc).__name__}:{str(exc)[:60]}'
            skip_reasons[ek] = skip_reasons.get(ek, 0) + 1

    outcome_skip_reasons: dict[str, int] = {}
    for row in out_rows:
        aid = 'equity:' + str(row['assessment_id'])
        if aid not in known_ass:
            outcome_skip_reasons['parent_assessment_not_synced'] = outcome_skip_reasons.get('parent_assessment_not_synced', 0) + 1
            continue
        try:
            op = json.loads(row['payload'] or '{}')
            horizon = op.get('horizon') or 'unknown'
            obs = op.get('observation') if isinstance(op.get('observation'), dict) else (
                op.get('observed_outcome') if isinstance(op.get('observed_outcome'), dict) else None
            )
            if not obs or (aid, horizon) in known_out:
                continue
            ret = obs.get('stock_return_pct')
            if ret is None:
                ret = obs.get('return_pct')
            if ret is None:
                ret = obs.get('raw_return_pct')
            observed_at = obs.get('exit_time') or obs.get('target_at') or op.get('last_observation_check_at')
            measured_at = op.get('last_observation_check_at') or observed_at
            if ret is None or not observed_at or not measured_at:
                outcome_skip_reasons['missing_return_or_timestamp'] = outcome_skip_reasons.get('missing_return_or_timestamp', 0) + 1
                continue
            memory.add_outcome(path, aid, horizon, {
                'observed_at': observed_at,
                'measured_at': measured_at,
                'entry_time': obs.get('entry_time'),
                'return_pct': ret,
                'benchmark_return_pct': obs.get('benchmark_return_pct'),
                'excess_return_pct': obs.get('excess_return_pct') if obs.get('excess_return_pct') is not None else obs.get('excess_return_pp'),
                'corporate_actions_verified': bool(obs.get('corporate_actions_verified', False)),
                'evidence_status': obs.get('status') or op.get('status') or row['state'] or 'observed_provisional_unadjusted',
                'verified_training_eligible': False,
            })
            known_out.add((aid, horizon))
            synced_out += 1
        except Exception as exc:
            ok = f'{type(exc).__name__}:{str(exc)[:60]}'
            outcome_skip_reasons[ok] = outcome_skip_reasons.get(ok, 0) + 1
            continue

    return {
        'assessments_synced': synced_ass,
        'outcomes_synced': synced_out,
        'skipped': skipped,
        'skip_reasons': skip_reasons,
        'outcome_skip_reasons': outcome_skip_reasons,
        'outcome_assessment_kinds_synced': outcome_ass_kinds,
        'verified_training_labels_added': 0,
    }
