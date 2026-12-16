"""Resumable, bounded official-document intake across financial catalyst categories."""
import argparse
from collections import defaultdict,deque
import json
from pathlib import Path
import time
from datetime import date

from server import catalyst_learning as c, research_store as store, screening, business_intelligence as bi
from server.public_research import PublicResearch

ROOT=Path(__file__).resolve().parents[1]
DB=ROOT/'runtime/historical/catalysts.sqlite3'


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--index',type=Path);parser.add_argument('--from-date');parser.add_argument('--to-date');parser.add_argument('--max-documents',type=int,default=12)
    args=parser.parse_args()
    if not 0<=args.max_documents<=40:raise ValueError('Use a bounded 0..40 document batch')
    if bool(args.index)==bool(args.from_date or args.to_date):raise ValueError('Supply an explicit retained index OR both date bounds')
    c.initialize(DB)
    if args.index:
        raw=args.index.read_bytes();index_origin='explicit_retained_index_reuse'
    else:
        first=date.fromisoformat(args.from_date);last=date.fromisoformat(args.to_date)
        if not 0<=(last-first).days<=31:raise ValueError('Use a bounded 1..32 calendar-day index window')
        index_client=PublicResearch(DB,max_requests=1)
        url=f'https://www.nseindia.in/api/corporate-announcements?index=equities&from_date={first:%d-%m-%Y}&to_date={last:%d-%m-%Y}'
        raw,_=index_client.fetch(url);index_origin='fresh_official_HTTP_index'
        folder=ROOT/'runtime/historical/catalyst-indexes';folder.mkdir(parents=True,exist_ok=True)
        (folder/f'{first}_{last}_{store.fingerprint(raw)[:16]}.json').write_bytes(raw)
    rows=json.loads(raw)
    if not isinstance(rows,list):raise ValueError('Official index response is not a row list')
    indexhash=store.fingerprint(raw);added=0
    with store.connect(DB) as db:
        for r in rows:
            url=r.get('attchmntFile') or ''
            if not url.startswith('https://') or not url.lower().endswith('.pdf'):continue
            pub,basis=screening.publication(r.get('an_dt'),'nse',store.stamp())
            clean={k:v for k,v in r.items() if k not in ('voiceSummary','voiceUrl')}
            cat=c.category(r.get('desc','')+' '+r.get('attchmntText',''))
            item={'publisher_record':clean,'public_at':pub,'publication_basis':basis,'index_source_sha256':indexhash,
                'collection_status':'index_candidate_not_verified_economic_event','industry':None,'economic_event_identity':None}
            added+=db.execute('INSERT OR IGNORE INTO catalyst_index VALUES(?,?,?,?,?,?,?)',
                (store.fingerprint(url),url,r.get('symbol'),pub,cat,'index_only' if pub else 'quarantined_publication',store.encode(item))).rowcount
    # Round-robin category selection, one document per issuer in each bounded batch.
    groups=defaultdict(deque)
    with store.connect(DB,readonly=True) as db:
        for r in db.execute("SELECT * FROM catalyst_index WHERE state='index_only' ORDER BY public_at,id"):
            if r['category'] not in ('administrative','ownership_transaction','unclassified'):groups[r['category']].append(dict(r))
    selected=[];issuers=set()
    while groups and len(selected)<args.max_documents:
        for cat in sorted(list(groups)):
            q=groups[cat]
            while q and q[0]['company'] in issuers:q.popleft()
            if not q:del groups[cat];continue
            r=q.popleft();selected.append(r);issuers.add(r['company'])
            if len(selected)>=args.max_documents:break
    acq=PublicResearch(DB,max_requests=max(1,args.max_documents));receipts=[]
    for r in selected:
        started=store.stamp();p=json.loads(r['payload'])
        try:
            body,ctype=acq.fetch(r['url']);sid='catalyst-document-'+store.fingerprint(body)[:24]
            store.source(DB,sid,'official_catalyst_document',r['url'],body,{'company':r['company'],'public_at':r['public_at'],'index_id':r['id']},ctype)
            pack=bi.source_pack(bi.read_source(DB,sid),r['public_at'],max_chars=16000,max_pages=8)
            state='collected_text' if pack['pages'] else 'collected_needs_ocr'
            p.update(document_source_id=sid,source_sha256=store.fingerprint(body),acquired_at=store.stamp(),financial_facts_verified=False)
        except Exception as exc:state='acquisition_failed';p['acquisition_error']={'type':type(exc).__name__,'message':str(exc)[:300]}
        with store.connect(DB) as db:db.execute('UPDATE catalyst_index SET state=?,payload=? WHERE id=?',(state,store.encode(p),r['id']))
        receipts.append({'id':r['id'],'company':r['company'],'category':r['category'],'state':state,'started_at':started,'completed_at':store.stamp()})
        print(r['company'],r['category'],state,flush=True)
    batch={'id':store.fingerprint([store.stamp(),indexhash]),'created_at':store.stamp(),'input_index_rows':len(rows),'new_index_candidates':added,
        'index_origin':index_origin,'index_source_sha256':indexhash,
        'documents_requested':len(selected),'model_requests':0,'receipts':receipts,'statistics':c.statistics(DB),
        'limitation':'Index candidates and acquired PDFs are not unique verified corporate events, complete feature records or training labels.'}
    with store.connect(DB) as db:db.execute('INSERT INTO catalyst_batches VALUES(?,?,?)',(batch['id'],batch['created_at'],store.encode(batch)))
    out=ROOT/'research/results/real-market-2026-12-12/backfill';out.mkdir(exist_ok=True,parents=True)
    (out/(batch['id']+'.json')).write_text(json.dumps(batch,indent=2),encoding='utf8')
    print(json.dumps(batch['statistics']),flush=True)


if __name__=='__main__':main()
