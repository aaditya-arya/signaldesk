"""Authenticated loopback operational controls. No credential output."""
import argparse
import json
import os
from urllib.request import Request,urlopen
from server.config import load_environment
from server.business_intelligence import ROOT


def main():
    p=argparse.ArgumentParser()
    for key in ('collectors','research','historical','telegram','level1','level2'):p.add_argument('--'+key,choices=['on','off'])
    p.add_argument('--alert-preference',choices=['highly_selective','balanced','broad_research'])
    for key in ('min-order-cr','max-alert-age-hours','daily-alert-limit','delivery-spacing-seconds','live-capacity-reserve-fraction'):p.add_argument('--'+key,type=float)
    p.add_argument('--pause-all',action='store_true');p.add_argument('--port',type=int,default=3000)
    p.add_argument('--intent',choices=['RUNNING','STOPPED'])
    p.add_argument('--offline',action='store_true',help='Write explicit local intent/settings when controlling the process itself')
    p.add_argument('--origin',default='live_control_cli')
    a=p.parse_args();load_environment(ROOT/'.env')
    updates={k:getattr(a,k)=='on' for k in ('collectors','research','historical','telegram','level1','level2') if getattr(a,k) is not None}
    if a.alert_preference:updates['alert_preference']=a.alert_preference
    updates.update({k:getattr(a,k) for k in ('min_order_cr','max_alert_age_hours','daily_alert_limit','delivery_spacing_seconds','live_capacity_reserve_fraction') if getattr(a,k) is not None})
    if a.pause_all:a.intent='STOPPED'
    if a.offline:
        from server.live_paper import initialize,controls
        path=ROOT/'runtime/live-paper.sqlite3';initialize(path)
        print(json.dumps(controls(path,updates,intent=a.intent,origin=a.origin,reason='Explicit local launcher operation')))
        return
    if a.intent:updates['operating_intent']=a.intent
    token=os.getenv('SIGNALDESK_WRITE_TOKEN') or (ROOT/'runtime/write-token.txt').read_text().strip()
    r=Request(f'http://127.0.0.1:{a.port}/api/live/control',data=json.dumps(updates).encode(),headers={'Authorization':'Bearer '+token,'Content-Type':'application/json','X-SignalDesk-Control-Origin':a.origin})
    with urlopen(r,timeout=15) as response:print(json.dumps(json.load(response)))


if __name__=='__main__':main()
