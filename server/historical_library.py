"""Read-only bridge from retained source documents and experimental outcomes."""
import json
from urllib.parse import urlsplit

from . import business_intelligence as bi, research_store as store
from .public_research import utc

ARCHIVE=bi.ROOT/'runtime/historical/catalysts.sqlite3'
PROSPECTIVE=bi.ROOT/'research/results/live-learning/general-catalysts.sqlite3'
OFFICIAL={'nsearchives.nseindia.com','nsearchives.nseindia.in','www.nseindia.com','www.bseindia.com','www.pib.gov.in','www.rbi.org.in'}


def candidates(path, cutoff, *, archives=None, text=''):
    from .catalyst_learning import category
    focus=category(text)
    results=order_archive(path,cutoff) if focus=='order_disclosure' else []
    for catalog in archives if archives is not None else (ARCHIVE,PROSPECTIVE):
        if not catalog.is_file():continue
        with store.connect(catalog,readonly=True) as db:
            records=[json.loads(r[0]) for r in db.execute('SELECT payload FROM catalyst_records WHERE public_at<? AND category<>\'administrative\' ORDER BY public_at DESC LIMIT 150',(cutoff,))]
            acquired=[]
            if catalog==ARCHIVE and focus!='unclassified':
                acquired=[dict(r) for r in db.execute("SELECT id,url,company,public_at,payload FROM catalyst_index WHERE state='collected_text' AND category=? AND public_at<? ORDER BY public_at DESC LIMIT 16",(focus,cutoff))]
            labels={}
            for record in records:
                labels[record['id']]=[json.loads(r[0]) for r in db.execute('SELECT payload FROM catalyst_outcomes WHERE record_id=?',(record['id'],))]
        for item in acquired:
            details=json.loads(item['payload'])
            records.append({'event_id':store.fingerprint(item['url']),'source_url':item['url'],
                'public_at':item['public_at'],'id':None,'company_id':item['company'],'source_sha256':details.get('source_sha256'),
                'features':{}})
        for record in records:
            url=record.get('source_url') or ''; sha=record.get('source_sha256'); issuer=record.get('company_id')
            if urlsplit(url).hostname not in OFFICIAL or not sha or not issuer:continue
            source=source_for(catalog,path,record)
            if not source:continue
            actual, sid=source
            pack=bi.source_pack(actual,record['public_at'],max_pages=1,max_chars=4300)
            text=' '.join(page['text'] for page in pack['pages'])
            if not text.strip():continue
            outcomes=[]
            for outcome in labels.get(record['id'],[]):
                # Older historical exports identify the stock and benchmark by
                # their keys. Other labels need an explicit issuer/time mapping.
                hashes=outcome.get('price_source_sha256') or {}; end=outcome.get('outcome_available_after')
                if issuer not in hashes or 'NIFTY50' not in hashes or not end or len(end)<=10 or utc(end)>=utc(cutoff):continue
                match=outcome['horizon'].split('_')[0]
                if not match.isdigit() or not outcome['horizon'].endswith(('session','sessions')):continue
                outcomes.append({**outcome,'status':'adjusted' if outcome.get('corporate_action_adjustments_verified') else 'provisional_unadjusted',
                    'company_id':issuer,'comparable_event_id':record['event_id'],'holding_sessions':int(match),'benchmark':'Nifty 50',
                    'outcome_available_at':end})
            results.append({'id':record['event_id'],'public_at':record['public_at'],'source_id':sid,'source_sha256':sha,'url':url,
                'companies':[issuer],'text':text,'economic_mechanism':record.get('economic_mechanism'),
                'financial_features':record.get('features') or {},'outcomes':outcomes,
                'memory_kind':'retained_official_document'})
    return results


def order_archive(path, cutoff):
    """Reuse frozen source-backed EPC evidence without writing to the study."""
    with store.connect(path,readonly=True) as db:
        latest=db.execute('SELECT id FROM research_builds ORDER BY built_at DESC LIMIT 1').fetchone()
        if not latest:return []
        rows=db.execute('SELECT payload FROM research_snapshots WHERE build_id=?',(latest[0],)).fetchall()
    results=[]
    for row in rows:
        snapshot=json.loads(row[0]); event=snapshot.get('event') or {}
        if (snapshot.get('eligibility') not in ('provisional','research_verified','operational_verified') or
            not event.get('public_at') or utc(event['public_at'])>=utc(cutoff) or not event.get('source_id') or not event.get('company')):
            continue
        try:source=bi.read_source(path,event['source_id'])
        except (ValueError,OSError):continue
        if event.get('source_sha256')!=source['sha256']:continue
        summary=event.get('economic_development') or ''
        if not summary:continue
        kind='Contract award / order received' if event.get('kind')=='win' else 'Contract cancellation'
        results.append({'id':event['id'],'public_at':event['public_at'],'source_id':event['source_id'],
                        'source_sha256':source['sha256'],'url':event['source_url'],'companies':[event['company']],
                        'development':{'title':kind+' · '+event.get('title',''),'economic_development':summary},
                        'financial_features':{'order_revenue_ratio_pct':(snapshot.get('features') or {}).get('materiality_pct')},
                        'memory_kind':'frozen_epc_research_archive'})
    return results


def source_for(catalog,path,record):
    for database in dict.fromkeys((catalog,path)):
        with store.connect(database,readonly=True) as db:
            result=db.execute('SELECT id FROM research_sources WHERE sha256=? AND url=? LIMIT 1',(record['source_sha256'],record['source_url'])).fetchone()
        if not result:continue
        try:return bi.read_source(database,result[0]),result[0]
        except (ValueError,OSError):continue
    return None


def backfill_one(company, category, cutoff):
    """Fetch one eligible original from the retained official index, resumably."""
    from .public_research import PublicResearch
    if not ARCHIVE.is_file():return 'archive_missing'
    with store.connect(ARCHIVE) as db:
        db.execute('BEGIN IMMEDIATE')
        row=db.execute("""SELECT id,url,company,payload FROM catalyst_index
            WHERE state='index_only' AND public_at<? AND category NOT IN ('administrative','unclassified')
            AND (company=? OR category=?) ORDER BY (company=? AND category=?) DESC,
                (company=?) DESC,public_at DESC LIMIT 1""",(cutoff,company,category,company,category,company)).fetchone()
        if not row:return 'no_matching_index_leads'
    item=json.loads(row['payload']); url=row['url']; pub=item.get('public_at')
    if urlsplit(url).hostname not in OFFICIAL:return 'unsupported_archive_host'
    try:
        raw,ctype=PublicResearch(ARCHIVE,max_requests=1).fetch(url)
        sha=store.fingerprint(raw);sid='catalyst-document-'+store.fingerprint([url,sha])[:24]
        store.source(ARCHIVE,sid,'official_catalyst_document',url,raw,{'company':row['company'],'public_at':pub,'index_id':row['id']},ctype)
        pack=bi.source_pack(bi.read_source(ARCHIVE,sid),pub,max_pages=2,max_chars=6000)
        state='collected_text' if pack['pages'] else 'collected_needs_ocr'
        item.update(document_source_id=sid,source_sha256=sha,acquired_at=store.stamp())
    except Exception as exc:
        state='acquisition_failed';item.update(acquisition_error=type(exc).__name__,attempted_at=store.stamp())
    with store.connect(ARCHIVE) as db:
        db.execute("UPDATE catalyst_index SET state=?,payload=? WHERE id=? AND state='index_only'",(state,store.encode(item),row['id']))
    return state
