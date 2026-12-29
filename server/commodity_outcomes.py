"""Idempotent, contract-specific experimental follow-up for frozen commodity assessments."""
import json
import math
from datetime import datetime, timedelta, timezone

from . import commodity, market_schedule, commodity_sources as sources, research_store as store
from .public_research import utc
from .smartapi import SmartAPI, load_master, load_env
from .commodity_market import exact_contract

HORIZONS = {'5m': 5, '15m': 15, '30m': 30, '60m': 60, '120m': 120, '240m': 240}


TERMINAL_STATUSES = ('observed', 'contract_expired_before_horizon', 'market_closed_no_bars')


def initialize(path=commodity.DB):
    commodity.initialize(path)
    with store.connect(path) as db:
        db.execute('''CREATE TABLE IF NOT EXISTS commodity_outcome_horizons(
            assessment_id TEXT NOT NULL, contract_symbol TEXT NOT NULL,
            contract_token TEXT NOT NULL, contract_expiry TEXT NOT NULL,
            horizon TEXT NOT NULL, status TEXT NOT NULL, target_at TEXT NOT NULL,
            observed_at TEXT, raw_candles_sha256 TEXT, payload TEXT NOT NULL,
            PRIMARY KEY(assessment_id,contract_symbol,horizon))''')
        db.execute('CREATE INDEX IF NOT EXISTS commodity_outcomes_status_idx ON commodity_outcome_horizons(status, assessment_id, contract_symbol, horizon)')
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='commodity_assessment_ledger'").fetchone():
            db.execute('CREATE INDEX IF NOT EXISTS commodity_ledger_captured_idx ON commodity_assessment_ledger(captured_at)')


def next_session_close(event_at):
    local=event_at.astimezone(market_schedule.IST)
    day=local.date()+timedelta(days=1)
    for _ in range(14):
        probe=datetime(day.year,day.month,day.day,12,tzinfo=market_schedule.IST)
        if market_schedule.is_mcx_open(probe):
            hour,minute=market_schedule.mcx_session_close_ist(probe)
            return datetime(day.year,day.month,day.day,hour,minute,tzinfo=market_schedule.IST).astimezone(timezone.utc)
        day+=timedelta(days=1)
    return None


def targets(event_at):
    out={name:event_at+timedelta(minutes=minutes) for name,minutes in HORIZONS.items()}
    out['next_session']=next_session_close(event_at)
    return out


def measure(bars, event_at, target_at, direction):
    """Use a completed pre-event 5m bar and the bar completed at target."""
    parsed=[]
    for row in bars:
        try:
            at=utc(row[0]);hi,lo,close=map(float,(row[2],row[3],row[4]))
            if min(hi,lo,close)>0 and math.isfinite(hi+lo+close):
                parsed.append((at,hi,lo,close))
        except (IndexError,TypeError,ValueError):
            continue
    parsed.sort(key=lambda x:x[0])
    pre=[b for b in parsed if b[0]+timedelta(minutes=5)<=event_at and event_at-b[0]<=timedelta(minutes=20)]
    post=[b for b in parsed if b[0]<target_at<=b[0]+timedelta(minutes=5)]
    if not pre or not post:
        return {'status':'missing_bars','pre_bar_at':pre[-1][0].isoformat() if pre else None,
                'target_bar_at':post[-1][0].isoformat() if post else None}
    entry=pre[-1][3];last=post[-1][3]
    path=[b for b in parsed if event_at<=b[0]<target_at]
    if not path:path=post
    up=max((b[1]/entry-1)*100 for b in path)
    down=min((b[2]/entry-1)*100 for b in path)
    sign=1 if direction=='potentially_positive' else -1 if direction=='potentially_negative' else 0
    return {'status':'observed','entry_candle_close':entry,'target_candle_close':last,
            'return_pct':round((last/entry-1)*100,4),
            'max_up_pct':round(up,4),'max_down_pct':round(down,4),
            'mfe_pct':round(max(0,up if sign>0 else -down),4) if sign else None,
            'mae_pct':round(max(0,-down if sign>0 else up),4) if sign else None,
            'pre_bar_at':pre[-1][0].isoformat(),'target_bar_at':post[-1][0].isoformat()}


def _select_fair_batch(due_groups: dict[str, list], limit: int) -> list[str]:
    """Fair interleaved due-time scheduling: prevents starving oldest overdue records AND serves newest live records.

    - Half of the batch (floor(limit/2), at least 1 when limit>=2) is taken from the OLDEST overdue
      unfinished due_at ASC so historical horizons always drain cleanly across thousands of assessments.
    - Remaining slots are taken from the NEWEST newly-due due_at DESC so live assessments get low-latency feedback.
    """
    if not due_groups or limit <= 0:
        return []
    ordered_oldest = sorted(
        due_groups.keys(),
        key=lambda aid: (min(t for _, _, t in due_groups[aid]), due_groups[aid][0][0]['captured_at'], aid),
    )
    if limit == 1 or len(ordered_oldest) <= limit:
        return ordered_oldest[:limit]
    oldest_quota = max(1, limit // 2)
    selected = list(ordered_oldest[:oldest_quota])
    selected_set = set(selected)
    ordered_newest = sorted(
        (aid for aid in due_groups if aid not in selected_set),
        key=lambda aid: (max(t for _, _, t in due_groups[aid]), due_groups[aid][0][0]['captured_at'], aid),
        reverse=True,
    )
    selected.extend(ordered_newest[:limit - len(selected)])
    return selected


def tick(path=commodity.DB, *, now=None, client=None, master=None, limit=3, force=False,
         assessment_ids=None, lookback_days=30):
    """Fair, durable, due-time-based outcome scheduler; never starves old or new assessments."""
    now=now or datetime.now(timezone.utc)
    initialize(path)
    state=sources.source_state(path,'outcome_horizons')
    if not force and state.get('next_poll_epoch',0)>now.timestamp():
        return state.get('summary') or {'deferred':True}
    retry_map = dict((sources.source_state(path, 'outcome_horizons_retry') or {}).get('by_assessment') or {})
    # Prune expired retry entries
    retry_map = {k: v for k, v in retry_map.items() if float(v) > now.timestamp()}
    cutoff_iso = (now - timedelta(days=lookback_days)).isoformat()
    with store.connect(path,readonly=True) as db:
        # Query ALL assessments within lookback window (no arbitrary LIMIT 200 cap!)
        if assessment_ids is not None:
            records = [r for r in db.execute(
                'SELECT id,asset,captured_at,direction,mcx_symbol,payload FROM commodity_assessment_ledger WHERE mcx_symbol IS NOT NULL ORDER BY captured_at ASC'
            ) if r['id'] in set(assessment_ids)]
        else:
            records = list(db.execute(
                'SELECT id,asset,captured_at,direction,mcx_symbol,payload FROM commodity_assessment_ledger WHERE mcx_symbol IS NOT NULL AND captured_at>=? AND captured_at<=? ORDER BY captured_at ASC',
                (cutoff_iso, now.isoformat()),
            ))
        placeholders = ','.join('?' for _ in TERMINAL_STATUSES)
        done = {
            (r[0], r[1], r[2])
            for r in db.execute(
                f'SELECT assessment_id,contract_symbol,horizon FROM commodity_outcome_horizons WHERE status IN ({placeholders})',
                TERMINAL_STATUSES,
            )
        }
    due_groups: dict[str, list] = {}
    deferred_by_retry = 0
    total_due_horizons = 0
    for r in records:
        if not r['mcx_symbol']:
            continue
        event_at=utc(r['captured_at'])
        if event_at>now or (now-event_at)>timedelta(days=lookback_days):
            continue
        if not force and float(retry_map.get(r['id'], 0)) > now.timestamp():
            deferred_by_retry += 1
            continue
        for horizon,target in targets(event_at).items():
            if target and target+timedelta(minutes=6)<=now and (r['id'],r['mcx_symbol'],horizon) not in done:
                due_groups.setdefault(r['id'], []).append((r, horizon, target))
                total_due_horizons += 1
    if not due_groups:
        result={'due':0,'due_assessments':0,'deferred_by_retry':deferred_by_retry,'attempted':0,'observed':0}
        sources.save_source_state(path,'outcome_horizons',{'source_status':'idle','last_attempt_at':store.stamp(),
                                  'next_poll_epoch':now.timestamp()+900,'summary':result})
        return result
    try:
        if master is None:master=load_master()
        if client is None:
            load_env(commodity.DB.parents[1]/'.env')
            client=SmartAPI()
    except (OSError,RuntimeError,ValueError) as exc:
        category='instrument_master_unavailable' if master is None else (
            getattr(exc, 'failure_category', None) or 'broker_authentication_unavailable'
        )
        result={'due':total_due_horizons,'due_assessments':len(due_groups),'attempted':0,'observed':0,'failure_category':category}
        sources.save_source_state(path,'outcome_horizons',{'source_status':'unavailable',
            'last_attempt_at':store.stamp(),'failure_category':category,
            'next_poll_epoch':now.timestamp()+900,'summary':result})
        return result
    attempted=observed=0
    failures=[]
    selected_ids = _select_fair_batch(due_groups, limit)
    for aid in selected_ids:
        group = due_groups[aid]
        row=group[0][0]
        try:
            contract=exact_contract(row['mcx_symbol'],master=master)['commodity_contract']
            event_at=utc(row['captured_at'])
            # Do not roll into a successor contract; the frozen instrument is mandatory.
            if contract['asset']!=row['asset']:
                raise ValueError('Frozen contract asset mismatch')
            frozen=json.loads(row['payload'])
            initial=frozen.get('mcx_context') or {}
            if (initial.get('token') is not None and str(initial['token'])!=str(contract['token'])) or (
                initial.get('expiry') and initial['expiry']!=contract['expiry']):
                raise ValueError('Frozen contract token or expiry differs from current master')
            latest=max(t for _,_,t in group)
            bars=client.candles('MCX',str(contract['token']),'FIVE_MINUTE',event_at-timedelta(minutes=20),latest+timedelta(minutes=5))
            raw=store.encode({'contract':contract,'from':(event_at-timedelta(minutes=20)).isoformat(),
                              'to':(latest+timedelta(minutes=5)).isoformat(),'bars':bars}).encode()
            sha=store.artifact(path,'smartapi:historical-candles',raw,'application/json')
            siblings=[]
            for other in records:
                if other['id']!=aid and other['asset']==row['asset'] and abs((utc(other['captured_at'])-event_at).total_seconds())<=4*3600:
                    siblings.append(other['id'])
            timed_drivers=[d for d in frozen.get('drivers',[]) if d.get('source_time') and d.get('received_at')]
            latencies=[]
            for d in timed_drivers:
                try:latencies.append((utc(d['received_at'])-utc(d['source_time'])).total_seconds())
                except (TypeError,ValueError):pass
            batch_rows = []
            for _,horizon,target in group:
                observation=measure(bars,event_at,target,row['direction'])
                expiry_day=datetime.fromisoformat(contract['expiry']).date()
                if target.astimezone(market_schedule.IST).date()>expiry_day and observation['status']!='observed':
                    observation['status']='contract_expired_before_horizon'
                elif observation['status']=='missing_bars' and not market_schedule.is_mcx_open(target-timedelta(minutes=5)):
                    observation['status']='market_closed_no_bars'
                observation.update(assessment_id=aid,asset=row['asset'],contract=contract,
                    event_at=event_at.isoformat(),target_at=target.isoformat(),
                    raw_candles_sha256=sha,overlapping_assessment_ids=siblings,
                    duplicate_event_cluster=bool(siblings),
                    rollover_proximity=(expiry_day-event_at.astimezone(market_schedule.IST).date()).days<=3,
                    publication_to_acquisition_seconds=min(latencies) if latencies else None,
                    acquisition_to_delivery_seconds=None,
                    delivery_latency_status='not_linked_to_assessment_receipt')
                batch_rows.append((
                    aid,contract['symbol'],str(contract['token']),contract['expiry'],horizon,
                    observation['status'],target.isoformat(),store.stamp(),sha,store.encode(observation),
                ))
                attempted+=1;observed+=observation['status']=='observed'
            if batch_rows:
                with store.connect(path) as db:
                    db.executemany('''INSERT INTO commodity_outcome_horizons VALUES(?,?,?,?,?,?,?,?,?,?)
                        ON CONFLICT(assessment_id,contract_symbol,horizon) DO UPDATE SET
                        status=excluded.status,observed_at=excluded.observed_at,
                        raw_candles_sha256=excluded.raw_candles_sha256,payload=excluded.payload
                        WHERE commodity_outcome_horizons.status!='observed' ''', batch_rows)
            retry_map.pop(aid, None)
        except (RuntimeError,ValueError,IndexError,KeyError) as exc:
            # Defer only this failing assessment briefly so other due assessments never starve behind it.
            cat = 'contract_unavailable' if isinstance(exc, ValueError) else 'broker_or_data_unavailable'
            retry_map[aid] = now.timestamp() + (3600 if cat == 'contract_unavailable' else 900)
            failures.append({'assessment_id':aid,'category':cat})
            continue
    sources.save_source_state(path, 'outcome_horizons_retry', {'by_assessment': retry_map, 'updated_at': store.stamp()})
    remaining_assessments = max(0, len(due_groups) - len(selected_ids))
    result={
        'due':total_due_horizons,'due_assessments':len(due_groups),
        'remaining_due_assessments':remaining_assessments,
        'selected_ids':selected_ids,
        'attempted':attempted,'observed':observed,'failures':failures[:5],
    }
    sources.save_source_state(path,'outcome_horizons',{'source_status':'partial' if failures else 'acquired',
                              'last_attempt_at':store.stamp(),'last_success_at':store.stamp() if observed else state.get('last_success_at'),
                              'failure_category':failures[0]['category'] if failures else None,
                              'next_poll_epoch':now.timestamp()+(900 if failures else (60 if remaining_assessments > 0 else 300)),
                              'summary':result})
    return result
