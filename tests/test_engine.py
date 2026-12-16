import contextlib
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from server.config import load_environment
from server.engine import Engine, telegram_check
from server.engine_store import artifact, candle_rows, connect, get_state, initialize, put_state, save_candles
from server.extraction import business_order, entity_role, extract, parse_feed
from server.learning import features, fit_logistic, metrics, raw_score, sigmoid, update_model

NOW = datetime.fromisoformat("2026-12-08T20:30:00+05:30")


def rss(title="Larsen &amp; Toubro Limited", description="Bagging/Receiving of orders/contracts", published="08-Dec-2026 09:42:00"):
    return f'<rss><channel><item><title>{title}</title><description>{description}</description><link>https://nsearchives.nseindia.in/corporate/LT.pdf</link><pubDate>{published}</pubDate></item></channel></rss>'.encode()


class ExtractionTests(unittest.TestCase):
    def test_official_naive_feed_time_is_explicitly_interpreted_in_ist(self):
        rows = parse_feed(rss(), "nse_rss", NOW, ["LT"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["published_at"], "2026-12-08T04:12:00+00:00")
        self.assertEqual(rows[0]["entity_role"], "issuer_candidate")
        self.assertFalse(rows[0]["source_verified"])

    def test_media_naive_future_and_unsafe_feed_are_rejected(self):
        self.assertEqual(parse_feed(rss(), "media_rss", NOW, ["LT"]), [])
        self.assertEqual(parse_feed(rss(published="09-Dec-2026 09:42:00"), "nse_rss", NOW, ["LT"]), [])
        with self.assertRaises(ValueError):
            parse_feed(b'<!DOCTYPE foo><rss/>', "nse_rss", NOW, ["LT"])

    def test_no_silent_250_item_truncation(self):
        irrelevant = rss(title="Other company").decode().split('<channel>')[1].split('</channel>')[0]
        relevant = rss().decode().split('<channel>')[1].split('</channel>')[0]
        data = ('<rss><channel>' + irrelevant * 300 + relevant + '</channel></rss>').encode()
        self.assertEqual(len(parse_feed(data, "nse_rss", NOW, ["LT"])), 1)

    def test_regulatory_orders_are_not_business_wins(self):
        self.assertFalse(business_order("The exchange, in order to ensure investors have information"))
        self.assertFalse(business_order("Action taken or orders passed by EPFO"))
        self.assertFalse(business_order("Court order concerning contract penalty"))
        self.assertTrue(business_order("Company wins a purchase order"))

    def test_customer_is_not_assumed_to_be_beneficiary(self):
        self.assertEqual(entity_role("Dilip Buildcon wins contract from NBCC", "NBCC"), "awarding_customer_candidate")
        self.assertEqual(entity_role("Dilip Buildcon rises on NBCC order", "NBCC"), "mentioned_entity_unverified")
        self.assertEqual(entity_role("NBCC bags Rs 100 crore order", "NBCC"), "beneficiary_candidate")

    def test_units_currency_and_contract_status_remain_candidates(self):
        result = extract("NBCC wins a Rs 579-crore contract in 24 months")
        self.assertEqual(result["amount_candidates"][0]["value_cr"], 579)
        self.assertEqual(result["duration_months"], 24)
        self.assertFalse(result["facts_verified"])
        self.assertEqual(extract("Received INR 20 lakh work order")["amount_candidates"][0]["value_cr"], .2)
        self.assertIsNone(extract("Received USD 20 million contract")["amount_candidates"][0]["value_cr"])
        self.assertEqual(extract("Lowest bidder L1 for Rs 100 crore contract")["contract_status"], "unconfirmed")
        self.assertEqual(extract("Signed MoU for Rs 100 crore contract")["contract_status"], "mou")


class StoreAndWorkerTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = str(Path(self.folder.name) / "engine.sqlite3")
        initialize(self.path)

    def tearDown(self):
        self.folder.cleanup()

    def test_candle_retries_revisions_and_partial_bars(self):
        rows = [["2026-12-08T09:15:00+05:30", 100, 102, 99, 101, 10]]
        self.assertEqual(save_candles(self.path, "LT-EQ", "FIVE_MINUTE", rows, NOW), 1)
        self.assertEqual(save_candles(self.path, "LT-EQ", "FIVE_MINUTE", rows, NOW), 0)
        self.assertEqual(len(candle_rows(self.path, "LT-EQ")), 1)
        rows[0][4] = 102
        save_candles(self.path, "LT-EQ", "FIVE_MINUTE", rows, NOW)
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM engine_price_revisions").fetchone()[0], 1)
        self.assertEqual(save_candles(self.path, "LT-EQ", "FIVE_MINUTE", [["2026-12-08T20:30:00+05:30", 100, 102, 99, 101, 10]], NOW), 0)

    def test_invalid_batch_is_atomic_and_artifacts_deduplicate(self):
        with self.assertRaises(ValueError):
            save_candles(self.path, "LT-EQ", "FIVE_MINUTE", [["2026-12-08T09:15:00+05:30", 100, 99, 99, 101, 10]], NOW)
        self.assertEqual(candle_rows(self.path, "LT-EQ"), [])
        self.assertEqual(artifact(self.path, "feed", b"abc", "text/plain"), artifact(self.path, "feed", b"abc", "text/plain"))
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM engine_artifacts").fetchone()[0], 1)

    def test_feed_is_idempotent_and_backoff_is_persistent(self):
        engine = Engine(SimpleNamespace(state=SimpleNamespace(database=self.path)))
        engine.universe = ["LT"]
        with patch("server.engine.fetch_bytes", return_value=rss()), patch("server.engine.utcnow", return_value=NOW):
            engine.ingest_feed("nse_rss", "https://nsearchives.nseindia.com/feed.xml")
            put_state(self.path, "source:nse_rss", {})
            engine.ingest_feed("nse_rss", "https://nsearchives.nseindia.com/feed.xml")
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM engine_filings").fetchone()[0], 1)
        put_state(self.path, "source:nse_rss", {})
        with patch("server.engine.fetch_bytes", side_effect=RuntimeError("Network unavailable")):
            engine.ingest_feed("nse_rss", "https://nsearchives.nseindia.com/feed.xml")
        self.assertEqual(get_state(self.path, "source:nse_rss")["status"], "backoff")
        self.assertFalse(engine.due("nse_rss"))

    def test_only_one_collector_owns_the_local_database(self):
        first = Engine(SimpleNamespace(state=SimpleNamespace(database=self.path)))
        second = Engine(SimpleNamespace(state=SimpleNamespace(database=self.path)))
        first.runtime = second.runtime = Path(self.folder.name)
        first.run = lambda: first.stop_event.wait(2)
        try:
            first.start()
            second.start()
            self.assertIsNotNone(first.thread)
            self.assertIsNone(second.thread)
        finally:
            first.stop()
            if first.lock_handle:
                first.lock_handle.close()

    def test_no_data_cannot_create_a_trained_model(self):
        with connect(self.path) as db:
            db.executescript('CREATE TABLE events(id INTEGER,published_at TEXT,payload TEXT,available_at TEXT); CREATE TABLE outcomes(event_id INTEGER,horizon TEXT,payload TEXT,available_at TEXT);')
        update_model(self.path)
        state = get_state(self.path, "learner")
        self.assertEqual(state["eligible_labels"], 0)
        self.assertFalse(state["probability_available"])
        self.assertNotIn("model", state)

    def test_chronological_training_purges_labels_unavailable_at_split(self):
        rows = []
        for day in range(30):
            feature_time = datetime(2026, 6, 1, 10, tzinfo=timezone.utc) + timedelta(days=day)
            for index in range(4):
                rows.append({"x": [float(index % 2)], "y": index % 2, "feature_time": feature_time.isoformat(),
                             "label_available": (feature_time + timedelta(days=1)).isoformat(), "day": feature_time.date().isoformat()})
        with patch("server.learning.training_rows", return_value=rows):
            update_model(self.path)
        state = get_state(self.path, "learner")
        self.assertEqual(state["status"], "candidate_requires_validation")
        self.assertEqual(state["partitions"], {"train": 68, "calibration": 20, "test": 24})
        self.assertFalse(state["probability_available"])
        for row in rows:
            row["label_available"] = "2026-12-08T10:00:00+00:00"
        with patch("server.learning.training_rows", return_value=rows):
            update_model(self.path)
        self.assertEqual(get_state(self.path, "learner")["status"], "waiting_for_verified_outcomes")

    def test_document_intake_saves_text_evidence_and_is_idempotent(self):
        engine = Engine(SimpleNamespace(state=SimpleNamespace(database=self.path)))
        engine.inbox = Path(self.folder.name) / "inbox"
        engine.inbox.mkdir()
        (engine.inbox / "filing.txt").write_text("Company wins INR 250 crore contract in 12 months", encoding="utf-8")
        engine.ingest_documents()
        engine.ingest_documents()
        with connect(self.path) as db:
            rows = db.execute("SELECT * FROM engine_documents").fetchall()
            self.assertEqual(len(rows), 1)
            self.assertIn("INR 250", rows[0]["text"])
            self.assertEqual(json.loads(rows[0]["extraction"])["amount_candidates"][0]["value_cr"], 250)

    def test_raw_reactions_do_not_shift_a_missing_entry_to_a_later_bar(self):
        engine = Engine(SimpleNamespace(state=SimpleNamespace(database=self.path)))
        engine.universe = ["LT"]
        with patch("server.engine.fetch_bytes", return_value=rss(published="08-Dec-2026 09:15:00")), patch("server.engine.utcnow", return_value=NOW):
            engine.ingest_feed("nse_rss", "https://nsearchives.nseindia.com/feed.xml")
        for symbol in ("LT-EQ", engine.market, engine.sector):
            save_candles(self.path, symbol, "FIVE_MINUTE", [["2026-12-08T09:25:00+05:30", 100, 101, 100, 101, 10]], NOW)
        engine.measure_research()
        with connect(self.path) as db:
            jobs = json.loads(db.execute("SELECT reactions FROM engine_filings").fetchone()[0])
            self.assertEqual(jobs["5m"]["status"], "pending")
        for symbol in ("LT-EQ", engine.market, engine.sector):
            save_candles(self.path, symbol, "FIVE_MINUTE", [["2026-12-08T09:20:00+05:30", 100, 101, 100, 101, 10]], NOW)
        engine.measure_research()
        with connect(self.path) as db:
            jobs = json.loads(db.execute("SELECT reactions FROM engine_filings").fetchone()[0])
            self.assertEqual(jobs["5m"]["status"], "raw_unadjusted")
            self.assertEqual(datetime.fromisoformat(jobs["5m"]["entry_at"]).astimezone(timezone.utc).hour, 3)


class ConfigAndLearningTests(unittest.TestCase):
    def test_env_values_are_not_shell_evaluated_or_unexpected_keys_loaded(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / ".env"
            path.write_text('ANGEL_API_KEY="literal$(not-executed)" # comment\nTELEGRAM_CHAT_ID=123 # inline\nUNRELATED_SETTING=ignored\n', encoding="utf-8")
            with patch.dict(os.environ, {}, clear=True):
                load_environment(path)
                self.assertEqual(os.environ["ANGEL_API_KEY"], "literal$(not-executed)")
                self.assertEqual(os.environ["TELEGRAM_CHAT_ID"], "123")
                self.assertNotIn("UNRELATED_SETTING", os.environ)
                load_environment(path)

    def test_telegram_verification_uses_no_send_method_and_hides_failures(self):
        response = contextlib.nullcontext()
        with patch.dict(os.environ, TELEGRAM_BOT_TOKEN="private-test-token", TELEGRAM_CHAT_ID="private-test-chat"), \
             patch("server.engine.urlopen", side_effect=RuntimeError("private-test-token")):
            status = telegram_check()
            self.assertNotIn("private-test", json.dumps(status))
            self.assertEqual(status["delivery"], "paper")

    def test_supervised_baseline_fits_and_reports_brier(self):
        x = [[-2], [-1.5], [-1], [1], [1.5], [2]]
        y = [0, 0, 0, 1, 1, 1]
        model = fit_logistic(x, y, iterations=400)
        probabilities = [sigmoid(raw_score(model, row)) for row in x]
        self.assertLess(metrics(probabilities, y)["brier_score"], .05)
        self.assertLess(probabilities[0], probabilities[-1])


if __name__ == "__main__":
    unittest.main()
