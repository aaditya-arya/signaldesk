"""Read-only inspection of an already built historical research workspace."""
import json
import os
import re
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response

from . import research_store as store
from .research import similar, snapshots

router = APIRouter(prefix="/api/research", tags=["Historical research (paper only)"])
ROOT = Path(__file__).resolve().parents[1]


@router.get('/progress')
def operational_research_progress():
    path=ROOT/'research/results/current/research_progress.json'
    if not path.exists():return {'available':False,'external_delivery':False}
    return json.loads(path.read_text(encoding='utf-8'))


@router.get('/business/runtime')
def runtime_business_intelligence_status():
    from .business_intelligence import current
    return current()


@router.get('/business')
def business_knowledge_status():
    from .business_knowledge import current
    return current()


@router.get('/business/companies/{company_id}')
def business_company(company_id:str):
    from .business_knowledge import current
    value=current();key='company:'+company_id.removeprefix('company:')
    company=next((e for e in value.get('entities',[]) if e['id']==key and e['type']=='listed_company'),None)
    if company is None:raise HTTPException(404,'Company knowledge not found')
    owned={key}
    for _ in range(2):
        parents=set(owned)
        owned.update(r['object'] for r in value['relationships'] if r['subject'] in parents and r['predicate']=='owns_subsidiary')
    relationships=[r for r in value['relationships'] if r['subject'] in owned]
    return {'company':company,'relationships':relationships,
        'coverage':next((c for c in value['coverage'] if c['company_id']==key),None),
        'as_of':value['coverage_as_of'],'note':'Historical, source-supported assertions; unknown fields are not evidence of no exposure.',
        'market_reaction_probability':None,'external_delivery':False}


@router.get('/workbench')
def workbench_status():
    from .fundamental import workbench
    value = workbench()
    return {'available': value['report'] is not None, 'report': value['report']}


@router.get('/workbench/events')
def workbench_events(company: str = '', state: str = '', q: str = '', min_relative_volume: float = Query(default=0,ge=0,le=1000), limit: int = Query(default=100,ge=1,le=500)):
    from .fundamental import workbench
    rows=workbench()['events']
    rows=[r for r in rows if (not company or r['event']['company']==company) and (not state or r['eligibility']==state) and (not q or q.lower() in (r['event']['title']+' '+r['event']['economic_development']).lower())]
    if min_relative_volume:rows=[r for r in rows if (r.get('volume_context',{}).get('last_session_vs_prior20_median') or 0)>=min_relative_volume]
    rows=sorted(rows,key=lambda r:r['event']['public_at'] or '',reverse=True)
    return {'total':len(rows),'events':rows[:limit]}


@router.get('/workbench/materiality-reactions.png')
def workbench_figure():
    from .fundamental import RESULTS
    path=RESULTS/'materiality-reactions.png'
    if not path.exists():raise HTTPException(404,'No descriptive financial/reaction sample available')
    return Response(path.read_bytes(),media_type='image/png',headers={'Cache-Control':'no-cache'})


@router.get('/workbench/experimental-reliability.png')
def experimental_reliability_figure():
    from .fundamental import RESULTS
    path=RESULTS/'experimental-reliability.png'
    if not path.exists():raise HTTPException(404,'No experimental held-out reliability observations')
    return Response(path.read_bytes(),media_type='image/png',headers={'Cache-Control':'no-cache'})


@router.get('/workbench/events/{event_id}')
def workbench_event(event_id: str):
    from .fundamental import workbench
    row=next((r for r in workbench()['events'] if r['id']==event_id),None)
    if row is None:raise HTTPException(404,'Event not found')
    return row


@router.get('/workbench/artifacts/{sha256}')
def workbench_artifact(sha256: str):
    from .fundamental import DB
    if not re.fullmatch(r'[0-9a-f]{64}',sha256):raise HTTPException(404,'Artifact not found')
    with store.connect(DB,readonly=True) as db:
        row=db.execute('SELECT content,content_type FROM research_artifacts WHERE sha256=?',(sha256,)).fetchone()
    if not row:raise HTTPException(404,'Artifact not found')
    if store.fingerprint(bytes(row['content']))!=sha256:raise HTTPException(409,'Evidence integrity check failed')
    return Response(bytes(row['content']),media_type=row['content_type'] if row['content_type']!='text/html' else 'text/plain',headers={'X-Content-Type-Options':'nosniff','Content-Disposition':f'attachment; filename="{sha256}"'})


def research_path():
    return Path(os.getenv("SIGNALDESK_RESEARCH_DB", str(ROOT / "runtime/historical/research.sqlite3")))


def required_path():
    path = research_path()
    if not path.is_file():
        raise HTTPException(404, "Build the separate historical research workspace first")
    return path


@router.get("/status")
def status():
    path = research_path()
    if not path.is_file():
        return {"available": False, "mode": "historical_reconstruction", "paper_mode": True, "prediction_deployed": False}
    with store.connect(path, readonly=True) as db:
        result = db.execute("SELECT payload FROM research_runs ORDER BY created_at DESC,id DESC LIMIT 1").fetchone()
        result = json.loads(result[0]) if result else None
    return {"available": True, "mode": "historical_reconstruction", "paper_mode": True, "prediction_deployed": False,
            "dataset_scope": "legacy_single_issuer_pilot", "superseded_by": "/api/research/workbench",
            "database_statistics": store.statistics(path), "evaluation": result}


@router.get("/events")
def events(limit: int = Query(default=100, ge=1, le=250)):
    rows = snapshots(required_path())
    rows = sorted(rows, key=lambda r: (r["event"]["public_at"], r["id"]))
    return {"mode": "historical_reconstruction", "paper_mode": True, "total": len(rows), "events": rows[:limit]}


def get_event(event_id):
    rows = snapshots(required_path())
    for row in rows:
        if row["id"] == event_id:
            return rows, row
    raise HTTPException(404, "Historical event not found")


@router.get("/events/{event_id}")
def event(event_id: str):
    _, row = get_event(event_id)
    return row


@router.get("/events/{event_id}/similar")
def comparables(event_id: str, provisional: bool = False, limit: int = Query(default=5, ge=1, le=25)):
    rows, row = get_event(event_id)
    return {"mode": "provisional_descriptive_only" if provisional else "verified_comparables", "probability": None,
            "cross_company_coverage": len({r["event"]["company"] for r in rows}), "matches": similar(rows, row, limit=limit, verified_only=not provisional)}


@router.get("/artifacts/{sha256}")
def artifact(sha256: str):
    if not re.fullmatch(r"[0-9a-f]{64}", sha256):
        raise HTTPException(404, "Artifact not found")
    with store.connect(required_path(), readonly=True) as db:
        row = db.execute("SELECT content,content_type FROM research_artifacts WHERE sha256=?", (sha256,)).fetchone()
    if not row:
        raise HTTPException(404, "Artifact not found")
    # Archived publisher HTML is evidence, never an executable app page.
    content_type = "text/plain" if row["content_type"] == "text/html" else row["content_type"]
    return Response(content=bytes(row["content"]), media_type=content_type,
                    headers={"X-Content-Type-Options": "nosniff", "Content-Disposition": f'attachment; filename="{sha256}"'})
