"""One bounded paper pass; offline by default. Never starts a listener/collector."""
import argparse
import json
from pathlib import Path
from server import business_intelligence as bi, research_store as store
from server.public_research import PublicResearch, initialize, schedule, SOURCES


def previews(path, analyses, cycles):
    initialize(path)
    latest={a['event_source']['source_id']:a for a in analyses}
    items=[]
    for analysis in latest.values():
        gaps=schedule(path,analysis)
        cycle=next((c for c in cycles.get('cycles',[]) if c['analysis_id']==analysis['id']),{})
        hypotheses=analysis['reasoning']['hypotheses']
        value={'analysis_id':analysis['id'],'prepared_at':store.stamp(),'kind':'paper_research_preview',
            'mode':'historical_reconstruction_not_a_prospectively_recorded_prediction',
            'news':analysis['development'],'source':analysis['event_source'],
            'affected_companies':hypotheses,'fundamental_significance':'conditional_hypothesis' if hypotheses else 'insufficient_evidence',
            'financial_materiality':'undetermined','supporting_evidence':analysis['retrieval']['claims'],
            'contradictory_evidence_and_unknowns':analysis.get('financial_review'),
            'freshness_requests':gaps,'historical_evidence':cycle.get('historical_comparisons',[]),
            'post_event_observations_separate_from_prediction':cycle.get('subsequent_outcomes',[]),
            'evidence_quality':'Tier C provisional, not independently verified',
            'decision':'retain_and_observe' if hypotheses else 'abstain',
            'decision_reason':'Current materiality and market probability remain unvalidated.' if hypotheses else analysis['reasoning']['abstention_reason'],
            'market_reaction_probability':None,'external_delivery':False,'real_trading':False,
            'scope_checks':['Loan-book composition is not total asset composition.',
                'Subsidiary activity is not automatically parent geographic exposure.',
                'Manufacturing presence is not proof of restricted component use.',
                'US automotive regulation must not be extended to other jurisdictions.',
                'Publication, effective date, anticipation and incremental information are distinct.']}
        value['id']=store.fingerprint({k:v for k,v in value.items() if k!='prepared_at'})
        with store.connect(path) as db:
            db.execute('INSERT OR IGNORE INTO research_paper_previews VALUES(?,?,?)',
                       (value['id'],value['prepared_at'],store.encode(value)))
            value=json.loads(db.execute('SELECT payload FROM research_paper_previews WHERE id=?',(value['id'],)).fetchone()[0])
            for h in hypotheses:
                task={'preview_id':value['id'],'company_id':h['company_id'],'event_cutoff':analysis['event_source']['public_at'],
                      'event_source_id':analysis['event_source']['source_id'],
                      'horizons_sessions':[1,5,20],'mode':'historical_backfill_not_live_forecast',
                      'requirements':['Instrument continuity','Aligned market/sector benchmark','Adjustment checks','Liquidity/cost assumptions']}
                existing=db.execute('''SELECT o.id FROM research_outcome_observations o
                    JOIN research_paper_previews p ON p.id=o.preview_id
                    WHERE json_extract(p.payload,'$.source.source_id')=?
                    AND json_extract(o.payload,'$.company_id')=?
                    AND json_extract(o.payload,'$.event_cutoff')=? ORDER BY o.id''',
                    (task['event_source_id'],task['company_id'],task['event_cutoff'])).fetchall()
                if existing:
                    for duplicate in existing[1:]:
                        db.execute("UPDATE research_outcome_observations SET state='superseded_duplicate_request' WHERE id=?",(duplicate['id'],))
                else:
                    identity={k:task[k] for k in ['event_source_id','company_id','event_cutoff','horizons_sessions']}
                    db.execute('INSERT OR IGNORE INTO research_outcome_observations VALUES(?,?,?,?)',
                               (store.fingerprint(identity),value['id'],'pending_identity_prices_adjustment_checks',store.encode(task)))
        items.append(value)
    return items


def run(*,acquire=False,infer=False,max_requests=6,max_calls=4,providers=('nse','rbi','pib','bse'),path=None,results=None):
    path=path or bi.DB;results=Path(results or bi.RESULTS)
    with store.connect(path,readonly=True) as db:
        analyses=[json.loads(r[0]) for r in db.execute('SELECT payload FROM research_economic_analyses ORDER BY created_at')]
    cycle_path=bi.RESULTS/'intelligence_cycles.json'
    cycles=json.loads(cycle_path.read_text(encoding='utf-8')) if cycle_path.exists() else {}
    items=previews(path,analyses,cycles)
    client=PublicResearch(path,max_requests=max_requests) if acquire else None
    refreshed=[];feeds=[];extractions=[]
    if client:
        with store.connect(path,readonly=True) as db:
            tasks=[dict(r) for r in db.execute("SELECT * FROM research_evidence_refresh WHERE state IN ('pending','metric_checks_pending') ORDER BY company,cutoff DESC")]
        for task in tasks[:3]:
            if client.requests>=max_requests:break
            request=json.loads(task['payload']);result=client.refresh(request)
            result['task_id']=task['id'];refreshed.append(result)
            with store.connect(path) as db:
                examined=sorted(set(result.get('examined_urls',[])+[d['url'] for d in result['documents']]))
                db.execute('UPDATE research_evidence_refresh SET state=?,payload=? WHERE id=?',
                           ('metric_checks_pending' if any(d.get('financial_relevance_candidate') for d in result['documents']) else 'pending',
                            store.encode({**request,'examined_urls':examined,'last_attempt':result}),task['id']))
        for provider in providers:
            if client.requests>=max_requests:break
            feeds.append(client.news(provider))
    if infer:
        from server.gemini import Gemini
        model=Gemini(max_calls=max_calls,max_output_tokens=4096)
        for row in refreshed:
            for doc in row['documents']:
                if not doc.get('financial_relevance_candidate'):continue
                if model.calls>=max_calls:break
                try:
                    pack=bi.source_pack(bi.read_source(path,doc['source_id']),doc['public_at'],max_chars=16000,
                        focus='Domestic loan-book repricing, repo-linked loans, deposit costs, reporting period and scope')
                    profile=bi.extract_profile(model,path,row['company_id'],[pack],research_focus='Current reported periods and scope; newer filing does not imply newer loan composition.')
                    extractions.append({'source_id':doc['source_id'],'accepted_provisional_claims':len(profile['claims']),
                                        'status':'provisional_extraction_not_independent_verification'})
                except Exception as exc:extractions.append({'source_id':doc['source_id'],'status':'deferred','reason':str(exc)[:350]})
    with store.connect(path,readonly=True) as db:
        receipts=[dict(r) for r in db.execute('SELECT url,sha256,collected_at FROM research_receipts ORDER BY collected_at DESC')
                  if r['url'].startswith(('https://data.sec.gov/submissions/','https://www.sec.gov/Archives/edgar/data/1103838/'))
                  or r['url'] in {s['url'] for s in SOURCES.values() if s['url']}][:40]
    value={'created_at':store.stamp(),'mode':'bounded_paper_research','acquisition_requested':acquire,
        'model_inference_requested':infer,'source_attempts':client.attempts if client else [],
        'financial_refresh_results':refreshed,'feed_results':feeds,'extractions':extractions,'previews':items,
        'retained_official_source_receipts':receipts,'receipt_note':'Retained source receipts are audit evidence, not fresh requests in this run.',
        'search_capability':'Runtime SEC issuer-index lookup and official IR links/feeds; general web/product-to-company search unavailable.',
        'free_search_api_quota':'No paid/general search API configured; public source availability and site rules govern requests.',
        'unseen_20_case_evaluation':'Not executed or independently reviewed; no quality metrics claimed.',
        'external_delivery':False,'real_trading':False,'server_started':False}
    results.mkdir(parents=True,exist_ok=True)
    run_dir=bi.ROOT/'runtime/paper-research/runs' if path==bi.DB else results/'runs'
    run_dir.mkdir(parents=True,exist_ok=True)
    (run_dir/(store.fingerprint(value)+'.json')).write_text(json.dumps(value,indent=2,ensure_ascii=False),encoding='utf-8')
    (results/'paper_research.json').write_text(json.dumps(value,indent=2,ensure_ascii=False),encoding='utf-8')
    (results/'PAPER_RESEARCH.md').write_text('# Bounded paper research readiness\n\n'
        f"Snapshot: {value['created_at']}. {len(items)} historical previews; no prospective prediction is claimed.\n\n"
        + f"This pass: {len(value['source_attempts'])} document requests. Retained audit receipts: {len(receipts)} (including previous passes; not fresh requests here). No independently verified financial facts or market probabilities are created by this pass.\n\n"
        + '\n'.join(f"- {r['company_id']}: {r['status']}; {len(r['documents'])} retained disclosures; {'; '.join(r['gaps'])}" for r in refreshed)
        + '\n\nAcquisition is bounded and source-specific. Unknown dates, stale metrics, blocked sources and unconfigured companies remain explicit gaps. No general unattended search or 20-case independent benchmark is claimed.\n\n'
        + 'LLMs supply sourced hypotheses. Historical outcomes and statistical learning remain separate; probabilities are unavailable. The 35-event study and verified-label gates are unchanged.\n',encoding='utf-8')
    return value


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--acquire',action='store_true');p.add_argument('--infer',action='store_true')
    p.add_argument('--max-requests',type=int,default=6);p.add_argument('--max-calls',type=int,default=4)
    p.add_argument('--providers',default='nse,rbi,pib,bse')
    args=p.parse_args()
    if args.infer and not args.acquire:p.error('--infer requires --acquire in this bounded pass')
    selected=args.providers.split(',') if args.providers else []
    if any(v not in SOURCES for v in selected):p.error('Unconfigured public provider')
    value=run(acquire=args.acquire,infer=args.infer,max_requests=args.max_requests,max_calls=args.max_calls,providers=selected)
    print(json.dumps({'historical_previews':len(value['previews']),'source_requests':len(value['source_attempts']),
                      'refresh_results':[{k:r[k] for k in ['company_id','status','freshness_resolved']} for r in value['financial_refresh_results']]}))


if __name__=='__main__':main()
