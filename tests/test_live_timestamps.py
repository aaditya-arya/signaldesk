"""Timestamp policy fixtures; no network calls or financial performance claims."""
import unittest
from server.screening import live_timestamps,relevance


class LiveTimestampTests(unittest.TestCase):
    def test_date_only_never_becomes_acquisition_time(self):
        value=live_timestamps({'publication_assertion':'14 Dec 2026'},'pib','2026-12-14T04:00:00+00:00')
        self.assertIsNone(value['published_at'])
        self.assertEqual(value['timestamp_verification_status'],'date_only')
        self.assertIsNotNone(value['publication_upper_bound_at'])

    def test_document_resolves_date_only_and_keeps_modified_separate(self):
        body=b'<html><meta property="article:published_time" content="2026-12-14T09:00:00+05:30"><meta property="article:modified_time" content="2026-12-14T09:20:00+05:30"></html>'
        value=live_timestamps({'publication_assertion':'14 Dec 2026'},'pib','2026-12-14T04:00:00+00:00',body)
        self.assertEqual(value['published_at'],'2026-12-14T03:30:00+00:00')
        self.assertEqual(value['updated_at'],'2026-12-14T03:50:00+00:00')

    def test_update_only_does_not_establish_original_publication(self):
        body=b'<script type="application/ld+json">{"@type":"NewsArticle","dateModified":"2026-12-14T09:20:00+05:30"}</script>'
        value=live_timestamps({},'et_markets','2026-12-14T04:00:00+00:00',body)
        self.assertIsNone(value['published_at']);self.assertIsNotNone(value['updated_at'])

    def test_conflicting_original_times_are_held(self):
        body=b'<meta property="article:published_time" content="2026-12-13T09:00:00+05:30">'
        value=live_timestamps({'publication_assertion':'Mon, 14 Dec 2026 09:00:00 +0530'},'et_markets','2026-12-14T04:00:00+00:00',body)
        self.assertIsNone(value['published_at']);self.assertIn('timestamp_conflicts',value)

    def test_technical_tips_do_not_consume_financial_research(self):
        self.assertEqual(relevance({'title':'Three stocks showing RSI trending up'}),'filtered_technical_commentary')
        self.assertEqual(relevance({'title':'Profit falls despite revenue growth'}),'investigate')
