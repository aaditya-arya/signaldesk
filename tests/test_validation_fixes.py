"""Targeted offline tests for the five SYSTEM_VALIDATION.md minimal fixes."""
import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from server import (
    commodity_news,
    commodity_sources,
    live_paper as live,
    monitoring,
    news_importance as importance,
    product,
    research_store as store,
    screening,
    smartapi,
)


class ValidationFixesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.live_path = self.root / 'live.sqlite3'
        self.research_path = self.root / 'research.sqlite3'
        self.service = live.LivePaper(path=self.live_path, research_path=self.research_path)

    def test_smartapi_allows_over_30mb_only_when_requested_and_validates_master(self):
        payload = ('[' + '{"s":"' + ('x' * 31_000_000) + '"}' + ']').encode('utf-8')

        class FakeResp:
            def __init__(self, data): self.buf = io.BytesIO(data)
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, n=-1): return self.buf.read(n)

        # Default read_json still enforces 30 MB cap.
        with patch('server.smartapi.urlopen', return_value=FakeResp(payload)):
            with self.assertRaises(RuntimeError):
                smartapi.read_json(smartapi.BASE)
        # Explicit max_bytes=80_000_000 allows master-sized downloads.
        with patch('server.smartapi.urlopen', return_value=FakeResp(payload)):
            parsed = smartapi.read_json(smartapi.MASTER, max_bytes=80_000_000)
            self.assertEqual(len(parsed), 1)

        cache_file = self.root / 'master.json'
        sample = [{'symbol': 'NATURALGAS28DEC26FUT', 'name': 'NATURALGAS', 'exch_seg': 'MCX', 'instrumenttype': 'FUTCOM', 'token': '578249', 'expiry': '28DEC2026'}]
        with patch('server.smartapi.read_json', return_value=sample) as fetcher:
            first = smartapi.load_master(cache_file)
            second = smartapi.load_master(cache_file)
            self.assertEqual(first, sample)
            self.assertEqual(second, sample)
            fetcher.assert_called_once()
        # Corrupt refresh falls back to last-known-good cache without overwriting it.
        with patch('server.smartapi.read_json', return_value=[{'bad': 'row'}]):
            fallback = smartapi.load_master(cache_file, max_age_hours=0)
            self.assertEqual(fallback, sample)

    def test_expire_stale_deep_jobs_keeps_fresh_and_monitored(self):
        now = datetime.now(timezone.utc)
        old_ts = (now - timedelta(hours=36)).isoformat()
        fresh_ts = (now - timedelta(hours=2)).isoformat()
        with store.connect(self.live_path) as db:
            db.execute('INSERT INTO live_news VALUES(?,?,?,?,?,?,?)', (
                'ev-old-unmon', 'nse', 'https://nsearchives.nseindia.in/old.pdf', 'Old', old_ts, old_ts, 'official_news_ready',
                store.encode({'id': 'ev-old-unmon', 'security_identity': {'company_key': 'INE000000001'}}),
            )) if False else None
            for eid, ts, key in (
                ('ev-old-unmon', old_ts, 'INE000000001'),
                ('ev-old-mon', old_ts, 'INE002A01018'),
                ('ev-fresh', fresh_ts, 'INE000000002'),
            ):
                db.execute('INSERT INTO live_news VALUES(?,?,?,?,?,?)', (
                    eid, 'nse', f'https://nsearchives.nseindia.in/{eid}.pdf', ts, ts, 'official_news_ready',
                )) if False else None
                cols = [r[1] for r in db.execute('PRAGMA table_info(live_news)').fetchall()]
                row_map = {
                    'id': eid, 'provider': 'nse', 'url': f'https://nsearchives.nseindia.in/{eid}.pdf',
                    'title': eid, 'published_at': ts, 'acquired_at': ts, 'status': 'official_news_ready',
                    'payload': store.encode({'id': eid, 'security_identity': {'company_key': key}}),
                }
                db.execute(
                    f"INSERT INTO live_news ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})",
                    [row_map[c] for c in cols],
                )
        monitoring.set_position(
            self.live_path,
            {'company_key': 'INE002A01018', 'ticker': 'RELIANCE', 'name': 'Reliance Industries Limited'},
            {'status': 'long', 'thesis': 'Active position'},
            origin='test',
        )
        live.queue(self.live_path, 'ev-old-unmon', 'deep')
        live.queue(self.live_path, 'ev-old-mon', 'deep')
        live.queue(self.live_path, 'ev-fresh', 'deep')

        expired = live.expire_stale_deep_jobs(self.live_path, max_age_hours=24)
        self.assertEqual(expired, 1)
        with store.connect(self.live_path, readonly=True) as db:
            states = dict(db.execute("SELECT event_id, state FROM live_jobs WHERE stage='deep'").fetchall())
        self.assertEqual(states['ev-old-unmon'], 'expired_stale')
        self.assertEqual(states['ev-old-mon'], 'pending')
        self.assertEqual(states['ev-fresh'], 'pending')

    def test_monitoring_earlier_intimation_resolves_award_but_keeps_negations(self):
        pack_award = {
            'pages': [{
                'page': 1,
                'text': 'Further to our earlier intimation dated 10 Dec 2026, KEC International has received the Letter of Award for Tender No. PGCIL-765KV-PKG4 worth Rs. 1,200 crore.',
            }]
        }
        found = monitoring.disclosure(pack_award)
        self.assertIsNotNone(found)
        self.assertEqual(found[0], 'contract')
        self.assertEqual(found[1], 'awarded')
        self.assertEqual(found[2], 'PGCIL-765KV-PKG4')

        pack_neg = {'pages': [{'page': 1, 'text': 'The company has not received the Letter of Award for Tender No. PGCIL-765KV-PKG4.'}]}
        self.assertIsNone(monitoring.disclosure(pack_neg))

        pack_prev = {'pages': [{'page': 1, 'text': 'The company was earlier awarded the Letter of Award last year.'}]}
        self.assertIsNone(monitoring.disclosure(pack_prev))

    def test_position_risk_protects_moderate_and_undetermined_adverse_alerts(self):
        now = datetime.now(timezone.utc).isoformat()
        with store.connect(self.live_path) as db:
            cols = [r[1] for r in db.execute('PRAGMA table_info(live_news)').fetchall()]
            for eid in ('ev-mod', 'ev-low'):
                row_map = {
                    'id': eid, 'provider': 'nse', 'url': f'https://nsearchives.nseindia.in/{eid}.pdf',
                    'title': 'Reliance', 'published_at': now, 'acquired_at': now, 'status': 'official_news_ready',
                    'payload': store.encode({'id': eid, 'security_identity': {'company_key': 'INE002A01018'}}),
                }
                db.execute(
                    f"INSERT INTO live_news ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})",
                    [row_map[c] for c in cols],
                )
        monitoring.set_position(
            self.live_path,
            {'company_key': 'INE002A01018', 'ticker': 'RELIANCE', 'name': 'Reliance Industries Limited'},
            {'status': 'long', 'thesis': 'Core holding'},
            origin='test',
        )
        live.controls(self.live_path, {'daily_alert_limit': 5, 'level2': True, 'telegram': True})
        # Fill 4 non-risk sent alerts earlier today so only the 1 reserved position_risk slot remains.
        earlier = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        with store.connect(self.live_path) as db:
            for i in range(4):
                aid = f'sent-{i}'
                db.execute('INSERT INTO live_alerts VALUES(?,?,?,?,?,?,?,?)', (aid, f'e{i}', 2, 'sent', 0, 1, earlier, '{}'))
                db.execute('INSERT INTO live_delivery_log(alert_id,at,status,payload) VALUES(?,?,?,?)', (aid, earlier, 'sent', '{}'))
        imp_mod = {'version': importance.VERSION, 'decision': 'deliver', 'preference': 'highly_selective',
                   'financial_materiality': 'moderate', 'direction': 'potentially_negative',
                   'event_type': 'operational_restriction', 'issuer': {'company_key': 'INE002A01018'}}
        live.enqueue_alert(self.live_path, 'ev-mod', 2, '<b>Adverse update</b>', importance_decision=imp_mod)
        with patch('server.operating_focus.equities_enabled', return_value=True), \
             patch('server.live_paper.telegram_send', return_value={'status': 'sent', 'message_id': 999}) as send:
            self.service.deliver()
            send.assert_called_once()

    def test_enqueue_alert_dedupes_same_event_preserves_distinct_and_transitions(self):
        l0_id = live.enqueue_alert(self.live_path, 'conn-test', 0, 'SignalDesk ? Telegram connection test')
        with store.connect(self.live_path, readonly=True) as db:
            l0_text = json.loads(db.execute('SELECT payload FROM live_alerts WHERE id=?', (l0_id,)).fetchone()[0])['text']
        self.assertIn('SignalDesk — Telegram connection test', l0_text)

        # 1. Same economic event (MPS PDF + companion XBRL) -> deduplicated to 1 alert.
        imp1 = {'issuer': {'company_key': 'INE943D01017'}, 'event_type': 'group_acquisition_update', 'decision': 'deliver',
                'what_happened': 'Incorporation of a wholly owned subsidiary, MPS APAC PTE. Ltd., in Singapore.'}
        imp2 = {'issuer': {'company_key': 'INE943D01017'}, 'event_type': 'acquisition_disclosure', 'decision': 'deliver',
                'what_happened': 'Incorporation of a wholly owned subsidiary in Singapore.'}
        a1 = live.enqueue_alert(self.live_path, 'mps-pdf', 2, '<b>MPS Limited</b> Incorporation of wholly owned subsidiary Singapore', dedupe_key='sha-pdf', importance_decision=imp1)
        a2 = live.enqueue_alert(self.live_path, 'mps-xbrl', 2, '<b>MPS Limited</b> Incorporation of wholly owned subsidiary Singapore XBRL', dedupe_key='sha-xbrl', importance_decision=imp2)
        self.assertEqual(a1, a2)

        # 2. Genuinely different contracts for the same company within 6h -> BOTH preserved!
        c1 = {'issuer': {'company_key': 'INE389H01022'}, 'event_type': 'order_win', 'decision': 'deliver',
              'what_happened': 'KEC won Rs. 400 crore transmission order for Tender No. PGCIL-101.'}
        c2 = {'issuer': {'company_key': 'INE389H01022'}, 'event_type': 'order_win', 'decision': 'deliver',
              'what_happened': 'KEC won Rs. 650 crore railway electrification order for Tender No. NTPC-202.'}
        k1 = live.enqueue_alert(self.live_path, 'kec-c1', 2, '<b>KEC</b> Rs. 400 crore Tender No. PGCIL-101', dedupe_key='sha-c1', importance_decision=c1)
        k2 = live.enqueue_alert(self.live_path, 'kec-c2', 2, '<b>KEC</b> Rs. 650 crore Tender No. NTPC-202', dedupe_key='sha-c2', importance_decision=c2)
        self.assertNotEqual(k1, k2)

        # 3. Catalyst-stage transition (L1 lowest_bidder -> awarded) on same project -> BOTH preserved!
        s1 = {'issuer': {'company_key': 'INE389H01022'}, 'event_type': 'contract_development', 'decision': 'deliver',
              'what_happened': 'KEC declared L1 lowest bidder for Tender No. PGCIL-765KV-PKG4 worth Rs. 1,200 crore.'}
        s2 = {'issuer': {'company_key': 'INE389H01022'}, 'event_type': 'order_win', 'decision': 'deliver',
              'what_happened': 'KEC received Letter of Award for Tender No. PGCIL-765KV-PKG4 worth Rs. 1,200 crore.'}
        t1 = live.enqueue_alert(self.live_path, 'kec-l1', 2, '<b>KEC</b> L1 lowest bidder Tender No. PGCIL-765KV-PKG4', dedupe_key='sha-l1', importance_decision=s1)
        t2 = live.enqueue_alert(self.live_path, 'kec-loa', 2, '<b>KEC</b> Letter of Award Tender No. PGCIL-765KV-PKG4', dedupe_key='sha-loa', importance_decision=s2)
        self.assertNotEqual(t1, t2)

        with store.connect(self.live_path, readonly=True) as db:
            cnt = db.execute('SELECT COUNT(*) FROM live_alerts WHERE level=2').fetchone()[0]
        self.assertEqual(cnt, 5)

    def test_esop_trademark_and_ncd_redemption_suppressed(self):
        self.assertEqual(
            screening.relevance({'title': 'ICICI Prudential Life Insurance Company Limited', 'description': 'Allotment of 4,348 equity shares under ESOP scheme'}),
            'filtered_administrative',
        )
        self.assertEqual(
            screening.relevance({'title': 'Swara Baby Products Limited', 'description': 'Intimation regarding Grant of Trademark registration'}),
            'filtered_administrative',
        )
        now = datetime.now(timezone.utc).isoformat()
        ev_tm = {'provider': 'nse', 'title': 'Swara Baby Products Limited', 'description': 'Grant of Trademark', 'published_at': now, 'url': 'https://nsearchives.nseindia.in/tm.pdf'}
        pack_tm = {'source_id': 's1', 'pages': [{'page': 1, 'text': 'Intimation of grant of trademark registration under Class 5.'}]}
        self.assertEqual(importance.assess(ev_tm, pack_tm, None, live.DEFAULTS)['decision'], 'suppress')

        ev_ncd = {'provider': 'bse', 'title': 'Asit C. Mehta Financial Services Limited', 'description': 'Intimation of redemption of 10.5% Non-Convertible Debentures on maturity', 'published_at': now, 'url': 'https://www.bseindia.com/ncd.pdf'}
        pack_ncd = {'source_id': 's2', 'pages': [{'page': 1, 'text': 'The company has completed timely redemption of its maturing 10.5% NCD series and closure of the debenture series.'}]}
        dec_ncd = importance.assess(ev_ncd, pack_ncd, None, live.DEFAULTS)
        self.assertEqual(dec_ncd['decision'], 'suppress')
        self.assertNotEqual(dec_ncd['event_type'], 'business_closure_restructuring')

    def test_freeport_incident_outage_and_eia_crude_wow_deltas(self):
        res = commodity_news.interpret(
            'freeport',
            {'title': 'UPDATE ON JUNE 8 INCIDENT'},
            'Freeport LNG Development announced that following the June 8 fire incident, the liquefaction facility remains shut down and is not operating.',
        )
        self.assertIsNotNone(res)
        self.assertEqual(res['family'], 'lng_operations')
        self.assertEqual(res['direction'], 'potentially_negative')
        self.assertEqual(res['international_lng_direction'], 'potentially_positive')
        self.assertEqual(res['operating_state'], 'disrupted')

        table_csv = (
            'Date,Release_Date,Frequency,Sourcekey,Description,Units,Value,Suppression_Flag\n'
            '2026-12-04,2026-12-09,Weekly,WCESTUS1,Commercial Crude,thousand barrels,425000,\n'
            '2026-12-04,2026-12-09,Weekly,WCRFPUS2,Field Production,thousand barrels per day,14215,\n'
            '2026-11-27,2026-12-09,Weekly,WCRFPUS2,Field Production,thousand barrels per day,14100,\n'
            '2026-12-04,2026-12-09,Weekly,WCRIMUS2,Crude Imports,thousand barrels per day,6444,\n'
        ).encode('utf-8')
        hist_csv = (
            'Date,Release_Date,Region,Sourcekey,Value,Suppression_Flag\n'
            '2026-12-04,2026-12-09,U.S.,WCESTUS1,425000,\n'
            '2026-11-27,2026-12-09,U.S.,WCESTUS1,422640,\n'
        ).encode('utf-8')
        prev_ctx = {'week_ending': '2026-11-27', 'details': {'WCRIMUS2': {'value': 6200.0}}}
        sched_html = b'<table><tr><td>July 3, 2026</td><td>July 9, 2026</td><td>Thursday</td><td>11:00 a.m.</td><td>Holiday</td></tr></table>'
        oil = commodity_sources.parse_oil(table_csv, hist_csv, sched_html, previous_context=prev_ctx)
        self.assertEqual(oil['balance']['production']['previous'], 14100.0)
        self.assertEqual(oil['balance']['production']['change'], 115.0)
        self.assertEqual(oil['balance']['imports']['previous'], 6200.0)
        self.assertEqual(oil['balance']['imports']['change'], 244.0)

    def test_compact_live_status_and_pipeline_summary(self):
        compact = self.service.status(compact=True)
        self.assertEqual(compact['news'], [])
        self.assertEqual(compact['jobs'], [])
        self.assertEqual(compact['alerts'], [])
        self.assertIn('controls', compact)
        self.assertIn('counts', compact)
        self.assertNotIn('commodity_context', compact)
        pipe = product.pipeline(live_path=self.live_path)
        self.assertEqual(pipe['collected'], 0)
        self.assertIn('stages', pipe)

    def test_junk_cleaner_moves_clutter_and_stale_temp_preserves_live_dbs(self):
        import os
        from tools.junk_cleaner import sweep_junk
        rt = self.root / 'runtime'
        (rt / 'ui-review').mkdir(parents=True)
        (rt / 'ui-review' / 'shot.png').write_bytes(b'png')
        (rt / 'groq-test-2026-12-15.json').write_text('{}', encoding='utf-8')
        (rt / 'live-paper.sqlite3').write_bytes(b'sqlite')
        (rt / 'angel-instrument-master.json').write_text('[]', encoding='utf-8')
        (rt / 'live-research').mkdir(parents=True)
        old_lr = rt / 'live-research' / 'old.json'
        fresh_lr = rt / 'live-research' / 'fresh.json'
        old_lr.write_text('{}', encoding='utf-8')
        fresh_lr.write_text('{}', encoding='utf-8')
        old_ts = (datetime.now(timezone.utc) - timedelta(hours=48)).timestamp()
        os.utime(old_lr, (old_ts, old_ts))
        gdir = rt / 'inference' / 'gemini'
        gdir.mkdir(parents=True)
        old_call = gdir / 'abc123.json'
        old_call.write_text('{}', encoding='utf-8')
        os.utime(old_call, (old_ts, old_ts))
        (gdir / 'quota-state.json').write_text('{}', encoding='utf-8')
        os.utime(gdir / 'quota-state.json', (old_ts, old_ts))

        summary = sweep_junk(root=self.root, stale_hours=24)
        self.assertEqual(summary['moved_items'], 4)
        self.assertFalse((rt / 'ui-review').exists())
        self.assertFalse((rt / 'groq-test-2026-12-15.json').exists())
        self.assertFalse(old_lr.exists())
        self.assertFalse(old_call.exists())
        # Live DBs, master cache, fresh files, and quota-state stay untouched!
        self.assertTrue((rt / 'live-paper.sqlite3').exists())
        self.assertTrue((rt / 'angel-instrument-master.json').exists())
        self.assertTrue(fresh_lr.exists())
        self.assertTrue((gdir / 'quota-state.json').exists())
        self.assertTrue((self.root / 'junk' / 'manifest.jsonl').exists())

    def test_capped_focus_alerts_never_starve_newer_equity_news_alerts(self):
        now = datetime.now(timezone.utc)
        live.controls(self.live_path, {'daily_alert_limit': 20, 'equity_daily_alert_limit': 15, 'focus_watch_daily_limit': 2, 'level1': True, 'telegram': True})
        earlier = (now - timedelta(minutes=10)).isoformat()
        with store.connect(self.live_path) as db:
            # Fill focus daily cap (2/2 sent)
            for i in range(2):
                aid = f'f-sent-{i}'
                pay = store.encode({'focus_notice': {'company_key': f'INE00000000{i}', 'as_of': earlier}, 'importance': {'version': importance.VERSION, 'decision': 'deliver', 'preference': 'highly_selective', 'event_type': 'focus_stock_move'}})
                db.execute('INSERT INTO live_alerts VALUES(?,?,?,?,?,?,?,?)', (aid, f'fe-{i}', 1, 'sent', 0, 1, earlier, pay))
                db.execute('INSERT INTO live_delivery_log(alert_id,at,status,payload) VALUES(?,?,?,?)', (aid, earlier, 'sent', '{}'))
            # Enqueue 35 older pending focus alerts (would completely fill old LIMIT 30!)
            for i in range(35):
                ts = (now - timedelta(minutes=9, seconds=50 - i)).isoformat()
                pay = store.encode({'focus_notice': {'company_key': f'INE100000{i:03d}', 'as_of': ts}, 'importance': {'version': importance.VERSION, 'decision': 'deliver', 'preference': 'highly_selective', 'event_type': 'focus_stock_move'}, 'text': f'Focus move {i}'})
                db.execute('INSERT INTO live_alerts VALUES(?,?,?,?,?,?,?,?)', (f'f-pend-{i}', f'fp-{i}', 1, 'pending', 0, 0, ts, pay))
            # Enqueue 1 NEWER real equity news alert after all 35 focus alerts
            cols = [r[1] for r in db.execute('PRAGMA table_info(live_news)').fetchall()]
            row_map = {'id': 'ev-eq-real', 'provider': 'nse', 'url': 'https://nsearchives.nseindia.in/real.pdf', 'title': 'Ceigall India', 'published_at': now.isoformat(), 'acquired_at': now.isoformat(), 'status': 'official_news_ready', 'payload': store.encode({'id': 'ev-eq-real', 'security_identity': {'company_key': 'INE000CEIGAL', 'ticker': 'CEIGALL'}})}
            db.execute(f"INSERT INTO live_news ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})", [row_map[c] for c in cols])
        imp_eq = {'version': importance.VERSION, 'decision': 'deliver', 'preference': 'highly_selective', 'event_type': 'order_win', 'financial_materiality': 'moderate', 'direction': 'potentially_positive'}
        live.enqueue_alert(self.live_path, 'ev-eq-real', 1, '<b>Ceigall | Order Win</b>', importance_decision=imp_eq)
        with patch('server.operating_focus.equities_enabled', return_value=True), \
             patch('server.volume_shockers.enabled', return_value=False), \
             patch('server.live_paper.telegram_send', return_value={'status': 'sent', 'message_id': 777}) as send:
            self.service.deliver()
            send.assert_called_once()
            self.assertIn('Ceigall | Order Win', send.call_args[0][0])


if __name__ == '__main__':
    unittest.main()
