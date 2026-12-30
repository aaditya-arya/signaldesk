"""Bounded official-source acquisition and financial freshness checks; no daemon.

This is scoped index/feed discovery, not a general web search engine. Unknown
companies, missing publication dates and blocked sources remain explicit gaps.
"""
import json
import re
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit
from zoneinfo import ZoneInfo
from xml.etree import ElementTree as ET

from . import research_store as store

SOURCES={
    'nse':{'url':'https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml','kind':'feed'},
    'rbi':{'url':'https://www.rbi.org.in/pressreleases_rss.xml','kind':'feed'},
    'pib':{'url':'https://www.pib.gov.in/AllRelease.aspx?reg=3&lang=1','kind':'html_or_feed'},
    'bse':{'url':'https://www.bseindia.com/data/xml/announcements.xml','kind':'feed'},
    'nse_sast':{'url':'https://www.nseindia.com/api/corporate-sast-reg29?index=equities','kind':'feed'},
    'nse_largedeals':{'url':'https://www.nseindia.com/api/snapshot-capital-market-largedeal','kind':'feed'},
    'bs_earnings':{'url':'https://www.business-standard.com/rss/companies/quarterly-results-10103.rss','kind':'feed','authority':'publisher_report'},
    'bs_companies':{'url':'https://www.business-standard.com/rss/companies-101.rss','kind':'feed','authority':'publisher_report'},
    'bs_markets':{'url':'https://www.business-standard.com/rss/markets/stock-market-news-10618.rss','kind':'feed','authority':'publisher_report'},
    'et_markets':{'url':'https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms','kind':'feed','authority':'publisher_report'},
    'livemint_markets':{'url':'https://www.livemint.com/rss/markets','kind':'feed','authority':'publisher_report'},
    'moneycontrol_reports':{'url':'https://www.moneycontrol.com/rss/marketreports.xml','kind':'feed','authority':'publisher_report'},
}
COMPANY_SOURCES={
    'KEC':{'indexes':['https://www.kecrpg.com/stock-exchange-intimations','https://www.kecrpg.com/financials']},
    'IRCON':{'indexes':['https://www.ircon.org/investor-relations/notices-and-other-announcements/other-announcements']},
    'icici_bank':{'cik':'0001103838','indexes':[
        'https://www.icici.bank.in/about-us/quarterly-financial-results',
        'https://www.icici.bank.in/about-us/annual']},
}
HOSTS={'data.sec.gov','www.sec.gov','www.icici.bank.in','www.icicibank.com','ir.eia.gov','www.eia.gov','api.eia.gov',
       'single-runs-api.open-meteo.com','api.open-meteo.com','ensemble-api.open-meteo.com',
       'www.cpc.ncep.noaa.gov','fred.stlouisfed.org','publicreporting.cftc.gov',
       'www.federalreserve.gov','www.bls.gov','www.opec.org','www.getarcresearch.com',
       'www.nhc.noaa.gov','ofac.treasury.gov','home.treasury.gov','freeportlng.com','lngir.cheniere.com',
       'www.kecrpg.com','www.ircon.org','ircon.org',
       'nsearchives.nseindia.com','nsearchives.nseindia.in','www.nseindia.in','www.nseindia.com',
       'www.rbi.org.in','www.pib.gov.in','pib.gov.in','www.federalregister.gov','www.govinfo.gov',
       'www.bseindia.com','api.bseindia.com','www.business-standard.com','economictimes.indiatimes.com',
       'www.livemint.com','www.moneycontrol.com','www.ecb.europa.eu','img.etimg.com'}


def utc(value):
    result=datetime.fromisoformat(value.replace('Z','+00:00'))
    if result.tzinfo is None:raise ValueError('Publication/event time requires a timezone')
    return result.astimezone(timezone.utc)


def financial_refresh_requests(analysis, *, maximum_age_days=180):
    cutoff=utc(analysis['event_source']['public_at'])
    requests={}
    for claim in analysis['retrieval']['claims']:
        if claim['relationship']!='reports_financial':continue
        known=utc(claim['known_from']) if claim.get('known_from') else None
        text=claim['evidence']['quote']
        period=None
        match=re.search(r'\b([A-Z][a-z]+\s+\d{1,2},\s+20\d{2})\b',text)
        if match:
            try:period=datetime.strptime(match[1],'%B %d, %Y').date()
            except ValueError:pass
        age=(cutoff.date()-period).days if period else (cutoff-known).days if known else None
        if age is not None and 0<=age<=maximum_age_days:continue
        company=claim['company_id']
        request=requests.setdefault(company,{'company_id':company,'event_cutoff':cutoff.isoformat(),
            'reason':'financial_evidence_stale_or_period_unknown','maximum_age_days':maximum_age_days,
            'claims':[],'required_checks':['Publication strictly before event cutoff','Financial period and business scope',
                'Exact source quotations','Newer document does not automatically establish an updated metric'],
            'status':'refresh_required','usable_as_current_financial_input':False})
        request['claims'].append({'claim_id':claim['id'],'known_from':claim.get('known_from'),
            'reported_period_end':period.isoformat() if period else None,'age_days':age,
            'scope':claim['scope'],'source_url':claim['source_url']})
    critique=analysis.get('financial_review') or {}
    critique_text=store.encode(critique).lower()
    if re.search(r'outdated|stale|more recent|fresh(?:er|ness)|updated (?:financial|loan|disclosure)',critique_text):
        for h in analysis['reasoning']['hypotheses']:
            requests.setdefault(h['company_id'],{'company_id':h['company_id'],'event_cutoff':cutoff.isoformat(),
                'reason':'financial_critique_requested_newer_evidence','claims':[],
                'status':'refresh_required','usable_as_current_financial_input':False})
    return list(requests.values())


def initialize(path):
    store.initialize(path)
    from .business_intelligence import initialize as init_bi
    init_bi(path)
    with store.connect(path) as db:
        db.executescript('''
          CREATE TABLE IF NOT EXISTS research_evidence_refresh(
            id TEXT PRIMARY KEY,company TEXT,cutoff TEXT,state TEXT,payload TEXT);
          CREATE TABLE IF NOT EXISTS research_paper_previews(
            id TEXT PRIMARY KEY,created_at TEXT,payload TEXT);
          CREATE TABLE IF NOT EXISTS research_outcome_observations(
            id TEXT PRIMARY KEY,preview_id TEXT,state TEXT,payload TEXT);
        ''')


def schedule(path, analysis):
    initialize(path)
    requests=financial_refresh_requests(analysis)
    with store.connect(path) as db:
        for request in requests:
            key=store.fingerprint([request['company_id'],request['event_cutoff'],request['reason']])
            request['id']=key
            db.execute('INSERT OR IGNORE INTO research_evidence_refresh VALUES(?,?,?,?,?)',
                       (key,request['company_id'],request['event_cutoff'],'pending',store.encode(request)))
    return requests


def sec_candidates(payload, cutoff):
    """Official filing time is distinct from the reporting period. Never use future 20-Fs."""
    recent=payload.get('filings',{}).get('recent',{})
    rows=[]
    for i,form in enumerate(recent.get('form',[])):
        if form not in ('6-K','20-F','20-F/A'):continue
        filed=recent['filingDate'][i]
        conservative=datetime.strptime(filed,'%Y-%m-%d').replace(hour=23,minute=59,second=59,tzinfo=ZoneInfo('America/New_York'))
        accepted=recent.get('acceptanceDateTime',[])
        known=utc(accepted[i]) if len(accepted)>i and accepted[i] else conservative
        if known>=utc(cutoff):continue
        accession=recent['accessionNumber'][i]
        document=recent['primaryDocument'][i]
        if not re.fullmatch(r'\d{10}-\d{2}-\d{6}',accession) or not re.fullmatch(r'[A-Za-z0-9_.-]+',document):continue
        rows.append({'url':f"https://www.sec.gov/Archives/edgar/data/{int(payload['cik'])}/{accession.replace('-','')}/{document}",
            'form':form,'public_at':known.isoformat(),'filed':filed,
            'reporting_date':recent.get('reportDate',['']*len(recent['form']))[i],
            'publication_basis':'official_sec_submission_index_acceptance_or_conservative_filing_day',
            'period_is_not_publication':True})
    return sorted(rows,key=lambda r:r['public_at'],reverse=True)


def feed_items(content, url, limit=20):
    from .extraction import plain
    text = content.decode('utf-8-sig', errors='replace') if isinstance(content, (bytes, bytearray)) else str(content)
    stripped = text.lstrip()
    if stripped.startswith('{'):
        data = json.loads(stripped)
        # Official NSE Bulk / Block deals feed
        if 'BULK_DEALS_DATA' in data or 'BLOCK_DEALS_DATA' in data:
            result = []
            as_on = (data.get('as_on_date') or '').strip()
            for deal_kind, key in (('Block Deal', 'BLOCK_DEALS_DATA'), ('Bulk Deal', 'BULK_DEALS_DATA')):
                for row in (data.get(key) or [])[:limit]:
                    sym = (row.get('symbol') or '').strip()
                    name = (row.get('name') or sym).strip()
                    client = (row.get('clientName') or '').strip()
                    side = (row.get('buySell') or '').strip().upper()
                    qty_s = str(row.get('qty') or '').replace(',', '').strip()
                    watp_s = str(row.get('watp') or '').replace(',', '').strip()
                    try:
                        qty = int(float(qty_s)) if qty_s else 0
                        watp = float(watp_s) if watp_s else 0.0
                    except ValueError:
                        qty, watp = 0, 0.0
                    val_cr = round((qty * watp) / 1e7, 2) if (qty and watp) else 0.0
                    if val_cr < 10.0:
                        continue
                    dt_s = (row.get('date') or as_on).strip()
                    desc = f"NSE {deal_kind}: {client} {side} {qty:,} shares of {name} at INR {watp:,.2f} (~INR {val_cr:,.2f} Cr) on {dt_s}"
                    item_id = store.fingerprint([deal_kind, sym, client, side, qty, dt_s])
                    result.append({
                        'title': name, 'ticker': sym, 'description': desc,
                        'url': f"{url}#deal={item_id[:16]}",
                        'publication_assertion': dt_s,
                        'status': 'index_lead_not_verified_event',
                        'identity': item_id,
                        'largedeal_meta': {'deal_kind': deal_kind, 'symbol': sym, 'client': client, 'side': side, 'qty': qty, 'watp': watp, 'value_cr': val_cr, 'date': dt_s},
                    })
                    if len(result) >= limit:
                        return result
            return result
        # Official NSE SAST Regulation 29 feed
        if 'acqNameList' in data and isinstance(data.get('data'), list):
            result = []
            for row in (data.get('data') or [])[:limit]:
                sym = (row.get('symbol') or '').strip()
                company = (row.get('company') or sym).strip()
                acq_name = (row.get('acquirerName') or '').strip()
                sale_type = (row.get('acqSaleType') or '').strip()
                mode = (row.get('acquisitionMode') or '').strip()
                reg = (row.get('regType') or 'Reg 29').strip()
                qty = row.get('noOfShareAcq') or row.get('noOfShareSale') or ''
                pct = row.get('totAcqShare') or row.get('totSaleShare') or ''
                aft = row.get('totAftShare') or ''
                att = (row.get('attachement') or row.get('attachment') or '').strip()
                pub = (row.get('timestamp') or row.get('sysTime') or '').strip()
                link = att if att.startswith('https://') else f"{url}#sast={row.get('application_no') or store.fingerprint([sym, acq_name, pub])[:16]}"
                desc = f"Disclosure under {reg} of SEBI (SAST) Regulations: {acq_name} ({sale_type}, {mode}) {qty} shares ({pct}%, post-holding {aft}%)."
                result.append({
                    'title': company, 'ticker': sym, 'description': desc, 'url': link,
                    'publication_assertion': pub, 'status': 'index_lead_not_verified_event',
                    'identity': store.fingerprint([link, company]),
                    'sast_meta': row,
                })
            return result
        rows = data.get('Table') or data.get('data') or []
        result = []
        for row in rows[:limit]:
            att = (row.get('ATTACHMENTNAME') or '').strip()
            link = f'https://www.bseindia.com/xml-data/corpfiling/AttachLive/{att}' if att else (row.get('NSURL') or url)
            title = (row.get('SLONGNAME') or row.get('COMPANYNAME') or row.get('NEWSSUB') or '').strip()
            desc = plain(row.get('HEADLINE') or row.get('NEWSSUB') or '')[:4000]
            pub = (row.get('NEWS_DT') or row.get('DT_TM') or '').strip()
            scrip = str(row.get('SCRIP_CD') or '').strip()
            item = {'title': title, 'description': desc, 'url': urljoin(url, link),
                    'publication_assertion': pub, 'status': 'index_lead_not_verified_event',
                    'identity': store.fingerprint([urljoin(url, link), title])}
            if scrip: item['ticker'] = scrip
            result.append(item)
        return result
    if '<html' in stripped[:500].lower() or 'publishdatesmall' in stripped[:20000]:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(text, 'html.parser')
        result = []
        for li in soup.find_all('li'):
            a = li.find('a', href=True)
            if not a or 'PRID=' not in a['href']: continue
            href = urljoin(url, a['href'])
            if urlsplit(href).hostname in ('www.pib.gov.in','pib.gov.in'):
                # Legacy detail links can return a listing instead of the release.
                # Use the publisher's primary English release endpoint and retain PRID.
                prid=re.search(r'PRID=(\d+)',href,re.I)
                if prid:href='https://www.pib.gov.in/PressReleasePage.aspx?PRID='+prid[1]+'&lang=2'
            title = ' '.join(a.get_text(' ', strip=True).split())
            span = li.find('span', class_='publishdatesmall')
            pub = ' '.join(span.get_text(' ', strip=True).split()) if span else ''
            if not title: continue
            result.append({'title': title, 'description': title[:4000], 'url': href,
                           'publication_assertion': pub, 'status': 'index_lead_not_verified_event',
                           'identity': store.fingerprint([href, title])})
        # The publisher groups the index by ministry. Truncating the DOM first
        # selected ceremonial releases and excluded later economic ministries.
        # Publication assertions are preserved; PRID is only a lead-order tie-break.
        def release_order(item):
            match=re.search(r'(\d{1,2})\s+([A-Za-z]{3,9})\s+(20\d{2})',item['publication_assertion'])
            day=datetime.min
            if match:
                for form in ('%d %b %Y','%d %B %Y'):
                    try:day=datetime.strptime(' '.join(match.groups()),form);break
                    except ValueError:pass
            prid=re.search(r'PRID=(\d+)',item['url'],re.I)
            return day,int(prid[1]) if prid else 0
        return sorted(result,key=release_order,reverse=True)[:limit]
    try:
        root=ET.fromstring(content)
    except ET.ParseError:
        # NSE RSS occasionally truncates mid-stream; recover all complete <item>...</item> nodes
        # instead of failing the whole poll and triggering a multi-minute backoff.
        chunks = re.findall(r'<item\b[^>]*>.*?</item>', text, flags=re.S | re.I)
        if not chunks:
            raise
        recovered = '<rss><channel>' + ''.join(chunks[:max(limit, 50)]) + '</channel></rss>'
        root = ET.fromstring(recovered.encode('utf-8', errors='replace'))
    items=root.findall('.//item')
    if not items:items=root.findall('.//{http://www.w3.org/2005/Atom}entry')
    result=[];seen=set()
    for node in items:
        def field(name):
            child=node.find(name)
            if child is None:child=node.find('{http://www.w3.org/2005/Atom}'+name)
            return (child.text or '').strip() if child is not None else ''
        link=field('link')
        if not link:
            child=node.find('{http://www.w3.org/2005/Atom}link')
            if child is not None:link=child.get('href','')
        link=urljoin(url,link)
        if not link or link in seen:continue
        seen.add(link)
        item={'title':field('title'),'description':plain(field('description') or field('summary'))[:4000],'url':link,
                       'publication_assertion':field('pubDate') or field('published'),
                       'updated_assertion':field('updated'),
                       'status':'index_lead_not_verified_event','identity':store.fingerprint([link,field('title')])}
        if field('scripcode'):item['ticker']=field('scripcode')
        result.append(item)
        if len(result)>=limit:break
    return result


def parse_nse_xbrl_facts(xml_bytes, *, company_id, source_id, source_url, source_sha256, public_at, basis_hint='consolidated'):
    """Deterministically extract INR crore revenue/profit/debt/equity from official NSE XBRL."""
    if b'<!DOCTYPE' in xml_bytes.upper() or b'<!ENTITY' in xml_bytes.upper():
        raise ValueError('Unsafe XML declaration')
    root = ET.fromstring(xml_bytes)
    contexts = {}
    for elem in root.iter():
        if elem.tag.split('}')[-1] == 'context' and elem.get('id'):
            cid = elem.get('id')
            start = end = instant = None
            for child in elem.iter():
                tag = child.tag.split('}')[-1]
                val = (child.text or '').strip()
                if tag == 'startDate' and val: start = val[:10]
                elif tag == 'endDate' and val: end = val[:10]
                elif tag == 'instant' and val: instant = val[:10]
            days = None
            if start and end:
                try: days = (datetime.fromisoformat(end).date() - datetime.fromisoformat(start).date()).days + 1
                except ValueError: pass
            contexts[cid] = {'start': start, 'end': end or instant, 'instant': instant, 'days': days}
    tag_map = {
        'RevenueFromOperations': 'revenue_cr',
        'ProfitLossForPeriod': 'pat_cr',
        'ProfitBeforeTax': 'pbt_cr',
        'Borrowings': 'borrowings_cr',
        'Equity': 'equity_cr',
    }
    candidates = []
    for elem in root.iter():
        tag = elem.tag.split('}')[-1]
        if tag not in tag_map or not elem.get('contextRef'): continue
        raw_text = (elem.text or '').strip().replace(',', '')
        if not re.fullmatch(r'-?\d+(?:\.\d+)?', raw_text): continue
        ctx = contexts.get(elem.get('contextRef'), {})
        if not ctx.get('end'): continue
        val_cr = round(float(raw_text) / 1e7, 4)
        candidates.append({'metric_base': tag_map[tag], 'tag': tag, 'raw_value': raw_text, 'value_cr': val_cr,
                           'start': ctx.get('start'), 'end': ctx['end'], 'days': ctx.get('days'),
                           'context_ref': elem.get('contextRef')})
    facts = []
    # Deduplicate by (metric_base, start, end) keeping the first authoritative context occurrence.
    seen = set()
    for c in candidates:
        key = (c['metric_base'], c['start'], c['end'])
        if key in seen: continue
        seen.add(key)
        metric = ('annual_revenue_cr' if c['metric_base'] == 'revenue_cr' and c['days'] and c['days'] >= 330
                  else 'quarterly_revenue_cr' if c['metric_base'] == 'revenue_cr' and c['days'] and 60 <= c['days'] <= 120
                  else c['metric_base'])
        if metric == 'revenue_cr': continue
        row = {
            'company': company_id, 'metric': metric, 'value': c['value_cr'], 'unit': 'INR_crore',
            'basis': basis_hint, 'period_start': c['start'], 'period_end': c['end'], 'period_days': c['days'],
            'public_at': public_at, 'source_id': source_id, 'source_url': source_url, 'source_sha256': source_sha256,
            'raw_value_str': c['raw_value'],
            'evidence': f"{c['tag']} [{c['context_ref']}]: {c['raw_value']} ({c['start'] or c['end']}..{c['end']})",
            'extraction_method': 'official_nse_xbrl_deterministic', 'evidence_tier': 'B', 'independently_verified': False,
        }
        row['id'] = store.fingerprint(row)
        facts.append(row)
    return facts


def _ixbrl_table_rows(tbl):
    rows = []
    for tr in tbl.find_all('tr'):
        if tr.find('table'):
            continue
        cells = [' '.join(c.get_text(' ', strip=True).split()) for c in tr.find_all(['td', 'th'])]
        cells = [c for c in cells if c != '']
        if cells:
            rows.append(cells)
    return rows


def _parse_ixbrl_num(raw):
    s = (raw or '').strip().replace(',', '')
    if not s or s == '-':
        return None
    neg = False
    if s.startswith('(') and s.endswith(')'):
        neg = True
        s = s[1:-1].strip()
    if not re.fullmatch(r'-?\d+(?:\.\d+)?', s):
        return None
    val = float(s)
    return -val if neg else val


def parse_nse_integrated_ixbrl(html_bytes, *, company_id, source_id, source_url, source_sha256, public_at, basis_hint='consolidated'):
    """Deterministically parse SEBI Integrated Filing Ind-AS HTML into INR-crore facts and segment claims."""
    from bs4 import BeautifulSoup
    html_text = html_bytes.decode('utf-8', errors='replace') if isinstance(html_bytes, (bytes, bytearray)) else str(html_bytes)
    soup = BeautifulSoup(html_text, 'html.parser')
    tables = [_ixbrl_table_rows(t) for t in soup.find_all('table')]
    if not tables:
        return [], []
    unit_mult = None
    report_nature = None
    single_segment_desc = None
    segment_reporting = None
    for rows in tables[:2]:
        for r in rows:
            if len(r) < 2:
                continue
            k = r[0].casefold()
            v = r[-1].strip()
            if 'level of rounding' in k:
                ul = v.casefold()
                if 'lakh' in ul or 'lac' in ul: unit_mult = 0.01
                elif 'crore' in ul: unit_mult = 1.0
                elif 'million' in ul: unit_mult = 0.1
                elif 'thousand' in ul: unit_mult = 0.0001
                elif 'rupee' in ul: unit_mult = 1e-7
            elif 'nature of report standalone or consolidated' in k:
                report_nature = v.casefold()
            elif k == 'segment reporting':
                segment_reporting = v.casefold()
            elif 'description of single segment' in k and len(v) >= 3:
                single_segment_desc = v
    if unit_mult is None or (report_nature and report_nature != basis_hint.casefold()):
        return [], []
    facts = []
    seen_facts = set()
    segment_claims = []
    seen_segments = set()

    def _col_headers(rows):
        starts = ends = natures = None
        for r in rows[:10]:
            label = ' '.join(r[:2]).casefold() if len(r) >= 2 else ''
            if 'date of start of reporting period' in label:
                starts = [x for x in r if re.fullmatch(r'\d{2}-\d{2}-\d{4}', x)]
            elif 'date of end of reporting period' in label:
                ends = [x for x in r if re.fullmatch(r'\d{2}-\d{2}-\d{4}', x)]
            elif 'nature of report standalone or consolidated' in label:
                natures = [x for x in r if x.casefold() in ('consolidated', 'standalone')]
        if not ends:
            return []
        cols = []
        for idx, end_s in enumerate(ends):
            start_s = starts[idx] if starts and idx < len(starts) else None
            nat = natures[idx].casefold() if natures and idx < len(natures) else (report_nature or basis_hint)
            try:
                end_iso = datetime.strptime(end_s, '%d-%m-%Y').date().isoformat()
                start_iso = datetime.strptime(start_s, '%d-%m-%Y').date().isoformat() if start_s else None
                days = (datetime.fromisoformat(end_iso).date() - datetime.fromisoformat(start_iso).date()).days + 1 if start_iso else None
            except ValueError:
                continue
            cols.append({'start': start_iso, 'end': end_iso, 'days': days, 'basis': nat})
        return cols

    for rows in tables[1:]:
        cols = _col_headers(rows)
        if not cols or all(c['basis'] != basis_hint.casefold() for c in cols):
            continue
        ncols = len(cols)
        in_segment_rev = False
        borrow_curr = {}
        borrow_noncurr = {}
        for r in rows:
            if len(r) == 1 or (len(r) == 2 and r[0].isdigit()):
                hdr = r[-1].casefold()
                if 'segment revenue' in hdr:
                    in_segment_rev = True
                elif 'segment result' in hdr or 'segment asset' in hdr or 'segment liabil' in hdr:
                    in_segment_rev = False
                continue
            # Segment revenue rows
            if in_segment_rev and len(r) >= ncols + 1:
                seg_name = r[-ncols - 1].strip()
                sl = seg_name.casefold()
                if sl.startswith('total segment revenue') or 'revenue from operations' in sl:
                    in_segment_rev = False
                elif not re.search(r'\bless\b|inter[\s-]*segment|unallocat|^total\b|^others?$', sl):
                    clean_seg = re.sub(r'^\([a-z0-9]+\)\s*', '', seg_name).strip()
                    val = _parse_ixbrl_num(r[-ncols])
                    if len(clean_seg) >= 3 and _parse_ixbrl_num(clean_seg) is None and clean_seg.casefold() not in {'not applicable','none','na','nil','others','other'} and clean_seg.casefold() not in seen_segments and (val is None or val > 0):
                        seen_segments.add(clean_seg.casefold())
                        q_txt = ' '.join(r)[:220]
                        c_row = {
                            'subject': company_id, 'relationship': 'operates_in', 'object': clean_seg,
                            'scope': 'consolidated segment revenue disclosure',
                            'quantity_as_reported': f"INR {round(val * unit_mult, 2):,.2f} crore" if val is not None else None,
                            'evidence': {'source_id': source_id, 'page': 1, 'quote': q_txt},
                            'company_id': company_id, 'call_id': 'deterministic-ixbrl-segment',
                            'source_sha256': source_sha256, 'source_url': source_url, 'known_from': public_at,
                            'effective_from': None, 'effective_to': None, 'evidence_tier': 'B',
                            'status': 'official_nse_ixbrl_segment_claim', 'independently_verified': False,
                        }
                        c_row['id'] = store.fingerprint(c_row)
                        segment_claims.append(c_row)
                continue
            if len(r) < ncols + 1:
                continue
            label = r[-ncols - 1].strip()
            ll = label.casefold()
            vals = r[-ncols:]
            metric_base = None
            if ll == 'revenue from operations':
                metric_base = 'revenue_cr'
            elif ll in ('total profit before tax', 'profit before tax'):
                metric_base = 'pbt_cr'
            elif 'net profit loss for the period from continuing operations' in ll or ll in ('total profit for period', 'profit for the period'):
                metric_base = 'pat_cr'
            elif ll == 'total equity':
                metric_base = 'equity_cr'
            elif ll in ('borrowings, non-current', 'non-current borrowings'):
                for ci, col in enumerate(cols):
                    v = _parse_ixbrl_num(vals[ci])
                    if v is not None and col['basis'] == basis_hint.casefold():
                        borrow_noncurr[col['end']] = round(v * unit_mult, 4)
            elif ll in ('borrowings, current', 'current borrowings'):
                for ci, col in enumerate(cols):
                    v = _parse_ixbrl_num(vals[ci])
                    if v is not None and col['basis'] == basis_hint.casefold():
                        borrow_curr[col['end']] = round(v * unit_mult, 4)
            if not metric_base:
                continue
            for ci, col in enumerate(cols):
                if col['basis'] != basis_hint.casefold():
                    continue
                v = _parse_ixbrl_num(vals[ci])
                if v is None:
                    continue
                val_cr = round(v * unit_mult, 4)
                metric = ('annual_revenue_cr' if metric_base == 'revenue_cr' and col['days'] and 330 <= col['days'] <= 380
                          else 'quarterly_revenue_cr' if metric_base == 'revenue_cr' and col['days'] and 60 <= col['days'] <= 120
                          else metric_base)
                if metric == 'revenue_cr':
                    continue
                fkey = (metric, col['start'], col['end'])
                if fkey in seen_facts:
                    continue
                seen_facts.add(fkey)
                row = {
                    'company': company_id, 'metric': metric, 'value': val_cr, 'unit': 'INR_crore',
                    'basis': basis_hint, 'period_start': col['start'], 'period_end': col['end'], 'period_days': col['days'],
                    'public_at': public_at, 'source_id': source_id, 'source_url': source_url, 'source_sha256': source_sha256,
                    'raw_value_str': vals[ci], 'evidence': f"{label} ({col['start'] or col['end']}..{col['end']}): INR {val_cr:,.2f} crore",
                    'extraction_method': 'official_nse_ixbrl_deterministic', 'evidence_tier': 'B', 'independently_verified': False,
                }
                row['id'] = store.fingerprint(row)
                facts.append(row)
        for end_iso in sorted(set(borrow_noncurr) | set(borrow_curr)):
            total_b = round(borrow_noncurr.get(end_iso, 0.0) + borrow_curr.get(end_iso, 0.0), 4)
            fkey = ('borrowings_cr', None, end_iso)
            if fkey not in seen_facts:
                seen_facts.add(fkey)
                row = {
                    'company': company_id, 'metric': 'borrowings_cr', 'value': total_b, 'unit': 'INR_crore',
                    'basis': basis_hint, 'period_start': None, 'period_end': end_iso, 'period_days': None,
                    'public_at': public_at, 'source_id': source_id, 'source_url': source_url, 'source_sha256': source_sha256,
                    'evidence': f"Borrowings total as on {end_iso}: INR {total_b:,.2f} crore",
                    'extraction_method': 'official_nse_ixbrl_deterministic', 'evidence_tier': 'B', 'independently_verified': False,
                }
                row['id'] = store.fingerprint(row)
                facts.append(row)
    if single_segment_desc and single_segment_desc.casefold() not in {'not applicable','none','na','nil'} and not segment_claims and 'single segment' in (segment_reporting or ''):
        c_row = {
            'subject': company_id, 'relationship': 'operates_in', 'object': single_segment_desc,
            'scope': 'consolidated single segment declaration', 'quantity_as_reported': None,
            'evidence': {'source_id': source_id, 'page': 1, 'quote': f'Description of single segment {single_segment_desc}'},
            'company_id': company_id, 'call_id': 'deterministic-ixbrl-segment',
            'source_sha256': source_sha256, 'source_url': source_url, 'known_from': public_at,
            'effective_from': None, 'effective_to': None, 'evidence_tier': 'B',
            'status': 'official_nse_ixbrl_segment_claim', 'independently_verified': False,
        }
        c_row['id'] = store.fingerprint(c_row)
        segment_claims.append(c_row)
    return facts, segment_claims


def _synthesize_ttm_revenue(path, ticker, facts):
    if any(f['metric'] == 'annual_revenue_cr' for f in facts):
        return None
    q_revs = [f for f in facts if f['metric'] == 'quarterly_revenue_cr' and f.get('period_end')]
    by_end = {}
    for q in sorted(q_revs, key=lambda x: x['public_at'], reverse=True):
        by_end.setdefault(q['period_end'], q)
    ordered_q = sorted(by_end.values(), key=lambda x: x['period_end'], reverse=True)[:4]
    if len(ordered_q) != 4:
        return None
    try:
        span_days = (datetime.fromisoformat(ordered_q[0]['period_end']).date() - datetime.fromisoformat(ordered_q[-1]['period_start']).date()).days + 1
    except (TypeError, ValueError):
        return None
    if not (350 <= span_days <= 380):
        return None
    ttm_val = round(sum(q['value'] for q in ordered_q), 2)
    latest_pub = max(q['public_at'] for q in ordered_q)
    ttm_row = {
        'company': ticker, 'metric': 'annual_revenue_cr', 'value': ttm_val, 'unit': 'INR_crore',
        'basis': 'consolidated', 'period_start': ordered_q[-1]['period_start'], 'period_end': ordered_q[0]['period_end'],
        'public_at': latest_pub, 'source_id': ordered_q[0]['source_id'], 'source_url': ordered_q[0]['source_url'],
        'source_sha256': ordered_q[0]['source_sha256'], 'component_source_ids': sorted({q['source_id'] for q in ordered_q}),
        'evidence': f"Sum of 4 contiguous consolidated NSE XBRL quarters ({ordered_q[-1]['period_start']}..{ordered_q[0]['period_end']}): INR {ttm_val:,.2f} crore",
        'extraction_method': ordered_q[0]['extraction_method'], 'evidence_tier': 'B', 'independently_verified': False,
    }
    ttm_row['id'] = store.fingerprint(ttm_row)
    with store.connect(path) as db:
        db.execute('INSERT OR IGNORE INTO research_facts VALUES(?,?,?,?,?)',
            (ttm_row['id'], ticker, 'annual_revenue_cr', ttm_row['public_at'], store.encode(ttm_row)))
    facts.append(ttm_row)
    return ttm_row


def acquire_nse_financials(path, ticker, *, cutoff=None, max_requests=4, client=None):
    """Acquire official NSE financial results (2026 Integrated iXBRL first, legacy XBRL fallback) and cache facts."""
    initialize(path)
    cutoff_dt = utc(cutoff) if cutoff else datetime.now(timezone.utc)
    # Check cached consolidated annual_revenue_cr within freshness window first.
    with store.connect(path, readonly=True) as db:
        cached = [json.loads(r[0]) for r in db.execute(
            "SELECT payload FROM research_facts WHERE company=? AND metric='annual_revenue_cr'", (ticker,))]
    usable_cached = []
    for f in cached:
        try:
            pub_dt = utc(f['public_at'])
            per_end = datetime.fromisoformat(f['period_end']).date()
            if f.get('basis') == 'consolidated' and pub_dt <= cutoff_dt and (cutoff_dt - pub_dt).days <= 450 and (cutoff_dt.date() - per_end).days <= 630:
                usable_cached.append(f)
        except (TypeError, ValueError):
            pass
    if usable_cached:
        return {'company_id': ticker, 'status': 'cached_financial_facts_reused', 'facts': usable_cached, 'segment_claims': [], 'requests': 0}

    acq = client or PublicResearch(path, max_requests=max_requests)
    all_facts = []; acquired_docs = []; all_segments = []

    def _parse_stamp(stamp, qe=None):
        for fmt in ('%d-%b-%Y %H:%M:%S', '%d-%b-%Y %H:%M'):
            try: return datetime.strptime((stamp or '').strip(), fmt).replace(tzinfo=ZoneInfo('Asia/Kolkata')).astimezone(timezone.utc)
            except (TypeError, ValueError): pass
        if qe:
            m = re.search(r'(\d{8})\d{6}', qe)
            if m:
                try: return datetime.strptime(m[1], '%d%m%Y').replace(hour=23, minute=59, second=59, tzinfo=ZoneInfo('Asia/Kolkata')).astimezone(timezone.utc)
                except ValueError: pass
        return None

    # Route 1: SEBI Integrated Filing Ind-AS iXBRL (covers 2025-2026+ current filings)
    try:
        raw_int, _ = acq.fetch(f'https://www.nseindia.in/api/integrated-filing-results?index=equities&symbol={ticker}')
        int_rows = (json.loads(raw_int) or {}).get('data') or []
        int_eligible = []
        for r in int_rows:
            url_ix = (r.get('ixbrl') or '').strip()
            if r.get('consolidated') != 'Consolidated' or 'INDAS' not in url_ix.upper():
                continue
            pub = _parse_stamp(r.get('broadcast_Date'), url_ix)
            if pub and pub <= cutoff_dt and (cutoff_dt - pub).days <= 450:
                is_fy = '31-MAR' in str(r.get('qe_Date') or '').upper()
                int_eligible.append((is_fy, pub, url_ix, r))
        # Prioritize latest audited 31-MAR annual filing + latest quarters within budget
        int_eligible.sort(key=lambda x: (x[1], x[0]), reverse=True)
        chosen = []
        fy_pick = next((x for x in int_eligible if x[0]), None)
        if fy_pick:
            chosen.append(fy_pick)
        for x in int_eligible:
            if x not in chosen:
                chosen.append(x)
            if len(chosen) >= 4:
                break
        budget = max(0, acq.max_requests - acq.requests)
        for is_fy, pub, url_ix, r in chosen[:budget]:
            try:
                hbytes, hctype = acq.fetch(url_ix)
                hsha = store.fingerprint(hbytes)
                hsid = 'nse-ixbrl-' + hsha[:24]
                store.source(path, hsid, 'official_nse_ixbrl', url_ix, hbytes,
                    {'company': ticker, 'public_at': pub.isoformat(), 'period_end': r.get('qe_Date'), 'basis': 'consolidated'}, hctype or 'text/html')
                facts, segs = parse_nse_integrated_ixbrl(hbytes, company_id=ticker, source_id=hsid, source_url=url_ix,
                    source_sha256=hsha, public_at=pub.isoformat(), basis_hint='consolidated')
                with store.connect(path) as db:
                    for fact in facts:
                        db.execute('INSERT OR IGNORE INTO research_facts VALUES(?,?,?,?,?)',
                            (fact['id'], ticker, fact['metric'], fact['public_at'], store.encode(fact)))
                    for claim in segs:
                        db.execute('INSERT OR IGNORE INTO research_generated_claims VALUES(?,?,?,?,?)',
                            (claim['id'], ticker, hsid, claim['known_from'], store.encode(claim)))
                all_facts.extend(facts); all_segments.extend(segs)
                acquired_docs.append({'source_id': hsid, 'url': url_ix, 'public_at': pub.isoformat(), 'sha256': hsha, 'facts': len(facts), 'segments': len(segs)})
                if is_fy and any(f['metric'] == 'annual_revenue_cr' for f in facts):
                    break  # Audited full-year revenue + segment profile acquired in 1 fetch.
            except Exception:
                continue
        _synthesize_ttm_revenue(path, ticker, all_facts)
    except Exception:
        pass

    # Route 2: Legacy corporates-financial-results XBRL (preserves 2024-early 2025 cutoff periods)
    if not any(f['metric'] == 'annual_revenue_cr' for f in all_facts) and acq.requests < acq.max_requests:
        try:
            url = f'https://www.nseindia.in/api/corporates-financial-results?index=equities&symbol={ticker}&period=Quarterly'
            raw, _ = acq.fetch(url)
            rows = json.loads(raw)
            if isinstance(rows, list):
                eligible_rows = []
                for r in rows:
                    if r.get('consolidated') != 'Consolidated' or not r.get('xbrl'): continue
                    pub = _parse_stamp(r.get('exchdisstime') or r.get('broadCastDate') or r.get('filingDate'))
                    if pub and pub <= cutoff_dt and (cutoff_dt - pub).days <= 450:
                        eligible_rows.append((pub, r))
                eligible_rows.sort(key=lambda x: x[0], reverse=True)
                for pub, r in eligible_rows[:min(4, max(0, acq.max_requests - acq.requests))]:
                    try:
                        xbytes, xctype = acq.fetch(r['xbrl'])
                        xsha = store.fingerprint(xbytes)
                        xsid = 'nse-xbrl-' + xsha[:24]
                        store.source(path, xsid, 'official_nse_xbrl', r['xbrl'], xbytes,
                            {'company': ticker, 'public_at': pub.isoformat(), 'period_end': r.get('toDate'), 'basis': 'consolidated'}, xctype or 'application/xml')
                        facts = parse_nse_xbrl_facts(xbytes, company_id=ticker, source_id=xsid, source_url=r['xbrl'],
                            source_sha256=xsha, public_at=pub.isoformat(), basis_hint='consolidated')
                        with store.connect(path) as db:
                            for fact in facts:
                                db.execute('INSERT OR IGNORE INTO research_facts VALUES(?,?,?,?,?)',
                                    (fact['id'], ticker, fact['metric'], fact['public_at'], store.encode(fact)))
                        all_facts.extend(facts)
                        acquired_docs.append({'source_id': xsid, 'url': r['xbrl'], 'public_at': pub.isoformat(), 'sha256': xsha, 'facts': len(facts)})
                    except Exception:
                        continue
                _synthesize_ttm_revenue(path, ticker, all_facts)
        except Exception:
            pass

    return {'company_id': ticker, 'status': 'financial_disclosures_acquired_and_extracted_provisional' if all_facts else 'no_xbrl_facts_extracted',
            'documents': acquired_docs, 'facts': all_facts, 'segment_claims': all_segments, 'requests': acq.requests}


def acquire_company_knowledge(path, ticker, *, cutoff=None, client=None, llm_client=None, max_requests=4, lookback_days=180):
    """Automatically accumulate and cache financials, segments, and business profile claims for any NSE issuer."""
    from datetime import timedelta
    from . import business_intelligence as bi
    initialize(path)
    cutoff_dt = utc(cutoff) if cutoff else datetime.now(timezone.utc)
    fin = acquire_nse_financials(path, ticker, cutoff=cutoff_dt.isoformat(), max_requests=max(2, min(4, max_requests)), client=client)
    biz_rels = {'operates_in', 'manufactures', 'produces', 'owns_subsidiary', 'sells_in', 'consumes', 'competes_with', 'supplies_to', 'buys_from', 'has_capacity'}
    cached_biz = 0
    with store.connect(path, readonly=True) as db:
        for row in db.execute('SELECT known_from, payload FROM research_generated_claims WHERE company=?', (ticker,)):
            try:
                claim = json.loads(row[1])
                kd = utc(claim.get('known_from') or row[0])
                if claim.get('relationship') in biz_rels and kd <= cutoff_dt and (cutoff_dt - kd).days <= 365:
                    cached_biz += 1
            except (TypeError, ValueError):
                pass
    if cached_biz >= 2:
        return {'company_id': ticker, 'financials': fin, 'reused_cached_claims': cached_biz, 'profile_docs_acquired': 0, 'claims_extracted': 0}

    acq = client or PublicResearch(path, max_requests=max_requests)
    if acq.requests >= acq.max_requests:
        return {'company_id': ticker, 'financials': fin, 'reused_cached_claims': cached_biz, 'profile_docs_acquired': 0, 'claims_extracted': 0}

    from_ist = (cutoff_dt - timedelta(days=lookback_days)).astimezone(ZoneInfo('Asia/Kolkata')).strftime('%d-%m-%Y')
    to_ist = cutoff_dt.astimezone(ZoneInfo('Asia/Kolkata')).strftime('%d-%m-%Y')
    docs_acquired = 0; extracted = 0
    try:
        raw, _ = acq.fetch(f'https://www.nseindia.in/api/corporate-announcements?index=equities&symbol={ticker}&from_date={from_ist}&to_date={to_ist}')
        rows = json.loads(raw)
        if not isinstance(rows, list):
            rows = []
        candidates = []
        for r in rows:
            desc = (r.get('desc') or '') + ' ' + (r.get('attchmntText') or '')
            att = (r.get('attchmntFile') or '').strip()
            if not att.lower().endswith('.pdf') or not re.search(r'investor\s+presentation|earnings\s+presentation|corporate\s+presentation|annual\s+report', desc, re.I):
                continue
            pub = None
            for fmt in ('%d-%b-%Y %H:%M:%S', '%d-%b-%Y %H:%M'):
                try:
                    pub = datetime.strptime((r.get('an_dt') or '').strip(), fmt).replace(tzinfo=ZoneInfo('Asia/Kolkata')).astimezone(timezone.utc)
                    break
                except (TypeError, ValueError):
                    pass
            if pub and pub <= cutoff_dt:
                candidates.append((bool(re.search(r'presentation', desc, re.I)), pub, att, desc))
        candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
        for _, pub, att, _ in candidates[:1]:
            if acq.requests >= acq.max_requests:
                break
            pbytes, pctype = acq.fetch(att)
            psha = store.fingerprint(pbytes)
            psid = 'nse-profile-' + psha[:24]
            store.source(path, psid, 'official_nse_company_profile_doc', att, pbytes,
                {'company': ticker, 'public_at': pub.isoformat(), 'evidence_tier': 'B'}, pctype or 'application/pdf')
            docs_acquired += 1
            try:
                from . import company_knowledge
                dsrc = bi.read_source(path, psid)
                dpack = bi.source_pack(dsrc, pub.isoformat(), max_pages=10, max_chars=24000)
                det = company_knowledge.extract_deterministic_profile_claims(path, ticker, dpack, max_new=10)
                extracted += int(det.get('saved') or 0)
            except Exception:
                pass
            if llm_client is not None and getattr(llm_client, 'calls', 0) < getattr(llm_client, 'max_calls', 0):
                try:
                    src = bi.read_source(path, psid)
                    pack = bi.source_pack(src, pub.isoformat(), max_pages=4, max_chars=8000,
                        focus='products segments subsidiaries geographies customers raw materials competitors capacity revenue')
                    prof = bi.extract_profile(llm_client, path, ticker, [pack],
                        research_focus='Extract only business segments, products manufactured, subsidiaries, geographies served, key customers/suppliers and raw material inputs. Preserve exact units and short quotes.')
                    extracted += len(prof.get('claims', []))
                except Exception:
                    pass
    except Exception:
        pass
    return {'company_id': ticker, 'financials': fin, 'reused_cached_claims': cached_biz, 'profile_docs_acquired': docs_acquired, 'claims_extracted': extracted}


class PublicResearch:
    def __init__(self,path,*,max_requests=6):
        if not 1<=max_requests<=40:raise ValueError('Use a bounded public-source request budget 1..40')
        from tools.epc_backfill import Acquisition, ALLOWED
        ALLOWED.update(HOSTS)
        self.client=Acquisition(path)
        self.path=path;self.max_requests=max_requests;self.requests=0;self.attempts=[]
        initialize(path)

    def fetch(self,url,*,persist_artifact=True):
        if urlsplit(url).hostname not in HOSTS:raise ValueError('Source host is not explicitly permitted')
        if self.requests>=self.max_requests:raise ValueError('Public-source document request budget exhausted')
        self.requests+=1
        try:
            content,ctype,reused=self.client.fetch(url,reuse=False,persist_artifact=persist_artifact)
            if urlsplit(url).hostname in ('www.pib.gov.in','pib.gov.in') and re.search(r'PRID=\d+',url,re.I):
                from bs4 import BeautifulSoup
                from .failures import EvidenceFailure
                prid=re.search(r'PRID=(\d+)',url,re.I)[1]
                visible=BeautifulSoup(content,'html.parser').get_text(' ',strip=True)
                if not re.search(r'(?:Release\s*ID|रिलीज़\s*आईडी)\s*:?\s*'+re.escape(prid)+r'\b',visible,re.I):
                    raise EvidenceFailure('PIB response does not identify the requested release '+prid,'source_content_mismatch')
            self.attempts.append({'url':url,'status':'acquired','sha256':store.fingerprint(content),'reused':reused})
            return content,ctype
        except Exception as exc:
            self.attempts.append({'url':url,'status':'unavailable','error':type(exc).__name__,'message':str(exc)[:350]})
            raise

    def news(self,provider,*,limit=20):
        config=SOURCES[provider]
        if not config['url']:return {'provider':provider,'status':'unavailable','reason':config['reason'],'items':[]}
        url=config['url']
        if '{today}' in url or '{prev}' in url:
            from datetime import timedelta
            today=datetime.now(ZoneInfo('Asia/Kolkata')).date()
            url=url.format(prev=(today-timedelta(days=1)).strftime('%Y%m%d'),today=today.strftime('%Y%m%d'))
        try:
            # Ephemeral RSS/index polls are already fingerprinted in live_news; do not bloat epc.sqlite3 with 1MB raw XML every 45s.
            content,_=self.fetch(url,persist_artifact=False)
            return {'provider':provider,'status':'acquired_index','items':feed_items(content,url,limit=limit),
                    'source_sha256':store.fingerprint(content),'acquired_at':store.stamp()}
        except Exception as exc:
            msg=str(exc)[:350]
            if '403' in msg and provider=='bse':
                msg='BSE public source returned HTTP 403 Forbidden (provider access restriction; no bypass attempted)'
            code=getattr(exc,'code',None)
            kind=('provider_access_denied' if code==403 else 'provider_rate_limit' if code==429
                  else 'dns_failure' if 'getaddrinfo' in msg else 'source_timeout' if isinstance(exc,TimeoutError)
                  else 'transport_failure' if code is None else 'source_acquisition_failure')
            return {'provider':provider,'status':'unavailable','reason':msg,'items':[],
                    'http_status':code,'failure_kind':kind,
                    'request_stage':'index','endpoint':url}

    def refresh(self,request):
        company=request['company_id'];config=COMPANY_SOURCES.get(company)
        result={'company_id':company,'cutoff':request['event_cutoff'],'documents':[],'gaps':[],
                'status':'unresolved','used_agent_search_bridge':False,'freshness_resolved':False}
        if not config:
            from .product import resolve_identity
            resolved=resolve_identity({'ticker':company,'title':company})
            if resolved and resolved.get('ticker'):
                try:
                    fin=acquire_nse_financials(self.path,resolved['ticker'],cutoff=request['event_cutoff'],
                        max_requests=max(1,self.max_requests-self.requests),client=self)
                    result['documents']=fin.get('documents',[])
                    result['facts_extracted']=len(fin.get('facts',[]))
                    if fin.get('facts'):
                        result['status']='financial_disclosures_acquired_and_extracted_provisional'
                        result['freshness_resolved']=any(f['metric']=='annual_revenue_cr' for f in fin['facts'])
                        return result
                except Exception as exc:
                    result['gaps'].append(str(exc)[:300])
            result['gaps'].append('No configured official company index/identifier; general company/product discovery search remains unavailable.')
            return result
        try:
            if not config.get('cik'):raise ValueError('Issuer IR index route selected; no SEC identifier configured')
            raw,_=self.fetch('https://data.sec.gov/submissions/CIK'+config['cik']+'.json')
            index=json.loads(raw)
            candidates=sec_candidates(index,request['event_cutoff'])
            result['eligible_index_candidates']=len(candidates)
            # Index scope may omit older filings; do not pretend to have complete history.
            result['older_index_pages_not_fetched']=index.get('filings',{}).get('files',[])
            examined={d['url'] for d in request.get('last_attempt',{}).get('documents',[])}
            examined.update(request.get('examined_urls',[]))
            result['examined_urls']=sorted(examined)
            candidates=[c for c in candidates if c['url'] not in examined]
            for candidate in candidates[:min(8,self.max_requests-self.requests)]:
                try:
                    content,ctype=self.fetch(candidate['url'])
                    sid='runtime-official-'+store.fingerprint(content)[:24]
                    store.source(self.path,sid,'runtime_company_disclosure',candidate['url'],content,
                        {'company':company,**candidate,'evidence_tier':'C','independently_verified':False},ctype)
                    financial=bool(re.search(rb'financial\s+results|domestic\s+loan\s+book|net\s+interest\s+margin|earnings|total\s+advances|repo\s+rate',content,re.I))
                    result['documents'].append({**candidate,'source_id':sid,'sha256':store.fingerprint(content),'financial_relevance_candidate':financial,
                        'status':'source_retained_metric_extraction_pending'})
                except Exception as exc:result['gaps'].append(str(exc)[:300])
        except Exception as exc:result['gaps'].append(str(exc)[:300])
        if not result['documents'] and self.requests<self.max_requests:
            # Public IR pages are an independent permitted route, not an access-control bypass.
            # No source date is inferred from filenames or current page order.
            from bs4 import BeautifulSoup
            for url in config['indexes'][:1]:
                try:
                    content,_=self.fetch(url)
                    soup=BeautifulSoup(content,'html.parser')
                    links=[]
                    for a in soup.find_all('a',href=True):
                        target=urljoin(url,a['href'])
                        label=a.get_text(' ',strip=True)
                        if urlsplit(target).hostname in HOSTS and re.search(r'result|earnings|presentation|financial|annual',target+' '+label,re.I):
                            links.append({'url':target,'title':label,'status':'publication_date_unverified_lead'})
                    result['ir_index_leads']=list({r['url']:r for r in links}.values())[:20]
                except Exception as exc:result['gaps'].append(str(exc)[:300])
        if any(d['financial_relevance_candidate'] for d in result['documents']):result['status']='financial_disclosures_acquired_pending_metric_and_scope_checks'
        elif result['documents']:result['status']='new_disclosures_acquired_financial_metric_not_found_yet'
        else:result['gaps'].append('No newer period-specific financial metric established; original stale mix remains context only.')
        return result
