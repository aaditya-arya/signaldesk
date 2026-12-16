"""Chronological research evaluation. Empty or unverified data means abstention."""
import json
import math
from collections import Counter
from datetime import datetime
from pathlib import Path

from . import research_store as store
from .learning import fit_logistic, metrics, raw_score, sigmoid
from .research import point_in_time_facts, similar


def leakage_audit(rows, facts, source_hashes):
    violations = []
    checks = Counter()
    for row in rows:
        event = row["event"]
        cutoff = datetime.fromisoformat(event["public_lower"])
        expected = point_in_time_facts(facts, event)
        for metric, fact in row["facts"].items():
            checks["financial_publication_cutoffs"] += 1
            if datetime.fromisoformat(fact["public_at"]) >= cutoff:
                violations.append({"id": row["id"], "check": "future_financial", "metric": metric})
            if expected.get(metric, {}).get("id") != fact["id"]:
                violations.append({"id": row["id"], "check": "latest_known_financial_version", "metric": metric})
            if fact["source_sha256"] not in source_hashes:
                violations.append({"id": row["id"], "check": "missing_financial_source_hash"})
        last_day = row["pre_context"].get("last_price_day")
        checks["pre_event_price_cutoffs"] += 1
        if last_day and last_day >= cutoff.date().isoformat():
            violations.append({"id": row["id"], "check": "post_event_rally_input"})
        for outcome in row["outcomes"].values():
            if outcome.get("entry_at"):
                checks["entry_after_conservative_publication"] += 1
                if datetime.fromisoformat(outcome["entry_at"]) <= datetime.fromisoformat(event["public_at"]):
                    violations.append({"id": row["id"], "check": "entry_before_information"})
        # Exercise retrieval even for provisional rows, while keeping the output
        # explicitly separate from verified comparable evidence.
        for match in similar(rows, row, verified_only=False):
            checks["retrieval_outcome_availability"] += 1
            if datetime.fromisoformat(match["outcome_available_after"]) >= cutoff:
                violations.append({"id": row["id"], "check": "future_comparable_outcome"})
        if row["eligible_for_training"] and (row["flags"] or not row["outcomes"].get("1D", {}).get("label_is_verified")):
            violations.append({"id": row["id"], "check": "unverified_training_record"})
    keys = [r["event"]["canonical_key"] for r in rows if r["eligible_for_training"]]
    if len(keys) != len(set(keys)):
        violations.append({"check": "duplicate_canonical_training_event"})
    return {"mechanical_checks": dict(checks), "detected_violations": violations, "mechanical_status": "pass" if not violations else "fail",
            "historical_information_set_verified": bool(rows) and all(r["eligible_for_training"] for r in rows),
            "caveat": "Passing timestamp checks does not verify original posting times, financial meaning, source completeness, corporate actions or revision history. These remain eligibility gates."}


def purged_split(rows, protocol):
    ordered = sorted(rows, key=lambda r: (r["event"]["public_at"], r["id"]))
    days = sorted({r["event"]["public_lower"][:10] for r in ordered})
    if len(days) < 5:
        return {"train": [], "calibration": [], "test": [], "purged": [], "boundaries": None}
    cut1 = days[int(len(days)*protocol["partitions"][0])]
    cut2 = days[int(len(days)*sum(protocol["partitions"][:2]))]
    groups = {"train": [], "calibration": [], "test": [], "purged": [], "boundaries": {"calibration_day": cut1, "test_day": cut2}}
    for row in ordered:
        day = row["event"]["public_lower"][:10]
        end = row["outcomes"]["1D"]["outcome_public_after"][:10]
        if day < cut1:
            groups["train" if end < cut1 else "purged"].append(row)
        elif day < cut2:
            groups["calibration" if end < cut2 else "purged"].append(row)
        else:
            groups["test"].append(row)
    return groups


def readiness(rows, protocol):
    eligible = [r for r in rows if r["eligible_for_training"] and not r["features"]["missing"] and r["outcomes"].get("1D", {}).get("label_is_verified")]
    partitions = purged_split(eligible, protocol)
    reasons = []
    if len(eligible) < protocol["minimum_labels"]:
        reasons.append(f"Need {protocol['minimum_labels']} eligible labels; have {len(eligible)}")
    companies = len({r["event"]["company"] for r in eligible})
    if companies < protocol["minimum_companies"]:
        reasons.append(f"Need {protocol['minimum_companies']} eligible companies; have {companies}")
    days = len({r["event"]["public_lower"][:10] for r in eligible})
    if days < protocol["minimum_days"]:
        reasons.append(f"Need {protocol['minimum_days']} eligible event days; have {days}")
    for name, minimum in zip(("train", "calibration", "test"), protocol["minimum_partition_labels"]):
        group = partitions[name]
        if len(group) < minimum or len({r["outcomes"]["1D"]["label"] for r in group}) < 2:
            reasons.append(f"{name}: need {minimum} purged examples and both classes; have {len(group)}")
    return eligible, partitions, reasons


def company_holdout_folds(rows, protocol):
    """Leave one issuer out AND test in the future. No issuer leaks into calibration.

    Global time boundaries are shared with the chronological evaluation. Earlier
    held-company events are excluded completely, including retrieval memory.
    """
    split=purged_split(rows,protocol)
    result=[]
    for company in sorted({r['event']['company'] for r in rows}):
        groups={name:[r for r in split[name] if (r['event']['company']==company if name=='test' else r['event']['company']!=company)] for name in ('train','calibration','test')}
        reasons=[]
        if len({r['event']['company'] for r in groups['train']})<2:
            reasons.append('Need at least two other training companies')
        for name,minimum in zip(('train','calibration','test'),protocol['minimum_partition_labels']):
            if len(groups[name])<minimum or len({r['outcomes']['1D']['label'] for r in groups[name]})<2:
                reasons.append(f'{name}: need {minimum} eligible purged examples and both classes; have {len(groups[name])}')
        result.append({'held_out_company':company,'groups':groups,'boundaries':split['boundaries'],'blockers':reasons,
                       'company_overlap_violations':sum(r['event']['company']==company for name in ('train','calibration') for r in groups[name])})
    return result


def fitted_scores(name, train, calibration, test):
    x = lambda group: [r["features"]["values"] for r in group]
    y = lambda group: [r["outcomes"]["1D"]["label"] for r in group]
    if name == "logistic_interactions":
        model = fit_logistic(x(train), y(train))
        score = lambda group: [raw_score(model, v) for v in x(group)]
    else:
        if name == "catboost":
            from catboost import CatBoostClassifier
            model = CatBoostClassifier(iterations=150, depth=3, learning_rate=.03, l2_leaf_reg=5, random_seed=42, verbose=False, thread_count=1, allow_writing_files=False)
        elif name == "lightgbm":
            from lightgbm import LGBMClassifier
            model = LGBMClassifier(n_estimators=150, max_depth=3, num_leaves=7, learning_rate=.03, min_child_samples=20, random_state=42, n_jobs=1, verbosity=-1, deterministic=True, force_col_wise=True)
        else:
            raise ValueError("Unknown model")
        model.fit(x(train), y(train))
        def score(group):
            probabilities = model.predict_proba(x(group))[:, 1]
            return [math.log(max(1e-7,p)/max(1e-7,1-p)) for p in probabilities]
    calibration_scores = score(calibration)
    calibrator = fit_logistic([[s] for s in calibration_scores], y(calibration))
    test_scores = score(test)
    raw_probabilities = [sigmoid(s) for s in test_scores]
    calibrated = [sigmoid(raw_score(calibrator, [s])) for s in test_scores]
    return raw_probabilities, calibrated


def portfolio(rows, prices, cost_bps, notional=100000):
    """One fully funded long at a time; daily mark-to-market, no overlapping capital.

    This is an explicitly simplified execution scenario, not a broker fill model.
    """
    candidates = sorted([r for r in rows if r["event"]["kind"] == "win"], key=lambda r:(r["outcomes"]["1D"]["entry_day"],r["id"]))
    trades, prior_exit = [], None
    for row in candidates:
        outcome = row["outcomes"]["1D"]
        if prior_exit and outcome["entry_day"] <= prior_exit:
            continue
        trades.append(row)
        prior_exit = outcome["exit_day"]
    if not trades:
        return {"trades": 0, "mean_gain_pct": None, "mean_loss_pct": None, "max_drawdown_pct": None, "total_return_pct": None, "cost_bps": cost_bps}
    capital, peak, max_drawdown, returns = float(notional), float(notional), 0., []
    fee = cost_bps / 20000
    for row in trades:
        outcome = row["outcomes"]["1D"]
        symbol = row["event"]["symbol"]
        start_capital = capital
        units = capital * (1-fee) / outcome["prices"][symbol]["entry_open"]
        days = sorted(d for d in prices[symbol] if outcome["entry_day"] <= d <= outcome["exit_day"])
        for day in days:
            capital = units * prices[symbol][day]["bar"]["close"]
            if day == outcome["exit_day"]:
                capital *= 1-fee
            peak = max(peak, capital)
            max_drawdown = min(max_drawdown, capital/peak-1)
        returns.append((capital/start_capital-1)*100)
    gains, losses = [r for r in returns if r>0], [r for r in returns if r<0]
    return {"trades": len(trades), "overlap_skipped": len(candidates)-len(trades), "mean_gain_pct": sum(gains)/len(gains) if gains else None,
            "mean_loss_pct": sum(losses)/len(losses) if losses else None, "mean_net_return_pct": sum(returns)/len(returns), "max_drawdown_pct": max_drawdown*100,
            "total_return_pct": (capital/notional-1)*100, "cost_bps": cost_bps,
            "assumptions": "Daily open/close fills; one fully funded long at a time; fractional units; fixed proportional round-trip costs; no intraday drawdown or market-impact model"}


def threshold_metrics(probabilities, test, protocol, prices):
    result = []
    for threshold in protocol["confidence_thresholds"]:
        selected = [r for p,r in zip(probabilities,test) if p >= threshold]
        n = len(selected)
        accuracy = sum(r["outcomes"]["1D"]["label"] for r in selected)/n if n else None
        # A Wilson interval makes the uncertainty at high thresholds explicit.
        interval = None
        if n:
            z = 1.96; denominator = 1+z*z/n
            center=(accuracy+z*z/(2*n))/denominator
            radius=z*math.sqrt(accuracy*(1-accuracy)/n+z*z/(4*n*n))/denominator
            interval=[center-radius,center+radius]
        result.append({"threshold": threshold, "selected": n, "coverage": n/len(test) if test else None,
                       "directional_accuracy": accuracy, "accuracy_wilson_95": interval,
                       "cost_scenarios": [portfolio(selected,prices,bps,protocol["liquidity_notional_inr"]) for bps in protocol["cost_bps_scenarios"]]})
    return result


def headline_metrics(report, rows, facts):
    """Requested scorecard. Missing model results remain null, never zero accuracy."""
    identity_holds = {"pdf_amount_mismatch", "issuer_not_found_in_pdf", "pdf_date_missing", "contract_status_ambiguous", "ocr_or_page_review_required"}
    usable = [r for r in rows if not identity_holds.intersection(r["flags"])]
    price_matched = [r for r in rows if r["outcomes"].get("1D", {}).get("status") == "provisional_unadjusted"]
    archive_days = [r["event"]["archive_date"] for r in rows]
    pdf_days = [r["event"]["pdf_date"] for r in usable if r["event"].get("pdf_date")]
    verified_matches = [similar(rows, row, verified_only=True) for row in usable]
    model_metrics = {}
    for name, model in report["models"].items():
        predictions = model.get("predictions", [])
        bins = model.get("calibration_bins", [])
        n = len(predictions)
        model_metrics[name] = {
            "out_of_sample_predictions": n,
            "out_of_sample_accuracy": sum(int(p["p"] >= .5) == p["label"] for p in predictions) / n if n else None,
            "expected_calibration_error_5_bins": sum(b["count"] * abs(b["mean_probability"] - b["observed_rate"]) for b in bins) / n if n and bins else None,
            "brier_score": model.get("brier_score"),
            "estimated_cost_performance": [t for t in model.get("thresholds", []) if t["threshold"] == .5][0].get("cost_scenarios") if n else None,
            "economic_policy": "Confidence >= 0.5; 20/50/100 bps costs; simplified long-only portfolio"}
    return {"scope": "Frozen historical pilot only; separate live feed leads are not combined",
            "announcements_collected": len(rows),
            "provisional_unique_event_groups": len({r["event"]["canonical_key"] for r in rows}),
            "verified_unique_corporate_events": len({r["event"]["canonical_key"] for r in rows if r["event"].get("canonical_identity_verified") is True}),
            "usable_filing_documents": len(usable),
            "extracted_financial_facts": len(facts),
            "verified_financial_facts": sum(f.get("verification") == "independently_verified" for f in facts),
            "completed_training_labels_1D": report["eligible_labels"],
            "earliest_historical_index_date": min(archive_days) if archive_days else None,
            "latest_historical_index_date": max(archive_days) if archive_days else None,
            "earliest_usable_pdf_date": min(pdf_days) if pdf_days else None,
            "latest_usable_pdf_date": max(pdf_days) if pdf_days else None,
            "companies": len({r["event"]["company"] for r in rows}),
            "industries": len({r["event"]["industry"] for r in rows}),
            "events_with_verified_historical_matches": sum(bool(m) for m in verified_matches),
            "events_with_provisional_price_outcomes": len(price_matched),
            "model_metrics": model_metrics,
            "date_caveat": "Index dates are issuer assertions. December index date is 15 Dec 2025 while its PDF says 12 Dec. The mismatched 2026 PDF is excluded from usable-document coverage."}


def evaluate(path, protocol, build_id=None, models=("logistic_interactions", "catboost", "lightgbm")):
    from .research import snapshots
    rows = snapshots(path, build_id)
    with store.connect(path, readonly=True) as db:
        build = db.execute("SELECT id,payload FROM research_builds " + ("WHERE id=?" if build_id else "ORDER BY built_at DESC,id DESC LIMIT 1"), (build_id,) if build_id else ()).fetchone()
        if not build:
            raise ValueError("Build the research dataset first")
        build_details = json.loads(build["payload"])
        facts = [json.loads(r[0]) for r in db.execute("SELECT payload FROM research_facts")]
        facts = [f for f in facts if f["source_id"] in build_details["source_versions"]]
        artifacts = db.execute("SELECT sha256,content FROM research_artifacts").fetchall()
        source_hashes = {r[0] for r in artifacts}
        corrupt_sources = [r[0] for r in artifacts if store.fingerprint(bytes(r[1])) != r[0]]
        prices = {}
        # Use only this build's pinned market source, never another cached version.
        market_source = next(k for k in build_details["source_versions"] if k.startswith("market-batch-"))
        for r in db.execute("SELECT symbol,day,payload FROM research_prices WHERE batch=?", (market_source.removeprefix("market-batch-"),)):
            prices.setdefault(r["symbol"],{})[r["day"]]=json.loads(r["payload"])
    audit = leakage_audit(rows, facts, source_hashes)
    audit["mechanical_checks"]["source_artifact_sha256_integrity"] = len(artifacts)
    if corrupt_sources:
        audit["detected_violations"].append({"check":"source_artifact_sha256_mismatch","sources":corrupt_sources})
        audit["mechanical_status"]="fail"
    if store.fingerprint(sorted(rows,key=lambda r:r['id'])) != build_details["snapshots"]:
        audit["detected_violations"].append({"check":"frozen_snapshot_hash_mismatch"})
        audit["mechanical_status"]="fail"
    if store.fingerprint(protocol) != build_details["protocol"]:
        audit["detected_violations"].append({"check":"evaluation_protocol_differs_from_build"})
        audit["mechanical_status"]="fail"
    eligible, partitions, reasons = readiness(rows, protocol)
    if audit["detected_violations"]:
        reasons.append("Mechanical leakage/provenance audit failed")
    one_day = [r["outcomes"]["1D"] for r in rows if r["outcomes"].get("1D",{}).get("status")=="provisional_unadjusted"]
    provisional = {"count":len(one_day),"mean_stock_return_pct":sum(r["stock_return_pct"] for r in one_day)/len(one_day) if one_day else None,
                   "mean_excess_return_pct":sum(r["excess_return_pct"] for r in one_day)/len(one_day) if one_day else None,
                   "warning":"Retrospective descriptive diagnostics on unverified dates/adjustments; not model performance, prediction accuracy or evidence of tradable profit"}
    stats = store.statistics(path)
    from . import learning
    code_files=[Path(__file__),Path(learning.__file__),Path(store.__file__),Path(__file__).with_name("research.py"),Path(__file__).resolve().parents[1]/"tools/evaluate_historical.py"]
    code_hashes={p.name:store.fingerprint(p.read_bytes()) for p in code_files}
    report = {"build_id":build["id"],"protocol_sha256":store.fingerprint(protocol),"evaluation_code_sha256":store.fingerprint(code_hashes),"implementation_hashes":code_hashes,
              "mode":"historical_reconstruction","paper_mode":True,"prediction_deployed":False,"status":"blocked_data_quality" if reasons else "exploratory_out_of_sample_candidate",
              "universe":protocol["universe"],"sample_events":len(rows),"eligible_labels":len(eligible),"database_statistics":{k:v for k,v in stats.items() if k not in {"builds","runs","snapshots"}},
              "exclusions":dict(Counter(flag for r in rows for flag in r["flags"])),"source_errors":build_details["source_errors"],"leakage_audit":audit,"blocking_reasons":reasons,
              "partitions":{k:[r["id"] for r in partitions[k]] for k in ("train","calibration","test","purged")},"partition_boundaries":partitions["boundaries"],
              "provisional_1D_diagnostics":provisional,"models":{},"confidence_thresholds":protocol["confidence_thresholds"],"gated_event_coverage":len(eligible)/len(rows) if rows else None,
              "market_cross_checks":build_details.get("market_cross_checks",[]),
              "label_definition":"Directional benchmark-adjusted return > 0; economic returns are unhedged stock returns with separate cost assumptions",
              "limitations":["Single current-survivor issuer, one selected year and order wins only; not a representative cross-company event sample",
                 "Issuer asserted dates and current CMS history do not independently establish historical dissemination; discrepancies are flagged",
                 "Financial template extraction has not received independent accounting/semantic review; missing/stale facts are excluded",
                 "Prices are real cached SmartAPI observations but adjustments, revisions and corporate-action coverage are unverified",
                 "Benchmark cached sessions are not an independently audited exchange calendar; daily-open execution and daily-close drawdown are approximations",
                 "Other news and overlapping order batches can confound event reactions; causal news attribution is not established",
                 "Archive selection and cross-exchange canonicalization need independent completeness review; generic filenames may have been overwritten",
                 "Liquidity uses close-times-volume as a turnover proxy; market impact, spread, borrow constraints and intraday fills are not modeled",
                 "No prospective validation, calibrated confidence, model deployment or external alert delivery is claimed"]}
    if reasons:
        for name in models:
            report["models"][name]={"status":"not_fitted","reason":"Data-quality and sample gates failed","out_of_sample_predictions":0,"brier_score":None,"calibration_bins":[],
                                     "thresholds":threshold_metrics([],[],protocol,prices)}
    else:
        train,calibration,test=(partitions[k] for k in ("train","calibration","test"))
        labels=[r["outcomes"]["1D"]["label"] for r in test]
        baseline_rate=sum(r["outcomes"]["1D"]["label"] for r in train)/len(train)
        report["constant_rate_baseline"]={"rate_from_training_only":baseline_rate,**metrics([baseline_rate]*len(test),labels)}
        for name in models:
            try:
                raw,probabilities=fitted_scores(name,train,calibration,test)
                report["models"][name]={"status":"exploratory_candidate","out_of_sample_predictions":len(test),**metrics(probabilities,labels),"uncalibrated_metrics":metrics(raw,labels),
                                         "predictions":[{"id":r["id"],"p":p,"label":y} for r,p,y in zip(test,probabilities,labels)],"thresholds":threshold_metrics(probabilities,test,protocol,prices)}
            except ImportError:
                report["models"][name]={"status":"dependency_unavailable","out_of_sample_predictions":0}
        retrieved=[]
        for row in test:
            nearest=similar(train,row,verified_only=True)
            if len(nearest)>=5:
                # An empirical retrieval baseline, explicitly not calibrated confidence.
                retrieved.append({"id":row["id"],"p":(sum(v["directional_label"] for v in nearest)+1)/(len(nearest)+2),"label":row["outcomes"]["1D"]["label"]})
        report["retrieval_baseline"]={"status":"uncalibrated_empirical_comparison","predictions":retrieved,"coverage":len(retrieved)/len(test),
                                      "metrics":metrics([r["p"] for r in retrieved],[r["label"] for r in retrieved]) if retrieved else None}
    report["headline_metrics"] = headline_metrics(report, rows, facts)
    report["run_id"]=store.fingerprint({"build":build["id"],"protocol":report["protocol_sha256"],"code":report["evaluation_code_sha256"],"models":list(models)})
    with store.connect(path) as db:
        db.execute("INSERT OR IGNORE INTO research_runs VALUES(?,?,?)",(report["run_id"],store.stamp(),store.encode(report)))
    return report,rows
