"""Screenshots of Angel's actual web chart. No locally drawn candle fallback."""
import re
import time
from urllib.parse import quote, urlparse

from .delivery import ChartBrowser


def validate_chart_text(symbol, identity, interval, volume, ohlc):
    ticker = symbol.split(':')[-1].rsplit('-', 1)[0].upper()
    words = re.split(r'[^A-Z0-9_&.-]+', identity.upper())
    if ticker not in words and f'{ticker}-EQ' not in words:
        raise RuntimeError('Angel chart ticker cannot be verified; screenshot not sent.')
    if not re.fullmatch(r'\s*(?:5m|5|5 min|5 minutes)\s*', interval, re.I):
        raise RuntimeError('Angel chart must visibly show the 5-minute interval.')
    if not re.search(r'\bVol(?:ume)?\b', volume, re.I):
        raise RuntimeError('Angel chart Volume indicator cannot be verified.')
    if not all(re.search(rf'\b{letter}\s*[:\s]?\s*[\d,]+(?:\.\d+)?', ohlc) for letter in 'OHLC'):
        raise RuntimeError('Angel chart OHLC data is not ready; screenshot not sent.')


class AngelChartBrowser(ChartBrowser):
    def open(self):
        # Broker login is separate from SmartAPI and from the old TradingView profile.
        from playwright.sync_api import sync_playwright
        self.playwright = sync_playwright().start()
        self.context = self.playwright.chromium.launch_persistent_context(
            str(self.runtime/'angel-browser-profile'), headless=self.cfg.get('headless', False),
            channel=self.cfg.get('browser_channel') or None,
            viewport={'width': 1600, 'height': 1000}, device_scale_factor=1)
        self.page = self.context.pages[0] if self.context.pages else self.context.new_page()
        self.page.set_default_timeout(self.cfg.get('chart_timeout_seconds', 90)*1000)
        return self

    def url(self, symbol, token=''):
        url = self.cfg['angel_chart_url'].format(symbol=quote(symbol.split(':')[-1], safe=''), token=quote(token, safe=''))
        parsed = urlparse(url)
        if parsed.scheme != 'https' or parsed.hostname not in ('www.angelone.in', 'angelone.in'):
            raise ValueError('Angel chart URL must be an HTTPS Angel One page.')
        return url

    def chart_frame(self):
        selector = self.cfg.get('angel_chart_selector') or '.chart-container'
        if selector.strip().lower() in ('html', 'body', '*', ':root'):
            raise ValueError('Select the chart panel, not the whole account page.')
        deadline = time.monotonic()+self.cfg.get('chart_timeout_seconds', 90)
        while time.monotonic() < deadline:
            for text in ('Login with Mobile Number', 'OTP Sent'):
                login = self.page.get_by_text(text, exact=True)
                if login.count() and login.first.is_visible():
                    raise RuntimeError('Angel web chart is signed out. Run --setup-chart on your own PC and '
                                       'complete the SMS/email OTP in its browser. SmartAPI login is separate.')
            for frame in self.page.frames:
                chart = frame.locator(selector)
                if chart.count() and chart.first.is_visible() and chart.first.locator('canvas').count():
                    return frame, chart.first
            self.page.wait_for_timeout(250)
        raise RuntimeError('Angel chart element unavailable. Run --setup-chart, log in manually and open the full chart. '
                           'If needed set angel_chart_selector to the chart-only element, never the account page.')

    def setup(self, instrument=None):
        instrument = instrument or {'token': 'preview', 'symbol': 'RELIANCE-EQ', 'chart_symbol': 'NSE:RELIANCE'}
        self.page.goto(self.url(instrument['chart_symbol'], instrument['token']), wait_until='domcontentloaded')
        # Authentication is manual. Never submit credentials or request/resend OTPs.
        input(f"In Angel One: finish signing in, open {instrument['chart_symbol']} candlesticks, select 5m and Volume. "
              'Keep the full chart open, then press Enter here. Credentials stay in the browser: ')
        # Validate and save a real preview immediately, without posting anything.
        from .market import now_ist
        from types import SimpleNamespace
        image = self.capture(instrument,
                             SimpleNamespace(end=now_ist(), direction='PREVIEW'), navigate=False)
        from .universe import save_json
        save_json(self.runtime/'angel-chart-setup.json', {'validated_at': now_ist().isoformat(),
                                                       'symbol': instrument['chart_symbol'], 'preview': str(image)})
        return image

    def capture(self, instrument, signal, navigate=True):
        target_url = self.url(instrument['chart_symbol'], instrument['token'])
        # A fixed Angel workspace URL must preserve the current chart session.
        if navigate and (self.page.url.split('?')[0] != target_url.split('?')[0]
                         or '{symbol}' in self.cfg['angel_chart_url'] or '{token}' in self.cfg['angel_chart_url']):
            self.page.goto(target_url, wait_until='domcontentloaded')
        frame, chart = self.chart_frame()
        identity_selector = self.cfg.get('angel_chart_identity_selector') or '[data-name="legend-source-title"]'
        identity = frame.locator(identity_selector).first
        if not identity.count():
            raise RuntimeError('Cannot read Angel chart ticker. Configure angel_chart_identity_selector after setup.')
        ticker = instrument['chart_symbol'].split(':')[-1]
        if not {ticker.upper(), ticker.upper()+'-EQ'} & set(re.split(r'[^A-Z0-9_&.-]+', identity.inner_text().upper())):
            search = frame.locator(self.cfg.get('angel_chart_search_button_selector') or '[data-name="header-toolbar-symbol-search"]')
            if not search.count():
                raise RuntimeError('Angel symbol switcher unavailable. Configure the chart search selectors.')
            search.first.click()
            field = frame.locator(self.cfg.get('angel_chart_search_input_selector') or 'input[data-role="search"]')
            field.first.fill(ticker)
            result = frame.locator(self.cfg.get('angel_chart_search_result_selector') or '[data-name="symbol-search-dialog-content-item"]')
            # Choose a row containing both the exact ticker and NSE, never first fuzzy match.
            result = result.filter(has_text=re.compile(rf'\b{re.escape(ticker)}\b')).filter(has_text='NSE')
            if result.count() != 1:
                raise RuntimeError('Angel symbol search is ambiguous; screenshot not sent.')
            result.click()
            identity.filter(has_text=re.compile(rf'\b{re.escape(ticker)}\b')).wait_for()
        interval_selector = self.cfg.get('angel_chart_interval_selector') or '[data-name="header-toolbar-intervals"]'
        volume_selector = self.cfg.get('angel_chart_volume_selector') or '.chart-gui-wrapper__legend'
        ready_selector = self.cfg.get('angel_chart_ready_selector') or '.chart-gui-wrapper__legend'
        if not chart.locator('canvas').count():
            raise RuntimeError('Angel chart canvas unavailable.')
        self.page.mouse.move(0, 0)
        self.page.wait_for_timeout(self.cfg.get('chart_settle_seconds', 8)*1000)
        interval = frame.locator(interval_selector).first.inner_text()
        volume = frame.locator(volume_selector).first.inner_text()
        ohlc = frame.locator(ready_selector).first.inner_text()
        validate_chart_text(instrument['chart_symbol'], identity.inner_text(), interval, volume, ohlc)
        folder = self.runtime/'screenshots'
        folder.mkdir(exist_ok=True)
        path = folder/f"angel_{instrument['token']}_{signal.end:%Y%m%d_%H%M}_{signal.direction}.png"
        chart.screenshot(path=str(path))
        instrument.update(chart_source='angel_browser', chart_delay='Angel One web chart; current visible view')
        return path
