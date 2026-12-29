"""Tests for Stocks in Focus (Daily + Weekly) registry, rollover, and intraday watch engine."""
from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from server import live_paper, news_importance as importance, product, research_store as store, stocks_in_focus as sif

IST = ZoneInfo('Asia/Kolkata')


def _ist(year, month, day, hour, minute=0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=IST).astimezone(timezone.utc)


def _seed_market_db(path: Path) -> None:
    product.initialize(path)
    with store.connect(path) as db:
        db.execute(
            "INSERT INTO securities VALUES(?,?,?,?,?,?,?,?,?)",
            ('NSE:SPMLINFRA:EQ', 'NSE', 'SPMLINFRA', 'INE937A01023', 'SPML Infra Limited', '11915', 'EQ', 'current', '{}'),
        )
        db.execute(
            "INSERT INTO securities VALUES(?,?,?,?,?,?,?,?,?)",
            ('NSE:INTERARCH:EQ', 'NSE', 'INTERARCH', 'INE00M901018', 'Interarch Building Solutions Limited', '24851', 'EQ', 'current', '{}'),
        )
        db.execute(
            "INSERT INTO securities VALUES(?,?,?,?,?,?,?,?,?)",
            ('BSE:544588', 'BSE', 'SKYWAYS', 'INE0XYZ01011', 'Skyways Air Services Limited', '544588', 'M', 'current', '{}'),
        )


def _insert_news(live_path: Path, event: dict) -> None:
    with store.connect(live_path) as db:
        db.execute(
            'INSERT OR REPLACE INTO live_news VALUES(?,?,?,?,?,?)',
            (
                event['id'],
                event.get('provider', 'bse'),
                event['published_at'],
                event.get('acquired_at') or event['published_at'],
                'official_news_ready',
                store.encode(event),
            ),
        )


class _FakeSmartAPI:
    def __init__(self, quotes_list: list[dict], candle_vols: dict[str, list[float]] | None = None):
        self.quotes_list = quotes_list
        self.candle_vols = candle_vols or {}
        self.quote_calls = 0
        self.candle_calls = 0

    def quotes(self, exchange_tokens: dict[str, list[str]]) -> dict:
        self.quote_calls += 1
        wanted = {(ex, str(t)) for ex, toks in exchange_tokens.items() for t in toks}
        fetched = [q for q in self.quotes_list if (q['exchange'], str(q['symbolToken'])) in wanted]
        return {'fetched': fetched, 'unfetched': []}

    def candles(self, exchange: str, token: str, interval: str, start, end) -> list:
        self.candle_calls += 1
        vols = self.candle_vols.get(str(token), [])
        return [[f'2026-12-{i + 1:02d}T00:00:00+05:30', 100.0, 105.0, 98.0, 102.0, v] for i, v in enumerate(vols)]


class StocksInFocusTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.live_path = self.root / 'live-paper.sqlite3'
        self.market_path = self.root / 'market.sqlite3'
        live_paper.initialize(self.live_path)
        _seed_market_db(self.market_path)

    def _gate(self, *, event_type='order_win', direction='potentially_positive', ticker='SPMLINFRA',
              company_key='INE937A01023', name='SPML Infra Limited'):
        return {
            'version': importance.VERSION,
            'decision': 'deliver',
            'preference': 'highly_selective',
            'event_type': event_type,
            'direction': direction,
            'issuer': {'company_key': company_key, 'ticker': ticker, 'name': name},
            'reason': 'Material disclosure',
        }

    def test_auto_registration_and_exclusions(self):
        pub = _ist(2026, 12, 29, 8, 5).isoformat()
        ev = {
            'id': 'ev-spml-1',
            'provider': 'bse',
            'title': 'Press Release - Order Win of Rs 532 Crore from POWERGRID',
            'published_at': pub,
            'earliest_published_at': pub,
            'url': 'https://www.bseindia.com/spml.pdf',
            'security_identity': {'company_key': 'INE937A01023', 'ticker': 'SPMLINFRA', 'name': 'SPML Infra Limited'},
            'fast_fact': {'category': 'Order win', 'order_value_cr': 532.0, 'counterparty': 'POWERGRID'},
        }
        _insert_news(self.live_path, ev)

        with patch.object(sif, 'DEFAULT_MARKET_DB', self.market_path):
            live_paper.enqueue_alert(
                self.live_path,
                ev['id'],
                1,
                '<b>SPML Infra | ₹532 Cr Order Win</b>',
                source=ev['url'],
                importance_decision=self._gate(),
            )
            # Excluded: commodity notice, synthetic test, unexplained market_reaction
            live_paper.enqueue_alert(
                self.live_path,
                'commodity:ng-1',
                1,
                '<b>Natural Gas | EIA Storage</b>',
                importance_decision=self._gate(event_type='commodity_storage', ticker='NG', company_key='commodity:ng'),
                commodity_notice={'asset': 'natural_gas', 'as_of': pub},
            )
            live_paper.enqueue_alert(
                self.live_path,
                'synthetic-test-1',
                1,
                '<b>SYSTEM TEST | Delivery Verification</b>',
                importance_decision=self._gate(ticker='TEST', company_key='INE000000000'),
            )
            live_paper.enqueue_alert(
                self.live_path,
                'ev-unexplained-1',
                1,
                '<b>Stock up 4.2%</b>',
                importance_decision=self._gate(event_type='market_reaction', ticker='XYZ', company_key='INE111111111'),
            )

        snap = sif.list_focus_stocks(self.live_path, now=_ist(2026, 12, 29, 8, 30))
        self.assertEqual(snap['counts']['focus'], 1)
        self.assertEqual(snap['counts']['weekly'], 0)
        item = snap['focus'][0]
        self.assertEqual(item['ticker'], 'SPMLINFRA')
        self.assertEqual(item['instrument_token'], '11915')
        self.assertEqual(item['exchange'], 'NSE')
        self.assertIn('532 Cr', item['catalyst_headline'])
        self.assertEqual(item['focus_session'], '2026-12-29')

    def test_session_assignment_rollover_to_weekly_and_expiry(self):
        # 1. Pre-market news on Tue Dec 29 at 08:05 IST -> focus_session = 2026-12-29
        # 2. Intraday news on Tue Dec 29 at 11:00 IST -> focus_session = 2026-12-30 (ready for next open!)
        ev_pre = {
            'id': 'ev-pre',
            'published_at': _ist(2026, 12, 29, 8, 5).isoformat(),
            'url': 'https://bse.test/pre.pdf',
            'security_identity': {'company_key': 'INE937A01023', 'ticker': 'SPMLINFRA', 'name': 'SPML Infra Limited'},
            'fast_fact': {'category': 'Order win', 'order_value_cr': 532.0},
        }
        ev_intra = {
            'id': 'ev-intra',
            'published_at': _ist(2026, 12, 29, 11, 0).isoformat(),
            'url': 'https://bse.test/intra.pdf',
            'security_identity': {'company_key': 'INE00M901018', 'ticker': 'INTERARCH', 'name': 'Interarch Building Solutions'},
            'fast_fact': {'category': 'Order win', 'order_value_cr': 116.0},
        }
        with store.connect(self.live_path) as db:
            sif.register_from_alert(db, ev_pre, self._gate(), market_path=self.market_path)
            sif.register_from_alert(
                db, ev_intra,
                self._gate(ticker='INTERARCH', company_key='INE00M901018', name='Interarch Building Solutions'),
                market_path=self.market_path,
            )

        # During Tue Dec 29 market (12:00 IST): BOTH are in Section 1 (Stocks in Focus)
        s_tue_mid = sif.list_focus_stocks(self.live_path, now=_ist(2026, 12, 29, 12, 0))
        self.assertEqual({x['ticker'] for x in s_tue_mid['focus']}, {'SPMLINFRA', 'INTERARCH'})
        self.assertEqual(s_tue_mid['weekly'], [])

        # After Tue Dec 29 close (16:50 IST): active_session advances to Wed 2026-12-30.
        # Pre-market SPMLINFRA rolls to Weekly; intraday INTERARCH stays in Stocks in Focus for Wed open!
        s_tue_eve = sif.list_focus_stocks(self.live_path, now=_ist(2026, 12, 29, 16, 50))
        self.assertEqual(s_tue_eve['active_session'], '2026-12-30')
        self.assertEqual([x['ticker'] for x in s_tue_eve['focus']], ['INTERARCH'])
        self.assertEqual([x['ticker'] for x in s_tue_eve['weekly']], ['SPMLINFRA'])

        # Thu Dec 31 morning (09:00 IST): Both are now in Weekly Focus!
        s_thu = sif.list_focus_stocks(self.live_path, now=_ist(2026, 12, 31, 9, 0))
        self.assertEqual(s_thu['focus'], [])
        self.assertEqual({x['ticker'] for x in s_thu['weekly']}, {'SPMLINFRA', 'INTERARCH'})

        # Two weeks later (Jan 12, 2027): Both expired cleanly from Weekly Focus
        s_expired = sif.list_focus_stocks(self.live_path, now=_ist(2027, 1, 12, 10, 0))
        self.assertEqual(s_expired['counts']['total'], 0)

    def test_intraday_watch_positive_move_without_volume_and_with_volume_surge(self):
        # Register SPML (positive news) in Focus for Tue Dec 29
        ev = {
            'id': 'ev-spml-watch',
            'published_at': _ist(2026, 12, 29, 8, 5).isoformat(),
            'url': 'https://bse.test/spml.pdf',
            'security_identity': {'company_key': 'INE937A01023', 'ticker': 'SPMLINFRA', 'name': 'SPML Infra Limited'},
            'fast_fact': {'category': 'Order win', 'order_value_cr': 532.0, 'counterparty': 'POWERGRID'},
        }
        _insert_news(self.live_path, ev)
        with store.connect(self.live_path) as db:
            sif.register_from_alert(db, ev, self._gate(), market_path=self.market_path)

        # Tick 1: 09:42 IST — stock up +2.6% from open, LOW/normal volume (NO volume surge!)
        # Must STILL trigger one-liner Telegram alert with ZERO mention of volume!
        client_no_vol = _FakeSmartAPI(
            quotes_list=[{
                'exchange': 'NSE', 'symbolToken': '11915', 'tradingSymbol': 'SPMLINFRA-EQ',
                'open': 242.10, 'ltp': 248.40, 'high': 249.0, 'low': 241.5, 'close': 240.0,
                'tradeVolume': 8000,
            }],
            candle_vols={'11915': [120000.0] * 15},  # avg=120k -> expected ~14.4k -> ratio 0.56x (no surge)
        )
        res1 = sif.watch_tick(self.live_path, market_path=self.market_path, client=client_no_vol, now=_ist(2026, 12, 29, 9, 42))
        self.assertEqual(res1['alerts_enqueued'], 1)
        self.assertEqual(res1['quoted'], 1)

        with closing(sqlite3.connect(self.live_path)) as db:
            db.row_factory = sqlite3.Row
            alerts = db.execute("SELECT id, state, payload FROM live_alerts ORDER BY created_at").fetchall()
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]['state'], 'pending')
        p1 = json.loads(alerts[0]['payload'])
        self.assertIn('SPML Infra', p1['text'])
        self.assertIn('9:42 AM IST', p1['text'])
        self.assertIn('2.6%', p1['text'])
        self.assertIn('from open', p1['text'])
        self.assertNotIn('volume', p1['text'].lower())  # CRITICAL: zero mention of volume when no surge!

        # Tick 2: 09:45 IST — oscillates at +2.3% (still between 2% and 3%) -> NO duplicate alert!
        client_osc = _FakeSmartAPI(
            quotes_list=[{
                'exchange': 'NSE', 'symbolToken': '11915', 'tradingSymbol': 'SPMLINFRA-EQ',
                'open': 242.10, 'ltp': 247.70, 'high': 249.0, 'low': 241.5, 'close': 240.0,
                'tradeVolume': 9000,
            }],
        )
        res2 = sif.watch_tick(self.live_path, market_path=self.market_path, client=client_osc, now=_ist(2026, 12, 29, 9, 45))
        self.assertEqual(res2['alerts_enqueued'], 0)

        # Tick 3: 10:15 IST — climbs to +3.4% WITH genuine volume surge (85,000 vs expected ~19,200 = 4.4x)
        client_surge = _FakeSmartAPI(
            quotes_list=[{
                'exchange': 'NSE', 'symbolToken': '11915', 'tradingSymbol': 'SPMLINFRA-EQ',
                'open': 242.10, 'ltp': 250.35, 'high': 251.0, 'low': 241.5, 'close': 240.0,
                'tradeVolume': 85000,
            }],
        )
        res3 = sif.watch_tick(self.live_path, market_path=self.market_path, client=client_surge, now=_ist(2026, 12, 29, 10, 15))
        self.assertEqual(res3['alerts_enqueued'], 1)

        with closing(sqlite3.connect(self.live_path)) as db:
            db.row_factory = sqlite3.Row
            alerts = db.execute("SELECT id, state, payload FROM live_alerts ORDER BY rowid").fetchall()
        self.assertEqual(len(alerts), 2)
        p2 = json.loads(alerts[1]['payload'])
        self.assertIn('3.4%', p2['text'])
        self.assertIn('Volume surge', p2['text'])
        self.assertIn('×)', p2['text'])

    def test_opposite_direction_and_weekly_focus_delivery_passes_age_check(self):
        # Stock whose original news was 3 days ago (Mon Dec 28) -> on Thu Dec 31 it is in Weekly Focus.
        # Original news is > 24h old, yet its intraday move MUST pass LivePaper.deliver()!
        ev = {
            'id': 'ev-weekly-1',
            'published_at': _ist(2026, 12, 28, 8, 10).isoformat(),
            'url': 'https://bse.test/weekly.pdf',
            'security_identity': {'company_key': 'INE937A01023', 'ticker': 'SPMLINFRA', 'name': 'SPML Infra Limited'},
            'fast_fact': {'category': 'Order win', 'order_value_cr': 532.0},
        }
        _insert_news(self.live_path, ev)
        with store.connect(self.live_path) as db:
            sif.register_from_alert(db, ev, self._gate(), market_path=self.market_path)

        # Thu Dec 31 at 10:00 IST — stock drops -2.4% from open (opposite direction to positive news)
        client_down = _FakeSmartAPI(
            quotes_list=[{
                'exchange': 'NSE', 'symbolToken': '11915', 'tradingSymbol': 'SPMLINFRA-EQ',
                'open': 250.0, 'ltp': 244.0, 'high': 250.5, 'low': 243.5, 'close': 249.0,
                'tradeVolume': 6000,
            }],
            candle_vols={'11915': [100000.0] * 10},
        )
        res = sif.watch_tick(self.live_path, market_path=self.market_path, client=client_down, now=_ist(2026, 12, 31, 10, 0))
        self.assertEqual(res['alerts_enqueued'], 1)
        self.assertEqual(res['tracked_weekly'], 1)

        # Now run LivePaper.deliver() with mocked telegram_send and verify delivery succeeds (not held_age_review!)
        sent_messages = []

        def _fake_send(text, parse_mode=None, *, channel='equities'):
            sent_messages.append((text, parse_mode, channel))
            return {'status': 'sent', 'message_id': 999, 'channel': channel}

        svc = live_paper.LivePaper(path=self.live_path, research_path=self.root / 'research.sqlite3')
        with patch.object(live_paper, 'telegram_send', side_effect=_fake_send):
            # Make focus_notice as_of match current UTC time so deliver()'s now_utc freshness check sees it as live
            with store.connect(self.live_path) as db:
                row = db.execute("SELECT id, payload FROM live_alerts WHERE state='pending'").fetchone()
                pay = json.loads(row['payload'])
                pay['focus_notice']['as_of'] = datetime.now(timezone.utc).isoformat()
                db.execute('UPDATE live_alerts SET payload=? WHERE id=?', (store.encode(pay), row['id']))
            svc.deliver()

        self.assertEqual(len(sent_messages), 1)
        msg_text, parse_mode, _ = sent_messages[0]
        self.assertEqual(parse_mode, 'HTML')
        self.assertIn('📉', msg_text)
        self.assertIn('down <b>2.4%</b> from open', msg_text)
        self.assertIn('Weekly Focus', msg_text)
        self.assertNotIn('volume', msg_text.lower())

    def test_market_closed_is_zero_cost_noop(self):
        ev = {
            'id': 'ev-closed',
            'published_at': _ist(2026, 12, 29, 8, 5).isoformat(),
            'url': 'https://bse.test/closed.pdf',
            'security_identity': {'company_key': 'INE937A01023', 'ticker': 'SPMLINFRA', 'name': 'SPML Infra Limited'},
            'fast_fact': {'category': 'Order win', 'order_value_cr': 532.0},
        }
        with store.connect(self.live_path) as db:
            sif.register_from_alert(db, ev, self._gate(), market_path=self.market_path)

        client = _FakeSmartAPI(quotes_list=[])
        res = sif.watch_tick(self.live_path, market_path=self.market_path, client=client, now=_ist(2026, 12, 29, 16, 45))
        self.assertFalse(res['market_open'])
        self.assertEqual(res['status'], 'idle_market_closed')
        self.assertEqual(client.quote_calls, 0)

    def test_sync_from_recent_alerts_backfills_without_sending_telegram(self):
        pub = _ist(2026, 12, 29, 10, 23).isoformat()
        ev = {
            'id': 'ev-hist-1',
            'published_at': pub,
            'earliest_published_at': pub,
            'url': 'https://bse.test/hist.pdf',
            'security_identity': {'company_key': 'INE937A01023', 'ticker': 'SPMLINFRA', 'name': 'SPML Infra Limited'},
            'fast_fact': {'category': 'Order win', 'order_value_cr': 532.0},
        }
        _insert_news(self.live_path, ev)
        with store.connect(self.live_path) as db:
            db.execute(
                'INSERT INTO live_alerts VALUES(?,?,?,?,?,?,?,?)',
                ('al-hist-1', 'ev-hist-1', 1, 'sent', 0, 1, pub, store.encode({
                    'text': '<b>SPML Infra | ₹532 Cr Order Win</b>',
                    'source': ev['url'],
                    'importance': self._gate(),
                })),
            )
            before_alerts = db.execute('SELECT COUNT(*) FROM live_alerts').fetchone()[0]

        result = sif.sync_from_recent_alerts(self.live_path, market_path=self.market_path, now=_ist(2026, 12, 29, 17, 0))
        self.assertEqual(result['registered'], 1)
        with closing(sqlite3.connect(self.live_path)) as db:
            after_alerts = db.execute('SELECT COUNT(*) FROM live_alerts').fetchone()[0]
        self.assertEqual(before_alerts, after_alerts)  # Zero historical alerts enqueued!
        snap = sif.list_focus_stocks(self.live_path, now=_ist(2026, 12, 29, 17, 0))
        self.assertEqual(snap['counts']['focus'], 1)


if __name__ == '__main__':
    unittest.main()
