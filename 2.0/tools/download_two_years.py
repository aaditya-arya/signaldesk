"""Download two calendar years of Angel five-minute NSE candles; resumable."""
import argparse
import logging
import os
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

if __name__=='__main__':
    from dotenv import load_dotenv
    from main import load_config
    from driftwatch.long_history import download
    from driftwatch.market import now_ist
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--resume',type=Path)
    args=parser.parse_args()
    if args.resume and not (args.resume/'job.json').exists(): parser.error('Resume requires job.json')
    load_dotenv(ROOT/'.env')
    if any(not os.getenv(k) for k in ('ANGEL_API_KEY','ANGEL_CLIENT_CODE','ANGEL_PIN','ANGEL_TOTP_SECRET')):
        raise SystemExit('Missing local Angel credentials')
    job=args.resume or ROOT/'runtime'/'long-history-downloads'/now_ist().strftime('%Y-%m-%d_%H%M%S')
    job.mkdir(parents=True,exist_ok=True)
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s',
                        handlers=[logging.FileHandler(job/'download.log',encoding='utf-8'),logging.StreamHandler()])
    result=download(load_config(),ROOT/'runtime',job,resume=bool(args.resume))
    print('Long history:',result['status'],result['processed_parts'],'/',result['total_parts'],flush=True)
    sys.exit(1 if result['status']=='failed' else 0)
