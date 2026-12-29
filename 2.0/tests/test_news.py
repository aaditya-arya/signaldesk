import json
from datetime import datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import Mock
import pytest
from driftwatch.news import NewsStore,score_article,parse_rss,canonical_url

CFG=json.loads((Path(__file__).resolve().parents[1]/'news-config.json').read_text())
NOW=datetime(2026,12,4,12,tzinfo=timezone.utc)


def article(**updates):
    return dict(title='Reliance Industries announces quarterly profit rises 25%',source='Reuters',
                published_at=(NOW-timedelta(minutes=15)).isoformat(),observed_at=NOW.isoformat(),
                url='https://example.com/event',**updates)


def judge(row): return score_article(row,CFG,CFG['entities'],NOW)


def test_material_report_scores_but_is_not_a_forecast():
    d=judge(article())
    assert d['eligible'] and d['score']==100 and d['entities']==['RELIANCE']
    assert d['events']==['results/guidance']


@pytest.mark.parametrize('field,value,reason',[
    ('title','Reliance Industries share price today: stocks to buy','routine_commentary'),
    ('title','Reliance Industries reportedly acquires another firm','speculation'),
    ('title','RBI may hike repo rate by another 25 bps: economist','speculation'),
    ('title','RBI sees no major growth hit from 50-bps rate hike','macro_commentary_without_reported_change'),
    ('source','Random Social Account','source_not_allowlisted'),
    ('title','Apple announces quarterly profit rises 25%','no_watched_entity'),
    ('published_at',(NOW-timedelta(hours=7)).isoformat(),'stale'),
    ('published_at',(NOW+timedelta(minutes=1)).isoformat(),'future_timestamp'),
    ('observed_at',(NOW+timedelta(minutes=1)).isoformat(),'future_timestamp'),
    ('observed_at',(NOW-timedelta(minutes=20)).isoformat(),'stale'),
    ('published_at','2026-12-04T10:00:00','invalid_metadata'),
    ('url','javascript:alert(1)','invalid_metadata')])
def test_rejection_reasons(field,value,reason):
    row=article();row[field]=value
    d=judge(row)
    assert not d['eligible'] and reason in d['reasons']


def test_rss_requires_valid_dates_and_blocks_entities():
    xml=b'<rss><channel><item><title>Test</title><pubDate>Fri, 04 Dec 2026 11:00:00 GMT</pubDate><link>https://example.com/story</link><source url="https://reuters.com">Reuters</source></item><item><title>Bad</title></item></channel></rss>'
    rows=parse_rss(xml,NOW.isoformat())
    assert len(rows)==1 and rows[0]['source']=='Reuters'
    with pytest.raises(ValueError): parse_rss(b'<!DOCTYPE rss><rss/>',NOW.isoformat())
    with pytest.raises(ValueError): parse_rss(b'x'*2_000_001,NOW.isoformat())


def test_restart_and_url_duplicates(tmp_path):
    path=tmp_path/'news.db';store=NewsStore(path);row=article();d=judge(row);sender=Mock(return_value=42)
    store.archive(row,d)
    assert store.deliver(row,d,NOW,5,sender)==42
    store.db.close();store=NewsStore(path)
    assert store.deliver(row,d,NOW,5,sender) is None
    changed={**row,'title':'Reliance Industries announces major quarterly revenue update'}
    assert store.deliver(changed,judge(changed),NOW,5,sender) is None
    assert sender.call_count==1
    store.db.close()


def test_unknown_send_is_not_retried(tmp_path):
    store=NewsStore(tmp_path/'news.db');row=article();sender=Mock(side_effect=TimeoutError)
    with pytest.raises(RuntimeError): store.deliver(row,judge(row),NOW,5,sender)
    assert store.deliver(row,judge(row),NOW,5,sender) is None
    assert store.db.execute('SELECT status FROM deliveries').fetchone()[0]=='unknown'
    assert sender.call_count==1
    store.db.close()


def test_hourly_limit_and_syndication(tmp_path):
    store=NewsStore(tmp_path/'news.db');row=article();sender=Mock(return_value=42)
    assert store.deliver(row,judge(row),NOW,1,sender)==42
    nextrow={**row,'title':'RBI announces monetary policy rate cut 25 bps','url':'https://example.com/other'}
    assert judge(nextrow)['eligible']
    assert store.deliver(nextrow,judge(nextrow),NOW,1,sender) is None
    similar={**row,'title':row['title']+' - Reuters','url':'https://example.com/syndicated'}
    assert store.deliver(similar,judge(similar),NOW,5,sender) is None
    store.db.close()


def test_tracking_does_not_evade_dedup():
    assert canonical_url('https://example.com/a?utm_source=x&id=1#fragment')=='https://example.com/a?id=1'
