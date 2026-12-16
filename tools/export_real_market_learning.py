"""Export frozen real-market replays to the separate general experimental catalog."""
import hashlib
import json

from server import catalyst_learning as c, research_store as store
from .evaluate_real_market import ROOT,OUT,WORK,save
from .backfill_catalysts import DB


def main():
    reveal=json.loads((OUT/'outcomes/reveal.json').read_text(encoding='utf8'))
    if not reveal.get('outcomes'):raise ValueError('No fresh observed outcomes to export')
    c.initialize(DB);exported=[]
    for file in sorted((OUT/'cases').glob('*.json')):
        result=json.loads(file.read_text(encoding='utf8'));i=result['input'];key=store.fingerprint(i['url'])
        body=(ROOT/i['source_file']).read_bytes()
        if hashlib.sha256(body).hexdigest()!=i['source_sha256']:raise ValueError('Evaluation source bytes changed')
        sid='general-evaluation-'+i['id']+'-'+i['source_sha256'][:20]
        store.source(DB,sid,'historical_evaluation_source',i['url'],body,{'public_at':i['public_at'],'provenance':i['provider']},i['content_type'])
        state='collected_text' if result.get('source_pack',{}).get('pages') else 'collected_needs_ocr'
        with store.connect(DB) as db:
            prior=db.execute('SELECT payload FROM catalyst_index WHERE id=?',(key,)).fetchone()
            payload=json.loads(prior[0]) if prior else {'collection_status':'source_candidate_not_verified_economic_event','economic_event_identity':None}
            payload.update(document_source_id=sid,source_sha256=i['source_sha256'],evaluation_case_id=i['id'],financial_facts_verified=False)
            db.execute('INSERT INTO catalyst_index VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET state=excluded.state,payload=excluded.payload',
                (key,i['url'],i.get('publisher_symbol'),i['public_at'],c.category(i['title']+' '+i['description']),state,store.encode(payload)))
    for observed in reveal['outcomes']:
        cid=observed['case_id'];file=OUT/'cases'/f'{cid}.json'
        if hashlib.sha256(file.read_bytes()).hexdigest()!=observed['assessment_sha256']:raise ValueError('Frozen result changed')
        result=json.loads(file.read_text(encoding='utf8'));i=result['input'];a=result.get('assessment') or {};analysis=a.get('analysis')
        event={'id':store.fingerprint(i['url']),'title':i['title'],'description':i['description'],'url':i['url'],'published_at':i['public_at'],'source_sha256':i['source_sha256']}
        row=c.record(event,analysis,observed['symbol'],mode='historical_replay_after_freeze_not_prospective',assessment_id=a.get('id') or observed['assessment_sha256'],feature_frozen_at=result['frozen_at'],financial_context=result.get('financial_context'),failure=result.get('failure'))
        path=WORK/f'case-{cid}.sqlite3'
        if path.exists():row=c.add_financial_snapshot(row,path)
        hashes={}
        for symbol in (observed['symbol'],'NIFTY50'):
            file=OUT/'outcomes'/f'{symbol}-raw.json';body=file.read_bytes();raw=json.loads(body)
            hashes[symbol]=hashlib.sha256(body).hexdigest()
            store.source(DB,'general-price-'+hashes[symbol][:24],'fresh_smartapi_daily_history',
                'https://apiconnect.angelone.in/rest/secure/angelbroking/historical/v1/getCandleData',body,
                {'symbol':symbol,'acquired_at':raw['acquired_at'],'interval':raw['interval'],'from':raw['from'],'to':raw['to']},'application/json')
        outcomes=[]
        for horizon,value in observed.get('windows',{}).items():
            if value.get('status')!='observed_unadjusted_experimental':continue
            outcomes.append({'horizon':horizon+'_session','stock_return_pct':value['next_open_stock_return_pct'],'benchmark_return_pct':value['next_open_benchmark_return_pct'],
                'excess_return_pp':value['next_open_excess_return_pp'],'outcome_available_after':value['exit_close_day']+'T15:35:00+05:30',
                'price_source_sha256':hashes,'entry_day':value['entry_open_day'],'exit_day':value['exit_close_day'],
                'corporate_action_adjustments_verified':False,'verified_training_eligible':False,'mode':'historical_reference_observation_not_prospective',
                'cost_scenario':{'roundtrip_pp':0.3,'stock_return_after_cost_pct':value['next_open_stock_return_after_illustrative_cost_pct']}})
        c.ingest(DB,row,outcomes);exported.append({'case_id':cid,'record_id':row['id'],'category':row['features']['event_category'],'horizon_labels':len(outcomes),'verified_training_eligible':False})
    save(OUT/'general-learning-export.json',{'exported_at':store.stamp(),'records':exported,'statistics':c.statistics(DB),
        'not_a_model_training_run':True,'historical_replay_not_prospective':True,'order_revenue_ratio_required':False})
    print('General experimental records exported:',len(exported),'horizon labels:',sum(r['horizon_labels'] for r in exported),'verified promotions: 0',flush=True)


if __name__=='__main__':main()
