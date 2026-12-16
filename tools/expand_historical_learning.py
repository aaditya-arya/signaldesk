"""Rebuild expanded research separately; preserve the original 35-event experiment."""
import hashlib
import json
from pathlib import Path

from server import fundamental as f, research_store as store
from server.research_experiments import run_experiments


def main():
    baseline=f.ROOT/'research/results/current'
    frozen={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [baseline/'scorecard.json',baseline/'experiments.json']}
    destination=f.ROOT/'research/results/historical-expansion'
    destination.mkdir(parents=True,exist_ok=True)
    before=json.loads((baseline/'experiments.json').read_text(encoding='utf-8'))
    f.RESULTS=destination
    report,rows=f.build()
    experiment=run_experiments(report,rows,f.ROOT)
    old_ids=set(before['cohort']['ids']);new_ids=set(experiment['cohort']['ids'])
    added=[r for r in rows if r['id'] in new_ids-old_ids]
    value={'created_at':store.stamp(),'original_cohort_n':before['cohort']['n'],
        'expanded_complete_cohort_n':experiment['cohort']['n'],'added_complete_records':len(added),
        'added_companies':sorted({r['event']['company'] for r in added}),
        'company_counts':experiment['cohort']['company_counts'],'new_records':added,
        'unchanged_eligibility_policy':True,'independently_verified_labels':0,
        'scientific_status':'Experimental only; no independent approval or validated predictive edge.',
        'original_experiment_sha256':frozen,'frozen_files_unchanged':all(hashlib.sha256((baseline/n).read_bytes()).hexdigest()==h for n,h in frozen.items())}
    if not value['frozen_files_unchanged']:raise RuntimeError('Frozen study changed')
    (destination/'experiments.json').write_text(json.dumps(experiment,indent=2),encoding='utf-8')
    (destination/'expansion.json').write_text(json.dumps(value,indent=2,ensure_ascii=False),encoding='utf-8')
    text=['# Historical learner expansion','',f"Original complete cohort: {value['original_cohort_n']}; expanded: {value['expanded_complete_cohort_n']}; added: {len(added)}.",'',
        'The original 35-event study and its negative findings remain frozen. Eligibility definitions are unchanged. New source-scoped extraction patterns resolve formerly stale financial inputs; no independent labels are fabricated.','',
        '| Company | Event date | Tier |','| --- | --- | --- |']
    text += [f"| {r['event']['company']} | {r['event']['public_at']} | {r['experimental_evidence']['tier']} |" for r in added]
    text += ['', 'Remaining company concentration and missing financial definitions still limit cross-company learning. Exact chronological and company-holdout fits are retained in experiments.json; no new operational probability is authorized.']
    (destination/'REPORT.md').write_text('\n'.join(text)+'\n',encoding='utf-8')
    print(json.dumps({k:value[k] for k in ['original_cohort_n','expanded_complete_cohort_n','added_complete_records','company_counts','frozen_files_unchanged']}),flush=True)


if __name__=='__main__':main()
