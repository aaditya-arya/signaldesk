"""Acceptance tests for immediate factual equity discovery, deduplication, and SEBI PIT/SAST."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from server import (
    canonical_events,
    fast_facts,
    live_paper as live,
    news_importance as importance,
    public_research,
    research_store as store,
    screening,
    telegram_formatter,
)


class EquityDiscoveryRedesignTests(unittest.TestCase):
    def setUp(self):
        self.settings = {**live.DEFAULTS, 'enforce_age': False}

    def test_case1_spml_press_release_delivers_immediately_and_collapses_later_duplicates(self):
        with tempfile.TemporaryDirectory() as d:
            db = sqlite3.connect(Path(d) / 'live.sqlite3')
            db.row_factory = sqlite3.Row
            canonical_events.initialize(db)

            ident = {
                'company_key': 'INE937A01023', 'isin': 'INE937A01023', 'ticker': 'SPMLINFRA',
                'name': 'SPML Infra Limited', 'status': 'official_security_directory',
            }
            pr_text = (
                'Sub: SPML Infra Limited secures Rs. 532 Crore order from Power Grid Corporation of India Limited. '
                'Company has secured a major power infrastructure order worth Rs. 532 crore (including taxes) '
                'from Power Grid Corporation of India Limited (POWERGRID).'
            )
            e1 = {
                'id': 'spml-bse-0805', 'provider': 'bse', 'title': 'SPML Infra Ltd (500402)',
                'description': 'Press Release', 'url': 'https://www.bseindia.com/xml-data/corpfiling/AttachLive/e07224f1.pdf',
                'published_at': '2026-12-29T02:35:55+00:00', 'acquired_at': '2026-12-29T02:36:15+00:00',
                'source_sha256': 'sha-pr-identical', 'security_identity': ident,
            }
            pack1 = {'source_id': 'src-1', 'pages': [{'page': 1, 'text': pr_text}]}
            self.assertEqual(screening.relevance({**e1, 'issuer_resolved': True}), 'investigate')
            fact1 = fast_facts.extract_fast_fact(e1, pack1, self.settings)
            self.assertIsNotNone(fact1)
            self.assertEqual(fact1['order_value_cr'], 532.0)

            # Deliver immediately WITHOUT annual_revenue_cr cached!
            dec1 = importance.assess(e1, pack1, fact1, self.settings, financial_context={})
            self.assertEqual(dec1['decision'], 'deliver')
            self.assertEqual(dec1['event_type'], 'order_win')
            c1 = canonical_events.link_event(db, e1, fact1, dec1)
            self.assertFalse(c1['already_delivered'])
            self.assertEqual(c1['earliest_published_at'], '2026-12-29T02:35:55+00:00')
            canonical_events.mark_delivered(db, c1['canonical_id'], 'alert-1', '2026-12-29T02:36:18+00:00')

            # Later NSE press release (identical SHA) and 10:23 BSE Reg 30 filing (different SHA) MUST collapse
            e2 = {
                **e1, 'id': 'spml-nse-0810', 'provider': 'nse',
                'url': 'https://nsearchives.nseindia.in/corporate/SPMLINFRA_29122026081038_Press_Release.pdf',
                'published_at': '2026-12-29T02:40:54+00:00', 'acquired_at': '2026-12-29T02:41:15+00:00',
            }
            c2 = canonical_events.link_event(db, e2, fact1, dec1)
            self.assertEqual(c2['canonical_id'], c1['canonical_id'])
            self.assertTrue(c2['already_delivered'])
            self.assertEqual(c2['earliest_published_at'], '2026-12-29T02:35:55+00:00')

            e3 = {
                **e1, 'id': 'spml-bse-1023', 'provider': 'bse', 'source_sha256': 'sha-cover-different',
                'description': 'Bagging/Receiving of orders/contracts',
                'url': 'https://www.bseindia.com/xml-data/corpfiling/AttachLive/ee74af3f.pdf',
                'published_at': '2026-12-29T04:53:08+00:00', 'acquired_at': '2026-12-29T04:54:34+00:00',
            }
            c3 = canonical_events.link_event(db, e3, fact1, dec1)
            self.assertEqual(c3['canonical_id'], c1['canonical_id'])
            self.assertTrue(c3['already_delivered'])
            self.assertEqual(c3['earliest_published_at'], '2026-12-29T02:35:55+00:00')
            self.assertEqual(len(c3['sources']), 3)
            db.close()

    def test_case2_skyways_sebi_pit_form_c_and_repeated_buying(self):
        with tempfile.TemporaryDirectory() as d:
            db = sqlite3.connect(Path(d) / 'live.sqlite3')
            db.row_factory = sqlite3.Row
            canonical_events.initialize(db)
            db.execute(
                "INSERT INTO insider_transactions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                ('prior-nov', 'INE0PX301025', 'SKYWAYS', 'himanshuchhabra', 'Himanshu Chhabra',
                 'Whole-Time Director & CFO', 'acquisition', 'open_market', 6181, 714400.0,
                 '2026-11-27', '2026-11-28T12:00:00+00:00', 'prior-id', '{}'),
            )
            ident = {
                'company_key': 'INE0PX301025', 'isin': 'INE0PX301025', 'ticker': 'SKYWAYS',
                'name': 'Skyways Air Services Limited', 'status': 'official_security_directory',
            }
            ev = {
                'id': 'sky-bse', 'provider': 'bse', 'title': 'Skyways Air Services Ltd (544890)',
                'description': 'Disclosure under Regulation 7(2)(b) of SEBI (PIT) Regulations, 2015 received from Mr. Himanshu Chhabra',
                'url': 'https://www.bseindia.com/xml-data/corpfiling/AttachLive/6c054d8c-3f62-47c9-a052-2c2721f18467.pdf',
                'published_at': '2026-12-28T12:59:29+00:00', 'acquired_at': '2026-12-28T13:00:20+00:00',
                'source_sha256': 'sha-sky', 'security_identity': ident,
            }
            # Must NOT be filtered as administrative at intake!
            self.assertEqual(screening.relevance({**ev, 'issuer_resolved': True}), 'investigate')

            pack = {
                'source_id': 'src-sky',
                'pages': [
                    {'page': 1, 'text': 'To, BSE Limited. Subject: Disclosure under Regulation 7(2)(b) of SEBI PIT Regulations received from Mr. Himanshu Chhabra.'},
                    {'page': 2, 'text': 'I, Himanshu Chhabra, hereby submit the disclosure under Regulation 7(2)(a) in relation to acquisition of 5,000 equity shares of Skyways Air Services Limited by way on market which took place on 24th December, 2026. WHOLE TIME DIRECTOR AND CHIEF FINANCIAL OFFICER'},
                    {'page': 4, 'text': "uonismboe\n009'85's|\nNId\nNVd:"},
                ],
            }
            fact = fast_facts.extract_fast_fact(ev, pack, self.settings)
            self.assertIsNotNone(fact)
            self.assertEqual(fact['category'], 'SEBI PIT insider transaction disclosure')
            self.assertEqual(fact['person_name'], 'Himanshu Chhabra')
            self.assertEqual(fact['shares'], 5000)
            self.assertEqual(fact['transaction_value_inr'], 558600.0)
            self.assertEqual(fact['transaction_mode'], 'open_market')
            self.assertTrue(fact['statutory_disclosure'])
            self.assertFalse(fact['allegation_of_unlawful_insider_trading'])

            fact['insider_history'] = canonical_events.record_insider_transaction(db, ev, fact, ident)
            self.assertTrue(fact['insider_history']['repeated_insider_activity'])
            self.assertEqual(fact['insider_history']['same_person_90d_shares'], 11181)

            dec = importance.assess(ev, pack, fact, self.settings, financial_context={})
            self.assertEqual(dec['decision'], 'deliver')
            self.assertEqual(dec['event_type'], 'insider_transaction')
            rendered = telegram_formatter.render_equity_alert(ev, dec, fact)
            self.assertIn('Statutory SEBI PIT disclosure of a legal transaction', rendered)
            self.assertIn('Repeated activity', rendered)
            self.assertIn('₹5.59 lakh', rendered)
            db.close()

    def test_trading_window_closure_is_filtered_even_with_pit_and_results_words(self):
        ev = {
            'provider': 'bse', 'title': 'Tenneco Clean Air India Ltd (544612)',
            'description': 'Trading Window closure pursuant to SEBI (Prohibition of Insider Trading) Regulations, 2015 for financial results',
        }
        self.assertEqual(screening.relevance(ev), 'filtered_administrative')

    def test_truncated_nse_rss_recovers_complete_items(self):
        truncated = (
            b'<rss version="2.0"><channel>'
            b'<item><title>SPML Infra Limited</title>'
            b'<link>https://nsearchives.nseindia.in/corporate/SPML.pdf</link>'
            b'<description>Press Release</description>'
            b'<pubDate>29-Dec-2026 08:10:54</pubDate></item>'
            b'<item><title>Broken'
        )
        items = public_research.feed_items(truncated, 'https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml')
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['title'], 'SPML Infra Limited')


if __name__ == '__main__':
    unittest.main()
