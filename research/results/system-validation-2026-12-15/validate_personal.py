"""Nine explicitly synthetic operational scenarios in temporary databases."""
import json
import os
import sys
import tempfile
from datetime import datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
from server import commodity_market,live_paper as live,monitoring as mon,news_importance as imp,research_store as store

OUT=Path(__file__).resolve().parent


def main():
    rows=[]
    def result(name, fn):
        try:
            with store.connect(path) as db:
                db.execute('DELETE FROM live_delivery_log')
                db.execute('DELETE FROM live_alerts')
                db.execute('DELETE FROM live_jobs')
            evidence=fn()
            rows.append({'scenario':name,'status':'PASS','evidence':evidence})
        except Exception as exc:
            rows.append({'scenario':name,'status':'FAIL','error':type(exc).__name__,'reason':str(exc)})

    with tempfile.TemporaryDirectory() as folder:
        root=Path(folder)
        now=datetime.now(timezone.utc)
        path=root/'live.db'
        service=live.LivePaper(path=path,research_path=root/'research.db')
        identity={'company_key':'FICTIONAL-EQUITY','ticker':'FIXTURE','name':'Fictional validation issuer'}
        gate={'version':imp.VERSION,'decision':'deliver','preference':'highly_selective',
              'financial_materiality':'high'}
        def queue_news(key,direction):
            p={'security_identity':identity,'published_at':now.isoformat(),'acquired_at':now.isoformat()}
            with store.connect(path) as db:
                db.execute('INSERT OR IGNORE INTO live_news VALUES(?,?,?,?,?,?)',
                    (key,'nse',now.isoformat(),now.isoformat(),'retained',store.encode(p)))
            return live.enqueue_alert(path,key,2,'FICTIONAL dry-run '+key,importance_decision={**gate,'direction':direction})
        def test_equity(side,direction):
            mon.set_position(path,identity,{'status':side},origin='isolated_validation')
            queue_news('equity-'+side,direction)
            with patch.object(service,'private_telegram',return_value=True),patch('server.live_paper.telegram_send',
                  return_value={'status':'sent','message_id':1}) as send:
                service.deliver()
            text=send.call_args.args[0]
            assert 'Critical position risk' in text,text
            return {'dry_run_preview':text}
        result('Active long equity downside',lambda:test_equity('long','potentially_negative'))
        result('Active short equity upside',lambda:test_equity('short','potentially_positive'))
        def test_commodity(asset,root_name):
            expiry=now.date()+timedelta(days=20)
            symbol=root_name+'-FICTIONAL-CONTRACT'
            master=[{'symbol':symbol,'name':root_name,'token':'FICTIONAL','exch_seg':'MCX','instrumenttype':'FUTCOM',
                     'expiry':expiry.strftime('%d%b%Y')}]
            exact=commodity_market.exact_contract(symbol,master=master)
            pos=mon.set_position(path,exact,{'status':'long','thesis':'Fictional monitoring test'},origin='isolated_validation')
            alert=live.enqueue_alert(path,symbol,2,'FICTIONAL '+asset+' downside',importance_decision={**gate,'direction':'potentially_negative'},
                commodity_notice={'as_of':now.isoformat(),'asset':asset,'key':'validation:'+asset,
                                  'position_keys':[pos['company_key']]})
            with patch('server.live_paper.telegram_send',return_value={'status':'sent','message_id':2}) as send:
                service.deliver()
            assert send.call_args.args[0]=='FICTIONAL '+asset+' downside'
            assert commodity_market.active_positions(path,now,asset=asset)[0]['commodity_contract']['expiry']==expiry.isoformat()
            return {'dry_run_alert_id':alert,'exact_expiry':expiry.isoformat(),'contract':'fictional only'}
        result('Natural gas long exact contract',lambda:test_commodity('natural_gas','NATURALGAS'))
        result('Crude long exact contract',lambda:test_commodity('crude_oil','CRUDEOIL'))
        def observe(number,text):
            event={'id':'catalyst-'+str(number),'provider':'nse','url':'https://example.invalid/fictional',
                   'published_at':(now+timedelta(seconds=number)).isoformat(),'security_identity':identity}
            pack={'source_id':'fixture-'+str(number),'source_sha256':store.fingerprint(text),'pages':[{'page':1,'text':text}]}
            return mon.observe(path,event,pack)
        catalyst={}
        def bidder():
            v=observe(0,'The company emerged as L1 bidder for tender ID ROAD-1552.')
            assert v['stage']=='lowest_bidder' and v['status']=='pending'
            mon.set_catalyst(path,v['id'],True,'high')
            catalyst.update(v)
            return {'stage':v['stage'],'status':v['status'],'revenue_confirmed':False}
        result('Unresolved L1 bidder catalyst',bidder)
        def award():
            v=observe(1,'The company received a letter of award for tender ID ROAD-1552.')
            assert v['id']==catalyst['id'] and v['stage']=='awarded' and v['notice_warranted']
            return {'stage':v['stage'],'linked_to_original_bid':True}
        result('Final award follows the same tender',award)
        def earnings():
            event={'id':'fictional-calendar','company_key':identity['company_key'],'ticker':'FIXTURE',
                'event_date':(now.astimezone(mon.IST).date()+timedelta(days=2)).isoformat(),'kind':'earnings',
                'source_url':'https://example.invalid/fictional','source_sha256':'fixture'}
            with patch.object(service,'private_telegram',return_value=True),patch('server.monitoring.upcoming',return_value=[event]):
                service.monitor_reminders()
            with store.connect(path,readonly=True) as db:
                matches=[json.loads(r[0]) for r in db.execute("SELECT payload FROM live_alerts WHERE json_extract(payload,'$.monitoring_notice.calendar_id')='fictional-calendar'")]
            assert matches
            return {'dry_run_preview':matches[0]['text']}
        result('Upcoming earnings reminder',earnings)
        rows.append({'scenario':'Upcoming commodity economic release reminder','status':'FAIL',
                     'evidence':'Executable commodity_reminders handles contract expiry dates. No per-position upcoming EIA release reminder path was found.',
                     'basis':'code inspection, no synthetic delivery claimed'})
        def exited():
            mon.set_position(path,identity,{'status':'exited'},origin='isolated_validation')
            event_id='exit-priority'
            with store.connect(path) as db:
                db.execute('INSERT INTO live_news VALUES(?,?,?,?,?,?)',(event_id,'nse',now.isoformat(),now.isoformat(),
                    'investigate',store.encode({'security_identity':identity})))
            live.queue(path,event_id,'fast')
            claimed=live.claim(path,'fast')
            assert claimed['event_id']==event_id and claimed['lane']!=0
            return {'claim_lane':claimed['lane'],'status':'exited'}
        result('Exit removes equity priority',exited)
    report={'created_at':store.stamp(),'evidence_kind':'isolated fictional operational scenarios',
            'external_messages':0,'production_positions_changed':0,'scenarios':rows}
    (OUT/'personal-monitoring.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps([(r['scenario'],r['status']) for r in rows]),flush=True)


if __name__=='__main__':
    main()
