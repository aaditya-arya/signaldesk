"""Deterministic fictional evidence and prices, isolated from real-data workspaces."""
from datetime import datetime, timedelta


def bundle():
    sessions = []
    stamp = datetime.fromisoformat("2026-06-01T09:15:00+05:30")
    # This is a synthetic calendar for the fixture, not an NSE holiday calendar.
    while len(sessions) < 65:
        if stamp.weekday() < 5:
            sessions.append({"opens_at": stamp.isoformat(), "closes_at": stamp.replace(hour=15, minute=30).isoformat()})
        stamp += timedelta(days=1)
    filing_url = "https://nsearchives.nseindia.com/corporate/SIGNALDESK_FICTIONAL_ORDER.txt"
    revenue_url = "https://nsearchives.nseindia.com/corporate/SIGNALDESK_FICTIONAL_REVENUE.txt"
    filing_excerpt = "Confirmed domestic order win: INR 250 crore."
    revenue_excerpt = "Standalone annual revenue from operations for FY2025-26: INR 500 crore."
    prices = {}
    for role, symbol, token, opening, closing in (
        ("stock", "FIXTURE-EQ", "fixture-stock", 100, 104),
        ("market", "Fixture Market", "fixture-market", 200, 202),
        ("sector", "Fixture Sector", "fixture-sector", 300, 306),
    ):
        prices[role] = {"symbol": symbol, "token": token, "exchange": "NSE", "provider": "fixture",
                        "retrieved_at": "2026-06-01T10:11:00+05:30",
                        "adjustment": "no_actions_in_window", "adjustment_source": "FICTIONAL: synthetic prices without corporate actions",
                        "adjustment_reviewed_by": "Fixture generator", "adjustment_start": sessions[0]["opens_at"],
                        "adjustment_end": sessions[-1]["closes_at"],
                        "candles": [{"timestamp": "2026-06-01T10:05:00+05:30", "open": opening,
                                     "high": closing, "low": opening, "close": closing, "volume": 10000 if role == "stock" else 0}]}
    return {"event": {"source_id": "SIGNALDESK-FIXTURE-001", "company": "Fictional Engineering Ltd (fixture)",
                      "ticker": "FIXTURE", "exchange": "NSE", "sector": "Infrastructure",
                      "kind": "win", "published_at": "2026-06-01T10:00:00+05:30", "order_value_cr": 250,
                      "annual_revenue_cr": 500, "duration_months": 12, "contract_status": "confirmed",
                      "verified": False, "extraction_verified": False, "priced_in": None,
                      "source_url": filing_url,
                      "notes": "FICTIONAL PIPELINE FIXTURE. URLs are illustrative and must not be fetched. All text, calendar sessions and prices are synthetic. Paper alerts only."},
            "evidence": {"mode": "fixture", "permission_reference": "Synthetic local fixture; no exchange network access",
                         "filing": {"url": filing_url, "reference": "SIGNALDESK-FIXTURE-001",
                                    "text": "FICTIONAL FILING\n" + filing_excerpt, "excerpt": filing_excerpt,
                                    "published_at": "2026-06-01T10:00:00+05:30", "retrieved_at": "2026-06-01T10:00:30+05:30"},
                         "revenue": {"url": revenue_url, "reference": "FICTIONAL-FY2026",
                                     "text": "FICTIONAL ANNUAL REPORT\n" + revenue_excerpt, "excerpt": revenue_excerpt,
                                     "published_at": "2026-05-25T18:00:00+05:30", "retrieved_at": "2026-05-25T18:01:00+05:30"},
                         "revenue_period_end": "2026-03-31T23:59:59+05:30", "revenue_basis": "standalone",
                         "reviewer": "Fixture generator", "reviewed_at": "2026-06-01T10:01:00+05:30",
                         "calendar": {"source": "FICTIONAL weekday-only sessions, not an exchange calendar",
                                      "reviewed_by": "Fixture generator", "coverage_start": "2026-06-01T00:00:00+05:30",
                                      "coverage_end": sessions[-1]["closes_at"], "sessions": sessions},
                         "execution_delay_seconds": 60, "round_trip_cost_bps": 20, "prices": prices}}
