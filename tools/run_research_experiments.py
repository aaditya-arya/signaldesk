"""Offline replay of the current real cohort; no collection, server or deployment."""
import json
from pathlib import Path


def fmt(x):
    return 'Undefined' if x is None else f'{x:.4f}' if isinstance(x,float) else str(x)


def plot_reliability(exp,destination):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,ax=plt.subplots(figsize=(8,5))
    ax.plot([0,1],[0,1],'--',color='.6',label='Perfect reliability reference')
    models=exp['chronological']['models']
    if not models:
        plt.close(fig)
        if destination.exists():destination.unlink()
        return
    for name in ('constant_rate','logistic_order_size','logistic_financial_health','logistic_volume_debt_change','logistic_size_plus_memory'):
        bins=models[name]['metrics']['reliability_bins']
        ax.plot([b['mean_probability'] for b in bins],[b['observed_rate'] for b in bins],marker='o',alpha=.8,label=name.replace('logistic_',''))
    n=len(exp['chronological']['test_ids'])
    ax.set(xlim=(0,1),ylim=(0,1),xlabel='Mean uncalibrated experimental probability',ylabel='Observed positive fraction in provisional labels',title=f'Exploratory reliability: {n} held-out events, two fixed bins')
    ax.legend(fontsize=8)
    fig.text(.07,.015,'No fitted calibration or independently verified labels. Tiny, issuer-concentrated sample; no confidence bands.',fontsize=8)
    fig.tight_layout(rect=(0,.045,1,1));fig.savefig(destination,dpi=140);plt.close(fig)


def render_experiments(exp,evidence):
    cohort=exp['cohort'];chron=exp['chronological']
    lines=['## Experimental learning - separate from validated predictions','',
        f"Experiment `{exp['experiment_id']}`. Real provisional observations; all output is experimental. No Telegram predictions or real trading.",'',
        'The 120-label threshold applies to the validated track. It is an engineering safeguard, not a scientific law or a condition for descriptive analysis and small-sample fitting.', '',
        f"Complete experimental cohort: **{cohort['n']}**, tiers {cohort['tier_counts']}, companies {cohort['company_counts']}. Verified validation labels: **{exp['independently_verified_validation_rows']}**.",'',
        '| Tier | Meaning | Parsed event records |','| --- | --- | ---: |']
    lines += [f"| {k} | {v} | {evidence['event_counts'].get(k,0)} |" for k,v in evidence['definitions'].items()]
    lines += ['', 'Tier counts include all parsed source records, including excluded documents; they are not additional unique corporate events. Tiers do not modify raw/provisional/research/operational states. D records stay retained for inspection.', '',
        '### KEC November 2024 date discrepancy','',evidence['date_discrepancy_audit'].get('interpretation','Not established'), '']
    audit=evidence['date_discrepancy_audit']
    if audit.get('exchange_press_release'):
        p=audit['exchange_press_release']
        lines += [f"NSE record {p['exchange_record_id']}: **{p['exchange_published_at']}**. [Original exchange release]({p['attachment_url']}); attachment SHA256 `{p['attachment_sha256']}`, metadata SHA256 `{p['metadata_source_sha256']}`. Stored bound: `{audit['stored_public_at']}`. No earlier time is inferred from the URL.",'']
    lines += ['### Descriptive questions - complete cohort','',
        '| Input | n | Missing | Pearson | Spearman | Above n | Mean excess above (pp) | Other n | Mean excess other (pp) |',
        '| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
    for name,result in exp['descriptive_complete_cohort'].items():
        if name=='companies':continue
        a,b=result['groups']['above_threshold'],result['groups']['other']
        lines += [f"| {name} (threshold {result['threshold']}) | {result['n']} | {result['missing']} | {fmt(result['pearson'])} | {fmt(result['spearman'])} | {a['n']} | {fmt(a['mean_excess_return_pp'])} | {b['n']} | {fmt(b['mean_excess_return_pp'])} |"]
    lines += ['', 'Above-threshold debt change means strictly positive change; other thresholds use >=. Group membership, counts, source-linked event IDs and within-company correlations are in experiments.json. Differences are associations, not effects. Pairwise-available sensitivity uses explicit per-question denominators and may include stale context; it is never the model cohort.','',
        '### Issuer differences','', '| Issuer | n | Positive excess fraction | Mean excess (pp) |','| --- | ---: | ---: | ---: |']
    lines += [f"| {c['company']} | {c['n']} | {fmt(c['positive_fraction'])} | {fmt(c['mean_excess_return_pp'])} |" for c in exp['descriptive_complete_cohort']['companies']]
    lines += ['', '### Fixed chronological holdout','',
        f"Earliest 60% of event dates train; test starts {chron['test_start_day']}. Train {len(chron['train_ids'])}, test {len(chron['test_ids'])}, purged {len(chron['purged_ids'])}. Training outcomes must finish strictly before test. No fitted calibration or tuning. Logistic L2 C=0.25; scaling/imputation fit on training only. The small minimum (8 train / 4 test / two training classes) permits a numerical experiment and is not a trust criterion.",'',
        '| Specification | Test n | Accuracy | Brier | Exploratory ECE (2 bins) | Hypothetical long selections | Mean stock return after 50 bps (%) |',
        '| --- | ---: | ---: | ---: | ---: | ---: | ---: |']
    for name,model in chron['models'].items():
        m=model['metrics'];lines += [f"| {name} | {m['n']} | {fmt(m['accuracy'])} | {fmt(m['brier'])} | {fmt(m['exploratory_uncalibrated_ece_two_bins'])} | {m['hypothetical_long_trades']} | {fmt(m['mean_selected_stock_return_after_cost_pct']['50'])} |"]
    if not chron['models']:lines += [f"Experimental fit blocked: {chron.get('reasons')}."]
    lines += ['', 'Historical similarity uses only cross-company neighbors from the frozen training pool with outcomes known before the subject event. Training memory features likewise use earlier known outcomes only. Company-rate predictions use training observations, with a global fallback for unseen issuers. Compare every fixed specification; do not choose a winner from these test results.','',
        'The reliability diagnostic plots uncalibrated model outputs against provisional held-out labels in two fixed bins. It is not evidence of validated calibration. See `experimental-reliability.png`; exact counts and bins are retained in JSON.','',
        'Costs subtract fixed round-trip 20/50/100 bps from unhedged stock returns of hypothetical p>=0.5 selections. Excess-return direction and long profitability differ. Overlapping event returns are not an executable portfolio; portfolio drawdown is undefined.','',
        '### Evidence and unseen-company sensitivity','',
        f"A/B-only complete cohort: {exp['corroborated_only_sensitivity']['n']}; status {exp['corroborated_only_sensitivity']['result']['status']}. Details and the separately run metrics are in experiments.json.",'',
        '| Held issuer | Train | Test | Status |','| --- | ---: | ---: | --- |']
    lines += [f"| {f['held_company']} | {len(f['train_ids'])} | {len(f['test_ids'])} | {f['status']} |" for f in exp['company_holdouts']]
    lines += ['', 'The held issuer is excluded from fitting, preprocessing and retrieval. Only one training issuer may remain. Fold results cannot establish generalization to the wider market.','',
        '### Retention and exclusions','',
        'Unknown/range order sizes alone remain Tier C for qualitative exploration; no exact monetary amount or materiality is invented. They cannot enter an exact-materiality fit without the missing value. Duplicate/date/classification conflicts remain Tier D. Existing operational gates are untouched.','',
        '| Issuer | Parsed document records | Existing provisional events | Tier C | Tier D | Unknown/range amount | Complete fit records |',
        '| --- | ---: | ---: | ---: | ---: | ---: | ---: |']
    lines += [f"| {r['company']} | {r['parsed_document_records']} | {r['existing_provisional_events']} | {r['tier_counts'].get('C',0)} | {r['tier_counts'].get('D',0)} | {r['missing_or_range_amount_records']} | {r['complete_experimental_records']} |" for r in evidence['classification_retention_audit']]
    lines += ['',
        '### Limits on interpretation','']+['- '+x for x in exp['limitations']]
    return lines


def main():
    from server.fundamental import ROOT,DB
    from server import research_store as store
    from server.research_experiments import assign_tiers,run_experiments
    path=ROOT/'research/results/current/workbench.json'
    w=json.loads(path.read_text(encoding='utf-8'));r=w['report'];rows=w['events']
    r['experimental_evidence']=assign_tiers(rows,ROOT,{s['id']:s for s in store.sources(DB)})
    exp=run_experiments(r,rows,ROOT)
    (path.parent/'experiments.json').write_text(json.dumps(exp,indent=2),encoding='utf-8')
    (path.parent/'EXPERIMENTS.md').write_text('\n'.join(render_experiments(exp,r['experimental_evidence']))+'\n',encoding='utf-8')
    plot_reliability(exp,path.parent/'experimental-reliability.png')
    print(json.dumps({'experiment_id':exp['experiment_id'],'cohort':exp['cohort'],'chronological_status':exp['chronological']['status']},indent=2))


if __name__=='__main__': main()
