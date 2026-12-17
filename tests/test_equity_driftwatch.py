from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DW_ROOT = ROOT / '2.0'
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(DW_ROOT) not in sys.path:
    sys.path.append(str(DW_ROOT))

from driftwatch import equity_technical as eq


class _FakeSmartAPI:
    def __init__(self, quotes_rows: list[dict], bars_5m: list[list], bars_1h: list[list]):
        self._quotes = quotes_rows
        self._bars_5m = bars_5m
        self._bars_1h = bars_1h

    def quotes(self, req: dict) -> dict:
        wanted = set(req.get('NSE') or [])
        return {'fetched': [r for r in self._quotes if str(r.get('symbolToken')) in wanted]}

    def candles(self, exchange: str, token: str, interval: str, from_dt, to_dt):
        return self._bars_5m if interval == 'FIVE_MINUTE' else self._bars_1h


class EquityDriftWatchTests(unittest.TestCase):
    def test_nse_intraday_volume_curve_is_monotonic_and_bounded(self):
        ist = eq.IST
        f_open = eq.nse_intraday_volume_fraction(datetime(2026, 12, 17, 9, 15, tzinfo=ist))
        f_930 = eq.nse_intraday_volume_fraction(datetime(2026, 12, 17, 9, 30, tzinfo=ist))
        f_noon = eq.nse_intraday_volume_fraction(datetime(2026, 12, 17, 12, 0, tzinfo=ist))
        f_close = eq.nse_intraday_volume_fraction(datetime(2026, 12, 17, 15, 30, tzinfo=ist))
        self.assertGreaterEqual(f_open, 0.04)
        self.assertLess(f_open, f_930)
        self.assertLess(f_930, f_noon)
        self.assertLess(f_noon, f_close)
        self.assertEqual(f_close, 1.0)

    def test_sweep_nse_quotes_ranks_relative_volume_not_market_cap(self):
        now = datetime(2026, 12, 17, 10, 30, tzinfo=eq.IST).astimezone(timezone.utc)
        baselines = {
            'RELIANCE': {'ticker': 'RELIANCE', 'symbol': 'RELIANCE-EQ', 'token': '2885', 'isin': 'INE002A01018', 'name': 'Reliance Industries', 'market_cap_crore': 1900000.0, 'cap_category': 'Large Cap', 'baseline_median_vol': 8_000_000.0, 'prev_close': 1400.0},
            'PATELENG': {'ticker': 'PATELENG', 'symbol': 'PATELENG-EQ', 'token': '11455', 'isin': 'INE244B01030', 'name': 'Patel Engineering', 'market_cap_crore': 4500.0, 'cap_category': 'Small Cap', 'baseline_median_vol': 1_500_000.0, 'prev_close': 50.0},
        }
        # Reliance: 1.05x pace RVOL & +0.5% move (ignored as normal); PatelEng: ~5.2x pace RVOL & +5.6% move (flagged!)
        vol_frac = eq.nse_intraday_volume_fraction(now)
        fake_quotes = [
            {'symbolToken': '2885', 'ltp': 1407.0, 'open': 1401.0, 'high': 1410.0, 'low': 1398.0, 'close': 1400.0, 'tradeVolume': int(8_000_000 * vol_frac * 1.05), 'exchFeedTime': '17-Dec-2026 10:30:00'},
            {'symbolToken': '11455', 'ltp': 52.8, 'open': 50.2, 'high': 53.0, 'low': 50.0, 'close': 50.0, 'tradeVolume': int(1_500_000 * vol_frac * 5.2), 'exchFeedTime': '17-Dec-2026 10:30:00'},
        ]
        api = _FakeSmartAPI(fake_quotes, [], [])
        sweep = eq.sweep_nse_quotes(baselines, api=api, now=now, pause_seconds=0.0)
        self.assertEqual(sweep['quotes_acquired'], 2)
        self.assertEqual(sweep['abnormal_movers_count'], 1)
        self.assertEqual(sweep['top_movers'][0]['ticker'], 'PATELENG')
        self.assertGreaterEqual(sweep['top_movers'][0]['intraday_rvol'], 5.0)
        self.assertEqual(sweep['top_movers'][0]['sweep_direction'], 'bullish')

    def test_analyze_equity_candidate_closed_candles_and_episode_dedup(self):
        now_ist = datetime(2026, 12, 17, 11, 16, tzinfo=eq.IST)
        now_utc = now_ist.astimezone(timezone.utc)
        # Build 70 closed 5m bars consolidating around 100 then breaking cleanly above 102 with 3x volume on last closed bar (11:10)
        t0 = now_ist - timedelta(minutes=5 * 71)
        bars_5m = []
        for i in range(70):
            bt = (t0 + timedelta(minutes=5 * i)).replace(second=0, microsecond=0)
            if i < 67:
                c = 100.0 + (1.4 if i % 6 == 2 else (-0.8 if i % 6 == 5 else 0.1))
                hi, lo, o, v = c + 0.5, c - 0.5, c - 0.1, 10000.0
            elif i < 69:
                c = 101.6 + (i - 67) * 0.2
                hi, lo, o, v = c + 0.3, c - 0.2, c - 0.2, 18000.0
            else:
                # Last closed bar: strong breakout above resistance with 3.5x volume
                o, c, hi, lo, v = 101.8, 104.2, 104.5, 101.7, 38000.0
            bars_5m.append([bt.isoformat(), round(o, 2), round(hi, 2), round(lo, 2), round(c, 2), v])

        rec = {
            'ticker': 'TESTEQ', 'symbol': 'TESTEQ-EQ', 'token': '99999', 'isin': 'INE999T01011',
            'name': 'Test Equity Ltd', 'market_cap_crore': 3200.0, 'cap_category': 'Small Cap',
            'ltp': 104.4, 'day_pct': 4.4, 'intraday_rvol': 3.6, 'intraday_range_pos': 0.94,
            'today_turnover_cr': 18.5, 'bhav_5d_rvol': 2.4, 'bhav_5d_pattern': 'accumulation_up',
            'feed_time': '17-Dec-2026 11:15:30', 'is_priority': False,
        }
        base = {'daily_bars': []}
        api = _FakeSmartAPI([], bars_5m, [])
        with tempfile.TemporaryDirectory() as td:
            ep_db = Path(td) / 'ep.sqlite3'
            ms_db = Path(td) / 'ms.sqlite3'
            r1 = eq.analyze_equity_candidate(rec, base, api=api, now=now_utc, episodes_db=ep_db, structure_db=ms_db, pause_seconds=0.0)
            self.assertIsNotNone(r1)
            self.assertIsNone(r1['market_direction_probability'])
            self.assertEqual(r1['ticker'], 'TESTEQ')
            # Second identical run must NOT re-trigger episode notification (zero repeat spam!)
            r2 = eq.analyze_equity_candidate(rec, base, api=api, now=now_utc, episodes_db=ep_db, structure_db=ms_db, pause_seconds=0.0)
            self.assertFalse(r2['episode']['should_deliver'])


if __name__ == '__main__':
    unittest.main()
