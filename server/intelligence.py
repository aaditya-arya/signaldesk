from math import sqrt
from statistics import median

HORIZONS = ("5m", "15m", "1h", "1D", "5D", "20D", "60D")


def wilson_lower_bound(successes: int, count: int) -> float | None:
    if not count:
        return None
    rate = successes / count
    z = 1.959963984540054
    denominator = 1 + z ** 2 / count
    midpoint = rate + z ** 2 / (2 * count)
    margin = z * sqrt(rate * (1 - rate) / count + z ** 2 / (4 * count ** 2))
    return max(0, 100 * (midpoint - margin) / denominator)


def alert_decision(
    *,
    materiality: float,
    comparable_count: int,
    successes: int,
    verified: bool,
    extraction_verified: bool,
    priced_in: bool | None,
    actionable: bool,
    minimum_materiality: float,
    minimum_comparables: int,
    minimum_success: float,
) -> dict:
    lower_bound = wilson_lower_bound(successes, comparable_count)
    checks = [
        (verified, "Official source verification is pending."),
        (extraction_verified, "The financial details still need verification."),
        (actionable, "A confirmed order or cancellation is required."),
        (materiality >= minimum_materiality, "The event is below the materiality threshold."),
        (priced_in is False, "The event may already be priced in." if priced_in else "Market expectations are unverified."),
        (comparable_count >= minimum_comparables, "There are too few comparable events."),
        (lower_bound is not None and lower_bound >= minimum_success, "The historical lower bound is below the threshold."),
    ]
    reasons = [reason for passed, reason in checks if not passed]
    return {
        "eligible": not reasons,
        "materiality_pct": materiality,
        "lower_bound_pct": lower_bound,
        "reasons": reasons,
    }


def summarize_history(cohort: list[dict], kind: str) -> dict:
    summaries = []
    for horizon in HORIZONS:
        values = [event[horizon] for event in cohort if horizon in event]
        direction = 1 if kind == "win" else -1
        successes = sum(value * direction > 0 for value in values)
        summaries.append({
            "horizon": horizon,
            "count": len(values),
            "successes": successes,
            "median": round(median(values), 2) if values else None,
        })
    return {"series": summaries, "next_day": next(item for item in summaries if item["horizon"] == "1D")}


def excess_return(stock: float, market: float, sector: float) -> float:
    return stock - (market / 2 + sector / 2)
