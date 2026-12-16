"""Capture real retained API responses in-process; never starts services."""
import json
import os
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from server.app import app
from server import product as p


def main():
    folder=p.ROOT/'runtime/product-ui';folder.mkdir(exist_ok=True)
    paths=['/api/workspace','/api/product/overview','/api/product/calendar','/api/product/companies',
           '/api/product/companies?q=Swiggy&offset=0','/api/product/companies?q=&offset=0']
    for name in ('Tata Motors','MIDHANI','Mishra','Reliance','Patel Engineering'):
        from urllib.parse import quote
        paths.append('/api/product/companies?q='+quote(name))
    for name in ('Swiggy','KEC International'):
        for c in p.search(name)['items'][:1]:paths.append('/api/product/companies/'+c['isin'])
    for filter in ('all','important','positive','negative','policy','routine','orders','hypotheses','critique','abstentions','investigating'):
        for limit in (24,100,200):
            paths.append(f'/api/product/news?filter={filter}&q=&offset=0&limit={limit}')
            paths.append(f'/api/product/news?filter={filter}&limit={limit}')
        paths.append(f'/api/product/news?filter={filter}&q=&offset=24&limit=24')
    snapshots={}
    with patch.dict(os.environ,{'SIGNALDESK_DEMO':'0','SIGNALDESK_ENGINE':'0','SIGNALDESK_LIVE_PAPER':'0'}),TestClient(app) as c:
        for url in paths:
            r=c.get(url);r.raise_for_status();snapshots[url]=r.json()
    (folder/'api-snapshots.json').write_text(json.dumps(snapshots),encoding='utf-8')
    overview=snapshots['/api/product/overview']
    stats={k:overview[k] for k in ('as_of','coverage','pipeline','market_status','market_quotes_n')}
    stats['calendar_entries']=len(snapshots['/api/product/calendar']['items'])
    (folder/'actual-counts.json').write_text(json.dumps(stats,indent=2),encoding='utf-8')
    print(json.dumps({'api_paths_checked':len(paths),'pipeline':overview['pipeline'],'quotes':overview['market_quotes_n'],'calendar':stats['calendar_entries']}))


if __name__=='__main__':main()
