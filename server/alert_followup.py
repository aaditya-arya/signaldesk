"""Receipt-anchored, observational two-hour price paths. No delivery or trading."""
import json
import math
from datetime import datetime, timedelta, timezone

from . import market_schedule, research_store as store
from .smartapi import SmartAPI

MINUTE = timedelta(minutes=1)
WINDOW = timedelta(hours=2)


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS alert_followups(
        receipt_id INTEGER PRIMARY KEY, sent_at TEXT NOT NULL, due REAL NOT NULL,
        state TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
        subject TEXT NOT NULL, outcome TEXT)""")


def register(db, receipt_id, sent_at, alert, news):
    notice = alert.get('commodity_notice') or {}
    identity = news.get('security_identity') or {}
    quote = notice.get('observed_contract') or {}
    subject = {
        'asset': notice.get('asset'), 'symbol': quote.get('symbol') if notice else identity.get('ticker'),
        'token': quote.get('token') if notice else identity.get('instrument_token'),
        'exchange': 'MCX' if notice else identity.get('exchange'), 'expiry': quote.get('expiry'),
        'direction': (alert.get('importance') or {}).get('direction'),
        'source': alert.get('source'), 'alert_text': alert.get('text'),
    }
    sent = datetime.fromisoformat(sent_at)
    state = 'pending' if subject['token'] and subject['exchange'] in ('NSE','BSE','MCX') else 'missing_instrument'
    if notice and (not subject['expiry'] or subject['expiry'] < sent.astimezone(market_schedule.IST).date().isoformat()):
        state = 'missing_instrument'
    db.execute("""INSERT OR IGNORE INTO alert_followups(receipt_id,sent_at,due,state,subject)
                  VALUES(?,?,?,?,?)""", (receipt_id,sent_at,(sent+WINDOW).timestamp(),state,store.encode(subject)))


def reconcile(db):
    rows = db.execute("""SELECT l.id,l.at,a.payload AS alert,n.payload AS news FROM live_delivery_log l
        JOIN live_alerts a ON a.id=l.alert_id LEFT JOIN live_news n ON n.id=a.event_id
        LEFT JOIN alert_followups f ON f.receipt_id=l.id
        WHERE f.receipt_id IS NULL AND l.status='sent' AND a.level IN (1,2)
        ORDER BY l.id DESC LIMIT 200""").fetchall()
    for row in rows:
        register(db,row['id'],row['at'],json.loads(row['alert']),json.loads(row['news'] or '{}'))


def grid(sent, exchange):
    first = sent.replace(second=0,microsecond=0)
    if first < sent:
        first += MINUTE
    slots = []
    while first + MINUTE <= sent + WINDOW:
        local = first.astimezone(market_schedule.IST)
        hm = local.hour,local.minute
        if exchange == 'MCX':
            opened = market_schedule.is_mcx_open(first) and hm < market_schedule.mcx_session_close_ist(first)
        else:
            opened = market_schedule.is_nse_trading_day(local.date()) and (9,15) <= hm < (15,30)
        if opened:
            slots.append(first)
        first += MINUTE
    return slots


def evaluate(sent, subject, rows):
    slots = grid(sent,subject['exchange'])
    wanted = set(slots)
    bars = {}
    conflicts = set()
    for row in rows:
        try:
            at = datetime.fromisoformat(row[0])
            if at not in wanted:
                continue
            o,h,l,c = map(float,row[1:5])
            if not all(math.isfinite(v) for v in (o,h,l,c)) or not 0 < l <= min(o,c) <= max(o,c) <= h:
                continue
            if at in bars and bars[at] != (o,h,l,c):
                conflicts.add(at)
            bars[at] = (o,h,l,c)
        except (TypeError,ValueError,IndexError):
            continue
    for at in conflicts:
        del bars[at]
    path = [[at.isoformat(),*bars[at]] for at in slots if at in bars]
    result = {'window_end':(sent+WINDOW).isoformat(),'source':'SmartAPI ONE_MINUTE',
              'expected_open_minutes':len(slots),'observed_minutes':len(path),'ohlc':path}
    if not slots:
        return 'market_closed',result
    if len(path) != len(slots):
        return 'price_gap',result
    start,end = path[0][1],path[-1][4]
    pct = lambda value: round((value/start-1)*100,4)
    move = pct(end)
    full = len(slots) == (120 if not (sent.second or sent.microsecond) else 119)
    sign = {'potentially_positive':1,'potentially_negative':-1}.get(subject.get('direction'))
    comparison = 'undirected'
    if sign and full:
        comparison = 'aligned' if sign*move>0 else 'opposed' if sign*move<0 else 'flat'
    result.update(first_open=start,last_close=end,return_pct=move,
                  high_pct=pct(max(p[2] for p in path)),low_pct=pct(min(p[3] for p in path)),
                  direction_comparison=comparison if full else 'session_truncated')
    # Exact clock horizons need every expected open minute in that prefix.
    for horizon in (5,15,60):
        prefix=slots[:horizon]
        if len(prefix)==horizon and all(at in bars for at in prefix):
            result[f'return_{horizon}m_pct']=pct(bars[prefix[-1]][3])
    return 'observed' if full else 'partial_session',result


class Observer:
    def __init__(self, path, client_factory=None):
        self.path,self.client_factory,self.client = path,client_factory,None

    def tick(self, now=None):
        now = now or datetime.now(timezone.utc)
        with store.connect(self.path) as db:
            initialize(db)
            reconcile(db)
            # Older commodity receipts did not freeze a contract. Only reconstruct
            # a local MCX benchmark from a quote already retained before sending.
            missing = db.execute("""SELECT * FROM alert_followups WHERE state='missing_instrument'
                AND json_extract(subject,'$.asset') IS NOT NULL AND outcome IS NULL
                ORDER BY receipt_id DESC LIMIT 8""").fetchall()
            from . import commodity, commodity_sources
            for old in missing:
                saved = json.loads(old['subject'])
                pack = (commodity_sources.latest_context(commodity.DB,'mcx_benchmarks',cutoff=old['sent_at'])
                        if commodity.DB.exists() else None) or {}
                quote = (pack.get('quotes') or {}).get(saved['asset']) or {}
                at = datetime.fromisoformat(old['sent_at'])
                captured = quote.get('acquired_at')
                if (captured and timedelta(0)<=at-datetime.fromisoformat(captured)<=timedelta(days=1)
                    and quote.get('token') and quote.get('exchange')=='MCX'
                    and (quote.get('expiry') or '')>=at.astimezone(market_schedule.IST).date().isoformat()):
                    saved.update(token=quote['token'],symbol=quote['symbol'],expiry=quote['expiry'],
                                 benchmark_basis='retained pre-send MCX benchmark quote',quote_at=captured)
                    db.execute("UPDATE alert_followups SET state='pending',subject=? WHERE receipt_id=?",
                               (store.encode(saved),old['receipt_id']))
                else:
                    db.execute('UPDATE alert_followups SET outcome=? WHERE receipt_id=?',
                               (store.encode({'reason':'No eligible pre-send benchmark contract found'}),old['receipt_id']))
            row = db.execute("""SELECT * FROM alert_followups WHERE state IN ('pending','retry')
                AND due<=? ORDER BY sent_at DESC LIMIT 1""",(now.timestamp(),)).fetchone()
        if not row:
            return
        sent,subject = datetime.fromisoformat(row['sent_at']),json.loads(row['subject'])
        slots = grid(sent,subject['exchange'])
        try:
            bars = []
            if slots:
                if self.client is None:
                    self.client = self.client_factory() if self.client_factory else SmartAPI(base='https://apiconnect-v2.angelone.in')
                bars = self.client.candles(subject['exchange'],subject['token'],'ONE_MINUTE',slots[0],slots[-1]+MINUTE)
            state,result = evaluate(sent,subject,bars)
        except Exception as exc:
            self.client = None
            state,result = 'provider_unavailable',{'error':type(exc).__name__}
        attempts = row['attempts']+1
        if state=='provider_unavailable' or (state=='price_gap' and attempts < 4):
            result['retry_reason'] = state
            state = 'retry'
        with store.connect(self.path) as db:
            db.execute('UPDATE alert_followups SET state=?,attempts=?,due=?,outcome=? WHERE receipt_id=?',
                       (state,attempts,now.timestamp()+min(3600,300*attempts),store.encode(result),row['receipt_id']))
        return row['receipt_id'],state,result


def recent(path, limit=30):
    with store.connect(path,readonly=True) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='alert_followups'").fetchone():
            return []
        rows = db.execute('SELECT * FROM alert_followups ORDER BY receipt_id DESC LIMIT ?', (limit,)).fetchall()
    result = []
    for row in rows:
        subject = json.loads(row['subject'])
        outcome = json.loads(row['outcome'] or '{}')
        outcome.pop('ohlc',None)
        result.append({'receipt_id':row['receipt_id'],'sent_at':row['sent_at'],'state':row['state'],
                       'asset':subject.get('asset'),'symbol':subject.get('symbol') or subject.get('asset'),
                       'direction':subject['direction'],'source':subject.get('source'),**outcome})
    return result
