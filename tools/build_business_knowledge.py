"""Explicit bounded policy acquisition, or offline graph replay. Never starts a server."""
import argparse
import json
import re
from pathlib import Path

from bs4 import BeautifulSoup
from server import research_store as store
from server.business_knowledge import ROOT,DB,initialize,save_entity,make_relationship,save_relationship,snapshot,write_report

POLICY_URL='https://www.pib.gov.in/PressReleasePage.aspx?PRID=2057980'
PUBLIC_AT='2024-09-23T18:38:00+05:30'
MANIFEST=ROOT/'runtime/historical/business-policy-source.json'


def acquire_policy():
    from tools.epc_backfill import Acquisition
    client=Acquisition(DB)
    content,content_type,reused=client.fetch(POLICY_URL,reuse=False)
    body=BeautifulSoup(content,'html.parser').get_text(' ',strip=True)
    if not re.search(r'Posted\s+On:\s*23\s+SEP\s+2024\s+6:38\s*PM',body,re.I):
        raise ValueError('Expected official posted timestamp not found; do not guess publication')
    if 'National Electricity Plan' not in body or not re.search(r'9\.15\s+lakh',body):
        raise ValueError('Expected transmission-plan source facts not found')
    digest=store.fingerprint(content);sid='business-policy-'+digest[:20]
    store.source(DB,sid,'government_policy',POLICY_URL,content,
        {'issuer':'Ministry of Power / Press Information Bureau','public_at':PUBLIC_AT,
         'publication_status':'original_source_asserted_timestamp_not_independent_review'},content_type)
    manifest={'source_id':sid,'source_sha256':digest,'source_url':POLICY_URL,'public_at':PUBLIC_AT,
        'acquisition_mode':'fresh_public_request','reused':reused,'acquired_at':store.stamp(),
        'bound':'One public policy page; existing robots, HTTPS host, response-size and timeout bounds apply'}
    MANIFEST.write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    return manifest


def build(acquire=False):
    initialize(DB)
    if acquire:acquire_policy()
    seed=json.loads((ROOT/'research/business-knowledge-seed.json').read_text())
    universe=json.loads((ROOT/'research/universe.json').read_text())
    sources={s['id']:s for s in store.sources(DB)}
    documents={d['id']:d for d in json.loads((ROOT/'runtime/historical/epc-text.json').read_text(encoding='utf-8'))}
    entities=[{'id':'company:'+c['id'],'type':'listed_company','name':c['name'],
        'symbol':c['symbol'],'identity_status':'configured_research_universe_not_independent_historical_entity_review'} for c in universe['companies']]+seed['entities']
    # Validate every exact quote/hash/date before admitting any seed relationship.
    relationships=[make_relationship(spec,sources[spec['source_id']],documents[spec['source_id']]) for spec in seed['relationships']]
    for entity in entities:save_entity(DB,entity)
    for relationship in relationships:save_relationship(DB,relationship)
    if MANIFEST.exists():
        manifest=json.loads(MANIFEST.read_text());source=sources[manifest['source_id']]
        if store.fingerprint(source['content'])!=manifest['source_sha256']:raise ValueError('Policy source hash mismatch')
        body=BeautifulSoup(source['content'],'html.parser').get_text(' ',strip=True)
        development={'source_id':source['id'],'source_sha256':source['sha256'],'source_url':source['url'],
            'public_at':manifest['public_at'],'title':'India reports finalisation of the 2023-2032 transmission plan',
            'event_type':'transmission_investment_plan','target_entities':['sector:transmission'],
            'geographies':['geography:IN'],'target_mapping':'explicit_curated_transmission_demand_rule',
            'source_fact':'The government reported a multi-year transmission plan and a total cost of Rs 9.15 lakh crore.',
            'source_text_for_name_check':body,'is_scenario':False,'independently_verified':False,
            'timing_caveat':'Timestamp of this government report, not a claim of first disclosure or unanticipated policy news.'}
        development['id']=store.fingerprint(development)
        with store.connect(DB) as db:db.execute('INSERT OR IGNORE INTO research_business_developments VALUES(?,?,?,?)',
            (development['id'],source['id'],development['public_at'],store.encode(development)))
    result=write_report(snapshot(DB))
    print(json.dumps({'snapshot_id':result['snapshot_id'],'counts':result['counts'],
        'coverage_as_of':result['coverage_as_of'],'policy_source':'retained_official_page' if MANIFEST.exists() else 'not_acquired',
        'external_delivery':False,'real_trading':False},indent=2))
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--acquire-policy',action='store_true',help='One fresh official government policy-page acquisition; default replays retained sources offline')
    build(p.parse_args().acquire_policy)
