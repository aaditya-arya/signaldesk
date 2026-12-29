"""Non-blocking adapters from operational evidence into compact research memory."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from . import intelligence_memory as memory, research_store as store

ROOT=Path(__file__).resolve().parents[1]
DEFAULT=ROOT/'runtime/intelligence-memory.sqlite3'


def equity_assessment(path: Path, event: dict, assessment: dict, company_id: str) -> dict:
    """Copy only source-backed information available when the original decision froze."""
    frozen=assessment.get('frozen_at') or assessment.get('analysis_completed_at')
    analysis=assessment.get('analysis') or {}
    source=analysis.get('event_source') or {}
    published=event.get('published_at') or assessment.get('news_publication_at')
    acquired=event.get('document_acquired_at') or event.get('acquired_at')
    url=source.get('source_url') or event.get('url')
    sha=source.get('source_sha256') or event.get('source_sha256')
    if not all((frozen,published,acquired,url,sha)):
        return {'status':'skipped_missing_source_or_time'}
    if max(memory.instant(published),memory.instant(acquired))>memory.instant(frozen):
        return {'status':'skipped_evidence_after_freeze'}
    memory.initialize(path)
    event_id='equity:'+str(assessment['id'])
    catalyst=(analysis.get('development') or {}).get('event_type') or event.get('category') or 'unclassified'
    source_id=memory.add_source(path,{'url':url,'sha256':sha,'published_at':published,
        'acquired_at':acquired,'provider':event.get('provider'),
        'payload_basis':'original_document_hash'})
    memory.add_event(path,{'id':event_id,'subject_kind':'company','subject_id':company_id,
        'catalyst':catalyst,'published_at':published,'acquired_at':acquired,
        'source_event_id':event.get('id'),'independent_cluster_id':event.get('identity') or event.get('id')})
    memory.attach_source(path,event_id,source_id)
    hypotheses=(analysis.get('reasoning') or {}).get('hypotheses') or []
    hypothesis=next((h for h in hypotheses if h.get('company_id')==company_id),{})
    assessment_id=memory.freeze_assessment(path,event_id,frozen,{
        'id':'equity:'+str(assessment['id']),
        'direction':hypothesis.get('direction'),
        'mechanism':hypothesis.get('mechanism'),
        'confidence_basis':'provisional_source_and_financial_review',
        'review_status':analysis.get('financial_review_status'),
        'alternative_explanations':hypothesis.get('counterarguments') or [],
        'financial_materiality':hypothesis.get('materiality'),
        'market_probability':None,'verified_training_eligible':False,
        'original_assessment_hash':memory.fingerprint(assessment)},[source_id])
    return {'status':'frozen','event_id':event_id,'assessment_id':assessment_id}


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
               ORDER BY completed_at DESC
               LIMIT ?""",
            (limit,),
        ).fetchall()
        has_out = bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='research_prospective_outcomes'").fetchone())
        out_rows = db.execute(
            """SELECT assessment_id, payload
               FROM research_prospective_outcomes
               WHERE state != 'pending_future_market_data'
                 AND json_extract(payload, '$.observed_outcome') IS NOT NULL
               LIMIT 1000"""
        ).fetchall() if has_out else []

    with memory.connect(path) as db:
        known_ass = {r['id'] for r in db.execute("SELECT id FROM memory_assessments WHERE id LIKE 'equity:%'")}
        known_out = {(r['assessment_id'], r['horizon']) for r in db.execute("SELECT assessment_id, horizon FROM memory_outcomes WHERE assessment_id LIKE 'equity:%'")}

    synced_ass = 0
    synced_out = 0
    skipped = 0
    for row in ass_rows:
        aid = 'equity:' + str(row['id'])
        if aid in known_ass:
            continue
        try:
            ass = json.loads(row['payload'] or '{}')
            event = ass.get('original_news') or {}
            analysis = ass.get('analysis') or {}
            hyps = (analysis.get('reasoning') or {}).get('hypotheses') or []
            company_id = (
                (hyps[0].get('company_id') if hyps else None)
                or (event.get('security_identity') or {}).get('ticker')
                or (event.get('security_identity') or {}).get('company_key')
                or 'unknown'
            )
            res = equity_assessment(path, event, ass, company_id)
            if res.get('status') == 'frozen':
                known_ass.add(aid)
                synced_ass += 1
            else:
                skipped += 1
        except Exception:
            skipped += 1

    for row in out_rows:
        aid = 'equity:' + str(row['assessment_id'])
        if aid not in known_ass:
            continue
        try:
            op = json.loads(row['payload'] or '{}')
            horizon = op.get('horizon') or 'unknown'
            obs = op.get('observed_outcome') or {}
            if not isinstance(obs, dict) or (aid, horizon) in known_out:
                continue
            ret = obs.get('stock_return_pct')
            if ret is None:
                ret = obs.get('return_pct')
            observed_at = obs.get('target_at') or obs.get('exit_time') or op.get('last_observation_check_at')
            measured_at = op.get('last_observation_check_at') or observed_at
            if ret is None or not observed_at or not measured_at:
                continue
            memory.add_outcome(path, aid, horizon, {
                'observed_at': observed_at,
                'measured_at': measured_at,
                'return_pct': ret,
                'excess_return_pct': obs.get('excess_return_pct') or obs.get('excess_return_pp'),
                'evidence_status': 'observed_provisional_unadjusted',
            })
            known_out.add((aid, horizon))
            synced_out += 1
        except Exception:
            continue

    return {
        'assessments_synced': synced_ass,
        'outcomes_synced': synced_out,
        'skipped': skipped,
        'verified_training_labels_added': 0,
    }
