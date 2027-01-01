import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from server import (capacity_history, commodity_sources, delivery_budget, disclosure_review,
                    filing_evidence, live_paper, mobile_status, news_importance, research_store,
                    notification_time, stocks_in_focus)


def filing(text):
    return filing_evidence.extract({'pages':[{'page':2,'text':text}],'source_id':'test'})


def test_ocr_rows_reconcile_indian_grouping_and_reversed_columns():
    text="""Entity Limited Promoter 12,23,830 1.43% 29,91,350 3.49%
    Annexure 2: Acquisitions by Entity Limited Mode Shares Date of acquisition
    Open market 9,03,963 August and September 2026 (aggregate) 1.05%
    Open market 2,24,958 December 22, 2026 0.26% 3,48,453 December 23, 2026
    Open market 0.41% December 24, 2026 Open market 2,90,146 0.34% Total 17,67,520 2.06%"""
    fact=filing(text)
    assert fact['closing']==2991350
    assert [q for _,q in fact['transactions']]==[224958,348453,290146]
    assert sum(q for _,q in fact['transactions'][-2:])==638599
    assert filing(text.replace('2,90,146','2,90,147'))['category']=='review'


def test_pledge_action_reconciles_rows_and_ignores_header():
    rows="""Encumbrance creation / release / invocation
    3650000 4.91 Release 21.12.2026 Others Debt Repaid 3650000 4.91 Bank Limited 0 0
    4250000 5.72 Release 21.12.2026 Others Debt Repaid 4250000 5.72 Bank Limited 0 0"""
    got=filing(rows)
    assert got['action']=='release' and len(got['rows'])==2
    assert filing(rows.replace('4250000 5.72 Bank','4250001 5.72 Bank'))['category']=='review'
    created=filing('Encumbrance release / invocation 80,64,100 14.52% Creation 29.12.2026 Pledge '
                   'To cover existing margin 3,00,000 0.54% Bank Limited 83,64,100 15.06')
    assert created['action']=='creation' and created['rows'][0]['shares']==300000


def test_earlier_canonical_time():
    line=notification_time.filing_publication_line(dict(provider='nse',published_at='2026-12-30T06:05:32Z',
        canonical_sources=[dict(provider='bse',published_at='2026-12-30T06:01:41Z')]))
    assert '11:31' in line and 'BSE' in line and 'IST' in line


def test_inventory_change_and_calendar(monkeypatch):
    class Response:
        def __init__(self,raw):
            self.raw=raw
        def __enter__(self):
            return self
        def __exit__(self,*args):
            pass
        def read(self,*args):
            return self.raw
    rows=[dict(series='WCESTUS1',period=period,value=value,units='MBBL')
          for period,value in [('2026-12-25',401828),('2026-12-18',401000)]]
    def fetch(req,**kwargs):
        if req.full_url==commodity_sources.OIL_SCHEDULE:
            return Response(b'local schedule')
        return Response(json.dumps({'response':{'data':rows}}).encode())
    monkeypatch.setattr(commodity_sources,'urlopen',fetch)
    monkeypatch.setattr(commodity_sources,'oil_calendar',lambda _: {})
    result=commodity_sources.fetch_oil_api_v2()
    assert result['release_date']=='2026-12-30'
    assert round(result['net_change_million_bbl'],2)==.83
    assert datetime.fromisoformat(result['scheduled_at']).astimezone(delivery_budget.IST).hour==21
    rows[1]['period']='2026-12-11'
    with pytest.raises(ValueError):
        commodity_sources.fetch_oil_api_v2()


def test_receipts_and_midnight(tmp_path):
    path=tmp_path/'audit.sqlite3'
    live_paper.initialize(path)
    day=datetime(2026,12,30,tzinfo=delivery_budget.IST)
    with research_store.connect(path) as db:
        for i in range(3):
            db.execute("INSERT INTO live_alerts VALUES(?,?,1,?,0,1,?,?)",
                       (str(i),str(i),'sending' if i==2 else 'sent',day.isoformat(),'{}'))
        for seconds in [0,0,-1]:
            db.execute("INSERT INTO live_delivery_log(alert_id,at,status,payload) VALUES(?,?,'sent','{}')",
                       ('0' if seconds==0 else '1',(day+timedelta(seconds=seconds)).isoformat()))
        assert delivery_budget.usage(db,day)['equities']==2
        assert delivery_budget.usage(db,day-timedelta(seconds=1))['equities']==2
    before=path.read_bytes()
    data=mobile_status.status(tmp_path,path,day)
    assert data['usage']['equities']==2 and path.read_bytes()==before
    assert not (tmp_path/'runtime/commodity.sqlite3').exists()


def test_due_commodity_beyond_thousand_internal_rows(tmp_path,monkeypatch):
    path=tmp_path/'queue.db'
    svc=live_paper.LivePaper(path=path,research_path=tmp_path/'research.db')
    monkeypatch.setattr(live_paper.operating_focus,'equities_enabled',lambda:True)
    monkeypatch.setattr(live_paper.volume_shockers,'selection_predicate',lambda **kw:lambda _:True)
    monkeypatch.setattr(live_paper,'controls',lambda *args:{**live_paper.DEFAULTS,'telegram':True,'level1':True,'level2':True})
    monkeypatch.delenv('SIGNALDESK_DELIVERY_HOLD',raising=False)
    monkeypatch.delenv('SIGNALDESK_DEPLOYED_AT',raising=False)
    now=research_store.stamp()
    with research_store.connect(path) as db:
        db.executemany("INSERT INTO live_alerts VALUES(?,?,1,'retry',0,1,?,?)",
            [(str(i),str(i),'2026-01-01T00:00:00+00:00','{"focus_notice":{"ticker":"ABC"}}') for i in range(1010)])
    gate=dict(version=news_importance.VERSION,decision='deliver',preference=live_paper.DEFAULTS['alert_preference'])
    live_paper.enqueue_alert(path,'inventory',2,'Verified weekly inventory revision.',importance_decision=gate,
        commodity_notice={'asset':'natural_gas','key':'inventory:new','as_of':now,
                          'alert_category':'evolving_fundamental','urgency':'developing'})
    with patch('server.independent_intelligence.refresh_weather_payload',side_effect=lambda p,**kw:p), \
            patch('server.live_paper.telegram_send',return_value={'status':'sent','message_id':1}) as send:
        svc.deliver()
        svc.deliver()
        assert send.call_count==1
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT count(*) FROM live_alerts WHERE state='held_internal_market_trigger'").fetchone()[0]==1010


def test_reserve_and_unknown_growth():
    gib=1024**3
    assert capacity_history.plan(5*gib,3*gib,2*gib,0)['margin']<0
    assert capacity_history.trend([])['days_until_unsafe'] is None
    samples=[dict(day=f'2026-12-{day:02}',margin=200-day,databases={},tables={},directories={}) for day in range(1,9)]
    assert capacity_history.trend(samples)['days_until_unsafe']==193


def test_indirect_evidence_and_independent_sample():
    edges=[dict(role=k,source='exchange',quote='dated reference',dated='2026-12-01T00:00:00Z',
                to=i+1,listed_issuer='ABC',**{'from':i}) for i,k in enumerate(['policy','product','supplier'])]
    assert disclosure_review.exposure_path(edges,'2026-12-02T00:00:00Z')=='ABC'
    edges[1]['dated']=None
    assert disclosure_review.exposure_path(edges,'2026-12-02T00:00:00Z') is None
    row=dict(source='exchange',event_type='filing',independent_source='reference',public='2026-12-01T00:00:00Z',
             material=True,incorrect_claims=0,verified_analysis=False,screen='sent')
    report=disclosure_review.weekly([{**row,'cluster':'a','receipts':['2026-12-01T00:02:00Z']},
        {**row,'cluster':'b','screen':'missed','receipts':[]}])
    assert report['all']['recall']==.5 and report['all']['p95_seconds']==120


def test_closed_volume_uses_comparable_intervals_and_suppresses_holes():
    from server.volume_shockers import analyse_intraday
    base=datetime(2026,12,30,9,15,tzinfo=delivery_budget.IST)
    bars=[]
    for day in (29,28,24,23,22,30):
        for index in range(75):
            time=base.replace(day=day)+timedelta(minutes=index*5)
            bars.append([time.isoformat(),10,11,9,10,(10000 if index else (692 if day==30 else 10))])
    cutoff=base+timedelta(minutes=5,seconds=15)
    got=analyse_intraday(bars,base.date(),cutoff=cutoff)
    assert got['relative_volume']==69.2 and got['expected_bars']==1
    assert got['volume']==692 and got['baseline_volume']==10
    assert got['baseline_sessions']==5
    assert analyse_intraday(bars[1:],base.date(),cutoff=cutoff)['relative_volume'] is None
    assert analyse_intraday(bars+[[base.isoformat(),10,11,9,10,777]],base.date(),cutoff=cutoff)['relative_volume'] is None


def test_review_uses_the_same_sources_and_freezes_before_observations(tmp_path):
    expiry=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()
    now=datetime.now(timezone.utc)
    event={'cluster':'joint-project-1','cutoff':expiry,'sources':{'exchange':now.isoformat()}}
    thesis={'thesis':'Attribution unclear','alternative':'Subcontracted scope','invalidation':'Signed share table',
            'horizon':'30d','evidence_ids':['exchange']}
    with closing(sqlite3.connect(tmp_path/'frozen.sqlite3')) as db:
        disclosure_review.freeze(db,event,'baseline',thesis)
        with pytest.raises(ValueError):
            disclosure_review.freeze(db,dict(event,sources={'new':now.isoformat()}),'candidate',thesis)
        disclosure_review.freeze(db,event,'candidate',thesis)
        with pytest.raises(sqlite3.IntegrityError):
            disclosure_review.freeze(db,event,'candidate',thesis)
        counts=disclosure_review.compare(db,{},now.isoformat())
        assert counts['pairs']==1 and counts['missing_outcomes']==1 and counts['directional_n']==0


def test_verified_capacity_vs_clipped_extract_and_unsigned_roles():
    fact=filing('Capacity utilisation. Added balance capacity of 12,300 MTPA. '
                'Capacity increased from 81,312 MTPA to 93,612 MTPA. Company capacity '
                'increased from 1,58,422 MTPA to 1,70,722 MTPA.')
    assert fact['increment']==12300 and fact['plant']==93612 and fact['company']==170722
    conflicting=filing('Balance capacity of 12,300 MTPA. Capacity increased from 81,312 MTPA to 99,612 MTPA. '
                       'Total increased from 1,58,422 MTPA to 1,70,722 MTPA.')
    assert conflicting['category']=='review'
    assert filing('NameOfTheCompany [contextRef=MainI]: Example Holdings')['category']=='review'


def test_reviewed_gate_prevents_merger_biography_from_reviving_as_an_order():
    pack={'source_id':'exchange','source_sha256':'a'*64,'source_url':'https://www.bseindia.com/fixture.pdf',
          'pages':[{'page':1,'text':'Tribunal order approving the scheme of merger by absorption.'},
                   {'page':2,'text':'Brief profile of director. Raised ₹2,000 crore through debentures.'}]}
    event={'provider':'bse','title':'Issuer Limited','published_at':'2026-12-29T10:00:00Z',
           'security_identity':dict(name='Issuer Limited',status='official_security_master',ticker='ISSUER')}
    result=news_importance.assess(event,pack,{'category':'Confirmed order disclosure','order_value_cr':2000},{},
                                  analysis={'development':{'economic_development':'An order for ₹2,000 crore.'}})
    assert result['event_type']=='merger_proceeding' and '2,000' not in result['what_happened']
    assert result['filing']['page']==1 and result['filing']['version']==filing_evidence.VERSION
