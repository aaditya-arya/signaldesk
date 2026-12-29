import json
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch, Mock
import threading
from collections import deque

from driftwatch.detector import Candle
from driftwatch.detector_legacy import detect
from driftwatch.delivery import AlertState, send_and_record
from driftwatch.market import Angel, CandleBook, IST, select_universe, discover

CFG = json.loads((Path(__file__).resolve().parents[1] / 'configs/legacy-strict.json').read_text())
CFG.update(min_market_cap_crore=0, chart_source='local_diagnostic')  # Synthetic master has no cap source.
START = datetime(2026, 11, 20, 9, 15, tzinfo=IST)


def sample(direction=1):
    rows = []
    for i in range(CFG['baseline']):
        o, c = (100, 100.08) if i % 2 else (100.08, 100)
        rows.append(Candle(START + timedelta(minutes=5*i), o, max(o, c)+.03,
                           min(o, c)-.03, c, 1000))
    p = 100
    for i in range(CFG['window']):
        close = p + direction * .03
        rows.append(Candle(START + timedelta(minutes=5*len(rows)), p, max(p, close)+.02,
                           min(p, close)-.02, close, 900))
        p = close
    return rows


class LegacyDetectorTests(unittest.TestCase):
    def test_up_and_down_drift(self):
        for direction, label in [(1, 'UP'), (-1, 'DOWN')]:
            signal = detect(sample(direction), CFG)
            self.assertIsNotNone(signal)
            self.assertEqual(signal.direction, label)
            self.assertAlmostEqual(abs(signal.move_pct), .72)
            self.assertGreater(signal.r_squared, .99)

    def test_volume_spike_rejected(self):
        rows = sample()
        rows[-1] = replace(rows[-1], volume=2500)
        self.assertIsNone(detect(rows, CFG))

    def test_gradual_elevated_volume_rejected(self):
        rows = sample()
        rows[20:] = [replace(c, volume=1300) for c in rows[20:]]
        self.assertIsNone(detect(rows, CFG))

    def test_explosion_body_rejected(self):
        rows = sample()
        rows[-1] = replace(rows[-1], open=100, low=99.99, close=100.72, high=100.75)
        self.assertIsNone(detect(rows, CFG))

    def test_single_gap_jump_rejected(self):
        rows = sample()
        for i in range(32, len(rows)):
            c = rows[i]
            rows[i] = replace(c, open=c.open+.5, high=c.high+.5, low=c.low+.5, close=c.close+.5)
        self.assertIsNone(detect(rows, CFG))

    def test_color_fraction_rejected(self):
        rows = sample()
        for i in range(20, 30):
            c = rows[i]
            rows[i] = replace(c, open=c.close+.01, high=c.close+.03)
        self.assertIsNone(detect(rows, CFG))

    def test_missing_pattern_bar_and_overnight_rejected(self):
        rows = sample()
        rows[-1] = replace(rows[-1], time=rows[-1].time+timedelta(minutes=5))
        self.assertIsNone(detect(rows, CFG))
        rows[-1] = replace(rows[-1], time=rows[-1].time+timedelta(days=1))
        self.assertIsNone(detect(rows, CFG))

    def test_baseline_can_come_from_previous_session(self):
        rows = sample()
        for i in range(20):
            rows[i] = replace(rows[i], time=rows[i].time-timedelta(days=1))
        self.assertIsNotNone(detect(rows, CFG))

    def test_bad_data_and_insufficient_history_rejected(self):
        self.assertIsNone(detect(sample()[:30], CFG))
        for bad in [0, float('nan'), float('inf')]:
            rows = sample()
            rows[-1] = replace(rows[-1], volume=bad)
            self.assertIsNone(detect(rows, CFG))


class PipelineTests(unittest.TestCase):
    def test_full_universe_overflow_is_saved_not_dropped(self):
        master = [dict(token=str(i), symbol=f'STOCK{i:04}-EQ', exch_seg='NSE', instrumenttype='')
                  for i in range(3609)]
        response = Mock()
        response.json.return_value = master
        with tempfile.TemporaryDirectory() as folder, patch('requests.get', return_value=response):
            result = discover(CFG, Path(folder))
            self.assertEqual(len(result), 3609)
            self.assertEqual(sum(v['coverage'] == 'stream' for v in result.values()), 3000)
            saved = json.loads((Path(folder)/'universe.json').read_text())
            self.assertEqual(sum(v['coverage'] == 'historical_poll' for v in saved), 609)

    def test_local_hourly_budget_blocks_request(self):
        import time
        angel = Angel.__new__(Angel)
        angel.lock, angel.cfg = threading.Lock(), CFG
        angel.request_times = deque([time.monotonic()] * 4900)
        angel.api = Mock()
        with self.assertRaisesRegex(RuntimeError, 'budget exhausted'):
            angel.candles('1')
        angel.api.getCandleData.assert_not_called()

    def test_failed_delivery_does_not_mark_sent(self):
        signal = detect(sample(), CFG)
        state = Mock()
        with patch('driftwatch.delivery.send_photo', side_effect=RuntimeError('failed')):
            with self.assertRaises(RuntimeError):
                send_and_record(Path('test.png'), {'token': '1'}, signal, CFG, state)
        state.mark.assert_not_called()
        with patch('driftwatch.delivery.send_photo', return_value=42):
            self.assertEqual(send_and_record(Path('test.png'), {'token': '1'}, signal, CFG, state), 42)
        state.mark.assert_called_once_with('1', signal)

    def test_historical_adapter_excludes_incomplete_candles(self):
        rows = sample()
        angel = Angel.__new__(Angel)
        angel.cfg, angel.lock = CFG, threading.Lock()
        angel.last_request, angel.request_times = 0, deque()
        angel.api = Mock()
        angel.api.getCandleData.return_value = {'status': True, 'data': [
            [c.time.isoformat(), c.open, c.high, c.low, c.close, c.volume] for c in rows]}
        result = angel.candles('1', rows[-1].time+timedelta(minutes=5, seconds=4))
        self.assertEqual(len(result), len(rows)-1)
        self.assertEqual(angel.api.getCandleData.call_args.args[0]['interval'], 'FIVE_MINUTE')

    def test_discovery_includes_smallcap_series_excludes_derivatives(self):
        def instrument(token, symbol, exchange='NSE', kind=''):
            return dict(token=token, symbol=symbol, exch_seg=exchange, instrumenttype=kind)
        result = select_universe([
            instrument('1', 'BIG-EQ'), instrument('2', 'SMALL-SM'),
            instrument('3', 'TRADE-BE'), instrument('4', 'INDEX'),
            instrument('5', 'BIG26NOVFUT', kind='FUTSTK'),
            instrument('6', 'OTHER-EQ', exchange='BSE')], CFG['series'])
        self.assertEqual(set(result), {'1', '2', '3'})

    def test_dedup_survives_restart_and_opposite_direction_independent(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'state.json'
            state = AlertState(path, 120)
            signal = detect(sample(), CFG)
            self.assertTrue(state.eligible('1', signal))
            state.mark('1', signal)
            state = AlertState(path, 120)
            self.assertFalse(state.eligible('1', signal))
            self.assertTrue(state.eligible('1', replace(signal, direction='DOWN')))
            self.assertTrue(state.eligible('1', replace(signal, end=signal.end+timedelta(minutes=120))))

    def test_partial_first_bar_discarded_and_cumulative_volume_differenced(self):
        book = CandleBook(60)
        def tick(at, volume, price=10000):
            with patch('driftwatch.market.now_ist', return_value=at):
                book.tick(dict(token='1', exchange_timestamp=at.timestamp()*1000,
                               last_traded_price=price, volume_trade_for_the_day=volume))
        # Start mid-bar; first bar cannot be treated as a whole five-minute candle.
        for second in range(0, 7*60, 30):
            tick(START + timedelta(minutes=3, seconds=second), 10000 + second)
        rows = book.completed(START + timedelta(minutes=10, seconds=10)).get('1', [])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].time, START+timedelta(minutes=5))
        self.assertEqual(rows[0].volume, 300)
        self.assertEqual(rows[0].close, 100)

    def test_reconnect_invalidates_partial_candle(self):
        book = CandleBook(60)
        book.previous['1'] = (START, 100)
        book.active['1'] = {'time': START}
        book.reset(['1'])
        self.assertNotIn('1', book.previous)
        self.assertNotIn('1', book.active)


if __name__ == '__main__':
    unittest.main()
