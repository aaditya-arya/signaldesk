"""Replay retained original sources into reviewable decisions; never sends alerts.

--apply updates live notification metadata/queue decisions only. Frozen research
assessments, delivery receipts and the historical experiments remain unchanged.
"""
import argparse
import json
from collections import Counter
from pathlib import Path

from server import business_intelligence as bi, live_paper as live, news_importance as importance, research_store as store


def run(*, apply=False, path=None, research_path=None, results=None):
    path=Path(path or bi.ROOT/'runtime/live-paper.sqlite3');research_path=Path(research_path or bi.DB)
    results=Path(results or bi.RESULTS);results.mkdir(parents=True,exist_ok=True)
    settings=live.controls(path);review=[]
    comparison_file=results/'financial_version_comparison.json'
    comparison=json.loads(comparison_file.read_text()) if comparison_file.exists() else {}
    with store.connect(path,readonly=True) as db:
        rows=db.execute("SELECT n.payload FROM live_news n WHERE json_extract(n.payload,'$.document_source_id') IS NOT NULL ORDER BY n.published_at").fetchall()
        sent={r[0] for r in db.execute('SELECT event_id FROM live_alerts WHERE level=1')}
    for row in rows:
        event=json.loads(row[0]);source=bi.read_source(research_path,event['document_source_id'])
        if comparison.get('event_id')==event['id'] and comparison.get('clarification_source_sha256')==source['sha256'] and comparison.get('all_original_pages_exact_text_matches'):
            original=bi.read_source(research_path,comparison['source_id'])
            if original['sha256']==comparison['source_sha256']:event['financial_version_comparison']=comparison
        pack=bi.source_pack(source,event['published_at'],max_pages=600,max_chars=1000000)
        fact=live.factual_news(event,pack,settings)
        issuer=importance.identity(event,pack)
        financial=importance.context(research_path,issuer['company_id'],event['published_at'])
        assessment=importance.assess(event,pack,fact,settings,financial_context=financial)
        preview=importance.render(event,assessment,fact)
        item={'event_id':event['id'],'title':event['title'],'url':event['url'],'source_id':source['id'],
              'source_sha256':source['sha256'],'retained_source_replay_not_fresh_acquisition':True,
              'pages_or_blocks':pack['total_pages_or_blocks'],'characters_inspected':sum(len(p['text']) for p in pack['pages']),
              'previously_in_level1_outbox':event['id'] in sent,'importance':assessment,'corrected_preview_html':preview,
              'preview_only':True,'external_delivery':False}
        review.append(item)
        if apply:
            event.update(importance=assessment,fast_fact=fact,corrected_preview_html=preview)
            with store.connect(path) as db:
                db.execute('UPDATE live_news SET payload=? WHERE id=?',(store.encode(event),event['id']))
                if assessment['decision']=='suppress':
                    db.execute("UPDATE live_jobs SET state='suppressed',lease=0,reason=? WHERE event_id=? AND stage='deep' AND (state='pending' OR (state='completed' AND json_extract(payload,'$.assessment') IS NULL))",(assessment['reason'],event['id']))
    if apply:
        with store.connect(path) as db:
            db.execute("UPDATE live_alerts SET state='held_importance_review' WHERE level IN (1,2) AND state IN ('pending','retry') AND json_extract(payload,'$.importance.version') IS NOT ?",(importance.VERSION,))
    result={'created_at':store.stamp(),'policy':importance.VERSION,'preference':settings['alert_preference'],
            'reviewed_documents':len(review),'decisions':dict(Counter(r['importance']['decision'] for r in review)),
            'prior_level1_cases':[r for r in review if r['previously_in_level1_outbox']], 'documents':review,
            'note':'Retrospective notification-policy replay of retained originals; not new prospective predictions or independent financial review.'}
    (results/'alert_review.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    lines=['# Notification importance review','',result['note'],'',f"Policy: {importance.VERSION}. Preference: {settings['alert_preference']}.",
           '',f"Retained documents reviewed: {len(review)}. Decisions: {json.dumps(result['decisions'])}.",'',
           '| Previously alerted development | Corrected decision | Reason |','| --- | --- | --- |']
    for r in result['prior_level1_cases']:
        lines.append(f"| [{r['title']}]({r['url']}) | {r['importance']['decision']} | {r['importance']['reason']} |")
    lines+=['','## Corrected local previews','', 'These previews are withheld unless the importance decision permits delivery. No replay message was sent.','']
    for r in result['prior_level1_cases']:
        lines += ['### '+r['title'],'',f"Decision: **{r['importance']['decision']}**. Retained source `{r['source_id']}` / SHA-256 `{r['source_sha256']}`. Pages/blocks: {r['pages_or_blocks']}.",'',r['corrected_preview_html'],'']
    lines += ['## Unresolved checks','',
        '- Avio: the separately published December 3 version has not been acquired; numeric change remains unresolved. Sai: a fresh original was acquired; all 15 original pages match pages 3–17 of the clarification after whitespace normalization. This supports repeated financial pages, not independent financial verification or complete exchange posting timing. See financial_version_comparison.json.',
        '- Kalpataru Limited is KALPATARU, not KPIL. Its annexure discloses a 16.67% minority buyout, consideration and entitlement to full project surplus/cash flows. This must not be dismissed as economically neutral merely because both targets were subsidiaries. Relative parent significance and expectations remain unmeasured.',
        '- RBI penalties: the source fines and findings are available, but listed-identity, financial denominators and incremental operating restrictions need corroboration. No penalty is declared immaterial solely from its amount.',
        '- No historical comparison, calibrated probability, independently verified label or predictive promotion was created by this replay.','']
    (results/'ALERT_REVIEW.md').write_text('\n'.join(lines),encoding='utf-8')
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--apply',action='store_true');a=p.parse_args()
    r=run(apply=a.apply);print(json.dumps({'documents':r['reviewed_documents'],'previous_alerts':len(r['prior_level1_cases']),'decisions':r['decisions']}))


if __name__=='__main__':main()
