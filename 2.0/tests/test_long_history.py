from datetime import datetime,timedelta
import json
from unittest.mock import Mock
from driftwatch import long_history as module
from driftwatch.detector import Candle
from driftwatch.sessions import IST

NOW=datetime(2026,12,6,10,tzinfo=IST)


def setup_job(tmp_path,monkeypatch):
    runtime=tmp_path/'runtime';runtime.mkdir();(runtime/'live').mkdir()
    monkeypatch.setattr(module,'now_ist',lambda:NOW)
    monkeypatch.setattr(module,'cached_universe',lambda c,r:[{'token':'1','symbol':'RELIANCE-EQ'},{'token':'2','symbol':'OTHER-EQ'}])
    return runtime,tmp_path/'job'


def rows(token,end,start):
    stamp=start.replace(hour=9,minute=15)
    while stamp.weekday()>4: stamp+=timedelta(days=1)
    return [Candle(stamp,100,101,99,100,1000)]


def test_ranges_partition_exactly_two_years():
    start=NOW.replace(year=2024,hour=0);end=NOW.replace(hour=0)
    pieces=module.chunks(start,end)
    assert len(pieces)==9 and pieces[0][0]==start and pieces[-1][1]==end
    assert all(b-a<=timedelta(days=90) for a,b in pieces)
    assert all(pieces[i][1]==pieces[i+1][0] for i in range(len(pieces)-1))


def test_resume_reuses_verified_compressed_parts(tmp_path,monkeypatch):
    runtime,job=setup_job(tmp_path,monkeypatch)
    client=Mock();calls=[]
    def fetch(token,end,start):
        calls.append(token)
        if len(calls)==3: raise InterruptedError
        return rows(token,end,start)
    client.candles.side_effect=fetch
    monkeypatch.setattr(module,'Angel',lambda cfg:client)
    cfg={'rest_spacing_seconds':3}
    initial=module.download(cfg,runtime,job)
    assert initial['status']=='stopped_by_request' and initial['processed_parts']==2
    client.candles.side_effect=rows;client.candles.reset_mock()
    resumed=module.download(cfg,runtime,job,resume=True)
    assert resumed['cache_hits']==2 and client.candles.call_count==16
    assert resumed['processed_parts']==18 and resumed['rows']==18
    assert resumed['status']=='completed_with_gaps'
    assert resumed['parts_with_gaps']==18


def test_empty_reference_does_not_claim_download(tmp_path,monkeypatch):
    runtime,job=setup_job(tmp_path,monkeypatch)
    client=Mock();client.candles.return_value=[]
    monkeypatch.setattr(module,'Angel',lambda cfg:client)
    result=module.download({'rest_spacing_seconds':3},runtime,job)
    assert result['status']=='failed' and result['processed_parts']==0
    assert result['rows']==0 and client.candles.call_count==1


def test_modified_cache_requires_refetch(tmp_path):
    path=tmp_path/'part.json.gz';a=NOW-timedelta(days=1);b=NOW
    payload=dict(token='1',start=a.isoformat(),end=b.isoformat(),candles=[],quality={'missing_bars':1})
    module.write_shard(path,payload)
    assert module.read_shard(path,'1',a,b)==payload
    assert module.read_shard(path,'wrong',a,b) is None
    path.write_bytes(b'bad')
    assert module.read_shard(path,'1',a,b) is None
