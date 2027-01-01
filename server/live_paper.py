"""Authorized paper operations: independent ingestion, factual news and research.

No order endpoints or predictive delivery. Original research studies are read-only.
"""
import json
import math
import os
import re
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from . import business_intelligence as bi, research_store as store, screening
from .extraction import extract, plain
from .model_router import RouterState, inference_credentials, reset_epoch
from .notification_time import filing_publication_line, timing_line
from .public_research import PublicResearch, SOURCES, utc
from . import volume_shockers, alert_followup, operating_focus
from . import news_importance as importance
from . import commodity, commodity_alerts, commodity_market, commodity_sources, model_capacity, monitoring, operation
from . import commodity_news, commodity_outlook, commodity_outcomes
from . import fast_facts, canonical_events, stocks_in_focus, engine2_shadow

ROOT=bi.ROOT
DEFAULTS={'collectors':True,'research':True,'historical':True,'telegram':True,
    'level1':True,'level2':True,'level3':False,'min_order_cr':100,
    'max_alert_age_hours':24,'daily_alert_limit':20,'delivery_spacing_seconds':60,
    'live_capacity_reserve_fraction':0.25, 'alert_preference':'highly_selective',
    'equity_daily_alert_limit':15, 'commodity_daily_alert_limit':6,
    'commodity_technical_daily_limit':2, 'equity_technical_daily_limit':4,
    'focus_watch_daily_limit':25,
    'engine2_shadow_mode':True,
    'commodity_high_selectivity':True}


def initialize(path):
    with store.connect(path) as db:
        previous_controls = (db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='live_state'").fetchone()
            and db.execute("SELECT 1 FROM live_state WHERE key='controls'").fetchone())
        db.execute('PRAGMA journal_mode=WAL')
        db.executescript('''
        CREATE TABLE IF NOT EXISTS live_state(key TEXT PRIMARY KEY,payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS live_news(id TEXT PRIMARY KEY,provider TEXT,published_at TEXT,acquired_at TEXT,status TEXT,payload TEXT);
        CREATE TABLE IF NOT EXISTS live_jobs(id TEXT PRIMARY KEY,event_id TEXT,stage TEXT,state TEXT,due REAL,lease REAL,attempts INTEGER,reason TEXT,payload TEXT);
        CREATE TABLE IF NOT EXISTS live_alerts(id TEXT PRIMARY KEY,event_id TEXT,level INTEGER,state TEXT,due REAL,attempts INTEGER,created_at TEXT,payload TEXT);
        CREATE TABLE IF NOT EXISTS live_delivery_log(id INTEGER PRIMARY KEY,alert_id TEXT,at TEXT,status TEXT,payload TEXT);
        CREATE INDEX IF NOT EXISTS ln_status ON live_news(status);
        CREATE INDEX IF NOT EXISTS live_news_ticker_publication ON live_news(json_extract(payload,'$.security_identity.ticker'), published_at DESC);
        CREATE INDEX IF NOT EXISTS lj_stage_state ON live_jobs(stage, state);
        CREATE INDEX IF NOT EXISTS la_state ON live_alerts(state);
        ''')
        db.execute('INSERT OR IGNORE INTO live_state VALUES(?,?)',('controls',store.encode(DEFAULTS)))
        operation.initialize(db, DEFAULTS, fresh_cloud=not bool(previous_controls))
        from .notification_policy import install_guard
        install_guard(db)
        alert_followup.initialize(db)
        monitoring.initialize(db)
        canonical_events.initialize(db)
        stocks_in_focus.initialize(db)
        engine2_shadow.initialize(db)


def get(path,key,default=None):
    with store.connect(path,readonly=True) as db:row=db.execute('SELECT payload FROM live_state WHERE key=?',(key,)).fetchone()
    return json.loads(row[0]) if row else default


def put(path,key,value):
    with store.connect(path) as db:db.execute('INSERT INTO live_state VALUES(?,?) ON CONFLICT(key) DO UPDATE SET payload=excluded.payload',(key,store.encode(value)))


def controls(path,updates=None,*,intent=None,origin='local_python',reason='Explicit control change'):
    if updates:
        if set(updates)-set(DEFAULTS):raise ValueError('Unknown control')
        if updates.get('level3'):raise ValueError('Predictive delivery is disabled pending independent validation')
        for key,v in updates.items():
            if key=='alert_preference':
                if v not in importance.PREFERENCES:raise ValueError('Unknown alert preference')
                continue
            if isinstance(DEFAULTS[key],bool):
                if type(v) is not bool:raise ValueError('Boolean control required')
            elif not isinstance(v,(int,float)) or isinstance(v,bool) or not math.isfinite(v):raise ValueError('Finite numeric threshold required')
        limits={'min_order_cr':(0,1e7),'max_alert_age_hours':(1,72),'daily_alert_limit':(1,100),
            'equity_daily_alert_limit':(1,100),'commodity_daily_alert_limit':(1,50),
            'commodity_technical_daily_limit':(0,20),'equity_technical_daily_limit':(0,20),
            'focus_watch_daily_limit':(0,100),
            'delivery_spacing_seconds':(30,3600),'live_capacity_reserve_fraction':(.1,.8)}
        for key,(lo,hi) in limits.items():
            if key in updates and not lo<=updates[key]<=hi:raise ValueError(f'{key} outside allowed range')
        if 'daily_alert_limit' in updates and not float(updates['daily_alert_limit']).is_integer():raise ValueError('Daily alert limit must be a whole number')
    if updates or intent is not None:
        return operation.apply(path,DEFAULTS,updates,intent=intent,origin=origin,reason=reason)
    return operation.snapshot(path,DEFAULTS)['effective_controls']


def queue(path,event_id,stage,*,due=None,payload=None):
    key=store.fingerprint([event_id,stage])
    with store.connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        cap={'deep':1000,'resolution':200}.get(stage)
        pending=db.execute("SELECT COUNT(*) FROM live_jobs WHERE stage=? AND state='pending'",(stage,)).fetchone()[0] if cap else 0
        state='deferred_capacity' if cap and pending>=cap else 'pending'
        db.execute('INSERT OR IGNORE INTO live_jobs VALUES(?,?,?,?,?,?,?,?,?)',
            (key,event_id,stage,state,due or time.time(),0,0,
             'Bounded active queue; retained for later promotion' if state=='deferred_capacity' else 'new',
             store.encode(payload or {})))
    return key


def claim(path,stage,*,fresh_only=False):
    now=time.time()
    settings=controls(path)
    recent_cutoff=(datetime.fromtimestamp(now,timezone.utc)-timedelta(hours=settings['max_alert_age_hours'])).isoformat()
    reserve=max(2,round(1/settings['live_capacity_reserve_fraction']))
    with store.connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        cap={'deep':1000,'resolution':200}.get(stage)
        if cap:
            active=db.execute("SELECT COUNT(*) FROM live_jobs WHERE stage=? AND state='pending'",(stage,)).fetchone()[0]
            if active<cap:
                db.execute("""UPDATE live_jobs SET state='pending',reason='Promoted from bounded capacity queue'
                    WHERE id IN (SELECT id FROM live_jobs WHERE stage=? AND state='deferred_capacity'
                    ORDER BY due,id LIMIT ?)""",(stage,min(cap-active,100)))
        db.create_function('volume_selected', 1, volume_shockers.selection_predicate())
        streak_row=db.execute('SELECT payload FROM live_state WHERE key=?',('priority_streak:'+stage,)).fetchone()
        streak=int(json.loads(streak_row[0])) if streak_row else 0
        row=db.execute("""WITH jobs AS (SELECT j.*,
            (julianday(COALESCE(n.published_at,CASE WHEN n.status='awaiting_publication_evidence' THEN n.acquired_at END))>=julianday(?)) AS fresh,
            CASE WHEN (p.status IN ('long','short') AND COALESCE(json_extract(p.payload,'$.priority'),'normal')<>'low')
                 OR EXISTS(SELECT 1 FROM json_each(n.payload,'$.related_monitoring_keys') rel JOIN monitor_positions related
                    ON related.company_key=rel.value WHERE related.status IN ('long','short') AND json_extract(related.payload,'$.priority')<>'low') THEN 0
                 WHEN ((c.status IN ('pending','confirmed') AND json_extract(c.payload,'$.tracked')=1 AND json_extract(c.payload,'$.priority')<>'low')
                       OR (j.stage='fast' AND n.status='investigate' AND EXISTS(SELECT 1 FROM monitor_catalysts tracked
                          WHERE tracked.company_key=json_extract(n.payload,'$.security_identity.company_key') AND tracked.status IN ('pending','confirmed')
                          AND json_extract(tracked.payload,'$.tracked')=1 AND json_extract(tracked.payload,'$.priority')<>'low'))) THEN 1
                 ELSE 2 END AS lane,
            n.status AS news_status,n.payload AS news_payload,n.published_at AS publication
            FROM live_jobs j LEFT JOIN live_news n ON n.id=j.event_id
            LEFT JOIN monitor_positions p ON p.company_key=COALESCE(json_extract(n.payload,'$.security_identity.company_key'),json_extract(j.payload,'$.company_key'))
            LEFT JOIN monitor_catalysts c ON c.id=json_extract(n.payload,'$.catalyst.id')
            WHERE j.stage=? AND j.state IN ('pending','running') AND j.due<=? AND j.lease<=?
              AND (j.stage NOT IN ('fast','deep','resolution','monitor_dossier') OR volume_selected(COALESCE(n.payload,j.payload))=1)
            ) SELECT * FROM jobs WHERE NOT ? OR fresh=1
            ORDER BY COALESCE(fresh,0) DESC, CASE WHEN fresh=1 THEN CASE WHEN ? AND lane=2 THEN -1 ELSE lane END ELSE 2 END,
            CASE WHEN COALESCE(json_extract(payload,'$.priority_until_epoch'),0)>? THEN 0 ELSE 1 END,
            CASE WHEN news_status='investigate_uncertain' THEN 2
            WHEN
            (lower(news_payload) LIKE '%acquisition%' OR lower(news_payload) LIKE '%order%' OR
             lower(news_payload) LIKE '%ppa%' OR lower(news_payload) LIKE '%financial results%' OR
             lower(news_payload) LIKE '%default%' OR lower(news_payload) LIKE '%insolvency%' OR
             lower(news_payload) LIKE '%ibc%' OR lower(news_payload) LIKE '%import alert%' OR
             lower(news_payload) LIKE '%cease%' OR lower(news_payload) LIKE '%capacity%' OR
             lower(news_payload) LIKE '%scheme%' OR lower(news_payload) LIKE '%repo rate%') THEN 0 ELSE 1 END,
            publication DESC,due,id LIMIT 1""",(recent_cutoff,stage,now,now,fresh_only,streak>=reserve-1,now)).fetchone()
        if not row:return None
        if stage in ('fast','deep','resolution'):
            streak=min(reserve-1,streak+1) if row['fresh'] and row['lane']<2 else 0
            db.execute('INSERT OR REPLACE INTO live_state VALUES(?,?)',('priority_streak:'+stage,store.encode(streak)))
        payload=json.loads(row['payload']);payload['started_at']=store.stamp()
        db.execute("UPDATE live_jobs SET state='running',lease=?,attempts=attempts+1,payload=? WHERE id=?",(now+900,store.encode(payload),row['id']))
        return dict(row)


def _finalize_router_calls(attempts, status, *, event_id=None, useful=None):
    try:
        RouterState(ROOT/'runtime/inference/gemini').finalize_attempts(
            attempts, status, event_id=event_id, useful=useful
        )
    except Exception:
        pass


def _is_engine2_shadow_candidate(event, analysis, decision):
    if analysis and (analysis.get('is_external_indirect') or event.get('provider') in (
        'pib', 'rbi', 'et_markets', 'bs_companies', 'bs_markets', 'livemint_markets', 'moneycontrol_reports'
    )):
        return True
    ev_t = (decision or {}).get('event_type')
    if ev_t in ('indirect_economic_catalyst', 'investigated_intelligence', 'material_corporate_development'):
        return True
    if analysis and (analysis.get('development') or {}).get('economic_development'):
        if ev_t not in ('order_win', 'order_cancellation', 'insider_transaction', 'sast_shareholding', 'promoter_pledge', 'proposed_promoter_sale_mps'):
            return True
    return False


def expire_stale_deep_jobs(path, *, max_age_hours=None):
    """Expire pending non-monitored deep jobs older than max_alert_age_hours so fresh filings are not starved."""
    hours = controls(path)['max_alert_age_hours'] if max_age_hours is None else max_age_hours
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
    with store.connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        cur = db.execute("""UPDATE live_jobs
            SET state='expired_stale', lease=0,
                reason='Expired pending deep job older than max_alert_age_hours without active monitored position'
            WHERE stage='deep' AND state='pending'
              AND event_id IN (
                SELECT n.id FROM live_news n
                LEFT JOIN monitor_positions p
                  ON p.company_key = json_extract(n.payload,'$.security_identity.company_key')
                 AND p.status IN ('long','short')
                WHERE p.company_key IS NULL
                  AND COALESCE(n.published_at, n.acquired_at) < ?
              )""", (cutoff,))
        return cur.rowcount


def finish(path,job,state,reason='',*,delay=0,payload=None):
    with store.connect(path) as db:
        previous=db.execute('SELECT payload FROM live_jobs WHERE id=?',(job['id'],)).fetchone()
        payload={**(json.loads(previous[0]) if previous else {}),**(payload or {}),'completed_at':store.stamp() if state=='completed' else None}
        db.execute('UPDATE live_jobs SET state=?,due=?,lease=0,reason=?,payload=? WHERE id=?',
            (state,time.time()+delay,reason,store.encode(payload),job['id']))


def checkpoint(path,job,phase,detail):
    with store.connect(path) as db:
        row=db.execute('SELECT payload FROM live_jobs WHERE id=?',(job['id'],)).fetchone()
        if not row:return
        payload=json.loads(row[0]);at=store.stamp();steps=payload.get('phase_history',[])
        if not steps or steps[-1]['phase']!=phase:steps.append({'phase':phase,'started_at':at,'detail':detail})
        payload.update(phase=phase,phase_detail=detail,phase_started_at=steps[-1]['started_at'],phase_history=steps[-20:])
        db.execute('UPDATE live_jobs SET payload=? WHERE id=?',(store.encode(payload),job['id']))


def factual_news(event,pack,settings):
    """Category-independent deterministic extraction from retained document pages."""
    return fast_facts.extract_fast_fact(event,pack,settings)


def level1_text(event,fact,assessment):
    text = importance.render(event,assessment,fact)
    # Optional, non-blocking DriftWatch 2.0 market-behaviour context (never blocks or invalidates fundamental alerts)
    try:
        from . import signal_correlation as sc
        ident = event.get('security_identity') or {}
        f_dir = sc._norm_fundamental_direction((assessment or {}).get('direction'), (assessment or {}).get('event_type'))
        enr = sc.enrich_fundamental_alert(ident.get('isin') or ident.get('company_key'), ident.get('ticker'), f_dir)
        if enr:
            tag = '⚠️ Conflicting market behaviour' if enr['conflict_warning'] else '📈 Aligned market behaviour'
            line = (
                f"\n\n<b>{tag} (DriftWatch 2.0)</b>\n"
                f"5d RVOL {enr['rvol_5d']}× · Latest {enr['latest_rvol']}× · "
                f"Drift {enr['price_drift_pct']:+.1f}% · Tech strength {enr['technical_signal_strength']:.2f}"
            )
            if len((text + line).encode('utf-16-le')) // 2 <= 3850:
                text = text + line
    except Exception:
        pass
    return text


def _semantic_alert_category(event_type):
    raw = (event_type or '').strip().lower()
    if not raw or raw == 'unclassified':
        return ''
    if raw in ('acquisition_disclosure', 'group_acquisition_update'):
        return 'acquisition'
    if raw in ('order_win', 'order_cancellation', 'contract_development'):
        return 'contract'
    if raw in ('earnings_update', 'financial_results'):
        return 'earnings'
    if raw in ('operational_restriction', 'monetary_penalty', 'minor_monetary_penalty'):
        return 'regulatory'
    if raw in ('insolvency_or_debt_event', 'business_closure_restructuring'):
        return 'restructuring_debt'
    return raw


_DEDUP_STOPWORDS = {
    'the', 'and', 'for', 'with', 'from', 'that', 'this', 'have', 'has', 'had', 'been', 'will', 'into',
    'about', 'under', 'their', 'limited', 'ltd', 'company', 'informed', 'exchange', 'regarding',
    'intimation', 'disclosure', 'regulation', 'sebi', 'subject', 'update', 'order', 'contract',
    'acquisition', 'xbrl', 'scheme', 'sale', 'disposal', 'corporate', 'filing', 'announcement',
    'india', 'indian', 'private', 'public', 'shares', 'equity', 'value', 'crore', 'crores', 'inr',
}


def _event_dedup_signature(news_payload, importance_decision, monitoring_notice, text):
    news = news_payload or {}
    imp = importance_decision or {}
    mon = monitoring_notice or {}
    combined = ' '.join(str(x or '') for x in (
        news.get('title'), news.get('description'), imp.get('what_happened'), text
    ))
    stage = mon.get('stage') or (news.get('catalyst') or {}).get('stage')
    if not stage:
        if re.search(r'\b(?:lowest bidder|l1 bidder|declared l1|emerged as l1)\b', combined, re.I) and not re.search(r'\b(?:letter of award|loa\b|awarded|contract signed)\b', combined, re.I):
            stage = 'lowest_bidder'
        elif re.search(r'\b(?:letter of award|loa\b|formal award|received.*award|contract signed)\b', combined, re.I):
            stage = 'awarded'
        elif re.search(r'\b(?:cancell|terminat)\w*\b', combined, re.I):
            stage = 'cancelled'
    ref = monitoring.lookup_project(combined)
    amounts = []
    fv = (news.get('fast_fact') or {}).get('order_value_cr')
    if isinstance(fv, (int, float)) and fv > 0:
        amounts.append(float(fv))
    for m in re.findall(r'(?:₹|INR|Rs\.?)\s*([\d,]+(?:\.\d+)?)\s*(?:crores?|cr)\b', combined, re.I):
        try:
            v = float(m.replace(',', ''))
            if v > 0:
                amounts.append(v)
        except ValueError:
            pass
    amount = amounts[0] if amounts else None
    tokens = {
        tok for tok in re.findall(r'[a-z0-9]{4,}', combined.lower())
        if tok not in _DEDUP_STOPWORDS and not tok.isdigit()
    }
    return {'stage': stage, 'ref': ref, 'amount': amount, 'tokens': tokens}


def _is_same_economic_event(sig_new, sig_prev):
    # Preserve catalyst-stage transitions (e.g., L1 lowest_bidder -> awarded).
    if sig_new['stage'] and sig_prev['stage'] and sig_new['stage'] != sig_prev['stage']:
        return False
    # Preserve genuinely different project/tender references.
    if sig_new['ref'] and sig_prev['ref']:
        return sig_new['ref'] == sig_prev['ref']
    # Preserve genuinely different disclosed INR contract/deal values (>2% difference).
    if sig_new['amount'] and sig_prev['amount']:
        hi = max(sig_new['amount'], sig_prev['amount'])
        lo = min(sig_new['amount'], sig_prev['amount'])
        if (hi - lo) / hi > 0.02:
            return False
        return True
    # Otherwise require positive event-content overlap (e.g., PDF + companion XBRL or NSE + BSE dual filing).
    a, b = sig_new['tokens'], sig_prev['tokens']
    if not a or not b:
        return False
    shared = a & b
    overlap = len(shared) / max(1, min(len(a), len(b)))
    return len(shared) >= 2 and overlap >= 0.30


def enqueue_alert(path,event_id,level,text,*,source=None,assessment_id=None,dedupe_key=None,importance_decision=None,monitoring_notice=None,commodity_notice=None,capacity_notice=None,canonical_id=None,focus_notice=None):
    if level not in (0,1,2):raise ValueError('Predictive alerts cannot be enqueued')
    if level==0:
        text=re.sub(r'\bSignalDesk \? ','SignalDesk — ',text)
    key=store.fingerprint([dedupe_key or event_id,level])
    if len(text.encode('utf-16-le'))//2>3900:raise ValueError('Alert too long; rendered HTML cannot be truncated')
    payload={'text':text,'source':source,'assessment_id':assessment_id,'probability':None,
        'parse_mode':'HTML' if level else None,'importance':importance_decision,'monitoring_notice':monitoring_notice}
    if canonical_id:
        payload['canonical_id']=canonical_id
    if commodity_notice:
        payload['commodity_notice']=commodity_notice
    if capacity_notice:
        payload['capacity_notice']=capacity_notice
    if focus_notice:
        payload['focus_notice']=focus_notice
    from .notification_policy import suppression_reason
    notification_hold=suppression_reason(payload,level)
    if notification_hold:payload['notification_suppression_reason']=notification_hold
    with store.connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        if level==1 and canonical_id:
            ce_prior=db.execute("SELECT id FROM live_alerts WHERE level=1 AND json_extract(payload,'$.canonical_id')=? AND state IN ('sent','pending','retry','sending','delivery_unknown') LIMIT 1",(canonical_id,)).fetchone()
            if ce_prior:return ce_prior['id']
        if level==2:
            prior=db.execute("SELECT id,payload FROM live_alerts WHERE (event_id=? OR (? IS NOT NULL AND json_extract(payload,'$.canonical_id')=?)) AND level=1 AND state IN ('sent','pending','retry','sending','delivery_unknown') LIMIT 1",(event_id,canonical_id,canonical_id)).fetchone()
            if prior:
                old=json.loads(prior['payload']).get('importance') or {};new=importance_decision or {}
                old_sources={x.get('source_id') for x in old.get('evidence',[]) if x.get('source_id')}
                new_sources={x.get('source_id') for x in new.get('evidence',[]) if x.get('source_id')}
                old_revenue=(old.get('financial_context') or {}).get('annual_revenue_cr')
                new_revenue=(new.get('financial_context') or {}).get('annual_revenue_cr')
                has_new_contradiction=bool(new.get('filing_contradictions') and not old.get('filing_contradictions'))
                has_new_mat=bool(new.get('financial_materiality') in ('high','moderate') and old.get('financial_materiality') not in ('high','moderate'))
                if not (new_sources-old_sources) and not (new_revenue and new_revenue!=old_revenue) and not has_new_contradiction and not has_new_mat:
                    return prior['id']
        if dedupe_key and not focus_notice:
            previous=db.execute("SELECT a.id FROM live_alerts a JOIN live_news n ON n.id=a.event_id WHERE a.level=? AND a.state IN ('sent','pending','retry','sending','delivery_unknown') AND json_extract(n.payload,'$.source_sha256')=? LIMIT 1",(level,dedupe_key)).fetchone()
            if previous:return previous['id']
        cur_news=None
        if level in (1,2) and not commodity_notice and not capacity_notice and not focus_notice and (monitoring_notice or {}).get('kind') not in ('reminder','commodity_reminder'):
            news_row=db.execute('SELECT payload FROM live_news WHERE id=?',(event_id,)).fetchone()
            cur_news=json.loads(news_row[0]) if news_row else {}
            issuer_key=((importance_decision or {}).get('issuer') or {}).get('company_key') or (cur_news.get('security_identity') or {}).get('company_key')
            sem_cat=_semantic_alert_category((importance_decision or {}).get('event_type'))
            if issuer_key and sem_cat:
                cur_sig=_event_dedup_signature(cur_news,importance_decision,monitoring_notice,text)
                cutoff=(datetime.now(timezone.utc)-timedelta(hours=6)).isoformat()
                recent=db.execute("""SELECT a.id, a.payload, n.payload AS news_payload
                    FROM live_alerts a LEFT JOIN live_news n ON n.id=a.event_id
                    WHERE a.level IN (1,2) AND a.state IN ('sent','pending','retry','sending','delivery_unknown')
                      AND a.created_at>=?""",(cutoff,)).fetchall()
                for prev in recent:
                    prev_payload=json.loads(prev['payload'])
                    if prev_payload.get('commodity_notice') or prev_payload.get('capacity_notice') or prev_payload.get('focus_notice'):
                        continue
                    prev_news=json.loads(prev['news_payload']) if prev['news_payload'] else {}
                    prev_imp=prev_payload.get('importance') or {}
                    prev_key=(prev_imp.get('issuer') or {}).get('company_key') or (prev_news.get('security_identity') or {}).get('company_key')
                    if prev_key==issuer_key and _semantic_alert_category(prev_imp.get('event_type'))==sem_cat:
                        prev_sig=_event_dedup_signature(prev_news,prev_imp,prev_payload.get('monitoring_notice'),prev_payload.get('text',''))
                        if _is_same_economic_event(cur_sig,prev_sig):
                            return prev['id']
        inserted=db.execute('INSERT OR IGNORE INTO live_alerts VALUES(?,?,?,?,?,?,?,?)',
            (key,event_id,level,'held_internal_market_trigger' if notification_hold else 'pending',time.time(),0,store.stamp(),store.encode(payload))).rowcount
        if inserted and level in (1,2) and not notification_hold and not focus_notice and not commodity_notice and not capacity_notice:
            try:
                if cur_news is None:
                    news_row=db.execute('SELECT payload FROM live_news WHERE id=?',(event_id,)).fetchone()
                    cur_news=json.loads(news_row[0]) if news_row else {'id':event_id}
                stocks_in_focus.register_from_alert(
                    db, cur_news, importance_decision=importance_decision, fact=cur_news.get('fast_fact'),
                    source_url=source, text=text, commodity_notice=commodity_notice,
                    capacity_notice=capacity_notice, monitoring_notice=monitoring_notice,
                )
            except Exception:
                pass
    return key


def telegram_destination(channel='equities'):
    """Resolve destination chat_id and optional topic message_thread_id using the same Telegram bot."""
    default_chat = os.getenv('TELEGRAM_CHAT_ID')
    if channel == 'commodities':
        chat = os.getenv('TELEGRAM_COMMODITIES_CHAT_ID') or default_chat
        thread = os.getenv('TELEGRAM_COMMODITIES_THREAD_ID')
    elif channel == 'system':
        chat = os.getenv('TELEGRAM_SYSTEM_CHAT_ID') or default_chat
        thread = os.getenv('TELEGRAM_SYSTEM_THREAD_ID')
    else:
        chat = os.getenv('TELEGRAM_EQUITIES_CHAT_ID') or default_chat
        thread = os.getenv('TELEGRAM_EQUITIES_THREAD_ID')
    thread_id = int(thread) if (thread and str(thread).strip().isdigit()) else None
    return chat, thread_id


def telegram_send(text, parse_mode=None, *, channel='equities'):
    token = os.getenv('TELEGRAM_BOT_TOKEN')
    chat, thread_id = telegram_destination(channel)
    if not token or not chat:return {'status':'configuration_missing','channel':channel}
    # Never return Telegram response bodies, request URLs, token or chat identity.
    try:
        fields={'chat_id':chat,'text':text,'disable_web_page_preview':'true'}
        if thread_id is not None:fields['message_thread_id']=str(thread_id)
        if parse_mode:fields['parse_mode']=parse_mode
        req=Request('https://api.telegram.org/bot'+token+'/sendMessage',data=urlencode(fields).encode())
        with urlopen(req,timeout=20) as response:value=json.load(response)
        if value.get('ok'):return {'status':'sent','message_id':value['result']['message_id'],'channel':channel,
                                   'topic_id':thread_id,'telegram_sent_epoch':value['result'].get('date')}
        return {'status':'permanent_failure','http_status':value.get('error_code'),'channel':channel}
    except HTTPError as exc:
        retry=60
        try:retry=int(json.load(exc).get('parameters',{}).get('retry_after',60))
        except Exception:pass
        return {'status':'retry' if exc.code==429 else 'permanent_failure' if exc.code in (400,401,403,404) else 'delivery_unknown',
            'http_status':exc.code,'retry_after':max(30,retry),'channel':channel}
    except Exception:
        # Telegram has no sendMessage idempotency key. A timeout may have sent it:
        # retain for inspection instead of automatically duplicating the message.
        return {'status':'delivery_unknown','reason':'Transport failure; receipt unknown. No automatic resend.','channel':channel}


def dynamic_critical_reserve(path):
    """Scale scarce-model critical reserve dynamically from live equity/MCX positions and urgent exposure."""
    try:
        with store.connect(path, readonly=True) as db:
            pos_rows = db.execute(
                "SELECT company_key, status, payload FROM monitor_positions WHERE status IN ('long','short')"
            ).fetchall()
            tracked_catalysts = db.execute(
                "SELECT COUNT(*) FROM monitor_catalysts WHERE status IN ('pending','confirmed') AND json_extract(payload,'$.tracked')=1"
            ).fetchone()[0]
            position_jobs_waiting = db.execute("""SELECT COUNT(*) FROM live_jobs j
                JOIN live_news n ON n.id=j.event_id
                JOIN monitor_positions p ON p.company_key=json_extract(n.payload,'$.security_identity.company_key')
                WHERE j.stage IN ('fast','deep','resolution') AND j.state='pending' AND j.due<=?
                  AND p.status IN ('long','short')""", (time.time(),)).fetchone()[0]
        active_positions = len(pos_rows)
        held_commodities = {
            (json.loads(r['payload']).get('commodity_contract') or {}).get('asset')
            for r in pos_rows if r['payload']
        } - {None}
        urgent_commodity_risk = False
        if held_commodities:
            try:
                for item in commodity_alerts.assess():
                    if item.get('fresh') and item.get('asset') in held_commodities and item.get('importance') in ('high', 'watch'):
                        urgent_commodity_risk = True
                        break
            except Exception:
                pass
        if (active_positions > 0 and (position_jobs_waiting > 0 or urgent_commodity_risk)):
            return 0.40, 'active_position_urgent_exposure'
        if active_positions > 0:
            return min(0.30, 0.15 + 0.05 * min(active_positions, 3)), 'active_positions_held'
        if tracked_catalysts > 0:
            return 0.15, 'tracked_catalysts_pending'
        return 0.05, 'baseline_breaking_floor'
    except Exception:
        return 0.15, 'fallback_default'


_CAPACITY_CACHE = {'at': 0.0, 'val': None}
_IMP_DECISIONS_CACHE = {'at': 0.0, 'val': None}


def capacity(*, max_age=20.0):
    now = time.monotonic()
    if _CAPACITY_CACHE['val'] is not None and (now - _CAPACITY_CACHE['at']) < max_age:
        return _CAPACITY_CACHE['val']
    val = RouterState(ROOT/'runtime/inference/gemini').availability()
    _CAPACITY_CACHE['at'] = now
    _CAPACITY_CACHE['val'] = val
    return val


class LivePaper:
    def __init__(self,*,path=None,research_path=None):
        self.path=Path(path or ROOT/'runtime/live-paper.sqlite3');self.research_path=Path(research_path or bi.DB)
        self.memory_path=(ROOT/'runtime/intelligence-memory.sqlite3' if path is None
                          else self.path.parent/'intelligence-memory.sqlite3')
        initialize(self.path)
        if operating_focus.equities_enabled():
            screening.initialize(self.research_path)
            with store.connect(self.research_path) as db:db.execute('CREATE TABLE IF NOT EXISTS research_intraday_prices(batch TEXT,symbol TEXT,timestamp TEXT,payload TEXT,PRIMARY KEY(batch,symbol,timestamp))')
        self.stop_event=threading.Event();self.threads=[];self.lock_handle=None
        self.worker_guard=threading.RLock();self.worker_threads={};self.worker_stops={};self.worker_recovery={};self.source_threads={}
        self.authorized_delivery_ids=set()
        self.followups=alert_followup.Observer(self.path)

    def start(self):
        # Exactly one service may own this live database, including across restarts.
        h=(self.path.parent/(self.path.name+'.lock')).open('a+b');h.write(b'0');h.flush();h.seek(0)
        try:
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(h.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(h.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:
            h.close();raise RuntimeError('Another live-paper service owns the database')
        self.lock_handle=h
        if operating_focus.commodities_enabled():
            commodity_news.initialize(commodity.DB)
            commodity_outlook.initialize(commodity.DB)
        with store.connect(self.path) as db:
            # Prior owner is gone; release its unfinished research leases, never
            # resend a Telegram message whose delivery may have completed.
            db.execute("UPDATE live_jobs SET state='pending',lease=0 WHERE state='running'")
            db.execute("""INSERT INTO live_delivery_log(alert_id,at,status,payload)
                SELECT id,?,'delivery_unknown','{"reason":"Interrupted send. Receipt unknown. Automatic replay disabled."}'
                FROM live_alerts WHERE state='sending'""",(store.stamp(),))
            db.execute("UPDATE live_alerts SET state='delivery_unknown' WHERE state='sending'")
        if operating_focus.equities_enabled():
            from . import product
            product.initialize()
            try:
                stocks_in_focus.sync_from_recent_alerts(self.path)
            except Exception:
                pass
        self.worker_specs={
            'collectors':(self.collect,5), 'commodity':(self.collect_commodity,5),
            'commodity_crude':(self.collect_commodity_crude,5), 'commodity_context':(self.collect_commodity_context,60),
            'fast':(self.fast,0.5), 'fast2':(self.fast,1), 'research':(self.deep,2), 'research2':(self.deep,3),
            'qualification':(self.qualify,90), 'market':(self.market,30), 'delivery':(self.deliver,1),
            'maintenance':(self.maintain,60), 'telegram_commands':(self.poll_monitor_commands,8),
            'model_capacity':(self.check_model_capacity,30),
            'personal_monitoring':(self.monitor_tick,20),
            'commodity_positions':(self.collect_commodity_positions,60),
            'outcome_prices':(self.collect_outcome_prices,120),
            'alert_followups':(self.observe_sent_alerts,15),
            'commodity_outcomes':(self.observe_commodity_outcomes,60),
            'driftwatch_engine':(self.run_driftwatch_engine,300),
            'commodity_technical_fast':(self.run_commodity_technical_fast,15),
            'focus_watch':(self.watch_focus_stocks,45),
            'storage_housekeeping':(self.storage_housekeeping,3600),
        }
        # Two bounded news lanes replace one thread per feed. Official breaking
        # feeds remain independent of slower regular publisher polling.
        self.worker_specs['commodity_news_priority']=(self.collect_priority_commodity_news,30)
        self.worker_specs['commodity_news_regular']=(self.collect_regular_commodity_news,60)
        focus=operating_focus.mode()
        if focus=='commodities_only':
            keep = {'commodity', 'commodity_crude', 'commodity_context', 'delivery',
                    'alert_followups', 'model_capacity', 'commodity_outcomes','storage_housekeeping'}
            self.worker_specs = {name: spec for name, spec in self.worker_specs.items()
                                 if name in keep or name.startswith('commodity_news_')}
            self.worker_specs['commodity_quotes'] = (self.collect_commodity_quotes, 30)
        elif focus=='equities_only' and volume_shockers.enabled():
            # Equity shortlisting is independent of fundamental commodity research.
            self.volume_scanner = volume_shockers.Scanner()
            keep = {'collectors','fast','research','delivery','model_capacity','alert_followups',
                    'market','maintenance','outcome_prices','focus_watch','storage_housekeeping'}
            self.worker_specs = {k:v for k,v in self.worker_specs.items() if k in keep}
            self.worker_specs['volume_shockers'] = (self.scan_volume_shortlist, 5)
            from . import volume_research
            self.worker_specs['shortlist_research'] = (lambda: volume_research.tick(self.research_path), 15)
        elif focus=='equities_only':
            self.worker_specs = {k:v for k,v in self.worker_specs.items()
                                 if not k.startswith('commodity') and k not in ('fast2','research2')}
        elif focus=='unified':
            # One fast/deep lane on a 2 GB host (fast runs every 0.5s); live source loops remain independent.
            keep={'collectors','fast','research','market','delivery','maintenance',
                  'model_capacity','outcome_prices','alert_followups','focus_watch','storage_housekeeping','commodity',
                  'commodity_crude','commodity_context','commodity_outcomes'}
            self.worker_specs={k:v for k,v in self.worker_specs.items()
                               if k in keep or k.startswith('commodity_news_')}
            self.worker_specs['commodity_quotes']=(self.collect_commodity_quotes,30)
            if volume_shockers.enabled():
                self.volume_scanner=volume_shockers.Scanner()
                self.worker_specs['volume_shockers']=(self.scan_volume_shortlist,30)
        else:
            self.worker_specs={}
        if self.worker_specs:
            from . import independent_intelligence
            self.worker_specs['market_discovery']=(lambda: independent_intelligence.discover(self),30)
            self.worker_specs['independent_research']=(lambda: independent_intelligence.investigate_one(self),30)
            if operating_focus.equities_enabled():
                from . import institutional_sources
                self.worker_specs['institutional_sources']=(lambda: institutional_sources.collect(self),60)
        for name in self.worker_specs:self.start_worker(name)
        monitor=threading.Thread(target=self.supervise_workers,name='signaldesk-worker-supervisor',daemon=True)
        self.threads.append(monitor);monitor.start()

    def start_worker(self,name):
        with self.worker_guard:
            self.threads=[t for t in self.threads if t.is_alive()]
            if self.stop_event.is_set() or (self.worker_threads.get(name) and self.worker_threads[name].is_alive()):return
            event=threading.Event();self.worker_stops[name]=event
            fn,delay=self.worker_specs[name]
            thread=threading.Thread(target=self.loop,args=(name,fn,delay,event),name='signaldesk-live-'+name,daemon=True)
            self.worker_threads[name]=thread;self.threads.append(thread);thread.start()

    def recycle_worker(self,name):
        if name not in self.worker_specs:raise ValueError('Unknown worker')
        with self.worker_guard:self.worker_stops[name].set()
        return {'worker':name,'action':'graceful_worker_exit_requested','persistent_controls_changed':False}

    def supervise_workers(self):
        while not self.stop_event.wait(2):
            try:
                with self.worker_guard:
                    for name,thread in list(self.worker_threads.items()):
                        if thread.is_alive():continue
                        now=time.time();state=self.worker_recovery.setdefault(name,{'exits':[],'next_retry':0})
                        state['exits']=[t for t in state['exits'] if now-t<600]
                        if not state['next_retry']:
                            state['next_retry']=now+(600 if len(state['exits'])>=5 else min(60,2**len(state['exits'])))
                            put(self.path,'worker_recovery:'+name,{'state':'waiting_to_restart','next_retry':state['next_retry'],'exits_in_10_minutes':len(state['exits'])})
                        elif now>=state['next_retry']:
                            state['exits'].append(now);state['next_retry']=0
                            self.start_worker(name)
                            put(self.path,'worker_recovery:'+name,{'state':'restarted','at':store.stamp(),'exits_in_10_minutes':len(state['exits'])})
            except Exception as exc:
                try:put(self.path,'worker_supervisor',{'state':'recovering','error':type(exc).__name__,'at':store.stamp()})
                except Exception:pass

    def stop(self):
        self.stop_event.set()
        for t in self.threads:t.join(timeout=1)
        put(self.path,'service',{'state':'stopping','at':store.stamp()})

    def loop(self,name,fn,delay,worker_stop=None):
        stagger = {
            'commodity_technical_fast': 4, 'commodity_context': 14, 'market': 22,
            'driftwatch_engine': 34, 'maintenance': 46, 'outcome_prices': 54, 'qualification': 62,
        }.get(name, 0)
        if stagger:
            self.stop_event.wait(stagger)
        while not self.stop_event.is_set() and not (worker_stop and worker_stop.is_set()):
            try:
                put(self.path,'worker:'+name,{'status':'running','heartbeat_at':store.stamp()})
                if name=='research':
                    settings=controls(self.path);policy=ROOT/'runtime/inference/gemini/live-priority.json'
                    policy.parent.mkdir(parents=True,exist_ok=True);temporary=policy.with_suffix('.tmp')
                    crit_frac,crit_reason=dynamic_critical_reserve(self.path)
                    temporary.write_text(json.dumps({'reserve_fraction':settings['live_capacity_reserve_fraction'],
                        'critical_reserve_fraction':crit_frac,'critical_reserve_reason':crit_reason,
                        'expires_at':time.time()+180 if settings['research'] else 0}),encoding='utf-8');temporary.replace(policy)
                fn()
            except Exception as exc:
                try:put(self.path,'worker:'+name,{'status':'error','error':type(exc).__name__,
                    'error_detail':str(exc)[:240] if isinstance(exc,sqlite3.Error) else None,'heartbeat_at':store.stamp()})
                except Exception:pass  # Retry after a database outage rather than losing the worker.
            # Short waits let a single worker exit without interrupting another
            # component or losing its in-flight provider response/receipt.
            deadline=time.monotonic()+delay
            while not self.stop_event.is_set() and not (worker_stop and worker_stop.is_set()) and time.monotonic()<deadline:
                self.stop_event.wait(min(.5,max(0,deadline-time.monotonic())))

    def collect(self):
        if not controls(self.path)['collectors']:return
        for provider in SOURCES:
            previous=self.source_threads.get(provider)
            if previous and previous.is_alive():continue
            if get(self.path,'source:'+provider,{}).get('next_attempt_epoch',0)>time.time():continue
            thread=threading.Thread(target=self.collect_source_guarded,args=(provider,),name='signaldesk-source-'+provider,daemon=True)
            self.source_threads[provider]=thread;thread.start()

    def collect_commodity(self):
        if controls(self.path)['collectors'] and commodity.status(commodity.DB).get('next_poll_epoch',0)<=time.time():
            commodity.refresh(commodity.DB,on_release=lambda:self.queue_commodity_alerts(inventory_only=True))

    def observe_sent_alerts(self):
        if controls(self.path)['historical']:
            self.followups.tick()

    def observe_commodity_outcomes(self):
        if controls(self.path)['historical']:
            commodity_outcomes.tick(commodity.DB)
            state=get(self.path,'commodity_memory_sync',{})
            if state.get('next_check_epoch',0)<=time.time():
                try:
                    from .memory_sync import sync_commodity
                    result=sync_commodity(self.memory_path,commodity.DB,limit=500)
                    put(self.path,'commodity_memory_sync',{**result,'status':'completed',
                        'at':store.stamp(),'next_check_epoch':time.time()+900})
                except Exception as exc:
                    put(self.path,'commodity_memory_sync',{'status':'failed','error_category':type(exc).__name__,
                        'at':store.stamp(),'next_check_epoch':time.time()+900})

    def collect_commodity_crude(self):
        if (controls(self.path)['collectors']
                and commodity_sources.source_state(commodity.DB,'crude_oil').get('next_poll_epoch',0)<=time.time()
                and commodity_sources.refresh_crude(commodity.DB)):
            self.queue_commodity_alerts(inventory_only=True)

    def collect_commodity_quotes(self):
        if controls(self.path)['collectors']:
            commodity_market.refresh_benchmark_quotes(commodity.DB)

    def collect_commodity_context(self):
        settings=controls(self.path)
        if not settings['collectors']:
            return
        commodity_sources.refresh_context(commodity.DB,include_crude=False,on_alert_sources=self.queue_commodity_alerts)
        if settings['historical']:
            commodity_market.refresh()

    def collect_commodity_news(self, name):
        if (controls(self.path)['collectors']
                and commodity_sources.source_state(commodity.DB,'news_'+name).get('next_poll_epoch',0)<=time.time()
                and commodity_news.refresh_source(commodity.DB,name)):
            self.queue_commodity_alerts()

    def collect_priority_commodity_news(self):
        for name in ('ofac','nhc'):
            self.collect_commodity_news(name)

    def collect_regular_commodity_news(self):
        for name in commodity_news.FEEDS:
            if name not in ('ofac','nhc'):
                self.collect_commodity_news(name)

    def scan_volume_shortlist(self):
        if not controls(self.path)['collectors']:return
        self.volume_scanner.tick()
        monitoring.refresh_position_quotes(self.path,self.volume_scanner.request_client)

    def watch_focus_stocks(self):
        if not controls(self.path)['collectors']:
            return
        stocks_in_focus.watch_tick(self.path)

    def run_driftwatch_engine(self):
        """Independent DriftWatch 2.0 EQUITY worker: separate queue/state/recovery; never blocks SignalDesk or Commodities.

        - During NSE market hours (09:20–15:25 IST on NSE trading days): runs live 2-stage intraday
          quote sweep + closed-candle 5m/15m/1h/1d analysis across the >600 Cr NSE universe, with
          persistent Signal Episode Lifecycle (zero spam), shadow Market Structure logging, and
          selective Telegram alerts (capped at max 5 equity technical alerts/day).
        - Every 30 min (including post-close): refreshes official NSE Bhavcopy 5d/14d abnormal-volume scan.
        """
        import subprocess, sys
        from html import escape
        from zoneinfo import ZoneInfo
        from . import market_schedule
        if operation.snapshot(self.path)['intent']['mode'] != 'RUNNING':
            return
        state = get(self.path, 'driftwatch_engine', {})
        now_dt = datetime.now(timezone.utc)
        now_t = time.time()
        dw_root = ROOT / '2.0'
        if not (dw_root / 'driftwatch' / 'volume_surge.py').exists():
            put(self.path, 'driftwatch_engine', {**state, 'status': 'not_installed', 'checked_at': store.stamp()})
            return
        settings = controls(self.path)
        scan_error = None

        # 1. Live Intraday NSE Equity DriftWatch Scan during market hours (09:20–15:25 IST)
        local_ist = now_dt.astimezone(ZoneInfo('Asia/Kolkata'))
        nse_intraday_open = (
            settings['collectors']
            and market_schedule.is_nse_trading_day(local_ist.date())
            and (9, 20) <= (local_ist.hour, local_ist.minute) <= (15, 25)
        )
        last_intraday = float(state.get('last_intraday_epoch') or 0.0)
        intraday_summary = state.get('intraday') or {}
        if nse_intraday_open and (now_t - last_intraday >= 270.0) and (dw_root / 'driftwatch' / 'equity_technical.py').exists():
            try:
                if str(dw_root) not in sys.path:
                    sys.path.append(str(dw_root))
                from driftwatch import equity_technical as eq_tech
                from . import signal_correlation as sc
                # Gather priority tickers: active equity positions + fresh SignalDesk fundamental catalysts
                prio: set[str] = set()
                try:
                    with store.connect(self.path, readonly=True) as db:
                        for row in db.execute("SELECT payload FROM monitor_positions WHERE status IN ('long','short')").fetchall():
                            p = json.loads(row[0])
                            if not p.get('commodity_contract') and p.get('ticker'):
                                prio.add(str(p['ticker']).upper())
                except Exception:
                    pass
                funds = sc.load_active_fundamentals(live_db=self.path)
                for fv in funds.values():
                    if fv.get('ticker'):
                        prio.add(str(fv['ticker']).upper())

                eq_rep = eq_tech.scan_nse_equities(max_deep=10, priority_tickers=prio, now=now_dt)
                last_intraday = now_t
                enqueued_eq = 0

                # Daily cap for standalone equity technical alerts (max 5/day so fundamentals/commodities never starve)
                day_start_utc = local_ist.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc).isoformat()
                with store.connect(self.path, readonly=True) as db:
                    eq_sent_today = db.execute(
                        """SELECT COUNT(*) FROM live_alerts
                           WHERE created_at >= ? AND json_extract(payload, '$.equity_driftwatch.engine') = 'driftwatch_equity_intraday'""",
                        (day_start_utc,),
                    ).fetchone()[0]

                eq_tech_cap = int(settings.get('equity_technical_daily_limit', 4))
                fund_by_ticker = {str(v.get('ticker') or '').upper(): v for v in funds.values() if v.get('ticker')}
                for item in (eq_rep.get('items') or []):
                    if not item.get('qualifies_for_alert'):
                        continue
                    if not (settings['telegram'] and settings['level2']):
                        continue
                    is_prio_stock = item['ticker'] in prio
                    if eq_sent_today + enqueued_eq >= eq_tech_cap and not is_prio_stock:
                        continue
                    ep = item.get('episode') or {}
                    t_dir = item.get('technical_direction') or 'neutral'
                    from driftwatch import signal_episodes as _se_eq
                    eq_timing = _se_eq.classify_signal_timing(item.get('ltp'), ep.get('level'), t_dir, item.get('atr_14'))
                    if eq_timing['stage'] == 'extended_move' and not is_prio_stock:
                        continue
                    is_bull = t_dir in ('breakout_up', 'bullish_drift')
                    badge = '🟢' if is_bull else '🔴'
                    fv = fund_by_ticker.get(item['ticker'])
                    if fv:
                        f_dir = fv.get('fundamental_direction') or 'undetermined'
                        if (is_bull and f_dir == 'potentially_positive') or ((not is_bull) and f_dir == 'potentially_negative'):
                            rel_kind = 'agreement'
                            hdr = '<b>SignalDesk + DriftWatch · Confirmed Combined Stock Assessment</b>'
                            sub = '<i>Closed-candle confirmation · Signals AGREE</i>'
                        elif (is_bull and f_dir == 'potentially_negative') or ((not is_bull) and f_dir == 'potentially_positive'):
                            rel_kind = 'conflict'
                            hdr = '<b>SignalDesk + DriftWatch · Confirmed Combined Stock Assessment</b>'
                            sub = '<i>Closed-candle confirmation · Signals CONFLICT — do not inflate confidence</i>'
                        else:
                            rel_kind = 'technical_only'
                            hdr = '<b>DriftWatch 2.0 · Confirmed Stock Signal</b>'
                            sub = '<i>Closed-candle lifecycle alert · Independent of fundamentals</i>'
                    else:
                        rel_kind = 'technical_only'
                        hdr = '<b>DriftWatch 2.0 · Confirmed Stock Signal</b>'
                        sub = '<i>Closed-candle lifecycle alert · Independent of fundamentals</i>'

                    mtf = item.get('mtf_structure') or {}
                    headline = mtf.get('headline') or t_dir.replace('_', ' ').title()
                    agree_tag = (mtf.get('agreement') or 'neutral').replace('_', ' ')
                    tf_lines = []
                    for tf_k, tf_lbl in (('1d', 'Daily'), ('1h', '1 hour'), ('15m', '15 minutes'), ('5m', '5 minutes')):
                        tf_st = (mtf.get('by_timeframe') or {}).get(tf_k)
                        if tf_st:
                            tf_lines.append(f"• {tf_lbl}: {escape(str(tf_st))}")
                    tf_block = '\n'.join(tf_lines) or '• Closed intraday breakout/drift structure detected.'
                    interp = escape(mtf.get('interpretation') or 'Closed-candle abnormal volume and price drift observed.')
                    rvol_s = f"{item['intraday_rvol']:.2f}×" if item.get('intraday_rvol') else 'N/A'
                    mcap_s = f"₹{item['market_cap_crore']:,.0f} Cr ({item.get('cap_category') or 'NSE'})"
                    lvl_s = f"₹{ep['level']:,.2f} ({ep.get('timeframe') or '5m'})" if ep.get('level') else 'Intraday drift'
                    rel_note = (
                        f"Fundamental alignment: {rel_kind.replace('_', ' ')} ({escape(str(fv.get('headline') or '')[:90])})"
                        if fv else 'No established recent fundamental catalyst in SignalDesk (unexplained market activity).'
                    )
                    text = (
                        f"{hdr}\n{sub}\n\n"
                        f"{badge} <b>{escape(item['name'])} | {escape(item['ticker'])}</b> — {escape(headline)}\n"
                        f"NSE: <b>₹{item['ltp']:,.2f}</b> ({item['day_pct']:+.2f}%) · Pace RVOL: <b>{rvol_s}</b> · Turnover: ₹{item.get('today_turnover_cr', 0):,.1f} Cr\n"
                        f"Market cap: {mcap_s} · Key level: {lvl_s}\n"
                        f"Signal timing: <b>{escape(eq_timing['label'])}</b> ({escape(eq_timing['summary'])})\n"
                        f"Technical strength: {item['technical_strength']:.2f} / 1.00 ({agree_tag})\n\n"
                        f"<b>Timeframe structure</b>\n{tf_block}\n\n"
                        f"<b>Interpretation</b>\n{interp}\n\n"
                        f"<b>Cross-engine context</b>\n{rel_note}\n"
                        f"<i>Technical observation · Market prediction unvalidated</i>"
                    )
                    alert_key = store.fingerprint(['dw_eq', item['ticker'], ep.get('episode_id') or item.get('observation_time'), ep.get('action')])
                    stored_alert_id = enqueue_alert(
                        self.path, alert_key, 2, text,
                        source=f"https://www.nseindia.com/get-quotes/equity?symbol={item['ticker']}",
                        importance_decision={
                            'version': importance.VERSION, 'decision': 'deliver',
                            'direction': 'potentially_positive' if is_bull else 'potentially_negative',
                            'preference': settings['alert_preference'],
                            'reason': f"DriftWatch 2.0 closed-candle stock signal ({ep.get('action')})",
                        },
                        monitoring_notice={'kind': 'equity_driftwatch', 'ticker': item['ticker'], 'expires_epoch': now_t + 6 * 3600},
                    )
                    with store.connect(self.path) as db:
                        row_a = db.execute('SELECT payload FROM live_alerts WHERE id=?', (stored_alert_id,)).fetchone()
                        if row_a:
                            ap = json.loads(row_a[0])
                            ap['equity_driftwatch'] = {
                                'engine': 'driftwatch_equity_intraday',
                                'ticker': item['ticker'],
                                'episode_id': ep.get('episode_id'),
                                'as_of': item.get('observation_time') or now_dt.isoformat(),
                            }
                            db.execute('UPDATE live_alerts SET payload=? WHERE id=?', (store.encode(ap), stored_alert_id))
                    enqueued_eq += 1

                intraday_summary = {
                    'scanned_at': eq_rep.get('scanned_at'),
                    'elapsed_seconds': eq_rep.get('elapsed_seconds'),
                    'quotes_acquired': (eq_rep.get('sweep') or {}).get('quotes_acquired', 0),
                    'abnormal_movers': (eq_rep.get('sweep') or {}).get('abnormal_movers_count', 0),
                    'deep_analyzed': eq_rep.get('deep_analyzed_count', 0),
                    'qualifying_alerts': eq_rep.get('qualifying_alerts_count', 0),
                    'enqueued_last_tick': enqueued_eq,
                }
            except Exception as exc:
                scan_error = f'intraday:{type(exc).__name__}: {str(exc)[:140]}'

        # 2. Refresh official NSE Bhavcopy volume-surge scan every 30 min (cached offline re-run <3s; 0 SmartAPI quota)
        last_scan = float(state.get('last_scan_epoch') or 0.0)
        if now_t - last_scan >= 1800.0:
            t0 = time.perf_counter()
            try:
                res = subprocess.run(
                    [sys.executable, 'app.py', 'volume-scan', '--top', '100'],
                    cwd=dw_root,
                    capture_output=True,
                    text=True,
                    timeout=180,
                )
                if res.returncode == 0:
                    last_scan = now_t
                else:
                    scan_error = scan_error or (res.stderr or res.stdout or 'volume-scan failed')[-200:]
            except Exception as exc:
                scan_error = scan_error or f'{type(exc).__name__}: {exc}'
            state['last_scan_seconds'] = round(time.perf_counter() - t0, 2)

        # 3. Sync non-blocking SignalDesk <-> DriftWatch 2.0 EQUITY correlations (commodities run in commodity_technical_fast!)
        corr_summary = None
        try:
            from . import signal_correlation as sc
            corr = sc.sync_correlations(live_db=self.path)
            corr_summary = {
                'synced_at': corr['synced_at'],
                'active_cohort_counts': corr['active_cohort_counts'],
                'ledger_total_signals': corr['ledger_total_signals'],
                'ledger_cohort_counts': corr['ledger_cohort_counts'],
            }
        except Exception as exc:
            scan_error = scan_error or f'correlation:{type(exc).__name__}'
        put(self.path, 'driftwatch_engine', {
            'status': 'degraded' if scan_error else 'running',
            'checked_at': store.stamp(),
            'nse_intraday_open': nse_intraday_open,
            'last_intraday_epoch': last_intraday,
            'intraday': intraday_summary,
            'last_scan_epoch': last_scan,
            'last_scan_seconds': state.get('last_scan_seconds'),
            'last_error': scan_error,
            'correlation': corr_summary,
        })

    def run_commodity_technical_fast(self):
        """Dedicated low-latency MCX 4-commodity worker (Natural Gas, Crude Oil, Gold, Silver).

        Decoupled from equities and fundamental enrichment, with persistent Signal Episode Lifecycle:
          - Stage 1 (Provisional Early Warning, every ~25s, SHADOW MODE): 1 batch SmartAPI FULL quote (<1s)
            checks genuine fresh crossings of intact closed S/R levels. Records every qualifying provisional
            signal into episodes.sqlite3 + commodity_signal_ledger (for outcome & false-positive tracking)
            while suppressing noisy standalone provisional Telegram notifications until verified.
          - Stage 2 (Confirmed Closed-Candle Scan, right after every 5m close): in-process closed-bar scan
            (~20s 5m-only; full 4-TF hourly). Evaluates invalidations + persistent episode transitions so
            Telegram only receives meaningful lifecycle changes (new signal, confirmation of provisional,
            invalidation, material strengthening, or confirmed reversal) with honest multi-timeframe context.
        """
        import sys
        from . import market_schedule, signal_correlation as sc
        if operation.snapshot(self.path)['intent']['mode'] != 'RUNNING':
            return
        settings = controls(self.path)
        if not settings['collectors']:
            return
        if not market_schedule.is_mcx_open():
            put(self.path, 'commodity_technical_fast', {'status': 'mcx_closed', 'checked_at': store.stamp()})
            return

        dw_root = ROOT / '2.0'
        if not (dw_root / 'driftwatch' / 'commodity_technical.py').exists():
            return
        if str(dw_root) not in sys.path:
            sys.path.append(str(dw_root))
        from driftwatch import commodity_technical as ct, signal_episodes as se

        # Temporarily keep individual provisional early warnings in shadow mode (recorded in episodes + ledger, not sent to Telegram)
        provisional_shadow_mode = True
        ep_db = se.DEFAULT_DB
        se.initialize(ep_db)

        def _fmt_ist_hm(ts_str: str | None) -> str:
            if not ts_str:
                return 'N/A'
            try:
                return datetime.fromisoformat(ts_str).astimezone(commodity.INDIA).strftime('%H:%M IST')
            except ValueError:
                return str(ts_str)[:16]

        def _render_tf_lines(mtf: dict) -> str:
            ptf = mtf.get('per_timeframe') or {}
            lines = []
            for key, label in (('1d', 'Daily'), ('1h', '1 hour'), ('15m', '15 min'), ('5m', '5 min')):
                info = ptf.get(key) or {}
                if info.get('stance') == 'unavailable':
                    continue
                det = f" ({info['detail']})" if info.get('detail') else ''
                lines.append(f"• {label}: {info.get('label', 'Neutral')}{det}")
            return '\n'.join(lines) or '• Closed-candle structure evaluated'

        state = get(self.path, 'commodity_technical_fast', {})
        now_dt = datetime.now(timezone.utc)
        now_t = now_dt.timestamp()
        last_quote = float(state.get('last_quote_epoch') or 0.0)
        last_5m = float(state.get('last_5m_epoch') or 0.0)
        last_full = float(state.get('last_full_epoch') or 0.0)
        last_5m_bucket = state.get('last_5m_bucket')
        last_err = None
        shadow_provisional_recorded = 0
        lifecycle_enqueued = 0
        lifecycle_suppressed = 0

        # Current 5-minute candle bucket (closed at minute % 5 == 0, fetched after +8s buffer so SmartAPI publishes closed bar)
        ist_now = now_dt.astimezone(commodity.INDIA)
        cur_5m_bucket = f"{ist_now.strftime('%Y-%m-%d %H')}:{(ist_now.minute // 5) * 5:02d}"
        past_boundary = (ist_now.minute % 5 != 0) or (ist_now.second >= 8)
        latest_exists = (ct.OUT_DIR / 'latest.json').exists()
        need_5m_scan = (not latest_exists) or (past_boundary and cur_5m_bucket != last_5m_bucket) or (now_t - last_5m >= 310.0)
        need_full_scan = (not latest_exists) or (now_t - last_full >= 3600.0)

        # Stage 2: Fast closed-candle scan immediately after each 5-minute candle close
        if need_5m_scan:
            try:
                out = ct.scan_mcx_commodities(fast_5m_only=not need_full_scan)
                last_5m = time.time()
                last_5m_bucket = cur_5m_bucket
                if need_full_scan:
                    last_full = last_5m
                state['last_scan_elapsed_seconds'] = out.get('elapsed_seconds')
                state['last_scan_mode'] = out.get('scan_mode')
                comm_corr = sc.sync_commodity_correlations()
                eval_now = datetime.now(timezone.utc)
                queued_ist = eval_now.astimezone(commodity.INDIA).strftime('%H:%M:%S IST')

                for asset, td in (out.get('assets') or {}).items():
                    contract = td.get('contract') or {}
                    sym = contract.get('symbol', asset)
                    tfs = td.get('timeframes') or {}
                    c5 = (tfs.get('5m') or {}).get('last_close')
                    c15 = (tfs.get('15m') or {}).get('last_close')
                    atr = float(td.get('atr_ref') or (tfs.get('15m') or {}).get('atr_14') or (tfs.get('5m') or {}).get('atr_14') or 1.0)

                    # Update closed-candle reset latches in level_watch_state
                    if c5:
                        for lbl in ('15m', '1h', '5m'):
                            sr = (tfs.get(lbl) or {}).get('support_resistance') or {}
                            for side, key in (('up', 'nearest_resistance'), ('down', 'nearest_support')):
                                node = sr.get(key)
                                if node:
                                    se.update_level_watch(
                                        ep_db, asset=asset, contract_symbol=sym, timeframe=lbl,
                                        direction=side, level=float(node['level']), price=float(c5),
                                        atr=atr, obs_dt=eval_now, is_closed_candle=True,
                                    )

                    # 1. Expire stale episodes & detect confirmed-episode invalidations
                    #    High-selectivity rule: routine invalidations stay Dashboard/Ledger-only unless user holds an active MCX position!
                    inv_actions = se.expire_and_check_invalidations(
                        ep_db, asset=asset, contract_symbol=sym,
                        closed_5m_close=c5, closed_15m_close=c15, atr=atr, now_dt=eval_now,
                    )
                    active_comm_pos = commodity_market.active_positions(self.path, eval_now, asset=asset) if self.private_telegram() else []
                    high_sel = bool(settings.get('commodity_high_selectivity', True))
                    if settings['telegram'] and settings['level2']:
                        for inv in inv_actions:
                            if not inv.get('should_deliver'):
                                continue
                            if high_sel and not active_comm_pos:
                                lifecycle_suppressed += 1
                                continue
                            inv_text = (
                                f"<b>DriftWatch 2.0 · Signal Invalidated</b>\n"
                                f"<i>Prior confirmed episode invalidated on closed candle (Active position watch)</i>\n\n"
                                f"⚪ <b>{asset.replace('_', ' ').title()} — Prior {inv['timeframe']} {'Breakdown' if inv['direction'] == 'down' else 'Breakout'} Invalidated</b>\n"
                                f"Contract: <b>{sym}</b> · Closed ₹{inv['ref_close']:,.2f}\n"
                                f"Prior level: ₹{inv['level']:,.2f} (originally detected {_fmt_ist_hm(inv.get('first_detected_at'))})\n"
                                f"Signal timing: <b>Invalidated setup</b>\n"
                                f"Observed bar: {_fmt_ist_hm(td.get('observation_time'))} · Queued: {queued_ist}\n\n"
                                f"<b>What changed</b>\n{inv['reason']}.\n"
                                f"<i>Technical lifecycle update · Market prediction unvalidated</i>"
                            )
                            eid = store.fingerprint(['dw_comm_inv_v1', inv['episode_id']])
                            enqueue_alert(
                                self.path, eid, 2, inv_text,
                                source='https://www.mcxindia.com/market-data/spot-market-price',
                                importance_decision={'version': importance.VERSION, 'decision': 'deliver',
                                                     'direction': 'undetermined', 'preference': settings['alert_preference'],
                                                     'reason': inv['reason'], 'alert_category': 'technical_setup'},
                                commodity_notice={'as_of': eval_now.isoformat(), 'asset': asset,
                                                  'stage': 'invalidation', 'timing_stage': 'invalidated_setup',
                                                  'is_technical': True, 'episode_id': inv['episode_id'],
                                                  'key': f"dw_inv:{inv['episode_id']}",
                                                  'alert_category': 'technical_setup', 'urgency': 'time_sensitive',
                                                  'position_keys': [p['company_key'] for p in active_comm_pos]},
                            )
                            lifecycle_enqueued += 1

                    # 2. Evaluate confirmed Stage 2 signal against persistent episodes
                    if not td.get('alert_worthy'):
                        continue
                    # Record ₹1,00,000 visual paper trade + point-in-time ENTRY screenshot for every DriftWatch 2.0 commodity conclusion
                    try:
                        from driftwatch import paper_journal as pj
                        bars_file = ct.OUT_DIR / 'bars' / f'{asset}_{sym}_5m.json'
                        c_bars_5m = ct.parse_bars(json.loads(bars_file.read_text(encoding='utf-8')).get('bars') or []) if bars_file.exists() else []
                        c_closed_5m, _ = ct.split_closed_and_forming(c_bars_5m, '5m', now=eval_now)
                        c_oi = td.get('open_interest') or {}
                        c_entry_px = float(c_oi['ltp']) if c_oi.get('ltp') else (float(c5) if c5 else 0.0)
                        c_mtf = td.get('mtf_structure') or {}
                        c_lvl_tf, c_lvl, _ = se._extract_primary_level_and_tf(td)
                        pj.record_entry(
                            asset_class='commodity',
                            exchange='MCX',
                            asset_key=asset,
                            symbol=sym,
                            token=str(contract.get('token') or ''),
                            raw_direction=td.get('technical_direction') or 'neutral',
                            entry_price=c_entry_px,
                            closed_5m_bars=c_closed_5m,
                            conclusion=c_mtf.get('headline') or str(td.get('technical_direction') or '').replace('_', ' ').title(),
                            timeframe=c_lvl_tf or '5m',
                            technical_strength=float(td.get('technical_strength') or 0.0),
                            trigger_level=c_lvl,
                            signals=td.get('signals') or [],
                            entry_dt=eval_now,
                        )
                    except Exception:
                        pass
                    # Strict closed-bar freshness guard: NEVER alert on a stale 5m bar (>8 min past its close!)
                    obs_iso = td.get('observation_time')
                    if obs_iso:
                        try:
                            obs_close_utc = datetime.fromisoformat(obs_iso).astimezone(timezone.utc) + timedelta(minutes=5)
                            if (eval_now - obs_close_utc).total_seconds() > 8 * 60:
                                lifecycle_suppressed += 1
                                continue
                        except ValueError:
                            pass
                    dec = se.evaluate_confirmed(ep_db, td, now_dt=eval_now)
                    if not dec.get('should_deliver'):
                        lifecycle_suppressed += 1
                        continue
                    if not (settings['telegram'] and settings['level2']):
                        continue

                    action = dec['action']
                    direction = td.get('technical_direction')
                    rel = (comm_corr.get('assets') or {}).get(asset) or {}
                    mtf = td.get('mtf_structure') or {}
                    t_dir_mapped = 'potentially_positive' if direction in ('breakout_up', 'bullish_drift') else 'potentially_negative'
                    pos_risk_keys = [
                        p['company_key'] for p in active_comm_pos
                        if (p['status'], t_dir_mapped) in (('long', 'potentially_negative'), ('short', 'potentially_positive'))
                    ]
                    oi = td.get('open_interest') or {}
                    ref_price = float(oi['ltp']) if oi.get('ltp') else (float(c5) if c5 else None)
                    timing = se.classify_signal_timing(ref_price, dec.get('level'), direction, atr)

                    # High-selectivity commodity technical gate (suppressed signals remain in episodes.sqlite3 & outcome ledgers!)
                    if high_sel and not pos_risk_keys:
                        if timing['stage'] in ('extended_move', 'invalidated_setup'):
                            lifecycle_suppressed += 1
                            continue
                        if (mtf.get('agreement') or '') == '5m_only_unconfirmed':
                            lifecycle_suppressed += 1
                            continue
                        if action == 'material_strengthening':
                            lifecycle_suppressed += 1
                            continue
                        if float(td.get('technical_strength') or 0.0) < 0.65:
                            lifecycle_suppressed += 1
                            continue

                    badge = '🟢' if t_dir_mapped == 'potentially_positive' else '🔴'
                    oi_str = f" · OI {oi['value']:,.0f}" + (f" ({oi['delta_pct']:+.2f}%)" if oi.get('delta_pct') is not None else '') if oi.get('available') else ''
                    ltp_str = f"₹{oi['ltp']:,.2f}" if oi.get('ltp') else (f"₹{c5:,.2f}" if c5 else 'N/A')
                    rel_kind = rel.get('relationship', 'technical_only')
                    is_combined = rel_kind in ('agreement', 'conflict')

                    action_titles = {
                        'new_confirmed_signal': 'Confirmed Commodity Signal',
                        'confirmed_update': 'Provisional Signal Confirmed',
                        'material_strengthening': 'Signal Strengthened',
                        'confirmed_reversal': 'Confirmed Directional Reversal',
                    }
                    title_suffix = action_titles.get(action, 'Confirmed Commodity Signal')
                    if is_combined and action in ('new_confirmed_signal', 'confirmed_update'):
                        header_tag = '<b>SignalDesk + DriftWatch · Confirmed Combined Assessment</b>'
                        sub_tag = f"<i>Closed-candle confirmation · {'Signals AGREE' if rel_kind == 'agreement' else 'Signals CONFLICT — do not inflate confidence'}</i>"
                    else:
                        header_tag = f"<b>DriftWatch 2.0 · {title_suffix}</b>"
                        sub_tag = '<i>Closed-candle lifecycle alert · Independent of fundamentals</i>'

                    headline = mtf.get('headline') or direction.replace('_', ' ').title()
                    agree_tag = (mtf.get('agreement') or 'neutral').replace('_', ' ')
                    lineage = f" · First provisional: {_fmt_ist_hm(dec.get('provisional_at'))}" if dec.get('provisional_at') else ''
                    tf_block = _render_tf_lines(mtf)
                    interp = mtf.get('interpretation') or 'Closed-candle technical pattern observed.'
                    rel_note = (
                        f"Fundamental alignment: {rel_kind.replace('_', ' ')} "
                        f"(Prior cached outlook — not a new release: {(rel.get('fundamental_direction') or 'undetermined').replace('_', ' ')})"
                    )
                    text = (
                        f"{header_tag}\n{sub_tag}\n\n"
                        f"{badge} <b>{asset.replace('_', ' ').title()} — {headline}</b>\n"
                        f"Contract: <b>{sym}</b> (exp {contract.get('expiry', '?')}) · {ltp_str}{oi_str}\n"
                        f"Key level: ₹{dec['level']:,.2f} ({dec['timeframe']}) · Observed bar: {_fmt_ist_hm(td.get('observation_time'))} · Queued: {queued_ist}{lineage}\n"
                        f"Signal timing: <b>{timing['label']}</b> ({timing['summary']})\n"
                        f"Technical strength: {td.get('technical_strength', 0):.2f} / 1.00 ({agree_tag})\n\n"
                        f"<b>Timeframe structure</b>\n{tf_block}\n\n"
                        f"<b>Interpretation</b>\n{interp}\n\n"
                        f"<b>Cross-engine context</b>\n{rel_note}\n"
                        f"<i>Technical observation · No AI · Market prediction unvalidated</i>"
                    )
                    eid = store.fingerprint(['dw_comm_ep_v3', dec['episode_id'], action, dec['timeframe'], round(dec['level'], 1)])
                    enqueue_alert(
                        self.path, eid, 2, text,
                        source='https://www.mcxindia.com/market-data/spot-market-price',
                        importance_decision={'version': importance.VERSION, 'decision': 'deliver',
                                             'direction': t_dir_mapped, 'preference': settings['alert_preference'],
                                             'reason': dec['reason'], 'alert_category': 'technical_setup'},
                        commodity_notice={'as_of': eval_now.isoformat(), 'asset': asset,
                                          'stage': action, 'timing_stage': timing['stage'],
                                          'distance_pct': timing['distance_pct'], 'distance_atr': timing['distance_atr'],
                                          'is_technical': True, 'episode_id': dec['episode_id'],
                                          'closed_bars_only': True,
                                          'key': f"dw_ep:{dec['episode_id']}:{action}",
                                          'alert_category': 'technical_setup', 'urgency': 'developing',
                                          'position_keys': pos_risk_keys},
                    )
                    lifecycle_enqueued += 1
            except Exception as exc:
                last_err = f'scan_5m:{type(exc).__name__}:{str(exc)[:120]}'

        # Stage 1: Ultra-fast (<1s) provisional fresh-crossing check via 1 batch SmartAPI quote every >=25s (SHADOW MODE)
        if time.time() - last_quote >= 25.0 and (ct.OUT_DIR / 'latest.json').exists():
            try:
                ew_res = ct.fast_quote_early_warning_pass(episode_db=ep_db)
                last_quote = time.time()
                eval_now = datetime.now(timezone.utc)
                for ew in (ew_res.get('warnings') or []):
                    atr = float(ew.get('atr_ref') or (ew['live_ltp'] * 0.002))
                    pdec = se.evaluate_provisional(ep_db, ew, atr=atr, now_dt=eval_now, shadow_mode=provisional_shadow_mode)
                    if pdec['action'].startswith('suppressed_'):
                        lifecycle_suppressed += 1
                        continue
                    # Freeze EVERY qualifying provisional crossing into the outcome ledger BEFORE outcomes occur!
                    sc.record_provisional_commodity_signal({**ew, 'episode_id': pdec.get('episode_id'), 'context': pdec.get('context')})
                    shadow_provisional_recorded += 1
                    # Provisional Telegram notifications stay suppressed while provisional_shadow_mode=True
            except Exception as exc:
                last_err = last_err or f'quote_early:{type(exc).__name__}:{str(exc)[:120]}'

        put(self.path, 'commodity_technical_fast', {
            'status': 'degraded' if last_err else 'running',
            'checked_at': store.stamp(),
            'provisional_shadow_mode': provisional_shadow_mode,
            'last_quote_epoch': last_quote,
            'last_5m_epoch': last_5m,
            'last_full_epoch': last_full,
            'last_5m_bucket': last_5m_bucket,
            'last_scan_elapsed_seconds': state.get('last_scan_elapsed_seconds'),
            'last_scan_mode': state.get('last_scan_mode'),
            'shadow_provisional_recorded_last_tick': shadow_provisional_recorded,
            'lifecycle_enqueued_last_tick': lifecycle_enqueued,
            'lifecycle_suppressed_last_tick': lifecycle_suppressed,
            'active_episodes': len(se.active_episodes(ep_db)),
            'last_error': last_err,
        })

    def collect_commodity_positions(self):
        if controls(self.path)['collectors']:
            now=datetime.now(timezone.utc)
            positions=commodity_market.active_positions(self.path,now)
            self.commodity_reminders(positions,now)
            commodity_market.position_quotes(commodity.DB,positions,now=now)

    def queue_commodity_alerts(self, *, inventory_only=False):
        settings=controls(self.path)
        now=datetime.now(timezone.utc)
        items=commodity_alerts.assess(inventory_only=inventory_only,now=now)
        from .independent_intelligence import persist_material_commodity_theses
        persist_material_commodity_theses(self,items)
        outlooks=commodity_outlook.refresh(now=now)
        mcx_quotes=(commodity_market.quote_snapshot(commodity.DB).get('quotes') or {}) if commodity.DB.exists() else {}
        ai_results={}
        # Bounded live participation of commodity_ai.py (at most one investigation per asset per 4h).
        if not inventory_only and settings.get('research') and commodity.DB.exists():
            try:
                from . import commodity_ai
                evidence_context=commodity_sources.context_status(commodity.DB)
                evidence_context['gas_storage']=commodity.status(commodity.DB)
                for item in items:
                    asset = item.get('asset')
                    if not asset or not item.get('fresh'):
                        continue
                    justified, _reason = commodity_ai.warrants_ai_investigation(item, outlook=outlooks.get(asset))
                    if not justified:
                        continue
                    evidence_hash=store.fingerprint({
                        'key':item.get('key'), 'facts':item.get('facts'),
                        'forecast_evidence':item.get('forecast_evidence'),
                        'opposing_factors':item.get('opposing_factors'),
                        'outlook':outlooks.get(asset),
                        'evidence_context':evidence_context,
                        'mcx_quote':mcx_quotes.get(asset),
                    })
                    ai_state = commodity_sources.source_state(commodity.DB, f'commodity_ai:{asset}')
                    if (ai_state.get('ai_used') and ai_state.get('event_key')==item.get('key')
                            and ai_state.get('evidence_hash')==evidence_hash
                            and ai_state.get('investigation')):
                        ai_results[(asset,item.get('key'))]=ai_state
                        continue
                    same_evidence = (ai_state.get('event_key') == item.get('key')
                                     and ai_state.get('evidence_hash') == evidence_hash)
                    if same_evidence and ai_state.get('next_attempt_epoch', 0) > now.timestamp():
                        continue
                    checked_at = ai_state.get('checked_at')
                    if checked_at:
                        try:
                            cooldown = 4 * 3600 if ai_state.get('ai_used') else 900
                            if (now - utc(checked_at)).total_seconds() < cooldown:
                                continue
                        except (TypeError, ValueError):
                            continue
                    inv = commodity_ai.investigate_commodity_event(
                        item, outlook=outlooks.get(asset), mcx_quote=mcx_quotes.get(asset),
                        context=evidence_context, thesis_path=self.memory_path,
                    )
                    ai_state={
                        'checked_at': store.stamp(),
                        'event_key': item.get('key'),
                        'evidence_hash': evidence_hash,
                        'status': inv.get('status'),
                        'ai_used': bool(inv.get('ai_used')),
                        'model': inv.get('model'),
                        'call_id': inv.get('call_id'),
                        'requests_used': inv.get('requests_used'),
                        'model_attempts': inv.get('model_attempts'),
                        'critique_status': inv.get('critique_status'),
                        'critique': inv.get('critique'),
                        'investigation': inv.get('investigation'),
                        'investigation_plan': inv.get('investigation_plan'),
                        'additional_evidence': inv.get('additional_evidence'),
                        'thesis_id': inv.get('thesis_id'),
                        'next_attempt_epoch': now.timestamp() + (4 * 3600 if inv.get('ai_used') else 900),
                    }
                    commodity_sources.save_source_state(commodity.DB, f'commodity_ai:{asset}', ai_state)
                    ai_results[(asset,item.get('key'))]=ai_state
                    break  # At most 1 commodity AI investigation per cycle to preserve free-tier quota
            except Exception as exc:
                put(self.path, 'commodity_ai_error', {
                    'at': store.stamp(), 'category': type(exc).__name__,
                    'stage': 'selective_commodity_investigation',
                })
        positions=commodity_market.active_positions(self.path,now) if self.private_telegram() else []
        if settings['telegram'] and settings['level2']:
            from html import escape
            queued_assets=set()
            for item in items:
                risk=[p for p in positions if p['commodity_contract']['asset']==item['asset'] and
                      (p['status'],item['direction']) in (('long','potentially_negative'),('short','potentially_positive'))]
                cat=item.get('alert_category') or ('breaking_material' if item.get('importance')=='high' else 'context')
                position_preliminary=bool(risk and item['family']=='fomc_decision' and item['importance']=='watch')
                qualifies=cat in ('breaking_material','evolving_fundamental','upcoming_catalyst') or item['importance']=='high' or position_preliminary
                if not item['fresh'] or not qualifies:
                    continue
                event_id=store.fingerprint(['commodity',item['asset'],item['key']])
                ai_inv=None
                saved_ai=ai_results.get((item['asset'],item['key']))
                # Newly introduced model conclusions stay visible in retained
                # investigation records before they are allowed into delivery.
                # A later, explicitly configured promotion can disable shadow.
                if saved_ai and os.environ.get('SIGNALDESK_COMMODITY_AI_SHADOW', '1') != '1':
                    ai_inv={'ai_used':saved_ai.get('ai_used'),
                            'investigation':saved_ai.get('investigation'),
                            'model':saved_ai.get('model'),'call_id':saved_ai.get('call_id'),
                            'critique_status':saved_ai.get('critique_status'),
                            'critique':saved_ai.get('critique'),
                            'status':saved_ai.get('status'),
                            'investigation_plan':saved_ai.get('investigation_plan'),
                            'additional_evidence':saved_ai.get('additional_evidence'),
                            'thesis_id':saved_ai.get('thesis_id')}
                text=commodity_alerts.render(item,outlook=outlooks.get(item['asset']),mcx_quote=mcx_quotes.get(item['asset']),ai_investigation=ai_inv)
                notice=None
                if risk:
                    contracts=' · '.join(escape(p['ticker']) for p in risk[:4])
                    text=f'<b>Active position risk</b> · {contracts}\n'+text
                if position_preliminary:
                    text='<b>Preliminary · Official decision</b>\n'+text
                    notice={'kind':'commodity_risk','keys':[p['company_key'] for p in risk],
                            'expires_epoch':utc(item['as_of']).timestamp()+12*3600}
                source_url=(item.get('links') or [None])[0]
                enqueue_alert(self.path,event_id,2,text,source=source_url,
                              importance_decision={'version':importance.VERSION,'decision':'deliver','direction':item['direction'],
                                'preference':settings['alert_preference'],'reason':item['explanation'],'alert_category':cat},
                              commodity_notice={'as_of':item.get('as_of'),'observation_date':item.get('observation_date'),
                                                'asset':item['asset'],'key':item['key'],'alert_category':cat,
                                                'observed_contract':mcx_quotes.get(item['asset']),
                                                'urgency':item['urgency'],'position_keys':[p['company_key'] for p in risk]},
                              monitoring_notice=notice)
                queued_assets.add(item['asset'])
            # Notify on outlook shift ONLY when driven by a genuinely fresh consequential driver (never stale expiry or minor jitter)
            high_sel_comm = bool(settings.get('commodity_high_selectivity', True))
            for asset,ol in (outlooks or {}).items():
                if asset in queued_assets or not ol.get('direction_changed'):
                    continue
                if ol.get('direction')=='undetermined':
                    continue
                added_keys=set(ol.get('added_driver_keys') or [])
                added_drivers=[d for d in (ol.get('drivers') or []) if d.get('event_key') in added_keys]
                risk=[p for p in positions if p['commodity_contract']['asset']==asset and
                      (p['status'],ol['direction']) in (('long','potentially_negative'),('short','potentially_positive'))]
                fresh_consequential=[
                    d for d in added_drivers
                    if d.get('fresh') and (
                        d.get('alert_category') in ('breaking_material','evolving_fundamental')
                        or d.get('family') in ('inventory','storage','lng_outage','lng_restart','energy_sanctions','fomc_decision')
                    )
                ]
                if high_sel_comm and not fresh_consequential and not risk:
                    continue
                shift_key=f"outlook_shift:{ol.get('previous_direction')}->{ol.get('direction')}:{now.date().isoformat()}"
                primary_driver=(fresh_consequential[0] if fresh_consequential else (added_drivers[0] if added_drivers else None))
                facts_text=' '.join(ol.get('changes_since_previous') or ['Fundamental balance shifted based on retained official drivers.'])
                if primary_driver and primary_driver.get('fact') and primary_driver['fact'] not in facts_text:
                    facts_text=f"{facts_text} {primary_driver['title']}: {primary_driver['fact']}"
                why_text=(primary_driver.get('mechanism') if primary_driver and primary_driver.get('mechanism')
                          else 'Combined balance of supporting and opposing fundamental drivers changed direction.')
                shift_item={
                    'asset':asset,'key':shift_key,'as_of':ol.get('captured_at') or now.isoformat(),
                    'time_label':'Outlook updated (local synthesis)',
                    'title':f"Fundamental outlook shifted to {ol['direction'].replace('_',' ')}",
                    'facts':facts_text,
                    'why':why_text,
                    'gaps':' ; '.join((ol.get('unknowns') or [])[:2]) or 'Conditional fundamental synthesis; price reaction unvalidated.',
                    'direction':ol['direction'],'alert_category':'evolving_fundamental','importance':'developing',
                    'urgency':'developing','benchmark':ol.get('benchmark'),
                    'links':[d['sources'][0] for d in (ol.get('drivers') or []) if d.get('sources')][:2],
                }
                event_id=store.fingerprint(['commodity',asset,shift_key])
                text=commodity_alerts.render(shift_item,outlook=ol,mcx_quote=mcx_quotes.get(asset))
                if risk:
                    contracts=' · '.join(escape(p['ticker']) for p in risk[:4])
                    text=f'<b>Active position risk</b> · {contracts}\n'+text
                enqueue_alert(self.path,event_id,2,text,source=(shift_item['links'] or [None])[0],
                              importance_decision={'version':importance.VERSION,'decision':'deliver','direction':ol['direction'],
                                'preference':settings['alert_preference'],'reason':'Material commodity outlook shift','alert_category':'evolving_fundamental'},
                              commodity_notice={'as_of':shift_item['as_of'],'asset':asset,'key':shift_key,
                                                'observed_contract':mcx_quotes.get(asset),
                                                'alert_category':'evolving_fundamental','urgency':'developing',
                                                'position_keys':[p['company_key'] for p in risk]})

    def collect_source_guarded(self,provider):
        try:self.collect_source(provider)
        except Exception as exc:
            try:
                state=get(self.path,'source:'+provider,{})
                put(self.path,'source:'+provider,{**state,'status':'worker_recovering','worker_error':type(exc).__name__,'next_attempt_epoch':time.time()+30})
            except Exception:pass

    def collect_source(self,provider):
        state=get(self.path,'source:'+provider,{})
        if state.get('next_attempt_epoch',0)>time.time():return
        acq=PublicResearch(self.research_path,max_requests=1);feed=acq.news(provider,limit=250 if provider in ('nse','bse') else 60 if provider in ('nse_sast','nse_largedeals') else 30)
        ok=feed['status']=='acquired_index';failures=0 if ok else state.get('failures',0)+1
        # Poll primary official exchanges continuously every 15s (pre-market, market, and post-market)
        # while respecting polling limits on secondary publisher feeds.
        interval=(15 if provider in ('nse','bse')
                  else 120 if provider=='rbi'
                  else 180 if provider in ('nse_sast','bs_earnings','bs_companies','bs_markets','et_markets','livemint_markets','moneycontrol_reports')
                  else 300)
        retry_interval=max(300,interval)*min(4,2**min(failures,2)) if not ok else interval
        if not ok and provider in ('nse','bse') and feed.get('failure_kind') not in ('provider_access_denied','provider_rate_limit'):
            # Transient XML/transport glitches on primary exchanges retry quickly instead of backing off 10 minutes.
            retry_interval=min(60,15*2**min(failures-1,2))
        elif not ok and feed.get('failure_kind') in ('dns_failure','source_timeout','transport_failure'):
            retry_interval=min(120,15*2**min(failures,3))
        put(self.path,'source:'+provider,{'status':feed['status'],'last_attempt':store.stamp(),'items':len(feed['items']),
            'failures':failures,'reason':feed.get('reason'),'source_sha256':feed.get('source_sha256'),
            'http_status':feed.get('http_status',200 if ok else None),'failure_kind':feed.get('failure_kind'),
            'request_stage':feed.get('request_stage','index'),'endpoint':feed.get('endpoint',SOURCES[provider]['url']),
            'last_success_at':store.stamp() if ok else state.get('last_success_at'),
            'next_attempt_epoch':time.time()+retry_interval})
        with store.connect(self.path,readonly=True) as db:
            existing={r[0] for r in db.execute('SELECT id FROM live_news')}
        duplicate_sightings=0
        for item in feed['items']:
            if self.stop_event.is_set():return
            eid=store.fingerprint(item['url'])
            if eid in existing:
                duplicate_sightings+=1;continue
            acquired=feed['acquired_at'];timestamps=screening.live_timestamps(item,provider,acquired)
            published=timestamps['published_at'];basis=timestamps['publication_basis']
            eid=store.fingerprint(item['url'])
            event={**item,**timestamps,'id':eid,'provider':provider,'published_at':published,'publication_basis':basis,
                'acquired_at':acquired,'feed_source_sha256':feed['source_sha256']}
            from .product import resolve_identity
            identity=resolve_identity(event)
            if identity:event['security_identity']=identity
            relevance=screening.relevance({**item,'provider':provider,'issuer_resolved':bool(identity)})
            status=('awaiting_publication_evidence' if relevance in ('investigate','investigate_uncertain') else 'quarantined_publication') if not published else relevance
            if published and utc(published)<utc(acquired)-timedelta(hours=72):status='retained_historical_not_live'
            event['screen_status']=status
            event['source_authority']=SOURCES[provider].get('authority','official_source')
            if published:event['acquisition_delay_seconds']=max(0,(utc(acquired)-utc(published)).total_seconds())
            if identity and status in ('investigate','investigate_uncertain'):
                related=monitoring.related_positions(self.path,self.research_path,event)
                if related:event['related_monitoring_keys']=related
            with store.connect(self.path) as db:
                added=db.execute('INSERT OR IGNORE INTO live_news VALUES(?,?,?,?,?,?)',
                    (eid,provider,published,acquired,status,store.encode(event))).rowcount
            if not added:
                duplicate_sightings+=1
                continue
            if status in ('investigate','investigate_uncertain','awaiting_publication_evidence'):queue(self.path,eid,'fast',payload={'priority':0 if relevance=='investigate' else 1})
            else:
                assessment=screening.freeze(self.research_path,event,decision='filtered' if status.startswith('filtered') else 'deferred',reason=status)
                if published and identity:self.schedule_news_observation(event,assessment)
        if duplicate_sightings:
            with self.worker_guard:
                counter=get(self.path,'duplicate_feed_sightings',{'count':0,'since':store.stamp()})
                counter['count']+=duplicate_sightings;put(self.path,'duplicate_feed_sightings',counter)

    def event(self,eid):
        with store.connect(self.path,readonly=True) as db:row=db.execute('SELECT payload FROM live_news WHERE id=?',(eid,)).fetchone()
        return json.loads(row[0])

    def request_history_gap(self,event,analysis):
        from .catalyst_learning import category
        dev=analysis.get('development') or {}; identity=event.get('security_identity') or {}
        ticker=identity.get('ticker') or ''
        family=category(' '.join((dev.get('title',''),dev.get('economic_development',''))))
        if family in ('unclassified','administrative') and not ticker:return
        if family=='administrative' or not event.get('published_at'):return
        queue(self.path,event['id'],'monitor_history',payload={'ticker':ticker,'category':family,'cutoff':event['published_at']})

    def fast(self):
        if not controls(self.path)['collectors']:return
        job=claim(self.path,'fast')
        if not job:return
        event=self.event(job['event_id'])
        checkpoint(self.path,job,'document','Acquiring and reading the source document')
        try:
            is_structured_index=(event.get('provider') in ('nse_sast','nse_largedeals')
                and ('#sast=' in (event.get('url') or '') or '#deal=' in (event.get('url') or '') or (event.get('url') or '').lower().endswith('.zip')))
            if is_structured_index:
                body_text=f"{event.get('title','')}\n{event.get('description','')}\n{json.dumps(event.get('sast_meta') or event.get('largedeal_meta') or {}, sort_keys=True)}"
                content=body_text.encode('utf-8');ctype='text/plain'
            else:
                acq=PublicResearch(self.research_path,max_requests=1);content,ctype=acq.fetch(event['url'])
            document_at=store.stamp()
            # Repair legacy live date bounds from publisher evidence; never use
            # intake time as a substitute for original publication.
            event.update(screening.live_timestamps(event,event['provider'],document_at,
                content if 'html' in ctype else None))
            event['acquired_at']=self.event(job['event_id'])['acquired_at']
            event['discovered_at']=event['acquired_at']
            event['document_acquired_at']=document_at
            sid='prospective-source-'+store.fingerprint([event['url'],store.fingerprint(content)])[:24]
            sid=store.acquired_source(self.research_path,sid,'prospective_official_document',event['url'],content,
                {'public_at':event['published_at'],'collected_at':store.stamp(),'feed_event_id':event['id']},ctype)
            if not event.get('published_at'):
                event.update(document_source_id=sid,source_sha256=store.fingerprint(content))
                with store.connect(self.path) as db:db.execute('UPDATE live_news SET published_at=?,status=?,payload=? WHERE id=?',(None,'quarantined_publication',store.encode(event),event['id']))
                finish(self.path,job,'completed','Original publication timestamp not established; source retained, no breaking-news alert.',payload={'timestamp_status':event['timestamp_verification_status']})
                return
            event['acquisition_delay_seconds']=max(0,(utc(event['acquired_at'])-utc(event['published_at'])).total_seconds())
            # Allow OCR on scanned PDFs for generic Press Releases, Updates, PIT/SAST, and catalyst filings
            ocr_worthy=bool(re.search(
                r'order|contract|letter of award|\bloa\b|\bl-?1\b|lowest bidder|acquisit|merger|demerger|financial results|'
                r'revenue|profit|penalty|insolvency|\bibc\b|default|plant|capacity|usfda|fda|cease|import alert|'
                r'warning letter|joint venture|\bmou\b|transcript|earnings call|buyback|delisting|crore|'
                r'press release|media release|regulation\s*7\s*\(\s*2\s*\)|form\s*c|regulation\s*29|regulation\s*31|updates',
                f"{event.get('title','')} {event.get('description','')}", re.I))
            pack=bi.source_pack(bi.read_source(self.research_path,sid),event['published_at'],max_chars=16000,max_pages=8,enable_ocr=ocr_worthy,max_ocr_pages=2 if re.search(r"(?i)acquisition|insider|sast|pledge|encumbrance",(event.get('title') or '')+' '+(event.get('description') or '')) else 1)
            settings=controls(self.path)
            from . import institutional_research
            if institutional_research.is_lead(event):
                event.update(document_source_id=sid,source_sha256=store.fingerprint(content))
                with store.connect(self.path) as db:
                    db.execute('UPDATE live_news SET payload=? WHERE id=?',(store.encode(event),event['id']))
                queue(self.path,event['id'],'institutional',payload={'pack':pack})
                finish(self.path,job,'completed','institutional_research_source_acquired')
                return
            # Category-independent document content inspection
            pages_text=' '.join(p.get('text','') for p in pack.get('pages',[]))
            first_page=pack['pages'][0]['text'] if pack.get('pages') else ''
            doc_noise=fast_facts.is_document_routine_noise(f"{event.get('title','')} {event.get('description','')}",first_page,pages_text)
            fact=None if doc_noise else factual_news(event,pack,settings)
            document_relevance='filtered_administrative' if doc_noise else screening.relevance({'title':event['title'],'description':pages_text,'provider':event.get('provider')})
            issuer=importance.identity(event,pack)
            # Track SEBI PIT / SAST insider transaction history BEFORE importance decision
            if fact and fact.get('category') in ('SEBI PIT insider transaction disclosure','SAST shareholding disclosure'):
                with store.connect(self.path) as db:
                    fact['insider_history']=canonical_events.record_insider_transaction(db,event,fact,issuer)
            from . import product
            # Fast local-only cached financial context (never waits on external NSE/AI fetches)
            financial=importance.context(self.research_path,issuer['company_id'],event.get('published_at'),
                issuer_identity=issuer,market_path=product.DB)
            decision=importance.assess(event,pack,fact,settings,financial_context=financial)
            if decision.get('filing') and decision['filing'].get('summary'):
                # Table-level current changes outrank boilerplate in the covering letter.
                doc_noise=None
            if doc_noise or (document_relevance.startswith('filtered_') and not fact):
                decision.update(decision='suppress',reason='Document-level administrative/technical triage: '+(doc_noise or document_relevance))
            if decision.get('filing'):
                event['filing_version']=decision['filing']['version']
            event.update(document_source_id=sid,source_sha256=store.fingerprint(content),fast_fact=fact,importance=decision)
            # Combine duplicate exchange announcements into ONE canonical underlying event while retaining
            # every exchange source and ALWAYS preserving the earliest known public timestamp.
            with store.connect(self.path) as db:
                canon=canonical_events.link_event(db,event,fact,decision)
            event['canonical_id']=canon['canonical_id']
            event['earliest_published_at']=canon['earliest_published_at'] or event['published_at']
            event['canonical_sources']=canon['sources']
            # NEVER suppress delivery just because an earlier UNDELIVERED filing shared the same PDF hash;
            # only suppress duplicate delivery once the canonical underlying event has ALREADY been delivered!
            if canon['already_delivered']:
                decision.update(decision='suppress',reason='Duplicate exchange announcement for an already-delivered canonical event; source retained.',duplicate_of=canon['delivered_alert_id'],canonical_id=canon['canonical_id'])
                event['importance']=decision
            if not canon['already_delivered'] and not doc_noise and not (document_relevance.startswith('filtered_') and not fact):
                catalyst=None if decision.get('filing') else monitoring.observe(self.path,event,pack)
                if catalyst:
                    event['catalyst']={k:catalyst[k] for k in ('id','stage','status','reference','advanced','evidence')}
            try:event['corrected_preview_html']=importance.render(event,decision,fact)
            except ValueError:event['preview_error']='Preview exceeds the message bound; evidence retained without notification.'
            extracted_at=store.stamp()
            event['initial_analysis_completed_at']=extracted_at
            event['extracted_at']=extracted_at
            event['stage_latencies_seconds']={
                'publication_to_discovery':max(0,(utc(event['acquired_at'])-utc(event['earliest_published_at'])).total_seconds()),
                'discovery_to_document':max(0,(utc(document_at)-utc(event['acquired_at'])).total_seconds()),
                'document_to_extraction':max(0,(utc(extracted_at)-utc(document_at)).total_seconds()),
            }
            is_doc_filtered=bool(doc_noise or (document_relevance.startswith('filtered_') and not fact))
            with store.connect(self.path) as db:db.execute('UPDATE live_news SET published_at=?,status=?,payload=? WHERE id=?',
                (event['published_at'],'filtered_administrative' if is_doc_filtered else 'official_news_ready' if fact else 'retained_no_fast_alert',store.encode(event),event['id']))
            assessment=screening.freeze(self.research_path,event,decision='official_news' if fact else 'retain_and_observe',
                reason='Source-backed deterministic news, no economic hypothesis or market prediction' if fact else 'No supported material category for fast delivery')
            self.schedule_news_observation(event,assessment)
            if decision['decision']=='deliver' and not canon['already_delivered']:
                enqueue_alert(self.path,event['id'],1,level1_text(event,fact,decision),source=event['url'],assessment_id=assessment['id'],dedupe_key=store.fingerprint(content),importance_decision=decision,canonical_id=canon['canonical_id'])
            elif event.get('catalyst') and catalyst['notice_warranted']:
                self.catalyst_notice(event,catalyst,settings)
            # Layer-3 local ML pre-gate: suppress high-confidence routine_administrative filings BEFORE deep queue
            local_ml_suppressed=False
            if decision['decision']=='investigate' and not fact and not event.get('related_monitoring_keys') and not event.get('catalyst'):
                try:
                    from . import local_classifier
                    ml_interp,ml_pred=local_classifier.classify_locally(event,pack)
                except ImportError:
                    ml_interp=ml_pred=None
                if ml_interp is not None and ml_interp.development.status=='irrelevant':
                    local_ml_suppressed=True
                    decision.update(decision='suppress',reason=f"Layer-3 local classifier high-confidence routine ({ml_pred['probability']:.2f}); 0 LLM calls.",
                                    local_ml_prediction=ml_pred)
                    event['importance']=decision
                    with store.connect(self.path) as db:
                        db.execute('UPDATE live_news SET status=?,payload=? WHERE id=?',('filtered_local_ml_routine',store.encode(event),event['id']))
            # Start deeper research asynchronously (deduplicated per canonical event) so Level 1
            # immediate factual delivery NEVER waits for Gemini, financial context, or history.
            # Straightforward self-contained statutory disclosures (PIT/SAST) do not need deep LLM unless active position.
            has_active_exposure=bool(event.get('related_monitoring_keys') or event.get('catalyst'))
            if not has_active_exposure and (event.get('security_identity') or {}).get('company_key'):
                with store.connect(self.path,readonly=True) as db:
                    has_active_exposure=bool(db.execute("SELECT 1 FROM monitor_positions WHERE company_key=? AND status IN ('long','short') LIMIT 1",
                        (event['security_identity']['company_key'],)).fetchone())
            skip_deep_self_contained=(
                decision['decision']=='deliver'
                and decision.get('event_type') in ('insider_transaction','sast_shareholding','promoter_pledge')
                and not has_active_exposure
            )
            if decision['decision'] not in ('suppress','digest') and not local_ml_suppressed and not skip_deep_self_contained and not canon['is_duplicate_source']:
                duplicate_deep=False
                issuer_key=((decision or {}).get('issuer') or {}).get('company_key') or (event.get('security_identity') or {}).get('company_key')
                if issuer_key:
                    cur_sig=_event_dedup_signature(event,decision,None,' '.join(p['text'][:800] for p in pack['pages'][:1]))
                    cutoff_6h=(datetime.now(timezone.utc)-timedelta(hours=6)).isoformat()
                    with store.connect(self.path,readonly=True) as db:
                        peers=db.execute("""SELECT n.id, n.payload FROM live_jobs j JOIN live_news n ON n.id=j.event_id
                            WHERE j.stage='deep' AND j.state IN ('pending','running','completed')
                              AND n.id<>? AND COALESCE(n.published_at,n.acquired_at)>=?
                              AND json_extract(n.payload,'$.security_identity.company_key')=?
                            ORDER BY n.acquired_at DESC LIMIT 12""",(event['id'],cutoff_6h,issuer_key)).fetchall()
                    for peer in peers:
                        peer_news=json.loads(peer['payload'])
                        peer_imp=peer_news.get('importance') or {}
                        peer_sig=_event_dedup_signature(peer_news,peer_imp,None,peer_news.get('description') or '')
                        if _is_same_economic_event(cur_sig,peer_sig):
                            duplicate_deep=True
                            break
                if not duplicate_deep:
                    queue(self.path,event['id'],'deep',payload={'fast_assessment_id':assessment['id'],'canonical_id':canon['canonical_id']})
            finish(self.path,job,'completed',decision['reason'],payload={'source_id':sid,'fact':fact,'assessment_id':assessment['id'],'importance':decision,'canonical_id':canon['canonical_id']})
        except Exception as exc:
            from .failures import classify
            failure=classify(exc);retry=failure['retryable'] and job['attempts']<2
            finish(self.path,job,'pending' if retry else 'failed','Official acquisition/extraction: '+failure['kind']+' '+str(exc)[:200],delay=900 if retry else 0,
                payload={'source_url':event['url'],'title':event['title'],'failure':failure,'automatic_retry':retry})

    def deep(self):
        if not controls(self.path)['research']:return
        # Share the existing workers: reserve one in four turns for bounded
        # corrections, so a permanent fresh backlog cannot starve review repair.
        with store.connect(self.path) as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute("SELECT payload FROM live_state WHERE key='research_turn'").fetchone()
            turn=(json.loads(row[0]) if row else 0)+1
            db.execute('INSERT OR REPLACE INTO live_state VALUES(?,?)',('research_turn',store.encode(turn)))
        if turn%4==0:
            with store.connect(self.path,readonly=True) as db:
                critical_waiting=db.execute("""SELECT 1 FROM live_jobs j JOIN live_news n ON n.id=j.event_id
                    JOIN monitor_positions p ON p.company_key=json_extract(n.payload,'$.security_identity.company_key')
                    WHERE j.stage='deep' AND j.state='pending' AND j.due<=? AND p.status IN ('long','short') LIMIT 1""",(time.time(),)).fetchone()
            if not critical_waiting and self.resolve_flagged(fresh_only=True):return
        expire_stale_deep_jobs(self.path)
        # Market-session-aware pacing: during evening commodity priority (18:00-04:00 IST),
        # keep critical equity overrides (open positions / lane<2) immediate, while pacing
        # non-critical background equity investigations (1 of every 4 turns) so commodities stay primary.
        from . import market_schedule
        sched_regime = market_schedule.current_regime()
        if sched_regime['primary_engine'] == 'commodities' and turn % 4 != 1:
            with store.connect(self.path, readonly=True) as db:
                critical_eq = db.execute("""SELECT 1 FROM live_jobs j JOIN live_news n ON n.id=j.event_id
                    LEFT JOIN monitor_positions p ON p.company_key=json_extract(n.payload,'$.security_identity.company_key')
                    WHERE j.stage='deep' AND j.state='pending' AND j.due<=?
                      AND (p.status IN ('long','short') OR json_extract(j.payload,'$.priority')=0)
                    LIMIT 1""", (time.time(),)).fetchone()
            if not critical_eq:
                return
        job=claim(self.path,'deep')
        if not job:
            self.resolve_flagged();return
        phase=json.loads(job['payload']).get('phase')
        required={'economic_reasoning'}
        if phase in (None,'document','classification'):
            required.add('classification')
        availability=capacity()
        eligible=[m for m in availability.values() if required.intersection(m['qualified_tasks'])]
        ready=min((m['not_before_epoch'] for m in eligible),default=time.time()+3600)
        if ready>time.time()+1:
            finish(self.path,job,'pending','Qualified model capacity unavailable; fast pipeline remains active',delay=max(60,ready-time.time()))
            return
        event=self.event(job['event_id'])
        if not event.get('published_at') or event.get('publication_basis')=='official_date_only_conservative_bound':
            finish(self.path,job,'completed','Publication evidence unresolved; retained without a live inference or breaking-news alert.',payload={'publication_hold':True,'automatic_retry':False})
            return
        urgent_types={'order_win','order_cancellation','acquisition_disclosure','operational_restriction',
            'insolvency_or_debt_event','business_closure_restructuring','earnings_update','financial_results'}
        material_governance=bool(re.search(
            r'\b(?:resignation|resigned|fraud|forgery|embezzlement|qualified opinion|adverse opinion|'
            r'going concern|auditor.{0,35}(?:resign|concern|qualified|adverse)|'
            r'ceo.{0,25}(?:resign|exit)|managing director.{0,25}(?:resign|exit))\b',
            (event.get('title','')+' '+event.get('description','')),re.I))
        is_critical=(job.get('lane',2)<2 or bool(event.get('fast_fact'))
            or (event.get('importance') or {}).get('event_type') in urgent_types
            or material_governance)
        model_priority='live_critical' if is_critical else 'live'
        folder=ROOT/'runtime/live-research';folder.mkdir(exist_ok=True)
        prior={'id':'live-queue-'+event['id'],'feeds':[{'provider':event['provider'],'status':'acquired_index',
            'items':[event],'acquired_at':event['acquired_at'],'source_sha256':event['feed_source_sha256']}],
            'events':[{**event,'screen_status':'investigate'}],'assessments':[]}
        source=folder/(event['id']+'.json');source.write_text(json.dumps(prior),encoding='utf-8')
        nse_state=get(self.path,'source:nse',{})
        nse_blocked=nse_state.get('http_status')==403 and nse_state.get('next_attempt_epoch',0)>time.time()
        call_budget=6 if is_critical or event.get('provider')=='pib' else 4
        result=screening.run_session(path=self.research_path,results=folder/'sessions',max_requests=1,max_documents=1,
            max_calls=call_budget,providers=(event['provider'],),feed_limit=1,resume=source,model_priority=model_priority,
            financial_refresh_allowed=not nse_blocked,
            progress=lambda phase,detail:checkpoint(self.path,job,phase,detail))
        assessment=result['assessments'][0];analysis=assessment.get('analysis')
        measurement={'provider_requests':result['model_calls'],
            'source_checked_local_classifications':(result.get('stage_counts',{}).get('classification',{}) or {}).get('source_checked_local',0),
            'models':[r['model'] for r in result['actual_model_attempts']],
            'input_tokens':sum(r.get('usage',{}).get('promptTokenCount',0) for r in result['actual_model_attempts']),
            'output_tokens':sum(r.get('usage',{}).get('candidatesTokenCount',0) for r in result['actual_model_attempts']),
            'started_at':result['started_at'],'completed_at':result['completed_at'],
            'useful_reviewed_completion':bool(analysis and assessment['decision']=='research_candidate')}
        if not analysis and assessment['decision'] in ('abstain','filtered'):
            _finalize_router_calls(result.get('actual_model_attempts'), 'validated_abstained', event_id=event['id'], useful=False)
            finish(self.path,job,'completed',assessment['decision'],payload={'assessment':assessment,
                'investigation_metrics':measurement,'automatic_retry':False})
            return
        if not analysis:
            _finalize_router_calls(result.get('actual_model_attempts'), 'validated_suppressed', event_id=event['id'], useful=False)
            failure=assessment.get('failure') or {'kind':'model_capacity','retryable':True}
            retryable=failure.get('retryable',False)
            finish(self.path,job,'pending' if retryable else 'failed',assessment.get('error') or assessment['decision_reason'],
                delay=max(60,(failure.get('not_before_epoch') or time.time()+1800)-time.time()) if retryable else 0,
                payload={'session_id':result['id'],'assessment':assessment,'failure':failure,
                    'investigation_metrics':measurement,'automatic_retry':retryable})
            return
        review=analysis.get('financial_review') or {}
        _call_outcome = 'validated_abstained' if assessment['decision']=='abstain' else 'validated_suppressed'
        _call_useful = False
        _toks={'input':measurement.get('input_tokens',0),'output':measurement.get('output_tokens',0)}
        _is_external_ind=bool(analysis.get('is_external_indirect') or event.get('provider') in ('pib','rbi','et_markets','bs_companies','bs_markets','livemint_markets','moneycontrol_reports'))
        if assessment['decision']=='research_candidate' and analysis.get('financial_review_status')=='completed' and not review.get('unsupported_or_overstated_claims'):
            if not analysis.get('historical_memory_candidates'):
                self.request_history_gap(event,analysis)
            pack=bi.source_pack(bi.read_source(self.research_path,event['document_source_id']),event['published_at'],max_chars=16000,max_pages=8)
            prior_decision=event.get('importance') or {}
            decision=importance.assess(event,pack,event.get('fast_fact'),controls(self.path),
                financial_context=analysis.get('financial_context') or prior_decision.get('financial_context'),analysis=analysis)
            event['importance']=decision
            monitoring.record_thesis_evidence(self.path,event,analysis)
            with store.connect(self.path) as db:db.execute('UPDATE live_news SET payload=? WHERE id=?',(store.encode(event),event['id']))
            is_shadow_type=_is_engine2_shadow_candidate(event,analysis,decision)
            if controls(self.path).get('engine2_shadow_mode', True) and is_shadow_type:
                engine2_shadow.record_shadow(self.path,event,analysis,decision,is_external_indirect=_is_external_ind,tokens=_toks)
                if decision['decision']=='deliver':
                    _call_outcome='validated_useful'; _call_useful=True
            elif decision['decision']=='deliver':
                text=importance.render(event,decision,event.get('fast_fact'),analysis,
                    evaluators=importance.evaluator_names(self.research_path,analysis))
                enqueue_alert(self.path,event['id'],2,text,source=event['url'],assessment_id=assessment['id'],importance_decision=decision,canonical_id=event.get('canonical_id'))
                _call_outcome='validated_useful'; _call_useful=True
        elif controls(self.path).get('engine2_shadow_mode', True) and analysis and _is_engine2_shadow_candidate(event,analysis,event.get('importance') or {'event_type':assessment['decision']}):
            engine2_shadow.record_shadow(self.path,event,analysis,event.get('importance') or {'decision':assessment['decision'],'event_type':(analysis.get('development') or {}).get('event_type') or 'unclassified'},is_external_indirect=_is_external_ind,tokens=_toks)
        _finalize_router_calls(result.get('actual_model_attempts'), _call_outcome, event_id=event['id'], useful=_call_useful)
        finish(self.path,job,'completed',assessment['decision'],payload={'assessment':assessment,'investigation_metrics':measurement})
        if analysis.get('financial_review_status')=='pending_provider_or_validation' or review.get('unsupported_or_overstated_claims'):
            queue(self.path,event['id'],'resolution',payload={'parent_assessment':assessment})
        import gc; gc.collect()

    def resolve_flagged(self, *, fresh_only=False):
        """One correction per original assessment; fresh jobs have priority."""
        job=claim(self.path,'resolution',fresh_only=fresh_only)
        if not job:return False
        event=self.event(job['event_id']);parent=json.loads(job['payload'])['parent_assessment']
        client=None
        try:
            from .gemini import Gemini, LIVE_REQUEST_OPTIONS
            res_priority='live_critical' if job.get('lane',2)<2 or bool(event.get('fast_fact')) else 'live'
            client=Gemini(max_calls=6,max_retries=1,max_output_tokens=4096,priority=res_priority,**LIVE_REQUEST_OPTIONS)
            assessment=screening.resolve_assessment(self.research_path,event,parent,client,
                progress=lambda phase,detail:checkpoint(self.path,job,phase,detail),live_path=self.path)
            analysis=assessment['analysis'];pack=bi.source_pack(bi.read_source(self.research_path,event['document_source_id']),event['published_at'],max_chars=22000,max_pages=12)
            gate=importance.assess(event,pack,event.get('fast_fact'),controls(self.path),
                financial_context=(event.get('importance') or {}).get('financial_context'),analysis=analysis)
            _is_ext=bool((analysis or {}).get('is_external_indirect') or event.get('provider') in ('pib','rbi','et_markets','bs_companies','bs_markets','livemint_markets','moneycontrol_reports'))
            _is_shadow=_is_engine2_shadow_candidate(event,analysis,gate)
            _outcome='validated_abstained' if assessment['decision']=='abstain' else 'validated_suppressed'
            _useful=False
            if controls(self.path).get('engine2_shadow_mode', True) and _is_shadow:
                _toks={'input':sum(r.get('usage',{}).get('promptTokenCount',0) for r in client.attempts),
                       'output':sum(r.get('usage',{}).get('candidatesTokenCount',0) for r in client.attempts)}
                engine2_shadow.record_shadow(self.path,event,analysis,gate,is_external_indirect=_is_ext,tokens=_toks)
                if gate['decision']=='deliver':
                    _outcome='validated_useful'; _useful=True
            elif gate['decision']=='deliver':
                text=importance.render(event,gate,event.get('fast_fact'),analysis,
                    evaluators=importance.evaluator_names(self.research_path,analysis))
                enqueue_alert(self.path,event['id'],2,text,
                    source=event['url'],assessment_id=assessment['id'],importance_decision=gate)
                _outcome='validated_useful'; _useful=True
            _finalize_router_calls(client.attempts, _outcome, event_id=event['id'], useful=_useful)
            finish(self.path,job,'completed',assessment['decision'],payload={'assessment':assessment,'importance':gate,'model_attempts':client.attempts})
        except Exception as exc:
            if client is not None:
                _finalize_router_calls(getattr(client,'attempts',[]), 'validated_suppressed', event_id=event['id'], useful=False)
            from .failures import classify
            finish(self.path,job,'failed','Correction pass blocked: '+type(exc).__name__+' '+str(exc)[:300],
                payload={'automatic_retry':False,'original_assessment_retained':True,'failure':classify(exc)})
        return True

    def deliver(self):
        held=os.getenv('SIGNALDESK_DELIVERY_HOLD')=='1'
        if held and not self.authorized_delivery_ids:return
        settings=controls(self.path)
        if not settings['telegram']:return
        event_payload={}
        position_status=None
        from . import market_schedule
        # Leave the channel choice to the oldest eligible peer after risk priority.
        # Current shortlist is checked again at delivery, not only when enqueued.
        with store.connect(self.path) as db:
            db.create_function('volume_selected', 1, volume_shockers.selection_predicate(delivery=True))
            db.execute('BEGIN IMMEDIATE')
            rows=db.execute("""SELECT q.id,q.level,q.event_id,q.attempts,q.created_at,q.payload,q.position_risk FROM (SELECT a.*, CASE
                  WHEN COALESCE(json_extract(a.payload,'$.importance.financial_materiality'),'undetermined') NOT IN ('low','negligible') AND
                     ((p.status='long' AND json_extract(a.payload,'$.importance.direction')='potentially_negative')
                   OR (p.status='short' AND json_extract(a.payload,'$.importance.direction')='potentially_positive')) THEN 1
                  WHEN EXISTS(SELECT 1 FROM json_each(a.payload,'$.commodity_notice.position_keys') AS cp
                              JOIN monitor_positions held ON held.company_key=cp.value
                              WHERE (held.status='long' AND json_extract(a.payload,'$.importance.direction')='potentially_negative')
                                 OR (held.status='short' AND json_extract(a.payload,'$.importance.direction')='potentially_positive')) THEN 1
                  ELSE 0 END AS position_risk,
                  n.payload AS _news_payload
                FROM live_alerts a LEFT JOIN live_news n ON n.id=a.event_id
                LEFT JOIN monitor_positions p ON p.company_key=json_extract(n.payload,'$.security_identity.company_key')
                WHERE a.state IN ('pending','retry') AND a.due<=?) q
                WHERE (q.level=0 OR q.position_risk=1 OR
                   json_extract(q.payload,'$.commodity_notice.asset') IS NOT NULL OR
                   json_extract(q.payload,'$.focus_notice') IS NOT NULL OR
                   json_extract(q.payload,'$.importance') IS NULL OR
                   (?=0 AND (json_extract(q.payload,'$.importance.evidence[0].source_id') IS NOT NULL OR volume_selected(q._news_payload)=1)))
                ORDER BY q.position_risk DESC,
                  q.created_at,q.id""",(time.time(), 0 if operating_focus.equities_enabled() else 1))
            candidates=(r for r in rows if (not held or r['id'] in self.authorized_delivery_ids)
                        and (r['level']==0 or settings.get('level'+str(r['level']))))
            from zoneinfo import ZoneInfo
            now_utc=datetime.now(timezone.utc)
            now_ist=now_utc.astimezone(ZoneInfo('Asia/Kolkata'))
            day_start=now_ist.replace(hour=0,minute=0,second=0,microsecond=0).astimezone(timezone.utc).isoformat()
            from .delivery_budget import usage
            counts=usage(db,now_utc)
            eq_sent_today=counts['equities']
            comm_sent_today=counts['commodities']
            comm_tech_sent_today=counts['technical']
            focus_sent_today=counts['focus']
            last_by_channel={
                'equities':db.execute("""SELECT l.at, json_extract(a.payload,'$.focus_notice.company_key') AS last_asset FROM live_delivery_log l JOIN live_alerts a ON l.alert_id=a.id
                    WHERE l.status='sent' AND a.level>0 AND COALESCE(json_extract(a.payload,'$.importance.event_type'),'')<>'market_reaction' AND json_extract(a.payload,'$.commodity_notice') IS NULL ORDER BY l.id DESC LIMIT 1""").fetchone(),
                'commodities':db.execute("""SELECT l.at, json_extract(a.payload,'$.commodity_notice.asset') AS last_asset FROM live_delivery_log l JOIN live_alerts a ON l.alert_id=a.id
                    WHERE l.status='sent' AND a.level>0 AND COALESCE(json_extract(a.payload,'$.importance.event_type'),'')<>'market_reaction' AND json_extract(a.payload,'$.commodity_notice') IS NOT NULL ORDER BY l.id DESC LIMIT 1""").fetchone(),
            }
            tracked=db.execute("SELECT 1 FROM monitor_positions WHERE status IN ('long','short') LIMIT 1").fetchone()
            selected=None
            selected_payload=None
            selected_notice=None
            selected_channel='equities'
            for cand in candidates:
                cpay=json.loads(cand['payload']);cnot=cpay.get('monitoring_notice') or {}
                from .notification_policy import suppression_reason
                blocked_reason=suppression_reason(cpay,cand['level'])
                if blocked_reason:
                    cpay['notification_suppression_reason']=blocked_reason
                    db.execute("UPDATE live_alerts SET state='held_internal_market_trigger',payload=? WHERE id=?",(store.encode(cpay),cand['id']))
                    continue
                cap_not=cpay.get('capacity_notice')
                comm_not=cpay.get('commodity_notice') or {}
                eq_dw=cpay.get('equity_driftwatch') or {}
                focus_not=cpay.get('focus_notice') or {}
                ch='system' if cand['level']==0 else ('commodities' if comm_not else 'equities')
                if db.execute("SELECT 1 FROM live_alerts WHERE state='sending' AND id<>? AND (level=0 OR ?='system' OR COALESCE(json_type(payload,'$.commodity_notice')='object',0)=?) LIMIT 1",
                              (cand['id'],ch,int(ch=='commodities'))).fetchone():
                    continue
                if db.execute("SELECT 1 FROM live_delivery_log WHERE alert_id=? AND status IN ('sent','delivery_unknown')",(cand['id'],)).fetchone():
                    db.execute("UPDATE live_alerts SET state='held_prior_receipt' WHERE id=?",(cand['id'],))
                    continue
                event_payload={}
                position_status=None
                if cap_not:
                    router=RouterState(ROOT/'runtime/inference/gemini')
                    blocked=model_capacity.blocked_routes(router,router.availability())
                    current={role:blocked[role] for role in cap_not['roles'] if role in blocked}
                    if not current:
                        db.execute("UPDATE live_alerts SET state='held_capacity_recovered' WHERE id=?",(cand['id'],))
                        continue
                    cpay['text']=model_capacity.incident_text(router,current,since=cap_not['since'],now=time.time())
                if cnot:
                    if not self.private_telegram() or (cnot.get('expires_epoch') or 0)<=time.time():
                        db.execute("UPDATE live_alerts SET state='held_monitoring_review' WHERE id=?",(cand['id'],));continue
                    if cnot['kind']=='reminder' and not any(e['id']==cnot['calendar_id'] for e in monitoring.upcoming(self.path)):
                        db.execute("UPDATE live_alerts SET state='held_monitoring_review' WHERE id=?",(cand['id'],));continue
                    if cnot['kind']=='catalyst':
                        tr=db.execute("SELECT 1 FROM monitor_catalysts WHERE id=? AND json_extract(payload,'$.tracked')=1",(cnot['catalyst_id'],)).fetchone()
                        act=db.execute("SELECT 1 FROM monitor_positions WHERE company_key=? AND status IN ('long','short')",(cnot['company_key'],)).fetchone()
                        if not tr and not act:
                            db.execute("UPDATE live_alerts SET state='held_monitoring_review' WHERE id=?",(cand['id'],));continue
                    if cnot['kind'] in ('commodity_risk','commodity_reminder'):
                        cur_p=db.execute("""SELECT 1 FROM monitor_positions WHERE status IN ('long','short')
                            AND company_key IN (SELECT value FROM json_each(?)) LIMIT 1""",(store.encode(cnot['keys']),)).fetchone()
                        if not cur_p or (cnot['kind']=='commodity_risk' and not cand['position_risk']):
                            db.execute("UPDATE live_alerts SET state='held_monitoring_review' WHERE id=?",(cand['id'],));continue
                if cand['level']:
                    canonical=cpay.get('canonical_id')
                    if canonical and db.execute("""SELECT 1 FROM live_alerts WHERE id<>? AND level=?
                         AND json_extract(payload,'$.canonical_id')=? AND state IN ('sending','delivery_unknown','sent') LIMIT 1""",
                         (cand['id'],cand['level'],canonical)).fetchone():
                        db.execute("UPDATE live_alerts SET state='held_duplicate_canonical' WHERE id=?",(cand['id'],))
                        continue
                    gate=cpay.get('importance') or {}
                    compatible = gate.get('version')==importance.VERSION or (
                        (comm_not or cnot) and gate.get('version')=='economic-importance-v5')
                    if not compatible or gate.get('decision')!='deliver' or gate.get('preference')!=settings['alert_preference']:
                        db.execute("UPDATE live_alerts SET state='held_importance_review' WHERE id=?",(cand['id'],));continue
                    event=db.execute('SELECT published_at,payload FROM live_news WHERE id=?',(cand['event_id'],)).fetchone()
                    published=comm_not.get('as_of') or eq_dw.get('as_of') or focus_not.get('as_of') or (event[0] if event else None)
                    if event and canonical and not comm_not and gate.get('filing'):
                        update=json.loads(event['payload'])
                        sources=[dict(x) for x in db.execute(
                            'SELECT provider,published_at,url,source_sha256 FROM canonical_event_sources '
                            'WHERE canonical_id=? AND published_at IS NOT NULL AND source_sha256=?',
                            (canonical,gate['filing'].get('source_sha256')))]
                        update['canonical_sources']=sources
                        if sources:
                            try:
                                published=min([utc(published)]+[utc(src['published_at']) for src in sources
                                    if src['provider'] in ('nse','bse','nse_sast')]).isoformat()
                            except (ValueError,TypeError,AttributeError):
                                db.execute("UPDATE live_alerts SET state='held_timestamp_review' WHERE id=?",(cand['id'],))
                                continue
                        cpay['text']=importance.render(update,gate,update.get('fast_fact'))
                    if published:
                        try:
                            if utc(published)>now_utc+timedelta(seconds=15):raise ValueError()
                        except (TypeError,ValueError,AttributeError):
                            db.execute("UPDATE live_alerts SET state='held_timestamp_review' WHERE id=?",(cand['id'],))
                            continue
                    obs_date=comm_not.get('observation_date')
                    max_hours=min(settings['max_alert_age_hours'],18) if comm_not else settings['max_alert_age_hours']
                    date_only_fresh=False
                    if comm_not and not published and obs_date:
                        try:
                            from datetime import date as _date
                            age_d=(datetime.now(commodity.EASTERN).date()-_date.fromisoformat(obs_date)).days
                            date_only_fresh=(0<=age_d<=1)
                        except ValueError:
                            date_only_fresh=False
                    deployed_at=os.getenv('SIGNALDESK_DEPLOYED_AT')
                    if deployed_at and published and cnot.get('kind') not in ('reminder','commodity_reminder'):
                        try:
                            if utc(published) < utc(deployed_at) - timedelta(hours=max_hours):
                                db.execute("UPDATE live_alerts SET state='held_deployment_replay' WHERE id=?",(cand['id'],));continue
                        except ValueError:
                            pass
                    if cnot.get('kind') not in ('reminder','commodity_reminder') and not date_only_fresh and (not published or (now_utc-utc(published)).total_seconds()>max_hours*3600):
                        db.execute("UPDATE live_alerts SET state='held_age_review' WHERE id=?",(cand['id'],));continue

                    # Commodity relevance, freshness and channel controls are independent of NSE hours.
                    # Independent per-channel daily limits (commodity alerts NEVER exhaust equity capacity!)
                    if ch=='commodities':
                        ch_limit=min(int(settings['daily_alert_limit']),int(settings.get('commodity_daily_alert_limit',6)))
                        ch_sent=comm_sent_today
                        tech_limit=int(settings.get('commodity_technical_daily_limit',2))
                        if comm_not.get('is_technical') and not cand['position_risk'] and comm_tech_sent_today>=tech_limit:
                            db.execute("UPDATE live_alerts SET state='held_technical_budget' WHERE id=?",(cand['id'],))
                            continue
                    elif focus_not:
                        ch_limit=int(settings.get('focus_watch_daily_limit',25))
                        ch_sent=focus_sent_today
                    else:
                        ch_limit=min(int(settings['daily_alert_limit']),int(settings.get('equity_daily_alert_limit',15)))
                        ch_sent=eq_sent_today
                    reserved=min(4,ch_limit//5) if (tracked and not focus_not) else 0
                    capacity=ch_limit-(0 if cand['position_risk'] else reserved)
                    if ch_sent>=capacity:
                        if focus_not:
                            db.execute("UPDATE live_alerts SET state='held_focus_daily_limit' WHERE id=?",(cand['id'],))
                            continue
                        state={'as_of':store.stamp(),'alert_id':cand['id'],'channel':ch,'sent_today':ch_sent,
                               'daily_limit':ch_limit,'position_slots_reserved':reserved,
                               'reason':'daily_limit_reached' if ch_sent>=ch_limit else 'capacity_reserved_for_active_position_risk'}
                        db.execute("INSERT OR REPLACE INTO live_state VALUES('telegram_delivery_capacity',?)",(store.encode(state),))
                        db.execute(f"INSERT OR REPLACE INTO live_state VALUES('telegram_delivery_capacity:{ch}',?)",(store.encode(state),))
                        continue
                    last=last_by_channel.get(ch)
                    cur_asset=comm_not.get('asset') or focus_not.get('company_key')
                    last_asset=last['last_asset'] if last else None
                    eff_spacing=(min(settings['delivery_spacing_seconds'],5) if (comm_not and cur_asset and cur_asset!=last_asset)
                                 else min(settings['delivery_spacing_seconds'],10) if (focus_not and cur_asset and cur_asset!=last_asset)
                                 else settings['delivery_spacing_seconds'])
                    if last and (now_utc-utc(last[0])).total_seconds()<eff_spacing:
                        continue
                    if event:
                        event_payload=json.loads(event['payload'])
                        key=(event_payload.get('security_identity') or {}).get('company_key')
                        pos=db.execute("SELECT status FROM monitor_positions WHERE company_key=? AND status IN ('long','short')",(key,)).fetchone()
                        position_status=pos[0] if pos else None
                selected=cand;selected_payload=cpay;selected_notice=cnot;selected_channel=ch
                break
            rows.close()
            if not selected:return
            row=selected;payload=selected_payload;notice=selected_notice
            if db.execute("UPDATE live_alerts SET state='sending',attempts=attempts+1 WHERE id=? AND state IN ('pending','retry')",(row['id'],)).rowcount!=1:return
            if db.execute('SELECT state FROM live_alerts WHERE id=?',(row['id'],)).fetchone()[0]!='sending':return
        from .independent_intelligence import refresh_weather_payload
        refreshed=refresh_weather_payload(payload,now=now_utc)
        if refreshed is None:
            with store.connect(self.path) as db:
                db.execute("UPDATE live_alerts SET state='held_superseded_weather' WHERE id=?",(row['id'],))
                db.execute('INSERT INTO live_delivery_log(alert_id,at,status,payload) VALUES(?,?,?,?)',
                    (row['id'],store.stamp(),'held_superseded_weather',store.encode({'reason':'Forecast changed while notice was deferred; old direction not delivered.'})))
            return
        payload=refreshed
        from .telegram_formatter import repair_company_header
        payload=repair_company_header(payload,event_payload)
        with store.connect(self.path) as db:
            db.execute('UPDATE live_alerts SET payload=? WHERE id=? AND state=\'sending\'',(store.encode(payload),row['id']))
            if db.execute('SELECT state FROM live_alerts WHERE id=?',(row['id'],)).fetchone()[0]!='sending':return
        text=payload['text']
        if position_status and not notice and self.private_telegram():
            gate=payload.get('importance') or {}
            downside=(position_status,gate.get('direction')) in (('long','potentially_negative'),('short','potentially_positive'))
            tag='Critical position risk' if downside and gate.get('financial_materiality')=='high' else 'Active position · priority intelligence'
            decorated=f'<b>{tag}</b>\n'+text
            if len(decorated.encode('utf-16-le'))//2<=3900:text=decorated
        dest_chat, dest_thread = telegram_destination(selected_channel)
        try:
            if dest_chat != os.getenv('TELEGRAM_CHAT_ID') or dest_thread is not None:
                result=telegram_send(text,parse_mode=payload.get('parse_mode'),channel=selected_channel)
            else:
                result=telegram_send(text,parse_mode=payload.get('parse_mode'))
        except (TimeoutError, OSError, ValueError, KeyError):
            result={'status':'delivery_unknown','reason':'Transport interrupted. Receipt requires reconciliation.'}
        result['channel']=selected_channel
        if result['status']=='sent' and row['level'] and notice.get('kind')!='reminder':
            sent=datetime.now(timezone.utc)
            try:
                discovered=utc(event_payload.get('discovered_at') or event_payload['acquired_at'])
                # ALWAYS measure latency from earliest known public disclosure — NEVER reset on duplicates!
                published=utc(event_payload.get('earliest_published_at') or event_payload['published_at'])
                doc_acq=utc(event_payload['document_acquired_at']) if event_payload.get('document_acquired_at') else discovered
                extracted=utc(event_payload.get('extracted_at') or event_payload['initial_analysis_completed_at']) if row['level']==1 else utc(row['created_at'])
            except (ValueError,TypeError,KeyError):pass
            else:
                result['latency_seconds']={
                    'publication_to_discovery':(discovered-published).total_seconds(),
                    'discovery_to_document':(doc_acq-discovered).total_seconds(),
                    'document_to_extraction':(extracted-doc_acq).total_seconds(),
                    'extraction_to_delivery':(sent-extracted).total_seconds(),
                    'publication_to_acquisition':(discovered-published).total_seconds(),
                    'acquisition_to_alert_ready':(extracted-discovered).total_seconds(),
                    'alert_ready_to_delivery':(sent-extracted).total_seconds(),
                    'publication_to_delivery':(sent-published).total_seconds(),
                }
        status=result['status'];attempts=row['attempts']+1
        if status=='retry' and attempts>=5:status='retry_exhausted'
        if status!='retry':self.authorized_delivery_ids.discard(row['id'])
        with store.connect(self.path) as db:
            db.execute('BEGIN IMMEDIATE')
            if not db.execute("UPDATE live_alerts SET state=?,due=? WHERE id=? AND state='sending' AND attempts=?",(status,time.time()+result.get('retry_after',300),row['id'],attempts)).rowcount:return
            sent_at=(datetime.fromtimestamp(result['telegram_sent_epoch'],timezone.utc).isoformat()
                     if result.get('telegram_sent_epoch') else store.stamp())
            if status=='sent':
                canonical_events.mark_delivered(db,payload.get('canonical_id') or event_payload.get('canonical_id'),row['id'],sent_at)
            receipt=db.execute('INSERT INTO live_delivery_log(alert_id,at,status,payload) VALUES(?,?,?,?)',(row['id'],sent_at,status,store.encode(result)))
            if status=='sent' and row['level'] in (1,2) and not payload.get('focus_notice'):
                alert_followup.register(db,receipt.lastrowid,sent_at,payload,event_payload)

    @staticmethod
    def private_telegram():
        chat=os.getenv('TELEGRAM_CHAT_ID','')
        return bool(re.fullmatch(r'[1-9][0-9]*',chat))

    def catalyst_notice(self,event,catalyst,settings):
        from html import escape
        if not self.private_telegram():return
        e=catalyst['evidence']; stage=catalyst['stage']; previous=catalyst.get('prior_stage')
        timing=filing_publication_line(event)
        text=f"<b>Tracked catalyst · {escape(catalyst['ticker'])}</b>\n{escape(catalyst['name'])}\n{timing}\nStage: {escape(stage.replace('_',' '))}"
        if previous:text+=f" (previously {escape(previous.replace('_',' '))})"
        if stage=='lowest_bidder':text+='\nThe filing establishes lowest-bidder status. Final award remains pending.'
        text+=f"\nImportance: {catalyst['importance']['score']:.2f} (monitoring priority)\n{escape(catalyst['economic_mechanism'])}.\nEvidence: {escape(e['quote'])}\n<a href=\"{escape(e['source_url'],quote=True)}\">Official source</a>"
        gate={'version':importance.VERSION,'decision':'deliver','preference':settings['alert_preference'],'evidence':[e]}
        enqueue_alert(self.path,event['id'],1,text,source=e['source_url'],importance_decision=gate,
            dedupe_key=store.fingerprint(['catalyst_stage',catalyst['id'],stage]),monitoring_notice={'kind':'catalyst','catalyst_id':catalyst['id'],
                'company_key':catalyst['company_key'],'expires_epoch':utc(event['published_at']).timestamp()+settings['max_alert_age_hours']*3600})

    def request_dossier(self,identity,*,notify=False):
        key=identity['company_key']; now=time.time(); bucket=int(now//3600)
        return queue(self.path,store.fingerprint(['dossier',key,bucket,notify]),'monitor_dossier',payload={'identity':identity,'notify':notify})

    def monitor_command(self,text):
        parts=text.strip().split()
        if not parts:return None
        cmd=parts[0].lower(); states={'/watch':'watching','/long':'long','/short':'short','/exit':'exited'}
        if cmd in (*states,'/analyse'):
            if len(parts)!=2:return f'Usage: {cmd} SYMBOL'
            if parts[1].upper().startswith('MCX:'):
                if cmd=='/analyse':
                    return 'Commodity outlooks are available from the local commodities endpoint.'
                identity=commodity_market.exact_contract(parts[1][4:])
            else:
                identity=monitoring.official_identity(parts[1])
            if cmd=='/analyse':
                self.request_dossier(identity,notify=True)
                return f'{identity["ticker"]}: sourced company analysis queued.'
            value=monitoring.set_position(self.path,identity,{'status':states[cmd]},origin='telegram_private_owner')
            return f'{value["ticker"]}: monitoring status is {value["status"]}.'
        if cmd not in ('/positions','/catalysts','/upcoming') or len(parts)!=1:return None
        state=monitoring.snapshot(self.path)
        if cmd=='/positions':
            items=[f'{p["ticker"]} · {p["status"]}' for p in state['positions'] if p['status'] in ('watching',*monitoring.ACTIVE)]
            return 'Positions and watchlist\n'+'\n'.join(items[:15] or ['No active monitoring entries.'])
        if cmd=='/catalysts':
            items=[f'{c["ticker"]} · {c["stage"].replace("_"," ")} · {c["evidence"]["source_url"]}' for c in state['catalysts'] if c['tracked'] and c['status'] in ('pending','confirmed')]
            return 'Unresolved tracked catalysts\n'+'\n'.join(items[:8] or ['No unresolved tracked catalysts.'])
        items=[f'{e["event_date"]} · {e["ticker"]} · {e["kind"].replace("_"," ")} · {e["source_url"]}' for e in monitoring.upcoming(self.path)]
        return 'Upcoming exchange-scheduled events\n'+'\n'.join(items[:8] or ['No matching confirmed dates in the retained schedule.'])

    def poll_monitor_commands(self):
        if (not self.private_telegram() or not controls(self.path)['telegram']
            or os.getenv('SIGNALDESK_DELIVERY_HOLD')=='1'):return
        token=os.getenv('TELEGRAM_BOT_TOKEN');chat=int(os.environ['TELEGRAM_CHAT_ID'])
        if not token:return
        state=get(self.path,'telegram_monitor_poll',{})
        if state.get('next_attempt_epoch',0)>time.time():return
        offset=int(state.get('offset',0))
        req=Request('https://api.telegram.org/bot'+token+'/getUpdates',data=urlencode({'offset':offset,'limit':20,'timeout':4,'allowed_updates':'["message"]'}).encode())
        try:
            with urlopen(req,timeout=10) as response:value=json.load(response)
            if not value.get('ok'):raise ValueError('Telegram polling rejected')
        except (HTTPError, OSError, ValueError) as exc:
            code=getattr(exc,'code',None); delay=120 if code in (409,429) else 30
            put(self.path,'telegram_monitor_poll',{'offset':offset,'status':'poll_deferred','http_status':code,'next_attempt_epoch':time.time()+delay})
            return
        for entry in sorted(value.get('result',[]),key=lambda x:x['update_id']):
            uid=entry['update_id']; msg=entry.get('message') or {}; room=msg.get('chat') or {}; sender=msg.get('from') or {}
            if (room.get('type')=='private' and room.get('id')==chat and sender.get('id')==chat and not sender.get('is_bot')
                and 0<=time.time()-msg.get('date',0)<=300 and not msg.get('forward_origin')):
                with store.connect(self.path,readonly=True) as db:
                    old=db.execute('SELECT reply FROM monitor_telegram_updates WHERE id=?',(uid,)).fetchone()
                if old:reply=old[0]
                else:
                    try:reply=self.monitor_command(msg.get('text','')) or ''
                    except ValueError as exc:reply=str(exc)
                    with store.connect(self.path) as db:db.execute('INSERT OR IGNORE INTO monitor_telegram_updates VALUES(?,?)',(uid,reply))
                if reply:
                    enqueue_alert(self.path,'monitor-command-'+str(uid),0,reply[:1600],monitoring_notice={'kind':'command_reply','expires_epoch':msg['date']+300})
            offset=max(offset,uid+1)
        put(self.path,'telegram_monitor_poll',{'status':'polling','offset':offset,'at':store.stamp()})

    def monitor_company(self):
        if not controls(self.path)['research']:return
        state=monitoring.snapshot(self.path)
        cutoff=datetime.now(timezone.utc)-timedelta(days=1)
        dossiers={x['company']['company_key']:x for x in state['dossiers']}
        for pos in ([] if volume_shockers.enabled() else state['positions']):
            if pos['status'] not in monitoring.ACTIVE or pos.get('commodity_contract'):continue
            previous=dossiers.get(pos['company_key'])
            recent_thesis=next((x for x in state['thesis_updates'] if x['company_key']==pos['company_key']),None)
            if not previous or utc(previous['as_of'])<cutoff or (recent_thesis and utc(recent_thesis['at'])>utc(previous['as_of'])):
                self.request_dossier({k:pos[k] for k in ('company_key','ticker','name')})
        job=claim(self.path,'monitor_dossier')
        if not job:return
        args=json.loads(job['payload']);identity=args['identity']
        try:
            from .public_research import acquire_company_knowledge
            result=acquire_company_knowledge(self.research_path,identity['ticker'],max_requests=4,lookback_days=1095 if volume_shockers.enabled() else 180,cutoff=volume_shockers.snapshot().get('observation_cutoff') if volume_shockers.enabled() else None)
            dossier=monitoring.company_dossier(self.path,self.research_path,identity,result)
            if not dossier['historical_precedents']:
                queue(self.path,store.fingerprint(['dossier_history',identity['company_key'],dossier['as_of'][:10]]),
                      'monitor_history',payload={'ticker':identity['ticker'],'category':'unclassified','cutoff':dossier['as_of']})
            finish(self.path,job,'completed','Dated financial dossier refreshed')
            if args.get('notify') and self.private_telegram():
                ticker=identity['ticker']; count=sum(len(g) for g in dossier['financial_trends'])
                enqueue_alert(self.path,job['id'],0,f'Dossier refreshed · {ticker}\n{count} retained financial observations and {len(dossier["historical_precedents"])} historical candidates. Open Personal monitoring for periods, sources and gaps.',
                    monitoring_notice={'kind':'command_reply','expires_epoch':time.time()+900})
        except Exception as exc:
            finish(self.path,job,'failed',f'Dossier refresh: {type(exc).__name__}')

    def monitor_reminders(self):
        settings=controls(self.path)
        if not settings['telegram'] or not self.private_telegram():return
        from html import escape
        now=datetime.now(monitoring.IST)
        for event in monitoring.upcoming(self.path):
            day=datetime.fromisoformat(event['event_date']).date()
            days=(day-now.date()).days
            if days not in (0,2):continue
            label='Today' if days==0 else 'In two calendar days'
            if now.hour<8:continue
            expires=datetime.combine(now.date()+timedelta(days=1),datetime.min.time(),monitoring.IST).timestamp()
            published=event.get('announcement_at')
            text=f"<b>Upcoming event · {escape(event['ticker'])}</b>\n{label}: {escape(event['event_date'])} (IST date)\n{escape((event.get('purpose') or event['kind'])[:350])}"
            if published:text+='\n'+timing_line('Exchange announcement',published)
            text+=f"\n<a href=\"{escape(event['source_url'],quote=True)}\">Exchange schedule</a>"
            enqueue_alert(self.path,'reminder-'+store.fingerprint([event['id'],days]),1,text,source=event['source_url'],
                importance_decision={'version':importance.VERSION,'decision':'deliver','preference':settings['alert_preference']},
                monitoring_notice={'kind':'reminder','calendar_id':event['id'],'expires_epoch':expires})

    def monitor_tick(self):
        # Market observation can wait on broker throttling for minutes. Keep
        # private reminders and company dossier requests outside that wait.
        if operation.snapshot(self.path)['intent']['mode']!='RUNNING':return
        self.monitor_reminders()
        self.monitor_company()

    def commodity_reminders(self, positions, now):
        from html import escape
        settings=controls(self.path)
        if not positions or not settings['telegram'] or not settings['level2'] or not self.private_telegram():
            return
        today=now.astimezone(commodity.INDIA).date()
        for position in positions:
            contract=position['commodity_contract']
            expiry=datetime.fromisoformat(contract['expiry']).date()
            days=(expiry-today).days
            if days not in (0,2,5) or now.astimezone(commodity.INDIA).hour<9:
                continue
            text=(f"<b>Commodity · {commodity_alerts.LABELS[contract['asset']]}</b>\n"
                  f"<b>MCX expiry reminder</b> · {escape(contract['symbol'])}\n"
                  f"Expiry date · {expiry.isoformat()} IST\nCheck the exchange’s delivery, expiry and rollover schedule.\n"
                  f"<a href=\"{escape(contract['source_url'],quote=True)}\">MCX specifications</a>")
            deadline=datetime.combine(today+timedelta(days=1),datetime.min.time(),commodity.INDIA).timestamp()
            enqueue_alert(self.path,store.fingerprint(['commodity_expiry',contract['symbol'],expiry.isoformat(),days]),2,text,
                source=contract['source_url'],
                importance_decision={'version':importance.VERSION,'decision':'deliver','preference':settings['alert_preference']},
                monitoring_notice={'kind':'commodity_reminder','keys':[position['company_key']],'expires_epoch':deadline})

    def authorize_delivery(self, alert_id):
        """Called only by the writer-authorized route after explicit user approval.

        A single alert is allowed through the process hold. Normal eligibility,
        level, age, spacing, deduplication and unknown-receipt rules still apply.
        """
        with store.connect(self.path,readonly=True) as db:
            row=db.execute('SELECT level,state FROM live_alerts WHERE id=?',(alert_id,)).fetchone()
        if not row or row['level']!=2 or row['state'] not in ('pending','retry'):
            raise ValueError('Only a pending Level 2 paper intelligence alert may be authorized')
        self.authorized_delivery_ids.add(alert_id)
        return {'alert_id':alert_id,'authorized':True,'scope':'this_alert_only','all_other_delivery_held':os.getenv('SIGNALDESK_DELIVERY_HOLD')=='1'}

    def check_model_capacity(self):
        settings=controls(self.path)
        if not settings['research']:
            return
        router=RouterState(ROOT/'runtime/inference/gemini')
        blocked=model_capacity.blocked_routes(router,router.availability())
        now=time.time()
        old=get(self.path,'model_capacity_incident',{})
        confirmed_seconds=300
        incident=old.get('incident_id')
        if not blocked and not old.get('blocked_since') and not incident:
            return
        recent=now-old.get('checked_at',0)<=90
        since={role:(old.get('blocked_since',{}).get(role,now) if recent else now) for role in blocked}
        healthy_since=None if blocked else ((old.get('healthy_since') or now) if recent else now)
        if healthy_since and now-healthy_since>=confirmed_seconds:
            put(self.path,'model_capacity_incident',{})
            return
        state={'checked_at':now,'blocked_since':since,'healthy_since':healthy_since,'incident_id':incident}
        confirmed={role:models for role,models in blocked.items() if now-since[role]>=confirmed_seconds}
        if confirmed and not incident and settings['telegram'] and os.getenv('SIGNALDESK_DELIVERY_HOLD')!='1':
            started=min(since[role] for role in confirmed)
            incident=store.fingerprint(['model-capacity',started])
            text=model_capacity.incident_text(router,confirmed,since=started,now=now)
            enqueue_alert(self.path,incident,0,text,capacity_notice={'roles':list(confirmed),'since':started})
            state['incident_id']=incident
        put(self.path,'model_capacity_incident',state)

    def maintain(self):
        if operation.snapshot(self.path)['intent']['mode'] != 'RUNNING':return
        from tools.observe_prospective import run
        # Seed existing flagged cases without overwriting their frozen versions (SQL-filtered, bounded).
        with store.connect(self.path,readonly=True) as db:
            flagged=[dict(r) for r in db.execute("""SELECT j.event_id, j.payload FROM live_jobs j
                WHERE j.stage='deep' AND j.state='completed'
                  AND (json_extract(j.payload,'$.assessment.analysis.financial_review_status')='pending_provider_or_validation'
                       OR json_array_length(json_extract(j.payload,'$.assessment.analysis.financial_review.unsupported_or_overstated_claims'))>0)
                  AND NOT EXISTS (SELECT 1 FROM live_jobs r WHERE r.event_id=j.event_id AND r.stage='resolution')
                LIMIT 50""")]
        for row in flagged:
            assessment=json.loads(row['payload']).get('assessment');analysis=(assessment or {}).get('analysis') or {}
            if analysis.get('financial_review_status')=='pending_provider_or_validation' or (analysis.get('financial_review') or {}).get('unsupported_or_overstated_claims'):
                queue(self.path,row['event_id'],'resolution',payload={'parent_assessment':assessment})
        state=get(self.path,'observations',{})
        if state.get('next_check_epoch',0)<=time.time():
            value=run(self.research_path,limit=200,stop_event=self.stop_event)
            from .catalyst_learning import sync_observed_prospective
            (ROOT/'research/results/live-learning').mkdir(parents=True,exist_ok=True)
            feedback=sync_observed_prospective(self.research_path,ROOT/'research/results/live-learning/general-catalysts.sqlite3')
            put(self.path,'general_learning_feedback',{'at':store.stamp(),**feedback})
            try:
                from .memory_sync import sync_equity
                eq_mem=sync_equity(self.memory_path,self.research_path,limit=300)
                put(self.path,'equity_memory_sync',{'at':store.stamp(),**eq_mem})
            except Exception as exc:
                put(self.path,'equity_memory_sync',{'at':store.stamp(),'status':'failed','error':type(exc).__name__})
            try:
                from .company_knowledge import rebuild_index
                kg_res=rebuild_index(self.research_path)
                put(self.path,'company_knowledge_index',{'at':store.stamp(),**kg_res})
            except Exception as exc:
                put(self.path,'company_knowledge_index',{'at':store.stamp(),'status':'failed','error':type(exc).__name__})
            with store.connect(self.research_path,readonly=True) as db:
                observed_total=db.execute("SELECT COUNT(*) FROM research_prospective_outcomes WHERE state LIKE 'observed%'").fetchone()[0]
            put(self.path,'observations',{'checked_at':value['checked_at'],'tasks_checked':len(value['results']),
                'observed':observed_total,'newly_observed':sum(r['status'].startswith('observed') for r in value['results']),
                'next_check_epoch':time.time()+(60 if value.get('pending_before_batch',0)>len(value['results']) else 600),
                'market_acquisition':get(self.path,'market',{'status':'no_identified_pending_company'})})
        if controls(self.path)['historical']:
            with store.connect(self.path,readonly=True) as db:
                cutoff=(datetime.now(timezone.utc)-timedelta(hours=controls(self.path)['max_alert_age_hours'])).isoformat()
                fresh_waiting=db.execute("""SELECT 1 FROM live_jobs j JOIN live_news n ON n.id=j.event_id
                    WHERE j.stage IN ('fast','deep') AND j.state='pending' AND j.due<=?
                    AND julianday(n.published_at)>=julianday(?) LIMIT 1""",(time.time(),cutoff)).fetchone()
            if not fresh_waiting:
                self.historical();self.historical_document()
                job=claim(self.path,'monitor_history')
                if job:
                    from .historical_library import backfill_one
                    args=json.loads(job['payload'])
                    state=backfill_one(args['ticker'],args['category'],args['cutoff'])
                    finish(self.path,job,'completed',state)
        # Storage cleanup has a separate low-priority worker and exact whitelist.
        pj_state=get(self.path,'paper_journal_settle',{})
        if pj_state.get('next_check_epoch',0)<=time.time():
            try:
                import sys as _sys
                dw_root = ROOT / '2.0'
                if str(dw_root) not in _sys.path:
                    _sys.path.append(str(dw_root))
                from driftwatch import paper_journal as pj
                pj_res = pj.settle_due_trades(max_per_run=10)
                put(self.path,'paper_journal_settle',{**pj_res,'next_check_epoch':time.time()+300})
            except Exception as exc:
                put(self.path,'paper_journal_settle',{'error':type(exc).__name__,'next_check_epoch':time.time()+300})
        import gc; gc.collect()

    def storage_housekeeping(self):
        if operation.snapshot(self.path,DEFAULTS)['intent']['mode']!='RUNNING':return
        state=get(self.path,'storage_housekeeping',{})
        if state.get('next_check_epoch',0)>time.time():return
        try:
            from tools import storage_housekeeping as house
            report=house.run(delete=True)
            report['sqlite']=house.database_maintenance()
            if report['disk_free_bytes']>=2*1024**3:
                report['backup']=house.backup_small_databases()
            else:
                report['backup']={'skipped':'less_than_2_gib_free'}
            sizes={name:(ROOT/'runtime'/name).stat().st_size for name in house.DATABASES
                   if (ROOT/'runtime'/name).is_file()}
            previous=state.get('database_bytes') or {}
            put(self.path,'storage_housekeeping',{'status':'completed','at':store.stamp(),
                'disk_utilization_pct':report['disk_utilization_pct'],
                'disk_free_bytes':report['disk_free_bytes'],
                'database_bytes':sizes,
                'database_growth_bytes':{name:size-previous[name] for name,size in sizes.items()
                                         if name in previous},
                'growth_forecast':report.get('growth_forecast'),
                'deleted_files':report['deleted_files'],'backup':report['backup'],
                'next_check_epoch':time.time()+86400})
        except Exception as exc:
            put(self.path,'storage_housekeeping',{'status':'failed',
                'error_category':type(exc).__name__,'at':store.stamp(),
                'next_check_epoch':time.time()+3600})

    def market(self):
        """Independent directory, calendar and batched quotes, no generative dependency."""
        if not controls(self.path)['collectors']:return
        from . import product
        product.initialize()
        if product.state('sources').get('next_attempt_epoch',0)<=time.time():product.refresh_sources()
        if product.state('market').get('next_attempt_epoch',0)<=time.time():product.refresh_market()
        from .market_universe import refresh_if_due
        refresh_if_due()

    def qualify(self):
        if not controls(self.path)['research']:return
        current=get(self.path,'qualification',{})
        if current.get('next_attempt_epoch',0)>time.time():return
        with store.connect(self.path,readonly=True) as db:
            cutoff=(datetime.now(timezone.utc)-timedelta(hours=controls(self.path)['max_alert_age_hours'])).isoformat()
            fresh_waiting=db.execute("""SELECT 1 FROM live_jobs j JOIN live_news n ON n.id=j.event_id
                WHERE j.stage IN ('fast','deep','resolution') AND j.state='pending' AND j.due<=?
                AND julianday(COALESCE(n.published_at,n.acquired_at))>=julianday(?) LIMIT 1""",(time.time(),cutoff)).fetchone()
        if fresh_waiting:
            put(self.path,'qualification',{**current,'status':'yielded_to_live_queue','next_attempt_epoch':time.time()+300})
            return
        from tools.model_routing import qualify_next_candidate
        model=qualify_next_candidate(max_calls=2)
        put(self.path,'qualification',{'last_model':model,'at':store.stamp(),'next_attempt_epoch':time.time()+1800})

    def schedule_news_observation(self,event,assessment):
        universe=json.loads((ROOT/'research/universe.json').read_text())['companies']
        normalized=lambda s:re.sub('[^a-z0-9]','',s.lower().replace('limited',''))
        name=normalized(event['title'])
        company=next((c['id'] for c in universe if normalized(c['name'])==name),None)
        if not company and name=='icicibank':company='icici_bank'
        if not company:
            from .product import resolve_identity
            identity=event.get('security_identity') or resolve_identity(event)
            if identity:company=identity['ticker']
        if not company:return
        try:
            from .memory_sync import equity_assessment
            result=equity_assessment(self.memory_path,event,assessment,company)
            put(self.path,'equity_memory_sync',{'at':store.stamp(),**result})
        except Exception as exc:
            # Existing prospective observation must proceed even if compact
            # memory rejects missing or late evidence; keep a visible failure.
            put(self.path,'equity_memory_sync',{'at':store.stamp(),'status':'failed',
                'error_category':type(exc).__name__})
        with store.connect(self.research_path) as db:
            for horizon in ('30_minutes','1_session','5_sessions','20_sessions'):
                task={'assessment_id':assessment['id'],'company_id':company,'horizon':horizon,
                    'entry_not_before':assessment['earliest_entry_not_before'],'entry_time':None,
                    'status':'pending_future_market_data','benchmark':'Nifty 50','sector_benchmark':'pending',
                    'costs_bps':[20,50,100],'corporate_action_adjustments':'unverified','independently_verified_label':False,
                    'observation_kind':'official_news_no_fundamental_hypothesis','market_direction_prediction':None}
                task['news_disposition']=event.get('importance',{}).get('decision') or event.get('screen_status')
                db.execute('INSERT OR IGNORE INTO research_prospective_outcomes VALUES(?,?,?,?)',
                    (store.fingerprint(task),assessment['id'],'pending_future_market_data',store.encode(task)))

    def collect_outcome_prices(self):
        if controls(self.path)['historical'] and operation.snapshot(self.path)['intent']['mode']=='RUNNING':
            self.acquire_pending_prices()

    def acquire_pending_prices(self):
        from .smartapi import SmartAPI,resolve,load_master,sanitized
        from tools.complete_intelligence_cycles import company_symbols
        from zoneinfo import ZoneInfo
        with store.connect(self.research_path,readonly=True) as db:
            tasks=[json.loads(r[0]) for r in db.execute("SELECT payload FROM research_prospective_outcomes WHERE state NOT LIKE 'observed%'")]
        now=datetime.now(timezone.utc);symbols=company_symbols()
        matured=[t for t in tasks if utc(t['entry_not_before'])<=now and t['company_id'] in symbols]
        if not matured:return
        earliest=min(utc(t['entry_not_before']) for t in matured)
        if now<earliest+timedelta(minutes=30):return
        diagnostic=[]
        try:
            master=load_master()
            api=SmartAPI(base='https://apiconnect-v2.angelone.in',observer=diagnostic.append)
            pending_symbols=sorted({symbols[t['company_id']] for t in matured})
            cursor=get(self.path,'outcome_price_rotation',0)%len(pending_symbols)
            # Acquire the benchmark before a stock can exhaust provider capacity.
            # One stock per resumable batch limits burst traffic; completed source
            # receipts survive a later failure without masquerading as fresh data.
            wanted=['Nifty 50']+(pending_symbols[cursor:]+pending_symbols[:cursor])[:1]
            put(self.path,'outcome_price_rotation',cursor+1)
            for symbol in wanted:
                if self.stop_event.is_set():return
                exchange='NSE'
                try:identity=resolve(master,exchange,symbol)
                except ValueError:
                    exchange='BSE';identity=resolve(master,exchange,symbol)
                start=max(earliest-timedelta(days=2),now-timedelta(days=90))
                if self.stop_event.wait(10):return
                rows=api.candles(exchange,identity['token'],'ONE_DAY',start,now)
                batch=store.fingerprint([identity,rows,store.stamp()])
                payload={'identity':identity,'rows':rows,'fresh_acquisition':True,'adjustment':'unknown'}
                sid='live-prices-'+batch[:24]
                sha=store.source(self.research_path,sid,'fresh_market',api.base+'/rest/secure/angelbroking/historical/v1/getCandleData',
                    store.encode(payload).encode(),{'symbol':symbol,'batch':batch,'fresh':True},'application/json')
                with store.connect(self.research_path) as db:
                    for values in rows:
                        if len(values)!=6:raise ValueError('Unexpected market row')
                        bar=dict(zip(('timestamp','open','high','low','close','volume'),values))
                        if not all(isinstance(bar[k],(int,float)) and math.isfinite(bar[k]) and bar[k]>0 for k in ('open','high','low','close')):raise ValueError('Invalid provider price')
                        day=utc(bar['timestamp']).astimezone(ZoneInfo('Asia/Kolkata')).date().isoformat()
                        normalized={'symbol':symbol,'day':day,'bar':bar,'source_id':sid,'source_sha256':sha,'adjustment':'unknown'}
                        db.execute('INSERT OR IGNORE INTO research_prices VALUES(?,?,?,?)',(batch,symbol,day,store.encode(normalized)))
                if self.stop_event.wait(10):return
                intraday=api.candles(exchange,identity['token'],'FIVE_MINUTE',max(earliest-timedelta(days=1),now-timedelta(days=10)),now)
                ibatch=store.fingerprint([identity,intraday,store.stamp()]);isid='live-intraday-'+ibatch[:24]
                isha=store.source(self.research_path,isid,'fresh_market_intraday',api.base+'/rest/secure/angelbroking/historical/v1/getCandleData',
                    store.encode({'identity':identity,'rows':intraday,'fresh_acquisition':True}).encode(),{'symbol':symbol,'interval':'FIVE_MINUTE'},'application/json')
                with store.connect(self.research_path) as db:
                    for values in intraday:
                        if len(values)!=6:raise ValueError('Unexpected intraday row')
                        bar=dict(zip(('timestamp','open','high','low','close','volume'),values));at=utc(bar['timestamp'])
                        if not all(isinstance(bar[k],(int,float)) and math.isfinite(bar[k]) and bar[k]>0 for k in ('open','high','low','close')):raise ValueError('Invalid intraday price')
                        if at.second or at.microsecond or at.minute%5:raise ValueError('Off-grid intraday timestamp')
                        if not '09:15'<=at.astimezone(ZoneInfo('Asia/Kolkata')).strftime('%H:%M')<'15:30' or at+timedelta(minutes=5)>now:continue
                        normalized={'symbol':symbol,'bar':bar,'source_id':isid,'source_sha256':isha,'adjustment':'unknown'}
                        db.execute('INSERT OR IGNORE INTO research_intraday_prices VALUES(?,?,?,?)',(ibatch,symbol,at.isoformat(),store.encode(normalized)))
            put(self.path,'market',{'status':'fresh_daily_acquisition','at':store.stamp(),'diagnostic':diagnostic})
        except Exception as exc:put(self.path,'market',{'status':'failed_no_cache_fallback','at':store.stamp(),'reason':sanitized(str(exc)),'diagnostic':diagnostic})

    def historical(self):
        # Slow official issuer-index refresh for underrepresented companies. It is
        # evidence acquisition, never an automatic approval or model promotion.
        from tools.epc_backfill import Acquisition,PAGES,links
        state=get(self.path,'historical',{})
        if state.get('next_check_epoch',0)>time.time():return
        companies=('SKIPPER','TRANSRAILL','BAJEL','TECHNOE','IRCON');company=companies[state.get('cursor',0)%len(companies)]
        acq=Acquisition(self.research_path);url=PAGES[company][0]
        result={'company':company,'checked_at':store.stamp(),'cursor':state.get('cursor',0)+1,'next_check_epoch':time.time()+3600,
            'eligible_records_added':0,'independent_approvals_added':0,'model_retrained':False}
        try:
            content,ctype,_=acq.fetch(url,reuse=False)
            sid='live-history-index-'+store.fingerprint(content)[:24]
            store.source(self.research_path,sid,'live_historical_index',url,content,{'company':company,'collected_at':store.stamp()},ctype)
            leads=list(links(content,url))[:30];result.update(status='index_acquired_pending_dated_document_verification',leads=len(leads),source_id=sid)
            for lead in leads:
                if re.search(r'result|financial|presentation|annual|order|contract',lead.get('title','')+' '+lead.get('context',''),re.I):
                    queue(self.path,store.fingerprint([company,lead['url']]),'historical_document',payload={'company':company,**lead,'archive_source_id':sid,'publication_verified':False})
        except Exception as exc:result.update(status='source_failed',reason=type(exc).__name__)
        put(self.path,'historical',result)

    def historical_document(self):
        from tools.epc_backfill import Acquisition,MANIFEST,PRIORITY,FINANCIAL
        job=claim(self.path,'historical_document')
        if not job:return
        lead=json.loads(job['payload'])
        if not MANIFEST.is_file():
            # Fresh cloud has no Windows EPC manifest. Retain the dated source
            # in its own research DB without inventing a legacy candidate row.
            try:
                content,ctype,_=Acquisition(self.research_path).fetch(lead['url'],reuse=False)
                if not content.startswith((b'%PDF',b'PK')):
                    raise ValueError('Expected official PDF or office document')
                sha=store.fingerprint(content)
                sid='cloud-history-'+sha[:24]
                store.source(self.research_path,sid,'official_historical_document',lead['url'],content,
                             {'company':lead.get('company'),'publication_verified':False},ctype)
                finish(self.path,job,'completed','Retained official source; dated eligibility still unverified',
                       payload={'source_id':sid,'source_sha256':sha})
            except Exception as exc:
                finish(self.path,job,'failed','Historical source acquisition failed: '+type(exc).__name__)
            return
        manifest=json.loads(MANIFEST.read_text(encoding='utf-8'))
        if any(d['url']==lead['url'] for d in manifest['documents']):
            finish(self.path,job,'completed','Document already retained; no duplicate download');return
        try:
            content,ctype,_=Acquisition(self.research_path).fetch(lead['url'],reuse=False)
            if not content.startswith((b'%PDF',b'PK')):raise ValueError('Expected official PDF or office document')
            company=next(c for c in manifest['universe']['companies'] if c['id']==lead['company'])
            candidate={**lead,'symbol':company['symbol'],'segment':company['segment'],
                'priority':bool(PRIORITY.search(lead['title'])),'financial':bool(FINANCIAL.search(lead['title'])),
                'id':store.fingerprint([lead['company'],lead['url'],lead['title']]),'outside_title_window':False}
            sid='epc-document-'+company['id']+'-'+store.fingerprint([lead['url'],store.fingerprint(content)])[:20]
            sha=store.source(self.research_path,sid,'epc_document',lead['url'],content,{'company':company['id'],'candidate_id':candidate['id']},ctype)
            manifest['documents'].append({**candidate,'source_id':sid,'sha256':sha,'cache_reused_explicitly':False})
            manifest['candidates'].append(candidate)
            temporary=MANIFEST.with_suffix('.live-tmp');temporary.write_text(json.dumps(manifest,ensure_ascii=False),encoding='utf-8');temporary.replace(MANIFEST)
            finish(self.path,job,'completed','Official document acquired; publication/scope still require eligibility checks',payload={'source_id':sid})
            put(self.path,'learning_refresh',{'state':'new_document_pending_eligibility','at':store.stamp(),'source_id':sid})
            self.refresh_learning()
        except Exception as exc:finish(self.path,job,'failed',type(exc).__name__)

    def refresh_learning(self):
        import subprocess, sys
        state=get(self.path,'learning_refresh',{})
        if state.get('next_check_epoch',0)>time.time():return
        python=Path(sys.executable)
        try:
            r=subprocess.run([str(python),'-m','tools.refresh_live_learning'],cwd=ROOT,capture_output=True,text=True,timeout=240)
            subprocess.run([str(python),'-m','tools.train_local_classifier'],cwd=ROOT,capture_output=True,text=True,timeout=180)
            put(self.path,'learning_refresh',{'state':'checked' if r.returncode==0 else 'failed','at':store.stamp(),
                'details':r.stdout[-2000:] if r.returncode==0 else 'Research refresh failed; consult retained source eligibility',
                'next_check_epoch':time.time()+86400})
        except Exception as exc:put(self.path,'learning_refresh',{'state':type(exc).__name__,'next_check_epoch':time.time()+86400})

    def status(self, *, compact=False):
        equity_mode = operating_focus.equities_enabled()
        with store.connect(self.path,readonly=True) as db:
            if compact:
                news,jobs,alerts,delivery=[],[],[],[]
            else:
                news=[{**json.loads(r['payload']),'status':r['status']} for r in db.execute('SELECT payload,status FROM live_news ORDER BY acquired_at DESC,published_at DESC LIMIT 100')]
                jobs=[dict(r) for r in db.execute('SELECT * FROM live_jobs ORDER BY due DESC LIMIT 100')]
                for job in jobs:job['payload']=json.loads(job['payload'])
                alerts=[dict(r) for r in db.execute('SELECT * FROM live_alerts ORDER BY created_at DESC LIMIT 30')]
                for alert in alerts:alert['payload']=json.loads(alert['payload'])
                delivery=[dict(r) for r in db.execute('SELECT * FROM live_delivery_log ORDER BY id DESC LIMIT 30')]
            states={r['key']:json.loads(r['payload']) for r in db.execute('SELECT * FROM live_state')}
            counts={'news':db.execute('SELECT COUNT(*) FROM live_news').fetchone()[0],
                'news_states':dict(db.execute('SELECT status,COUNT(*) FROM live_news GROUP BY status').fetchall()),
                'jobs':[dict(r) for r in db.execute('SELECT stage,state,COUNT(*) AS n FROM live_jobs GROUP BY stage,state')],
                'alerts':dict(db.execute('SELECT state,COUNT(*) FROM live_alerts GROUP BY state').fetchall())}
            if _IMP_DECISIONS_CACHE['val'] is not None and (time.monotonic() - _IMP_DECISIONS_CACHE['at']) < 90.0:
                counts['importance_decisions'] = _IMP_DECISIONS_CACHE['val']
            else:
                imp_dec = dict(db.execute("SELECT COALESCE(json_extract(payload,'$.importance.decision'),'not_assessed'),COUNT(*) FROM live_news GROUP BY 1").fetchall())
                _IMP_DECISIONS_CACHE['at'] = time.monotonic()
                _IMP_DECISIONS_CACHE['val'] = imp_dec
                counts['importance_decisions'] = imp_dec
            counts['duplicate_feed_sightings']=states.get('duplicate_feed_sightings',{'count':0,'since':None})
        historical_file=ROOT/'research/results/current/research_progress.json'
        historical=json.loads(historical_file.read_text(encoding='utf-8')).get('historical') if historical_file.exists() else None
        learning_file=ROOT/'research/results/live-learning/status.json'
        learning_status=json.loads(learning_file.read_text(encoding='utf-8')) if learning_file.exists() else None
        from . import market_schedule
        base={'enabled':True,'as_of':store.stamp(),'operating_focus':operating_focus.mode(),
            'market_schedule':market_schedule.current_regime(),'operation':operation.snapshot(self.path,DEFAULTS),'controls':controls(self.path),'workers':{k[7:]:v for k,v in states.items() if k.startswith('worker:')},
            'sources':{k[7:]:v for k,v in states.items() if k.startswith('source:')},'counts':counts,'news':news,'jobs':jobs,'alerts':alerts,
            'delivery_log':delivery,'model_availability':capacity(),'model_capacity_incident':states.get('model_capacity_incident'),
            'third_gemini':{'configured':bool(os.getenv('premium_api_key','').strip()),
                            'enabled_for_inference':'premium' in inference_credentials()},
            'historical_learner':historical,'historical_refresh':states.get('historical'),
            'telegram_delivery_capacity':states.get('telegram_delivery_capacity'),
            'market_cap_universe':(self._equity_market_cap_universe() if equity_mode
                                   else {'status':'not_applicable_to_current_mode'}),
            'outcomes':states.get('observations'),'limits':['General unfamiliar-company search unavailable','Historical-review leads require dated source and financial-scope verification',
                'No automatic model promotion; independent labels remain separate','Unknown Telegram receipts are never automatically resent'],
            'worker_supervision':{'alive':{k:t.is_alive() for k,t in self.worker_threads.items()},'recoveries':{k.split(':',1)[1]:v for k,v in states.items() if k.startswith('worker_recovery:')}},
            'learning_refresh':states.get('learning_refresh'),'general_learning_feedback':states.get('general_learning_feedback'),'experimental_learning_status':learning_status,'process_id':os.getpid(),
            'storage_housekeeping':states.get('storage_housekeeping'),
            'compact_memory':self._compact_memory_status(),
            'delivery_hold':os.getenv('SIGNALDESK_DELIVERY_HOLD')=='1',
            'paper_research':True,'real_trading':False,'predictive_alerts':False,'market_reaction_probability':None}
        if not compact and operating_focus.commodities_enabled():
            base.update(natural_gas_storage=commodity.status(),commodity_context=commodity_sources.context_status(),
                commodity_market=commodity_market.history(),commodity_importance=commodity_alerts.assess(),
                commodity_outlook=commodity_outlook.history(limit=1))
        elif not compact:
            base['commodity_status']={'status':'disabled','operating_focus':operating_focus.mode()}
        return base

    @staticmethod
    def _equity_market_cap_universe():
        from . import product
        return product.state('market_cap_universe')

    def _compact_memory_status(self):
        if not self.memory_path.is_file():return {'status':'not_initialized'}
        try:
            with store.connect(self.memory_path,readonly=True) as db:
                return {'status':'available',
                    'events':db.execute('SELECT COUNT(*) FROM memory_events').fetchone()[0],
                    'frozen_assessments':db.execute('SELECT COUNT(*) FROM memory_assessments').fetchone()[0],
                    'observed_horizons':db.execute('SELECT COUNT(*) FROM memory_outcomes').fetchone()[0],
                    'retrospective_legacy':db.execute('SELECT COUNT(*) FROM memory_legacy').fetchone()[0],
                    'validated_feedback':db.execute('SELECT COUNT(*) FROM memory_feedback WHERE validated=1').fetchone()[0]}
        except sqlite3.Error as exc:
            return {'status':'unavailable','error_category':type(exc).__name__}
