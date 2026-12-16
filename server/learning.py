"""Small supervised baseline with chronological calibration and untouched test data.

Only verified real paper outcomes qualify. Media/raw reactions and demo rows are
excluded. Readiness is a data requirement, never an invitation to invent labels.
"""
import json
import math
from datetime import datetime, timezone

from .engine_store import connect, get_state, put_state, stamp

FEATURES = ("log_materiality", "log_order_cr", "duration_years", "duration_missing", "cancellation",
            "pre_return", "pre_return_missing", "priced_in", "priced_in_unknown")


def features(event):
    duration, momentum = event.get("duration_months"), event.get("pre_event_return_pct")
    return [math.log1p(event["order_value_cr"] / event["annual_revenue_cr"]), math.log1p(event["order_value_cr"]),
            (duration or 0) / 12, float(duration is None), float(event["kind"] == "cancellation"),
            momentum or 0, float(momentum is None), float(event.get("priced_in") is True), float(event.get("priced_in") is None)]


def sigmoid(value):
    return 1 / (1 + math.exp(-max(-30, min(30, value))))


def fit_logistic(rows, labels, *, iterations=1000):
    width = len(rows[0])
    means = [sum(row[j] for row in rows) / len(rows) for j in range(width)]
    scales = [max(1e-6, math.sqrt(sum((row[j] - means[j]) ** 2 for row in rows) / len(rows))) for j in range(width)]
    normalized = [[1] + [(row[j] - means[j]) / scales[j] for j in range(width)] for row in rows]
    weights = [0.] * (width + 1)
    for _ in range(iterations):
        gradient = [0.] * len(weights)
        for row, label in zip(normalized, labels):
            error = sigmoid(sum(w * v for w, v in zip(weights, row))) - label
            for j, value in enumerate(row):
                gradient[j] += error * value / len(rows)
        weights = [w - .08 * (g + (.02 * w if j else 0)) for j, (w, g) in enumerate(zip(weights, gradient))]
    return {"weights": weights, "means": means, "scales": scales}


def raw_score(model, row):
    normalized = [1] + [(v - mean) / scale for v, mean, scale in zip(row, model["means"], model["scales"])]
    return sum(w * v for w, v in zip(model["weights"], normalized))


def metrics(probabilities, labels):
    brier = sum((p - y) ** 2 for p, y in zip(probabilities, labels)) / len(labels)
    bins = []
    for index in range(5):
        selected = [(p, y) for p, y in zip(probabilities, labels) if index / 5 <= p < (index + 1) / 5 or index == 4 and p == 1]
        if selected:
            bins.append({"count": len(selected), "mean_probability": sum(p for p, _ in selected) / len(selected),
                         "observed_rate": sum(y for _, y in selected) / len(selected)})
    return {"brier_score": brier, "calibration_bins": bins}


def training_rows(path):
    result = []
    with connect(path) as db:
        rows = db.execute("""SELECT e.published_at,e.payload AS event,e.available_at AS facts_available,
                             o.payload AS outcome,o.available_at AS label_available
                             FROM events e JOIN outcomes o ON o.event_id=e.id
                             WHERE o.horizon='1D' ORDER BY e.published_at,e.id""").fetchall()
    for row in rows:
        event, outcome = json.loads(row["event"]), json.loads(row["outcome"])
        if not event.get("verified") or not event.get("extraction_verified") or outcome.get("measurement_mode") != "real":
            continue
        if set(outcome.get("prices", {})) != {"stock", "market", "sector"} or any(p.get("provider") != "smartapi" for p in outcome["prices"].values()):
            continue
        # A late-reconstructed feature vector is not a contemporaneous forecast input.
        if row["facts_available"] > row["published_at"]:
            # Operational input is actually available at ingestion/review time.
            feature_time = row["facts_available"]
        else:
            feature_time = row["published_at"]
        if datetime.fromisoformat(feature_time) >= datetime.fromisoformat(outcome["observed_at"]):
            continue
        direction = 1 if event["kind"] == "win" else -1
        net = direction * outcome["excess_return_pct"] - outcome.get("round_trip_cost_bps", 20) / 100
        result.append({"x": features(event), "y": int(net > 0), "feature_time": feature_time,
                       "label_available": row["label_available"], "day": feature_time[:10]})
    return sorted(result, key=lambda row: row["feature_time"])


def update_model(path):
    rows = training_rows(path)
    state = {"status": "waiting_for_verified_outcomes", "eligible_labels": len(rows), "minimum_labels": 120,
             "feature_names": FEATURES, "checked_at": stamp(), "probability_available": False,
             "reason": "Requires 120 verified real 1D outcomes, 20 acquisition days, and chronological train/calibration/test coverage"}
    days = sorted({r["day"] for r in rows})
    if len(rows) < 120 or len(days) < 20:
        put_state(path, "learner", state)
        return
    cutoff1, cutoff2 = days[int(len(days) * .6)], days[int(len(days) * .8)]
    train = [r for r in rows if r["day"] < cutoff1 and r["label_available"][:10] < cutoff1]
    calibration = [r for r in rows if cutoff1 <= r["day"] < cutoff2 and r["label_available"][:10] < cutoff2]
    test = [r for r in rows if r["day"] >= cutoff2]
    if any(len(group) < minimum or len({r["y"] for r in group}) != 2 for group, minimum in ((train, 50), (calibration, 20), (test, 20))):
        state["reason"] = "Chronological purging leaves insufficient examples or both outcome classes in each partition"
        put_state(path, "learner", state)
        return
    version = (len(rows), max(r["label_available"] for r in rows))
    previous = get_state(path, "learner", {})
    if previous.get("data_version") == list(version):
        return
    model = fit_logistic([r["x"] for r in train], [r["y"] for r in train])
    calibrator = fit_logistic([[raw_score(model, r["x"]) ] for r in calibration], [r["y"] for r in calibration])
    probabilities = [sigmoid(raw_score(calibrator, [raw_score(model, r["x"])])) for r in test]
    baseline_rate = sum(r["y"] for r in train) / len(train)
    assessment = metrics(probabilities, [r["y"] for r in test])
    baseline = metrics([baseline_rate] * len(test), [r["y"] for r in test])
    # Even a better Brier score is a candidate for review, not a validated alert policy.
    put_state(path, "learner", {**state, "status": "candidate_requires_validation", "reason": "Chronological candidate trained; independent validation required before predictions or alerts",
                               "data_version": version, "model": model, "calibrator": calibrator,
                               "partitions": {"train": len(train), "calibration": len(calibration), "test": len(test)},
                               "test_metrics": assessment, "baseline_metrics": baseline,
                               "improves_brier": assessment["brier_score"] < baseline["brier_score"]})
