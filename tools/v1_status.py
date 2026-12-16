"""Write a measured V1 snapshot and held paper previews. No inference/delivery."""
import html
import json
from collections import Counter
from server import business_intelligence as bi,research_store as s,product as p,news_importance as gate


def main():
    cases=[];attempts={}
    for f in (bi.ROOT/'runtime/v1-review').glob('*.json'):
        run=json.loads(f.read_text(encoding='utf-8'))
        for a in run.get('actual_model_attempts',[]):attempts[a['id']]=a
    with s.connect(p.LIVE,readonly=True) as db:
        rows=db.execute("SELECT j.payload,n.payload event FROM live_jobs j JOIN live_news n ON n.id=j.event_id WHERE j.stage='resolution' AND j.state='completed'").fetchall()
    target={'Entero Healthcare Solutions Limited','Fusion CX Limited','Cupid Limited','Sundrex Oil Company Limited'}
    for row in rows:
        event=json.loads(row['event']);job=json.loads(row[0]);assessment=job.get('assessment')
        if not assessment or event['title'] not in target:continue
        a=assessment['analysis'];review=a.get('financial_review') or {};importance=job.get('importance') or event.get('importance')
        cases.append({'company':event['title'],'event_id':event['id'],'assessment_id':assessment['id'],
            'supersedes':assessment.get('supersedes_assessment_id'),'frozen_at':assessment['frozen_at'],
            'source_url':event['url'],'development':a['development'],'reasoning':a['reasoning'],
            'financial_review':review,'automatic_review_passed':a.get('financial_review_status')=='completed' and not review.get('unsupported_or_overstated_claims'),
            'independently_verified':False,'importance_decision':importance['decision'],
            'importance_reason':importance['reason'],'evidence_actions':a.get('resolution',{}).get('evidence_actions',[]),
            'historical_candidates':a.get('historical_memory_candidates',[]),
            'actual_models':assessment['actual_models'],'telegram_preview_html':gate.render(event,importance,event.get('fast_fact'),a)})
    summary={'as_of':s.stamp(),'pipeline':p.pipeline(),'bounded_demonstration_cases':cases,
        'distinct_model_requests_in_bounded_runs':len(attempts),'requests_by_model':dict(Counter(a['model'] for a in attempts.values())),
        'request_outcomes':dict(Counter(a['status'] for a in attempts.values())),
        'measured_provider_seconds':round(sum(a.get('latency_seconds',0) for a in attempts.values()),3),
        'known_issues':['Initial correction attempts hit a source_id adapter bug, fixed and regression checked.',
            'Three overlarge prompts had no qualified complex model available; focused evidence inputs fixed the bottleneck without changing qualification.',
            'Two multi-document profile requests were rejected for non-exact quotes; no claims from rejected responses were accepted.',
            'Automatic critique is not independent verification; Entero ownership percentage and parent-level financial materiality remain unknown.'],
        'telegram_manually_sent':False,'predictive_probabilities_enabled':False,'original_studies_changed':False,
        'v1_complete':False,'completion_blocker':'No new qualifying selective Telegram alert in the bounded demonstration; broader indirect discovery and reliable daily useful output remain unproven. This is independent of predictive model validation.'}
    folder=bi.RESULTS;(folder/'v1_status.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    body='<html><head><meta charset="utf-8"><title>SignalDesk held paper previews</title></head><body><h1>Actual research previews — withheld</h1><p>Generated from retained real sources. These are not sent alerts or validated predictions.</p>'
    for c in cases:body+='<hr><h2>'+html.escape(c['company'])+'</h2><div>'+c['telegram_preview_html'].replace('\n','<br>')+'</div>'
    (folder/'V1_PREVIEWS.html').write_text(body+'</body></html>',encoding='utf-8')
    print(json.dumps({k:v for k,v in summary.items() if k in ('as_of','pipeline','distinct_model_requests_in_bounded_runs','requests_by_model','request_outcomes','measured_provider_seconds')}))


if __name__=='__main__':main()
