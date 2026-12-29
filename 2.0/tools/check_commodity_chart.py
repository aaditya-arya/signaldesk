"""Verify a TradingView MCX screenshot; sends only when --send is supplied."""
import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from datetime import datetime
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from main import load_config
from driftwatch.delivery import ChartBrowser, upload_photo
from tools.run_commodities import chart_symbol

def run():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--send',action='store_true')
    args=parser.parse_args()
    from dotenv import load_dotenv
    load_dotenv(ROOT/'.env')
    pointer=json.loads((ROOT/'runtime'/'commodities'/'latest.json').read_text())
    session=Path(pointer['session'])
    instrument=next(r for r in json.loads((session/'universe.json').read_text()) if r['product']=='SILVERMIC')
    instrument['chart_symbol']=chart_symbol(instrument['product'],instrument['expiry'])
    rows=json.loads((session/(instrument['token']+'.json')).read_text())
    cfg=load_config()
    cfg.update(headless=True,browser_profile=str(ROOT/'runtime'/'commodities'/'chart-check-profile'),chart_timeout_seconds=30)
    browser=ChartBrowser(cfg,session).open()
    try:
        try:
            path=browser.capture(instrument,SimpleNamespace(end=datetime.fromisoformat(rows[-1][0]),direction='CHECK'))
            print('Verified screenshot:',path)
            if args.send:
                print('Telegram acknowledgement:',upload_photo(path,f"MCX DELIVERY CHECK | {instrument['symbol']} | 5m\nCurrent chart; not a new signal. {instrument.get('chart_delay','Delay unverified')}"))
        except Exception as error:
            print('Chart check:',type(error).__name__,str(error)[:250])
            browser.page.screenshot(path=str(session/'chart-check-failure.png'))
            text=browser.page.locator('body').inner_text()[:1800]
            print('Visible page text:',text.encode('ascii','backslashreplace').decode('ascii'))
    finally:
        browser.close()

if __name__=='__main__': run()
