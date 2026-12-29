"""Explainable news triage, independent of drift scoring and trading execution.

Adapts the RSS/time-archive ideas in research-source/src/angelbot/context.py.
No strategy, order, entry-veto or exit code is imported from that project.
"""
import hashlib
import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
from xml.etree import ElementTree
from .sessions import IST

VERSION = 1
EVENTS = {
    'regulatory/risk': r'\b(fraud|insolvency|bankruptcy|defaulted|raid|investigation|trading halt|suspended|cyberattack|data breach|penalty|recall)\b',
    'results/guidance': r'\b(earnings|quarterly results|profit|loss|revenue|guidance|dividend|buyback)\b',
    'corporate action': r'\b(acquisition|acquires|merger|demerger|stake sale|fundraise|rights issue)\b',
    'business event': r'\b(wins?|awarded|secures?|signs?)\b.{0,65}\b(order|contract|deal|approval)\b|\b(plant shutdown|production cut|supply disruption)\b',
    'macro/supply': r'\b(rate cut|rate hike|rate decision|monetary policy|inflation|gdp|output cut|production cut|supply disruption|inventory|inventories|sanctions)\b'
}
NOISE = re.compile(r'\b(stocks? to (buy|watch)|buy or sell|multibagger|price target|technical analysis|support and resistance|horoscope|astrology|top picks|live updates|live blog|share price today|why .* (rising|falling)|weekly outlook)\b', re.I)
RUMOUR = re.compile(r'\b(rumou?rs?|unconfirmed|(?:may|could|might) (?:acquire|hike|cut|raise|lower|announce|rise|fall)|likely to|sources say|reportedly|expected to)\b', re.I)
OPINION = re.compile(r'\b(economist|analyst|forecast|prediction|opinion|explainer|what to expect)\b',re.I)


def normalized(text):
    return ' '.join(re.findall(r'[a-z0-9]+', text.lower()))


def aware(value):
    stamp=datetime.fromisoformat(value)
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError('News timestamps require a timezone')
    return stamp.astimezone(timezone.utc)


def canonical_url(url):
    p=urlsplit(url)
    if p.scheme not in ('https','http') or not p.hostname:
        raise ValueError('Invalid news URL')
    query=urlencode([(k,v) for k,v in parse_qsl(p.query) if not k.lower().startswith(('utm_','gclid','fbclid'))])
    return urlunsplit((p.scheme,p.netloc,p.path,query,''))


def entity_aliases(cfg, runtime):
    entities={k:list(v) for k,v in cfg['entities'].items()}
    workbook=runtime/'market-cap-source.xlsx'
    universe=runtime/'universe.json'
    if workbook.exists() and universe.exists():
        from openpyxl import load_workbook
        allowed={r['symbol'].rsplit('-',1)[0] for r in json.loads(universe.read_text())}
        book=load_workbook(workbook,read_only=True,data_only=True)
        try:
            rows=book.worksheets[0].iter_rows(values_only=True);next(rows);header=list(next(rows))
            si,ni=header.index('NSE Symbol'),header.index('Company name')
            for row in rows:
                if row[si] not in allowed or not row[ni]: continue
                name=re.sub(r'\s+(limited|ltd\.?)$', '',str(row[ni]),flags=re.I).strip()
                if len(normalized(name))>=6:
                    entities.setdefault(row[si],[]).append(name)
        finally: book.close()
    return entities


def parse_rss(content, observed_at):
    if len(content)>2_000_000 or b'<!DOCTYPE' in content.upper() or b'<!ENTITY' in content.upper():
        raise ValueError('Oversized or unsafe RSS')
    rows=[]
    for item in ElementTree.fromstring(content).findall('./channel/item')[:50]:
        title,published=item.findtext('title'),item.findtext('pubDate')
        source=item.find('source')
        try:
            if not title or not published: continue
            stamp=parsedate_to_datetime(published)
            if stamp.tzinfo is None: continue
            url=canonical_url(item.findtext('link') or '')
            rows.append(dict(title=title[:1000],published_at=stamp.isoformat(),observed_at=observed_at,
                             url=url,source=(source.text or '') if source is not None else '',
                             source_url=source.get('url','') if source is not None else ''))
        except (ValueError,TypeError,OverflowError): continue
    return rows


def fetch_feed(query):
    import requests
    with requests.get('https://news.google.com/rss/search',params={'q':query,'hl':'en-IN','gl':'IN','ceid':'IN:en'},
                      timeout=(5,15),stream=True) as response:
        response.raise_for_status();chunks=[];size=0
        for chunk in response.iter_content(65536):
            size+=len(chunk)
            if size>2_000_000: raise ValueError('Feed too large')
            chunks.append(chunk)
    return parse_rss(b''.join(chunks),datetime.now(timezone.utc).isoformat())


def score_article(article,cfg,entities,now):
    reasons=[];title=article.get('title','');text=normalized(title)
    try:
        pub,observed=aware(article['published_at']),aware(article['observed_at'])
        canonical_url(article['url'])
    except (KeyError,ValueError,TypeError):
        return dict(score=0,eligible=False,reasons=['invalid_metadata'],entities=[],events=[])
    age=(now-pub).total_seconds()/3600
    if pub>observed or observed>now or age<0: reasons.append('future_timestamp')
    if age>cfg['max_age_hours'] or (now-observed).total_seconds()>900: reasons.append('stale')
    matched=[key for key,aliases in entities.items() if any(' '+normalized(a)+' ' in ' '+text+' ' for a in aliases)]
    events=[key for key,pattern in EVENTS.items() if re.search(pattern,title,re.I)]
    source=normalized(article.get('source',''))
    trusted=source in {normalized(s) for s in cfg['trusted_sources']}
    if not matched: reasons.append('no_watched_entity')
    if not events: reasons.append('no_material_event')
    if not trusted: reasons.append('source_not_allowlisted')
    if NOISE.search(title): reasons.append('routine_commentary')
    if RUMOUR.search(title): reasons.append('speculation')
    if OPINION.search(title): reasons.append('opinion_or_forecast')
    if events==['macro/supply'] and not re.search(
            r'\b(announces|announced|confirms|confirmed|hikes|hiked|cuts|raises|raised|holds|keeps|imposes|imposed|bans|disrupts|halts|falls|fell|rises|rose|eases|cools|hits|jumps|drops|released|reports|reported)\b',title,re.I):
        reasons.append('macro_commentary_without_reported_change')
    parts=dict(relevance=25 if matched else 0,materiality=25 if events else 0,
               source=20 if trusted else 0,freshness=20 if 0<=age<=1 else 15 if age<=3 else 10 if age<=6 else 0,
               specifics=10 if re.search(r'\d|\b(approved|announces|confirms|awarded|acquires|wins|cuts|raises)\b',title,re.I) else 0)
    score=sum(parts.values())
    if score<cfg['min_score']: reasons.append('below_score')
    return dict(score=score,eligible=not reasons,reasons=reasons or ['material_recent_headline'],
                entities=matched,events=events,components=parts,rules_version=VERSION)


class NewsStore:
    def __init__(self,path):
        self.db=sqlite3.connect(path)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('CREATE TABLE IF NOT EXISTS decisions (id INTEGER PRIMARY KEY, observed TEXT, article TEXT, decision TEXT)')
        self.db.execute('CREATE TABLE IF NOT EXISTS deliveries (key TEXT PRIMARY KEY, title TEXT, entities TEXT, created TEXT, status TEXT, message_id INTEGER, url TEXT)')
        self.db.commit()

    def archive(self,article,decision):
        with self.db:
            self.db.execute('INSERT INTO decisions(observed,article,decision) VALUES (?,?,?)',
                            (article.get('observed_at'),json.dumps(article),json.dumps(decision)))

    def reserve(self,article,decision,now,max_hour):
        url=canonical_url(article['url']);title=normalized(article['title'])
        # Publisher suffixes must not evade exact headline deduplication.
        source=normalized(article.get('source',''))
        if source and title.endswith(' '+source): title=title[:-len(source)].strip()
        key=hashlib.sha256((title).encode()).hexdigest()
        with self.db:
            if self.db.execute('SELECT 1 FROM deliveries WHERE url=?',(url,)).fetchone(): return None
            recent=self.db.execute('SELECT key,title,entities FROM deliveries WHERE created>=?',((now-timedelta(hours=24)).isoformat(),)).fetchall()
            tokens=set(title.split())
            for oldkey,oldtitle,subjects in recent:
                other=set(oldtitle.split())
                if oldkey==key or (set(json.loads(subjects))&set(decision['entities']) and len(tokens&other)/max(1,len(tokens|other))>=.75):
                    return None
            count=self.db.execute('SELECT count(*) FROM deliveries WHERE created>=?',((now-timedelta(hours=1)).isoformat(),)).fetchone()[0]
            if count>=max_hour: return None
            if self.db.execute('SELECT 1 FROM deliveries WHERE key=?',(key,)).fetchone(): return None
            self.db.execute('INSERT INTO deliveries VALUES (?,?,?,?,?,NULL,?)',(key,title,json.dumps(decision['entities']),now.isoformat(),'pending',url))
        return key

    def deliver(self,article,decision,now,max_hour,sender):
        key=self.reserve(article,decision,now,max_hour)
        if not key: return None
        title=article['title'].replace('\n',' ')[:230]
        caption=(f"NEWS | {', '.join(decision['entities'][:3])} | usefulness {decision['score']}/100\n"
                 f"{title}\n{article['source']} | {aware(article['published_at']).astimezone(IST):%d %b %H:%M} IST\n{canonical_url(article['url'])}")
        try:
            mid=sender(caption)
        except Exception:
            with self.db: self.db.execute('UPDATE deliveries SET status=? WHERE key=?',('unknown',key))
            raise RuntimeError('News delivery unconfirmed; held for manual reconciliation') from None
        with self.db: self.db.execute('UPDATE deliveries SET status=?,message_id=? WHERE key=?',('sent',mid,key))
        return mid
