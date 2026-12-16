import copy
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from server.app import app
from server.paper import Evidence, schedule
from tools.paper_fixture import bundle


class PaperPathTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = str(Path(self.folder.name) / "paper.sqlite3")
        self.environment = patch.dict(os.environ, SIGNALDESK_DEMO="0", SIGNALDESK_PAPER_FIXTURES="1",
                                      SIGNALDESK_ENGINE="0", SIGNALDESK_ENV_FILE=str(Path(self.folder.name) / "missing.env"),
                                      SIGNALDESK_WRITE_TOKEN="test-token", SIGNALDESK_DB=self.path)
        self.environment.start()
        self.client = TestClient(app)
        self.client.__enter__()
        self.headers = {"Authorization": "Bearer test-token"}

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.environment.stop()
        self.folder.cleanup()

    def post(self, payload=None):
        return self.client.post("/api/paper/import", json=payload or bundle(), headers=self.headers)

    def test_traceable_path_and_retry(self):
        first = self.post()
        self.assertEqual(first.status_code, 201, first.text)
        result = first.json()
        measured = result["jobs"]["5m"]["outcome"]
        self.assertAlmostEqual(measured["stock_return_pct"], 4)
        self.assertAlmostEqual(measured["market_return_pct"], 1)
        self.assertAlmostEqual(measured["sector_return_pct"], 2)
        self.assertAlmostEqual(measured["excess_return_pct"], 2.5)
        self.assertAlmostEqual(measured["net_excess_return_pct"], 2.3)
        self.assertEqual(measured["prices"]["stock"]["entry_open"], 100)
        self.assertEqual(sum(job["status"] == "pending" for job in result["jobs"].values()), 6)
        retry = self.post().json()
        self.assertTrue(retry["duplicate"])
        self.assertEqual(retry["id"], result["id"])
        workspace = self.client.get("/api/workspace").json()
        self.assertTrue(workspace["paper_mode"])
        self.assertTrue(workspace["fixture"])
        self.assertEqual(len(workspace["events"]), 1)
        event = workspace["events"][0]
        self.assertFalse(event["decision"]["eligible"])
        self.assertEqual(len(event["paper"]["audit"]["filing_text_sha256"]), 64)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM outcomes").fetchone()[0], 1)
            saved = json.loads(db.execute("SELECT evidence FROM paper_runs").fetchone()[0])
            self.assertIn("FICTIONAL FILING", saved["filing"]["text"])

    def test_requires_auth_and_rejects_legacy_fixture_writes(self):
        self.assertEqual(self.client.post("/api/paper/import", json=bundle()).status_code, 401)
        self.assertEqual(self.client.post("/api/events", json=bundle()["event"], headers=self.headers).status_code, 403)

    def test_conflicting_source_rolls_back(self):
        self.post()
        changed = bundle()
        changed["event"]["notes"] = "Changed"
        self.assertEqual(self.post(changed).status_code, 409)
        self.assertEqual(len(self.client.get("/api/workspace").json()["events"]), 1)

    def test_evidence_mismatch_and_future_revenue(self):
        for mutate in (
            lambda b: b["event"].update(order_value_cr=251),
            lambda b: b["evidence"]["filing"].update(excerpt="Not in document"),
            lambda b: b["evidence"]["filing"].update(url="https://nsearchives.nseindia.com.evil.example/x"),
            lambda b: b["evidence"]["revenue"].update(published_at="2026-06-02T10:00:00+05:30", retrieved_at="2026-06-02T10:00:00+05:30"),
            lambda b: b["evidence"].update(reviewed_at="2099-06-01T10:01:00+05:30"),
            lambda b: b["event"].update(verified=True),
            lambda b: b["evidence"]["prices"]["stock"].update(symbol="WRONG-EQ"),
        ):
            with self.subTest(mutate=mutate):
                candidate = bundle()
                mutate(candidate)
                self.assertEqual(self.post(candidate).status_code, 422)

    def test_missing_candles_and_unknown_adjustments_stay_pending(self):
        for missing in ("candles", "adjustment", "liquidity"):
            with self.subTest(missing=missing):
                data = bundle()
                data["event"]["source_id"] += missing
                data["evidence"]["filing"]["reference"] = data["event"]["source_id"]
                if missing == "candles":
                    data["evidence"]["prices"]["sector"]["candles"] = []
                elif missing == "adjustment":
                    data["evidence"]["prices"]["stock"]["adjustment"] = "unknown"
                else:
                    data["evidence"]["prices"]["stock"]["candles"][0]["volume"] = 0
                result = self.post(data)
                self.assertEqual(result.status_code, 201, result.text)
                self.assertEqual(result.json()["jobs"]["5m"]["status"], "pending")

    def test_pending_measurement_fills_once_and_cannot_be_overwritten(self):
        data = bundle()
        data["evidence"]["prices"]["sector"]["candles"] = []
        event_id = self.post(data).json()["id"]
        url = f"/api/paper/{event_id}/measure"
        prices = bundle()["evidence"]["prices"]
        result = self.client.post(url, json=prices, headers=self.headers)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["jobs"]["5m"]["status"], "measured")
        # A later download of unchanged prices preserves first provenance.
        newer = copy.deepcopy(prices)
        for series in newer.values():
            series["retrieved_at"] = "2026-06-01T10:12:00+05:30"
        self.assertEqual(self.client.post(url, json=newer, headers=self.headers).status_code, 200)
        newer["stock"]["candles"][0].update(close=105, high=105)
        self.assertEqual(self.client.post(url, json=newer, headers=self.headers).status_code, 409)
        self.assertEqual(self.client.post(url, json=data["evidence"]["prices"], headers=self.headers).json()["jobs"]["5m"]["status"], "measured")
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM outcomes").fetchone()[0], 1)

    def test_invalid_ohlcv_duplicates_and_incomplete_candles_rejected(self):
        for field in ("ohlc", "duplicate", "partial"):
            candidate = bundle()
            series = candidate["evidence"]["prices"]["stock"]
            if field == "ohlc":
                series["candles"][0]["high"] = 99
            elif field == "duplicate":
                series["candles"].append(series["candles"][0])
            else:
                series["retrieved_at"] = "2026-06-01T10:09:00+05:30"
            self.assertEqual(self.post(candidate).status_code, 422)

    def test_after_close_and_calendar_coverage(self):
        evidence = Evidence.model_validate(bundle()["evidence"])
        evidence.reviewed_at = datetime.fromisoformat("2026-06-05T16:00:00+05:30")
        jobs = schedule(evidence, evidence.filing.published_at)
        self.assertEqual(jobs["5m"]["entry_at"], "2026-06-08T09:15:00+05:30")
        self.assertEqual(jobs["5m"]["target_at"], "2026-06-08T09:20:00+05:30")
        self.assertEqual(jobs["1D"]["target_at"], "2026-06-09T15:30:00+05:30")
        evidence.calendar.sessions = evidence.calendar.sessions[:1]
        with self.assertRaises(ValueError):
            schedule(evidence, evidence.filing.published_at)

    def test_review_latency_is_not_hidden(self):
        evidence = Evidence.model_validate(bundle()["evidence"])
        evidence.reviewed_at = datetime.fromisoformat("2026-06-01T10:07:00+05:30")
        jobs = schedule(evidence, evidence.filing.published_at)
        self.assertEqual(jobs["5m"]["entry_at"], "2026-06-01T10:10:00+05:30")

    def test_short_calendar_cannot_fabricate_later_targets(self):
        data = bundle()
        data["evidence"]["calendar"]["sessions"] = data["evidence"]["calendar"]["sessions"][:1]
        data["evidence"]["calendar"]["coverage_end"] = "2026-06-01T15:30:00+05:30"
        result = self.post(data).json()
        self.assertIsNone(result["jobs"]["60D"]["target_at"])
        self.assertEqual(result["jobs"]["60D"]["reason"], "Calendar coverage missing")

    def test_manual_outcomes_cannot_bypass_pipeline(self):
        event_id = self.post().json()["id"]
        response = self.client.put(f"/api/events/{event_id}/outcomes", headers=self.headers,
                                  json={"horizon": "15m", "observed_at": "2026-06-01T10:30:00+05:30",
                                        "stock_return_pct": 5, "market_return_pct": 0, "sector_return_pct": 0})
        self.assertEqual(response.status_code, 409)


class WorkspaceTests(unittest.TestCase):
    def test_fixture_database_cannot_open_as_real(self):
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "db.sqlite3")
            with patch.dict(os.environ, SIGNALDESK_DEMO="0", SIGNALDESK_PAPER_FIXTURES="1", SIGNALDESK_DB=path, SIGNALDESK_ENGINE="0", SIGNALDESK_ENV_FILE=str(Path(folder) / "missing.env")):
                with TestClient(app):
                    pass
            with patch.dict(os.environ, SIGNALDESK_DEMO="0", SIGNALDESK_PAPER_FIXTURES="0", SIGNALDESK_DB=path, SIGNALDESK_ENGINE="0", SIGNALDESK_ENV_FILE=str(Path(folder) / "missing.env")):
                with self.assertRaises(RuntimeError):
                    with TestClient(app):
                        pass

    def test_original_demo_and_simulator(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.dict(os.environ, SIGNALDESK_DEMO="1", SIGNALDESK_DB=str(Path(folder) / "demo.sqlite3"), SIGNALDESK_ENGINE="0", SIGNALDESK_ENV_FILE=str(Path(folder) / "missing.env")):
                with TestClient(app) as client:
                    self.assertEqual(len(client.get("/api/workspace").json()["events"]), 8)
                    result = client.post("/api/simulate", json={"order_value_cr": 250, "annual_revenue_cr": 500,
                                                              "comparable_count": 85, "successes": 68}).json()
                    self.assertEqual(result["materiality_pct"], 50)
                    self.assertAlmostEqual(result["lower_bound_pct"], 70.28462911516961)
                    self.assertFalse(result["eligible"])

    def test_backfilled_outcome_cannot_leak_into_prior_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.dict(os.environ, SIGNALDESK_DEMO="0", SIGNALDESK_PAPER_FIXTURES="0",
                            SIGNALDESK_ENGINE="0", SIGNALDESK_ENV_FILE=str(Path(folder) / "missing.env"),
                            SIGNALDESK_WRITE_TOKEN="t", SIGNALDESK_DB=str(Path(folder) / "real.sqlite3")):
                with TestClient(app) as client:
                    headers = {"Authorization": "Bearer t"}
                    first = bundle()["event"]
                    first.update(verified=True, extraction_verified=True)
                    event_id = client.post("/api/events", headers=headers, json=first).json()["id"]
                    response = client.put(f"/api/events/{event_id}/outcomes", headers=headers,
                                          json={"horizon": "1D", "observed_at": "2026-06-02T15:30:00+05:30",
                                                "stock_return_pct": 5, "market_return_pct": 1, "sector_return_pct": 1})
                    self.assertEqual(response.status_code, 200)
                    first.update(source_id="second", published_at="2026-06-03T10:00:00+05:30")
                    client.post("/api/events", headers=headers, json=first)
                    self.assertEqual(client.get("/api/workspace").json()["events"][0]["history"]["next_day"]["count"], 0)


if __name__ == "__main__":
    unittest.main()
