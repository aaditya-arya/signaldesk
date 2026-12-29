"""Bounded primary-source acquisition and commodity economic event interpretation."""
import json
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from . import business_intelligence as bi, commodity, commodity_sources as sources, research_store as store
from .public_research import PublicResearch, utc

FEEDS = {
    'ofac': ('https://ofac.treasury.gov/rss.xml', 300),
    'nhc': ('https://www.nhc.noaa.gov/xml/TWOAT.xml', 300),
    'fed': ('https://www.federalreserve.gov/feeds/press_monetary.xml', 300),
    'freeport': ('https://freeportlng.com/contact-media/newsroom', 600),
    'cheniere': ('https://lngir.cheniere.com/news-events/press-releases/rss', 600),
    'eia_today': ('https://www.eia.gov/rss/todayinenergy.xml', 1800),
    'eia_press': ('https://www.eia.gov/rss/press_rss.xml', 900),
    'ecb': ('https://www.ecb.europa.eu/rss/press.html', 900),
    'et_commodities': ('https://economictimes.indiatimes.com/markets/commodities/rssfeeds/1808152121.cms', 300),
}
SECONDARY_FEEDS = {'et_commodities'}
FERC_MAP = 'https://www.ferc.gov/sites/default/files/2026-11/LNG%20Maps%20for%20the%20Web%20%282026-11-17%29%20-%20Exports.pdf'
FACILITIES = {
    'freeport_lng': ('Freeport LNG', 'Freeport, Texas', 2.38, FEEDS['freeport'][0]),
    'sabine_pass': ('Sabine Pass LNG', 'Sabine, Louisiana', 4.55, FEEDS['cheniere'][0]),
    'corpus_christi': ('Corpus Christi LNG', 'Corpus Christi, Texas', 2.40, FEEDS['cheniere'][0]),
    'plaquemines': ('Plaquemines LNG', 'Plaquemines Parish, Louisiana', 1.88, FERC_MAP),
}


def facility_registry():
    return [{'id':key,'name':name,'location':location,'listed_capacity_bcf_per_day':capacity,
             'capacity_as_of':'2026-11-17','capacity_basis':'FERC existing trains at reference date',
             'capacity_source':FERC_MAP,'notice_source':url}
            for key,(name,location,capacity,url) in FACILITIES.items()]


def initialize(path):
    commodity.initialize(path)
    with store.connect(path) as db:
        db.executescript('''
          CREATE TABLE IF NOT EXISTS commodity_developments(
            id TEXT PRIMARY KEY, publisher TEXT NOT NULL, source_url TEXT NOT NULL,
            public_date TEXT, acquired_at TEXT NOT NULL, payload TEXT NOT NULL);
          CREATE INDEX IF NOT EXISTS commodity_developments_date
            ON commodity_developments(public_date DESC, acquired_at DESC);
          CREATE INDEX IF NOT EXISTS commodity_developments_url
            ON commodity_developments(publisher,source_url);
        ''')


def clean(value):
    return ' '.join(value.split())


def leads(name, raw):
    url=FEEDS[name][0]
    is_xml = raw.lstrip()[:60].startswith((b'<?xml', b'<rss', b'<feed'))
    if name in ('fed','nhc','cheniere','eia_today','eia_press','ecb','et_commodities') or (name=='ofac' and is_xml):
        if b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():
            raise ValueError('Unexpected XML declaration in publisher feed')
        root=ET.fromstring(raw)
        if root.find('channel') is None:
            raise ValueError('Expected a publisher RSS channel')
        for item in root.findall('./channel/item')[:16]:
            title,link=clean(item.findtext('title') or ''),item.findtext('link') or ''
            if not title or urlsplit(link).hostname!=urlsplit(url).hostname:
                continue
            stamp=item.findtext('pubDate') or ''
            try:
                value=parsedate_to_datetime(stamp)
                published=value.astimezone(timezone.utc).isoformat() if value.tzinfo else None
            except (ValueError,TypeError):
                published=None
            desc=clean(BeautifulSoup(item.findtext('description') or '','html.parser').get_text(' ',strip=True))
            yield {'title':title,'url':link,'published_at':published,
                   'public_date':published[:10] if published else None,'description':desc}
        return
    soup=BeautifulSoup(raw,'html.parser')
    found=0
    for a in soup.select('main a[href], article a[href], table a[href]'):
        link=urljoin(url,a['href'])
        if urlsplit(link).hostname!=urlsplit(url).hostname:
            continue
        if name=='ofac':
            matched=re.fullmatch(r'/recent-actions/(\d{8})',urlsplit(link).path)
            if not matched:
                continue
            day=datetime.strptime(matched[1],'%Y%m%d').date()
        else:
            matched=re.search(r'\b\d{2}-\d{2}-\d{2}\b',a.parent.parent.get_text(' ',strip=True))
            if not matched or not urlsplit(link).path.lower().endswith('.pdf'):
                continue
            day=datetime.strptime(matched[0],'%m-%d-%y').date()
        title=clean(a.get_text(' ',strip=True))
        if len(title)<12:
            continue
        found+=1
        yield {'title':title,'url':link,'published_at':None,'public_date':day.isoformat(),'description':''}
    if not found:
        raise ValueError('No dated announcement links found in the publisher index')


def sentence(text, pattern):
    return next((clean(part) for part in re.split(r'(?<=[.!?])\s+|\n+',text)
                 if re.search(pattern,part,re.I)),None)


def interpret(publisher, item, text):
    """Only apply commodity mechanisms supported by a source statement."""
    title=item['title']
    combined=title+'\n'+text
    def driver(assets, family, headline, fact, mechanism, counterargument, *,
               direction='uncertain', urgency='watch', horizon='short', facility=None,
               state=None, international_direction=None):
        return {'assets':assets,'family':family,'headline':headline,'fact':fact,'mechanism':mechanism,
                'counterargument':counterargument,'direction':direction,'urgency':urgency,'horizon':horizon,
                'facility':facility,'operating_state':state,'international_lng_direction':international_direction,
                'duration':None,'affected_volume':None}

    if publisher in ('freeport','cheniere'):
        facilities=[key for key,pattern in (
            ('freeport_lng',r'\bfreeport LNG\b'),('sabine_pass',r'\bSabine Pass\b|\bSPL expansion\b'),
            ('corpus_christi',r'\bCorpus Christi\b'),('plaquemines',r'\bPlaquemines\b'))
            if re.search(pattern,combined,re.I)]
        facility=facilities[0] if len(facilities)==1 else None
        if facility and re.search(r'\b(?:final investment decision|construction agreement)\b',title,re.I):
            return driver(['natural_gas'],'lng_expansion',title,title,
                'Approved liquefaction expansion could increase future US feedgas demand after commissioning.',
                'Construction, startup, contracted utilization and actual feedgas determine when demand changes.',
                horizon='medium',facility=facility)
        if facility and re.search(r'\b(?:restor\w*|return\w*)\b.*\b(?:storage tank|tank)\b',title,re.I):
            return driver(['natural_gas'],'lng_storage_restoration',title,title,
                'Restored LNG storage can improve terminal operating flexibility and cargo scheduling.',
                'The announcement gives no measured change in feedgas, exports or liquefaction output.',facility=facility)
        if facility and re.search(r'\b(?:approval|approved|plans?|expects?|scheduled)\b',title,re.I):
            return driver(['natural_gas'],'lng_operating_milestone',title,title,
                'The operator reports a step toward changing liquefaction availability.',
                'Actual operating status and feedgas remain to be confirmed.',facility=facility)
        work=re.search(r'\b(?:liquefaction|train|terminal|export facility|lng facility)\b',combined,re.I)
        outage=bool(work and re.search(
            r'\b(?:shut\s*down|suspended operations|operations suspended|operational outage|unplanned outage|'
            r'forced outage|out of service|cease(?:d)? operations|not operating|remain(?:s|ing)? shut|offline|'
            r'fire|explosion|incident)\b',
            combined,re.I) and re.search(
            r'\b(?:shut\s*down|outage|offline|suspended|not operating|remain(?:s|ing)? shut|cease(?:d)? operations|'
            r'no (?:lng )?liquefaction|zero feedgas|out of service|partial operations|curtail\w*)\b',
            combined,re.I))
        restored=bool(work and (
            re.search(r'\b(?:resumed operations|operations resumed|returned to service|restores? service|back online|has restarted|restarted)\b',combined,re.I)
            or (re.search(r'\brestarts?\b',title,re.I) and not re.search(r'\b(?:expect\w*|plan\w*|target\w*|anticipat\w*|schedul\w*)\b.{0,30}\brestarts?\b',title,re.I))
        ))
        if facility and (outage or restored) and not (outage and restored):
            state='disrupted' if outage else 'restored'
            mechanism=('Reduced US liquefaction can lower domestic feedgas demand while reducing available LNG cargoes overseas.'
                       if outage else 'Restored liquefaction can lift US feedgas demand and add LNG cargo availability overseas.')
            fact=(sentence(text,r'\b(?:shut\s*down|outage|suspended|offline|not operating|remain(?:s|ing)? shut|resumed|returned to service|restores? service|restarted)\b') or title)
            return driver(['natural_gas'],'lng_operations',title,fact,mechanism,
                'Affected trains, duration, actual feedgas and alternative cargo supply determine the size of the effect.',
                direction='potentially_negative' if outage else 'potentially_positive',
                international_direction='potentially_positive' if outage else 'potentially_negative',
                urgency='time_sensitive',facility=facility,state=state)
        return None
    if publisher=='fed' and title.casefold()=='federal reserve issues fomc statement':
        actual=sentence(text,r'\b(?:decided to|decided today to)\s+(?:lower|raise|maintain)\b.*\btarget range\b')
        if actual:
            direction=('potentially_positive' if 'lower' in actual.lower() else 'potentially_negative'
                       if 'raise' in actual.lower() else 'mixed')
            return driver(['gold','silver'],'fomc_decision',title,actual,
                'The policy decision can change rate expectations, real yields and the dollar. Silver also depends on industrial demand.',
                'Market expectations at release and the subsequent dollar and real-yield response are needed to judge the incremental impact.',
                direction=direction,urgency='scheduled',horizon='immediate')
    if publisher=='ofac':
        actual=sentence(text,r'\b(?:crude oil|petroleum|oil exports|oil production|oilfield|petroleum products)\b')
        if actual:
            return driver(['crude_oil'],'energy_sanctions',title,actual,
                'Oil-related licences or restrictions can change which transactions, shipping services or buyers are permitted.',
                'Physical output, cargo volumes, timing and substitute supply still need evidence.',horizon='short')
    if publisher=='nhc' and not re.search(r'\b(?:no tropical cyclones|formation is not expected|season has ended)\b',combined,re.I):
        actual=sentence(text,r'\b(?:Gulf of (?:America|Mexico)|Texas coast|Louisiana coast)\b')
        if actual:
            return driver(['crude_oil','natural_gas'],'gulf_weather_risk',title,actual,
                'A Gulf weather threat can create offshore production, coastal refinery or LNG shipping risks.',
                'Operational notices are needed to establish a shutdown, restart, or actual volume loss.',horizon='immediate')
    if publisher in ('eia_today','eia_press'):
        assets=[]
        if re.search(r'\b(?:natural gas|henry hub|lng|liquefaction|feedgas)\b',combined,re.I):
            assets.append('natural_gas')
        if re.search(r'\b(?:crude oil|petroleum|refiner|gasoline|distillate|wti|brent|opec)\b',combined,re.I):
            assets.append('crude_oil')
        if assets:
            fact=sentence(text,r'\b(?:production|exports?|storage|inventories|refiner|demand|lng|crude|natural gas)\b') or title
            return driver(assets,'eia_briefing',title,fact,
                'Official US EIA energy supply-demand analysis updates fundamental context for US energy benchmarks.',
                'Official EIA research briefings provide fundamental context rather than an intraday price shock.',
                direction='uncertain',urgency='watch',horizon='medium')
    if publisher=='ecb' and re.search(r'\b(?:monetary policy decisions?|key ecb interest rates?|deposit facility)\b',combined,re.I):
        # Index titles do not contain the actual policy decision.
        fact=sentence(text,r'\b(?:decided to (?:lower|raise|keep)|key ecb interest rates?|deposit facility)\b') if text.strip() else None
        if not fact or not re.search(r'\b(?:raise|lower|cut|reduce|increase|hike|keep|maintain)\b',fact,re.I):
            return None
        direction=('potentially_positive' if re.search(r'\b(?:lower|cut|reduce)\b',fact,re.I)
                   else 'potentially_negative' if re.search(r'\b(?:raise|hike|increase)\b',fact,re.I) else 'uncertain')
        return driver(['gold','silver'],'central_bank_decision',title,fact,
            'ECB rate decisions shift global sovereign yields and EUR/USD, indirectly affecting gold and silver.',
            'US real yields, Federal Reserve path, and prior market pricing often dominate precious-metal reactions.',
            direction=direction,urgency='scheduled',horizon='immediate')
    if publisher=='et_commodities':
        # Secondary market reports cover OPEC+, shipping, sanctions, central-bank/ETF flows, and industrial metals
        # Never treated as official agency proof, but closes real live blind spots (especially while OPEC/BLS return 403).
        if re.search(r'\b(?:opec\+?|saudi|russia|strait of hormuz|red sea|tanker|shipping|pipeline|refinery fire|sanction|supply cut|output hike)\b',combined,re.I) and re.search(r'\b(?:crude|oil|brent|wti)\b',combined,re.I):
            bull=bool(re.search(r'\b(?:cut|curb|disrupt|halt|outage|attack|sanction|blockade|tighten|shortage|fire)\b',combined,re.I))
            bear=bool(re.search(r'\b(?:hike output|raise output|increase production|boost supply|ease sanction|glut|surplus|weak demand)\b',combined,re.I))
            d='mixed' if (bull and bear) else ('potentially_positive' if bull else 'potentially_negative' if bear else 'uncertain')
            return driver(['crude_oil'],'opec_or_geopolitical_report',title,item.get('description') or title,
                'OPEC+ output policy, maritime transit risks, or sanctions can alter global crude oil supply balances.',
                'Secondary market report; verify against official producer/shipping confirmations and actual cargo flows.',
                direction=d,urgency='watch',horizon='short')
        if re.search(r'\b(?:lng|freeport|sabine|pipeline|freeze[- ]off|polar vortex|european gas|henry hub)\b',combined,re.I) and re.search(r'\b(?:natural gas|gas prices?|lng)\b',combined,re.I):
            return driver(['natural_gas'],'gas_market_report',title,item.get('description') or title,
                'Supply disruptions, freeze-offs, or LNG export shifts affect Henry Hub and MCX Natural Gas.',
                'Secondary market report; confirm US Henry Hub relevance vs European TTF and verify official operator notices.',
                direction='uncertain',urgency='watch',horizon='short')
        if re.search(r'\b(?:central bank|etf|fed|fomc|cpi|inflation|payroll|treasury yield|real yield|solar|photovoltaic|silver deficit|industrial demand|copper)\b',combined,re.I) and re.search(r'\b(?:gold|silver|bullion)\b',combined,re.I):
            assets=[a for a in ('gold','silver') if a in combined.lower()] or ['gold','silver']
            return driver(assets,'precious_metals_macro_report',title,item.get('description') or title,
                'Macro rate expectations, central-bank/ETF flows, and industrial/solar demand drive gold and silver.',
                'Secondary market report; confirm against primary FRED yields, USD, and official central-bank/industry releases.',
                direction='uncertain',urgency='watch',horizon='short')
    return None


def refresh_source(path, name, *, force=False):
    initialize(path)
    url,interval=FEEDS[name]

    def fetch():
        client=PublicResearch(path,max_requests=5)
        raw,_=client.fetch(url)
        acquired=store.stamp()
        fetched=list(leads(name,raw))
        with store.connect(path,readonly=True) as db:
            known={row[0] for row in db.execute('SELECT id FROM commodity_developments WHERE publisher=?',(name,))}
        processed,unavailable=0,0
        for item in fetched:
            if item['published_at'] and utc(item['published_at'])>utc(acquired):
                continue
            key=store.fingerprint([name,item['url'],item['published_at'],item['public_date'],item['title']])
            if key in known:
                continue
            text=item['description']
            source_hash=store.fingerprint(raw)
            detail=False
            # The feed for outlooks is itself an official source. Read official
            # filings for other material leads, within the per-poll budget.
            use_detail=(name=='fed' and item['title'].casefold()=='federal reserve issues fomc statement'
                or name=='ecb' and re.search(r'\b(?:monetary policy decisions?|key ecb interest rates?)\b',item['title'],re.I)
                or name=='ofac' and any(word in item['title'].lower() for word in ('russia','iran','venezuela','oil'))
                or name=='freeport' and any(word in item['title'].lower() for word in ('restores service','restart','incident','outage','shut','operat','liquefaction','train','update'))
                or name=='cheniere' and any(word in item['title'].lower() for word in ('operat','shutdown','shut down','outage','incident','investment decision','restart')))
            detail_source_id=None
            if use_detail:
                if client.requests>=client.max_requests:
                    continue
                try:
                    doc,ctype=client.fetch(item['url'])
                    if 'pdf' in ctype or doc.startswith(b'%PDF'):
                        pack=bi.source_pack({'id':key,'content':doc,'content_type':ctype,
                            'url':item['url'],'sha256':store.fingerprint(doc)},item['published_at'],max_pages=4)
                        text='\n'.join(page['text'] for page in pack['pages'])
                    else:
                        soup=BeautifulSoup(doc,'html.parser')
                        main=soup.find('main') or soup.find('article') or soup.find(id='article')
                        if main is None:
                            raise ValueError('Publisher detail body unavailable')
                        paragraphs=main.select('p')
                        text='\n'.join(p.get_text(' ',strip=True) for p in paragraphs)
                    detail=bool(text.strip())
                    if not detail:
                        raise ValueError('Publisher detail contained no usable text')
                    source_hash=store.fingerprint(doc)
                    detail_source_id='commodity-detail:'+key
                    store.source(path,detail_source_id,'commodity_official_detail',item['url'],doc,
                                 {'published_at':item['published_at'],'acquired_at':acquired,'publisher':name},ctype)
                except (OSError,ValueError,RuntimeError):
                    unavailable+=1
                    # Retain the index lead as insufficient evidence. A missing
                    # article body must never become a policy conclusion.
                    text=item['description']
            result=interpret(name,item,text) if detail or name in ('nhc','eia_today','eia_press','et_commodities') else None
            verif=('secondary_market_report' if name in SECONDARY_FEEDS
                   else 'official_publisher_detail' if detail
                   else 'official_publisher_index')
            entry={**item,'id':key,'publisher':name,'occurrence_at':None,'acquired_at':acquired,
                   'verification':verif,
                   'source_sha256':source_hash,'feed_sha256':store.fingerprint(raw),'feed_url':url,
                   'detail_source_id':detail_source_id,'article_body':text[:16000] if detail else None,
                   'interpretation_status':'interpreted' if result else 'insufficient_evidence',
                   'interpretation':result}
            with store.connect(path) as db:
                db.execute('INSERT OR IGNORE INTO commodity_developments VALUES(?,?,?,?,?,?)',
                    (key,name,item['url'],item['public_date'],acquired,store.encode(entry)))
            processed+=1
        return {'discovered':len(fetched),'processed':processed,'detail_unavailable':unavailable}

    return sources.run_source(path,'news_'+name,interval,fetch,force=force,retain_summary=True)


def recent(path=commodity.DB, *, limit=40, interpreted=False):
    if not path.exists():
        return []
    with store.connect(path,readonly=True) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='commodity_developments'").fetchone():
            return []
        clause="WHERE json_type(payload,'$.interpretation')='object'" if interpreted else ''
        return [json.loads(row[0]) for row in db.execute(
            f'SELECT payload FROM commodity_developments {clause} ORDER BY public_date DESC, acquired_at DESC, id LIMIT ?',(limit,))]
