"""Bounded operational projection. No worker startup, schema creation or raw payloads."""
import json
import os
import shutil
import sqlite3
from datetime import datetime, timezone

from . import market_schedule, research_store, runtime_version
from .delivery_budget import usage


def status(root, live_path, now=None):
    now = now or datetime.now(timezone.utc)
    regime = market_schedule.current_regime(now)
    issues = []
    free = shutil.disk_usage(root).free
    # The deploy tool writes this estimate during local preflight. An old estimate
    # cannot certify capacity for a different archive or database inventory.
    estimate = root / 'runtime/deploy-capacity.json'
    need = None
    try:
        if estimate.is_file() and 0 <= now.timestamp()-estimate.stat().st_mtime < 86400:
            need = int(json.loads(estimate.read_text())['required_bytes'])
    except (ValueError, KeyError, TypeError, OSError):
        need = None

    def issue(title, action, since=None, success=None):
        issues.append(dict(title=title, action=action, since=since, success=success))

    if free < max(3*1024**3, need or 0):
        issue('Update blocked by disk space', 'Verify rollback copies and review disk usage.')
    elif need is None:
        issue('Deployment capacity unverified', 'Run the read-only preflight for the proposed archive.')
    data = dict(checked=now.isoformat(), attention=issues, free=free, required=need,
                build=runtime_version.LOADED_BACKEND, market_open=regime['nse_open'],
                freshness={}, held={}, pending=None, last=None, usage={}, limits={}, cards=[])
    try:
        with research_store.connect(live_path,readonly=True) as db:
            db.execute('PRAGMA query_only=ON')
            db.execute('BEGIN')
            states = {r[0]:json.loads(r[1]) for r in db.execute(
                "SELECT key,payload FROM live_state WHERE key IN ('controls','focus_watch','operation_intent') OR key LIKE 'source:%'")}
            settings = states.get('controls',{})
            last = db.execute("SELECT max(at) FROM live_delivery_log WHERE status='sent' AND json_extract(payload,'$.message_id') IS NOT NULL").fetchone()[0]
            data.update(last=last, usage=usage(db,now),limits={
                key:min(settings.get('daily_alert_limit',20),settings.get(name,default))
                for key,name,default in [('equities','equity_daily_alert_limit',15),
                                         ('commodities','commodity_daily_alert_limit',6)]})
            data['held']=dict(db.execute("""SELECT state,count(*) FROM live_alerts
                WHERE state LIKE 'held_%' OR state='delivery_unknown' GROUP BY state"""))
            if (states.get('operation_intent') or {}).get('mode') in ('STOPPED','PAUSED'):
                issue('Live checks intentionally paused','Check the configured operating mode.',success=last)
            if not settings.get('telegram') or os.getenv('SIGNALDESK_DELIVERY_HOLD')=='1':
                issue('Delivery paused', 'Check delivery controls.',success=last)
            elif data['held'].get('delivery_unknown'):
                issue('Some deliveries lack confirmation','Reconcile receipts before retrying.',success=last)
            from .notification_policy import suppression_reason
            from .news_importance import VERSION
            for row in db.execute("""SELECT a.created_at,a.level,a.payload,n.published_at FROM live_alerts a
                    LEFT JOIN live_news n ON n.id=a.event_id WHERE a.state IN ('pending','retry')
                    AND a.due<=? AND NOT EXISTS (SELECT 1 FROM live_delivery_log l WHERE l.alert_id=a.id
                    AND l.status IN ('sent','delivery_unknown')) ORDER BY a.created_at""",(now.timestamp(),)):
                created, level, raw, published = row
                alert=json.loads(raw)
                if suppression_reason(alert,level) or not settings.get('level'+str(level),True):
                    continue
                notice=alert.get('commodity_notice') or {}
                channel='commodities' if notice else 'equities'
                gate=alert.get('importance') or {}
                if level and data['usage'][channel]>=data['limits'][channel]:
                    continue
                if level and not notice and gate and (gate.get('version')!=VERSION or gate.get('decision')!='deliver'):
                    continue
                public=notice.get('as_of') or published
                if level and (not public or not 0 <= (now-datetime.fromisoformat(public)).total_seconds() <=
                              min(18 if notice else 1e6,settings.get('max_alert_age_hours',24))*3600):
                    continue
                data['pending']=created
                if now.timestamp()-datetime.fromisoformat(created).timestamp()>600:
                    issue('Delivery waiting over 10 minutes','Inspect the delivery queue.',created,last)
                break
            for key in ('equities','commodities'):
                if data['usage'][key]>=data['limits'][key]:
                    issue(key.title()+' daily quota reached','Review the queue after midnight IST.',success=last)
            watch=states.get('focus_watch',{})
            data['freshness']['Focus quotes']=watch.get('checked_at') if watch.get('quoted') else None
            checked=watch.get('checked_at')
            if data['market_open'] and checked and now.timestamp()-datetime.fromisoformat(checked).timestamp()>300:
                issue('Focus checks are stale','Check the quote worker heartbeat.',checked,data['freshness']['Focus quotes'])
            elif data['market_open'] and not watch.get('checked_at'):
                issue('Focus checks unconfirmed','Check the focus worker and its last heartbeat.')
            elif data['market_open'] and watch.get('tracked') and not watch.get('quoted'):
                issue('Quotes unavailable during session','Check exchange timestamps and quote access.',watch.get('checked_at'))
            for key, state in states.items():
                if key.startswith('source:') and key[7:] in ('nse','bse','rbi'):
                    success=state.get('last_success_at')
                    data['freshness'][key[7:].upper()]=success
                    if state.get('failures',0)>=3:
                        issue(key[7:].upper()+' disclosures may be late','Check the source connection.',
                              state.get('last_attempt'),success)
            from .filing_evidence import VERSION as parser_version
            for row in db.execute("""SELECT json_extract(payload,'$.importance.filing'),
                    json_extract(payload,'$.importance.issuer.name'),
                    coalesce(json_extract(payload,'$.earliest_published_at'),published_at),
                    json_extract(payload,'$.importance.why_it_matters'),json_extract(payload,'$.importance.next_test'),
                    json_extract(payload,'$.importance.counterevidence'),json_extract(payload,'$.importance.unknowns'),
                    json_extract(payload,'$.canonical_id')
                    FROM live_news WHERE json_type(payload,'$.importance.filing')='object'
                    ORDER BY published_at DESC LIMIT 6"""):
                fact=json.loads(row[0])
                if fact.get('version')!=parser_version:
                    continue
                if fact.get('category')=='review' or not fact.get('summary'):
                    issue('Filing withheld for review','Check the original table against the extracted fields.',row[2])
                    continue
                url=fact.get('source_url','') or ''
                if row[7] and any(c.get('cluster')==row[7] for c in data['cards']):
                    continue
                if url.startswith(('https://www.bseindia.com/','https://nsearchives.nseindia.in/')):
                    data['cards'].append(dict(issuer=row[1],summary=fact['summary'],url=url,public=row[2],
                                              missing=fact.get('missing'),cluster=row[7],why=row[3],next=row[4],
                                              contrary=json.loads(row[5] or '[]'),gaps=json.loads(row[6] or '[]')))
            if db.execute("SELECT 1 FROM live_alerts WHERE state IN ('pending','retry') AND json_type(payload,'$.capacity_notice')='object' LIMIT 1").fetchone():
                issue('Model review delayed','Check provider capacity and the next retry.')
    except (sqlite3.Error,ValueError,TypeError):
        issue('Delivery status unavailable','Check the live database connection.')
    try:
        with research_store.connect(root/'runtime/commodity.sqlite3',readonly=True) as db:
            for series,at in db.execute("SELECT series,max(acquired_at) FROM commodity_context_versions WHERE series IN ('crude_oil','natural_gas','position_quotes','gas_weather') GROUP BY series"):
                if series in ('crude_oil','natural_gas','position_quotes','gas_weather'):
                    data['freshness'][series.replace('_',' ').title()]=at
            for key,payload in db.execute("SELECT key,payload FROM commodity_source_state WHERE key='poll'"):
                poll=json.loads(payload)
                if poll.get('next_poll_epoch') and now.timestamp()>float(poll['next_poll_epoch'])+900:
                    issue('Inventory check overdue','Check release polling and the last provider response.',
                          poll.get('last_attempt_at'),poll.get('last_success_at'))
                if poll.get('source_status')=='unavailable':
                    issue('Inventory checks interrupted','Inspect the official release feed.',
                          poll.get('last_attempt_at'),poll.get('last_success_at'))
    except (sqlite3.Error,ValueError):
        issue('Commodity freshness unavailable','Check the commodity store.')
    return data
