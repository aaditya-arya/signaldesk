"""Offline build and conditional chronological evaluation; never acquires or sends alerts."""
import argparse
import json
import math
from pathlib import Path

from server import research_store as store
from server.fundamental import ROOT, RESULTS, DB, build
from server.research_evaluation import readiness, fitted_scores, threshold_metrics, company_holdout_folds
from server.learning import fit_logistic, raw_score, sigmoid, metrics


def evaluate(report, rows):
    from server.research_experiments import run_experiments
    report['experimental_learning']=run_experiments(report,rows,ROOT)
    report['evaluation_implementation_sha256']={name:store.fingerprint((ROOT/name).read_bytes()) for name in ('tools/run_fundamental_research.py','server/research_evaluation.py','server/learning.py')}
    protocol=json.loads((ROOT/'research/protocol.json').read_text())
    protocol['universe']=[r['symbol'] for r in report['coverage']]
    eligible,partitions,reasons=readiness(rows,protocol)
    report['data_quality_limitations']=report.get('training_blockers',[])
    report['training_blockers']=reasons
    report['validation_protocol']={**protocol,'version':'epc-fundamentals-v2','outcome_protocol':'market-outcomes-v2','horizons_sessions_after_entry':{'ENTRY_SESSION':0,'1D':1,'5D':4,'20D':19,'60D':59},'market':'Nifty 50','sector':None,
       'entry':'Next session open after conservative date-only public interval; 1D exits following session close',
       'partitions_frozen_before_fit':True,'test_tuning':False,
       'fundamental_rule':'Order/revenue >=5%, net debt/revenue <=0.5, pre-event 20-session return <=20%, annual company EBITDA margin >=8%; fixed research rule, not a calibrated probability'}
    report['partition_counts']={k:len(partitions[k]) for k in ('train','calibration','test','purged')}
    folds=company_holdout_folds(eligible,protocol)
    report['company_holdout']={'status':'blocked_eligibility' if reasons else 'pending_fold_gates',
       'protocol':'Held issuer excluded from train, calibration and retrieval; test restricted to its future chronological test-period events',
       'partition_minima':protocol['minimum_partition_labels'], 'folds':[]}
    for fold in folds:
        item={k:v for k,v in fold.items() if k!='groups'}
        item['partition_ids']={k:[r['id'] for r in v] for k,v in fold['groups'].items()}
        item['status']='blocked_eligibility' if reasons or fold['blockers'] else 'ready'
        if item['status']=='ready':
            target={'models':{name:{'status':'not_run','accuracy':None,'calibration_error':None,'after_cost_performance':None} for name in report['models']}}
            evaluate_partition_models(target,fold['groups']['train'],fold['groups']['calibration'],fold['groups']['test'],protocol)
            item['models']=target['models'];item['status']='evaluated_research_only'
        report['company_holdout']['folds'].append(item)
    if not folds:report['company_holdout']['blockers']=['No eligible companies; zero independently verified labels']
    elif any(f['status']=='evaluated_research_only' for f in report['company_holdout']['folds']):report['company_holdout']['status']='evaluated_research_only'
    else:report['company_holdout']['status']='blocked_fold_sample_gates'
    report['industry_holdout']={'status':'blocked_single_industry_family','evaluated_predictions':0,'accuracy':None}
    report['feature_ablations']={'status':'blocked_eligibility' if reasons else 'ready','fundamental_only':None,'fundamental_plus_market_context':None,
      'protocol':'Same eligible cohort, purged boundaries and calibration; remove rally/turnover and their interactions for fundamental-only fit'}
    if reasons:return
    train,calibration,test=(partitions[k] for k in ('train','calibration','test'))
    evaluate_partition_models(report,train,calibration,test,protocol)
    report['counts']['independently_evaluated_predictions']=sum(m.get('out_of_sample_predictions',0) for m in report['models'].values())
    import copy
    fundamental=copy.deepcopy(partitions)
    for group in ('train','calibration','test'):
        for row in fundamental[group]:
            features=row['features']
            chosen=[(n,v) for n,v in zip(features['names'],features['values']) if not any(t in n for t in ('rally','turnover','volume','market_pre','industry_pre'))]
            features['names']=[n for n,_ in chosen];features['values']=[v for _,v in chosen]
            features['rally_20d_pct']=None
            row['pre_context']={}
    target={'models':{name:{'status':'not_run','accuracy':None,'calibration_error':None,'after_cost_performance':None} for name in report['models']}}
    evaluate_partition_models(target,*(fundamental[k] for k in ('train','calibration','test')),protocol,fundamental_only=True)
    report['feature_ablations'].update(status='evaluated_research_only',fundamental_only=target['models'],fundamental_plus_market_context=report['models'])


def evaluate_partition_models(report,train,calibration,test,protocol,fundamental_only=False):
    manifest=json.loads((ROOT/'runtime/historical/epc-prices.json').read_text())
    prices={}
    with store.connect(DB,readonly=True) as db:
        for symbol,info in manifest['series'].items():
            prices[symbol]={r['day']:json.loads(r['payload']) for r in db.execute('SELECT day,payload FROM research_prices WHERE batch=? AND symbol=?',(info['batch'],symbol))}
    def rule(r):
        f=r['features']
        return int(f['materiality_pct']>=5 and f['net_debt_to_annual_revenue']<=.5 and (fundamental_only or f['rally_20d_pct']<=20) and f['annual_ebitda_margin_pct']>=8)
    for name in report['models']:
        try:
            if name=='constant_rate':
                p=(sum(r['outcomes']['1D']['label'] for r in train)+1)/(len(train)+2)
                raw=calibrated=[p]*len(test)
            elif name=='fundamental_rules':
                # Learn two smoothed outcome rates on training only, then calibrate independently.
                rates={k:(sum(r['outcomes']['1D']['label'] for r in train if rule(r)==k)+1)/(sum(rule(r)==k for r in train)+2) for k in (0,1)}
                score=lambda group:[math.log(rates[rule(r)]/(1-rates[rule(r)])) for r in group]
                calibrator=fit_logistic([[s] for s in score(calibration)],[r['outcomes']['1D']['label'] for r in calibration])
                raw=[sigmoid(s) for s in score(test)];calibrated=[sigmoid(raw_score(calibrator,[s])) for s in score(test)]
            elif name=='historical_similarity':
                from server.fundamental import comparables
                def score(group):
                    result=[]
                    for r in group:
                        matches=comparables(train,r,limit=25,cross_company=True)
                        result.append((sum(m['evidence_weight']*m['outcome']['label'] for m in matches)+1)/(sum(m['evidence_weight'] for m in matches)+2))
                    return result
                calibration_scores=score(calibration)
                calibrator=fit_logistic([[p] for p in calibration_scores],[r['outcomes']['1D']['label'] for r in calibration])
                raw=score(test);calibrated=[sigmoid(raw_score(calibrator,[p])) for p in raw]
            else:raw,calibrated=fitted_scores(name,train,calibration,test)
            labels=[r['outcomes']['1D']['label'] for r in test]
            measured=metrics(calibrated,labels)
            bins=measured.get('calibration_bins',measured.get('reliability',[]))
            # Fixed-width ECE calculated independently of any library's field naming.
            calibration_bins=[]
            for lo in (0,.2,.4,.6,.8):
                bucket=[(p,y) for p,y in zip(calibrated,labels) if lo<=p<(lo+.2) or lo==.8 and p==1]
                if bucket:calibration_bins.append({'n':len(bucket),'mean_probability':sum(p for p,_ in bucket)/len(bucket),'observed_rate':sum(y for _,y in bucket)/len(bucket)})
            ece=sum(b['n']*abs(b['mean_probability']-b['observed_rate']) for b in calibration_bins)/len(test)
            report['models'][name]={'status':'research_candidate_not_operational','out_of_sample_predictions':len(test),
              'accuracy':sum(int(p>=.5)==y for p,y in zip(calibrated,labels))/len(test),'calibration_error':ece,
              'precision':sum(y==1 and p>=.5 for p,y in zip(calibrated,labels))/sum(p>=.5 for p in calibrated) if any(p>=.5 for p in calibrated) else None,
              'recall':sum(y==1 and p>=.5 for p,y in zip(calibrated,labels))/sum(labels) if sum(labels) else None,
              'brier':sum((p-y)**2 for p,y in zip(calibrated,labels))/len(test),'calibration_bins':calibration_bins,
              'thresholds':threshold_metrics(calibrated,test,protocol,prices),'after_cost_performance':'See threshold-specific cost scenarios',
              'predictions':[{'id':r['id'],'raw_probability':p0,'p':p,'label':y} for r,p0,p,y in zip(test,raw,calibrated,labels)]}
        except (ImportError,RuntimeError,ValueError) as error:
            report['models'][name]['status']='blocked_model_execution'
            report['models'][name]['reason']=str(error)


def write_report(report,rows):
    report['evaluation_id']=store.fingerprint({'build_id':report['build_id'],'implementation':report['evaluation_implementation_sha256'],'protocol':report['validation_protocol'],'models':report['models'],'company_holdout':report['company_holdout'],'ablations':report['feature_ablations']})
    lines=['# SignalDesk: current fundamental research','',f"Build `{report['build_id']}`. Paper only. Built {report['built_at']}.",'',
           'This is real multi-company exploratory evidence. Provisional returns are not verified training labels or demonstrated predictive value.','',
           '## Actual cohort counts','','| Measure | Count |','| --- | ---: |']
    lines += [f'| {k.replace("_"," ")} | {v} |' for k,v in report['counts'].items()]
    lines += ['','## Company coverage','','| Company | Documents | Provisional events | 1D outcomes | Fresh daily rows |','| --- | ---: | ---: | ---: | ---: |']
    lines += [f"| {r['name']} | {r['documents']} | {r['provisional_events']} | {r['reactions']} | {r['fresh_price_rows']} |" for r in report['coverage']]
    proof=report['source_corroboration']
    lines+=['','## Phase 4: actual source corroboration and financial knowledge','',
       'Work in this phase used existing events, retained issuer documents and bounded official NSE corroboration. No server or continuous collector was started. The 103-event figures in the supplied request precede the earlier classification audit; the active cohort is shown above. Official metadata rows and copies of the same filing do not become additional economic events.','',
       f"Exact extracted-document matches to official NSE attachments: **{proof['exchange_documents_exactly_corroborated']}**. Primary outcomes with all four independently sourced stock/Nifty entry/exit prices matching: **{proof['primary_outcomes_with_four_official_price_legs']}**. Outcomes mechanically consistent with the base annual calendar circulars: **{proof['primary_outcomes_matching_base_calendar']}**. Calendar circular years: {', '.join(proof['calendar_years'])}.",'',
       f"**{proof['financial_fact_quotes_corroborated_in_exchange_copies']} existing financial fact quotations** were found exactly in retained NSE copies. This is cross-source text corroboration, not independent financial interpretation. It cannot by itself approve consolidated scope, debt definitions, original posting history or canonical underlying contracts.",'',
       'The official API responds through NSE\'s nseindia.in domain. Initial local allow-list rejections of this official redirect are retained separately from provider failures; no access-control bypass was used. Earlier SmartAPI 403 quota problems were not retested or declared fixed.','',
       '| Company | Financial candidate versions | Consolidated | Standalone | Unresolved scope |','| --- | ---: | ---: | ---: | ---: |']
    lines += [f"| {f['company']} | {f['candidate_versions']} | {f['consolidated_versions']} | {f['standalone_versions']} | {f['unresolved_scope_versions']} |" for f in report['financial_coverage']]
    lines+=['',f"There are {report['counts']['unique_financial_claims']} unique company/metric/scope/period/value/unit claims; candidate-version counts preserve repeated sources and are not independent observations. Newly extracted quarterly and annual facts remain provisional. Skipper's selected financial pages are inspected beyond the former 12-page bound, up to 60 pages per retained financial presentation.",
       '', 'Gross debt is never silently renamed net debt; operating EBITDA excluding forex/JV is not generic reported EBITDA; standalone figures cannot fill consolidated features. Management cash-flow graphics with unresolved scope/sign are separate from statutory operating cash flow. Million-to-crore conversion is explicit in every affected fact. Prior-year columns from a later release are not backdated into earlier information sets.',
       '', '## Minimum independent review still needed','',
       'Financial facts now have an independent review path that does not require approving any stock outcome. Generate `runtime/reviews/phase4-financial-review.json` with `tools.review_research fact-template --ready-only`; a named reviewer independent of extraction must check values, scope, currency/units, reporting periods and original publication evidence once per statement. `fact-submit` records exact fact bindings without enabling model training, event approval or alerts.',
       '', 'For market-label promotion, the remaining work is independent financial interpretation, canonical event/contract review, and calendar/corporate-action exception/completeness review. Official announcement timestamps, retained NSE copies and daily price comparisons are already attached where available. A no-action API response is not a guarantee of complete revision history or an independently validated adjusted series. Do not tick these fields automatically to force labels.',
       '', 'The per-statement batches below show exact sources and dependent events. Independent review needs access to those official records; if the reviewer cannot establish the original timestamp, calendar exceptions or action completeness, that check stays unresolved. No support message, licensed-data purchase or external alert has been sent.',
       '', 'Four separate assessments are exposed: source reliability, sourced fundamental significance, historical evidence quality and market-reaction probability. No combined confidence score is calculated. Paper informational alerts can be generated for independently verified fundamental confirmed orders above the fixed 15% order/revenue threshold. Fundamental review requires independent annual-revenue review and event identity/confirmation/publication checks, without requiring future market outcomes or a predictive model. It never verifies market labels. Their message explicitly has no validated directional probability; external delivery and predictive alerts remain disabled. No real alert has been fabricated to demonstrate this path.']
    ready=report['review_ready_summary']
    lines+=['',f"The prepared event-review cohort has **{ready['events']} events**, **{ready['shared_financial_statement_batches']} shared financial-statement batches**, and **{ready['companies']} companies**. Within that cohort, {ready['exact_exchange_document_matches']} have exact NSE document matches, {ready['official_primary_price_outcomes']} have all official primary price legs, and {ready['base_calendar_matches']} match the base calendar. Generated templates never approve decisions automatically; independent facts/events are counted separately.",
       '', f"Even approving every currently complete record would leave fewer than the unchanged **{ready['model_sample_minimum']}-label** validated-track training minimum and fewer than three complete issuers. Completing existing financial contexts and increasing eligible issuer coverage is necessary for that track. Its independently validated calibration/accuracy/economic metrics remain undefined. The separate experimental track above fits small provisional samples without granting validation or delivery authority."]
    conc=report['company_concentration'];volume=report['volume_and_size_priority'];audit=report['memory_audit']
    lines+=['','## Concentration, volume and small/midcap coverage','',
       f"Top-two issuer share: {conc['top_two_share']:.2%}; effective number of companies (inverse HHI): {conc['effective_number_of_companies']:.2f}. Only {conc['companies_with_complete_financial_context']} issuers have complete non-stale financial contexts. Exclusions have increased concentration; retrieval diversity cannot repair missing source coverage.",'',
       f"{volume['events_with_25_prior_sessions']} events have 25 aligned pre-event sessions; {volume['events_ge_3x_last_session_volume']} have last-session volume >=3x the preceding 20-session median; {volume['events_ge_5x_last_session_volume']} have >=5x. Thresholds are fixed exploratory choices, not fitted signals. Latest-five / previous-twenty means use disjoint windows. All input sessions precede the earliest plausible announcement date.",'',
       'Small/midcap coverage is a priority, but historical category is unknown for every event until dated classification and publication evidence are acquired. No present-day cap classification is substituted into historical features. [Official AMFI classification lists](https://www.amfiindia.com/otherdata/categorisation-of-stocks). Preserve ordinary-volume controls; do not select historical labels using subsequent volume.','',
       '## Missing-financial-information audit','',
       'Previous behavior sorted events with fewer than two financial dimensions last, but divided distance only by observed weights. This permitted a misleadingly small raw distance. V2 requires all four core financial dimensions and non-stale context, uses 10 fixed dimensions / total weight 13, and replaces each missing contribution with its maximum distance of 1. Raw distance remains separately inspectable. Evidence quality, time decay and company-diversified selection are explicit, unevaluated heuristics; none is predictive confidence.','',
       '| Comparator | Date | Raw distance | Penalized distance | Financial fields | Eligible financial peer |','| --- | --- | ---: | ---: | ---: | --- |']
    for c in audit.get('candidates',[]):
        if c['company']=='KPIL' and (c['financial_comparable_eligible'] or c['date']=='2023-02-02'):
            lines.append(f"| [{c['company']}]({c['source_url']}) | {c['date']} | {c['raw_distance']:.4f} | {c['distance']:.4f} | {c['financial_dimensions_compared']}/4 | {c['financial_comparable_eligible']} |")
    lines+=['',f"Real-record feature-deletion checks: {len(audit.get('real_record_feature_deletion_checks',[]))}; deleting each known comparator financial input never improved penalized distance or evidence weight: {audit.get('deletion_invariance_passed')}. This is a diagnostic intervention on existing inputs, not new training records.",
       '', 'Time-decay sensitivity (no decay, 365-day and 730-day half-lives), source-level evidence components, company weights and effective sample sizes are in scorecard.json. The KEC example still draws eligible financial peers from KPIL alone: effective company sample size is 1. It cannot establish broad cross-company generalization.','',
       '## Audited extraction anomalies','', '| Company / document date | Classification | Amount (crore) | State / flags | Source |','| --- | --- | ---: | --- | --- |']
    for a in report['extraction_audit']:
        lines.append(f"| {a['company']} / {a['date']} | {a['event_class']} | {a['amount_cr']} | {a['eligibility']}: {', '.join(a['flags'])} | [Original]({a['source_url']}) |")
    lines+=['','The KPIL management target no longer gets an order/revenue ratio. Bajel classification bands and open-ended amounts are not exact contract amounts. Two retained copies of the same Bajel disclosure group together; different documents are not merged merely because issuer/date/amount match. Document hash, announcement identity, provisional event identity and unresolved underlying contract identity are separate. HG date disagreements remain raw; no unsupported date correction is made. Generic archive filenames remain source labels; semantic excerpts supply context, not verified event titles.']
    examples=[r for r in rows if r['comparables'] and len(r['facts'])>=3 and r['outcomes'].get('1D') and not any(f.startswith('stale_') for f in r['flags'])]
    if examples:
        subject=next((r for r in examples if r['event']['company']=='KEC' and r['event']['pdf_date']=='2025-01-24'),examples[0])
        lines+=['','## Real cross-company example','',f"[{subject['event']['company']} — {subject['event']['title']}]({subject['event']['source_url']}) ({subject['event']['pdf_date']}).",'',
           f"Order/revenue: {subject['features']['materiality_pct']}; order/backlog: {subject['features']['order_to_backlog_pct']}; execution duration: {subject['event']['duration_months']} months. Missing values are unknown, not zero.", '',
           '| Earlier company | Date | Distance | Observed Nifty-adjusted 1D return (pp) |','| --- | --- | ---: | ---: |']
        for c in subject['comparables'][:3]:lines.append(f"| [{c['company']}]({c['source_url']}) | {c['date']} | {c['distance']:.4f} | {c['outcome']['excess_return_pct']:.4f} |")
        lines+=['','Each comparator outcome precedes the subject announcement. These are provisional unadjusted comparisons, not predictions or causal explanations. See workbench.json for every financial citation, missing dimension, source hash and price leg.']
        lines+=['','### Subsequent reported business quarters for the same event','',
           '| Quarter end | Reported revenue (crore) | EBITDA (crore) | Revenue YoY | Publication/source |','| --- | ---: | ---: | ---: | --- |']
        for q in subject.get('quarterly_business_outcomes',[]):
            revenue=next((m for m in q['measures'] if m['metric']=='quarterly_revenue_cr' and m['basis']=='consolidated'),None)
            ebitda=next((m for m in q['measures'] if m['metric']=='quarterly_ebitda_cr' and m['basis']=='consolidated'),None)
            source=f"[{revenue['reported_fact']['public_at'][:10]}]({revenue['reported_fact']['source_url']})" if revenue else 'Missing extraction'
            lines.append(f"| {q['period_end']} | {revenue['reported_fact']['value'] if revenue else None} | {ebitda['reported_fact']['value'] if ebitda else None} | {revenue['yoy_change_pct'] if revenue else None} | {source} |")
        lines+=['','These are company-wide quarter results, not effects attributed to the contract. Growth requires an earlier original release for the same prior-year quarter; missing comparatives stay undefined. Fixed missing quarters are not replaced with a more convenient later period.']
    ttm_examples=[r for r in rows if r.get('trailing_revenue',{}).get('value_cr') is not None and r['eligibility']!='raw']
    if ttm_examples:
        r=ttm_examples[-1]
        lines+=['','## Real point-in-time trailing-revenue example','',f"{r['event']['company']} on {r['event']['pdf_date']}: four-quarter revenue {r['trailing_revenue']['value_cr']} crore; order/TTM revenue {r['fundamental_significance']['order_to_trailing_revenue_pct']}%. This is a provisional sum, separate from reported annual revenue.",'']
        lines += [f"- {f['period_end']}: {f['value']} crore, published {f['public_at'][:10]} ([original]({f['source_url']}))." for f in r['trailing_revenue']['source_facts']]
    lines+=['','## Evaluation','','| Model | Status | OOS accuracy | ECE | Performance after costs |','| --- | --- | --- | --- | --- |']
    for name,m in report['models'].items():lines.append(f"| {name} | {m['status']} | {m['accuracy']} | {m['calibration_error']} | {m['after_cost_performance']} |")
    lines+=['',f"Company-held-out validation: {report['company_holdout']['status']}. The held issuer is excluded from training, calibration and retrieval; only its future test-period events can be scored. Existing 50/20/20 partition minima and both-class requirements apply to every fold. No company-held-out prediction has been evaluated while verified labels are absent.",
      '',f"Fundamental-only vs fundamental-plus-market-context: {report['feature_ablations']['status']}. Same cohort and frozen time partitions; remove rally, volume, turnover and their interactions from fundamental-only models. Retrieval and simple-ratio baselines are reported separately. Industry holdout is blocked by one industry family. Repeated walk-forward origin evaluation is not yet implemented; the current evaluator uses one purged chronological split plus company folds.",
      '', '## Verification waterfall','', '| Stage | Remaining | Excluded here |','| --- | ---: | ---: |']
    lines += [f"| {s['stage']} | {s['remaining']} | {s['excluded_at_stage']} |" for s in report['review_plan']['verification_waterfall']]
    lines+=['', f"{len(report['review_plan']['financial_statement_batches'])} shared company/period/basis/source financial review batches avoid repeating statement checks for each dependent event. Automated hashes, cutoffs, duplicates and explicit unit checks are mechanical checks only. Independent source publication, exchange calendar and corporate-action evidence remains required.",
       '', 'Additional annual candidates include Transrail consolidated revenue/EBITDA/operating cash flow and backlog including L1, and Bajel standalone revenue/margin. Original definitions are preserved; standalone and including-L1 fields do not fill incompatible mandatory features. They are not independently verified facts.',
       '', '## Subsequent company business developments','',
       'Event detail now lists the first subsequent extracted financial period for each available metric and basis, alongside a pre-event reported baseline where present. These are company-level observations with citations, not contract-specific outcomes or causal attributions. Standardized quarterly revenue/EBITDA/cash-flow growth, confirmed backlog conversion and full cross-issuer coverage remain incomplete; annual amounts are not presented as quarterly growth. Business outcomes never enter decision-time features or market training labels.']
    lines+=['','`null`/`None` means not evaluated. No empty calibration plot is presented as evidence of calibration. When eligible predictions exist, the same command writes calibration.png.','','## Exact blockers','']+[f'- {s}' for s in report['training_blockers']]
    lines+=['','## Leakage audit','','```json',json.dumps(report['leakage_checks'],indent=2),'```','','Mechanical cutoff checks cannot verify the historical truth of a publisher date.','','## Remaining limitations','']+[f'- {s}' for s in report['limitations']]
    lines+=['','## Reproduction','','See `docs/FUNDAMENTAL_RESEARCH.md`. Source/price manifests and implementation hashes are in scorecard.json. Current generated outputs replace prior current outputs; immutable database source versions and snapshots remain.']
    from tools.run_research_experiments import render_experiments,plot_reliability
    experimental_lines=render_experiments(report['experimental_learning'],report['experimental_evidence'])
    lines[6:6]=experimental_lines+['']
    (RESULTS/'EXPERIMENTS.md').write_text('\n'.join(experimental_lines)+'\n',encoding='utf-8')
    (RESULTS/'experiments.json').write_text(json.dumps(report['experimental_learning'],indent=2),encoding='utf-8')
    plot_reliability(report['experimental_learning'],RESULTS/'experimental-reliability.png')
    (RESULTS/'REPORT.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    (RESULTS/'scorecard.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    (RESULTS/'workbench.json').write_text(json.dumps({'report':report,'events':rows},indent=2,ensure_ascii=False),encoding='utf-8')
    plotted=[(name,m) for name,m in report['models'].items() if m.get('calibration_bins')]
    if plotted:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        fig,ax=plt.subplots()
        ax.plot([0,1],[0,1],'--',color='.5')
        for name,m in plotted:ax.plot([b['mean_probability'] for b in m['calibration_bins']],[b['observed_rate'] for b in m['calibration_bins']],'o-',label=name)
        ax.set(xlabel='Predicted probability',ylabel='Observed frequency',title='Untouched chronological research test');ax.legend();fig.tight_layout();fig.savefig(RESULTS/'calibration.png');plt.close(fig)
    elif (RESULTS/'calibration.png').exists():(RESULTS/'calibration.png').unlink()
    descriptive=[r for r in rows if r['eligibility']!='raw' and r['features']['materiality_pct'] is not None and r['outcomes'].get('1D') and not any(f.startswith('stale_') for f in r['flags'])]
    if descriptive:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        fig,ax=plt.subplots(figsize=(8,5))
        for company in sorted({r['event']['company'] for r in descriptive}):
            selected=[r for r in descriptive if r['event']['company']==company]
            ax.scatter([r['features']['materiality_pct'] for r in selected],[r['outcomes']['1D']['excess_return_pct'] for r in selected],alpha=.7,label=f'{company} (n={len(selected)})')
        ax.axhline(0,color='.6',lw=.8)
        ax.set(xlabel='Disclosed order / contemporaneous annual revenue (%)',ylabel='Observed 1D return minus Nifty 50 (percentage points)',title='Exploratory financial materiality and market reaction')
        ax.legend();fig.text(.1,.015,'Provisional unadjusted observations; non-stale extracted context only. No fitted prediction or causal claim.',fontsize=8)
        fig.tight_layout(rect=(0,.04,1,1));fig.savefig(RESULTS/'materiality-reactions.png',dpi=140);plt.close(fig)


def main():
    report,rows=build()
    evaluate(report,rows)
    write_report(report,rows)
    print(json.dumps(report['counts'],indent=2))
    print('Training blockers:',len(report['training_blockers']))


if __name__=='__main__':main()
