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
            self.assertIn('Skyways Air Services | CFO Open-Market Purchase', rendered)
            self.assertIn('📅 28 Dec · 6:29 PM IST', rendered)
            self.assertIn('Himanshu Chhabra', rendered)
            self.assertIn('Prior 90d activity', rendered)
            self.assertIn('₹5.59 lakh', rendered)
            self.assertNotIn('Sent ', rendered)
            self.assertNotIn('Potential impact', rendered)
            self.assertNotIn('Key risk', rendered)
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

    def test_nse_sast_structured_reg29_open_market_promoter_acquisition_delivers(self):
        ident = {'ticker': 'TRUALT', 'name': 'TruAlt Bioenergy Limited', 'company_key': 'INE0MWH01014', 'company_id': 'TRUALT', 'status': 'official_security_directory'}
        ev = {
            'id': 'trualt-sast', 'provider': 'nse_sast', 'title': 'TruAlt Bioenergy Limited',
            'description': 'Disclosure under Reg29(2) of SEBI (SAST) Regulations: Nirani Holdings Private Limited (Acquisition, Open Market) 1767520 shares (2.06%, post-holding 72.61%).',
            'url': 'https://nsearchives.nseindia.in/corporate/Dis10_12292026091229_55197.zip#sast=183892',
            'published_at': '2026-12-29T03:42:00+00:00', 'acquired_at': '2026-12-29T09:44:37+00:00',
            'security_identity': ident,
            'sast_meta': {
                'acqSaleType': 'Acquisition', 'acquisitionMode': 'Open Market',
                'acquirerName': 'Nirani Holdings Private Limited', 'noOfShareAcq': '1767520',
                'totAcqShare': '2.06', 'totAftShare': '72.61', 'promoterType': 'Y', 'regType': 'Reg29(2)',
            },
        }
        pack = {'source_id': 'src-trualt', 'pages': [{'page': 1, 'text': ev['description']}]}
        fact = fast_facts.extract_fast_fact(ev, pack, self.settings)
        self.assertIsNotNone(fact)
        self.assertEqual(fact['category'], 'SAST shareholding disclosure')
        self.assertEqual(fact['transaction_mode'], 'open_market')
        self.assertAlmostEqual(fact['pct_change'], 2.06)
        dec = importance.assess(ev, pack, fact, self.settings, financial_context={})
        self.assertEqual(dec['decision'], 'deliver')
        self.assertEqual(dec['event_type'], 'sast_shareholding')

    def test_sebi_pit_form_b_ocr_merged_shares_and_wrapped_value_delivers(self):
        ident = {'ticker': 'TIERAMET', 'name': 'Tieramet Limited', 'company_key': 'INE255801018', 'company_id': 'TIERAMET', 'status': 'official_security_directory'}
        ev = {
            'id': 'tieramet-bse', 'provider': 'bse', 'title': 'Tieramet Ltd (544968)',
            'description': 'Pursuant to regulation 7(2)(b) of SEBI PIT Regulations, disclosure in Form B from Shri Devendra Surana, promoter',
            'url': 'https://www.bseindia.com/xml-data/corpfiling/AttachLive/b7215aa3-8495-4433-b8ce-0b1e70b4ea33.pdf',
            'published_at': '2026-12-29T09:51:52+00:00', 'acquired_at': '2026-12-29T09:53:20+00:00',
            'security_identity': ident,
        }
        pack = {
            'source_id': 'src-tieramet',
            'pages': [
                {'page': 1, 'text': 'Subject: Disclosure under Regulation 7(2)(b) of SEBI (Prohibition of Insider Trading) Regulations, 2015\nPursuant to Regulation 7(2)(b) please find enclosed disclosure in Form B received by the Company on December 29, 2026 from Shri\nDevendra Surana, Promoter of the Company, in respect of purchase of30,000 equity shares of the Company on December 28, 2026.'},
                {'page': 2, 'text': 'FORM B\n[Regulation 7 (2) read with Regulation 6(2) - Continual Disclosure]\nName: Devendra Surana Promoter Equity 35,32,347 Equity 30,000 Rs. Purchase Equity 35,62,347\nshares 53,90,100/- shares\nMode of acquisition / disposal (on market / public / rights / preferential offer / off market / Inter-se transfer, ESOPs, etc.)\n28.12.2026 28.12.2026 29.12.2026 Market NSE'},
                {'page': 3, 'text': 'DEVENDRA SURANA\nMANAGING DIRECTOR'},
            ],
        }
        fact = fast_facts.extract_fast_fact(ev, pack, self.settings)
        self.assertIsNotNone(fact)
        self.assertEqual(fact['person_name'], 'Devendra Surana')
        self.assertEqual(fact['shares'], 30000)
        self.assertEqual(fact['transaction_value_inr'], 5390100.0)
        self.assertEqual(fact['transaction_mode'], 'open_market')
        dec = importance.assess(ev, pack, fact, self.settings, financial_context={})
        self.assertEqual(dec['decision'], 'deliver')
        self.assertEqual(dec['event_type'], 'insider_transaction')

    def test_sebi_pit_form_c_gift_with_on_market_column_header_is_not_open_market(self):
        ident = {'ticker': 'MINDSPACE', 'name': 'Mindspace Business Parks REIT', 'company_key': 'INE0CCU25019', 'company_id': 'MINDSPACE', 'status': 'official_security_directory'}
        ev = {
            'id': 'mindspace-nse', 'provider': 'nse', 'title': 'Mindspace Business Parks REIT',
            'description': 'Disclosure under Regulation 7(2) of SEBI (Prohibition of Insider Trading) Regulations, 2015',
            'url': 'https://nsearchives.nseindia.in/corporate/MINDSPACE.pdf',
            'published_at': '2026-12-29T09:43:52+00:00', 'acquired_at': '2026-12-29T09:44:20+00:00',
            'security_identity': ident,
        }
        pack = {
            'source_id': 'src-mindspace',
            'pages': [
                {'page': 1, 'text': 'Disclosure under Regulation 7(2) in connection with transaction in units by way of gift.'},
                {'page': 2, 'text': 'FORM C\nMode of acquisition disposal (on market / public / rights / preferential offer / off market / Inter-se transfer, ESOPs, etc.)\nUnits 2,75,69,674 NA Gift'},
            ],
        }
        fact = fast_facts.extract_fast_fact(ev, pack, self.settings)
        self.assertIsNotNone(fact)
        self.assertEqual(fact['transaction_mode'], 'gift_or_transmission')
        dec = importance.assess(ev, pack, fact, self.settings, financial_context={})
        self.assertEqual(dec['decision'], 'digest')

    def test_gst_tax_demand_order_is_not_classified_as_confirmed_business_order(self):
        ev = {
            'id': 'nilkamal-nse', 'provider': 'nse', 'title': 'Nilkamal Limited',
            'description': 'Action(s) taken or orders passed (sub-para 20)',
            'url': 'https://nsearchives.nseindia.in/corporate/NILKAMAL.pdf',
            'published_at': '2026-12-29T09:48:10+00:00', 'acquired_at': '2026-12-29T09:48:40+00:00',
        }
        pack = {
            'source_id': 'src-nilkamal',
            'pages': [{'page': 1, 'text': 'The Company has received an order in Form GST DRC - 07 under section 73(9) of the State Goods and Service Tax Act, 2017 and IGST Act, 2017 wherein a demand of Rs. 50 crore has been raised.'}],
        }
        fact = fast_facts.extract_fast_fact(ev, pack, self.settings)
        self.assertIsNone(fact)

    def test_reg30_annexure_page2_order_value_delivers_immediately(self):
        ident = {'ticker': 'INTERARCH', 'name': 'Interarch Building Solutions Limited', 'company_key': 'INE00M901018', 'company_id': 'INTERARCH', 'status': 'official_security_directory'}
        ev = {
            'id': 'interarch-bse', 'provider': 'bse', 'title': 'Interarch Building Solutions Ltd (544232)',
            'description': 'Intimation under Regulation 30 of SEBI(LODR) Regulations, 2015-regarding bagging of an order',
            'url': 'https://www.bseindia.com/xml-data/corpfiling/AttachLive/interarch.pdf',
            'published_at': '2026-12-29T10:15:29+00:00', 'acquired_at': '2026-12-29T10:16:00+00:00',
            'security_identity': ident,
        }
        pack = {
            'source_id': 'src-interarch',
            'pages': [
                {'page': 1, 'text': 'Sub: Disclosure under Regulation 30. We wish to inform you that the Company has secured an order from a customer. Details enclosed as Annexure A.'},
                {'page': 2, 'text': 'Annexure A\nBagging/Receiving of Orders/Contracts\n7 broad commercial consideration or size of the order(s)/contract(s);\nApproximately Rs.116 Cr.\n8 Whether the promoter/ promoter group have any interest? NO'},
            ],
        }
        fact = fast_facts.extract_fast_fact(ev, pack, self.settings)
        self.assertIsNotNone(fact)
        self.assertEqual(fact['order_value_cr'], 116.0)
        dec = importance.assess(ev, pack, fact, self.settings, financial_context={})
        self.assertEqual(dec['decision'], 'deliver')
        self.assertEqual(dec['event_type'], 'order_win')

    def test_ketomotors_mps_proposed_sale_is_not_misread_as_25pct_sast_acquisition(self):
        ident = {'ticker': 'KETOMOTORS', 'name': 'Keto Motors Ltd', 'company_key': 'INE392H01026', 'company_id': 'KETOMOTORS', 'status': 'official_security_directory'}
        ev = {
            'id': 'keto-bse', 'provider': 'bse', 'title': 'Keto Motors Ltd (537392)',
            'description': 'Intimation regarding proposed sale of equity shares by Promoter for achieving Minimum Public Shareholding',
            'url': 'https://www.bseindia.com/xml-data/corpfiling/AttachLive/6a31571e-3445-424f-9b09-fa24eb8b1e51.pdf',
            'published_at': '2026-12-29T10:26:07+00:00', 'acquired_at': '2026-12-29T10:28:00+00:00',
            'security_identity': ident,
        }
        pack = {
            'source_id': 'src-keto',
            'pages': [
                {'page': 1, 'text': 'Sub: Intimation regarding proposed sale of equity shares by Promoter for achieving Minimum Public Shareholding (MPS) under SEBI Circular dated February 03, 2023. Promoter Trinity Infraventures Limited intends to sell up to 3,70,000 shares. Purpose of sale: Achieving Minimum Public Shareholding of 25%. Existing shareholding: 4,72,47,800 shares (67.08%). Proposed mode: open market through BSE.'},
                {'page': 3, 'text': 'Accordingly, we confirm that we shall not purchase any equity shares on dates we sell up to 3,70,000 equity shares (representing approximately 0.53% of total paid-up equity share capital). Compliance with SEBI (Substantial Acquisition of Shares and Takeovers) Regulations, 2011.'},
            ],
        }
        fact = fast_facts.extract_fast_fact(ev, pack, self.settings)
        # Must NEVER falsely classify as a 25% SAST open-market acquisition!
        # Semantic frame explicitly records it as a proposed MPS promoter SALE (~0.53% equity).
        self.assertIsNotNone(fact)
        self.assertEqual(fact['category'], 'Proposed promoter sale (MPS compliance)')
        self.assertEqual(fact['transaction_action'], 'disposal')
        self.assertEqual(fact['action_stage'], 'proposed')
        self.assertEqual(fact['shares'], 370000)
        self.assertAlmostEqual(fact['pct_change'], 0.53, places=2)
        dec = importance.assess(ev, pack, fact, self.settings)
        self.assertEqual(dec['decision'], 'digest')

    def test_institutional_and_weather_presentation_omit_removed_clutter(self):
        target = {
            'company_key': 'INE669C01036', 'ticker': 'TECHM', 'company_name': 'Tech Mahindra Limited',
            'institution': 'Motilal Oswal', 'published_at': '2026-12-29T04:00:00+00:00',
            'previous_recommendation': 'Neutral', 'revised_recommendation': 'Buy',
            'previous_target': 1520.0, 'revised_target': 1750.0, 'currency': 'INR',
            'reference_price': 1480.0, 'reference_at': '2026-12-29T04:05:00+00:00',
            'implied_upside_pct': 18.24,
            'reasons': ['Margin recovery on telecom stabilization and BFSI deal ramp-up.'],
            'source_url': 'https://economictimes.indiatimes.com/markets/stock-recos/test',
        }
        inst_msg = telegram_formatter.render_institutional_alert(target)
        self.assertIn('<b>Tech Mahindra | Motilal Oswal Buy</b>', inst_msg)
        self.assertIn('📅 29 Dec · 9:30 AM IST', inst_msg)
        self.assertIn('₹1,520 → ₹1,750', inst_msg)
        self.assertIn('+18.2%', inst_msg)
        self.assertNotIn('Sent ', inst_msg)
        self.assertNotIn('Potential impact', inst_msg)

        weather_item = {
            'asset': 'natural_gas', 'family': 'weather', 'key': 'weather:test',
            'direction': 'potentially_positive', 'magnitude': 6.0,
            'forecast_period': {'start': '2027-01-03', 'end': '2027-01-07', 'window': 'Days 6–10', 'metric': 'hdd'},
            'seasonal_normal_dd': 131, 'storage_surplus_bcf': 227,
            'per_model_provenance': {
                'GFS': {'previous': 85.9, 'latest': 91.6, 'change': 5.7, 'change_pct': 6.7, 'anomaly_vs_normal': -39, 'model_initialized_at': '2026-12-28T12:00:00+00:00'},
                'ECMWF': {'previous': 102.5, 'latest': 109.0, 'change': 6.5, 'change_pct': 6.4, 'anomaly_vs_normal': -22, 'model_initialized_at': '2026-12-28T00:00:00+00:00'},
            },
            'model_agreement': {'mixed_initialization_times': True},
            'links': ['https://single-runs-api.open-meteo.com/v1/forecast?models=gfs_global'],
        }
        w_msg = telegram_formatter.render_commodity_alert(weather_item, mcx_quote={'symbol': 'NATURALGAS25JAN27FUT', 'last_price': 260.30, 'change_pct': -10.73, 'is_live': True})
        self.assertIn('NATURAL GAS · Colder US forecast', w_msg)
        self.assertIn('🇺🇸 <b>GFS</b>', w_msg)
        self.assertIn('🇪🇺 <b>ECMWF</b>', w_msg)
        self.assertNotIn('Sent ', w_msg)
        self.assertNotIn('confidence under verification', w_msg)


if __name__ == '__main__':
    unittest.main()
