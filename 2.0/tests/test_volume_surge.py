"""Unit tests for DriftWatch 2.0 abnormal volume-rise & accumulation scanner."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from driftwatch.volume_surge import score_window


def _bar(day, px, vol, prev=None, hi=None, lo=None):
    prev = px if prev is None else prev
    return {
        "date": f"2026-12-{day:02d}",
        "isin": "INE000A01018",
        "name": "Test Corp",
        "open": prev,
        "high": hi if hi is not None else max(px, prev) * 1.01,
        "low": lo if lo is not None else min(px, prev) * 0.99,
        "close": px,
        "prev_close": prev,
        "volume": vol,
        "turnover_cr": (px * vol) / 1e7,
        "trades": 1000,
    }


def test_detects_accumulation_and_excludes_unadjusted_split():
    universe = {
        "ACCUM": {"ticker": "ACCUM", "symbol": "ACCUM-EQ", "series": "EQ", "chart_symbol": "NSE:ACCUM", "market_cap_crore": 1200.0, "cap_category": "Small Cap"},
        "FLAT": {"ticker": "FLAT", "symbol": "FLAT-EQ", "series": "EQ", "chart_symbol": "NSE:FLAT", "market_cap_crore": 500000.0, "cap_category": "Large Cap"},
        "SPLIT": {"ticker": "SPLIT", "symbol": "SPLIT-EQ", "series": "EQ", "chart_symbol": "NSE:SPLIT", "market_cap_crore": 900.0, "cap_category": "Small Cap"},
    }
    # 20 baseline bars + 5 recent bars (enough for both 5d & 14d RVOL)
    accum_bars = [_bar(i % 28 + 1, 100.0, 50_000, 100.0) for i in range(20)] + [
        _bar(21, 101.5, 140_000, 100.0, hi=101.8, lo=99.8),
        _bar(22, 103.0, 180_000, 101.5, hi=103.2, lo=101.2),
        _bar(23, 104.8, 220_000, 103.0, hi=105.0, lo=102.8),
        _bar(24, 106.2, 260_000, 104.8, hi=106.5, lo=104.5),
        _bar(25, 108.5, 320_000, 106.2, hi=108.8, lo=106.0),
    ]
    # Mega-cap with huge absolute volume but ZERO abnormal rise (1.0x baseline) must NOT trigger!
    flat_bars = [_bar(i % 28 + 1, 3000.0, 5_000_000, 3000.0) for i in range(25)]
    # Unadjusted 5:1 stock split (-78% overnight drop + 5x share count) must be excluded!
    split_bars = [_bar(i % 28 + 1, 500.0, 40_000, 500.0) for i in range(22)] + [
        _bar(23, 105.0, 250_000, 500.0),
        _bar(24, 104.0, 260_000, 105.0),
        _bar(25, 106.0, 240_000, 104.0),
    ]

    res = score_window({"ACCUM": accum_bars, "FLAT": flat_bars, "SPLIT": split_bars}, universe, window=5)
    tickers = [x["ticker"] for x in res["items"]]
    assert tickers == ["ACCUM"], f"Expected only ACCUM, got {tickers}"
    assert res["excluded_corporate_action_count"] == 1
    top = res["items"][0]
    assert top["pattern"] == "accumulation_up"
    assert top["rvol_5d"] > 4.0 and top["rvol_14d"] > 1.5
    assert top["consecutive_high_vol_sessions"] == 5
    assert top["volume_acceleration"] > 1.2
    assert top["trend_consistency"] > 0.8
    assert 0.0 < top["technical_signal_strength"] <= 1.0
