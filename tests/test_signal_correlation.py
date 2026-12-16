"""Tests for independent SignalDesk + DriftWatch 2.0 correlation & non-blocking guarantees."""
import json
import tempfile
import unittest
from pathlib import Path

from server import signal_correlation as sc


class SignalCorrelationTests(unittest.TestCase):
    def test_five_situations_independent_and_combined(self):
        # 1. Major contract win, price hasn't moved -> Independent Fundamental Alert
        ag, cls, coh = sc.classify_correlation(
            fundamental_sig=0.87, fundamental_dir="bullish",
            technical_strength=0.18, technical_dir="coiling",
        )
        self.assertEqual((ag, cls, coh), ("fundamental_only", "independent_fundamental_alert", "fundamental_alone"))

        # 2. Unexplained rally / abnormal volume, no established catalyst -> Independent Technical Alert
        ag, cls, coh = sc.classify_correlation(
            fundamental_sig=None, fundamental_dir=None,
            technical_strength=0.94, technical_dir="bullish",
        )
        self.assertEqual((ag, cls, coh), ("technical_only", "independent_technical_alert", "technical_alone"))

        # 3. Significant news + bullish drift -> Combined High-Priority Intelligence
        ag, cls, coh = sc.classify_correlation(
            fundamental_sig=0.89, fundamental_dir="bullish",
            technical_strength=0.91, technical_dir="bullish",
        )
        self.assertEqual((ag, cls, coh), ("agree_bullish", "combined_high_priority_alert", "both_agree"))

        # 4. Positive news + continuous selling -> Conflicting-Signal Alert (never inflates confidence!)
        ag, cls, coh = sc.classify_correlation(
            fundamental_sig=0.85, fundamental_dir="bullish",
            technical_strength=0.82, technical_dir="bearish",
        )
        self.assertEqual((ag, cls, coh), ("conflict", "conflicting_signal_alert", "both_disagree"))

        # 5. Neither signal -> No Alert
        ag, cls, coh = sc.classify_correlation(
            fundamental_sig=0.20, fundamental_dir="undetermined",
            technical_strength=0.25, technical_dir="coiling",
        )
        self.assertEqual((ag, cls, coh), ("none", "no_alert", "none"))

    def test_enrichment_never_blocks_when_driftwatch_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "does-not-exist.json"
            self.assertIsNone(sc.enrich_fundamental_alert("INE002A01018", "RELIANCE", "bullish", dw_latest=missing))

    def test_enrichment_flags_conflict_without_suppressing(self):
        with tempfile.TemporaryDirectory() as tmp:
            dw = Path(tmp) / "latest.json"
            dw.write_text(json.dumps({
                "generated_at": "2026-12-16T08:00:00+00:00",
                "windows": {"5": {"items": [{
                    "ticker": "TESTCO",
                    "isin": "INE123A01011",
                    "name": "Test Co",
                    "technical_signal_strength": 0.88,
                    "direction": "bearish",
                    "pattern": "distribution_down",
                    "rvol_5d": 4.2,
                    "latest_rvol": 5.1,
                    "price_drift_pct": -6.5,
                }]}},
            }), encoding="utf-8")
            enr = sc.enrich_fundamental_alert("INE123A01011", "TESTCO", "bullish", dw_latest=dw)
            self.assertIsNotNone(enr)
            self.assertEqual(enr["combined_agreement"], "conflict")
            self.assertTrue(enr["conflict_warning"])


if __name__ == "__main__":
    unittest.main()
