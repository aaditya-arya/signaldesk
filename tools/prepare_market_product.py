"""Bounded source refresh or explicit retained-source replay; starts no server."""
import argparse
import json
from datetime import datetime,timezone
from server import product


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--acquire',action='store_true');p.add_argument('--quotes',action='store_true');a=p.parse_args()
    product.initialize()
    if a.acquire:r=product.refresh_sources()
    else:
        folder=product.ROOT/'runtime/market-product'
        sources={**product.SOURCES,'bse_equity_bhavcopy':'https://www.bseindia.com/download/BhavCopy/Equity/BhavCopy_BSE_CM_0_0_0_20261211_F_0000.CSV'}
        sources['nse_actions_future']+='&from_date=11-12-2026&to_date=31-01-2027'
        for kind,url in sources.items():
            f=folder/(kind+'.raw')
            if f.exists():product.retain(kind,url,f.read_bytes(),acquired_at=datetime.fromtimestamp(f.stat().st_mtime,timezone.utc).isoformat())
        r={'source_mode':'Explicit retained request-body replay; not a new acquisition',
            'directory':product.build_directory(json.loads((folder/'master_fresh.raw').read_bytes())),
            'calendar':product.build_calendar()}
    if a.quotes:r['quotes']=product.refresh_market()
    if product.LIVE.exists():
        with product.store.connect(product.LIVE) as db:
            rows=db.execute('SELECT id,payload FROM live_news').fetchall();matched=0
            for row in rows:
                e=json.loads(row['payload']);identity=product.resolve_identity(e)
                if identity:e['security_identity']=identity;matched+=1;db.execute('UPDATE live_news SET payload=? WHERE id=?',(product.store.encode(e),row['id']))
        r['existing_news_identity_matches']=matched
    print(json.dumps(r),flush=True)


if __name__=='__main__':main()
