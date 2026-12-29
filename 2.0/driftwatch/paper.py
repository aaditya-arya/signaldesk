"""Offline-only paired intraday experiments; deliberately has no broker imports."""
from datetime import datetime,timedelta,date
from decimal import Decimal,ROUND_HALF_UP
from math import floor,ceil,isfinite
from statistics import median


def money(value): return float(Decimal(str(value)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP))


def charges(buy,sell,day,brokerage=20):
    if min(buy,sell)<0 or not all(isfinite(v) for v in (buy,sell,brokerage)) or brokerage<0:
        raise ValueError('Invalid turnover/brokerage')
    day=date.fromisoformat(str(day))
    if not date(2024,10,1)<=day<=date(2026,12,31): raise ValueError('Refresh/extend verified charge schedule for this date')
    turnover=buy+sell
    txn,ipft=(306.99/1e7,.01/1e7) if day>=date(2026,3,1) else (297/1e7,10/1e7)
    parts=dict(brokerage=2*brokerage,exchange=turnover*txn,ipft=turnover*ipft,
               sebi=turnover*10/1e7,stamp=buy*.00003,
               stt=float(Decimal(str(sell*.00025)).quantize(Decimal('1'),rounding=ROUND_HALF_UP)))
    parts['gst']=.18*(parts['brokerage']+parts['exchange']+parts['ipft']+parts['sebi'])
    parts={k:money(v) for k,v in parts.items()};parts['total']=money(sum(parts.values()))
    return parts


def wick_setup(history,direction,cfg):
    n=cfg['pivot_confirmation_bars'];history=list(history)
    if len(history)<max(5,2*n+1): return None
    last=history[-1];same=[c for c in history if c.time.date()==last.time.date()]
    start=max(n,len(same)-cfg['pivot_lookback'])
    for i in range(len(same)-n-1,start-1,-1):
        c=same[i];neighbors=same[i-n:i]+same[i+1:i+n+1]
        if len(neighbors)!=2*n:continue
        pivot=c.high if direction=='DOWN' else c.low
        valid=(pivot>max(x.high for x in neighbors) and pivot>max(c.open,c.close) and pivot>last.close) if direction=='DOWN' else (pivot<min(x.low for x in neighbors) and pivot<min(c.open,c.close) and pivot<last.close)
        if not valid: continue
        sign=-1 if direction=='DOWN' else 1;tick=cfg['tick_size']
        raw=pivot+sign*cfg['entry_offset_ticks']*tick
        entry=(floor(raw/tick+1e-8) if direction=='DOWN' else ceil(raw/tick-1e-8))*tick
        spans=[max(x.high-x.low,abs(x.high-y.close),abs(x.low-y.close)) for y,x in zip(history[-15:-1],history[-14:])]
        buffer=max(cfg['stop_buffer_ticks']*tick,cfg['stop_atr_fraction']*median(spans or [tick]))
        stop=pivot-sign*buffer
        stop=(ceil(stop/tick-1e-8) if direction=='DOWN' else floor(stop/tick+1e-8))*tick
        return dict(pivot_time=c.time.isoformat(),pivot=money(pivot),limit=money(entry),stop=money(stop),direction=direction)
    return None


def simulate(rows,available_at,setup,mode,cfg,cash):
    if mode not in ('immediate','wick_pullback'):raise ValueError('Unknown mode')
    sign=1 if setup['direction']=='UP' else -1
    day=available_at.date();future=[c for c in rows if c.time.date()==day and c.time>=available_at]
    if not future:return dict(status='insufficient_future_data',mode=mode)
    first_expected=available_at.replace(minute=available_at.minute-available_at.minute%5,second=0,microsecond=0)
    if first_expected<available_at:first_expected+=timedelta(minutes=5)
    if future[0].time!=first_expected:return dict(status='missing_first_executable_bar',mode=mode)
    expiry=available_at+timedelta(minutes=cfg['pending_expiry_minutes'])
    fill=None;stop=setup['stop'];previous=None
    for bar in future:
        if previous and bar.time-previous.time!=timedelta(minutes=5):return dict(status='missing_bar_before_fill',mode=mode)
        previous=bar
        if bar.time.strftime('%H:%M')>=cfg['last_entry'] or (mode=='wick_pullback' and bar.time>expiry):break
        if mode=='immediate':entry=bar.open*(1+sign*cfg['slippage_bps']/10000)
        else:
            limit=setup['limit']
            touched=bar.low<=limit if sign==1 else bar.high>=limit
            if not touched:continue
            # A candle touch is not a queue/fill guarantee. Mark it explicitly.
            entry=min(bar.open,limit) if sign==1 else max(bar.open,limit)
            # Limit fills never get worse than their limit under assumed slippage.
            entry=min(limit,entry*(1+cfg['slippage_bps']/10000)) if sign==1 else max(limit,entry*(1-cfg['slippage_bps']/10000))
        risk=(entry-stop)*sign
        if risk<=0:return dict(status='gap_through_invalidation',mode=mode)
        qty=floor(min(cfg['risk_rupees']/risk,cfg['max_notional']/entry,max(0,cash-100)/entry))
        normal_stop=stop*(1-sign*cfg['slippage_bps']/10000)
        while qty>0:
            buy,sell=(entry*qty,normal_stop*qty) if sign==1 else (normal_stop*qty,entry*qty)
            if (entry-normal_stop)*qty*sign+charges(buy,sell,day,cfg['brokerage_per_executed_order'])['total']<=cfg['risk_rupees']:break
            qty-=1
        if qty<1:return dict(status='size_zero',mode=mode)
        target=entry+sign*risk*cfg['reward_risk']
        fill=bar
        # Intrabar ordering of a pullback fill vs stop/target is unknowable in OHLC.
        if mode=='wick_pullback' and ((bar.low<=stop if sign==1 else bar.high>=stop) or (bar.high>=target if sign==1 else bar.low<=target)):
            return dict(status='ambiguous_entry_bar',mode=mode,entry_time=bar.time.isoformat())
        break
    if fill is None:return dict(status='no_fill',mode=mode)
    exit_price=None;reason=None;previous=None
    for bar in [c for c in future if c.time>=fill.time]:
        if previous and bar.time-previous.time!=timedelta(minutes=5):return dict(status='unresolved_missing_bar',mode=mode,entry_time=fill.time.isoformat())
        previous=bar
        if bar.time.strftime('%H:%M')>=cfg['square_off']:
            exit_price=bar.open;reason='intraday_square_off';break
        if bar is fill and mode=='wick_pullback':continue
        stop_hit=bar.low<=stop if sign==1 else bar.high>=stop
        target_hit=bar.high>=target if sign==1 else bar.low<=target
        if stop_hit:
            exit_price=min(bar.open,stop) if sign==1 else max(bar.open,stop)
            reason='stop_first_ambiguous_bar' if target_hit else 'stop';break
        if target_hit:exit_price=target;reason='target';break
    if exit_price is None:return dict(status='open_unresolved_archive_end',mode=mode,entry_time=fill.time.isoformat())
    exit_price*=1-sign*cfg['slippage_bps']/10000
    buy,sell=(entry*qty,exit_price*qty) if sign==1 else (exit_price*qty,entry*qty)
    fee=charges(buy,sell,day,cfg['brokerage_per_executed_order'])
    gross=(exit_price-entry)*qty*sign
    return dict(status='closed',mode=mode,entry_time=fill.time.isoformat(),exit_time=bar.time.isoformat(),
                entry=entry,exit=exit_price,stop=stop,target=target,qty=qty,reason=reason,
                gross=money(gross),charges=fee,net=money(gross-fee['total']),
                fill_assumption='OHLC limit-touch approximation' if mode=='wick_pullback' else 'next available bar open plus adverse slippage')
