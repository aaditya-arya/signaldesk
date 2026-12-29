"""One real cached Angel signal -> actual broker screenshot -> Telegram photo."""
import os
from dataclasses import asdict
from pathlib import Path

from .angel_chart import AngelChartBrowser
from .charts import render_chart
from .delivery import upload_photo, ChartBrowser
from .market import load_universe, now_ist
from .universe import save_json
from .week import daily_signals, unpacked


def run_cycle(cfg, runtime, symbol='NSE:AEROFLEX', *, temporary_chart=False):
    from dotenv import load_dotenv
    import json
    load_dotenv(Path(__file__).resolve().parents[1]/'.env')
    missing = [k for k in ('TELEGRAM_BOT_TOKEN', 'TELEGRAM_CHAT_ID') if not os.getenv(k, '').strip()]
    if missing:
        raise ValueError('Fill local .env: '+', '.join(missing))
    instrument = next((r for r in load_universe(cfg, runtime).values() if r['chart_symbol'] == symbol), None)
    if instrument is None:
        raise ValueError('Cycle test symbol is absent from the filtered universe.')
    paths = sorted((runtime/'week').glob(f"*_*/candles/{instrument['token']}.json"))
    if not paths:
        raise ValueError('No real Angel candle cache for this stock. Run the historical dry-run first.')
    source = paths[-1]
    rows = unpacked(json.loads(source.read_text()))
    days = sorted({c.time.date() for c in rows})
    signals = daily_signals(rows, days, cfg)
    stamp = now_ist()
    manifest = runtime/f'cycle-test-{stamp:%Y%m%d_%H%M%S_%f}.json'
    report = {'status': 'no_signal', 'source': str(source), 'symbol': symbol,
              'mode': 'historical_cycle_test', 'telegram_sent': False,
              'temporary_chart': temporary_chart}
    save_json(manifest, report)
    if not signals:
        print('CYCLE: real candles produced no signal. No screenshot or Telegram photo.')
        return report
    signal = signals[0]
    report.update(status='detected', signal=asdict(signal))
    save_json(manifest, report)
    print(f"CYCLE: actual cached Angel candles -> {instrument['symbol']} quiet {signal.direction} "
          f"{signal.move_pct:+.2f}% | {signal.start:%d %b %Y %H:%M}-{signal.end:%H:%M} IST", flush=True)
    needs_setup = not (runtime/'angel-chart-setup.json').exists()
    browser = None
    try:
        if temporary_chart:
            image = runtime/'screenshots'/f'temporary_cycle_{instrument["token"]}_{stamp:%Y%m%d_%H%M%S}.png'
            render_chart(rows, instrument, signal, image, label='TEST - TEMPORARY LOCAL CHART')
        else:
            tradingview = cfg.get('chart_source') == 'tradingview'
            browser = (ChartBrowser if tradingview else AngelChartBrowser)(cfg, runtime).open()
            if needs_setup and not tradingview:
                report['status'] = 'awaiting_manual_angel_login'
                save_json(manifest, report)
                browser.setup(instrument)
            image = browser.capture(instrument, signal)
        report.update(status='captured', image=str(image))
        save_json(manifest, report)
        caption = (f"END-TO-END HISTORICAL TEST - not a live alert\n"
                   f"{instrument['symbol']} | quiet {signal.direction} drift {signal.move_pct:+.2f}% | 5 min\n"
                   f"Formed {signal.start:%d %b %Y %H:%M}-{signal.end:%H:%M} IST\n"
                   f"Score {signal.score:.1f}/100 | {signal.window} bars | Colour agreement: {signal.dominant_fraction:.0%} | R2: {signal.r_squared:.2f} | "
                   f"Mean volume: {signal.volume_ratio:.2f}x baseline\n"
                   f"Wick pressure: {signal.wick_pressure:+.2f} | Rejection-wick flags: {len(signal.wick_flags)} (soft)\n"
                   'Detection: actual cached Angel SmartAPI candles.\n'
                   + ('Image: TEMPORARY LOCAL CHART, rendered from the same Angel candles through the signal. '
                      'Not an Angel web screenshot.' if temporary_chart else
                      'Image: TradingView CURRENT VIEW; it can show later candles. '
                      f"Chart feed: {instrument.get('chart_delay', 'Check delay label')}." if cfg.get('chart_source') == 'tradingview' else
                      'Image: actual Angel One web chart CURRENT VIEW; it can show later candles.'))
        report['status'] = 'upload_attempted'
        save_json(manifest, report)
        message_id = upload_photo(image, caption)
        report.update(status='delivered', telegram_sent=True, message_id=message_id)
        kind = ('temporary local chart' if temporary_chart else
                'TradingView screenshot' if cfg.get('chart_source') == 'tradingview' else 'actual Angel screenshot')
        print(f'CYCLE PASS: Telegram acknowledged the {kind} (message {message_id}).', flush=True)
        return report
    except KeyboardInterrupt:
        report['status'] = 'interrupted'
        raise
    except Exception as error:
        report.update(status='delivery_unknown' if report['status'] == 'upload_attempted' else 'failed_before_delivery',
                      error_type=type(error).__name__)
        raise
    finally:
        save_json(manifest, report)
        if browser:
            try:
                browser.close()
            except Exception as error:
                report['cleanup_error_type'] = type(error).__name__
                save_json(manifest, report)
