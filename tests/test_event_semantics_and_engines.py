"""Unit tests for SignalDesk Phase 2-8 intelligence restoration & tiered storage."""
from __future__ import annotations

import json
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from server import (
    business_intelligence as bi,
    company_knowledge,
    engine2_shadow,
    event_semantics as sem,
    fast_facts,
    intelligence_memory as memory,
    memory_retrieval,
    memory_sync,
    news_importance as importance,
    research_store as store,
    screening,
    telegram_formatter as tf,
)
from tools import storage_housekeeping as house

NOW = datetime(2026, 12, 29, 12, 30, tzinfo=timezone.utc)
SETTINGS = {'alert_preference': 'highly_selective', 'max_alert_age_hours': 24, 'enforce_age': False}


def _pack(source_id: str, pages: list[str], url: str = 'https://nsearchives.nseindia.in/test.pdf') -> dict:
    return {
        'source_id': source_id,
        'source_sha256': store.fingerprint(source_id),
        'source_url': url,
        'public_at': NOW.isoformat(),
        'pages': [{'page': i + 1, 'text': t} for i, t in enumerate(pages)],
    }


def _event(eid: str, title: str, ticker: str, url: str, provider: str = 'nse', desc: str = '') -> dict:
    return {
        'id': eid,
        'provider': provider,
        'title': title,
        'description': desc,
        'url': url,
        'published_at': NOW.isoformat(),
        'earliest_published_at': NOW.isoformat(),
        'acquired_at': NOW.isoformat(),
        'security_identity': {
            'name': title,
            'ticker': ticker,
            'company_key': f'INE{ticker[:6]:0<6}012',
            'isin': f'INE{ticker[:6]:0<6}012',
            'exchange': 'NSE' if provider == 'nse' else 'BSE',
            'status': 'official_security_directory',
        },
    }


class Phase2CriticalMisinterpretationsTests(unittest.TestCase):
    def test_a_ketomotors_proposed_mps_sale_not_25pct_acquisition(self):
        p1 = (
            "Sub: Intimation regarding proposed sale of equity shares by Promoter for achieving "
            "Minimum Public Shareholding (MPS) under SEBI Circular dated February 03, 2023\n"
            "Name of the Promoter proposing to sell: Trinity Infraventures Limited\n"
            "Purpose of sale: Achieving Minimum Public Shareholding of 25%\n"
            "Total paid-up equity share capital of the Company: 7,04,34,472 shares\n"
        )
        p2 = "Compliance with SEBI (Substantial Acquisition of Shares and Takeovers) Regulations, 2011."
        p3 = (
            "Sub: Undertaking in relation to the proposed sale of up to 3,70,000 Equity Shares of Rs. 10/- each "
            "of Keto Motors Limited in the open market for achieving Minimum Public Shareholding. "
            "We confirm that we shall not purchase any equity shares on the dates on which we sell up to 3,70,000 equity shares."
        )
        ev = _event('keto-1', 'Keto Motors Ltd (537392)', 'KETOMOTORS',
                    'https://www.bseindia.com/xml-data/corpfiling/AttachLive/6a31571e-3445-424f-9b09-fa24eb8b1e51.pdf', 'bse')
        pk = _pack('src-keto', [p1, p2, p3], ev['url'])
        fact = fast_facts.extract_fast_fact(ev, pk, SETTINGS)
        self.assertIsNotNone(fact)
        self.assertEqual(fact['category'], 'Proposed promoter sale (MPS compliance)')
        self.assertEqual(fact['transaction_action'], 'disposal')
        self.assertEqual(fact['action_stage'], 'proposed')
        self.assertEqual(fact['shares'], 370000)
        self.assertAlmostEqual(fact['pct_change'], 0.53, places=2)
        dec = importance.assess(ev, pk, fact, SETTINGS)
        self.assertEqual(dec['event_type'], 'proposed_promoter_sale_mps')
        self.assertEqual(dec['decision'], 'digest')  # NOT a bullish 25% acquisition alert!
        html_k = tf.render_equity_alert(ev, dec, fact)
        self.assertIn('Proposed Promoter MPS Sale', html_k)
        self.assertIn('370,000', html_k)
        self.assertIn('0.53%', html_k)
        self.assertIn('Trinity Infraventures Limited', html_k)
        self.assertNotIn('acquired', html_k.lower())

    def test_b_vertis_tot_concession_is_capital_outflow_not_order_win(self):
        p1 = (
            "Subject: Receipt of Letter of Award from National Highway Authority of India for a road project in the State of Bihar\n"
            "Vertis Infrastructure Trust has emerged as the Selected Bidder and has received a Letter of Award (LOA) from "
            "National Highways Authority of India (NHAI) for operating a road project on Toll Operate Transfer (TOT) basis.\n"
            "TOT Bundle 20. Project Length 145.646 Km.\n"
            "Concession Fee & Period: The Trust (through a special purpose vehicle) shall be required to pay an upfront "
            "concession fee of INR 2,122 crore to NHAI. Concession Period shall be for a period of 20 years commencing from the appointed date."
        )
        ev = _event('vertis-1', 'Vertis Infrastructure Trust', 'VERTIS',
                    'https://nsearchives.nseindia.in/corporate/HIGHWAYS_29122026161727_Intimation-TOT20.pdf', 'nse')
        pk = _pack('src-vertis', [p1], ev['url'])
        fact = fast_facts.extract_fast_fact(ev, pk, SETTINGS)
        self.assertIsNotNone(fact)
        self.assertEqual(fact['category'], 'Concession or asset award (capital outflow)')
        self.assertEqual(fact['cashflow_direction'], 'outflow')
        self.assertEqual(fact['outflow_value_cr'], 2122.0)
        self.assertIsNone(fact['order_value_cr'])
        dec = importance.assess(ev, pk, fact, SETTINGS)
        self.assertEqual(dec['event_type'], 'concession_acquisition')
        self.assertEqual(dec['direction'], 'mixed')
        self.assertEqual(dec['decision'], 'deliver')
        html_out = tf.render_equity_alert(ev, dec, fact)
        self.assertIn('TOT Concession', html_out)
        self.assertIn('capital outflow', html_out.lower())
        self.assertIn('20 years', html_out)
        self.assertNotIn('Order Win', html_out)

    def test_c_banarbeads_nclt_property_claim_not_insolvency(self):
        p1 = (
            "Sub: Intimation under Regulation 30.\n"
            "Ref.: Filing of new Company Application (CA No. 47/2026 in CP No. 14/1999 by Ex-director Raj Kumar Gupta, "
            "no notice/order received from NCLT or Applicant as on date).\n"
            "Hon'ble National Company Law Tribunal at Allahabad Bench."
        )
        p2 = (
            "Annexure I: Ex-director Raj Kumar Gupta has filed CA No. 47/2026 in disposed Company Petition No. 14/1999 "
            "to get further property from company. Present value in books Rs. 2210381. "
            "The Hon'ble NCLT has passed its order on 06.08.2026. Still Company has not receipt order/copy of CA 47/2026."
        )
        p3 = "NATIONAL COMPANY LAW TRIBUNAL ALLAHABAD BENCH UNDER SECTION 397/398 OF COMPANIES ACT, 1956"
        ev = _event('banar-1', 'Banaras Beads Limited', 'BANARBEADS',
                    'https://nsearchives.nseindia.in/corporate/BANARBEADS_29122026133152_NCLT.pdf', 'nse')
        pk = _pack('src-banar', [p1, p2, p3], ev['url'])
        fact = fast_facts.extract_fast_fact(ev, pk, SETTINGS)
        self.assertIsNotNone(fact)
        self.assertEqual(fact['category'], 'Tribunal litigation disclosure')
        self.assertNotIn('confirmed order', fact['summary'].lower())
        dec = importance.assess(ev, pk, fact, SETTINGS)
        self.assertEqual(dec['event_type'], 'tribunal_litigation_update')
        self.assertNotEqual(dec['event_type'], 'insolvency_or_debt_event')
        self.assertEqual(dec['decision'], 'digest')  # Minor claim (22.1L) & unserved notice -> NOT red alert!
        html_b = tf.render_equity_alert(ev, dec, fact)
        self.assertIn('NCLT Proceeding Disclosed', html_b)
        self.assertIn('non-IBC', html_b)
        self.assertNotIn('confirmed order', html_b.lower())

    def test_d_ashoka_jv_and_prior_l1_and_no_duplicate_customer(self):
        p1 = (
            "Subject: Receipt of Two Projects from Rajasthan Metro Rail Corporation Limited\n"
            "Pursuant to Regulation 30, and in continuation to the announcement made to the Exchanges on November 20, 2026, "
            "regarding Ashoka Buildcon Limited emerged as the Lowest Bidder (L1) for the following Projects.\n"
            "Further to apprise that ABL – SAM India JV has received Letter of Acceptance (LoA) for the following two Projects. "
            "The accepted EPC Price for the Projects is Rs.2,758.31 Crore, incl. GST."
        )
        p2 = (
            "Annexure I\n"
            "1. Name of the entity awarding the order(s)/contract(s): Rajasthan Metro Rail Corporation Ltd. Rajasthan Metro Rail Corporation Ltd.\n"
            "2. Time period by which the order(s)/contract(s) is to be executed: 36 months\n"
        )
        ev = _event('ashoka-1', 'Ashoka Buildcon Limited', 'ASHOKA',
                    'https://nsearchives.nseindia.in/corporate/ASHOKA_29122026164606.pdf', 'nse')
        pk = _pack('src-ashoka', [p1, p2], ev['url'])
        fact = fast_facts.extract_fast_fact(ev, pk, SETTINGS)
        self.assertIsNotNone(fact)
        self.assertEqual(fact['category'], 'Confirmed order disclosure')
        self.assertEqual(fact['order_value_cr'], 2758.31)
        # No duplicate customer string!
        self.assertEqual(fact['counterparty'].lower().count('rajasthan metro'), 1)
        # JV detected & L1 progression detected!
        self.assertTrue(fact['entity_attribution']['jv_or_consortium'])
        self.assertIsNone(fact['entity_attribution']['attributable_share_pct'])
        self.assertEqual(fact['novelty_stage']['prior_disclosure_date'], '2026-11-20')

        fc = {'annual_revenue_cr': 7520.0, 'revenue_evidence': {'source_id': 'rev-1', 'evidence': 'Revenue 7520 Cr'}}
        dec = importance.assess(ev, pk, fact, SETTINGS, financial_context=fc)
        self.assertTrue(dec['jv_share_undisclosed'])
        self.assertIsNone(dec['order_revenue_ratio_pct'])  # NEVER divide 100% gross JV by standalone revenue!
        html_out = tf.render_equity_alert(ev, dec, fact)
        self.assertIn('Gross JV contract', html_out)
        self.assertIn('company share undisclosed', html_out)
        self.assertIn('20 Nov 2026', html_out)
        self.assertNotIn('36.7%', html_out)

    def test_e_utlsolar_xbrl_and_press_release_capacity_expansion(self):
        xbrl_txt = (
            "NameOfTheCompany [contextRef=MainI]: Fujiyama Power Systems Limited\n"
            "NameOfUnitOrDivisionOfTheCompany [contextRef=MainI]: Ratlam Plant, Madhya Pradesh (Lithium-ion Battery Manufacturing Unit)\n"
            "DetailsOfCommencement [contextRef=MainI]: The Company has set up Lithium-ion Battery manufacturing lines with a proposed annual capacity of 3 GWh at Ratlam Plant, Madhya Pradesh, out of which manufacturing lines with an annual capacity of 2 GWh are currently being commissioned.\n"
            "InitialDateOfIntimationForCommencement [contextRef=MainI]: 2026-05-14\n"
        )
        ev_xml = _event('utl-xml', 'Fujiyama Power Systems Limited', 'UTLSOLAR',
                        'https://nsearchives.nseindia.in/corporate/xbrl/REG30_PARA_B_25131.xml', 'nse')
        pk_xml = _pack('src-utl-xml', [xbrl_txt], ev_xml['url'])
        fact_xml = fast_facts.extract_fast_fact(ev_xml, pk_xml, SETTINGS)
        self.assertIsNotNone(fact_xml)
        self.assertNotIn('contextRef', fact_xml['summary'])
        self.assertNotIn('InitialDateOfIntimation', fact_xml['summary'])

        pr_p2 = (
            "Press Release\nFujiyama Commences Commissioning of 2 GWh Lithium-Ion Battery Manufacturing Capacity at Ratlam\n"
            "As part of its manufacturing expansion plans, the Company is setting up lithium-ion battery manufacturing lines "
            "with a total proposed annual capacity of 3 GWh at Ratlam. Of this, lines with an annual capacity of 2 GWh have now been commissioned. "
            "With this, Fujiyama's total lithium-ion battery manufacturing capacity has increased to approximately 2.5 GWh, "
            "comprising 2 GWh at Ratlam and the existing 0.5 GWh at Greater Noida. Upon commissioning of the balance 1 GWh at Ratlam, "
            "the total capacity is expected to reach approximately 3.5 GWh."
        )
        ev_pr = _event('utl-pr', 'Fujiyama Power Systems Limited', 'UTLSOLAR',
                       'https://nsearchives.nseindia.in/corporate/UTLSOLAR2024_29122026160143_BSE_NSE_Press_Release_Ratlam_Signed.pdf', 'nse')
        pk_pr = _pack('src-utl-pr', ['Subject: Press Release for Commissioning of 2 GWh Lithium-ion Battery Manufacturing Division at Ratlam Plant', pr_p2], ev_pr['url'])
        fact_pr = fast_facts.extract_fast_fact(ev_pr, pk_pr, SETTINGS)
        self.assertIsNotNone(fact_pr)
        cap = fact_pr['capacity_change']
        self.assertEqual(cap['before'], 0.5)
        self.assertEqual(cap['after'], 2.5)
        self.assertEqual(cap['added'], 2.0)
        self.assertEqual(cap['planned_total'], 3.5)
        self.assertEqual(cap['unit'], 'GWh')
        self.assertEqual(cap['product'], 'Lithium-ion battery')
        dec_pr = importance.assess(ev_pr, pk_pr, fact_pr, SETTINGS)
        self.assertEqual(dec_pr['event_type'], 'capacity_expansion')
        html_out = tf.render_equity_alert(ev_pr, dec_pr, fact_pr)
        self.assertIn('0.5 GWh → 2.5 GWh', html_out)
        self.assertIn('3.5 GWh', html_out)
        self.assertIn('Lithium-ion battery', html_out)
        self.assertNotIn('Product: <b>Power</b>', html_out)
        self.assertNotIn('contextRef', html_out)

    def test_f_pledge_ramco_creation_and_gayatri_release(self):
        ramco_p1 = (
            "Sub: Disclosure under Regulation 31(1) and 31(2) of SEBI (Substantial Acquisition of Shares and Takeovers) Regulations, 2011.\n"
            "We wish to inform you that, M/s. Rajapalayam Mills Limited has Created Pledge on 20,000 equity shares of M/s. The Ramco Cements Limited "
            "in favour of M/s. TATA Capital Limited on 28-12-2026, in addition to the existing Pledge of 18,77,800 equity Shares."
        )
        ramco_p2 = (
            "Disclosure by the Promoter(s) to the stock exchanges and to the Target Company for encumbrance of shares / invocation of encumbrance / release of encumbrance\n"
            "Type of event (creation / release / invocation)\n"
            "M/s. Rajapalayam Mills Limited 3,21,69,264 13.61 1,94,33,625 8.22 Creation 28-12-2026 Pledge Security for 20,000 0.01 Tata Capital Limited 1,94,53,625 8.23"
        )
        ev_r = _event('ramco-1', 'The Ramco Cements Ltd (500260)', 'RAMCOCEM',
                      'https://www.bseindia.com/ramco.pdf', 'bse')
        pk_r = _pack('src-ramco', [ramco_p1, ramco_p2], ev_r['url'])
        fact_r = fast_facts.extract_fast_fact(ev_r, pk_r, SETTINGS)
        self.assertIsNotNone(fact_r)
        self.assertEqual(fact_r['transaction_action'], 'pledge_creation')
        self.assertEqual(fact_r['shares'], 20000)
        self.assertAlmostEqual(fact_r['pct_change'], 0.01, places=2)
        self.assertEqual(fact_r['existing_pledge_shares'], 1877800)
        self.assertEqual(fact_r['lender_name'], 'TATA Capital Limited')
        dec_r = importance.assess(ev_r, pk_r, fact_r, SETTINGS)
        self.assertEqual(dec_r['decision'], 'digest')  # 0.01% addition -> NOT breaking red alert!
        # Leading "The" must remain capitalized
        self.assertEqual(tf.short_company_name('THE RAMCO CEMENTS LIMITED'), 'The Ramco Cements')

        gayatri_p1 = (
            "Sub: Disclosure - under Regulation 31 (1) and 31 (2) of SEBI (Substantial Acquisition of shares and Takeover) Regulations, 2011\n"
            "With reference to above I hereby submit the Disclosure under regulation 31 with regard to Release of pledge of 7900000 equity shares of Gayatri Sugars Limited.\n"
            "On behalf of promoters and promoters group (T Indira Reddy)"
        )
        gayatri_p2 = (
            "Disclosure by the Promoter(s) to the stock exchanges and to the Target Company for encumbrance of shares / invocation of encumbrance/ release of encumbrance\n"
            "T. Indira Reddy 3793508 5.11 3650000 4.91 Release 21.12.2026 Others Debt Cleared 3650000 4.91 Kotak Mahindra Bank Limited 0 0\n"
            "T.V. Sandeep Kumar Reddy 6763031 9.1 4250000 5.72 Release 21.12.2026 Others Debt Cleared 4250000 5.72 Kotak Mahindra Bank Limited 0 0\n"
            "TOTAL 34877281 46.94 7900000 10.63 NA NA NA NA 7900000 10.63 0 0"
        )
        ev_g = _event('gayatri-1', 'Gayatri Sugars Ltd (532183)', 'GAYATRI',
                      'https://www.bseindia.com/gayatri.pdf', 'bse')
        pk_g = _pack('src-gayatri', [gayatri_p1, gayatri_p2], ev_g['url'])
        fact_g = fast_facts.extract_fast_fact(ev_g, pk_g, SETTINGS)
        self.assertIsNotNone(fact_g)
        self.assertEqual(fact_g['transaction_action'], 'pledge_release')
        self.assertEqual(fact_g['shares'], 7900000)
        self.assertAlmostEqual(fact_g['pct_change'], 10.63, places=2)
        self.assertAlmostEqual(fact_g['pre_encumbered_pct'], 10.63, places=2)
        self.assertAlmostEqual(fact_g['post_encumbered_pct'], 0.0, places=2)
        self.assertEqual(fact_g['pledge_reason'], 'Debt cleared')
        self.assertEqual(fact_g['transaction_date'], '2026-12-21')
        self.assertEqual(fact_g['lender_name'], 'Kotak Mahindra Bank Limited')
        dec_g = importance.assess(ev_g, pk_g, fact_g, SETTINGS)
        self.assertEqual(dec_g['decision'], 'deliver')
        self.assertEqual(dec_g['direction'], 'potentially_positive')
        html_g = tf.render_equity_alert(ev_g, dec_g, fact_g)
        self.assertIn('Promoter Pledge Released', html_g)
        self.assertIn('10.63% → 0.00%', html_g)
        self.assertIn('Kotak Mahindra Bank Limited', html_g)
        self.assertNotIn('Promoter Holding', html_g)
        self.assertIn('Debt cleared', html_g)
        self.assertNotIn('Invoked', html_g)


class OpenEndedEnginesAndStorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_external_event_indirect_company_discovery_fts(self):
        epc = self.root / 'epc.sqlite3'
        bi.initialize(epc)
        claim = {
            'id': 'c-jlr-1',
            'company_id': 'TATAMOTORS',
            'subject': 'Tata Motors Limited',
            'relationship': 'owns_subsidiary',
            'object': 'Jaguar Land Rover automotive connected vehicles software North America',
            'scope': 'consolidated FY25 annual report',
            'quantity_as_reported': None,
            'known_from': '2026-06-01T00:00:00+00:00',
            'source_id': 'src-ar',
            'evidence': {'source_id': 'src-ar', 'page': 1, 'quote': 'Jaguar Land Rover is a wholly owned subsidiary selling connected vehicles in the United States and North America.'},
        }
        with store.connect(epc) as db:
            store.source(epc, 'src-ar', 'annual_report', 'https://example.test/ar.pdf', b'pdf', {'public_at': claim['known_from']}, 'application/pdf')
            db.execute('INSERT INTO research_generated_claims VALUES(?,?,?,?,?)',
                       (claim['id'], 'TATAMOTORS', 'src-ar', claim['known_from'], store.encode(claim)))

        hits = company_knowledge.find_exposed_companies(
            epc,
            products=['connected vehicles', 'automotive software'],
            geographies=['United States', 'North America'],
            cutoff='2026-12-29T00:00:00+00:00',
        )
        self.assertTrue(hits)
        self.assertEqual(hits[0]['company_id'], 'TATAMOTORS')

        # Strict point-in-time: query BEFORE claim known_from returns nothing!
        future_blocked = company_knowledge.find_exposed_companies(
            epc,
            products=['connected vehicles'],
            geographies=['United States'],
            cutoff='2025-01-01T00:00:00+00:00',
        )
        self.assertEqual(future_blocked, [])

    def test_unbiased_screening_allows_external_macro_news(self):
        # External macro/trade news WITHOUT Indian company name must enter investigation!
        self.assertEqual(
            screening.relevance({
                'provider': 'et_markets',
                'title': 'US tightens export controls on connected automotive software from China',
                'description': 'Final rules restrict Chinese connected vehicle modules sold in the US market.',
                'issuer_resolved': False,
            }),
            'investigate',
        )
        # Technical stock-tip spam stays filtered
        self.assertTrue(
            screening.relevance({
                'provider': 'et_markets',
                'title': 'Top 5 stocks to buy today: RSI breakout multibagger picks',
                'description': 'Technical chart picks for day traders.',
                'issuer_resolved': False,
            }).startswith('filtered_')
        )

    def test_engine3_memory_sync_and_mechanism_retrieval_no_leakage(self):
        mem = self.root / 'memory.sqlite3'
        memory.initialize(mem)
        t_pub = (NOW - timedelta(days=10)).isoformat()
        t_acq = (NOW - timedelta(days=10)).isoformat()
        t_frz = (NOW - timedelta(days=9)).isoformat()
        sid = memory.add_source(mem, {'url': 'https://example.test/1', 'sha256': 'a1', 'published_at': t_pub, 'acquired_at': t_acq})
        eid = memory.add_event(mem, {'id': 'ev-prior-1', 'subject_kind': 'company', 'subject_id': 'KEC',
                                     'catalyst': 'tariff_export_restriction', 'published_at': t_pub, 'acquired_at': t_acq})
        memory.attach_source(mem, eid, sid)
        aid = memory.freeze_assessment(mem, eid, t_frz, {
            'id': 'as-prior-1', 'direction': 'mixed',
            'mechanism': 'Import tariff on Chinese solar modules increases domestic cell utilization and pricing power',
        }, [sid])
        # Outcome measured BEFORE decision time -> allowed
        memory.add_outcome(mem, aid, '5_sessions', {
            'observed_at': (NOW - timedelta(days=4)).isoformat(),
            'measured_at': (NOW - timedelta(days=3)).isoformat(),
            'return_pct': 4.2,
        })
        comps = memory_retrieval.retrieve_comparable_events(
            mem,
            {'title': 'US tariff on Chinese solar cells', 'economic_development': 'Domestic solar modules gain pricing power', 'industries': ['solar']},
            decision_at=NOW.isoformat(),
        )
        self.assertEqual(len(comps), 1)
        self.assertEqual(comps[0]['assessment_id'], aid)
        self.assertEqual(comps[0]['outcomes'][0]['return_pct'], 4.2)

        # Future outcome strictly hidden before measured_at
        early = memory_retrieval.retrieve_comparable_events(
            mem,
            {'title': 'US tariff on Chinese solar cells', 'economic_development': 'Domestic solar modules gain pricing power'},
            decision_at=(NOW - timedelta(days=5)).isoformat(),
        )
        self.assertEqual(early[0]['outcomes'], [])

    def test_engine2_shadow_record_and_type_b_preview(self):
        live = self.root / 'live.sqlite3'
        with store.connect(live) as db:
            engine2_shadow.initialize(db)
        ev = _event('ext-1', 'US Auto Tech Rule', 'TATAMOTORS', 'https://www.federalregister.gov/d/1', 'federal_register')
        analysis = {
            'id': 'an-1',
            'development': {'title': 'US connected vehicle restrictions', 'economic_development': 'Final rule restricting Chinese software in US vehicles.',
                            'evidence': [{'quote': 'restricts connected vehicle software from China'}]},
            'reasoning': {'hypotheses': [{'company_id': 'TATAMOTORS', 'direction': 'mixed',
                                          'mechanism': 'JLR US sales may face software sourcing compliance costs while avoiding direct Chinese competition.',
                                          'materiality_basis': 'US revenue exposure undisclosed', 'unknowns': ['Supplier exposure in JLR BOM']}]},
            'financial_review_status': 'completed',
        }
        rec = engine2_shadow.record_shadow(live, ev, analysis, {'decision': 'deliver', 'event_type': 'indirect_economic_catalyst'}, is_external_indirect=True)
        self.assertIn('US connected vehicle restrictions', rec['preview_html'])
        self.assertIn('TATAMOTORS', rec['preview_html'])
        self.assertEqual(len(engine2_shadow.list_recent(live)), 1)

    def test_tiered_storage_pruning_preserves_structured_evidence(self):
        epc = self.root / 'runtime/historical/epc.sqlite3'
        live = self.root / 'runtime/live-paper.sqlite3'
        mem = self.root / 'runtime/intelligence-memory.sqlite3'
        epc.parent.mkdir(parents=True, exist_ok=True)
        bi.initialize(epc)
        memory.initialize(mem)
        import os
        old_at = (datetime.now(timezone.utc) - timedelta(days=45)).isoformat()
        big_filtered = b'%PDF-1.4 ' + os.urandom(50000)
        big_meaningful = b'%PDF-1.4 ' + os.urandom(50000)
        store.source(epc, 'src-old-filtered', 'prospective_official_document', 'https://example.test/old.pdf',
                     big_filtered, {'collected_at': old_at}, 'application/pdf')
        store.source(epc, 'src-old-meaningful', 'prospective_official_document', 'https://example.test/imp.pdf',
                     big_meaningful, {'collected_at': old_at}, 'application/pdf')
        with store.connect(epc) as db:
            db.execute('CREATE TABLE IF NOT EXISTS research_prospective_assessments(id TEXT PRIMARY KEY, event_id TEXT, completed_at TEXT, payload TEXT)')
            db.execute('INSERT INTO research_prospective_assessments VALUES(?,?,?,?)', (
                'as-meaningful', 'ev-imp', old_at,
                json.dumps({'decision': 'research_candidate', 'original_news': {'document_source_id': 'src-old-meaningful'}}),
            ))
        with store.connect(live) as db:
            db.execute('CREATE TABLE live_news(id TEXT PRIMARY KEY, status TEXT, acquired_at TEXT, payload TEXT)')
            db.execute('CREATE TABLE live_alerts(id TEXT PRIMARY KEY, event_id TEXT)')
            db.execute('INSERT INTO live_news VALUES(?,?,?,?)',
                       ('ev-old', 'filtered_administrative', old_at, json.dumps({'document_source_id': 'src-old-filtered'})))
            # Even if mis-tagged filtered in live_news, protection from assessment MUST win!
            db.execute('INSERT INTO live_news VALUES(?,?,?,?)',
                       ('ev-imp', 'filtered_administrative', old_at, json.dumps({'document_source_id': 'src-old-meaningful'})))
        dry = house.prune_epc_raw_artifacts(self.root, routine_days=7, extracted_days=30, delete=False)
        self.assertEqual(dry['candidates'], 1)
        self.assertGreater(dry['reclaimable_bytes'], 40000)
        self.assertGreaterEqual(dry['protected_sources_count'], 1)

        applied = house.prune_epc_raw_artifacts(self.root, routine_days=7, extracted_days=30, delete=True)
        self.assertEqual(applied['pruned'], 1)
        with self.assertRaisesRegex(ValueError, 'archived/pruned'):
            bi.read_source(epc, 'src-old-filtered')
        # Meaningful investigation raw PDF MUST still be intact!
        kept = bi.read_source(epc, 'src-old-meaningful')
        self.assertEqual(kept['content'], big_meaningful)
        # Metadata rows in research_sources MUST still exist!
        with store.connect(epc, readonly=True) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM research_sources').fetchone()[0], 2)

    def test_memory_sync_observation_schema_and_immutable_source_reuse(self):
        epc = self.root / 'epc_sync.sqlite3'
        mem = self.root / 'mem_sync.sqlite3'
        bi.initialize(epc)
        memory.initialize(mem)
        t_pub = (NOW - timedelta(days=5)).isoformat()
        t_acq1 = (NOW - timedelta(days=5) + timedelta(minutes=1)).isoformat()
        t_acq2 = (NOW - timedelta(days=5) + timedelta(minutes=3)).isoformat()
        t_frz = (NOW - timedelta(days=5) + timedelta(minutes=5)).isoformat()
        url = 'https://nsearchives.nseindia.in/corporate/sample_sync.pdf'
        sha = 'ab' * 32
        # Pre-seed an existing immutable memory_sources row with t_acq1 to verify zero conflict crash on t_acq2!
        memory.add_source(mem, {'url': url, 'sha256': sha, 'published_at': t_pub, 'acquired_at': t_acq1, 'provider': 'nse'})
        with store.connect(epc) as db:
            db.execute('CREATE TABLE IF NOT EXISTS research_prospective_assessments(id TEXT PRIMARY KEY, event_id TEXT, completed_at TEXT, payload TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS research_prospective_outcomes(assessment_id TEXT, state TEXT, payload TEXT)')
            ass_ai = {
                'id': 'ass-ai-1', 'decision': 'research_candidate', 'frozen_at': t_frz,
                'original_news': {'id': 'ev-1', 'provider': 'nse', 'title': 'Solar tariff hike impacts modules',
                                  'url': url, 'source_sha256': sha, 'published_at': t_pub, 'acquired_at': t_acq2},
                'analysis': {
                    'event_source': {'source_url': url, 'source_sha256': sha},
                    'development': {'title': 'Solar module tariff increase', 'event_type': 'tariff_change',
                                    'economic_development': 'Higher import tariff raises domestic solar pricing.'},
                    'reasoning': {'hypotheses': [{'company_id': 'UTLSOLAR', 'direction': 'potentially_positive',
                                                  'mechanism': 'Import tariff supports domestic solar module margins.', 'materiality': 'moderate'}]},
                    'financial_review_status': 'completed',
                },
            }
            ass_filt = {
                'id': 'ass-filt-1', 'decision': 'filtered', 'frozen_at': t_frz,
                'original_news': {'id': 'ev-2', 'provider': 'nse', 'title': 'Trading window closure',
                                  'url': 'https://nsearchives.nseindia.in/corporate/tw.pdf',
                                  'feed_source_sha256': 'cd' * 32, 'published_at': t_pub, 'acquired_at': t_acq1,
                                  'security_identity': {'ticker': 'EIHOTEL'}},
            }
            db.execute('INSERT INTO research_prospective_assessments VALUES(?,?,?,?)', ('ass-ai-1', 'ev-1', t_frz, json.dumps(ass_ai)))
            db.execute('INSERT INTO research_prospective_assessments VALUES(?,?,?,?)', ('ass-filt-1', 'ev-2', t_frz, json.dumps(ass_filt)))
            obs_payload = {
                'horizon': '30_minutes',
                'last_observation_check_at': (NOW - timedelta(days=2)).isoformat(),
                'observation': {
                    'stock_return_pct': 1.25, 'benchmark_return_pct': -0.25, 'excess_return_pct': 1.50,
                    'entry_time': (NOW - timedelta(days=4)).isoformat(),
                    'exit_time': (NOW - timedelta(days=4) + timedelta(minutes=30)).isoformat(),
                    'corporate_actions_verified': False, 'status': 'observed_provisional_unadjusted',
                },
            }
            db.execute('INSERT INTO research_prospective_outcomes VALUES(?,?,?)', ('ass-ai-1', 'observed_provisional_unadjusted', json.dumps(obs_payload)))
            db.execute('INSERT INTO research_prospective_outcomes VALUES(?,?,?)', ('ass-filt-1', 'observed_provisional_unadjusted', json.dumps(obs_payload)))

        res = memory_sync.sync_equity(mem, epc, limit=50)
        self.assertEqual(res['assessments_synced'], 2)
        self.assertEqual(res['outcomes_synced'], 2)
        self.assertEqual(res['skipped'], 0)
        self.assertEqual(res['verified_training_labels_added'], 0)

        # Retrieval must return ass-ai-1 and STRICTLY exclude filtered ass-filt-1!
        comps = memory_retrieval.retrieve_comparable_events(
            mem, {'title': 'Solar tariff hike', 'economic_development': 'Domestic solar module margins'},
            decision_at=NOW.isoformat(),
        )
        self.assertEqual([c['assessment_id'] for c in comps], ['equity:ass-ai-1'])
        self.assertEqual(comps[0]['outcomes'][0]['return_pct'], 1.25)
        self.assertEqual(comps[0]['outcomes'][0]['evidence_status'], 'observed_provisional_unadjusted')

    def test_router_family_cooldown_and_finalization_accounting(self):
        from server.model_router import RouterState
        rs = RouterState(self.root / 'router')
        # Add premium sibling model dynamically in registry for test
        rs.registry['models']['gemini-premium:gemma-4-26b-a4b-it'] = {
            **rs.registry['models']['gemma-4-26b-a4b-it'],
            'credential_slot': 'premium',
            'remote_model': 'gemma-4-26b-a4b-it',
        }
        rs.defer_service('gemma-4-26b-a4b-it')
        with rs.connect() as db:
            blocked = {r['model']: r['reason'] for r in db.execute('SELECT model, reason FROM health')}
        self.assertIn('gemma-4-26b-a4b-it', blocked)
        self.assertIn('gemini-premium:gemma-4-26b-a4b-it', blocked)

        # Seed a pending call and verify finalize_attempts + snapshot accounting
        rec = {'id': 'c1', 'model': 'gemini-3.1-flash-lite', 'provider': 'gemini', 'status': 'generated_pending_application_validation',
               'reserved_input_token_upper_bound': 100, 'usage': {'promptTokenCount': 50}}
        with rs.connect() as db:
            db.execute('INSERT INTO calls VALUES(?,?,?,?,?)', ('c1', 'gemini-3.1-flash-lite', time.time(), 50, json.dumps(rec)))
        updated = rs.finalize_attempts([rec], 'validated_suppressed', event_id='ev-9', useful=False)
        self.assertEqual(updated, 1)
        snap = rs.snapshot()
        self.assertEqual(snap['observed_model_statistics']['gemini-3.1-flash-lite']['transport_and_schema_successes'], 1)

    def test_gayatri_newline_wrapped_lender_extraction(self):
        gayatri_p1 = (
            "Sub: Disclosure under Regulation 31(1) and 31(2) of SEBI (SAST) Regulations, 2011\n"
            "Release of pledge of 7900000 equity shares of Gayatri Sugars Limited.\n"
        )
        gayatri_p2 = (
            "T. Indira Reddy 3793508 5.11 3650000 4.91 Release 21.12.2026 Others Debt Cleared "
            "3650000 4.91 Kotak Mahindra\nBank Limited 0 0\n"
            "TOTAL 34877281 46.94 7900000 10.63 NA NA NA NA 7900000 10.63 0 0"
        )
        ev = _event('gayatri-nl', 'Gayatri Sugars Ltd (532183)', 'GAYATRI',
                    'https://www.bseindia.com/gayatri-nl.pdf', 'bse')
        pk = _pack('src-gayatri-nl', [gayatri_p1, gayatri_p2], ev['url'])
        fact = fast_facts.extract_fast_fact(ev, pk, SETTINGS)
        self.assertIsNotNone(fact)
        self.assertEqual(fact['lender_name'], 'Kotak Mahindra Bank Limited')

    def test_entity_resolution_seven_categories_and_identity_tiers(self):
        from server import entity_resolution as er, product
        market_db = self.root / 'market.sqlite3'
        product.initialize(market_db)
        rows = [
            ('BSE:500285', 'BSE', 'SPICEJET', 'INE285B01017', 'SPICEJET LTD.', None, 'B', 'not_in_latest_snapshot'),
            ('NSE:NEWGEN:EQ', 'NSE', 'NEWGEN', 'INE619B01017', 'Newgen Software Technologies Limited', '1', 'EQ', 'current'),
            ('NSE:MCX:EQ', 'NSE', 'MCX', 'INE745G01035', 'Multi Commodity Exchange of India Limited', '2', 'EQ', 'current'),
            ('NSE:RATHIST:EQ', 'NSE', 'RATHIST', 'INE194D01017', 'Rathi Steel And Power Limited', '3', 'EQ', 'current'),
            ('NSE:THELEELA:EQ', 'NSE', 'THELEELA', 'INE0V1101014', 'Leela Palaces Hotels & Resorts Limited', '4', 'EQ', 'current'),
            ('NSE:BEL:EQ', 'NSE', 'BEL', 'INE263A01024', 'Bharat Electronics Limited', '5', 'EQ', 'current'),
            ('NSE:OLAELEC:EQ', 'NSE', 'OLAELEC', 'INE0LXG01040', 'Ola Electric Mobility Limited', '6', 'EQ', 'current'),
        ]
        with store.connect(market_db) as conn:
            for sid, ex, tk, isin, nm, tok, ser, st in rows:
                payload = {'id': sid, 'exchange': ex, 'ticker': tk, 'isin': isin, 'name': nm, 'token': tok,
                           'series': ser, 'status': st, 'source_url': 'https://example.test/dir.csv', 'source_sha256': 's'}
                conn.execute('INSERT INTO securities VALUES(?,?,?,?,?,?,?,?,?)',
                             (sid, ex, tk, isin, nm, tok, ser, st, json.dumps(payload)))

        # 1. SpiceJet resolves even when absent from single-day UDiFF snapshot
        sp = product.resolve_identity({'provider': 'news', 'title': 'SpiceJet'}, path=market_db)
        self.assertIsNotNone(sp)
        self.assertEqual(sp['isin'], 'INE285B01017')
        self.assertIn('listing_snapshot_note', sp)
        # 2. Unambiguous word-prefix match (Newgen Software) & parenthetical ticker (BEL)
        self.assertEqual(product.resolve_identity({'provider': 'news', 'title': 'Newgen Software'}, path=market_db)['ticker'], 'NEWGEN')
        self.assertEqual(product.resolve_identity({'provider': 'news', 'title': 'Bharat Electronics (BEL)'}, path=market_db)['ticker'], 'BEL')
        # 3. Verified aliases: MCX, Rathi Steel, The Leela Palaces, Hotels and Resorts, Ola Cell Technologies (subsidiary)
        self.assertEqual(product.resolve_identity({'provider': 'news', 'title': 'MCX'}, path=market_db)['ticker'], 'MCX')
        self.assertEqual(product.resolve_identity({'provider': 'news', 'title': 'Rathi Steel'}, path=market_db)['ticker'], 'RATHIST')
        self.assertEqual(product.resolve_identity({'provider': 'news', 'title': 'The Leela Palaces, Hotels and Resorts'}, path=market_db)['ticker'], 'THELEELA')
        ola = product.resolve_identity({'provider': 'news', 'title': 'Ola Cell Technologies'}, path=market_db)
        self.assertEqual(ola['ticker'], 'OLAELEC')
        self.assertEqual(ola['via_subsidiary'], 'Ola Cell Technologies')

        # 4. 7-category classification — no fake tickers for commentators/international/macro/unlisted
        self.assertEqual(er.classify_entity('SpiceJet', market_path=market_db)['category'], 'listed_indian_company')
        ng_cls = er.classify_entity('Newgen Software', market_path=market_db)
        self.assertIn(ng_cls['category'], ('listed_indian_company', 'listed_company_alias'))
        self.assertEqual(ng_cls['resolved_ticker'], 'NEWGEN')
        self.assertEqual(er.classify_entity('Ola Cell Technologies', market_path=market_db)['category'], 'listed_subsidiary_or_division')
        self.assertEqual(er.classify_entity('Enrich Money', article_text='Ponmudi R, CEO of Enrich Money said gold may rise.', market_path=market_db)['category'], 'quoted_commentator_or_irrelevant')
        self.assertEqual(er.classify_entity('Prysmian', market_path=market_db)['category'], 'international_company')
        self.assertEqual(er.classify_entity('Gold market', market_path=market_db)['category'], 'industry_or_macro_event')
        self.assertEqual(er.classify_entity('Daalchini', market_path=market_db)['category'], 'unlisted_indian_company')

    def test_deterministic_company_profile_extraction_and_exposure_weights(self):
        epc = self.root / 'epc_ck.sqlite3'
        bi.initialize(epc)
        t_pub = (NOW - timedelta(days=2)).isoformat()
        text = (
            "The company relies on copper and aluminium as key raw materials for its manufacturing operations. "
            "Export sales account for 42% of revenue across Europe and North America. "
            "Its wholly-owned subsidiary is Alpha Grid Systems Private Limited. "
            "Operations are subject to BIS quality control order and PLI scheme compliance."
        )
        pk = _pack('src-ck-1', [text], 'https://nsearchives.nseindia.in/corporate/ck_pr.pdf')
        pk['public_at'] = t_pub
        store.source(epc, 'src-ck-1', 'investor_presentation', pk['source_url'], b'pdf', {'public_at': t_pub}, 'application/pdf')
        res = company_knowledge.extract_deterministic_profile_claims(epc, 'TSTCOMP', pk)
        self.assertGreaterEqual(res['saved'], 4)
        with store.connect(epc, readonly=True) as db:
            rows = db.execute('SELECT payload FROM research_generated_claims WHERE company=?', ('TSTCOMP',)).fetchall()
        rels = {json.loads(r[0])['relationship'] for r in rows}
        self.assertIn('consumes', rels)
        self.assertIn('sells_in', rels)
        self.assertIn('owns_subsidiary', rels)
        self.assertIn('subject_to', rels)
        # Re-running must be idempotent
        res2 = company_knowledge.extract_deterministic_profile_claims(epc, 'TSTCOMP', pk)
        self.assertEqual(res2['saved'], 0)
        with store.connect(epc, readonly=True) as db:
            cnt2 = db.execute('SELECT COUNT(*) FROM research_generated_claims WHERE company=?', ('TSTCOMP',)).fetchone()[0]
        self.assertEqual(cnt2, len(rows))
        # Exposure discovery finds TSTCOMP by raw material & exports with zero hardcoded rules!
        hits = company_knowledge.find_exposed_companies(
            epc, raw_materials=['copper'], geographies=['Europe', 'North America'], cutoff=NOW.isoformat(),
        )
        self.assertTrue(hits)
        self.assertEqual(hits[0]['company_id'], 'TSTCOMP')
        self.assertIn('raw_materials_and_commodities', hits[0]['exposure_dimensions'])
        self.assertIn('geographic_exposure', hits[0]['exposure_dimensions'])

    def test_router_live_reliability_order_and_unknown_model_defer(self):
        from server.model_router import RouterState
        rs = RouterState(self.root / 'router_rel')
        # Unknown model name must not crash defer_service
        deadline = rs.defer_service('gemini-2.5-flash')
        self.assertGreater(deadline, time.time())
        now = time.time()
        with rs.connect() as db:
            # Make gemma-4-26b-a4b-it unhealthy (4/5 errors) and gemini-3.1-flash-lite healthy (5/5)
            for i in range(5):
                st_g = 'http_error' if i < 4 else 'validated_suppressed'
                db.execute('INSERT INTO calls VALUES(?,?,?,?,?)',
                           (f'g-{i}', 'gemma-4-26b-a4b-it', now - 60, 100, json.dumps({'id': f'g-{i}', 'status': st_g})))
                db.execute('INSERT INTO calls VALUES(?,?,?,?,?)',
                           (f'l-{i}', 'gemini-3.1-flash-lite', now - 60, 100, json.dumps({'id': f'l-{i}', 'status': 'validated_suppressed'})))
        ordered = rs.order('classification', ['gemma-4-26b-a4b-it', 'gemini-3.1-flash-lite'], 'focused')
        self.assertEqual(ordered[0], 'gemini-3.1-flash-lite')

    def test_bounded_read_intraday_and_sql_router_snapshot(self):
        from server.model_router import RouterState
        from tools import observe_prospective as op
        epc = self.root / 'epc_mem.sqlite3'
        bi.initialize(epc)
        with store.connect(epc) as db:
            db.execute('CREATE TABLE IF NOT EXISTS research_intraday_prices(batch TEXT, symbol TEXT, timestamp TEXT, payload TEXT, PRIMARY KEY(batch,symbol,timestamp))')
        rows_a = [['2026-12-29T09:15:00+05:30', 100, 102, 99, 101, 1000]]
        rows_b = [['2026-12-29T09:15:00+05:30', 200, 205, 198, 204, 2000]]
        sha_a = store.source(epc, 'src-sym-a', 'intraday', 'https://example.test/a', json.dumps({'rows': rows_a}).encode(), {}, 'application/json')
        sha_b = store.source(epc, 'src-sym-b', 'intraday', 'https://example.test/b', json.dumps({'rows': rows_b}).encode(), {}, 'application/json')
        with store.connect(epc) as db:
            for sym, sid, sha, r in (('SYM_A', 'src-sym-a', sha_a, rows_a[0]), ('SYM_B', 'src-sym-b', sha_b, rows_b[0])):
                bar = dict(zip(('timestamp', 'open', 'high', 'low', 'close', 'volume'), r))
                db.execute('INSERT INTO research_intraday_prices VALUES(?,?,?,?)',
                           ('b1', sym, r[0], json.dumps({'source_id': sid, 'source_sha256': sha, 'bar': bar})))
        filtered = op.read_intraday(epc, symbols={'SYM_A'})
        self.assertIn('SYM_A', filtered)
        self.assertNotIn('SYM_B', filtered)

        # Verify SQL-aggregated RouterState.snapshot() matches exact stats without decoding full JSONs in Python
        rs = RouterState(self.root / 'router_snap')
        now = time.time()
        with rs.connect() as db:
            db.execute('INSERT INTO calls VALUES(?,?,?,?,?)', ('s1', 'gemini-3.1-flash-lite', now, 100, json.dumps({
                'id': 's1', 'model': 'gemini-3.1-flash-lite', 'status': 'validated_suppressed', 'latency_seconds': 2.5,
                'usage': {'promptTokenCount': 120, 'candidatesTokenCount': 40},
                'fallback_reason': [{'model': 'gemma-4-26b-a4b-it', 'reason': 'transient_service'}],
            })))
            db.execute('INSERT INTO calls VALUES(?,?,?,?,?)', ('s2', 'gemma-4-26b-a4b-it', now, 50, json.dumps({
                'id': 's2', 'model': 'gemma-4-26b-a4b-it', 'status': 'http_error', 'latency_seconds': 1.0,
                'usage': {'promptTokenCount': 30, 'candidatesTokenCount': 0},
                'fallback_reason': [{'model': 'x', 'reason': 'task_not_qualified'}],
            })))
        snap = rs.snapshot()
        self.assertEqual(snap['local_attempts'], 2)
        self.assertEqual(snap['fallback_attempts'], 1)
        self.assertEqual(snap['actual_input_tokens'], 150)
        self.assertEqual(snap['actual_output_tokens'], 40)
        self.assertEqual(snap['observed_model_statistics']['gemini-3.1-flash-lite']['transport_and_schema_successes'], 1)
        self.assertEqual(snap['observed_model_statistics']['gemini-3.1-flash-lite']['input_tokens'], 120)
        self.assertEqual(snap['observed_model_statistics']['gemma-4-26b-a4b-it']['transport_and_schema_successes'], 0)


class Last50TelegramAuditRegressionTests(unittest.TestCase):
    """Exact production regression cases from the Dec 30–31 50-alert Telegram audit."""

    def test_ncd_allotment_default_boilerplate_never_triggers_insolvency(self):
        # Case 1: Tata Capital NCD Allotment XBRL ("or default in payment of interest / principal: In case of default...")
        tata_xbrl = (
            "NameOfTheCompany [contextRef=MainI]: Tata Capital Limited\n"
            "TypeOfEvent [contextRef=MainI]: Allotment of Securities\n"
            "TypeOfSecuritiesAllottedForAllotmentOfSecurities [contextRef=MainD]: Non-Convertibles\n"
            "Delay in payment of interest / principal amount for a period of more than three months from the due date "
            "or default in payment of interest / principal: In case of default (including delay) in payment of Interest "
            "and/or principal redemption on the due dates, additional interest of 2% p.a. over the coupon rate will be payable by the Company for the defaulting period."
        )
        ev_t = _event('tata-ncd', 'Tata Capital Limited', 'TATACAP',
                      'https://nsearchives.nseindia.in/corporate/xbrl/ALTERATION_OF_CAPITAL_AND_FUND_RAISING_2797.xml', 'nse')
        pk_t = _pack('src-tata-ncd', [tata_xbrl], ev_t['url'])
        fact_t = fast_facts.extract_fast_fact(ev_t, pk_t, SETTINGS)
        self.assertTrue(fact_t is None or fact_t.get('category') == 'review')
        dec_t = importance.assess(ev_t, pk_t, fact_t, SETTINGS)
        self.assertNotEqual(dec_t['event_type'], 'insolvency_or_debt_event')
        self.assertNotEqual(dec_t['decision'], 'deliver')

        # Case 2: HDB Financial Services NCD Allotment PDF ("or default in payment of interest / principal Not Applicable")
        hdb_p1 = (
            "Sub.: Intimation under Regulation 30 - Allotment of Secured Redeemable Non-Convertible Debentures ('NCDs') on Private Placement basis\n"
            "9 Delay in payment of interest / principal amount for a period of more than three months from the due date "
            "or default in payment of interest / principal Not Applicable\n"
            "10 Details of any letter or comments regarding payment / non-payment of interest, principal on due dates: Nil"
        )
        ev_h = _event('hdbfs-ncd', 'HDB Financial Services Limited', 'HDBFS',
                      'https://nsearchives.nseindia.in/corporate/HDBF_Allotment_of_NCDs.pdf', 'nse')
        pk_h = _pack('src-hdbfs-ncd', [hdb_p1], ev_h['url'])
        self.assertIsNone(fast_facts.extract_fast_fact(ev_h, pk_h, SETTINGS))
        dec_h = importance.assess(ev_h, pk_h, None, SETTINGS)
        self.assertNotEqual(dec_h['event_type'], 'insolvency_or_debt_event')
        self.assertNotEqual(dec_h['decision'], 'deliver')

    def test_itat_tax_tribunal_order_never_classified_as_commercial_order_win(self):
        p1 = (
            "Sub: Intimation of receipt of Order from the Income Tax Appellate Tribunal, Hyderabad Benches under Regulation 30.\n"
            "The Company has received the Order dated 24th December 2026 passed by the Hon'ble Income Tax Appellate Tribunal, "
            "Hyderabad Benches, in connection with the Income Tax proceedings for the Assessment Year 2023-24. "
            "The Income Tax Authorities had earlier raised a demand of Rs.69,58,75,410/- primarily on account of disallowance of Agricultural Income exemption. "
            "The Hon'ble Income Tax Appellate Tribunal has Dismissed the appeal filed by the Income Tax Department."
        )
        ev = _event('kscl-itat', 'Kaveri Seed Company Ltd (532899)', 'KSCL',
                    'https://www.bseindia.com/kscl-itat.pdf', 'bse')
        pk = _pack('src-kscl-itat', [p1], ev['url'])
        fact = fast_facts.extract_fast_fact(ev, pk, SETTINGS)
        self.assertIsNone(fact)
        dec = importance.assess(ev, pk, fact, SETTINGS)
        self.assertNotEqual(dec['event_type'], 'order_win')
        self.assertNotEqual(dec['decision'], 'deliver')

    def test_financial_results_pr_with_ev_nomination_not_hijacked_as_order_win(self):
        p1 = (
            "SUB: Press Release for Standalone Financial Results of the Company for the quarter and half year ended 30th September 2026.\n"
            "Please find enclosed Press Release with respect to the Un-audited Financial Results of the Company."
        )
        p2 = (
            "Highlights for Q2 and H1 FY27:\n"
            "Revenue from Operations stood at INR 229.8 crore (+32.5% YoY). PAT stood at INR 14.0 crore (+104.4% YoY).\n"
            "Company received an EV award of INR 360 crore (estimated lifetime value based on forecast volumes)."
        )
        ev = _event('milestone-pr', 'Milestone Gears Ltd (545056)', 'MILEGEARS',
                    'https://www.bseindia.com/milestone-pr.pdf', 'bse')
        pk = _pack('src-milestone-pr', [p1, p2], ev['url'])
        fact = fast_facts.extract_fast_fact(ev, pk, SETTINGS)
        self.assertIsNotNone(fact)
        self.assertEqual(fact['category'], 'Financial results disclosure')

    def test_ceigall_l1_bidder_excluded_and_annual_recurring_tariff_labeled_per_year(self):
        p1 = (
            "Subject: Intimation pursuant to Regulation 30.\n"
            "Ceigall Infra Projects Private Limited has emerged as the L1 bidder in the Project Transmission Service Provider "
            "for Common Transmission System Augmentation on Build, Own, Operate and Transfer (BOOT) basis."
        )
        p2 = "Broad consideration or size of the order(s)/contract(s): Transmission Charges - Rs. 969.51 Million per year"
        ev = _event('ceigall-l1', 'Ceigall India Ltd (544223)', 'CEIGALL', 'https://www.bseindia.com/ceigall.pdf', 'bse')
        pk = _pack('src-ceigall-l1', [p1, p2], ev['url'])
        # L1 bidder without formal LoA must NOT become a Confirmed order disclosure!
        self.assertIsNone(fast_facts.extract_fast_fact(ev, pk, SETTINGS))

        # When formal Letter of Award IS received for an annual tariff contract, label /yr clearly!
        p1_loa = p1.replace('emerged as the L1 bidder', 'received Letter of Award (LoA) from Central Transmission Utility of India Limited (CTUIL)')
        pk_loa = _pack('src-ceigall-loa', [p1_loa, p2], ev['url'])
        fact_loa = fast_facts.extract_fast_fact(ev, pk_loa, SETTINGS)
        self.assertIsNotNone(fact_loa)
        self.assertTrue(fact_loa['is_annual_recurring'])
        self.assertAlmostEqual(fact_loa['order_value_cr'], 96.95, places=2)
        dec = importance.assess(ev, pk_loa, fact_loa, SETTINGS)
        html_out = tf.render_equity_alert(ev, dec, fact_loa)
        self.assertIn('/yr', html_out)
        self.assertIn('Annual Tariff Contract', html_out)

    def test_surya_roshni_ocr_lnr_and_combined_export_domestic_orders(self):
        p1 = (
            "SUB: RECEIVED EXPORT ORDER FROM NORTH AMERICA AMOUNTED TO US$ 10.35 MILLION (lNR 96.96 CRORES) "
            "AND DOMESTIC ORDER AMOUNTED TO RS.54.85 CRORES (INCLUDING GST)\n"
            "The Company has obtained export orders amounted to US$ 10.35 million (Rs. 96.96 crores) and domestic order amounted Rs.54.85 crores."
        )
        ev = _event('surya-dual', 'Surya Roshni Ltd (500336)', 'SURYAROSNI', 'https://www.bseindia.com/surya.pdf', 'bse')
        pk = _pack('src-surya-dual', [p1], ev['url'])
        fact = fast_facts.extract_fast_fact(ev, pk, SETTINGS)
        self.assertIsNotNone(fact)
        self.assertAlmostEqual(fact['order_value_cr'], 151.81, places=2)
        self.assertEqual(fact['order_components'], [96.96, 54.85])
        dec = importance.assess(ev, pk, fact, SETTINGS)
        html_out = tf.render_equity_alert(ev, dec, fact)
        self.assertIn('₹151.81 Cr', html_out)
        self.assertIn('₹96.96 Cr + ₹54.85 Cr', html_out)

    def test_innomet_extracts_customer_and_rejects_garbled_project_header(self):
        p1 = (
            "Sub: Intimation of Receipt of Significant Purchase Order from Advanced Weapons and Equipment India Limited (AWEIL), "
            "a Central Public Sector Undertaking under Department of Defence Production.\n"
            "Innomet Advanced Materials Limited has received a significant Purchase Order from Advanced Weapons and Equipment India Limited (AWEIL) worth INR 28.84 Crore."
        )
        p2 = (
            "Nature of order(s)/contract(s): * Purchase Order\n"
            "Time period by which the order(s)/contract(s) is to be executed: 12 months\n"
            "Broad commercial consideration or size of the order(s)/contract(s): Rs. 28.84 Crore"
        )
        ev = _event('innomet-po', 'Innomet Advanced Materials Limited', 'INNOMET', 'https://nsearchives.nseindia.in/innomet.pdf', 'nse')
        pk = _pack('src-innomet-po', [p1, p2], ev['url'])
        fact = fast_facts.extract_fast_fact(ev, pk, SETTINGS)
        self.assertIsNotNone(fact)
        self.assertIn('Advanced Weapons', fact['counterparty'] or '')
        self.assertIsNone(fact['project'])  # Never emit '* Purchase Order Time period by'

    def test_routine_cs_resignation_never_bridges_to_md_signatory_and_clean_cfo_summary(self):
        # Megh Mayur / Transoceanic: CS Payal Jain resigns, letter signed by Managing Director
        p_cs = (
            "Name of the Company: MEGH MAYUR INFRA LIMITED\n"
            "Subject: Intimation of Resignation of Company Secretary and Compliance Officer\n"
            "CS Payal Jain has tendered her resignation from the post of Company Secretary & Compliance Officer.\n"
            "Please refer annexure 1 as required under regulation 30 of LODR for resignation of Company Secretary.\n"
            "Thanking you.\nManaging Director\nDIN: 01765634"
        )
        ev_cs = _event('megh-cs', 'Transoceanic Properties Ltd (509003)', 'MEGHMAYUR', 'https://www.bseindia.com/megh.pdf', 'bse')
        pk_cs = _pack('src-megh-cs', [p_cs], ev_cs['url'])
        self.assertIsNone(fast_facts.extract_fast_fact(ev_cs, pk_cs, SETTINGS))

        # Precot: typo in subject says CFO, body explicitly says resigned from position of Company Secretary
        p_precot = (
            "The Manager - Listing Department, National Stock Exchange of India Ltd, Bandra - Kurla Complex, Bandra (E) Mumbai 400 051.\n"
            "Sub: Intimation under Regulation 30 - Resignation of Chief Financial Officer (Key Managerial Personnel) of the Company\n"
            "Dear Sir/ Madam, We hereby inform you that Mr. Achuth Menon M (ACS: A63980) has resigned from the position of Company Secretary (Key Managerial Personnel) of the Company."
        )
        ev_pr = _event('precot-cs', 'Precot Limited', 'PRECOT', 'https://nsearchives.nseindia.in/precot.pdf', 'nse')
        pk_pr = _pack('src-precot-cs', [p_precot], ev_pr['url'])
        self.assertIsNone(fast_facts.extract_fast_fact(ev_pr, pk_pr, SETTINGS))

        # Genuine CFO exit (VRL Logistics): crisp person + role summary, NO mid-word slice, NO generic boilerplate!
        p_cfo = (
            "National Stock Exchange, Bandra - Kurla Complex, Mumbai 400 051.\n"
            "Sub: Intimation under Regulation 30 of SEBI (Listing Obligations and Disclosure Requirements), Regulations, 2015 - "
            "Resignation of Mr. Sunil Nalavadi as Chief Financial Officer of the Company w.e.f. 31st December 2026."
        )
        ev_cfo = _event('vrl-cfo', 'VRL Logistics Ltd (539118)', 'VRLLOG', 'https://www.bseindia.com/vrl.pdf', 'bse')
        pk_cfo = _pack('src-vrl-cfo', [p_cfo], ev_cfo['url'])
        fact_cfo = fast_facts.extract_fast_fact(ev_cfo, pk_cfo, SETTINGS)
        self.assertIsNotNone(fact_cfo)
        self.assertEqual(fact_cfo['summary'], 'Sunil Nalavadi resigned as Chief Financial Officer (CFO).')
        dec_cfo = importance.assess(ev_cfo, pk_cfo, fact_cfo, SETTINGS)
        html_cfo = tf.render_equity_alert(ev_cfo, dec_cfo, fact_cfo)
        self.assertIn('Sunil Nalavadi resigned as Chief Financial Officer (CFO).', html_cfo)
        self.assertNotIn('Kurla Complex', html_cfo)
        self.assertNotIn('Transition plan, stated resignation reason', html_cfo)

    def test_ongoing_moratorium_ncd_default_suppressed_to_digest(self):
        p1 = (
            "Re.: Intimation pursuant to Regulation 51(2) and 57 of LODR - Default in Payment of Interest & Part Principal due on Non-Convertible Debentures (NCDs)\n"
            "The Company is unable to service its obligations in respect of Non-Convertible Debentures."
        )
        p2 = (
            "As part of the Interim Distribution process, the Company has made payments. "
            "Reason for non-payment: Pursuant to the Order passed by the Hon'ble National Company Law Appellate Tribunal (NCLAT) "
            "on October 15, 2018 (\"Moratorium Order\"), the Company has been prohibited from making payments to all its creditors."
        )
        ev = _event('ilfs-mor', 'IL&FS Transportation Networks Limited', 'IL&FSTRANS', 'https://nsearchives.nseindia.in/ilfs.pdf', 'nse')
        pk = _pack('src-ilfs-mor', [p1, p2], ev['url'])
        fact = fast_facts.extract_fast_fact(ev, pk, SETTINGS)
        self.assertIsNone(fact)
        dec = importance.assess(ev, pk, fact, SETTINGS)
        self.assertEqual(dec['event_type'], 'ongoing_moratorium_default')
        self.assertEqual(dec['decision'], 'digest')

    def test_single_bank_branch_opening_excluded_from_commercial_production(self):
        xbrl = (
            "NameOfTheCompany [contextRef=MainI]: THE SOUTH INDIAN BANK LIMITED\n"
            "RemarksForWebsiteDissemination [contextRef=MainI]: Opening of New Branch - Intimation under Regulation 30\n"
            "DetailsOfCommencement [contextRef=MainI]: Opening of new branch K R Puram at 110, Y N Hotel, Kumbara Street"
        )
        ev = _event('sib-br', 'The South Indian Bank Limited', 'SOUTHBANK', 'https://nsearchives.nseindia.in/sib.xml', 'nse')
        pk = _pack('src-sib-br', [xbrl], ev['url'])
        fact = fast_facts.extract_fast_fact(ev, pk, SETTINGS)
        self.assertNotEqual((fact or {}).get('category'), 'Commercial production disclosure')

    def test_honasa_acquisition_extracts_target_stake_and_strips_generic_boilerplate(self):
        p1 = (
            "NameOfTheCompany [contextRef=OneI]: Honasa Consumer Limited\n"
            "NameOfTheTargetEntity [contextRef=OneI]: Couch Commerce Private Limited\n"
            "CostOfAcquisitionOrThePriceAtWhichTheSharesAreAcquired [contextRef=OneD; unitRef=INR; decimals=-7]: 850000000\n"
            "ExistingPercentageOfShareholdingHeldByAcquirer [contextRef=OneI; unitRef=pure; decimals=INF]: 0.25\n"
            "PercentageOfAdditionalSharesAcquiredIfExistingHoldingPersists [contextRef=OneI; unitRef=pure; decimals=INF]: 0.26\n"
            "The Board approved the acquisition of additional 26% equity stake in Couch Commerce Private Limited."
        )
        ev = _event('honasa-acq', 'Honasa Consumer Ltd (544014)', 'HONASA', 'https://www.bseindia.com/honasa.pdf', 'bse')
        pk = _pack('src-honasa-acq', [p1], ev['url'])
        fact = fast_facts.extract_fast_fact(ev, pk, SETTINGS)
        self.assertIsNotNone(fact)
        self.assertEqual(fact['target_name'], 'Couch Commerce Private Limited')
        self.assertEqual(fact['deal_value_cr'], 85.0)
        self.assertEqual(fact['stake_pct'], 26.0)
        self.assertEqual(fact['post_stake_pct'], 51.0)
        dec = importance.assess(ev, pk, fact, SETTINGS)
        html_out = tf.render_equity_alert(ev, dec, fact)
        self.assertIn('Couch Commerce Private Limited', html_out)
        self.assertIn('25% → 51%', html_out)
        self.assertNotIn('Integration execution, valuation multiple', html_out)

    def test_unimech_clean_sentence_and_truncated_bse_name_and_entity_resolution_fixes(self):
        p1 = (
            "Unimech Aerospace and Manufacturing Limited (“Company”), an integrated precision engineering and "
            "manufacturing solutions provider, has commissioned its advanced Special Process Cell at its existing manufacturing facility in Bengaluru."
        )
        ev = _event('unimech-comm', 'Unimech Aerospace and Manufacturing Limited', 'UNIMECH', 'https://nsearchives.nseindia.in/unimech.pdf', 'nse')
        pk = _pack('src-unimech-comm', [p1], ev['url'])
        fact = fast_facts.extract_fast_fact(ev, pk, SETTINGS)
        self.assertIsNotNone(fact)
        self.assertFalse(fact['summary'].startswith('Company”)'))
        self.assertIn('Unimech Aerospace', fact['summary'])
        # Truncated BSE 30-char suffixes stripped cleanly
        self.assertEqual(tf.short_company_name('Organic Recycling Systems Limi (543997)'), 'Organic Recycling Systems')
        self.assertEqual(tf.short_company_name('Astron Paper & Board Mill Limi (540824)'), 'Astron Paper & Board Mill')
        # Entity resolution: Hindustan Construction Company Limited not misclassified as commentator
        from server import entity_resolution as er
        self.assertIsNone(er._QUOTED_COMMENTATOR_RE.search('Hindustan Construction Company Limited'))


if __name__ == '__main__':
    unittest.main()
