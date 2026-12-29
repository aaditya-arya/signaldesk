"""Measure observed 30-minute MCX reactions around the EIA release window."""
import json
import math
import time
from datetime import datetime, timedelta, timezone

from . import commodity, commodity_sources as sources, research_store as store, market_schedule
from . import commodity_news
from .commodity_benchmarks import BENCHMARKS, asset_for_root
from .public_research import utc
from .smartapi import MASTER, SmartAPI, ProviderError, load_env, load_master, read_json

ROOTS={asset:entry['roots'][0] for asset,entry in BENCHMARKS.items()}


def exact_contract(symbol, master=None):
    symbol=symbol.strip().upper()
    available=load_master() if master is None else master
    matches=[row for row in available if row.get('symbol')==symbol and row.get('exch_seg')=='MCX'
             and row.get('instrumenttype')=='FUTCOM' and asset_for_root(row.get('name'))]
    if len(matches)!=1:
        raise ValueError('Use an exact supported MCX futures symbol from the broker instrument master')
    row=matches[0]
    expiry=datetime.strptime(row['expiry'],'%d%b%Y').date().isoformat()
    asset=asset_for_root(row['name'])
    return {'company_key':'MCX:'+symbol,'ticker':symbol,'name':row['name'],
            'commodity_contract':{'symbol':symbol,'asset':asset,'token':row['token'],'expiry':expiry,
                                  'exchange':'MCX','source_url':BENCHMARKS[asset]['mcx']}}


def active_positions(live_path, now, *, asset=None):
    with store.connect(live_path,readonly=True) as db:
        rows=db.execute("""SELECT payload FROM monitor_positions WHERE status IN ('long','short')
            AND json_type(payload,'$.commodity_contract')='object'""")
        positions=[json.loads(row[0]) for row in rows]
    local_date=now.astimezone(commodity.INDIA).date().isoformat()
    return [p for p in positions if p['commodity_contract']['expiry']>=local_date
            and (not asset or p['commodity_contract']['asset']==asset)]


def position_quotes(path, positions, *, now=None):
    if not positions:
        return
    now=now or datetime.now(timezone.utc)
    local=now.astimezone(commodity.INDIA)
    close=(23,30) if now.astimezone(commodity.EASTERN).dst() else (23,55)
    if local.weekday()>=5 or not (9,0)<=(local.hour,local.minute)<=close:
        return
    tokens={str(p['commodity_contract']['token']):p['commodity_contract'] for p in positions}

    def load():
        load_env(commodity.DB.parents[1]/'.env')
        result=SmartAPI().quotes({'MCX':list(tokens)[:50]})
        matches=[]
        stamp=store.stamp()
        for row in result.get('fetched',[]):
            contract=tokens.get(str(row.get('symbolToken')))
            if not contract or row.get('exchange')!='MCX' or row.get('tradingSymbol')!=contract['symbol']:
                continue
            price=float(row['ltp'])
            if not math.isfinite(price) or price<=0:
                continue
            published=None
            if row.get('exchFeedTime'):
                try:
                    published=datetime.strptime(row['exchFeedTime'],'%d-%b-%Y %H:%M:%S').replace(tzinfo=commodity.INDIA).isoformat()
                except ValueError:
                    pass
            matches.append({'contract':contract,'last_price':price,'feed_time':published,'acquired_at':stamp,
                 'quote_status':'recent_timestamp' if published and timedelta(seconds=-15)<=utc(stamp)-utc(published)<=timedelta(minutes=3)
                 else 'stale_or_timestamp_unverified','source':'Angel One SmartAPI FULL quote'})
        if not matches:
            raise ValueError('Broker returned no exact MCX quote for active contracts')
        sources.capture(path,'position_quotes',{'acquired_at':stamp,'quotes':matches})
        return {'matched':len(matches),'requested':len(tokens)}

    try:
        sources.run_source(path,'position_quotes',60,load,retain_summary=True)
    except (RuntimeError,ProviderError) as exc:
        sources.save_source_state(path,'position_quotes',{'source_status':'unavailable','error':type(exc).__name__,
            'next_poll_epoch':now.timestamp()+300})


def _ensure_rollover_table(path):
    with store.connect(path) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS commodity_contract_rollovers(
            id TEXT PRIMARY KEY, asset TEXT NOT NULL, rolled_at TEXT NOT NULL,
            previous_symbol TEXT, previous_expiry TEXT,
            new_symbol TEXT NOT NULL, new_expiry TEXT NOT NULL,
            reason TEXT NOT NULL, payload TEXT NOT NULL)""")


def record_rollover_if_changed(path, asset, new_contract, *, now=None):
    """Explicitly record every MCX active-contract rollover so contract changes are never silent."""
    now = now or datetime.now(timezone.utc)
    _ensure_rollover_table(path)
    state_key = f'active_contract:{asset}'
    prior = sources.source_state(path, state_key)
    if prior.get('symbol') == new_contract['symbol'] and prior.get('expiry') == new_contract['expiry']:
        return None
    reason = 'initial_contract_selection' if not prior.get('symbol') else 'expiry_rollover_window'
    entry = {
        'asset': asset,
        'rolled_at': now.isoformat(),
        'previous_symbol': prior.get('symbol'),
        'previous_expiry': prior.get('expiry'),
        'previous_token': prior.get('token'),
        'new_symbol': new_contract['symbol'],
        'new_expiry': new_contract['expiry'],
        'new_token': str(new_contract['token']),
        'reason': reason,
    }
    rid = store.fingerprint([asset, prior.get('symbol'), new_contract['symbol'], new_contract['expiry']])[:24]
    with store.connect(path) as db:
        db.execute(
            'INSERT OR IGNORE INTO commodity_contract_rollovers VALUES(?,?,?,?,?,?,?,?,?)',
            (rid, asset, entry['rolled_at'], entry['previous_symbol'], entry['previous_expiry'],
             entry['new_symbol'], entry['new_expiry'], reason, store.encode(entry)),
        )
    sources.save_source_state(path, state_key, {
        'symbol': new_contract['symbol'], 'expiry': new_contract['expiry'],
        'token': str(new_contract['token']), 'selected_at': entry['rolled_at'],
    })
    return entry


def rollover_history(path=commodity.DB, *, limit=20):
    if not path.exists():
        return []
    with store.connect(path, readonly=True) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='commodity_contract_rollovers'").fetchone():
            return []
        return [json.loads(r[0]) for r in db.execute(
            'SELECT payload FROM commodity_contract_rollovers ORDER BY rolled_at DESC LIMIT ?', (limit,)
        )]


def refresh_benchmark_quotes(path=commodity.DB, *, now=None, ws_stream=None):
    """Fetch 4 active nearest MCX benchmark quotes (preferring live WebSocket v2 ticks with REST fallback).

    Runs at most once every 30 seconds while MCX is open.
    Preserves volume & open interest, records explicit contract rollovers, and deduplicates
    unchanged snapshots so commodity.sqlite3 does not grow unboundedly.
    """
    now=now or datetime.now(timezone.utc)
    if not market_schedule.is_mcx_open(now):
        return None
    if sources.source_state(path,'mcx_benchmarks').get('next_poll_epoch',0)>now.timestamp():
        return sources.latest_context(path,'mcx_benchmarks')

    def load():
        load_env(commodity.DB.parents[1]/'.env')
        master=load_master()
        contracts={}
        for asset in ROOTS:
            try:
                c=contract_at(master,asset,now)
                record_rollover_if_changed(path, asset, c, now=now)
                contracts[str(c['token'])]={**c,'asset':asset,'benchmark':BENCHMARKS[asset]['name']}
            except ValueError:
                continue
        if not contracts:
            raise ValueError('No nearest unexpired MCX contracts resolved from instrument master')

        stamp=store.stamp()
        quotes={}
        transport_used='rest_fallback'
        # 1. Prefer fresh WebSocket v2 ticks when streaming is active
        ws_ticks = ws_stream.latest_ticks(max_age_seconds=90.0) if ws_stream is not None else {}
        missing_tokens = []
        for tok, c in contracts.items():
            tick = ws_ticks.get(('MCX', tok))
            if tick and tick.get('last_price'):
                ltp = float(tick['last_price'])
                prev_close = float(tick.get('prev_close') or 0)
                pct = round((ltp - prev_close) / prev_close * 100, 2) if prev_close > 0 else None
                feed_at = tick.get('feed_time')
                quotes[c['asset']] = {
                    'asset': c['asset'], 'symbol': c['symbol'], 'expiry': c['expiry'], 'token': c['token'],
                    'exchange': 'MCX', 'benchmark': c['benchmark'], 'last_price': ltp,
                    'prev_close': prev_close or None, 'change_pct': pct,
                    'volume': tick.get('volume'), 'open_interest': tick.get('open_interest'),
                    'total_buy_qty': tick.get('total_buy_qty'), 'total_sell_qty': tick.get('total_sell_qty'),
                    'open': tick.get('open'), 'high': tick.get('high'), 'low': tick.get('low'),
                    'feed_time': feed_at, 'acquired_at': stamp,
                    'freshness': 'fresh', 'transport': 'websocket_v2',
                    'source': 'Angel One SmartAPI WebSocket v2',
                }
                transport_used = 'websocket_v2'
            else:
                missing_tokens.append(tok)

        # 2. REST FULL-quote fallback for any tokens not covered by WebSocket
        if missing_tokens:
            result=SmartAPI().quotes({'MCX':missing_tokens})
            for row in result.get('fetched',[]):
                c=contracts.get(str(row.get('symbolToken')))
                if not c or row.get('exchange')!='MCX' or row.get('tradingSymbol')!=c['symbol']:
                    continue
                ltp=float(row.get('ltp') or 0)
                if not math.isfinite(ltp) or ltp<=0:
                    continue
                prev_close=float(row.get('close') or 0)
                pct=round((ltp-prev_close)/prev_close*100,2) if prev_close>0 and math.isfinite(prev_close) else None
                feed_at=None
                if row.get('exchFeedTime'):
                    try:
                        feed_at=datetime.strptime(row['exchFeedTime'],'%d-%b-%Y %H:%M:%S').replace(tzinfo=commodity.INDIA).isoformat()
                    except ValueError:
                        pass
                def _opt_num(val):
                    try:
                        v = float(val)
                        return v if math.isfinite(v) and v >= 0 else None
                    except (TypeError, ValueError):
                        return None
                quotes[c['asset']]={
                    'asset':c['asset'],'symbol':c['symbol'],'expiry':c['expiry'],'token':c['token'],
                    'exchange':'MCX','benchmark':c['benchmark'],'last_price':ltp,'prev_close':prev_close or None,
                    'change_pct':pct,'volume':_opt_num(row.get('tradeVolume')),
                    'open_interest':_opt_num(row.get('opnInterest') or row.get('openInterest')),
                    'total_buy_qty':_opt_num(row.get('totBuyQuan')),
                    'total_sell_qty':_opt_num(row.get('totSellQuan')),
                    'open':_opt_num(row.get('open')),'high':_opt_num(row.get('high')),'low':_opt_num(row.get('low')),
                    'feed_time':feed_at,'acquired_at':stamp,'transport':'rest_full_quote',
                    'freshness':'fresh' if feed_at and timedelta(seconds=-15)<=utc(stamp)-utc(feed_at)<=timedelta(minutes=5) else 'delayed_or_unverified',
                    'source':'Angel One SmartAPI FULL quote',
                }
        if not quotes:
            raise ValueError('Broker returned no valid MCX benchmark quotes')
        payload={'acquired_at':stamp,'transport':transport_used,'quotes':quotes}
        # Deduplicate unchanged quote batches inside commodity_context_versions (avoid 1800 identical rows/day)
        prior_batch = sources.latest_context(path, 'mcx_benchmarks') or {}
        sig_new = {a: (q.get('symbol'), q.get('last_price'), q.get('volume'), q.get('open_interest'), q.get('feed_time')) for a, q in quotes.items()}
        sig_old = {a: (q.get('symbol'), q.get('last_price'), q.get('volume'), q.get('open_interest'), q.get('feed_time')) for a, q in (prior_batch.get('quotes') or {}).items()}
        if sig_new != sig_old:
            sources.capture(path,'mcx_benchmarks',payload, store.fingerprint(['mcx_v2', sig_new]))
        return {'matched':len(quotes),'assets':sorted(quotes),'transport':transport_used}

    started=time.monotonic()
    try:
        result=load()
        sources.save_source_state(path,'mcx_benchmarks',{
            'source_status':'acquired','last_attempt_at':store.stamp(),
            'last_success_at':store.stamp(),'latency_seconds':round(time.monotonic()-started,3),
            'failure_category':None,'next_poll_epoch':now.timestamp()+30,'summary':result,
        })
        return sources.latest_context(path,'mcx_benchmarks')
    except (RuntimeError,ProviderError,ValueError,OSError) as exc:
        prior=sources.source_state(path,'mcx_benchmarks')
        category='invalid_quote'
        retry=300
        if getattr(exc, 'failure_category', None) == 'network_timeout':
            category='network_timeout_or_blocked';retry=300
        elif isinstance(exc,ProviderError):
            status=exc.detail.get('http_status')
            response=str(exc.detail.get('response','')).lower()
            if status==401 or (status==403 and any(t in response for t in ('token','session','authentication'))):
                category='authentication_failed';retry=900
            elif status==429 or 'exceeding access rate' in response:
                category='rate_limited';retry=900
            elif status in (500,502,503,504):
                category='provider_unavailable';retry=120
            else:
                category='provider_rejected';retry=900
        elif isinstance(exc,RuntimeError):
            msg = str(exc).lower()
            if 'timeout' in msg or 'unreachable' in msg:
                category='network_timeout_or_blocked';retry=300
            elif 'authentication' in msg or 'login' in msg:
                category='authentication_failed';retry=900
            else:
                category='transport_failure';retry=120
        elif isinstance(exc,OSError):
            category='transport_failure';retry=120
        elif 'credential' in str(exc).lower() or 'api key' in str(exc).lower():
            category='authentication_failed';retry=900
        elif 'instrument' in str(exc).lower() or 'contract' in str(exc).lower():
            category='instrument_unavailable';retry=3600
        sources.save_source_state(path,'mcx_benchmarks',{
            'source_status':'unavailable','failure_category':category,
            'last_success_at':prior.get('last_success_at'),
            'last_attempt_at':store.stamp(),'latency_seconds':round(time.monotonic()-started,3),
            'next_poll_epoch':now.timestamp()+retry,
        })
        return sources.latest_context(path,'mcx_benchmarks')


def quote_snapshot(path=commodity.DB, *, now=None):
    """Recompute current status; never silently present stale or closed-market quotes as LIVE."""
    now=now or datetime.now(timezone.utc)
    state=sources.source_state(path,'mcx_benchmarks')
    batch=sources.latest_context(path,'mcx_benchmarks') or {}
    open_now=market_schedule.is_mcx_open(now)
    fcat=state.get('failure_category')
    failure_status_map={
        'authentication_failed': 'AUTHENTICATION FAILED',
        'network_timeout_or_blocked': 'NETWORK BLOCKED',
        'rate_limited': 'RATE LIMITED',
        'provider_unavailable': 'PROVIDER UNAVAILABLE',
        'instrument_unavailable': 'CONTRACT UNAVAILABLE',
        'transport_failure': 'TRANSPORT FAILURE',
    }
    quotes={}
    for asset in BENCHMARKS:
        saved=(batch.get('quotes') or {}).get(asset)
        if not saved or saved.get('last_price') is None:
            item_fcat = (saved or {}).get('failure_category') or fcat
            if item_fcat and item_fcat in failure_status_map:
                missing_status = failure_status_map[item_fcat]
            elif item_fcat == 'network_timeout':
                missing_status = 'NETWORK BLOCKED'
            elif not open_now:
                missing_status = 'MARKET CLOSED'
            else:
                missing_status = 'UNAVAILABLE'
            quotes[asset]={'asset':asset,'status':missing_status,'is_live':False,
                           'last_attempt_at':state.get('last_attempt_at'),
                           'last_success_at':state.get('last_success_at'),'failure_category':item_fcat}
            continue
        try:
            feed_age=max(0,(now-utc(saved['feed_time'])).total_seconds()) if saved.get('feed_time') else None
        except (TypeError,ValueError):
            feed_age=None
        if open_now and fcat in failure_status_map:
            status=failure_status_map[fcat]
        elif not open_now:
            status='MARKET CLOSED'
        elif feed_age is None or feed_age>15*60:
            status='STALE'
        elif feed_age>3*60:
            status='DELAYED'
        else:
            status='LIVE'
        quotes[asset]={**saved,'status':status,'is_live':status=='LIVE',
                       'freshness':status.lower().replace(' ','_'),
                       'data_age_seconds':round(feed_age) if feed_age is not None else None,
                       'last_attempt_at':state.get('last_attempt_at'),
                       'last_success_at':state.get('last_success_at'),
                       'failure_category':fcat,
                       'next_retry_epoch':state.get('next_poll_epoch'),
                       'collector_latency_seconds':state.get('latency_seconds')}
    return {**batch,'quotes':quotes,'source_status':state.get('source_status'),
            'last_attempt_at':state.get('last_attempt_at'),'last_success_at':state.get('last_success_at'),
            'failure_category':fcat,'next_retry_epoch':state.get('next_poll_epoch'),
            'rollovers':rollover_history(path, limit=8)}


def contract_at(master, asset, start):
    local_day=start.astimezone(commodity.INDIA).date()
    candidates=[]
    for row in master:
        if row.get('name')!=ROOTS[asset] or row.get('exch_seg')!='MCX' or row.get('instrumenttype')!='FUTCOM':
            continue
        try:
            expiry=datetime.strptime(row['expiry'],'%d%b%Y').date()
        except (ValueError,KeyError):
            continue
        if 0<(expiry-local_day).days<=100:
            candidates.append((expiry,row))
    if not candidates:
        raise ValueError('No current MCX instrument-master match for the event window')
    expiries=sorted({day for day,_ in candidates})
    expiry=expiries[0]
    # Promote next liquid contract when nearest contract is inside the 3-day rollover window
    if (expiry-local_day).days<=3 and len(expiries)>=2:
        expiry=expiries[1]
    nearest=[row for day,row in candidates if day==expiry]
    if len(nearest)!=1:
        raise ValueError('MCX nearest eligible expiry is ambiguous')
    return {key:nearest[0][key] for key in ('name','symbol','token','exch_seg')} | {'expiry':expiry.isoformat()}


def reaction(bars, release, contract, *, minutes=30):
    if minutes not in (5,30,60):
        raise ValueError('Unsupported intraday outcome horizon')
    pre_boundary=release.replace(minute=release.minute//5*5, second=0,microsecond=0)
    post_boundary=pre_boundary if pre_boundary==release else pre_boundary+timedelta(minutes=5)
    pre=pre_boundary-timedelta(minutes=5)
    post=post_boundary+timedelta(minutes=minutes-5)
    expected={pre}|{post_boundary+timedelta(minutes=n) for n in range(0,minutes,5)}
    exact={}
    for row in bars:
        if len(row)<6:
            continue
        opened=utc(row[0])
        if opened not in expected:
            continue
        close,volume=float(row[4]),float(row[5])
        if not math.isfinite(close+volume) or min(close,volume)<=0 or opened in exact:
            raise ValueError('MCX source has an invalid, duplicate or non-traded bar in the window')
        exact[opened]=(close,volume)
    if exact.keys()!=expected:
        raise ValueError('MCX does not have the complete exact pre/post release bar window')
    before,after=exact[pre][0],exact[post][0]
    return {'contract':contract,'release_at':release.isoformat(),'entry_bar_start':pre.isoformat(),'end_bar_start':post.isoformat(),
            'entry_close':before,'end_close':after,'return_pct':round((after/before-1)*100,4),
            'market_volume':sum(volume for stamp,(_,volume) in exact.items() if stamp>=release),
            'window_minutes':minutes,'method':'Last complete bar before publication to the close of a fixed window beginning at the next five-minute boundary',
            'source':'Angel One SmartAPI historical candles','source_url':'https://smartapi.angelone.in/docs/Instruments'}


def refresh(path=commodity.DB, *, force=False):
    commodity.initialize(path)
    state=sources.source_state(path,'mcx')
    now=datetime.now(timezone.utc)
    if not force and state.get('next_poll_epoch',0)>now.timestamp():
        return
    gas=commodity.status(path)['latest_release']
    oil=sources.latest_context(path,'crude_oil')
    releases=[
        ('natural_gas',gas and gas['week_ending'],gas and gas['released_at'],'publisher_exact_timestamp',gas and gas['source_url'],'storage'),
        ('crude_oil',oil and oil['week_ending'],oil and oil['scheduled_at'],oil and oil['release_time_basis'],oil and oil['source_url'],'inventory'),
    ]
    for e in commodity_news.recent(path,limit=20,interpreted=True):
        event=e['interpretation']
        if e['published_at'] and event['family'] in ('lng_operations','fomc_decision','energy_sanctions'):
            releases.extend((asset,e['id'],e['published_at'],'publisher_timestamp',e['url'],event['family'])
                            for asset in event['assets'])
    work=[]
    with store.connect(path,readonly=True) as db:
        for series,event_id,stamp,basis,source_url,family in releases:
            if event_id and stamp and timedelta(minutes=65)<=now-utc(stamp)<=timedelta(days=8):
                old=db.execute('SELECT 1 FROM commodity_market_outcomes WHERE series=? AND event_id=?',
                               (series,event_id)).fetchone()
                if not old:
                    work.append((series,event_id,utc(stamp),basis,source_url,family))
    if not work:
        return
    attempts=[]
    try:
        load_env(commodity.DB.parents[1]/'.env')
        master=load_master()
        client=SmartAPI(observer=attempts.append)
        for series,event_id,release,basis,source_url,family in work[:6]:
            try:
                contract=contract_at(master,series,release)
                bars=client.candles('MCX',contract['token'],'FIVE_MINUTE',release-timedelta(minutes=10),release+timedelta(minutes=66))
                raw=store.encode({'contract':contract,'bars':bars,'release_at':release.isoformat()}).encode()
                digest=store.artifact(path,client.base+'/rest/secure/angelbroking/historical/v1/getCandleData',raw,'application/json')
                horizons={}
                for minutes in (5,30,60):
                    try:
                        horizons[str(minutes)]=reaction(bars,release,contract,minutes=minutes)
                    except ValueError as exc:
                        horizons[str(minutes)]={'status':'unavailable','reason':str(exc)}
                if not any('return_pct' in observed for observed in horizons.values()):
                    raise ValueError('No complete traded MCX horizon from publication')
                primary=horizons['30']
                outcome={**primary,'contract':contract,'release_at':release.isoformat(),'window_observations':horizons,
                         'acquired_at':store.stamp(),'release_time_basis':basis,'event_id':event_id,'family':family,
                         'event_source':source_url,'native_data_sha256':digest,'history_only':True}
                if family in ('storage','inventory'):
                    outcome['week_ending']=event_id
                with store.connect(path) as db:
                    db.execute('INSERT OR IGNORE INTO commodity_market_outcomes VALUES(?,?,?,?)',
                               (series,event_id,outcome['acquired_at'],store.encode(outcome)))
                attempts[-1]['validated_bars']=len(bars)
            except (ValueError,RuntimeError) as exc:
                attempts.append({'series':series,'failure':str(exc)[:220]})
        failure=next((row['failure'] for row in attempts if 'failure' in row),None)
        status='partial_or_unavailable' if failure else 'acquired'
    except (ValueError,RuntimeError,ProviderError) as exc:
        failure=str(exc)[:220]
        status='unavailable'
    sources.save_source_state(path,'mcx',{'source_status':status,'last_attempt_at':store.stamp(),'error':failure,
                                        'next_poll_epoch':now.timestamp()+1800,'attempts':attempts})


def history(path=commodity.DB):
    if not path.exists():
        return {}
    with store.connect(path,readonly=True) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='commodity_market_outcomes'").fetchone():
            return {}
        return {asset:[json.loads(row[0]) for row in db.execute(
            """SELECT payload FROM commodity_market_outcomes WHERE series=?
                ORDER BY julianday(json_extract(payload,'$.release_at')) DESC LIMIT 20""",(asset,))]
                for asset in ROOTS}


def release_research(path=commodity.DB):
    gas=commodity.status(path)['latest_release']
    ctx=sources.context_status(path)
    outcomes=history(path)
    entries={}
    for asset,report,time_field in (('natural_gas',gas,'released_at'),('crude_oil',ctx.get('crude_oil'),'scheduled_at')):
        if not report or not report.get(time_field):
            continue
        event_time=utc(report[time_field]).isoformat()
        matched=next((item for item in outcomes.get(asset,[]) if item.get('week_ending')==report['week_ending']),None)
        previous=[item for item in outcomes.get(asset,[]) if item.get('week_ending','9999')<report['week_ending']]
        inputs={}
        if asset=='natural_gas':
            inputs={model:revision for model in sources.MODELS
                    if (revision:=sources.latest_weather(path,model,cutoff=event_time))}
        entries[asset]={'phase':'post_market' if matched else 'post_release',
                        'week_ending':report['week_ending'],'release_at':event_time,
                        'pre_release_weather':inputs,'market_observation':matched,'prior_release_reactions':previous,
                        'interpretation':'Observed returns can include other developments. Forecasts enter the release context only when acquired before it.'}
    return entries


def observe_ledger_outcomes(comm_db=commodity.DB, *, corr_db=None, now=None, force=False):
    """Connect frozen fundamental assessments & independent technical/combined signals to MCX outcomes.

    Contract-specific & rollover-safe:
      - Uses the exact contract recorded at entry (or nearest unexpired contract at event time).
      - Flags rollover proximity (<=3 days to expiry), overlapping scheduled releases, and market-closed gaps.
      - Stores results as experimental historical feedback (no fabricated predictive probabilities).
    """
    import time as _time
    now=now or datetime.now(timezone.utc)
    commodity.initialize(comm_db)
    state=sources.source_state(comm_db,'ledger_outcomes')
    if not force and state.get('next_poll_epoch',0)>now.timestamp():
        return state.get('summary') or {}

    with store.connect(comm_db) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS commodity_ledger_outcomes(
                source_ledger TEXT NOT NULL,
                ledger_id TEXT NOT NULL,
                asset TEXT NOT NULL,
                contract_symbol TEXT NOT NULL,
                event_at TEXT NOT NULL,
                observed_at TEXT NOT NULL,
                status TEXT NOT NULL,
                return_30m_pct REAL,
                return_120m_pct REAL,
                mfe_120m_pct REAL,
                mae_120m_pct REAL,
                rollover_proximity INTEGER NOT NULL DEFAULT 0,
                overlapping_events TEXT,
                payload TEXT NOT NULL,
                PRIMARY KEY (source_ledger, ledger_id)
            );
        """)
        done={(r[0],r[1]) for r in db.execute("SELECT source_ledger,ledger_id FROM commodity_ledger_outcomes WHERE status IN ('observed_120m','market_closed_no_bars')")}

    pending=[]
    # 1. Fundamental assessment ledger (commodity_assessment_ledger)
    with store.connect(comm_db,readonly=True) as db:
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='commodity_assessment_ledger'").fetchone():
            for r in db.execute("SELECT id,asset,captured_at,direction,mcx_symbol FROM commodity_assessment_ledger WHERE outcome_status='pending_outcome' ORDER BY captured_at DESC LIMIT 12"):
                if ('fundamental',r['id']) not in done:
                    pending.append(('fundamental',r['id'],r['asset'],r['captured_at'],r['direction'],r['mcx_symbol']))

    # 2. Independent technical / combined / provisional commodity signal ledger (signal-correlation.sqlite3)
    cdb=corr_db or (comm_db.parent/'signal-correlation.sqlite3')
    if cdb.exists():
        with store.connect(cdb,readonly=True) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='commodity_signal_ledger'").fetchone():
                for r in db.execute("SELECT id,asset,recorded_at,fundamental_direction,technical_direction,contract_symbol,cohort FROM commodity_signal_ledger WHERE outcome_status='pending_outcome' ORDER BY recorded_at DESC LIMIT 24"):
                    if ('signal_corr',r['id']) not in done:
                        d=r['technical_direction'] if r['cohort'] in ('technical_only','provisional_early_warning') else r['fundamental_direction']
                        pending.append(('signal_corr',r['id'],r['asset'],r['recorded_at'],d,r['contract_symbol']))

    # Only evaluate items >= 35 minutes old and <= 7 days old
    eligible=[p for p in pending if timedelta(minutes=35)<=now-utc(p[3])<=timedelta(days=7)]
    if not eligible:
        summary={'checked':len(pending),'eligible':0,'observed':0,'at':store.stamp()}
        sources.save_source_state(comm_db,'ledger_outcomes',{'source_status':'idle','last_attempt_at':store.stamp(),
                                                             'next_poll_epoch':now.timestamp()+900,'summary':summary})
        return summary

    # Load scheduled calendar timestamps to flag overlapping macro/EIA releases
    ctx=sources.context_status(comm_db)
    sched_times=[]
    for ev in (ctx.get('calendar') or []):
        if ev.get('scheduled_at'):
            try:sched_times.append((ev.get('label','scheduled'),utc(ev['scheduled_at'])))
            except ValueError:pass

    observed_n=0
    errors=[]
    try:
        load_env(comm_db.parents[1]/'.env')
        master=load_master()
        client=SmartAPI()
        for src_ledger,lid,asset,ts_str,direction,sym in eligible[:6]:
            ev_dt=utc(ts_str)
            try:
                contract=None
                if sym:
                    try:contract=exact_contract(sym,master=master)['commodity_contract']
                    except ValueError:contract=None
                if not contract:
                    contract=contract_at(master,asset,ev_dt)
                days_to_exp=(datetime.fromisoformat(contract['expiry']).date()-ev_dt.astimezone(commodity.INDIA).date()).days
                rollover_prox=1 if days_to_exp<=3 else 0
                overlaps=[lbl for lbl,st in sched_times if abs((st-ev_dt).total_seconds())<=7200]
                bars=client.candles('MCX',str(contract['token']),'FIVE_MINUTE',ev_dt-timedelta(minutes=10),ev_dt+timedelta(minutes=130))
                _time.sleep(0.9)
                parsed=[]
                for row in (bars or []):
                    if len(row)>=6:
                        try:
                            dt=utc(row[0]);hi,lo,cl=float(row[2]),float(row[3]),float(row[4])
                            if math.isfinite(hi+lo+cl) and cl>0:
                                parsed.append((dt,hi,lo,cl))
                        except (TypeError,ValueError):continue
                parsed.sort(key=lambda x:x[0])
                pre=[b for b in parsed if b[0]<=ev_dt]
                post=[b for b in parsed if b[0]>ev_dt]
                if not pre or not post:
                    status='market_closed_no_bars'
                    r30=r120=mfe=mae=None
                    dir_sign=0
                else:
                    entry_cl=pre[-1][3]
                    b30=[b for b in post if (b[0]-ev_dt).total_seconds()<=35*60]
                    b120=[b for b in post if (b[0]-ev_dt).total_seconds()<=125*60]
                    r30=round((b30[-1][3]/entry_cl-1)*100,4) if b30 else None
                    r120=round((b120[-1][3]/entry_cl-1)*100,4) if b120 and (now-ev_dt).total_seconds()>=125*60 else None
                    win=b120 if b120 else b30
                    up_max=max((b[1]/entry_cl-1)*100 for b in win)
                    dn_max=max((entry_cl-b[2])/entry_cl*100 for b in win)
                    bull_dirs=('potentially_positive','bullish_drift','breakout_up','provisional_breakout_up')
                    bear_dirs=('potentially_negative','bearish_drift','breakout_down','provisional_breakdown_down')
                    if direction in bull_dirs:
                        mfe,mae=round(max(0.0,up_max),4),round(max(0.0,dn_max),4)
                        dir_sign=1
                    elif direction in bear_dirs:
                        mfe,mae=round(max(0.0,dn_max),4),round(max(0.0,up_max),4)
                        dir_sign=-1
                    else:
                        mfe,mae=round(max(up_max,dn_max),4),round(min(up_max,dn_max),4)
                        dir_sign=0
                    status='observed_120m' if r120 is not None else 'observed_30m'
                cost_pct={'natural_gas':0.08,'crude_oil':0.05,'gold':0.04,'silver':0.05}.get(asset,0.06)
                s30=round(r30*dir_sign,4) if (r30 is not None and dir_sign) else None
                s120=round(r120*dir_sign,4) if (r120 is not None and dir_sign) else None
                net30=round(s30-cost_pct,4) if s30 is not None else None
                net120=round(s120-cost_pct,4) if s120 is not None else None
                rec={'contract':contract,'direction':direction,'entry_at':ts_str,'status':status,
                     'return_30m_pct':r30,'return_120m_pct':r120,'signed_return_30m_pct':s30,'signed_return_120m_pct':s120,
                     'estimated_roundtrip_cost_pct':cost_pct,'net_return_30m_after_cost_pct':net30,'net_return_120m_after_cost_pct':net120,
                     'mfe_120m_pct':mfe,'mae_120m_pct':mae,
                     'rollover_proximity':bool(rollover_prox),'days_to_expiry':days_to_exp,
                     'overlapping_events':overlaps,'market_reaction_probability':None,'experimental':True}
                with store.connect(comm_db) as db:
                    db.execute('INSERT OR REPLACE INTO commodity_ledger_outcomes VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                               (src_ledger,lid,asset,contract['symbol'],ts_str,store.stamp(),status,
                                r30,r120,mfe,mae,rollover_prox,json.dumps(overlaps),store.encode(rec)))
                    if src_ledger=='fundamental' and status in ('observed_120m','market_closed_no_bars'):
                        db.execute('UPDATE commodity_assessment_ledger SET outcome_status=? WHERE id=?',(status,lid))
                if src_ledger=='signal_corr' and cdb.exists() and status in ('observed_120m','market_closed_no_bars'):
                    with store.connect(cdb) as db:
                        db.execute('UPDATE commodity_signal_ledger SET outcome_status=? WHERE id=?',(status,lid))
                observed_n+=1
            except Exception as exc:
                errors.append(f"{asset}:{lid[:8]}:{str(exc)[:100]}")
    except Exception as exc:
        errors.append(str(exc)[:140])

    summary={'checked':len(pending),'eligible':len(eligible),'observed':observed_n,'errors':errors[:4],'at':store.stamp()}
    sources.save_source_state(comm_db,'ledger_outcomes',{'source_status':'acquired' if not errors else 'partial',
                                                         'last_attempt_at':store.stamp(),'error':errors[0] if errors else None,
                                                         'next_poll_epoch':now.timestamp()+1800,'summary':summary})
    return summary
