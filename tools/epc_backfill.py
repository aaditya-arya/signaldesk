"""Official issuer documents -> retained source versions and explicit candidate ledger.

No authenticated exchange scraping, proxy rotation, certificate bypass or synthetic records.
"""
import argparse
import json
import re
import time
from pathlib import Path
from urllib.parse import urljoin, urlsplit, quote, urlunsplit, unquote
from urllib.request import Request, urlopen
from urllib.robotparser import RobotFileParser

import truststore
from bs4 import BeautifulSoup

from server import research_store as store
from tools.historical_backfill import archive_records

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT/'runtime/historical/epc.sqlite3'
MANIFEST = ROOT/'runtime/historical/epc-sources.json'
UA = 'SignalDesk/1.0 (financial-research-client; non-commercial)'
_GLOBAL_ROBOTS_CACHE = {}  # host -> (expires_monotonic, RobotFileParser)
ALLOWED = {'www.kecrpg.com','www.kalpataruprojects.com','kalpataruprojects.com',
           'kalpataru-projects.s3.ap-south-1.amazonaws.com','www.skipperlimited.com',
           'www.techno.co.in','techno.co.in','www.bajelprojects.com','bajelprojects.com',
           'transrail.in','www.ncclimited.com','ncclimited.com','powermechprojects.com','www.hginfra.com',
           'www.pncinfratech.com','www.ircon.org','ircon.org','www.larsentoubro.com',
           'nsearchives.nseindia.com','nsearchives.nseindia.in','www.nseindia.com','www.nseindia.in',
           'www.pib.gov.in','pib.gov.in','api.eia.gov','api.open-meteo.com','ensemble-api.open-meteo.com',
           'www.cpc.ncep.noaa.gov','home.treasury.gov'}
PRIORITY = re.compile(r'\borders?\b|contract|award|cancel|amendment|termination', re.I)
EXCLUDE = re.compile(r'NCLT|court order|postal ballot|trading window|purchase order policy',re.I)
FINANCIAL = re.compile(r'financial.*(?:result|performance)|earnings|investor.*presentation|press.*result|quarter.*result',re.I)
PAGES = {
 'KPIL':['https://www.kalpataruprojects.com/news-media'],
 'SKIPPER':['https://www.skipperlimited.com/investor-relations/investor-presentation/investor-presentation/15/68','https://www.skipperlimited.com/investor-relations/other-disclosures/updates/9/44'],
 'TECHNOE':['https://www.techno.co.in/investor/investor_presentation','https://www.techno.co.in/investor/financials/financial_result'],
 'BAJEL':['https://www.bajelprojects.com/investor-relations.html'],
 'TRANSRAILL':['https://transrail.in/investors/investor-corner/press-releases/'],
 'IRCON':['https://www.ircon.org/investor-relations/notices-and-other-announcements/other-announcements'],
 'HGINFRA':['https://www.hginfra.com/announcements'],
 'POWERMECH':['https://powermechprojects.com/investor-relations/'],
}


def safe_url(url):
    parts = urlsplit(url)
    if parts.scheme != 'https' or parts.hostname not in ALLOWED or parts.username or parts.password or parts.port:
        raise ValueError('Not an allowed official HTTPS source')
    return urlunsplit((parts.scheme,parts.netloc,quote(unquote(parts.path),safe='/&=,._-+()'),parts.query,''))


class Acquisition:
    def __init__(self, db):
        self.db, self.robots = db, {}
        self.fresh, self.reused = 0, 0
        truststore.inject_into_ssl()

    def fetch(self, url, *, reuse=True, persist_artifact=True):
        url = safe_url(url)
        if reuse:
            with store.connect(self.db,readonly=True) as db:
                row=db.execute('SELECT a.content,a.content_type FROM research_receipts r JOIN research_artifacts a USING(sha256) WHERE url=? ORDER BY collected_at DESC LIMIT 1',(url,)).fetchone()
            if row:
                self.reused+=1
                return bytes(row[0]),row[1],True
        host = urlsplit(url).netloc
        now_m = time.monotonic()
        cached_robot = _GLOBAL_ROBOTS_CACHE.get(host)
        if host not in self.robots:
            if cached_robot and cached_robot[0] > now_m:
                self.robots[host] = cached_robot[1]
            else:
                robot_url='https://'+host+'/robots.txt'
                rp=RobotFileParser(robot_url)
                try:
                    with urlopen(Request(robot_url,headers={'User-Agent':UA,'Accept':'text/plain,*/*;q=0.8'}),timeout=12) as response:
                        body=response.read(200_000)
                    rp.parse(body.decode(errors='replace').splitlines())
                except Exception:
                    # A missing robots file is distinct from an explicit denial. Sources remain personal research only.
                    rp.parse([])
                self.robots[host]=rp
                _GLOBAL_ROBOTS_CACHE[host] = (now_m + 6 * 3600, rp)
        if not self.robots[host].can_fetch(UA,url):
            raise ValueError('robots.txt disallows this research crawler path')
        time.sleep(.65)
        req_headers = {
            'User-Agent': UA,
            'Accept': 'application/json, text/csv, application/xml, text/xml, text/html, application/pdf;q=0.9, */*;q=0.8',
        }
        with urlopen(Request(url,headers=req_headers),timeout=30) as response:
            safe_url(response.url)
            ctype=response.headers.get_content_type()
            chunks=[];size=0;started=time.monotonic()
            while chunk:=response.read(65536):
                chunks.append(chunk);size+=len(chunk)
                if size>20_000_000:raise ValueError('Source exceeds 20MB bound')
                if time.monotonic()-started>60:raise TimeoutError('Explicit 60-second source transfer bound reached')
            content=b''.join(chunks)
        if len(content)>20_000_000:
            raise ValueError('Document exceeds 20MB bound')
        if persist_artifact:
            store.artifact(self.db,url,content,ctype)
        self.fresh+=1
        return content,ctype,False


def links(content, url):
    soup=BeautifulSoup(content,'html.parser')
    if '/news-media' in url:
        for block in soup.select('.news-and-media-text-btn-div'):
            anchor=block.find('a',href=True)
            if anchor:
                parent=block.parent
                yield {'url':urljoin(url,anchor['href']), 'title':block.find('p').get_text(' ',strip=True),
                       'index_date_assertion': parent.select_one('.news-and-media-date-div').get_text(' ',strip=True),
                       'context':parent.get_text(' ',strip=True)}
        return
    seen=set()
    for anchor in soup.find_all('a',href=True):
        href=urljoin(url,anchor['href'])
        if not re.search(r'\.(?:pdf|docx)(?:[?#]|$)',href,re.I) or href in seen:
            continue
        seen.add(href)
        parent=anchor.find_parent('tr') or anchor.find_parent('li') or anchor.parent
        context=parent.get_text(' ',strip=True)
        if len(context)>2000:
            context=anchor.parent.get_text(' ',strip=True)
        title=anchor.get_text(' ',strip=True)
        if title.lower() in ('view','download','click here','', 'pdf'):
            title=context if len(context)>10 else unquote(urlsplit(href).path.split('/')[-1])
        yield {'url':href, 'title':title[:1500],'context':context[:2000],'index_date_assertion':context[:250]}


def acquire(max_documents=350, resume=False, companies=None):
    store.initialize(DB)
    universe=json.loads((ROOT/'research/universe.json').read_text())
    acq=Acquisition(DB)
    manifest={'version':'epc-v1','started_at':store.stamp(),'universe':universe,'candidates':[], 'documents':[], 'archives':[], 'errors':[], 'selection':'All priority order/contract/cancellation/amendment candidates and financial releases found on configured official public pages; not a complete exchange census', 'bounded_document_limit':max_documents}
    if resume and MANIFEST.exists():
        manifest=json.loads(MANIFEST.read_text(encoding='utf-8'))
        manifest['explicit_resume_at']=store.stamp()
        manifest['resolved_internal_errors']=[e for e in manifest['errors'] if e['reason']=="'outside_title_window'"]
        manifest['errors']=[e for e in manifest['errors'] if e['reason']!="'outside_title_window'"]
        # Retry transient DNS failures on an explicit resume, preserving prior failures in the ledger.
        transient=[e for e in manifest['errors'] if 'getaddrinfo failed' in e['reason']]
        manifest.setdefault('previous_transient_failures',[]).extend(transient)
        manifest['errors']=[e for e in manifest['errors'] if e not in transient]
    def save():
        manifest.update(fresh_responses=acq.fresh,explicit_document_reuses=acq.reused)
        MANIFEST.write_text(json.dumps(manifest,indent=2,ensure_ascii=False),encoding='utf-8')
    count=len(manifest['documents'])
    for company in universe['companies']:
        if companies and company['id'] not in companies:continue
        print('archive',company['id'],flush=True)
        for url in PAGES.get(company['id'],[company['archive']]):
            try:
                content,ctype,reused=acq.fetch(url,reuse=False)
                source_id='archive-'+company['id']+'-'+store.fingerprint(content)[:16]
                sha=store.source(DB,source_id,'epc_archive',safe_url(url),content,{'company':company['id'],'fresh':not reused},ctype)
                manifest['archives'].append({'company':company['id'],'url':url,'source_id':source_id,'sha256':sha})
                if company['id']=='KEC':
                    candidates=[{'url':urljoin(url,r['link']),'title':r['title'],'index_date_assertion':r['publishDate'],'context':r['title'],'archive_record':r} for r in archive_records(content) if universe['start']<=r['publishDate']<=universe['end']]
                else:
                    candidates=list(links(content,url))
                for candidate in candidates:
                    candidate.update(company=company['id'],symbol=company['symbol'],segment=company['segment'],archive_source_id=source_id)
                    description=candidate['title']+' '+unquote(candidate['url'])
                    candidate['priority']=bool((PRIORITY.search(description) or re.search(r'press.?release',description,re.I)) and not EXCLUDE.search(description))
                    candidate['financial']=bool(FINANCIAL.search(description))
                    # CMS migration dates are not historical publication dates. Old fiscal years
                    # in titles and meeting notices do not justify downloading 2015-2020 records.
                    title_years=[int(y) for y in re.findall(r'\b(?:19|20)\d{2}\b',candidate['title'])]
                    candidate['outside_title_window']=bool(title_years and max(title_years)<int(universe['start'][:4]))
                    candidate['id']=store.fingerprint([company['id'],candidate['url'],candidate['title']])
                    if not any(c['id']==candidate['id'] for c in manifest['candidates']):manifest['candidates'].append(candidate)
                # Prioritize filings before financial tables and other company documents.
                candidates=sorted([c for c in candidates if not c['outside_title_window'] and (c['priority'] or (c['financial'] and not re.search('board meeting|newspaper|newspaper|notice|intimation of|publication of',c['title'],re.I)))],key=lambda c:not c['priority'])
                for candidate in candidates:
                    if sum(d['company']==company['id'] for d in manifest['documents'])>=80:
                        manifest['errors'].append({'company':company['id'],'reason':'explicit_80_document_per_issuer_bound; remaining candidates retained for next batch'});break
                    if candidate['financial'] and not candidate['priority'] and sum(d['company']==company['id'] and d['financial'] and not d['priority'] for d in manifest['documents'])>=6:
                        continue  # Explicit six-document financial-context batch; all index candidates retained.
                    if count>=max_documents:
                        manifest['errors'].append({'company':company['id'],'reason':'explicit_document_limit_reached'});break
                    if any(d['url']==candidate['url'] for d in manifest['documents']):continue
                    if resume and any(e.get('url')==candidate['url'] for e in manifest['errors']):continue
                    try:
                        body,kind,reused=acq.fetch(candidate['url'])
                        doc_type='application/pdf' if body.startswith(b'%PDF') else 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' if body.startswith(b'PK') and candidate['url'].lower().endswith('.docx') else None
                        if not doc_type:
                            raise ValueError('Unexpected document format; no facts inferred')
                        doc_id='epc-document-'+company['id']+'-'+store.fingerprint([candidate['url'],store.fingerprint(body)])[:20]
                        digest=store.source(DB,doc_id,'epc_document',safe_url(candidate['url']),body,{'company':company['id'],'candidate_id':candidate['id']},doc_type)
                        manifest['documents'].append({'source_id':doc_id,'sha256':digest,**candidate,'cache_reused_explicitly':reused})
                        count+=1
                        if count%10==0:print('documents',count,flush=True)
                    except Exception as error:
                        manifest['errors'].append({'company':company['id'],'url':candidate['url'],'reason':str(error)[:250]})
                    save()
            except Exception as error:
                manifest['errors'].append({'company':company['id'],'url':url,'reason':str(error)[:250]})
            save()
    manifest['completed_at']=store.stamp()
    save()
    print(json.dumps({'documents':len(manifest['documents']),'raw_index_candidates':len(manifest['candidates']),'priority_candidates':sum(c['priority'] for c in manifest['candidates']),'errors':len(manifest['errors'])}),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--max-documents',type=int,default=350)
    parser.add_argument('--resume',action='store_true')
    parser.add_argument('--companies',nargs='+')
    args=parser.parse_args()
    acquire(args.max_documents,args.resume,args.companies)
