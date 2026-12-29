"""Download the last ten completed Angel trading sessions, with a prior baseline day."""
import argparse
import logging
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

if __name__=='__main__':
    import os
    from dotenv import load_dotenv
    import main
    from driftwatch.history import download
    from driftwatch.market import now_ist
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--resume',type=Path,help='Resume an existing job directory using its original dates.')
    args=parser.parse_args()
    if args.resume and not (args.resume/'job.json').is_file():
        parser.error('--resume must name an existing job directory containing job.json.')
    load_dotenv(ROOT/'.env')
    if any(not os.getenv(k,'').strip() for k in ('ANGEL_API_KEY','ANGEL_CLIENT_CODE','ANGEL_PIN','ANGEL_TOTP_SECRET')):
        raise SystemExit('Missing local Angel credentials. No credentials are printed.')
    job=args.resume or ROOT/'runtime'/'history-downloads'/now_ist().strftime('%Y-%m-%d_%H%M%S')
    job.mkdir(parents=True,exist_ok=True)
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s',
                        handlers=[logging.FileHandler(job/'download.log',encoding='utf-8'),logging.StreamHandler()])
    result=download(main.load_config(),ROOT/'runtime',job,resume=bool(args.resume))
    print('Historical download:',result['status'],'processed',result['processed'],'of',result['selected'],flush=True)
