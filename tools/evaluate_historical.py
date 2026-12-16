"""Offline report, evidence trace, CSVs and honest calibration/coverage figures."""
import argparse
import csv
import importlib.metadata
import json
import platform
from collections import Counter
from pathlib import Path

from server import research_store as store
from server.research import similar
from server.research_evaluation import evaluate

ROOT = Path(__file__).resolve().parents[1]


def csv_file(path, rows, fields):
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def figures(report, rows, target):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family":"DejaVu Sans","font.size":10,"figure.dpi":140})
    fig, ax = plt.subplots(figsize=(7.4,5.2))
    ax.plot([0,1],[0,1],color="0.7",linestyle="--",label="Perfect calibration (reference only)")
    plotted = False
    for name,result in report["models"].items():
        bins=result.get("calibration_bins",[])
        if bins:
            ax.plot([b["mean_probability"] for b in bins],[b["observed_rate"] for b in bins],"o-",label=f"{name} (n={result['out_of_sample_predictions']})")
            plotted=True
    if not plotted:
        ax.text(.5,.58,"No eligible out-of-sample predictions",ha="center",transform=ax.transAxes,fontweight="bold",bbox={"facecolor":"white","edgecolor":"0.8","pad":12})
        ax.text(.5,.42,f"{report['sample_events']} real filing candidates; {report['eligible_labels']} eligible labels\nCalibration, Brier score and confidence are undefined.",ha="center",transform=ax.transAxes,bbox={"facecolor":"white","edgecolor":"none"})
    ax.set(xlabel="Predicted probability",ylabel="Observed relative-direction success rate",xlim=(0,1),ylim=(0,1),title="Calibration audit - historical pilot")
    ax.legend(loc="lower right",fontsize=8)
    fig.tight_layout();fig.savefig(target/"calibration.png");fig.savefig(target/"calibration.svg",metadata={"Date":None});plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(10,4.8))
    plotted=False
    for name,result in report["models"].items():
        points=[r for r in result.get("thresholds",[]) if r["coverage"] is not None]
        if points:
            axes[0].plot([r["threshold"] for r in points],[r["coverage"] for r in points],"o-",label=name)
            valid=[r for r in points if r["directional_accuracy"] is not None]
            axes[1].plot([r["threshold"] for r in valid],[r["directional_accuracy"] for r in valid],"o-",label=name)
            plotted=True
    for ax,label in zip(axes,("Coverage on test events","Directional accuracy")):
        ax.set(xlabel="Confidence threshold",ylabel=label,xlim=(.48,.92),ylim=(0,1))
        if not plotted:
            ax.text(.5,.53,"Undefined: no predictions\nAll candidates remain quarantined",ha="center",va="center",transform=ax.transAxes)
        else:
            ax.legend(fontsize=7)
    fig.suptitle("Confidence-threshold evaluation - no invented confidence scores")
    fig.tight_layout();fig.savefig(target/"confidence-thresholds.png");plt.close(fig)
    values=[r["outcomes"]["1D"]["excess_return_pct"] for r in rows if r["outcomes"].get("1D",{}).get("status")=="provisional_unadjusted"]
    fig,ax=plt.subplots(figsize=(8,4.8))
    if values:
        ax.hist(values,bins=min(10,len(values)),color="#42648e",edgecolor="white")
    ax.axvline(0,color="0.5",linewidth=1)
    ax.set(title=f"Provisional observed 1D reactions (n={len(values)})",xlabel="Stock return minus mean market/sector return (percentage points)",ylabel="Historical events")
    fig.text(.5,.01,"Unverified timing/adjustments. Descriptive observations, not predictions or strategy performance.",ha="center",fontsize=8)
    fig.tight_layout(rect=(0,.04,1,1));fig.savefig(target/"provisional-reactions.png");plt.close(fig)


def markdown(report, rows, example):
    def number(value):
        return "unavailable" if value is None else f"{value:.4f}"
    audit=report["leakage_audit"]
    score=report["headline_metrics"]
    available_models = {name: result for name, result in score["model_metrics"].items() if result["out_of_sample_predictions"]}
    accuracy = "; ".join(f"{name}: {result['out_of_sample_accuracy']:.2%}" for name,result in available_models.items()) or "Unavailable: no fitted model or test predictions"
    calibration = "; ".join(f"{name}: ECE={result['expected_calibration_error_5_bins']}, Brier={result['brier_score']}" for name,result in available_models.items()) or "Unavailable: no out-of-sample probabilities"
    performance = "; ".join(f"{name}: " + ", ".join(f"{cost['cost_bps']} bps: {cost.get('total_return_pct')}% portfolio return" for cost in result['estimated_cost_performance']) for name,result in available_models.items()) or "Unavailable: no evaluated model trades"
    lines=["# Historical Learning and Financial Intelligence - reproducible pilot", "", "Research date: 9 December 2026. This is a retrospective, single-issuer evidence pilot. It is not a validated forecasting or trading system.","",
           f"Run: `{report['run_id']}`",f"Build: `{report['build_id']}`","",f"**Result: {report['sample_events']} real filing candidates, {report['eligible_labels']} eligible training labels, no deployed predictions.**","",
           "## Requested scorecard","","Financial fundamentals provide the explanatory inputs. Price records supply observed market outcomes and the requested recent-rally context; no candlestick-pattern strategy is implemented. Software tests do not establish predictive accuracy.","",
           "| Metric | Current result |","| --- | --- |",
           f"| Total historical announcements collected | {score['announcements_collected']} |",
           f"| Total unique corporate events | {score['verified_unique_corporate_events']} verified; {score['provisional_unique_event_groups']} provisional groups ({score['usable_filing_documents']} usable documents) |",
           f"| Total verified financial facts | {score['verified_financial_facts']} ({score['extracted_financial_facts']} extracted candidates) |",
           f"| Total completed training labels | {score['completed_training_labels_1D']} |",
           f"| Earliest historical event date | {score['earliest_historical_index_date']} (issuer index date) |",
           f"| Latest historical event date | {score['latest_historical_index_date']} (issuer index date; usable PDFs end {score['latest_usable_pdf_date']}) |",
           f"| Companies / industries | {score['companies']} / {score['industries']} (KEC / infrastructure EPC) |",
           f"| Successfully matched historical events | {score['events_with_verified_historical_matches']} verified comparable matches; {score['events_with_provisional_price_outcomes']} provisional filing-to-price outcomes |",
           f"| Out-of-sample prediction accuracy | {accuracy} |",
           f"| Calibration error (ECE / Brier score) | {calibration} |",
           f"| Performance after estimated trading costs | {performance} |","",
           score['date_caveat']," These counts describe the frozen historical pilot. Separate live feed source records and raw archive-index metadata are not added to its curated event count.","",
           "Fresh historical acquisition was blocked: the v1 candle request returned HTTP 403; an attempt using the documented v2 host also returned HTTP 403, but its failing request stage was not retained. This run uses the real previously retained SmartAPI cache. No fresh candle acquisition is claimed.","",
           "## Database and source coverage","","| Item | Count |","| --- | ---: |"]
    lines += [f"| {key} | {value} |" for key,value in sorted(report["database_statistics"].items())]
    lines += ["","The pilot selects all order-win candidates dated in calendar 2025 from one captured issuer exchange-submission archive. It does not establish exchange-wide completeness, cancellations coverage or a representative small/mid-cap universe.","",
              "## Real filing-to-outcome trace","",f"Example: archive record {example['event']['archive_record_id']}, {example['event']['title']}.",f"Official PDF: {example['event']['source_url']}",
              f"PDF SHA-256: `{example['event']['source_sha256']}`.","The issuer and NSE copies of this January filing have identical bytes. The filename's time is not treated as verified dissemination time.",""]
    for metric,fact in example["facts"].items():
        lines.append(f"- {metric}: {fact['value']} ({fact['basis']}); period {fact['period_end']}; dated source available conservatively after {fact['public_at']}; actually collected {fact['collected_at']}; source {fact['source_url']}.")
    lines += ["",f"Materiality: {number(example['features']['materiality_pct'])}%. Pre-announcement 20-session rally: {number(example['features']['rally_20d_pct'])}%. No pricing-in conclusion is inferred from the rally.",
              "","| Horizon | Entry | Exit | Stock return % | Excess return pp | State |","| --- | --- | --- | ---: | ---: | --- |"]
    for horizon,outcome in example["outcomes"].items():
        lines.append(f"| {horizon} | {outcome.get('entry_day','pending')} | {outcome.get('exit_day','pending')} | {number(outcome.get('stock_return_pct'))} | {number(outcome.get('excess_return_pct'))} | {outcome['status']} |")
    lines += ["","Excess = stock return - (market return + sector return) / 2. Entry is the first benchmark-session open strictly after the conservative end of the issuer/PDF date. 1D exits at the close of the next session after entry, matching the existing paper pipeline's session-offset convention; it is not a same-day close reaction. Only daily horizons are available here. Daily open execution, calendar completeness, adjustments and original posting time remain assumptions or unresolved gates.","",
              "## Independent price spot checks","",f"{sum(c['matches'] for c in report['market_cross_checks'])}/{len(report['market_cross_checks'])} requested OHLC/stock-volume fields match official NSE reports for 27 and 28 January 2025. See market-cross-checks.csv and the retained official reports. This spot check does not validate every price, calendar session or corporate action. Index volume is omitted: the broker reports zero whereas exchange reports provide traded volume.","",
              "## Leakage audit","",f"Mechanical status: **{audit['mechanical_status']}**. Detected violations: {len(audit['detected_violations'])}.",""]
    lines += [f"- {name}: {count} checks." for name,count in audit["mechanical_checks"].items()]
    lines += ["",audit["caveat"],"","Public-time reconstruction and actual acquisition time remain distinct. The live learner's availability gates were not weakened. Retrospective records never enter operational training tables.","",
              "## Evaluation and confidence","","| Candidate | State | Test predictions | Brier score |","| --- | --- | ---: | --- |"]
    for name,result in report["models"].items():
        lines.append(f"| {name} | {result['status']} | {result['out_of_sample_predictions']} | {result.get('brier_score') if result.get('brier_score') is not None else 'undefined'} |")
    lines += ["","No classifier was fitted on the quarantined pilot. Calibration and confidence-threshold plots explicitly show that there are no eligible out-of-sample predictions; they contain no fabricated performance points. Accuracy, average strategy gains/losses, drawdown and calibrated confidence are undefined. No 1,000-event evaluation is claimed.","",
              "The evaluator implements chronological 60/20/20 event-day partitions, cross-boundary outcome purging, explicit financial interactions, separate probability calibration, constant-rate and historical-retrieval comparisons, confidence coverage/accuracy with Wilson intervals, and a simplified daily mark-to-market long-only portfolio with non-overlapping capital and 20/50/100 bps cost scenarios. Logistic fitting uses the existing Python baseline. CatBoost and LightGBM are optional dependency adapters; they were not installed, fitted or evaluated in this run. There is no completed rule-baseline comparison or production model-promotion workflow.","",
              "Thresholds are fixed in the protocol and are not tuned on test results. A fitted candidate would still need independent validation and prospective paper results. Future test-set reuse and multiple comparisons need a fresh untouched evaluation period.","",
              "## Blocking reasons","",*['- '+reason for reason in report["blocking_reasons"]],"","## Data quality exclusions","","| Reason | Events |","| --- | ---: |"]
    lines += [f"| {flag} | {count} |" for flag,count in sorted(report["exclusions"].items())]
    lines += ["","Specific source problems are listed in events.csv and snapshots.json. The 14 October 2025 archive link named PressRelease.pdf currently serves a 24 October 2026 announcement for a different amount; its reactions are withheld. The December archive date is 15 December while the PDF is dated 12 December; both dates are retained and the later date drives provisional entry. Missing pre-event history is left missing.","",
              "## Unresolved limitations","",*['- '+item for item in report["limitations"]],
              "- The acquisition/parser adapter currently covers KEC only. Historical retrieval supports multiple company identifiers, but this pilot does not demonstrate cross-company memory.",
              "- No FinBERT/LLM semantic engine, OCR, independent review-promotion workflow or automatic corporate-action/calendar verification has been built in this step. Order-batch amounts may aggregate multiple contracts; duration, taxes, JV shares and contract economics remain missing.",
              "- Financial values are rounded issuer press-release figures, not reconstructed audited statement line items. Debt means net debt including acceptances, not gross debt or debt/equity; backlog/revenue is not independently verified execution capacity.",
              "- Source versioning preserves what was downloaded today. It cannot recover historical versions that the issuer has already replaced or prove that archived financial pages were never revised.",
              "- Read-only research APIs and the CLI expose evidence; there is no research frontend update or live alert delivery.","",
              "## Reproduce offline","","From the repository root, with the retained research database:","","```powershell",
              ".\\.venv\\Scripts\\python.exe -m tools.historical_backfill build",
              ".\\.venv\\Scripts\\python.exe -m tools.evaluate_historical",
              ".\\.venv\\Scripts\\python.exe -m unittest discover -s tests -v","```","",
              "The report pins manifest, protocol, source and implementation hashes. Re-running on the frozen database is network-free. The dataset contains broker data and stays local under runtime; public source availability and fresh HTML hashes can change. See docs/HISTORICAL_RESEARCH.md for acquisition, database backup and environment setup.",""]
    return "\n".join(lines)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",default=str(ROOT/"runtime/historical/research.sqlite3"))
    parser.add_argument("--protocol",default=str(ROOT/"research/protocol.json"))
    parser.add_argument("--output",default=str(ROOT/"research/results/pilot-2026-12-09"))
    parser.add_argument("--build-id")
    args=parser.parse_args()
    protocol=json.loads(Path(args.protocol).read_text(encoding="utf-8"))
    report,rows=evaluate(args.db,protocol,args.build_id)
    target=Path(args.output);target.mkdir(parents=True,exist_ok=True)
    report["environment"]={"python":platform.python_version(),"packages":{name:importlib.metadata.version(name) for name in ["pypdf","matplotlib","numpy"]}}
    (target/"evaluation.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    (target/"scorecard.json").write_text(json.dumps(report["headline_metrics"],indent=2,allow_nan=False)+"\n",encoding="utf-8")
    (target/"snapshots.json").write_text(json.dumps(rows,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    example=next(r for r in rows if r["event"].get("archive_record_id")==385)
    example={**example,"historical_comparables_verified":similar(rows,example),"historical_comparables_provisional":similar(rows,example,verified_only=False)}
    (target/"example-trace.json").write_text(json.dumps(example,indent=2)+"\n",encoding="utf-8")
    flat=[]
    for row in sorted(rows,key=lambda r:r["event"]["public_at"]):
        event=row["event"];outcome=row["outcomes"].get("1D",{})
        flat.append({"id":row["id"],"archive_record_id":event["archive_record_id"],"archive_date":event["archive_date"],"pdf_date":event["pdf_date"],"order_cr":event["order_value_cr"],
                     "annual_revenue_cr":row["facts"].get("annual_revenue_cr",{}).get("value"),"debt_including_acceptances_cr":row["facts"].get("net_debt_including_acceptances_cr",{}).get("value"),
                     "materiality_pct":row["features"]["materiality_pct"],"rally_20d_pct":row["features"]["rally_20d_pct"],"entry_day":outcome.get("entry_day"),"exit_day":outcome.get("exit_day"),
                     "provisional_stock_return_pct":outcome.get("stock_return_pct"),"provisional_excess_return_pp":outcome.get("excess_return_pct"),"outcome_state":outcome["status"],
                     "eligible_for_training":row["eligible_for_training"],"probability":None,"flags":";".join(row["flags"]),"source_url":event["source_url"],"source_sha256":event["source_sha256"]})
    csv_file(target/"events.csv",flat,list(flat[0]) if flat else ["id"])
    csv_file(target/"market-cross-checks.csv",report["market_cross_checks"],["symbol","day","field","cached","official","matches","source_id"])
    thresholds=[{"model":name,**point} for name,result in report["models"].items() for point in result.get("thresholds",[])]
    csv_file(target/"confidence-thresholds.csv",thresholds,["model","threshold","selected","coverage","directional_accuracy","accuracy_wilson_95"])
    figures(report,rows,target)
    (target/"REPORT.md").write_text(markdown(report,rows,example),encoding="utf-8")
    artifacts={file.name:store.fingerprint(file.read_bytes()) for file in sorted(target.iterdir()) if file.is_file() and file.name!="artifacts.json"}
    (target/"artifacts.json").write_text(json.dumps({"run_id":report["run_id"],"sha256":artifacts},indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"run_id":report["run_id"],"status":report["status"],"real_filings":len(rows),"eligible_labels":report["eligible_labels"],"mechanical_leakage_audit":report["leakage_audit"]["mechanical_status"],
                      "provisional_reactions":report["provisional_1D_diagnostics"]["count"],"report":str(target/"REPORT.md")}))


if __name__=="__main__":
    main()
