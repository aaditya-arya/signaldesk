"""Bounded V1 correction audit. Never starts a service or sends Telegram."""
import argparse
import json
import time
from pathlib import Path
from server import product as p,live_paper as live,research_store as store,screening,business_intelligence as bi


def run(infer=False,max_calls=12,companies=None,revisit=False):
    started=time.monotonic();folder=bi.ROOT/'research/results/current';out=bi.ROOT/'runtime/v1-review';out.mkdir(exist_ok=True)
    with store.connect(p.LIVE,readonly=True) as db:
        jobs=[{**dict(r),'payload':json.loads(r['payload']),'event':json.loads(r['event'])} for r in db.execute(
            "SELECT j.*,n.payload event FROM live_jobs j JOIN live_news n ON n.id=j.event_id WHERE j.stage='deep' AND j.state='completed'")]
    targets=companies or ['Entero Healthcare Solutions Limited','Fusion CX Limited','Cupid Limited','Sundrex Oil Company Limited']
    report={'started_at':store.stamp(),'mode':'bounded_actual_correction' if infer else 'offline_audit_only',
        'before':p.pipeline(),'cases':[],'server_started':False,'telegram_sent':False,'real_trading':False}
    client=None
    if infer:
        from server.gemini import Gemini
        client=Gemini(max_calls=max_calls,timeout=45,max_retries=1,max_output_tokens=4096)
    for name in targets:
        row=next((r for r in jobs if r['event']['title']==name and r['payload'].get('assessment',{}).get('analysis')),None)
        if not row:continue
        parent=row['payload']['assessment'];event=row['event'];t=time.monotonic()
        entry={'company':name,'event_id':event['id'],'source_url':event['url'],'parent_assessment_id':parent['id'],
            'original_critique':parent['analysis'].get('financial_review'),'original_review_status':parent['analysis'].get('financial_review_status')}
        if client and client.calls<max_calls:
            key=live.queue(p.LIVE,event['id'],'resolution',payload={'parent_assessment':parent})
            with store.connect(p.LIVE,readonly=True) as db:existing=db.execute('SELECT state,payload FROM live_jobs WHERE id=?',(key,)).fetchone()
            if existing['state']=='completed' and not revisit:
                entry.update(status='retained_completed_revision_reused_explicitly',assessment=json.loads(existing['payload']).get('assessment'))
            elif existing['state']=='running':entry.update(status='already_claimed_by_live_worker')
            else:
                with store.connect(p.LIVE) as db:
                    if existing['state']=='completed':
                        payload=json.loads(existing['payload']);payload.setdefault('previous_correction_ids',[]).append(payload['assessment']['id'])
                        db.execute('UPDATE live_jobs SET payload=? WHERE id=?',(store.encode(payload),key))
                    db.execute('UPDATE live_jobs SET state=?,lease=?,attempts=attempts+1 WHERE id=?',('running',time.time()+900,key))
                job={'id':key}
                live.checkpoint(p.LIVE,job,'evidence_refresh','Bounded real-source correction audit')
                try:
                    a=screening.resolve_assessment(bi.DB,event,parent,client,progress=lambda phase,detail:live.checkpoint(p.LIVE,job,phase,detail))
                    pack=bi.source_pack(bi.read_source(bi.DB,event['document_source_id']),event['published_at'],max_chars=22000,max_pages=12)
                    gate=live.importance.assess(event,pack,event.get('fast_fact'),live.controls(p.LIVE),analysis=a['analysis'],
                        financial_context=(event.get('importance') or {}).get('financial_context'))
                    preview=live.importance.render(event,gate,event.get('fast_fact'),a['analysis'])
                    live.finish(p.LIVE,job,'completed',a['decision'],payload={'assessment':a,'importance':gate,'preview_html':preview})
                    entry.update(status='correction_completed',assessment=a,importance=gate,telegram_preview_html=preview)
                except Exception as exc:
                    live.finish(p.LIVE,job,'failed',str(exc)[:400],payload={'automatic_retry':False,'original_assessment_retained':True})
                    entry.update(status='blocked',reason=str(exc)[:500])
        else:entry['status']='inspected_not_inferred'
        entry['measured_seconds']=round(time.monotonic()-t,3);report['cases'].append(entry)
        print(json.dumps({'company':name,'status':entry['status'],'seconds':entry['measured_seconds'],
            'review_status':(entry.get('assessment',{}).get('analysis') or {}).get('financial_review_status'),
            'flags':(entry.get('assessment',{}).get('analysis') or {}).get('financial_review',{}),
            'reason':entry.get('reason')}),flush=True)
    report.update(completed_at=store.stamp(),measured_seconds=round(time.monotonic()-started,3),
        actual_model_attempts=client.attempts if client else [],after=p.pipeline(),predictive_advantage_validated=False)
    (out/(store.fingerprint(report)+'.json')).write_text(json.dumps(report,indent=2),encoding='utf-8')
    (folder/'v1_completion.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    return report


if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('--infer',action='store_true');a.add_argument('--max-calls',type=int,default=12);a.add_argument('--company',action='append');a.add_argument('--revisit-with-related-evidence',action='store_true',help='Explicit bounded manual reinspection after evidence/implementation correction; never an automatic loop')
    args=a.parse_args();run(args.infer,args.max_calls,args.company,args.revisit_with_related_evidence)
