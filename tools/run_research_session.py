"""Explicit bounded fresh-news session. No server, delivery or trading."""
import argparse
import json
from server.screening import run_session


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--max-requests',type=int,default=20)
    p.add_argument('--max-documents',type=int,default=10)
    p.add_argument('--max-calls',type=int,default=20)
    p.add_argument('--providers',default='nse,rbi,pib')
    p.add_argument('--feed-limit',type=int,default=40)
    p.add_argument('--resume',help='Explicit retained session path; original frozen assessments remain unchanged')
    a=p.parse_args()
    if not 1<=a.max_documents<=20 or not 1<=a.feed_limit<=100:p.error('Use 1..20 documents and 1..100 items per feed')
    value=run_session(max_requests=a.max_requests,max_documents=a.max_documents,max_calls=a.max_calls,
                      providers=a.providers.split(','),feed_limit=a.feed_limit,resume=a.resume)
    print(json.dumps({'session_id':value['id'],'counts':value['counts'],'model_calls':value['model_calls'],
                      'exclusions':value['exclusion_reasons']}),flush=True)


if __name__=='__main__':main()
