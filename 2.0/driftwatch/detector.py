"""Causal 15-30-candle drift scoring shared by live and historical scanning."""
from dataclasses import dataclass, field
from datetime import datetime, timedelta, time
from math import isfinite
from statistics import median

DETECTOR_VERSION = 5

def detector_fingerprint():
    import hashlib
    from pathlib import Path
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()

@dataclass(frozen=True)
class Candle:
    time: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float

    @property
    def body(self):
        return abs(self.close-self.open)

    @property
    def span(self):
        return self.high-self.low

@dataclass(frozen=True)
class Signal:
    direction: str
    start: datetime
    end: datetime
    move_pct: float
    dominant_fraction: float
    r_squared: float
    volume_ratio: float
    score: float = 0
    window: int = 24
    drift_rate_pct: float = 0
    missing_bars: int = 0
    outlier_count: int = 0
    net_close_balance: int = 0
    components: dict = field(default_factory=dict)
    volume_outlier_count: int = 0
    wick_pressure: float = 0
    wick_flags: list = field(default_factory=list)
    baseline_metrics: dict = field(default_factory=dict)
    adjacent_outlier_pairs: int = 0
    guard_limits: dict = field(default_factory=dict)


def baseline_metrics(base, window):
    """Describe the causal preceding baseline; no sleeping-baseline gate is imposed."""
    price = median(c.close for c in base)
    closes = [base[0].open]+[c.close for c in base]
    travelled = sum(abs(b-a) for a,b in zip(closes,closes[1:]))
    body, span = median(c.body for c in base), median(c.span for c in base)
    return dict(candles=len(base), start=base[0].time.isoformat(), end=base[-1].time.isoformat(),
                net_move_pct=100*(base[-1].close/base[0].open-1),
                range_pct=100*(max(c.high for c in base)-min(c.low for c in base))/price,
                directional_efficiency=abs(closes[-1]-closes[0])/travelled if travelled else 0,
                median_body_pct=100*body/price,median_range_pct=100*span/price,
                body_vs_pattern=body/max(median(c.body for c in window),1e-12),
                range_vs_pattern=span/max(median(c.span for c in window),1e-12))


def wick_pressure(window, sign, threshold):
    pressure, flags = 0, []
    for c in window:
        if c.span <= 0:
            continue
        lower, upper = min(c.open,c.close)-c.low, c.high-max(c.open,c.close)
        support, rejection = (lower,upper) if sign > 0 else (upper,lower)
        pressure += (support-rejection)/c.span
        if rejection/c.span > threshold:
            flags.append(dict(time=c.time.isoformat(),rejection_fraction=rejection/c.span,
                              side='upper' if sign > 0 else 'lower',severity='soft'))
    return pressure/len(window), flags


def volume_trend_bonus(volumes, positions, cfg):
    xm, ym = sum(positions)/len(positions), sum(volumes)/len(volumes)
    cov = sum((x-xm)*(y-ym) for x,y in zip(positions,volumes))
    xv, yv = sum((x-xm)**2 for x in positions),sum((y-ym)**2 for y in volumes)
    if cov <= 0 or not xv or not yv:
        return 0
    r2 = cov*cov/(xv*yv)
    growth = cov/xv*(positions[-1]-positions[0])/ym
    if r2 < cfg['volume_trend_min_r2'] or not 0 < growth <= cfg['volume_trend_max_growth']:
        return 0
    return cfg['volume_trend_bonus']*r2*min(1,growth/.5)

def percentile(values, q=.9):
    values = sorted(values)
    pos = (len(values)-1)*q
    lower = int(pos)
    return values[lower]+(values[min(lower+1,len(values)-1)]-values[lower])*(pos-lower)

def rank(signal):
    # Equal scores prefer a longer window, then the earlier decision.
    return signal.score, signal.window, -signal.end.timestamp()

class WindowScorer:
    """Prevalidate once per stock; every evaluation uses only its past prefix."""
    def __init__(self, candles, cfg):
        self.rows, self.cfg = candles, cfg
        self.bad, self.zero, self.order = [0], [0], [0]
        self.bodies, self.spans = [], []
        for i,c in enumerate(candles):
            values = c.open,c.high,c.low,c.close,c.volume
            valid = (all(isfinite(v) for v in values) and min(values[:4]) > 0 and c.volume >= 0
                     and c.low <= min(c.open,c.close) and c.high >= max(c.open,c.close)
                     and c.time.tzinfo is not None and c.time.utcoffset() is not None
                     and c.time.minute % 5 == 0 and c.time.second == 0 and c.time.microsecond == 0
                     and time.fromisoformat(cfg.get('session_open','09:15')) <= c.time.time().replace(tzinfo=None)
                     < time.fromisoformat(cfg.get('session_close','15:30')))
            self.bad.append(self.bad[-1]+(not valid))
            self.zero.append(self.zero[-1]+(c.volume <= 0))
            self.order.append(self.order[-1]+bool(i and c.time <= candles[i-1].time))
            self.bodies.append(c.body)
            self.spans.append(c.span)

    def evaluate(self, end, n):
        """Return (scored candidate, reason); hard failures have no candidate."""
        cfg,rows = self.cfg,self.rows
        start,base_start = end-n,end-n-cfg['baseline']
        if base_start < 0 or n < cfg['window_min'] or n > cfg['window_max']:
            return None,'insufficient_history'
        if self.bad[end] != self.bad[base_start] or self.zero[end] != self.zero[start]:
            return None,'invalid_or_zero_volume_candle'
        if self.order[end] != self.order[base_start+1]:
            return None,'timestamps_not_increasing'
        window = rows[start:end]
        if window[0].time.date() != window[-1].time.date():
            return None,'pattern_overnight'
        positions = [(c.time-window[0].time).total_seconds()/300 for c in window]
        missing = int(positions[-1]+1-n)
        if missing < 0 or missing > cfg['max_missing_bars']:
            return None,'too_many_missing_bars'
        base = rows[base_start:start]
        volumes = [c.volume for c in base if c.volume > 0]
        if len(volumes) < max(5,cfg['baseline']//2):
            return None,'unusable_baseline_volume'
        vol_base = median(volumes)
        bodies,spans = self.bodies[start:end],self.spans[start:end]
        body_local,range_local = median(bodies),median(spans)
        tr = [max(c.span,abs(c.high-window[i-1].close),abs(c.low-window[i-1].close))
              if i else c.span for i,c in enumerate(window)]
        local_atr = median(tr)
        base_tr = [max(c.span,abs(c.high-base[i-1].close),abs(c.low-base[i-1].close))
                   if i else c.span for i,c in enumerate(base)]
        base_atr = median(base_tr)
        atr = max(local_atr,base_atr)
        price = max(median(c.close for c in window),base[-1].close)
        body_baseline = cfg['max_body_baseline_multiple']*median(self.bodies[base_start:start])
        range_baseline = cfg['max_range_baseline_multiple']*median(self.spans[base_start:start])
        body_limit = max(body_baseline,cfg['max_body_pattern_multiple']*body_local,
                         cfg['body_floor_ticks']*cfg['tick_size'],price*cfg['body_floor_pct']/100,
                         atr*cfg['body_atr_floor'])
        range_limit = max(range_baseline,cfg['max_range_pattern_multiple']*range_local,
                          cfg['range_floor_ticks']*cfg['tick_size'],price*cfg['range_floor_pct']/100,
                          atr*cfg['range_atr_floor'])
        wr_vol = [c.volume for c in window]
        volume_limit = cfg['max_volume_baseline_multiple']*vol_base
        outliers,volume_outliers = [],[]
        adjacent_pairs = 0
        for i,(body,span,vol) in enumerate(zip(bodies,spans,wr_vol)):
            if (body > cfg['explosion_multiple']*body_limit
                    or span > cfg['explosion_multiple']*range_limit
                    or vol > cfg['explosion_multiple']*vol_base):
                return None,'explosion_candle'
            if vol > volume_limit:
                volume_outliers.append(i)
            if body > body_limit or span > range_limit:
                if outliers and i == outliers[-1]+1:
                    if len(outliers)>1 and outliers[-2] == i-2:
                        return None,'three_consecutive_outliers'
                    adjacent_pairs += 1
                    if adjacent_pairs > cfg['max_adjacent_outlier_pairs']:
                        return None,'multiple_outlier_pairs'
                outliers.append(i)
        allowance = 3 if n >= 24 else 2 if n >= 20 else 1
        if len(outliers) > min(cfg['max_outliers'],allowance):
            return None,'too_many_outliers'
        move = 100*(window[-1].close/window[0].open-1)
        if abs(move) < 1e-12:
            return None,'zero_net_movement'
        sign = 1 if move > 0 else -1
        prices = [window[0].open]+[c.close for c in window]
        net = abs(prices[-1]-prices[0])
        if max(abs(b-a) for a,b in zip(prices,prices[1:])) > cfg['hard_max_step_share']*net:
            return None,'single_step_dominates'
        directional,opposing = 0,0
        for c,body in zip(window,bodies):
            if body <= max(cfg['tick_size']*.5,c.open*cfg['doji_body_pct']/100):
                continue
            if (c.close-c.open)*sign > 0:
                directional += 1
            else:
                opposing += 1
        agreement = directional/(directional+opposing) if directional+opposing else 0
        balance = sum(1 if (b-a)*sign > 0 else -1 if (b-a)*sign < 0 else 0
                      for a,b in zip(prices,prices[1:]))
        colour_quality = min(1,max(agreement/cfg['colour_target'],
                                  max(0,balance)/(cfg['net_closes_target_per_24']*n/24)))
        x = [0]+[p+1 for p in positions]
        xmean,ymean = sum(x)/len(x),sum(prices)/len(prices)
        cov = sum((a-xmean)*(b-ymean) for a,b in zip(x,prices))
        xvar = sum((a-xmean)**2 for a in x)
        yvar = sum((b-ymean)**2 for b in prices)
        if cov*sign <= 0:
            return None,'slope_direction'
        r2 = min(1,cov*cov/(xvar*yvar)) if xvar*yvar else 0
        qbody,qrange = percentile(bodies),percentile(spans)
        small_quality = min(1,body_limit/max(qbody,1e-12),range_limit/max(qrange,1e-12))
        volume_ratio = sum(wr_vol)/n/vol_base
        quiet_quality = min(1,cfg['max_mean_volume_baseline_multiple']/volume_ratio)
        volume_bonus = volume_trend_bonus(wr_vol,positions,cfg)
        rate = abs(move)/(n+missing)
        if rate < cfg['min_drift_rate_pct']:
            gentle_quality = rate/cfg['min_drift_rate_pct']
        elif rate <= cfg['max_drift_rate_pct']:
            gentle_quality = 1
        else:
            decay = cfg['drift_rate_decay_multiple']
            gentle_quality = max(0,(decay-rate/cfg['max_drift_rate_pct'])/(decay-1))
        pressure,wick_flags = wick_pressure(window,sign,cfg['rejection_wick_fraction'])
        weights = cfg['score_weights']
        parts = dict(colour=weights['colour']*colour_quality,slope=weights['slope']*r2,
                     smallness=weights['smallness']*small_quality,volume=weights['volume']*quiet_quality,
                     gentleness=weights['gentleness']*gentle_quality,
                     wick_pressure=cfg['wick_pressure_weight']*pressure,
                     volume_trend_bonus=volume_bonus)
        penalties = (cfg['outlier_penalty']*len(outliers)+cfg['missing_bar_penalty']*missing
                     +cfg['gentle_penalty']*(1-gentle_quality)
                     +cfg['volume_outlier_penalty']*max(0,len(volume_outliers)-cfg['max_volume_outliers'])
                     +min(cfg['max_rejection_wick_penalty'],cfg['rejection_wick_penalty']*len(wick_flags)))
        score = round(max(0,min(100,sum(parts.values())-penalties)),6)
        parts['penalty'] = penalties
        signal = Signal('UP' if sign > 0 else 'DOWN',window[0].time,window[-1].time+timedelta(minutes=5),
                        move,agreement,r2,volume_ratio,score,n,rate,missing,len(outliers),balance,parts,
                        len(volume_outliers),pressure,wick_flags,baseline_metrics(base,window),
                        adjacent_pairs,dict(body_baseline=body_baseline,body_local=cfg['max_body_pattern_multiple']*body_local,
                                            body_effective=body_limit,range_baseline=range_baseline,
                                            range_local=cfg['max_range_pattern_multiple']*range_local,
                                            range_effective=range_limit,baseline_atr=base_atr,local_atr=local_atr,
                                            outlier_allowance=min(cfg['max_outliers'],allowance)))
        return signal,'signal' if score >= cfg['min_score'] else 'below_score'

    def best_at(self, end, diagnostics=None):
        best,best_below = None,None
        counts = {}
        for n in range(self.cfg['window_min'],self.cfg['window_max']+1):
            candidate,reason = self.evaluate(end,n)
            counts[reason] = counts.get(reason,0)+1
            if candidate:
                if candidate.score >= self.cfg['min_score']:
                    if best is None or rank(candidate) > rank(best):
                        best = candidate
                elif best_below is None or rank(candidate) > rank(best_below):
                    best_below = candidate
        if diagnostics is not None:
            picked = best or best_below
            diagnostics.update(reason='signal' if best else 'below_score' if best_below else max(counts,key=counts.get),
                               candidate_counts=counts,lengths_evaluated=sum(counts.values()))
            if picked:
                diagnostics.update(score=picked.score,window=picked.window,components=picked.components,
                                   move_pct=picked.move_pct,dominant_fraction=picked.dominant_fraction)
        self.last_candidate = best or best_below
        return best

def detect(candles,cfg,diagnostics=None):
    """Best passing length ending at the latest candle; no future lookahead."""
    tail = candles[-(cfg['baseline']+cfg['window_max']):]
    return WindowScorer(tail,cfg).best_at(len(tail),diagnostics)

def scan_sessions(rows,days,cfg,diagnostics=None,observer=None):
    """All historical endpoints. Best per-day window is retrospective selection."""
    scorer = WindowScorer(rows,cfg)
    allowed,best = set(map(str,days)),{}
    for end in range(cfg['baseline']+cfg['window_min'],len(rows)+1):
        day = str(rows[end-1].time.date())
        if day not in allowed:
            continue
        detail = {} if diagnostics is not None or observer is not None else None
        signal = scorer.best_at(end,detail)
        if diagnostics is not None:
            for reason,count in detail['candidate_counts'].items():
                diagnostics[reason] = diagnostics.get(reason,0)+count
        if observer is not None:
            observer(end,scorer.last_candidate,detail)
        if signal and (day not in best or rank(signal) > rank(best[day])):
            best[day] = signal
    return [best[day] for day in sorted(best)]
