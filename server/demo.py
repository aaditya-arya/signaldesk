from datetime import datetime, time, timedelta, timezone

from .intelligence import HORIZONS, excess_return, summarize_history

DEMO_DATE = "2026-12-08"

PEERS = [
    {"company": "Apex Infraworks", "value_cr": 180, "annual_revenue_cr": 490, "duration_months": 18},
    {"company": "Vector Projects", "value_cr": 320, "annual_revenue_cr": 860, "duration_months": 24},
    {"company": "Meridian Engineering", "value_cr": 240, "annual_revenue_cr": 770, "duration_months": 24},
    {"company": "Cedar Infrastructure", "value_cr": 120, "annual_revenue_cr": 530, "duration_months": 12},
]

# Fixed fictional filings. Values and return histories are deterministic.
CASES = [
    ("XYZENG", "XYZ Engineering", "Infrastructure", "NSE", "win", 250, 480, "10:42", 18, "confirmed", True, True, False, 124, 103, [0.7, 1.45, 1.15, 3.8, 3.5, 4.75, 5.35], 2.4),
    ("KAVRAIL", "Kaveri Rail Systems", "Railways", "BSE", "win", 185, 630, "10:18", 24, "confirmed", True, True, False, 54, 39, [0.2, 0.8, 1, 1.9, 2.25, 1.6, 2.4], 9.3),
    ("ARVPOWER", "Arvind Power Systems", "Power equipment", "NSE", "cancellation", 84, 410, "09:54", 12, "cancelled", True, True, False, 91, 77, [-0.4, -0.65, -1.2, -2.5, -2.9, -3.1, -2.2], -2.1),
    ("SARLOG", "Saraswati Logistics", "Logistics", "BSE", "win", 62, 1_240, "09:31", 36, "confirmed", True, True, False, 37, 21, [0.1, 0.4, 0.5, 0.7, 0.6, 0.85, 0.55], 3.8),
    ("NAVYARD", "Navrang Shipyards", "Shipbuilding", "NSE", "win", 120, 360, "15:26", 30, "mou", True, False, None, 12, 10, [0.1, 0.2, 0.5, 1.2, 0.4, 0.6, 0.9], 12.5),
    ("SUNCOMP", "Sundar Components", "Auto components", "BSE", "cancellation", 34, 860, "14:12", 10, "cancelled", True, True, False, 42, 24, [-0.1, -0.2, -0.3, -0.5, -0.25, -0.8, -0.75], 0.8),
    ("VEDCOM", "Vedanta Controls", "Industrial controls", "NSE", "win", 145, 1_140, "12:18", 15, "confirmed", True, True, True, 36, 25, [0.16, 0.3, 0.5, 1.1, 1.3, 1.9, 2.1], 20.3),
    ("NARMAT", "Narmada Materials", "Building materials", "BSE", "win", 97, 810, "11:03", 12, "confirmed", False, False, None, 0, 0, [], 4.1),
]


def seed_events() -> list[tuple[dict, dict]]:
    items = []
    for index, case in enumerate(CASES):
        (ticker, company, sector, exchange, kind, value, revenue, time, duration,
         status, verified, extracted, priced_in, count, successes, medians, run_up) = case
        day = DEMO_DATE if index < 4 else "2026-12-07" if index < 6 else "2026-12-04"
        event = {
            "source_id": f"DEMO-{index + 1:03}",
            "company": company,
            "ticker": ticker,
            "exchange": exchange,
            "sector": sector,
            "kind": kind,
            "published_at": f"{day}T{time}:00+05:30",
            "order_value_cr": value,
            "annual_revenue_cr": revenue,
            "duration_months": duration,
            "contract_status": status,
            "verified": verified,
            "extraction_verified": extracted,
            "priced_in": priced_in,
            "pre_event_return_pct": run_up,
            "source_url": None,
            "peers": PEERS if index == 0 else [],
            "notes": (
                "The filing describes an engineering and procurement contract with an 18-month execution window. "
                "Execution capacity and contract margins remain unverified."
                if index == 0 else
                "The sample filing records a cancelled supply contract." if kind == "cancellation" else
                "The filing describes a memorandum of understanding. A definitive contract is pending."
                if status == "mou" else
                "The sample announcement records the disclosed order amount and execution window."
            ),
        }
        cohort = []
        direction = 1 if kind == "win" else -1
        for sample in range(count):
            if sample < successes:
                offset = (sample - (successes - count / 2 - 0.5)) / max(successes, 1)
                offsets = [direction * offset * min(abs(value) * 0.65, 1.85) for value in medians]
                cohort.append({horizon: round(value + offset, 4) for horizon, value, offset in zip(HORIZONS, medians, offsets)})
            else:
                cohort.append({horizon: -direction * (0.1 + sample % 14 / 10) for horizon in HORIZONS})
        items.append((event, summarize_history(cohort, kind)))
    return items


def next_weekday(timestamp: datetime) -> datetime:
    next_day = timestamp + timedelta(days=1)
    while next_day.weekday() >= 5:
        next_day += timedelta(days=1)
    return next_day


def seed_outcomes(event: dict, count: int) -> dict:
    published = datetime.fromisoformat(event["published_at"])
    session_close = published.replace(hour=15, minute=30)
    observation_times = []
    for minutes in (5, 15, 60):
        observed = published + timedelta(minutes=minutes)
        if observed > session_close:
            next_open = datetime.combine(next_weekday(published).date(), time(9, 15), published.tzinfo)
            observed = next_open + (observed - session_close)
        observation_times.append(observed)
    observation_times.append(next_weekday(published))
    direction = 1 if event["kind"] == "win" else -1
    outcomes = {}
    for index, (horizon, observed) in enumerate(zip(HORIZONS[:count], observation_times)):
        stock = direction * (0.55 + index * 0.44)
        market, sector = 0.1, 0.18
        outcomes[horizon] = {
            "stock_return_pct": round(stock, 2),
            "market_return_pct": market,
            "sector_return_pct": sector,
            "excess_return_pct": round(excess_return(stock, market, sector), 2),
            "observed_at": observed.astimezone(timezone.utc).isoformat(),
        }
    return outcomes
