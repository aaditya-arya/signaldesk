"""Focused regressions for real intake defects; all content here is synthetic."""
import unittest
from unittest.mock import patch
from urllib.error import URLError
from server import business_intelligence as bi, research_store as store, screening
from server.public_research import PublicResearch


class IntakeRecoveryTests(unittest.TestCase):
    def test_article_and_related_headlines_are_separate_evidence(self):
        content=b'''<html><nav>NCLT corporate insolvency news</nav><article><div class="storycontent">
        <div>The issuer increased fixed-deposit rates by 40 basis points.</div>
        <div class="latestnews_stryalsoread__fixture">Also read: NCLAT insolvency appeal dismissed.</div>
        </div></article><aside>Company liquidation</aside></html>'''
        pack=bi.source_pack({'id':'fixture','sha256':store.fingerprint(content),'url':'https://www.business-standard.com/fixture',
            'content_type':'text/html','content':content},'2026-12-14T04:00:00+00:00')
        text=' '.join(p['text'] for p in pack['pages'])
        self.assertIn('40 basis points',text)
        self.assertNotIn('insolvency',text);self.assertNotIn('liquidation',text)
        self.assertEqual(pack['html_extraction_version'],2)

    def test_buyback_and_board_outcome_are_inspected_not_discarded(self):
        for description in ('Board meeting to consider buyback.', 'Outcome of Board Meeting held today.'):
            self.assertEqual(screening.relevance({'title':'Fixture issuer','description':description}),'investigate')
        self.assertEqual(screening.relevance({'title':'Fixture issuer','description':'Board meeting schedule for routine matters'}),'filtered_administrative')
        self.assertEqual(screening.relevance({'title':'Fixture issuer','description':'Closure of Trading Window'}),'filtered_administrative')

    def test_dns_failure_is_distinct_from_access_denial(self):
        acq=object.__new__(PublicResearch)
        with patch.object(acq,'fetch',side_effect=URLError('[Errno 11001] getaddrinfo failed')):
            self.assertEqual(acq.news('nse')['failure_kind'],'dns_failure')
