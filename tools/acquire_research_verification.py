"""Bounded official-source corroboration for existing records. No server or approval."""
import json
from urllib.parse import urlencode
from server import research_store as store
from server.fundamental import DB,ROOT,workbench
from tools.epc_backfill import Acquisition

OUTPUT=ROOT/'runtime/historical/epc-verification-sources.json'


def main():
    value=workbench(); acq=Acquisition(DB)
    result={'version':'verification-sources-v1','collected_at':store.stamp(),'requests':[],
            'sources':[],'errors':[],'self_review_is_independent_verification':False}
    if OUTPUT.exists():
        previous=json.loads(OUTPUT.read_text())
        result['previous_attempts']=previous.get('previous_attempts',[])+[{k:v for k,v in previous.items() if k!='previous_attempts'}]
    requests=[]
    for company in ('KEC','KPIL','SKIPPER','BAJEL','TRANSRAILL'):
        params={'index':'equities','symbol':company,'from_date':'01-01-2022','to_date':'08-12-2026'}
        for route,kind in [('corporate-announcements','exchange_announcements'),('corporates-corporateActions','exchange_corporate_actions')]:
            requests.append(('https://www.nseindia.in/api/'+route+'?'+urlencode(params),kind,company))
    for year,ref in [(2024,'59722'),(2025,'65587'),(2026,'71775')]:
        requests.append((f'https://nsearchives.nseindia.com/content/circulars/CMTR{ref}.pdf','exchange_calendar',str(year)))
    for url,kind,company in requests:
        print('official source',kind,company,flush=True)
        try:
            body,ctype,_=acq.fetch(url,reuse=False)
            if kind.startswith('exchange_') and kind!='exchange_calendar':
                parsed=json.loads(body)
                if not isinstance(parsed,list):raise ValueError('Expected official JSON list; response shape requires inspection')
            sid='verification-'+store.fingerprint([url,store.fingerprint(body)])[:22]
            sha=store.source(DB,sid,kind,url,body,{'company':company,'fresh':True,'collection_purpose':'corroborate_existing_research'},ctype)
            result['sources'].append({'id':sid,'sha256':sha,'url':url,'kind':kind,'company':company,'rows':len(parsed) if kind!='exchange_calendar' else None})
            result['requests'].append({'url':url,'status':'retained_success','bytes':len(body)})
        except Exception as error:
            result['errors'].append({'url':url,'kind':kind,'company':company,'reason':str(error)[:500]})
        OUTPUT.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps({'retained_sources':len(result['sources']),'errors':result['errors']}))


if __name__=='__main__':main()
