"""Freshness, point-in-time acquisition and paper-only checkpoint guardrails."""
import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from server import business_intelligence as bi, research_store as store
from server.public_research import financial_refresh_requests,sec_candidates,PublicResearch,feed_items
from tools.paper_research import previews,run


def analysis():
    return {'id':'analysis','event_source':{'source_id':'event','public_at':'2025-06-06T12:00:00+05:30'},
        'development':{'title':'Repo cut'},'retrieval':{'claims':[{'id':'claim','company_id':'icici_bank',
        'relationship':'reports_financial','known_from':'2024-07-31T23:59:59-04:00',
        'scope':'standalone domestic loan book','source_url':'https://www.sec.gov/fixture',
        'evidence':{'quote':'At March 31, 2024, 49% had interest rates linked to the repo rate.'}}]},
        'reasoning':{'hypotheses':[{'company_id':'icici_bank'}],'abstention_reason':None},'financial_review':None}


class PublicResearchTests(unittest.TestCase):
    def test_pib_index_response_cannot_masquerade_as_a_requested_release(self):
        from server.failures import EvidenceFailure
        with tempfile.TemporaryDirectory() as folder:
            acq=PublicResearch(Path(folder)/'evidence.sqlite3',max_requests=2)
            with patch.object(acq.client,'fetch',return_value=(b'<html><main>All press releases</main></html>','text/html',False)):
                with self.assertRaises(EvidenceFailure) as raised:
                    acq.fetch('https://www.pib.gov.in/PressReleasePage.aspx?PRID=12345&lang=2')
                self.assertEqual(raised.exception.kind,'source_content_mismatch')
            with patch.object(acq.client,'fetch',return_value=(b'<html><div id="pibReleaseBody">Official project text</div>Release ID: 12345</html>','text/html',False)):
                content,_=acq.fetch('https://www.pib.gov.in/PressReleasePage.aspx?PRID=12345&lang=2')
                self.assertIn(b'Official project text',content)

    def test_age_uses_reported_period_not_just_later_publication(self):
        a=analysis();a['retrieval']['claims'][0]['known_from']='2025-05-01T12:00:00+05:30'
        gap=financial_refresh_requests(a)[0]
        self.assertEqual(gap['claims'][0]['reported_period_end'],'2024-03-31')
        self.assertGreater(gap['claims'][0]['age_days'],400)
        self.assertFalse(gap['usable_as_current_financial_input'])

    def test_fresh_period_does_not_trigger_date_only_refresh(self):
        a=analysis();a['retrieval']['claims'][0]['evidence']['quote']='At March 31, 2025, 49% was repo linked.'
        self.assertEqual(financial_refresh_requests(a),[])

    def test_critique_automatically_schedules_missing_recent_evidence(self):
        a=analysis();a['retrieval']['claims']=[]
        a['financial_review']={'missing_inputs':['Updated financial disclosures are required.']}
        self.assertEqual(financial_refresh_requests(a)[0]['company_id'],'icici_bank')

    def index(self):
        return {'cik':'1103838','filings':{'recent':{'form':['20-F','6-K','6-K'],
            'filingDate':['2025-07-31','2025-04-22','2025-06-06'],
            'reportDate':['2025-03-31','2025-03-31','2025-03-31'],
            'acceptanceDateTime':['2025-07-31T14:00:00Z','2025-04-22T14:00:00Z','2025-06-06T14:00:00Z'],
            'accessionNumber':['0000950103-25-000001','0000950103-25-000002','0000950103-25-000003'],
            'primaryDocument':['annual.htm','quarter.htm','same-day-late.htm']}}}

    def test_prior_reporting_period_does_not_legalize_future_publication(self):
        rows=sec_candidates(self.index(),'2025-06-06T12:00:00+05:30')
        self.assertEqual(len(rows),1);self.assertTrue(rows[0]['url'].endswith('quarter.htm'))
        self.assertEqual(rows[0]['reporting_date'],'2025-03-31')

    def test_unknown_timezone_is_rejected(self):
        with self.assertRaises(ValueError):sec_candidates(self.index(),'2025-06-06T12:00:00')

    def test_unknown_company_is_explicit_gap_without_network(self):
        with tempfile.TemporaryDirectory() as d:
            client=PublicResearch(Path(d)/'r.sqlite3',max_requests=1)
            with patch.object(client,'fetch') as fetch:
                result=client.refresh({'company_id':'UNFAMILIAR','event_cutoff':'2025-06-06T12:00:00+05:30'})
            fetch.assert_not_called();self.assertFalse(result['freshness_resolved']);self.assertFalse(result['documents'])

    def test_feed_leads_are_not_training_events_and_have_stable_identity(self):
        xml=b'<rss><channel><item><title>Official release</title><link>https://www.rbi.org.in/release</link><pubDate>date</pubDate></item></channel></rss>'
        a=feed_items(xml,'https://www.rbi.org.in/feed');b=feed_items(xml,'https://www.rbi.org.in/feed')
        self.assertEqual(a,b);self.assertEqual(a[0]['status'],'index_lead_not_verified_event')

    def test_bse_rss_keeps_equity_identity_and_unique_links_with_ist_publication(self):
        from server.screening import publication
        xml=b'<rss><channel><item><title>Example Ltd (500001)</title><scripcode>500001</scripcode><link>https://www.bseindia.com/one.pdf</link><pubDate>14-Dec-2026 13:00:46</pubDate></item><item><title>Example debt (900001)</title><scripcode>900001</scripcode><link>https://www.bseindia.com/one.pdf</link></item><item><title>Second Ltd</title><scripcode>500002</scripcode><link>https://www.bseindia.com/two.pdf</link><pubDate>14-Dec-2026 12:58:00</pubDate></item></channel></rss>'
        rows=feed_items(xml,'https://www.bseindia.com/data/xml/announcements.xml',limit=2)
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[0]['ticker'],'500001')
        self.assertEqual(publication(rows[0]['publication_assertion'],'bse','2026-12-14T08:00:00+00:00')[0],'2026-12-14T07:30:46+00:00')

    def test_preview_replay_is_immutable_and_never_a_past_live_prediction(self):
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/'r.sqlite3';bi.initialize(db)
            a=previews(db,[analysis()],{})[0];b=previews(db,[analysis()],{})[0]
            self.assertEqual(a,b);self.assertFalse(a['external_delivery']);self.assertIsNone(a['market_reaction_probability'])
            self.assertIn('not_a_prospectively',a['mode'])
            with store.connect(db,readonly=True) as conn:
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM research_paper_previews').fetchone()[0],1)
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM research_outcome_observations').fetchone()[0],1)

    def test_default_dry_run_never_constructs_acquisition_or_calls_a_model(self):
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/'r.sqlite3';bi.initialize(db)
            with patch('tools.paper_research.PublicResearch',side_effect=AssertionError('No network')):
                result=run(path=db,results=Path(d)/'results')
            self.assertEqual(result['source_attempts'],[]);self.assertFalse(result['server_started'])

    def test_cycle_scenario_and_report_use_the_same_loan_book_schema(self):
        from tools.complete_intelligence_cycles import rate_sensitivity_scenario
        from tools.run_business_intelligence import scenario_summary
        result=rate_sensitivity_scenario(.49,-50)
        text=scenario_summary({**result,'company_id':'icici_bank'})
        self.assertIn('standalone domestic loan-book share',text)
        self.assertIn('-24.5bp',text)
        self.assertIsNone(result['net_earnings_impact'])

    def test_revised_preview_shares_the_same_company_event_outcome_request(self):
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/'r.sqlite3';bi.initialize(db)
            original=analysis();previews(db,[original],{})
            revised=copy.deepcopy(original);revised['financial_review']={'findings':['Unresolved funding offset']}
            previews(db,[revised],{})
            with store.connect(db,readonly=True) as conn:
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM research_paper_previews').fetchone()[0],2)
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM research_outcome_observations').fetchone()[0],1)

    def test_pib_html_and_bse_json_and_nse_xbrl_parsing(self):
        from server.public_research import parse_nse_xbrl_facts
        pib_html=b"<html><ul><li><a href='/PressReleseDetail.aspx?PRID=999'>Cabinet approves scheme</a><span class='publishdatesmall'>Posted on: 11 Dec 2026</span></li></ul></html>"
        pib=feed_items(pib_html,'https://www.pib.gov.in/AllRelease.aspx?reg=3&lang=1')
        self.assertEqual(len(pib),1);self.assertEqual(pib[0]['publication_assertion'],'Posted on: 11 Dec 2026')
        bse_json=b'{"Table":[{"SLONGNAME":"Test Co","NEWSSUB":"Order win","HEADLINE":"Won order","ATTACHMENTNAME":"doc.pdf","NEWS_DT":"2026-12-11T10:00:00","SCRIP_CD":500001}]}'
        bse=feed_items(bse_json,'https://api.bseindia.com/feed')
        self.assertEqual(bse[0]['ticker'],'500001');self.assertTrue(bse[0]['url'].endswith('doc.pdf'))
        xbrl=b'''<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:in-bse-fin="http://www.bseindia.com/xbrl/fin/2020-03-31/in-bse-fin">
          <xbrli:context id="FY26"><xbrli:entity><xbrli:identifier scheme="http://test">CROMPTON</xbrli:identifier></xbrli:entity>
            <xbrli:period><xbrli:startDate>2025-04-01</xbrli:startDate><xbrli:endDate>2026-03-31</xbrli:endDate></xbrli:period>
          </xbrli:context>
          <in-bse-fin:RevenueFromOperations contextRef="FY26" unitRef="INR">78000000000</in-bse-fin:RevenueFromOperations>
          <in-bse-fin:ProfitLossForPeriod contextRef="FY26" unitRef="INR">4500000000</in-bse-fin:ProfitLossForPeriod>
        </xbrli:xbrl>'''
        facts=parse_nse_xbrl_facts(xbrl,company_id='CROMPTON',source_id='x1',source_url='https://nsearchives.nseindia.com/x.xml',
            source_sha256='h1',public_at='2026-05-15T18:00:00+05:30',basis_hint='consolidated')
        rev=next(f for f in facts if f['metric']=='annual_revenue_cr')
        self.assertEqual(rev['value'],7800.0);self.assertEqual(rev['basis'],'consolidated')

    def test_nse_integrated_ixbrl_parses_fy_revenue_and_segments_and_rejects_standalone(self):
        from server.public_research import parse_nse_integrated_ixbrl
        ix_html=b'''<html><body>
        <table>
          <tr><td>Level of rounding used in financial results</td><td>Lakhs</td></tr>
          <tr><td>Nature of report standalone or consolidated</td><td>Consolidated</td></tr>
        </table>
        <table>
          <tr><td>A</td><td>Date of start of reporting period</td><td>01-01-2026</td><td>01-04-2025</td></tr>
          <tr><td>B</td><td>Date of end of reporting period</td><td>31-03-2026</td><td>31-03-2026</td></tr>
          <tr><td>D</td><td>Nature of report standalone or consolidated</td><td>Consolidated</td><td>Consolidated</td></tr>
          <tr><td>Revenue from operations</td><td>2,28,327.00</td><td>8,09,552.00</td></tr>
          <tr><td>Total profit before tax</td><td>(48,360.00)</td><td>(7,930.00)</td></tr>
        </table>
        <table>
          <tr><td>Date of start of reporting period</td><td>01-01-2026</td><td>01-04-2025</td></tr>
          <tr><td>Date of end of reporting period</td><td>31-03-2026</td><td>31-03-2026</td></tr>
          <tr><td>Nature of report standalone or consolidated</td><td>Consolidated</td><td>Consolidated</td></tr>
          <tr><td>1</td><td>Segment Revenue (Income)</td></tr>
          <tr><td>1</td><td>(a) Electric Consumer Durables</td><td>1,75,534.00</td><td>6,09,590.00</td></tr>
          <tr><td>2</td><td>(b) Lighting Products</td><td>31,562.00</td><td>1,08,460.00</td></tr>
          <tr><td>Total Segment Revenue</td><td>2,07,096.00</td><td>7,18,050.00</td></tr>
        </table></body></html>'''
        facts,segs=parse_nse_integrated_ixbrl(ix_html,company_id='CROMPTON',source_id='ix1',source_url='https://nsearchives.nseindia.in/x.html',
            source_sha256='h2',public_at='2026-05-13T13:17:00+00:00')
        ann=next(f for f in facts if f['metric']=='annual_revenue_cr')
        self.assertEqual(ann['value'],8095.52);self.assertEqual(ann['period_end'],'2026-03-31')
        pbt=next(f for f in facts if f['metric']=='pbt_cr' and f['period_days']==365)
        self.assertEqual(pbt['value'],-79.3)
        self.assertEqual([s['object'] for s in segs],['Electric Consumer Durables','Lighting Products'])
        sa_facts,sa_segs=parse_nse_integrated_ixbrl(ix_html.replace(b'Consolidated',b'Standalone'),company_id='CROMPTON',source_id='ix2',source_url='https://nsearchives.nseindia.in/x2.html',source_sha256='h3',public_at='2026-05-13T13:17:00+00:00')
        self.assertEqual(sa_facts,[]);self.assertEqual(sa_segs,[])


if __name__=='__main__':unittest.main()
