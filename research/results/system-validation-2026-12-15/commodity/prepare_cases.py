"""Prepare exact source evidence before freezing commodity references."""
import hashlib,json,sqlite3,time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from bs4 import BeautifulSoup
import pymupdf

ROOT=Path(__file__).resolve().parent
PRODUCTION=Path('runtime/commodity.sqlite3')

def stamp():return datetime.now(timezone.utc).isoformat()
def sha(raw):return hashlib.sha256(raw).hexdigest()
def body(raw,ctype):
    if raw.startswith(b'%PDF'):
        with pymupdf.open(stream=raw,filetype='pdf') as pdf:return '\n'.join(p.get_text() for p in pdf)
    soup=BeautifulSoup(raw,'html.parser')
    main=soup.find('main') or soup.find('article') or soup
    for n in main.select('script,style,nav,footer'):n.decompose()
    return main.get_text('\n',strip=True)

URLS={
 'NG01':('freeport','https://freeportlng.com/files/docs/FINAL-Press-Release-June-8-incident-update.pdf','2022-06-14',None),
 'NG02':('freeport','https://freeportlng.com/files/docs/FINAL-Train-1-Restart-Approval-Press-Release.pdf','2023-03-08',None),
 'NG03':('freeport','https://freeportlng.com/files/docs/052125-Final-Freeport-LNG-Tank-3-Service-Restoration-Press-Release.pdf','2025-05-21',None),
 'NG07':('cheniere','https://lngir.cheniere.com/news-events/press-releases/detail/354/cheniere-announces-positive-final-investment-decision-on','2026-11-30','2026-11-30T13:30:00+00:00'),
 'CL02':('ofac','https://ofac.treasury.gov/recent-actions/20261208','2026-12-08',None),
 'CL03':('ofac','https://ofac.treasury.gov/recent-actions/20261214','2026-12-14',None),
 'CL04':('opec','https://www.opec.org/pr-detail/623-29-november-2026.html','2026-11-29',None),
 'AU01':('fed','https://www.federalreserve.gov/newsevents/pressreleases/monetary20261209a.htm','2026-12-09','2026-12-09T19:00:00+00:00'),
 'AU02':('bls','https://www.bls.gov/news.release/archives/cpi_12102026.htm','2026-12-10','2026-12-10T13:30:00+00:00'),
 'AG01':('fed','https://www.federalreserve.gov/newsevents/pressreleases/monetary20261028a.htm','2026-10-28','2026-10-28T18:00:00+00:00'),
 'AG02':('silverinstitute','https://silverinstitute.org/silver-market-set-for-sixth-consecutive-annual-deficit-in-2026/','2026-11-12',None),
}
def acquire(entry):
    ident,(publisher,url,date,published)=entry
    with sqlite3.connect('file:'+str(PRODUCTION)+'?mode=ro',uri=True) as db:
        archived=db.execute('SELECT a.content,a.content_type,r.collected_at FROM research_receipts r JOIN research_artifacts a USING(sha256) WHERE url=? ORDER BY collected_at DESC LIMIT 1',(url,)).fetchone()
    result=dict(id=ident,publisher=publisher,url=url,public_date=date,published_at=published,
                prior_engine_receipt=bool(archived),reference_acquired_at=stamp())
    try:
        if archived:raw,ctype,at=archived;result.update(acquisition='explicit_retained_original',original_acquired_at=at)
        else:
            start=time.monotonic()
            with urlopen(Request(url,headers={'User-Agent':'SignalDesk personal noncommercial validation'}),timeout=12) as res:
                raw=res.read(2_000_001);ctype=res.headers.get_content_type()
                if len(raw)>2_000_000:raise ValueError('Bounded source exceeds 2MB')
            result.update(acquisition='fresh_public_original',source_acquisition_seconds=round(time.monotonic()-start,3))
        digest=sha(raw);(ROOT/'sources'/digest).write_bytes(raw)
        text=body(raw,ctype);(ROOT/'sources'/(ident+'.txt')).write_text(text,encoding='utf-8')
        result.update(sha256=digest,content_type=ctype,text_path='sources/'+ident+'.txt')
    except Exception as exc:result.update(acquisition='blocked',error_type=type(exc).__name__,http_status=getattr(exc,'code',None))
    return result

def main():
    with ThreadPoolExecutor(max_workers=4) as pool:cases=list(pool.map(acquire,URLS.items()))
    with sqlite3.connect('file:'+str(PRODUCTION)+'?mode=ro',uri=True) as db:
        row=db.execute('SELECT id,payload FROM commodity_storage_reports ORDER BY week_ending DESC LIMIT 1').fetchone()
        report=json.loads(row[1]);raw=db.execute('SELECT content FROM research_artifacts WHERE sha256=?',(row[0],)).fetchone()[0]
        (ROOT/'sources'/row[0]).write_bytes(raw)
        cases.append(dict(id='NG04',publisher='eia',url=report['source_url'],public_date=report['released_at'][:10],published_at=report['released_at'],
            prior_engine_receipt=True,acquisition='explicit_retained_original',sha256=row[0],report=report))
        for ident,model in [('NG05','gfs_global'),('NG06','ecmwf_ifs025')]:
            runs=[json.loads(row[0]) for row in db.execute('SELECT payload FROM commodity_forecast_runs WHERE model=? ORDER BY issued_at DESC LIMIT 2',(model+'@census_divisions_2020_v1',))]
            for run in runs:
                raw=db.execute('SELECT content FROM research_artifacts WHERE sha256=?',(run['source_sha256'],)).fetchone()[0]
                assert sha(raw)==run['source_sha256']
                (ROOT/'sources'/run['source_sha256']).write_bytes(raw)
            cases.append(dict(id=ident,publisher='weather',url=runs[0]['source_url'],public_date=runs[0]['issued_at'][:10],published_at=runs[0]['issued_at'],
                prior_engine_receipt=True,acquisition='explicit_retained_original',runs=runs,sha256s=[r['source_sha256'] for r in runs]))
        oil=json.loads(db.execute("SELECT payload FROM commodity_context_versions WHERE series='crude_oil' ORDER BY acquired_at DESC LIMIT 1").fetchone()[0])
        digest=oil['source_sha256'];raw=db.execute('SELECT content FROM research_artifacts WHERE sha256=?',(digest,)).fetchone()[0]
        assert sha(raw)==digest;(ROOT/'sources'/digest).write_bytes(raw)
        cases.append(dict(id='CL01',publisher='eia_petroleum',url=oil['source_url'],public_date=oil['release_date'],published_at=oil['scheduled_at'],
            prior_engine_receipt=True,acquisition='explicit_retained_original',sha256=digest,oil=oil))
    (ROOT/'inputs.json').write_text(json.dumps({'prepared_at':stamp(),'cases':sorted(cases,key=lambda c:c['id'])},indent=2),encoding='utf-8')
    print(json.dumps([(x['id'],x['acquisition'],x.get('http_status')) for x in cases]))

if __name__=='__main__':main()
