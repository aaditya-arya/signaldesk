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

from driftwatch import paper_journal as pj


def _synth_5m_day(start_ist: datetime, prices: list[float]) -> list[dict]:
    bars = []
    for idx, c in enumerate(prices):
        bt = start_ist + timedelta(minutes=5 * idx)
        o = prices[idx - 1] if idx > 0 else c
        hi = max(o, c) + 0.8
        lo = min(o, c) - 0.6
        bars.append({
            'dt': bt,
            'time': bt.isoformat(),
            'open': round(o, 2),
            'high': round(hi, 2),
            'low': round(lo, 2),
            'close': round(c, 2),
            'volume': 12000.0 + (idx % 7) * 1500.0,
        })
    return bars


class _FakeCandleAPI:
    def __init__(self, rows: list[list]):
        self._rows = rows

    def candles(self, exchange: str, token: str, interval: str, start, end):
        return self._rows


class PaperJournalTests(unittest.TestCase):
    def test_entry_snapshot_1lakh_and_1530_closeout_screenshots(self):
        start_ist = datetime(2026, 12, 17, 9, 15, tzinfo=pj.IST)
        # 75 bars = full NSE session 09:15 to 15:25 (closes at 15:30 IST)
        prices = [100.0 + i * 0.15 for i in range(30)] + [104.5 + i * 0.25 for i in range(45)]
        full_bars = _synth_5m_day(start_ist, prices)
        entry_dt = full_bars[29]['dt'] + timedelta(minutes=5)  # 11:45 IST
        entry_px = full_bars[29]['close']

        with tempfile.TemporaryDirectory() as td:
            db_p = Path(td) / 'pj.sqlite3'
            ch_dir = Path(td) / 'charts'
            r1 = pj.record_entry(
                asset_class='equity',
                exchange='NSE',
                asset_key='TESTSTOCK',
                symbol='TESTSTOCK-EQ',
                token='12345',
                raw_direction='breakout_up',
                entry_price=entry_px,
                closed_5m_bars=full_bars,  # Deliberately pass full day; record_entry MUST strip future bars!
                conclusion='Intraday bullish breakout (Pace RVOL 3.4×)',
                timeframe='5m',
                technical_strength=0.78,
                trigger_level=103.5,
                entry_dt=entry_dt,
                db_path=db_p,
                charts_dir=ch_dir,
            )
            self.assertIsNotNone(r1)
            self.assertTrue(r1['created'])
            self.assertTrue(r1['settle_after'].startswith('2026-12-17T15:30:00'))
            entry_png = ch_dir / Path(r1['entry_chart_path']).name
            self.assertTrue(entry_png.is_file())
            self.assertGreater(entry_png.stat().st_size, 5000)

            # Duplicate entry on same symbol/session/direction must NOT double-enter ₹1,00,000
            r2 = pj.record_entry(
                asset_class='equity', exchange='NSE', asset_key='TESTSTOCK', symbol='TESTSTOCK-EQ',
                token='12345', raw_direction='breakout_up', entry_price=entry_px + 1.0,
                closed_5m_bars=full_bars[:30], conclusion='Repeat tick', entry_dt=entry_dt + timedelta(minutes=5),
                db_path=db_p, charts_dir=ch_dir,
            )
            self.assertFalse(r2['created'])

            # Settle automatically at 15:35 IST
            raw_rows = [[b['time'], b['open'], b['high'], b['low'], b['close'], b['volume']] for b in full_bars]
            res = pj.settle_due_trades(
                now=datetime(2026, 12, 17, 15, 35, tzinfo=pj.IST).astimezone(timezone.utc),
                api=_FakeCandleAPI(raw_rows),
                db_path=db_p,
                charts_dir=ch_dir,
            )
            self.assertEqual(res['settled'], 1)

            summ = pj.summary(db_p)
            self.assertEqual(summ['settled_trades'], 1)
            self.assertEqual(summ['wins'], 1)
            tr = summ['trades'][0]
            self.assertEqual(tr['notional_inr'], 100000.0)
            self.assertGreater(tr['net_pnl_inr'], 0.0)
            self.assertGreater(tr['final_value_inr'], 100000.0)
            self.assertGreater(tr['mfe_pct'], 0.0)
            close_png = ch_dir / Path(tr['close_chart_path']).name
            self.assertTrue(close_png.is_file())
            self.assertGreater(close_png.stat().st_size, 5000)


if __name__ == '__main__':
    unittest.main()
