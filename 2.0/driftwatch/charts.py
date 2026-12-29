"""Render actual supplied OHLCV; never fetch a separate browser/feed."""
from datetime import timedelta

from .market import IST
from .sessions import session_bounds


def render_chart(candles, instrument, signal, path, label='LIVE'):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import matplotlib.dates as dates
    from matplotlib.patches import Rectangle

    # Never show candles after the detector's decision point.
    rows = [c for c in candles if signal is None or c.time < signal.end]
    if not rows:
        raise ValueError('No candles available to draw at the signal time.')
    day = signal.start.date() if signal else rows[-1].time.date()
    rows = [c for c in rows if c.time.date() == day]
    fig, (price, volume) = plt.subplots(2, 1, figsize=(14, 8), sharex=True,
                                       gridspec_kw={'height_ratios': [4, 1]}, layout='constrained')
    try:
        width = 3.4 / (24 * 60)
        for c in rows:
            x = dates.date2num(c.time)
            color = '#16845b' if c.close >= c.open else '#c74444'
            price.vlines(x, c.low, c.high, color=color, linewidth=1)
            if c.close == c.open:
                price.hlines(c.open, x-width/2, x+width/2, color=color, linewidth=1.2)
            else:
                price.add_patch(Rectangle((x-width/2, min(c.open, c.close)), width,
                                          abs(c.close-c.open), facecolor=color, edgecolor=color))
            volume.bar(x, c.volume, width=width, color=color, alpha=.7)
        price.autoscale_view()
        if signal:
            for axis in (price, volume):
                axis.axvspan(signal.start, signal.end, color='#e7ba3b', alpha=.16)
            title = (f"{label} | {instrument['symbol']} | 5-minute quiet {signal.direction} drift "
                     f"{signal.move_pct:+.2f}%\n{signal.start:%d %b %Y, %H:%M} - {signal.end:%H:%M} IST")
            price.text(.01, .98, f'Score {signal.score:.1f}/100 | {signal.window} bars | Color {signal.dominant_fraction:.0%} | slope R2 {signal.r_squared:.2f} | '
                       f'volume/baseline {signal.volume_ratio:.2f}x', transform=price.transAxes,
                       va='top', fontsize=9, bbox={'facecolor': 'white', 'alpha': .8, 'edgecolor': 'none'})
        else:
            title = f"{label} | {instrument['symbol']} | actual 5-minute candles | {rows[-1].time:%d %b %Y}"
        fig.suptitle(title, fontsize=14, fontweight='bold')
        price.set_ylabel('Price (INR)')
        volume.set_ylabel('Volume')
        source = 'replay CSV' if label.startswith('REPLAY') else 'Angel One SmartAPI'
        note = 'Gold shading = detected pattern; no future candles shown.' if signal else 'Actual broker data; no drift signal claimed.'
        volume.set_xlabel(f'Candle open time (IST) | Source: {source}\n{note}')
        volume.xaxis.set_major_formatter(dates.DateFormatter('%H:%M', tz=IST))
        for axis in (price, volume):
            axis.grid(alpha=.2)
        # A fixed full-session axis shows real gaps and the 09:15 market open.
        # Space after a historical decision stays empty; no future bars are added.
        start, end = session_bounds(day)
        volume.set_xlim(start-timedelta(minutes=2.5), end)
        ticks = [start] + [start.replace(hour=hour, minute=0) for hour in range(10,16)] + [end]
        volume.set_xticks(ticks)
        path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(path, dpi=135)
    finally:
        plt.close(fig)
    return path
