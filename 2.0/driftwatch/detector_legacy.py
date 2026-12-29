"""Pure, dependency-free detector shared by live screening and REST confirmation."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from math import isfinite
from statistics import mean, median


@dataclass(frozen=True)
class Candle:
    time: datetime  # candle OPEN time, timezone-aware IST
    open: float
    high: float
    low: float
    close: float
    volume: float

    @property
    def body(self):
        return abs(self.close - self.open)

    @property
    def span(self):
        return self.high - self.low


@dataclass(frozen=True)
class Signal:
    direction: str
    start: datetime
    end: datetime
    move_pct: float
    dominant_fraction: float
    r_squared: float
    volume_ratio: float


def detect(candles, cfg, diagnostics=None):
    """Return a signal, optionally explaining the first failing rule and metrics."""
    def reject(rule):
        if diagnostics is not None:
            diagnostics['reason'] = rule
        return None
    n, b = cfg['window'], cfg['baseline']
    if len(candles) < n + b:
        return reject('insufficient_history')
    rows = candles[-(n + b):]
    for c in rows:
        values = (c.open, c.high, c.low, c.close, c.volume)
        if (not all(isfinite(v) for v in values) or min(values[:4]) <= 0
                or c.volume <= 0 or c.low > min(c.open, c.close)
                or c.high < max(c.open, c.close)):
            return reject('invalid_or_zero_volume_candle')
    base, window = rows[:b], rows[b:]
    # Baseline may include the previous session; the PATTERN must be uninterrupted
    # and entirely within today's regular session. Never stitch overnight drift.
    if any(y.time <= x.time for x, y in zip(rows, rows[1:])):
        return reject('timestamps_not_increasing')
    if any(y.time - x.time != timedelta(minutes=5) or y.time.date() != x.time.date()
           for x, y in zip(window, window[1:])):
        return reject('pattern_gap_or_overnight')
    move = (window[-1].close / window[0].open - 1) * 100
    if not cfg['min_move_pct'] <= abs(move) <= cfg['max_move_pct']:
        return reject('net_move_outside_bounds')
    sign = 1 if move > 0 else -1
    dominant = sum((c.close - c.open) * sign > 0 for c in window) / n
    if diagnostics is not None:
        diagnostics.update(move_pct=move, dominant_fraction=dominant)
    if dominant < cfg['dominant_fraction']:
        return reject('dominant_colour')
    body_base, range_base, vol_base = (median([getattr(c, name) for c in base])
                                       for name in ('body', 'span', 'volume'))
    if min(body_base, range_base, vol_base) <= 0:
        return reject('zero_baseline_median')
    for c in window:
        for rule, failed in (
            ('body_vs_baseline', c.body > cfg['max_body_baseline_multiple'] * body_base),
            ('range_vs_baseline', c.span > cfg['max_range_baseline_multiple'] * range_base),
            ('body_pct', 100 * c.body / c.open > cfg['max_body_pct']),
            ('range_pct', 100 * c.span / c.open > cfg['max_range_pct']),
            ('volume_spike', c.volume > cfg['max_volume_baseline_multiple'] * vol_base)):
            if failed:
                return reject(rule)
    volume_ratio = mean(c.volume for c in window) / vol_base
    if volume_ratio > cfg['max_mean_volume_baseline_multiple']:
        return reject('mean_volume')
    prices = [window[0].open] + [c.close for c in window]
    net = abs(prices[-1] - prices[0])
    if max(abs(y - x) for x, y in zip(prices, prices[1:])) > net * cfg['max_step_share']:
        return reject('single_step_too_large')
    # Linear fit quality rejects zigzags even when candle colors pass.
    center = (len(prices) - 1) / 2
    avg = mean(prices)
    cov = sum((i - center) * (p - avg) for i, p in enumerate(prices))
    variance = sum((p - avg) ** 2 for p in prices)
    xvariance = sum((i - center) ** 2 for i in range(len(prices)))
    r2 = cov * cov / (variance * xvariance) if variance else 0
    if cov * sign <= 0 or r2 < cfg['min_r_squared']:
        return reject('slope_quality')
    if diagnostics is not None:
        diagnostics.update(reason='signal', r_squared=r2, volume_ratio=volume_ratio)
    return Signal('UP' if sign > 0 else 'DOWN', window[0].time,
                  window[-1].time + timedelta(minutes=5), move, dominant, r2, volume_ratio)
