"""Real browser-chart capture, Telegram photo delivery and durable deduplication."""
import json
import os
import re
from datetime import datetime, timedelta
from urllib.parse import quote


class AlertState:
    def __init__(self, path, cooldown):
        self.path, self.cooldown = path, cooldown
        self.sent = json.loads(path.read_text()) if path.exists() else {}

    def eligible(self, token, signal):
        last = self.sent.get(f'{token}:{signal.direction}')
        return not last or signal.end - datetime.fromisoformat(last) >= timedelta(minutes=self.cooldown)

    def mark(self, token, signal):
        self.sent[f'{token}:{signal.direction}'] = signal.end.isoformat()
        temporary = self.path.with_suffix('.tmp')
        temporary.write_text(json.dumps(self.sent, indent=2))
        temporary.replace(self.path)


class ChartBrowser:
    def __init__(self, cfg, runtime):
        self.cfg, self.runtime = cfg, runtime
        self.playwright = self.context = self.page = None

    def open(self):
        from playwright.sync_api import sync_playwright
        self.playwright = sync_playwright().start()
        self.context = self.playwright.chromium.launch_persistent_context(
            str(self.cfg.get('browser_profile', self.runtime / 'browser-profile')), headless=self.cfg['headless'],
            channel=self.cfg.get('browser_channel') or None,
            viewport={'width': 1600, 'height': 1000}, device_scale_factor=1)
        self.page = self.context.pages[0] if self.context.pages else self.context.new_page()
        self.page.set_default_timeout(self.cfg.get('chart_timeout_seconds', 90) * 1000)
        return self

    def url(self, symbol):
        return self.cfg['chart_url'].format(symbol=quote(symbol, safe=''), interval=5)

    def prepare_view(self):
        """Dismiss observed overlays and require Indian exchange time on the axis."""
        page = self.page
        for name in ('Close', 'Got it'):
            buttons = page.get_by_role('button', name=name, exact=True)
            for button in buttons.all():
                if button.is_visible():
                    button.click()
        zone = page.get_by_role('button', name='Timezone', exact=True)
        if 'UTC+5:30' not in zone.inner_text():
            zone.click()
            page.get_by_text('(UTC+5:30) Kolkata', exact=True).click()
        if 'UTC+5:30' not in zone.inner_text():
            raise RuntimeError('Cannot verify TradingView IST timezone.')

    def capture(self, instrument, signal):
        page = self.page
        page.goto(self.url(instrument['chart_symbol']), wait_until='domcontentloaded',
                  timeout=self.cfg.get('chart_timeout_seconds', 90) * 1000)
        page.locator(self.cfg['chart_ready_selector']).first.wait_for(state='visible')
        page.locator('canvas').first.wait_for(state='visible')
        self.prepare_view()
        # A canvas also exists on the blank loading shell. Require populated data.
        page.wait_for_function(r"""() => {
            const legend = document.querySelector('.chart-gui-wrapper__legend');
            return legend && /\bO\s*[0-9][0-9,.]*\s+H\s*[0-9]/.test(legend.innerText)
                && /(?:^|\n)Vol(?:ume)?(?:\n|$)/.test(legend.innerText);
        }""")
        # Fail closed if the browser hasn't actually selected the requested ticker.
        ticker = instrument['chart_symbol'].split(':', 1)[1]
        page.wait_for_function(
            "ticker => (document.title + ' ' + document.body.innerText).toUpperCase().split(/[^A-Z0-9_&.-]+/).includes(ticker)",
            arg=ticker)
        interval = page.get_by_role('button', name=re.compile(r'^5 (minutes|minute)$|^5m$', re.I))
        if not interval.count():
            # Observed TradingView legend exposes "5" immediately before NSE.
            legend = page.locator('.chart-gui-wrapper__legend').first.inner_text()
            if not re.search(r'(?:^|\n)5\n(?:NSE|MCX)(?:\n|$)', legend):
                raise RuntimeError('Cannot verify TradingView 5-minute interval; run --setup-chart.')
        legend = page.locator('.chart-gui-wrapper__legend').first.inner_text()
        delay = re.search(r'\d+\s+min delayed', legend, re.I)
        instrument['chart_delay'] = delay.group(0) if delay else 'No delay label detected (not a freshness guarantee)'
        tip = page.get_by_role('button', name='Got it', exact=True)
        if tip.count() and tip.first.is_visible():
            tip.first.click()
        # Keep the crosshair off historical bars so the legend shows latest data.
        page.mouse.move(1590, 5)
        page.wait_for_timeout(self.cfg['chart_settle_seconds'] * 1000)
        self.prepare_view()
        target = self.runtime / 'screenshots'
        target.mkdir(exist_ok=True)
        path = target / f"{instrument['token']}_{signal.end.strftime('%Y%m%d_%H%M')}_{signal.direction}.png"
        page.locator(self.cfg['chart_ready_selector']).first.screenshot(path=str(path))
        return path

    def close(self):
        try:
            if self.context:
                self.context.close()
        finally:
            if self.playwright:
                self.playwright.stop()


def photo_caption(instrument, signal, cfg):
    source = instrument.get('signal_source')
    replay = source == 'replay'
    historical = source == 'historical_review'
    local = instrument.get('chart_source') in ('angel', 'csv', 'local_diagnostic')
    broker = instrument.get('chart_source') == 'angel_browser'
    title = ('REPLAY TEST - not a live signal' if replay else
             'REVIEW - not live' if historical else
             'LIVE TEST' if cfg.get('test_alerts') else 'QUIET DRIFT')
    symbol = instrument['symbol'].removesuffix('-EQ')
    if instrument.get('signal_stage')=='developing':title='EARLY WATCH TEST' if cfg.get('test_alerts') else 'EARLY WATCH'
    lines = [f"{title} | {symbol} | Drift {signal.direction}",
             f"{signal.start:%d %b %H:%M}-{signal.end:%H:%M} IST | 5m | {signal.move_pct:+.2f}%"]
    if local:
        lines.append('CSV replay; chart ends at signal.' if replay else 'Angel data; chart ends at signal.')
    else:
        chart = 'Angel chart' if broker else 'TradingView'
        delay = instrument.get('chart_delay', 'delay unverified')
        lines.append(f"{chart} current view | {delay}")
        if replay:
            lines.append('CSV signal; image is NOT the CSV candles.')
        elif historical:
            lines.append('Later candles may be visible.')
    return '\n'.join(lines)


def send_photo(path, instrument, signal, cfg):
    return upload_photo(path, photo_caption(instrument, signal, cfg))


def upload_text(text):
    """Send an explicitly requested text alert without exposing bot credentials."""
    import requests
    try:
        response = requests.post(
            f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/sendMessage",
            data={'chat_id': os.environ['TELEGRAM_CHAT_ID'], 'text': text}, timeout=(10, 45))
        result = response.json()
    except (requests.RequestException, ValueError):
        raise RuntimeError('Telegram text request failed or timed out; delivery outcome may be unknown.') from None
    if not response.ok or not result.get('ok'):
        raise RuntimeError(f"Telegram rejected text (code {result.get('error_code', response.status_code)}).")
    return result['result']['message_id']


def upload_photo(path, caption):
    """Upload a photo with a plain-text caption; no broker dependency."""
    import mimetypes
    import requests
    # Never include request URLs or raw responses in errors: they contain bot credentials.
    try:
        with path.open('rb') as photo:
            response = requests.post(
                f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/sendPhoto",
                data={'chat_id': os.environ['TELEGRAM_CHAT_ID'], 'caption': caption},
                files={'photo': (path.name, photo, mimetypes.guess_type(path.name)[0] or 'application/octet-stream')},
                timeout=(10, 45))
        result = response.json()
    except (requests.RequestException, ValueError):
        raise RuntimeError('Telegram request failed or timed out; delivery outcome may be unknown.') from None
    if not response.ok or not result.get('ok'):
        raise RuntimeError(f"Telegram rejected photo (code {result.get('error_code', response.status_code)}).")
    return result['result']['message_id']


def send_and_record(path, instrument, signal, cfg, state):
    message_id = send_photo(path, instrument, signal, cfg)
    state.mark(instrument['token'], signal)
    return message_id
