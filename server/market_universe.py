"""Dated market-cap coverage, kept distinct from current cap and financial knowledge."""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import io
import json
import re
import time
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET
from zipfile import ZipFile
from . import product, research_store as store

INDEX='https://www.amfiindia.com/otherdata/categorisation-of-stocks'
NS={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}

def parse_amfi(raw):
    with ZipFile(io.BytesIO(raw)) as archive:
        if sum(x.file_size for x in archive.infolist())>60000000:raise ValueError('Workbook exceeds inspection bound')
        strings=[''.join(item.itertext()) for item in ET.fromstring(archive.read('xl/sharedStrings.xml')).findall('s:si',NS)]
        root=ET.fromstring(archive.read('xl/worksheets/sheet1.xml'))
        rows=[]
        for row in root.findall('s:sheetData/s:row',NS):
            cells={}
            for cell in row.findall('s:c',NS):
                node=cell.find('s:v',NS);value=node.text if node is not None else ''
                if cell.get('t')=='s' and value:value=strings[int(value)]
                cells[re.sub(r'\d','',cell.get('r'))]=value
            rows.append(cells)
    title=rows[0].get('A','')
    match=re.search(r'six months ended\s+(\d{1,2}\s+[A-Za-z]+\s+\d{4})',title,re.I)
    if not match:raise ValueError('Workbook does not identify a six-month averaging period')
    period=datetime.strptime(match[1],'%d %B %Y').date().isoformat()
    if not re.search(r'Average of All Exchanges.*Rs.*Cr',rows[1].get('J',''),re.I):raise ValueError('Market-cap measure or currency unit changed')
    records={}
    for cells in rows[2:]:
        isin=cells.get('C','')
        if not re.fullmatch(r'INE[A-Z0-9]{9}',isin):continue
        try:cap=Decimal(cells.get('J') or 'NaN')
        except InvalidOperation:raise ValueError('Invalid market-cap number')
        if not cap.is_finite() or cap<0:raise ValueError('Invalid market cap')
        row={'isin':isin,'name':cells['B'],'nse_symbol':cells.get('F'),'bse_symbol':cells.get('D'),
             'average_market_cap_cr':float(cap),'period_end':period,'measure':'six_month_average_full_market_cap',
             'category':cells.get('K'),'at_least_1000_cr_in_dated_average':cap>=1000,
             'current_market_cap_cr':None,'current_market_cap_verified':False}
        if isin in records and records[isin]!=row:raise ValueError('Conflicting ISIN rows')
        records[isin]=row
    if len(records)<1000:raise ValueError('Unexpectedly incomplete full-market workbook')
    return period,list(records.values())

def import_amfi(raw,url,*,path=product.DB):
    if urlsplit(url).hostname not in ('www.amfiindia.com','portal.amfiindia.com'):raise ValueError('Only official AMFI evidence accepted')
    period,rows=parse_amfi(raw)
    if period>datetime.now(timezone.utc).date().isoformat():raise ValueError('Future market-cap period')
    product.initialize(path);sha=product.retain('amfi_market_cap',url,raw,path=path);at=store.stamp()
    with store.connect(path) as db:
        db.execute('CREATE TABLE IF NOT EXISTS market_cap_observations(isin TEXT,period_end TEXT,source_sha256 TEXT,payload TEXT,PRIMARY KEY(isin,period_end,source_sha256))')
        identities={r['isin']:True for r in db.execute("SELECT DISTINCT isin FROM securities WHERE status='current'")}
        for row in rows:
            row.update(source_url=url,source_sha256=sha,acquired_at=at,identity_matched=row['isin'] in identities)
            db.execute('INSERT OR IGNORE INTO market_cap_observations VALUES(?,?,?,?)',(row['isin'],period,sha,store.encode(row)))
    eligible=[r for r in rows if r['at_least_1000_cr_in_dated_average']]
    missing=[r for r in eligible if not r['identity_matched']]
    result={'status':'dated_baseline_acquired','acquired_at':at,'period_end':period,'source_url':url,'source_sha256':sha,
        'total_companies_in_source':len(rows),'at_least_1000_cr_in_dated_average':len(eligible),
        'exact_current_directory_isin_matches':len(eligible)-len(missing),'unresolved_isin_matches':len(missing),
        'unmatched_companies':missing,'current_market_cap_coverage':'not_established',
        'unknown_cap_blocks_news':False,'news_scope':'All supported listed identities; not restricted to historical research issuers',
        'limitation':'Six-month average through period_end is not the current market cap. ISIN changes, delistings and newer listings need current evidence. Unresolved cap never suppresses otherwise material news.',
        'next_check_epoch':time.time()+7*86400}
    product.state('market_cap_universe',result,path=path)
    return result

def refresh_if_due():
    previous=product.state('market_cap_universe')
    if previous.get('next_check_epoch',0)>time.time():return previous
    allowed_hosts = ('www.amfiindia.com','portal.amfiindia.com','www.amfiindia.in')
    def fetch(url):
        if urlsplit(url).hostname not in allowed_hosts:raise ValueError('Unexpected market-cap source host')
        with urlopen(Request(url,headers={'User-Agent':'SignalDesk/1.0 (financial-research-client)','Accept':'text/html,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,*/*;q=0.8'}),timeout=25) as response:
            if urlsplit(response.url).hostname not in allowed_hosts:raise ValueError('Unexpected source redirect')
            return response.read(10000000)
    try:
        raw=fetch(INDEX);product.retain('amfi_market_cap_index',INDEX,raw)
        decoded=raw.decode('utf-8',errors='replace').replace('\\/', '/')
        links=set(re.findall(r'https?://[^\s<>"\\\'`]+\.xlsx',decoded))
        # Also construct official AMFI semi-annual portal URLs (Jun/Dec) if the Next.js page hides static links
        now_d=datetime.now(timezone.utc).date()
        for yr in (now_d.year, now_d.year - 1):
            for mon_day, mon_name in (('31Dec', 'December'), ('30Jun', 'June')):
                links.add(f'https://www.amfiindia.com/spages/AverageMarketCapitalization{mon_day}{yr}.xlsx')
                links.add(f'https://portal.amfiindia.com/spages/AverageMarketCapitalization{mon_day}{yr}.xlsx')
        dated=[]
        for url in links:
            match=re.search(r'(\d{2})(Jun|Dec)(20\d{2})',url,re.I)
            if match:
                period=datetime.strptime(''.join(match.groups()),'%d%b%Y').date()
                if period<=now_d:dated.append((period,url))
        dated.sort(key=lambda x: x[0], reverse=True)
        last_exc=None
        for _period, url in dated[:6]:
            try:
                wb=fetch(url)
                if wb.startswith(b'PK'):
                    return import_amfi(wb,url)
            except Exception as exc:
                last_exc=exc
                continue
        raise last_exc or ValueError('No dated official market-cap workbook discovered')
    except Exception as exc:
        value={**previous,'last_refresh_error':type(exc).__name__,'last_refresh_detail':str(exc)[:180],'last_attempt':store.stamp(),'next_check_epoch':time.time()+3600}
        product.state('market_cap_universe',value);return value
