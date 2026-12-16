"""Build a read-only operational report from retained research; no acquisition."""
import hashlib
import json
from collections import Counter
from datetime import datetime
from pathlib import Path
from server import business_intelligence as bi, research_store as store
from server.model_router import RouterState
from server.screening import BatchInterpretation


def build():
    root=bi.ROOT
    read=lambda p:json.loads((root/p).read_text(encoding='utf-8'))
    fresh=read('research/results/prospective/current.json')
    expansion=read('research/results/historical-expansion/expansion.json')
    experiment=read('research/results/historical-expansion/experiments.json')
    evaluation=read('research/results/intelligence-evaluation/results.json')
    sessions=[]
    for p in (root/'research/results/prospective').glob('*.json'):
        if len(p.stem)==64:
            sessions.append(json.loads(p.read_text(encoding='utf-8')))
    start=min(s['started_at'] for s in sessions)
    calls=[]
    for p in (root/'runtime/inference/gemini').glob('*.json'):
        r=json.loads(p.read_text(encoding='utf-8'))
        if r.get('stage')=='generateContent' and r.get('created_at','')>=start:calls.append(r)
    by_model={}
    for model in sorted({r['model'] for r in calls}):
        rows=[r for r in calls if r['model']==model]
        by_model[model]={'requests':len(rows),'http_200':sum(r.get('http_status')==200 for r in rows),
            'statuses':dict(Counter(r['status'] for r in rows)),
            'reported_input_tokens':sum(r.get('usage',{}).get('promptTokenCount',0) for r in rows),
            'reported_output_tokens':sum(r.get('usage',{}).get('candidatesTokenCount',0) for r in rows)}
    with store.connect(bi.DB,readonly=True) as db:
        sources=[dict(r) for r in db.execute("SELECT id FROM research_sources WHERE kind='prospective_official_document'")]
        claims=[json.loads(r[0]) for r in db.execute('SELECT payload FROM research_generated_claims')]
        records=[json.loads(r[0]) for r in db.execute('SELECT payload FROM research_generative_calls')]
        outcomes=dict(Counter(r[0] for r in db.execute('SELECT state FROM research_prospective_outcomes')))
        frozen_versions=db.execute('SELECT COUNT(*) FROM research_prospective_assessments').fetchone()[0]
        all_analyses=db.execute('SELECT COUNT(*) FROM research_economic_analyses').fetchone()[0]
    source_ids={s['id'] for s in sources};classified={};mentions=set();invalid=0
    for r in records:
        if r.get('schema_title')!='BatchInterpretation' or not r.get('output'):continue
        try:
            result=BatchInterpretation.model_validate(r['output']);packs=r['input_evidence']['documents']
            for item in result.items:
                if item.event_id not in source_ids:continue
                pack=next(p for p in packs if p['source_id']==item.event_id)
                for c in item.development.evidence:bi.check_citation(c,[pack])
                for m in item.company_mentions:bi.check_citation(m.evidence,[pack])
                classified[item.event_id]=item.model_dump()
                mentions.update(m.company_name for m in item.company_mentions)
        except (KeyError,ValueError,StopIteration):invalid+=1
    router=RouterState(root/'runtime/inference/gemini')
    with router.connect() as db:
        from zoneinfo import ZoneInfo
        today=datetime.now(ZoneInfo('America/Los_Angeles')).replace(hour=0,minute=0,second=0,microsecond=0).timestamp()
        reservations=dict(db.execute('SELECT model,COUNT(*) FROM calls WHERE at>=? GROUP BY model',(today,)).fetchall())
        unreturned=db.execute('SELECT COUNT(*) FROM calls WHERE result IS NULL').fetchone()[0]
    metrics={name:model['metrics'] for name,model in experiment['chronological']['models'].items()}
    counts={**fresh['counts'],'official_documents_retained':len(sources),
        'distinct_developments_classified_across_passes':len(classified),'source_supported_company_mentions':sorted(mentions),
        'distinct_company_names_mentioned':len(mentions),'pending_review_candidates':sum(d['decision']=='retain_pending_critique' for d in fresh['assessments']),
        'frozen_assessment_versions_all_passes':frozen_versions,'prospective_outcome_task_states':outcomes}
    frozen_checks={name:hashlib.sha256((root/'research/results/current'/name).read_bytes()).hexdigest()==digest
        for name,digest in expansion['original_experiment_sha256'].items()}
    value={'created_at':store.stamp(),'scope':'bounded one-shot acquisition and explicit retained-data resumes; no continuous collection',
        'latest_session_id':fresh['id'],'initial_session_started_at':start,'prospective':counts,
        'latest_pass_exclusion_reasons':fresh['exclusion_reasons'],'latest_pass_stage_counts':fresh['stage_counts'],
        'historical':{k:expansion[k] for k in ('original_cohort_n','expanded_complete_cohort_n','added_complete_records','company_counts','independently_verified_labels')},
        'historical_chronological':{'train_n':len(experiment['chronological']['train_ids']),'test_n':len(experiment['chronological']['test_ids']),'models':metrics},
        'evaluation':{k:evaluation[k] for k in ('cases','judgments_returned','agent_reference_diagnostics','reference_frozen_at','independent_expert_review')},
        'model_usage':{'window_start':start,'window_scope':'all actual generateContent records since first screening acquisition, including evaluation and failed requests',
            'per_model':by_model,'provider_day_reservations':reservations,'reservations_without_response_record':unreturned,
            'note':'Tokens only as reported by provider; failures can omit usage. Local accounting cannot establish remaining shared-project allowance.'},
        'database_current':{'generated_provisional_business_claims':len(claims),'independently_verified_generated_claims':sum(bool(c.get('independently_verified')) for c in claims),'economic_analyses_including_prior_demonstrations':all_analyses},
        'original_experiment_unchanged':frozen_checks,'acquisition_provenance':'Initial feeds were acquired fresh; resumes explicitly reused those same bytes and cached official documents. Historical expansion used retained evidence and prices, not fresh broker acquisition.',
        'continuous_collector':False,'server_started':False,'external_delivery':False,'real_trading':False,'validated_market_probability':None}
    if not all(frozen_checks.values()):raise ValueError('Original experiment changed')
    out=root/'research/results/current';(out/'research_progress.json').write_text(json.dumps(value,indent=2,ensure_ascii=False),encoding='utf-8')
    text=['# Historical and prospective research — 11 December 2026','',
        'Actual research progress: the complete experimental historical cohort grew from **35 to 40**, with five additional KPIL records. The bounded live-source screening has **not yet produced a prospective company hypothesis**. This milestone is partially achieved; provider availability and evidence gaps remain blockers.','',
        '| Prospective measure | Actual count |','| --- | ---: |',
        f"| Feed items / distinct URLs | {counts['feed_items_collected']} / {counts['distinct_feed_events']} |",
        f"| Official documents retained | {len(sources)} |",
        f"| Distinct source-validated classifications across passes | {len(classified)} |",
        f"| Source-supported company names mentioned | {len(mentions)} |",
        f"| Completed economic analyses in this screening cohort | {counts['developments_analyzed']} |",
        f"| Selected research candidates / pending critique | {counts['research_candidates']} / {counts['pending_review_candidates']} |",
        f"| Completed abstentions | {counts['abstentions']} |",
        f"| Filtered / deferred feed items | {counts['filtered']} / {counts['deferred']} |",
        f"| Frozen company hypotheses / future outcome tasks | {counts['prospective_company_hypotheses_frozen']} / {sum(outcomes.values())} |",
        '| Observed prospective outcomes / independently verified labels | 0 / 0 |','',
        'Feed-item counts include duplicate links. Every feed item and exclusion is retained; 57 distinct URLs do not imply 57 verified corporate events. The completed analysis abstained on an ICICI ESOP/ESPS allotment because supplied evidence did not establish a company-specific economic hypothesis. Mentioned company names are not a count of discovered indirect beneficiaries.','',
        f"Source-supported mention names: {', '.join(sorted(mentions)) or 'none'}. These are not independently verified company-exposure assessments.",'',
        'The latest resume prepared 11 retained documents and reused one already completed assessment. Its analysis denominator is 12 investigations, not 11 newly prepared packs. Classification counts above aggregate distinct validated source IDs across passes; stage counts in individual sessions describe that pass. Earlier classification failures are retained, not overwritten.','',
        'Timing audit: early resume versions used `document_acquired_at` for pack-preparation time despite explicitly marking retained reuse. The original document acquisition timestamp remains in the source metadata `collected_at`; original feed acquisition and analysis completion were preserved. Future runs now distinguish document acquisition from preparation. Frozen versions were not rewritten. Cached analysis call IDs also retain original model identity; future summaries resolve these model names even when no new model call occurred.','',
        '## Exclusions in the latest bounded pass','',
        '| Reason | Items |','| --- | ---: |']
    text += [f'| {k} | {n} |' for k,n in fresh['exclusion_reasons'].items()]
    text += ['', '## Historical learner','',
        'Five additional June–October 2026 KPIL events now have usable financial context because the extractor recognizes consolidated FY26 revenue wording and the explicit “net debt … down … to” construction. The newly used values are revenue ₹27,143 crore, net debt ₹915 crore, EBITDA margin 8.3% and order book ₹65,457 crore, with source spans and publication timing retained in ../historical-expansion/expansion.json. No gross-debt or standalone substitution was used.','',
        'The 40-event cohort remains concentrated: KEC 24, KPIL 16; evidence tiers B 25 / C 15, independently reviewed labels 0. No third-company complete record was unlocked. Skipper debt-definition/scope gaps and Transrail including-L1 backlog cannot safely fill the required consolidated net-debt and excluding-L1 fields.','',
        'The original 35-event experiment and scorecard remain byte-for-byte unchanged. The expanded experiment uses the same fixed specifications, 24 training / 16 chronological test events, with company holdouts retained separately in ../historical-expansion/experiments.json. The 1D outcome means entry open to the following-session close (two holding sessions), adjusted by Nifty 50.','',
        '| Fixed specification | Test accuracy | Brier | Exploratory ECE | Hypothetical long selections |',
        '| --- | ---: | ---: | ---: | ---: |']
    text += [f"| {name} | {m['accuracy']:.4f} | {m['brier']:.4f} | {m['exploratory_uncalibrated_ece_two_bins']:.4f} | {m['hypothetical_long_trades']} |" for name,m in metrics.items()]
    text += ['', 'These small, dependent provisional outcomes do not establish predictive advantage. Most models classify every test event as nonpositive at the fixed 0.5 threshold; their 68.75% accuracy equals the majority-class result. The volume/debt specification selected one losing event: stock return after assumed 20/50/100 bp round-trip costs was −2.43% / −2.73% / −3.23%. These are event-level hypothetical returns, not portfolio performance. No fitted calibration or independent validation is claimed.','',
        '## Twenty-case reasoning diagnostic','',
        f"References were frozen at {evaluation['reference_frozen_at']} before model responses. All 20 source-backed cases now have retained judgments. The final omitted case was requested separately and replayed offline; rejected drafts remain evaluation-only. Exact source-span checks passed 20/20; conditional direction agreed with the broad allowed reference sets 20/20; strict issuer-name recall was 18/20; abstention agreement 18/20.",'',
        'These are coding-agent-reference diagnostics, not independent economic accuracy. The issuer-name matcher misses two historically valid Kalpataru Power Transmission names because the registry uses the newer legal name. Direction sets allow uncertainty and are deliberately broad. Unknown materiality and null probability are enforced by schema, so their 20/20 counts are not learned quality. Matching a quoted span does not verify every narrative claim. Unsupported-claim rates and financial reasoning correctness still require semantic review; no independent 20-case gold set exists. Routine listing and auditor controls cover irrelevant catalysts, but no quantitatively established financially immaterial case was available. Historical pretraining leakage remains possible.','',
        '## Runtime capability and limits','',
        '- NSE, RBI and PIB feed acquisition ran inside SignalDesk without coding-agent search. PIB supplied 20 items without publication times; all were quarantined. BSE is not an enabled tested connector.','- KEC and IRCON official indexes were acquired at runtime. KEC yielded a financial-index lead and IRCON yielded annual/financial report links; their publication timing and newer financial contents remain unverified. Index discovery is not a successful financial refresh.','- Direct issuer names and business claims can be extracted from acquired filings. General unfamiliar-product/company web search remains unavailable. Fixed-source coverage is incomplete; unsupported indirect discovery is deferred.','- Classification, retrieval, economic reasoning, financial critique, memory candidate retrieval and paper decisions use runtime code and the task-qualified model router. Current service/quotation failures and free-tier safety limits prevented most fresh investigations from completing.','- Historical memory candidates are not automatically validated comparable economic mechanisms. LLM hypotheses do not replace the historical learner.','- Assessments, including exclusions and abstentions, are append-only. Company hypotheses would create 30-minute, 1-session, 5-session and 20-session observation tasks. Entry cannot precede completion plus one minute. No company hypothesis completed here, so there are no such tasks yet; the observer correctly reports zero, not fabricated pending outcomes.','- Future daily observations use benchmark session order and refuse missing/conflicting stock bars; intraday series, corporate-action adjustments, sector benchmarks and execution realism remain unresolved. Existing historical prices were explicitly reused; no fresh SmartAPI acquisition is claimed in this pass.','- All model usage below is actual local request accounting, including failures and the reasoning evaluation. It is not a provider quota-remaining query. Two final reasoning requests returned HTTP 503, after which the model safety budget was exhausted.','',
        '| Model | Requests in reporting window | HTTP 200 | Reported input tokens | Reported output tokens |','| --- | ---: | ---: | ---: | ---: |']
    text += [f"| {name} | {m['requests']} | {m['http_200']} | {m['reported_input_tokens']} | {m['reported_output_tokens']} |" for name,m in by_model.items()]
    text += ['',f"Request window starts {start}; older model demonstrations are excluded. Local current provider-day reservations: `{json.dumps(reservations,sort_keys=True)}`. Reservations without a response record: {unreturned}; their usage is unknown and remains conservatively reserved.",'',
        '## Reproduce without starting a server','',
        '```powershell',
        '# Fresh bounded public acquisition + inference (uses free allowance)',
        '.venv\\Scripts\\python.exe -m tools.run_research_session --max-requests 16 --max-documents 10 --max-calls 18 --feed-limit 30',
        '# Explicit retained-feed resume after provider availability/quota recovery',
        '.venv\\Scripts\\python.exe -m tools.run_research_session --resume research/results/prospective/current.json --max-requests 1 --max-documents 12 --max-calls 4 --feed-limit 30',
        '# Offline replay and audit',
        '.venv-research\\Scripts\\python.exe -m tools.expand_historical_learning',
        '.venv\\Scripts\\python.exe -m tools.evaluate_intelligence --execute --max-calls 0',
        '.venv\\Scripts\\python.exe -m tools.observe_prospective',
        '.venv\\Scripts\\python.exe -m tools.report_research_progress',
        '```','',
        'Read-only application endpoint: `/api/research/progress` when the user deliberately starts the application. It reads retained results and performs no acquisition or inference. Servers, continuous collectors, external Telegram delivery and trading remain stopped/disabled.','',
        'Verification snapshot for this change: `python -m unittest discover -s tests` ran 164 tests, with 163 passing and one skipped; `npm run build` passed. Ports 3000, 3001, 3002 and 5173 were checked and had no listeners. The original scorecard and experiment SHA-256 checks passed. These checks verify software behavior, not economic intelligence or market predictability.','',
        'Next work: resume the retained prospective queue when a qualified reasoning model is available; acquire source-compatible financial evidence for a third historical issuer; independently review a small evaluation/label subset. Preserve the original findings and report failures alongside any successful hypotheses.']
    (out/'RESEARCH_PROGRESS.md').write_text('\n'.join(text)+'\n',encoding='utf-8')
    print(json.dumps({'prospective':counts,'historical':value['historical'],'model_requests_in_window':len(calls)},ensure_ascii=False))
    return value


if __name__=='__main__':build()
