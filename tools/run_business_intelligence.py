"""Explicit bounded inference; offline replay by default. Never starts a listener."""
import argparse
import json
import re
import sys
from collections import Counter

from server import research_store as store
from server import business_intelligence as bi
from server.gemini import Gemini

MANIFEST = bi.ROOT / 'research/business-intelligence-study.json'
STATE = bi.ROOT / 'runtime/business-intelligence-run.json'


def prepare_companies():
    documents = json.loads((bi.ROOT/'runtime/historical/epc-text.json').read_text(encoding='utf-8'))
    companies = json.loads((bi.ROOT/'research/universe.json').read_text())['companies']
    packs = []
    for company in companies:
        rows = [d for d in documents if d['company'] == company['id'] and d.get('public_at')]
        before = [d for d in rows if d['public_at'] < '2025-01-01']
        # Identical selection policy for every company; select evidence, not answers.
        candidates = before or rows
        ranked = sorted(candidates, key=lambda d: (-len(re.findall(
            r'subsidiar|product|segment|geograph|customer|supplier|raw material|capacity|revenue', d['text'], re.I)), d['id']))[:2]
        evidence, errors = [], []
        for doc in ranked:
            try:
                evidence.append(bi.source_pack(bi.read_source(bi.DB, doc['id']), doc['public_at'], max_chars=14000))
            except Exception as exc:
                errors.append({'source_id': doc['id'], 'reason': str(exc)})
        packs.append({'company_id': company['id'], 'company_name': company['name'], 'documents': evidence,
            'preparation_errors': errors, 'historical_selection': 'Prefer before 2025; otherwise later evidence explicitly excluded from earlier events'})
    # Extra cross-industry evidence remains separate from the fixed 12-company order universe.
    if MANIFEST.exists():
        for company in json.loads(MANIFEST.read_text())['additional_company_documents']:
            evidence, errors = [], []
            for doc in company['documents']:
                if not doc.get('source_id'):
                    errors.append({'source_url': doc['url'], 'reason': 'Not acquired'})
                    continue
                evidence.append(bi.source_pack(bi.read_source(bi.DB, doc['source_id']), doc.get('public_at'), max_chars=16000))
            packs.append({'company_id': company['company_id'], 'company_name': company['name'],
                'documents': evidence, 'preparation_errors': errors})
    output = bi.ROOT/'runtime/business-intelligence-packs.json'
    output.write_text(json.dumps(packs, indent=2, ensure_ascii=False), encoding='utf-8')
    return packs


def acquire():
    from tools.epc_backfill import Acquisition, ALLOWED
    # Exact public host extension, not model-directed arbitrary browsing.
    ALLOWED.update({'www.govinfo.gov', 'www.rbi.org.in', 'static-assets.tatamotors.com',
        'www.tatamotors.com', 'media.jlr.com'})
    manifest = json.loads(MANIFEST.read_text())
    client = Acquisition(bi.DB)
    specs = manifest['events'] + [doc for c in manifest['additional_company_documents'] for doc in c['documents']]
    for spec in specs:
        if spec.get('source_id'):
            continue  # Explicit retained-source replay; --acquire only acquires missing sources.
        try:
            content, content_type, reused = client.fetch(spec['url'], reuse=False)
            sid = 'economic-source-' + store.fingerprint(content)[:24]
            store.source(bi.DB, sid, 'economic_research_public_source', spec['url'], content,
                {'public_at': spec.get('public_at'), 'publication_basis': spec['publication_basis'],
                 'first_disclosure_verified': False}, content_type)
            spec.update(source_id=sid, source_sha256=store.fingerprint(content),
                acquired_at=store.stamp(), acquisition='fresh_public_request', reused=reused)
            spec.pop('acquisition_error', None)
            print(json.dumps({'source': sid, 'status': 'acquired', 'bytes': len(content)}), flush=True)
        except Exception as exc:
            spec['acquisition_error'] = {'type': type(exc).__name__, 'message': str(exc)[:700], 'at': store.stamp()}
            print(json.dumps({'source_url': spec['url'], 'status': 'failed', 'reason': str(exc)[:200]}), flush=True)
        MANIFEST.write_text(json.dumps(manifest, indent=2), encoding='utf-8')


def scenario_summary(scenario):
    fraction=scenario.get('loan_book_fraction_assumption',scenario.get('asset_fraction_assumption'))
    return (f"Deterministic scenario for {scenario['company_id']}: {100*fraction:.1f}% disclosed repo-linked standalone domestic loan-book share "
            f"times {scenario['benchmark_change_bps']:+.1f}bp policy change = {scenario['annualized_gross_yield_change_on_loan_book_bps']:+.1f}bp "
            'annualized gross yield change on that loan book before funding offsets. The historical loan mix is held constant; '
            'full immediate repricing is assumed. This is not current asset composition or a verified net-earnings estimate.')


def report(state):
    logs = [json.loads(p.read_text(encoding='utf-8')) for p in (bi.ROOT/'runtime/inference/gemini').glob('*.json')]
    logs = [r for r in logs if r.get('provider')=='gemini' and r.get('id') and r.get('model')]
    # Older bounded-retry attempts remain actual attempts even when only the final
    # failure reached invoke(). Synchronize immutable public attempt logs, never fabricate.
    with store.connect(bi.DB) as db:
        for record in logs:
            if record.get('quality_probe'):continue  # benchmarks do not become research events or training claims
            task=record.get('task') or record.get('schema_title') or record['request'].get('generationConfig',{}).get('responseJsonSchema',{}).get('title')
            if not task:continue  # Initial access probes have a separate count.
            record={**record,'task':task}
            db.execute('INSERT OR IGNORE INTO research_generative_calls VALUES(?,?,?,?,?)',
                (record['id'],record['created_at'],record['role'],record['model'],store.encode(record)))
    with store.connect(bi.DB, readonly=True) as db:
        claims = [json.loads(r[0]) for r in db.execute('SELECT payload FROM research_generated_claims ORDER BY company,id')]
        analyses = [json.loads(r[0]) for r in db.execute('SELECT payload FROM research_economic_analyses ORDER BY created_at')]
        calls = [json.loads(r[0]) for r in db.execute('SELECT payload FROM research_generative_calls ORDER BY created_at')]
    for claim in claims:
        claim['current_ontology_flags'] = bi.claim_issues(claim)
        claim['retrieval_eligible_under_ontology_checks'] = not bool(claim['current_ontology_flags'])
    classifications = []
    for call in calls:
        if call['role'] != 'classification' or not call.get('application_schema_valid'):
            continue
        evidence = (call.get('input_evidence') or json.loads(call['request']['contents'][0]['parts'][0]['text']))['documents']
        try:
            development = bi.Development.model_validate(call['output'])
            for cite in development.evidence:
                bi.check_citation(cite, evidence)
            classifications.append({'call_id':call['id'], 'development':development.model_dump(),
                'source':{k:v for k,v in evidence[0].items() if k!='pages'},
                'retrieval_preview':bi.retrieve_claims(bi.DB,development.model_dump(),evidence[0]['public_at'],limit=12),
                'economic_reasoning_completed':any(a['classification_call_id']==call['id'] for a in analyses)})
        except (ValueError, KeyError):
            continue
    def task(call):
        return call.get('task') or call.get('schema_title') or call['request'].get('generationConfig',{}).get('responseJsonSchema',{}).get('title')
    stage_tasks={'extraction':{'Profile'},'classification':{'Development'},'economic_reasoning':{'Reasoning'},
        'financial_analysis':{'FinancialReview'},'active_research':{'ResearchPlan','Selection','Publication'},
        'historical_comparability':{'Comparability'}}
    cycle_file=bi.RESULTS/'intelligence_cycles.json'
    cycles=json.loads(cycle_file.read_text(encoding='utf-8')) if cycle_file.exists() else None
    value = {'available': True, 'created_at': store.stamp(), 'scope': 'Bounded generative research, not a validated intelligence system',
        'counts': {'runtime_model_attempts': len(calls),
            'total_inference_attempts_including_access_probes':len(logs),
            'schema_valid_responses': sum(r.get('application_schema_valid', False) for r in calls),
            'retained_claim_versions': len(claims), 'companies_with_generated_claims': len(set(r['company_id'] for r in claims)),
            'ontology_quarantined_claim_versions': sum(bool(r['current_ontology_flags']) for r in claims),
            'ontology_eligible_claim_versions': sum(not r['current_ontology_flags'] for r in claims),
            'companies_with_ontology_eligible_claims': len({r['company_id'] for r in claims if not r['current_ontology_flags']}),
            'completed_economic_analyses': len(analyses), 'independently_verified_generated_claims': 0,
            'unique_analyzed_developments':len({a['event_source']['source_id'] for a in analyses}),
            'validated_market_probabilities': 0},
        'configured_models': {role:next((m for m in chain if role in registry['models'][m]['qualified_tasks']),None)
                             for registry in [json.loads((bi.ROOT/'research/model-registry.json').read_text())]
                             for role,chain in registry['routes'].items()},
        'claims': claims, 'analyses': analyses, 'run': state, 'classified_developments':classifications,
        'stage_status': {stage:{'attempts':sum(task(r) in tasks for r in calls),
            'schema_valid_responses':sum(task(r) in tasks and r.get('application_schema_valid',False) for r in calls)}
            for stage,tasks in stage_tasks.items()},
        'intelligence_cycles':cycles,
        'model_routing':json.loads((bi.RESULTS/'model_routing.json').read_text(encoding='utf-8')) if (bi.RESULTS/'model_routing.json').exists() else None,
        'quota_state':json.loads((bi.ROOT/'runtime/inference/gemini/quota-state.json').read_text()) if (bi.ROOT/'runtime/inference/gemini/quota-state.json').exists() else {},
        'active_research_artifacts':[{**json.loads(p.read_text(encoding='utf-8')),'artifact':p.name}
            for p in sorted((bi.ROOT/'runtime/active-research').glob('*.json'))
            if '-plan-' in p.name or '-selection-' in p.name or '-extraction-' in p.name],
        'profiles': [json.loads(p.read_text(encoding='utf-8')) for p in sorted((bi.ROOT/'runtime/inference/profiles').glob('*.json'))],
        'call_summary': [{**{k:r.get(k) for k in ['id','created_at','role','model','status','http_status',
            'configured_primary_model','explicit_model_override','attempt_index',
            'requested_model','fallback_reason','task_id','prompt_version','schema_version','validation_result','latency_seconds',
            'application_schema_valid','usage','sanitized_message','sanitized_response']},'task':task(r)} for r in calls],
        'standalone_financial_critiques': [{'call_id':r['id'],'output':r.get('output'),
            'status':'automated_critique_not_independent_verification'} for r in calls
            if r['role']=='financial_analysis' and r.get('application_schema_valid')],
        'limitations': [
            'Exact-span matching and JSON validation do not establish semantic correctness or independent verification.',
            'Documents are selected by bounded generic page ranking; omitted pages and uncollected sources limit discovery.',
            'Publication bounds and entity continuity remain provisional; intrinsic LLM pretraining leakage cannot be ruled out.',
            'Lexical retrieval is a transparent initial baseline; semantic recall and multi-hop entity normalization need evaluation.',
            'No independent gold reasoning set, discovery accuracy, direction accuracy or probability calibration is established.',
            'External-event outcomes are descriptive and adjustment-unverified; missing identities and series remain explicit gaps.',
            'Model listing is not proof of inference quota. Free tier is user-declared; no account billing entitlement is independently verified.',
            'The existing 35-event order experiment, independent verification gates and manual-rule baseline remain separate.'
        ], 'external_delivery': False, 'real_trading': False}
    (bi.RESULTS/'autonomous_business.json').write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding='utf-8')
    review = {'status': 'unchecked_independent_review_packet', 'claims': [
        {'claim': r, 'reviewer': None, 'reviewed_at': None, 'semantic_entailment': None,
         'entity_and_scope_correct': None, 'original_publication_verified': None,
         'independently_approved': False} for r in claims],
        'model_reasoning_gold_labels': None,
        'note': 'Do not treat the agent, source quote matching or a second model as an independent reviewer.'}
    review_path = bi.ROOT/'runtime/reviews/generative-business-review.json'
    # Preserve any independently completed packet; create a version keyed by evidence.
    versioned = review_path.with_name(review_path.stem+'-'+store.fingerprint([r['id'] for r in claims])[:12]+'.json')
    if not versioned.exists():
        versioned.write_text(json.dumps(review, indent=2, ensure_ascii=False), encoding='utf-8')
    lines = ['# Runtime business intelligence study', '', 'Actual bounded Gemini requests; no server or collector started.', '',
        'Operational follow-up: [bounded paper previews and automatic financial-freshness requests](PAPER_RESEARCH.md). Runtime SEC/NSE/RBI acquisition is source-specific; general unattended company discovery and a replacement current ICICI repo-linked percentage remain unresolved. The LLM does not replace the historical learner.', '',
        'The earlier business graph is a manually authored baseline. The claims below are generated at runtime from supplied public source text, with exact-span checks. They are not independently verified.', '',
        '| Measure | Actual count |', '| --- | ---: |']
    lines += [f'| {k.replace("_", " ")} | {v} |' for k,v in value['counts'].items()]
    lines += ['', '## Coverage', '', '| Company | Retained generated claim versions |', '| --- | ---: |']
    lines += [f'| {k} | {v} |' for k,v in sorted(Counter(r['company_id'] for r in claims).items())]
    lines += ['', '## Actual attempts and blockers', '']
    lines += ['Runtime-stage status (schema validity is not semantic correctness):', '',
        '```json',json.dumps(value['stage_status'],indent=2),'```','']
    for r in calls:
        if r['status'] != 'generated_pending_application_validation':
            lines += [f"- `{r['model']}` / `{r['stage']}` / HTTP {r.get('http_status','unavailable')}: {r['status']}. {r.get('sanitized_message','')} Log `{r['id']}`."]
    for c in classifications:
        lines += ['', '### Actual classification: '+c['development']['title'],
            f"[Retained official source]({c['source']['source_url']}). Runtime status: {c['development']['status']}. Economic reasoning completed: {c['economic_reasoning_completed']}.",
            '', c['development']['economic_development'],
            '', f"Point-in-time lexical retrieval preview: {len(c['retrieval_preview']['claims'])} claims; exclusions {store.encode(c['retrieval_preview']['excluded'])}. This is not a completed economic analysis."]
    for r in state.get('steps', []):
        lines += ['- ' + store.encode(r)]
    by_id={r['id']:r for r in calls}
    latest={a['event_source']['source_id']:a for a in analyses}
    lines += ['', '## Completed runtime study cycles', '',
        'A completed execution contains interpretation, retrieved company evidence, generated hypotheses or abstention, and a separate financial critique. It is not an independently verified correct economic conclusion. The critique may use the same model.',
        '', 'Active research uses actual model-authored queries and source selections. Queries were executed through the coding agent search bridge; the unattended local app has no free search connector. Search snippets and current rankings are never historical relationship evidence.', '']
    for analysis in latest.values():
        cycle=next((c for c in (cycles or {}).get('cycles',[]) if c['analysis_id']==analysis['id']),None)
        dev=analysis['development']
        lines += ['', '## ' + analysis['development']['title'], '',
            f"[Official source]({analysis['event_source']['source_url']}); publication bound {analysis['event_source']['public_at']}.",
            '',dev['economic_development'],
            '',f"Status: {dev['status']}. Effective dates reported: {', '.join(dev['effective_dates_as_reported']) or 'Unknown'}. These dates and availability bounds remain provisional; the source is not necessarily first disclosure.",
            '',f"Model interpretation of prior knowledge/anticipation: {dev['previously_known_or_anticipated']}",
            '', 'Actual stage models: '+', '.join(f"{role}: `{by_id[cid]['model']}` (call `{cid}`)" for role,cid in
                [('interpretation',analysis['classification_call_id']),('reasoning',analysis['reasoning_call_id']),('critique',analysis['financial_review_call_id'])] if cid in by_id), '']
        evidence={r['id']:r for r in analysis['retrieval']['claims']}
        for h in analysis['reasoning']['hypotheses']:
            lines += [f"### {h['company_id']}: {h['direction']}", '',h['mechanism'],
                '',f"Financial materiality: {h['materiality']}. Calibrated market probability: unavailable.",
                '', 'Assumptions: '+'; '.join(h['assumptions']),
                '', 'Counterarguments: '+'; '.join(h['counterarguments']),
                '', 'Unknowns: '+'; '.join(h['unknowns']), '', 'Source connections:']
            for cid in h['connection_claim_ids']:
                row=evidence[cid]
                lines += [f"- [{row['subject']} → {row['relationship']} → {row['object']}]({row['source_url']}), location {row['evidence']['page']}, known by {row['known_from']}, claim `{cid}`. Exact retained quote: {row['evidence']['quote']}"]
            lines += ['']
        if analysis['reasoning']['abstention_reason']:
            lines += ['Abstention: '+analysis['reasoning']['abstention_reason'],'']
        critique=analysis['financial_review']
        lines += ['### Financial challenge', '', 'Automated critique findings: '+'; '.join(critique['findings']),
            '', 'Potential overstatements or unsupported assumptions: '+'; '.join(critique['unsupported_or_overstated_claims']),
            '', 'Missing inputs: '+'; '.join(critique['missing_inputs']), '']
        if cycle:
            lines += ['### Historical evidence and consequences', '',
                'Historical candidate pool is deliberately small and researcher-selected. Runtime source interpretation and lexical retrieval do not prove causal or financial comparability. Prior outcomes are filtered to those observable before this subject event.']
            for prior in cycle['historical_comparisons']:
                lines += [f"- [{prior['event_id']}]({prior['source_url']}) — {prior['public_at']}; {prior['semantic_assessment']['relation']}, outcome-blinded semantic review: {prior['semantic_assessment']['explanation']}. Lexical score {prior['retrieval_score']:.4f} is not a probability. {prior['same_policy_chain_caveat']}"]
            if not cycle['historical_comparisons']:lines += ['- No eligible earlier comparison retrieved; no success rate or prediction inferred.']
            lines += ['', '| Company | Five-session Nifty-adjusted return, pp | Observation |', '| --- | ---: | --- |']
            for observation in cycle['subsequent_outcomes']:
                excess=observation.get('excess_return_pp')
                lines += [f"| {observation['company_id']} | {excess:+.4f}"+' | '+f"{observation['entry_day']} open to {observation['exit_day']} close; provisional, adjustment-unverified |" if excess is not None else
                    f"| {observation['company_id']} | Unavailable | {observation.get('reason','Not measured')} |"]
            lines += ['', 'These are subsequent descriptive observations, not attribution to this development, stock prediction accuracy, or strategy performance. Original price source hashes, aligned legs, timestamps and an illustrative 50bps cost scenario are retained in `intelligence_cycles.json`.',
                '', f"Confidence decision: **{cycle['confidence_assessment']['decision']}**. Verified earnings impact, independent reasoning accuracy and market-reaction probability remain unavailable."]
            for scenario in cycle['deterministic_financial_scenarios']:
                lines += ['',scenario_summary(scenario)]
    if cycles:
        lines += ['', '## Previously unused runtime controls', '',
            'The source-based reference constraints were frozen before these outputs and withheld from runtime inputs. They were prepared by the coding agent, not an independent expert. No discovery precision, direction accuracy or generalization percentage is claimed.', '',
            '```json',json.dumps(cycles.get('control_checks',[]),indent=2),'```','',
            '## Specific quality limitations', '']
        lines += ['- '+x for x in cycles.get('quality_limitations',[])]
    lines += ['', '## Limitations', ''] + ['- ' + item for item in value['limitations']]
    lines += ['', 'Replay: `.venv\\Scripts\\python.exe -m tools.run_business_intelligence`.',
        'Explicit network/inference options: `--acquire`, `--extract`, `--analyze`; bounded by `--max-calls` (default 6). Central routing automatically falls back only to task-qualified free models. Model-specific quota cooldowns and service circuits persist; authentication/project restrictions stop rotation. See [routing results](MODEL_ROUTING.md) and [implementation policy](../../../docs/MODEL_ROUTING.md). No background worker is running.',
        '', 'Complete-cycle replay: `.venv\\Scripts\\python.exe -m tools.complete_intelligence_cycles` (offline). `--resume-study` explicitly requests bounded remaining inference after quota availability; no server is started.']
    (bi.RESULTS/'AUTONOMOUS_BUSINESS.md').write_text('\n'.join(lines)+'\n', encoding='utf-8')
    return value


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--acquire', action='store_true')
    parser.add_argument('--extract', action='store_true')
    parser.add_argument('--analyze', action='store_true')
    parser.add_argument('--replay-extractions', action='store_true', help='Revalidate actual retained extraction responses offline; no new model calls')
    parser.add_argument('--resume-classification', action='store_true', help='Explicitly reuse a retained source-bound classification and request remaining stages')
    parser.add_argument('--companies', default='')
    parser.add_argument('--events', default='')
    parser.add_argument('--max-calls', type=int, default=6)
    registry = json.loads((bi.ROOT / 'research/model-registry.json').read_text(encoding='utf-8'))
    parser.add_argument('--classification-model',choices=sorted(registry['models']),default=None,help='Optional explicit preference; otherwise use the central qualified route')
    parser.add_argument('--timeout',type=int,default=50)
    parser.add_argument('--max-retries',type=int,default=1)
    args = parser.parse_args()
    bi.initialize(bi.DB)
    state = {'started_at': store.stamp(), 'call_budget': args.max_calls, 'steps': []}
    def checkpoint(step):
        state['steps'].append(step)
        STATE.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding='utf-8')
        report(state)
        print(json.dumps(step, ensure_ascii=False), flush=True)
    if args.acquire:
        acquire()
    if args.replay_extractions:
        with store.connect(bi.DB, readonly=True) as db:
            records = [json.loads(r[0]) for r in db.execute("SELECT payload FROM research_generative_calls WHERE role='extraction' ORDER BY created_at")]
        for record in records:
            if not record.get('application_schema_valid'):
                continue
            if (record.get('task') or record.get('schema_title') or record['request']['generationConfig']['responseJsonSchema'].get('title'))!='Profile':
                continue
            evidence = record.get('input_evidence') or json.loads(record['request']['contents'][0]['parts'][0]['text'])
            result = bi.validate_profile(bi.Profile.model_validate(record['output']), record['id'], bi.DB,
                evidence['company_id'], evidence['documents'])
            checkpoint({'company': evidence['company_id'], 'stage': 'offline_revalidation',
                'status': 'completed', 'accepted': len(result['claims']), 'rejected': len(result['rejected_claims'])})
    packs = prepare_companies()
    client = Gemini(max_calls=args.max_calls, max_output_tokens=6144,timeout=args.timeout,max_retries=args.max_retries,
        models={'classification':args.classification_model} if args.classification_model else None)
    if args.extract:
        selected = set(args.companies.split(',')) - {''}
        for company in packs:
            if selected and company['company_id'] not in selected:
                continue
            if not company['documents']:
                checkpoint({'company': company['company_id'], 'stage': 'extraction', 'status': 'no_retained_documents'})
                continue
            retained = bi.ROOT/'runtime/inference/profiles'/(company['company_id']+'-'+store.fingerprint(company['documents'])+'.json')
            if retained.exists():
                checkpoint({'company': company['company_id'], 'stage': 'extraction', 'status': 'explicit_retained_profile_reuse', 'path': str(retained.relative_to(bi.ROOT))})
                continue
            try:
                result = bi.extract_profile(client, bi.DB, company['company_id'], company['documents'])
                checkpoint({'company': company['company_id'], 'stage': 'extraction', 'status': 'completed',
                    'call_id': result['call_id'], 'accepted': len(result['claims']), 'rejected': len(result['rejected_claims']),
                    'unknown_dimensions': result['unknown_dimensions'], 'rejected_claims': result['rejected_claims']})
            except Exception as exc:
                checkpoint({'company': company['company_id'], 'stage': 'extraction', 'status': 'blocked', 'reason': str(exc)[:500]})
    if args.analyze:
        selected = set(args.events.split(',')) - {''}
        for event in json.loads(MANIFEST.read_text())['events']:
            if selected and event['id'] not in selected:
                continue
            try:
                pack = bi.source_pack(bi.read_source(bi.DB, event['source_id']), event['public_at'], max_chars=20000)
                pack['analysis_focus']=event['id']
                retained = None
                if args.resume_classification:
                    with store.connect(bi.DB, readonly=True) as db:
                        records = [json.loads(r[0]) for r in db.execute("SELECT payload FROM research_generative_calls WHERE role='classification' ORDER BY created_at DESC")]
                    for record in records:
                        if not record.get('application_schema_valid'):
                            continue
                        original = json.loads(record['request']['contents'][0]['parts'][0]['text'])['documents'][0]
                        if original['source_id'] == pack['source_id'] and original['source_sha256'] == pack['source_sha256']:
                            retained, pack = record, original
                            checkpoint({'event': event['id'], 'stage': 'classification', 'status': 'explicit_retained_response_reuse', 'call_id': record['id']})
                            break
                result = bi.analyze(client, bi.DB, pack, classification_record=retained)
                checkpoint({'event': event['id'], 'stage': 'analysis', 'status': 'completed', 'analysis_id': result['id']})
            except Exception as exc:
                checkpoint({'event': event['id'], 'stage': 'analysis', 'status': 'blocked', 'reason': str(exc)[:500]})
    result = report(state)
    print(json.dumps({'counts': result['counts'], 'external_delivery': False}, indent=2))


if __name__ == '__main__':
    main()
