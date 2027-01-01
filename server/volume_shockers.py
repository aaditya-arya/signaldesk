"""Daily bootstrap plus timestamp-safe, quote-first volume and sustained-rise research."""
import hashlib
import json
import math
import os
import statistics
import sys
import threading
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT/'runtime/volume-shockers.json'
MODE = ROOT/'runtime/volume-shockers-mode.json'
CACHE = ROOT/'runtime/volume-shockers'
IST = ZoneInfo('Asia/Kolkata')
CALENDAR_SOURCE = 'https://nsearchives.nseindia.com/content/circulars/CMTR71775.pdf'
_WRITE_LOCK = threading.RLock()

def atomic(path, value):
    path.parent.mkdir(parents=True,exist_ok=True)
    with _WRITE_LOCK:
        tmp=path.with_suffix(f'.{os.getpid()}.{threading.get_ident()}.tmp')
        tmp.write_text(json.dumps(value,ensure_ascii=False,allow_nan=False),encoding='utf-8')
        for attempt in range(8):
            try:
                tmp.replace(path)
                break
            except PermissionError:
                if attempt==7:raise
                time.sleep(.05*(attempt+1))

def enabled():
    try:return json.loads(MODE.read_text(encoding='utf-8-sig')).get('enabled',False)
    except (OSError,ValueError):return False

def snapshot():
    try:return json.loads(STATE.read_text(encoding='utf-8'))
    except (OSError,ValueError):return {'rows':[],'status':'waiting_for_bootstrap'}

def last_completed_session(now=None):
    from .market_schedule import is_nse_trading_day
    local=(now or datetime.now(timezone.utc)).astimezone(IST)
    day=local.date()
    if (local.hour,local.minute)<(15,40):day-=timedelta(days=1)
    for _ in range(370):
        # 2026 special Muhurat session is in the official calendar; ordinary intraday
        # analysis explicitly excludes it because it is not a 75-bar regular session.
        if day.isoformat()=='2026-11-08' or is_nse_trading_day(day):return day
        day-=timedelta(days=1)
    raise ValueError('No completed exchange session resolved')

def selection_predicate(*,delivery=False,state=None):
    if not enabled():return lambda payload: True
    state=state if state is not None else snapshot()
    replay=state.get('data_mode')=='historical_replay'
    if (delivery and state.get('data_mode')!='live') or (replay and state.get('expected_session')!=state.get('session')):
        return lambda payload: False
    now=time.time();cutoff=state.get('observation_cutoff')
    allowed={r['ticker'] for r in state.get('rows',[]) if r.get('lane') and (replay or now-r.get('observed_epoch',0)<900)}
    def matches(payload):
        if not payload:return False
        if isinstance(payload,str):
            try:payload=json.loads(payload)
            except ValueError:return False
        if not isinstance(payload,dict):return False
        identity=payload.get('security_identity')
        if not isinstance(identity,dict):identity=payload.get('identity')
        ticker=(identity.get('ticker') if isinstance(identity,dict) else None) or payload.get('ticker')
        if not isinstance(ticker,str):return False
        return ticker in allowed and not (replay and payload.get('published_at') and cutoff and payload['published_at']>cutoff)
    return matches

def selected(payload,*,delivery=False):
    return selection_predicate(delivery=delivery)(payload)

def classify(price_change,ratio,samples):
    # Compatibility for prior callers. Sustained classification uses OHLCV below.
    if price_change>=3 and ratio is not None and ratio>=2:return 'shock'
    if price_change>0 and len(samples)>=4 and samples[-1]['at']-samples[-4]['at']>=300:
        recent=samples[-4:]
        if all(b['price']>a['price'] and b['volume']>a['volume'] for a,b in zip(recent,recent[1:])):return 'sustained'
    return None

def rally_observation(price, previous, high, ratio):
    """Distance from the observed high. This measures price behaviour, never seller intent."""
    if not previous or not high or high < max(price,previous) or high <= previous:
        return {}
    peak = (high / previous - 1) * 100
    giveback = (high-price)/(high-previous)
    return {'peak_gain_pct':peak,'off_high_pct':(price/high-1)*100,'giveback_pct':giveback*100,
            'faded':peak>=3 and ratio is not None and ratio>=2 and giveback>=.5}

def candle_groups(rows, *, cutoff=None):
    groups=defaultdict(dict);bad=0;duplicates=set()
    for row in rows:
        try:
            ts=datetime.fromisoformat(row[0])
            if ts.tzinfo is None:raise ValueError('Naive candle timestamp')
            ts=ts.astimezone(IST)
            end=ts+timedelta(minutes=5)
            if cutoff and end>cutoff:continue
            vals=[float(v) for v in row[1:6]]
            if len(vals)!=5 or not all(math.isfinite(v) for v in vals):raise ValueError('Nonfinite OHLCV')
            o,h,l,c,v=vals
            if min(o,h,l,c)<=0 or v<0 or h<max(o,c) or l>min(o,c):raise ValueError('Invalid OHLCV')
            if (9,15)<=(ts.hour,ts.minute)<(15,30):
                if ts.minute%5 or ts.second or ts.microsecond:
                    raise ValueError('Off-grid exchange interval')
                label=ts.strftime('%H:%M')
                sample=[ts.isoformat(),o,h,l,c,v]
                key=(ts.date(),label)
                if key in duplicates:
                    continue
                previous=groups[ts.date()].get(label)
                if previous is not None and previous!=sample:
                    duplicates.add(key)
                    groups[ts.date()].pop(label)
                    bad+=1
                    continue
                groups[ts.date()][label]=sample
        except (ValueError,TypeError,IndexError):bad+=1
    return groups,bad

def analyse_intraday(rows,session, *, cutoff=None):
    day=date.fromisoformat(session) if isinstance(session,str) else session
    cutoff=cutoff or datetime.combine(day,datetime.min.time(),IST).replace(hour=15,minute=30)
    groups,bad=candle_groups(rows,cutoff=cutoff)
    expected=[(datetime.combine(day,datetime.min.time(),IST).replace(hour=9,minute=15)+timedelta(minutes=5*i)).strftime('%H:%M') for i in range(75) if datetime.combine(day,datetime.min.time(),IST).replace(hour=9,minute=20)+timedelta(minutes=5*i)<=cutoff]
    current=groups.get(day,{})
    missing=[x for x in expected if x not in current]
    complete_prior=[(d,b) for d,b in sorted(groups.items()) if d<day and len(b)==75][-20:]
    out={'bars':len(current),'expected_bars':len(expected),'missing_bars':missing,'invalid_rows':bad,
         'baseline_sessions':len(complete_prior),'baseline_dates':[d.isoformat() for d,_ in complete_prior],
         'volume_basis':'cumulative shares through equivalent closed 5-minute bar in prior complete regular sessions',
         'relative_volume':None,'baseline_volume':None,'sustained':False,'gap':None,'sparkline':[]}
    if missing or not expected:
        out['gap']='Incomplete current session grid or no closed candles';return out
    seq=[current[x] for x in expected]
    out['volume']=sum(x[5] for x in seq)
    if len(complete_prior)>=5:
        avg=statistics.mean(sum(b[x][5] for x in expected) for _,b in complete_prior)
        out.update(baseline_volume=avg,relative_volume=out['volume']/avg if avg else None)
    else:out['gap']='Fewer than five complete prior intraday sessions; no equivalent-time volume ratio'
    if len(seq)<12:
        out['gap']='Equivalent-time volume available; sustained-price analysis needs 12 closed candles'
        return out
    recent=seq[-24:];prices=[r[4] for r in recent]
    path=sum(abs(b-a) for a,b in zip(prices,prices[1:]))
    gain=(prices[-1]/prices[0]-1)*100
    persistence=sum(b>=a for a,b in zip(prices,prices[1:]))/max(1,len(prices)-1)
    peak=prices[0];pullback=0
    for x in prices:peak=max(peak,x);pullback=max(pullback,(peak-x)/peak*100)
    positive=[max(0,b-a) for a,b in zip(prices,prices[1:])]
    dominance=max(positive,default=0)/sum(positive) if sum(positive) else 1
    participation=sum(r[5]>0 for r in recent)/len(recent)
    efficiency=(prices[-1]-prices[0])/path if path else 0
    out.update(trend_gain_pct=gain,trend_persistence=persistence,max_pullback_pct=pullback,
               participation=participation,path_efficiency=efficiency,single_bar_gain_share=dominance,
               sparkline=prices,first_half_volume=sum(r[5] for r in recent[:len(recent)//2]),
               second_half_volume=sum(r[5] for r in recent[len(recent)//2:]),
               observed_at=(datetime.fromisoformat(seq[-1][0])+timedelta(minutes=5)).isoformat())
    out['sustained']=gain>=.8 and persistence>=.6 and pullback<=1 and efficiency>=.35 and dominance<=.5 and participation>=.8
    return out

class Scanner:
    def __init__(self):
        self.client=None;self.cursor=0;self.universe=[];self.universe_meta={};self.baselines={};self.history_cursor=0
        self.metrics={'started_at':datetime.now(timezone.utc).isoformat(),'smartapi_requests':0,'quote_requests':0,'candle_requests':0,'bhavcopy_downloads':0,'cache_hits':0,'failures':[]}
        self.retry={}

    def prepare(self):
        dw=ROOT/'2.0'
        if str(dw) not in sys.path:sys.path.append(str(dw))
        from driftwatch.volume_surge import load_universe
        u,meta=load_universe()
        caps=json.loads((dw/'runtime/market-caps.json').read_text(encoding='utf-8-sig'))
        for t,cap in caps['stocks'].items():
            if cap['market_cap_crore']>600 and t not in u:
                u[t]={'ticker':t,'symbol':t+'-EQ','series':'EQ','token':'','market_cap_crore':cap['market_cap_crore'],'market_cap_as_of':caps['as_of']}
        self.universe=list(u.items());self.universe_meta={**meta,'identified_eligible':len(u),'cap_source':json.loads((dw/'runtime/universe-summary.json').read_text(encoding='utf-8-sig')).get('cap_source'),'universe_note':'Full identified eligible universe from dated AMFI market-cap snapshot; current spot market cap is not available'}

    def request_client(self):
        from .smartapi import SmartAPI
        if self.client is None:self.client=SmartAPI(base='https://apiconnect-v2.angelone.in',observer=self.observe)
        return self.client

    def observe(self,record):
        self.metrics['smartapi_requests']+=1
        if record.get('stage')=='history':self.metrics['candle_requests']+=1
        if record.get('stage')=='quote':self.metrics['quote_requests']+=1
        CACHE.mkdir(parents=True,exist_ok=True)
        with (CACHE/'provider-requests.jsonl').open('a',encoding='utf-8') as f:
            f.write(json.dumps({k:v for k,v in record.items() if k in ('stage','endpoint','http_status','rows','response')})+'\n')

    def bootstrap(self,now=None, *,allow_network=True):
        t0=time.perf_counter()
        if not self.universe:self.prepare()
        from .market_schedule import is_nse_trading_day
        from driftwatch.volume_surge import _fetch_bhavcopy,parse_bhavcopy_session,NSE_BHAV_URL
        expected=last_completed_session(now)
        sessions=[];gaps=[];u=dict(self.universe)
        for offset in range(65):
            day=expected-timedelta(days=offset)
            if not is_nse_trading_day(day) and day.isoformat()!='2026-11-08':continue
            cached=ROOT/'2.0/runtime/bhavcopy'/f'{day:%Y%m%d}.csv.zip'
            existed=cached.exists()
            path,sha=_fetch_bhavcopy(day,cached.parent,allow_network=allow_network)
            if not path:gaps.append(day.isoformat());continue
            if existed:self.metrics['cache_hits']+=1
            else:self.metrics['bhavcopy_downloads']+=1
            data=parse_bhavcopy_session(path,u)
            sessions.append((day,data,{'date':day.isoformat(),'sha256':sha,'url':NSE_BHAV_URL.format(ds=day.strftime('%Y%m%d')),'cache_reused':existed}))
            if len(sessions)>=21:break
        if not sessions:raise RuntimeError('No completed official Bhavcopy session available; previous successful snapshot retained')
        day,current,source=sessions[0];rows=[];missing=[]
        for t,identity in self.universe:
            cur=current.get(t)
            if not cur:missing.append(t);continue
            hist=[(d,r[t]['volume']) for d,r,_ in sessions[1:] if t in r and r[t]['volume']>0 and d<day][:20]
            avg=statistics.mean(v for _,v in hist) if len(hist)>=5 else None
            self.baselines[t]=avg
            prev=cur['prev_close'];price=cur['close'];change=(price/prev-1)*100 if prev>0 else None
            ratio=cur['volume']/avg if avg else None
            if change is None:continue
            observed=datetime.combine(day,datetime.min.time(),IST).replace(hour=15,minute=30)
            intr=self.cached_analysis(t,identity['token'],day.isoformat())
            lane='shock' if change>=3 and ratio is not None and ratio>=2 else 'sustained' if change>0 and intr and intr['sustained'] else None
            rally=rally_observation(price,prev,cur.get('high'),ratio)
            if rally.get('faded'):lane='faded'
            rows.append({'ticker':t,'name':cur['name'],'price':price,'previous_close':prev,'price_change_pct':change,'rally':rally,
                         'volume':cur['volume'],'baseline_volume':avg,'baseline_sessions':len(hist),'baseline_dates':[d.isoformat() for d,_ in hist],
                         'volume_jump_pct':(ratio-1)*100 if ratio is not None else None,'relative_volume':ratio,
                         'baseline_basis':'mean of up to 20 preceding completed trading-session volumes; minimum five',
                         'market_cap_crore':identity['market_cap_crore'],'lane':lane,'session':day.isoformat(),
                         'observed_at':observed.isoformat(),'observed_epoch':observed.timestamp(),'intraday':intr,
                         'data_mode':'historical_replay','volume_source':source['url'],'research_cutoff':observed.astimezone(timezone.utc).isoformat()})
        old=snapshot()
        state={'rows':rows,'rally_version':1,'status':'historical_ready' if day==expected else 'historical_source_delayed',
               'data_mode':'historical_replay','session':day.isoformat(),'expected_session':expected.isoformat(),
               'observation_cutoff':datetime.combine(day,datetime.min.time(),IST).replace(hour=15,minute=30).astimezone(timezone.utc).isoformat(),
               'generated_at':datetime.now(timezone.utc).isoformat(),'universe_count':len(self.universe),
               'coverage':{'universe':self.universe_meta,'daily_matched':len(rows),'daily_missing':missing,'bhavcopy_gaps':gaps,
                           'baseline_ready':sum(r['baseline_volume'] is not None for r in rows)},
               'sources':[s for _,_,s in sessions],'calendar_source':CALENDAR_SOURCE,
               'elapsed_seconds':round(time.perf_counter()-t0,3),'metrics':self.metrics,'sweep_cursor':0,
               'telegram_policy':'Historical replay is never delivered to Telegram','error':None}
        self.update_coverage(state);atomic(STATE,state)
        return state

    def cached_analysis(self,ticker,token,session, *,cutoff=None):
        p=CACHE/'candles'/f'{ticker}-{session}.json'
        if not p.exists():return None
        try:
            cache=json.loads(p.read_text(encoding='utf-8-sig'))
            out=analyse_intraday(cache['candles'],session,cutoff=cutoff)
            out.update(source=cache.get('endpoint'),sha256=cache.get('sha256'),acquired_at=cache.get('acquired_at'))
            return out
        except (ValueError,KeyError):return None

    def acquire_intraday(self,ticker,token,session):
        if not token:return {'status':'missing_broker_identity','ticker':ticker}
        p=CACHE/'candles'/f'{ticker}-{session}.json'
        if p.exists():
            local=datetime.now(IST)
            # Completed sessions are immutable caches. Refresh partial current-day
            # data only once per five-minute bucket, never on every quote batch.
            if session!=local.date().isoformat() or (local.hour,local.minute)>=(15,35) or time.time()-p.stat().st_mtime<300:
                self.metrics['cache_hits']+=1;return {'status':'cached','ticker':ticker}
        if self.retry.get(ticker,0)>time.time():return {'status':'backoff','ticker':ticker}
        end=datetime.combine(date.fromisoformat(session),datetime.min.time(),IST).replace(hour=15,minute=30)
        end=min(end,datetime.now(IST))
        try:
            client=self.request_client()
            candles=client.candles('NSE',token,'FIVE_MINUTE',end-timedelta(days=40),end)
            payload={'ticker':ticker,'token':token,'session':session,'candles':candles,'acquired_at':datetime.now(timezone.utc).isoformat(),
                     'endpoint':'https://apiconnect-v2.angelone.in/rest/secure/angelbroking/historical/v1/getCandleData',
                     'sha256':hashlib.sha256(json.dumps(candles,sort_keys=True).encode()).hexdigest()}
            atomic(p,payload)
            return {'status':'acquired','ticker':ticker,'rows':len(candles)}
        except Exception as exc:
            from .smartapi import sanitized
            error={'ticker':ticker,'status':'provider_error','message':sanitized(str(exc))[:200],'at':datetime.now(timezone.utc).isoformat()}
            self.metrics['failures']=(self.metrics['failures']+[error])[-30:]
            self.retry[ticker]=time.time()+900;self.client=None
            return error

    def update_coverage(self,state):
        rows=state['rows'];c=state.setdefault('coverage',{})
        c.update(intraday_analysed=sum(bool(r.get('intraday')) for r in rows),
                 intraday_complete=sum(bool(r.get('intraday')) and not r['intraday'].get('missing_bars') for r in rows),
                 intraday_missing=sum(not r.get('intraday') for r in rows),
                 positive_issuers=sum(r['price_change_pct']>0 for r in rows),
                 positive_intraday_pending=sum(r['price_change_pct']>0 and not r.get('intraday') for r in rows),
                 equivalent_time_baseline_ready=sum(bool(r.get('intraday')) and r['intraday'].get('relative_volume') is not None for r in rows),
                 left_ranked=sum(r['lane']=='shock' for r in rows),right_ranked=sum(r['lane']=='sustained' for r in rows))

    def history_tick(self):
        state=snapshot()
        if not state.get('session'):return
        u=dict(self.universe)
        # Inspect every daily-positive issuer, prioritize shocks first; no predefined watchlist.
        pending=[]
        for r in state.get('rows',[]):
            if r['ticker'] not in u or (r['price_change_pct']<=0 and (r.get('rally') or {}).get('peak_gain_pct',0)<3):
                continue
            intr=r.get('intraday') or {}
            acquired=datetime.fromisoformat(intr.get('acquired_at') or '2000-01-01T00:00:00+00:00').timestamp()
            if not intr or (state.get('data_mode')=='live' and time.time()-acquired>300):
                pending.append((r,acquired))
        pending=[r for r,_ in sorted(pending,key=lambda pair:(pair[1],-max(pair[0]['price_change_pct'],(pair[0].get('rally') or {}).get('peak_gain_pct',0))))]
        row=next((r for r in pending if self.retry.get(r['ticker'],0)<=time.time() and u[r['ticker']].get('token')),None)
        if not row:return
        self.acquire_intraday(row['ticker'],u[row['ticker']]['token'],state['session'])
        intr=self.cached_analysis(row['ticker'],u[row['ticker']]['token'],state['session'],cutoff=datetime.now(timezone.utc) if state.get('data_mode')=='live' else None)
        if intr:
            row['intraday']=intr
            if state.get('data_mode')=='live':
                ratio=intr.get('relative_volume'); row['relative_volume']=ratio
                row['baseline_volume']=intr.get('baseline_volume');row['compared_volume']=intr.get('volume')
                row['volume_jump_pct']=(ratio-1)*100 if ratio is not None else None
                row['lane']='shock' if row['price_change_pct']>=3 and ratio is not None and ratio>=2 else None
            if row['lane']!='shock' and intr['sustained']:row['lane']='sustained'
            if row.get('session_high'):
                row['rally']=rally_observation(row['price'],row['previous_close'],row['session_high'],row.get('relative_volume'))
            if row.get('rally',{}).get('faded'):row['lane']='faded'
        state['metrics']=self.metrics;self.update_coverage(state);atomic(STATE,state)

    def tick(self):
        from .market_schedule import is_nse_trading_day
        from .smartapi import sanitized
        if not self.universe:self.prepare()
        now=datetime.now(timezone.utc);local=now.astimezone(IST);state=snapshot()
        closed=not is_nse_trading_day(local.date()) or not (9,15)<=(local.hour,local.minute)<(15,30)
        if not state.get('session') or (closed and (state.get('rally_version')!=1 or state.get('data_mode')!='historical_replay' or state.get('expected_session')!=last_completed_session(now).isoformat())):
            try:state=self.bootstrap(now)
            except Exception as exc:
                state.update(status='bootstrap_error',error=sanitized(str(exc))[:240]);atomic(STATE,state);return
        if closed:
            self.history_tick();return
        try:
            batch=self.universe[self.cursor:self.cursor+50]
            tokens={str(r['token']):(t,r) for t,r in batch if r.get('token')}
            data=self.request_client().quotes({'NSE':list(tokens)}) if tokens else {'fetched':[]}
            today=local.date().isoformat();rows={r['ticker']:r for r in state.get('rows',[]) if r.get('session')==today and r.get('data_mode')=='live'}
            for q in data.get('fetched',[]):
                hit=tokens.get(str(q.get('symbolToken')))
                if not hit:continue
                t,identity=hit;price=float(q.get('ltp') or 0);prev=float(q.get('close') or 0)
                if price<=0 or prev<=0:continue
                change=(price/prev-1)*100;vol=float(q.get('tradeVolume') or 0)
                # A quote-time volume never uses a full-day denominator. Only closed bars
                # from prior and current sessions can establish the aligned ratio.
                intr=self.cached_analysis(t,identity['token'],today,cutoff=now)
                avg=intr.get('baseline_volume') if intr else None
                ratio=intr.get('relative_volume') if intr else None
                lane='shock' if change>=3 and ratio is not None and ratio>=2 else 'sustained' if change>0 and intr and intr['sustained'] else None
                high=float(q.get('high') or 0)
                rally=rally_observation(price,prev,high,ratio)
                if rally.get('faded'):lane='faded'
                rows[t]={'ticker':t,'name':q.get('tradingSymbol') or t,'price':price,'previous_close':prev,'price_change_pct':change,
                         'session_high':high,'rally':rally,
                         'volume':vol,'compared_volume':intr.get('volume') if intr else None,'baseline_volume':avg,
                         'relative_volume':ratio,'volume_jump_pct':(ratio-1)*100 if ratio is not None else None,
                         'baseline_basis':'equivalent-time cumulative volume through closed 5-minute bars; unavailable until acquired',
                         'lane':lane,'session':today,'observed_at':now.isoformat(),'observed_epoch':now.timestamp(),
                         'data_mode':'live','intraday':intr,'research_cutoff':now.isoformat()}
            self.cursor=(self.cursor+len(batch))%max(1,len(self.universe))
            state.update(rows=list(rows.values()),status='scanning',data_mode='live',session=today,expected_session=today,
                         observation_cutoff=now.isoformat(),sweep_cursor=self.cursor,metrics=self.metrics,error=None)
            self.update_coverage(state);atomic(STATE,state)
            self.history_tick()
        except Exception as exc:
            self.client=None;state.update(status='provider_error',error=sanitized(str(exc))[:240]);atomic(STATE,state)

    def save(self,state):atomic(STATE,state)

def view(path):
    from .research_store import connect
    state=snapshot();cutoff=state.get('observation_cutoff') or datetime.now(timezone.utc).isoformat()
    rows=[dict(r) for r in state.get('rows',[]) if r.get('lane')]
    with connect(path,readonly=True) as db:
        for r in rows:
            row_cutoff=min(cutoff,r.get('research_cutoff',cutoff))
            matches=db.execute("SELECT payload FROM live_news WHERE json_extract(payload,'$.security_identity.ticker')=? AND published_at<=? ORDER BY published_at DESC LIMIT 8",(r['ticker'],row_cutoff)).fetchall()
            r['documents']=[json.loads(x[0]) for x in matches]
            dossier=db.execute("SELECT payload FROM monitor_dossiers WHERE json_extract(payload,'$.company.ticker')=? LIMIT 1",(r['ticker'],)).fetchone()
            d=json.loads(dossier[0]) if dossier else None
            r['dossier']=d if d and d.get('as_of','')<=row_cutoff else None
            brief=CACHE/'briefs'/f"{r['ticker']}-{r['session']}.json"
            b=json.loads(brief.read_text(encoding='utf-8-sig')) if brief.exists() else None
            r['brief']=b if b and b.get('cutoff','')<=row_cutoff else None
            r['stale']=state.get('data_mode')=='live' and time.time()-r['observed_epoch']>=900
    state['rows']=sorted(rows,key=lambda r:(r['lane']=='shock',(r.get('relative_volume') or 0)*r['price_change_pct']),reverse=True)
    return state
