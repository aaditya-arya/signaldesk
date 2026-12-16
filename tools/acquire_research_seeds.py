"""Explicit official-PDF supplement. Run after the archive collector, not concurrently."""
import json
from server import research_store as store
from tools.epc_backfill import ROOT,DB,MANIFEST,Acquisition,safe_url


def main():
    seed=json.loads((ROOT/'research/official-seeds.json').read_text())
    manifest=json.loads(MANIFEST.read_text(encoding='utf-8'))
    companies={c['id']:c for c in manifest['universe']['companies']}
    acq=Acquisition(DB)
    manifest['manual_supplement_selection']=seed['selection']
    for doc in seed['documents']:
        if any(d['url']==doc['url'] for d in manifest['documents']):continue
        company=companies[doc['company']]
        try:
            content,ctype,reused=acq.fetch(doc['url'],reuse=False)
            if not content.startswith(b'%PDF'):raise ValueError('Official seed is not PDF')
            source_id='official-seed-'+company['id']+'-'+store.fingerprint(content)[:16]
            candidate={**doc,'id':store.fingerprint([doc['company'],doc['url'],doc['title']]),'symbol':company['symbol'],
                'segment':company['segment'],'archive_source_id':source_id,'index_date_assertion':'','context':doc['title'],
                'priority':True,'financial':False,'selection':'manually_discovered_official_supplement_without_outcome_selection'}
            sha=store.source(DB,source_id,'epc_document',safe_url(doc['url']),content,{'company':company['id'],'candidate_id':candidate['id']},'application/pdf')
            manifest['documents'].append({**candidate,'source_id':source_id,'sha256':sha,'cache_reused_explicitly':reused})
            manifest['candidates'].append(candidate)
            print(company['id'],'official filing retained',flush=True)
        except Exception as error:
            manifest['errors'].append({'company':company['id'],'url':doc['url'],'reason':str(error)[:250],'supplement':True})
    manifest['completed_at']=store.stamp()
    MANIFEST.write_text(json.dumps(manifest,indent=2,ensure_ascii=False),encoding='utf-8')


if __name__=='__main__':main()
