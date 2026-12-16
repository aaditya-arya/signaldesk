"""Point-in-time snapshots of commodity fundamentals and unresolved developments."""
import json
from datetime import datetime, timedelta, timezone

from . import commodity, commodity_alerts, commodity_sources as sources, research_store as store
from .commodity_benchmarks import BENCHMARKS
from .public_research import utc

HORIZONS={'immediate':timedelta(days=2),'short':timedelta(days=14),'medium':timedelta(days=120)}
OPPOSITE={'potentially_positive','potentially_negative'}


def initialize(path):
    commodity.initialize(path)
    with store.connect(path) as db:
        db.executescript('''
          CREATE TABLE IF NOT EXISTS commodity_outlook_snapshots(
            id INTEGER PRIMARY KEY, asset TEXT NOT NULL, captured_at TEXT NOT NULL,
            content_hash TEXT NOT NULL, payload TEXT NOT NULL);
          CREATE INDEX IF NOT EXISTS commodity_outlook_asset ON commodity_outlook_snapshots(asset,id DESC);
        ''')


def timestamp(item):
    if item['as_of']:
        return utc(item['as_of'])
    if item.get('observation_date'):
        return datetime.fromisoformat(item['observation_date']).replace(tzinfo=timezone.utc)
    return None


def outlook_direction(drivers):
    directions={item['direction'] for item in drivers if item['confidence']!='open_status_unconfirmed'}
    if 'mixed' in directions or OPPOSITE<=directions:
        return 'mixed'
    return next(iter(directions & OPPOSITE),'undetermined')


def macro_background(context):
    for key, direction in (('dry_gas_production','potentially_negative'),('lng_exports','potentially_positive')):
        row=context.get('gas_flows',{}).get(key) or {}
        if not row.get('change'):
            continue
        rising=row['change']>0
        yield {'asset':'natural_gas','key':key+':'+row['period'],'family':key,'as_of':None,
               'observation_date':row['period']+'-01','title':row['name'],
               'facts':f"{row['period']}: {row['value']:,.0f} {row['unit']}; {row['change']:+,.0f} versus {row['comparison_period']}.",
               'why':'Monthly US supply or export-flow backdrop.',
               'gaps':'Monthly observations lag daily operating conditions and do not establish a current disruption.',
               'links':[row['source_url']],'direction':direction if rising else
               ('potentially_positive' if direction=='potentially_negative' else 'potentially_negative'),
               'importance':'context','horizon':'medium','evidence_confidence':'official_monthly_observation'}


def build(items, context, *, now):
    assets={asset:{} for asset in BENCHMARKS}
    for item in sorted([*items,*macro_background(context)],key=lambda x: timestamp(x) or datetime.min.replace(tzinfo=timezone.utc),reverse=True):
        stamp=timestamp(item)
        if not stamp or stamp>now:
            continue
        horizon=item['horizon']
        age=now-stamp
        family=item['family']
        facility=item.get('facility')
        context_only=family=='positioning' or item['importance']=='context' and family!='storage'
        if age>HORIZONS[horizon] and item.get('operating_state')!='disrupted':
            continue
        key=(family,facility or '',horizon,item.get('key','').split(':')[-2] if family=='weather' else '')
        if key in assets[item['asset']]:
            continue
        confidence=item['evidence_confidence']
        if age>HORIZONS[horizon]:
            confidence='open_status_unconfirmed'
        assets[item['asset']][key]={'event_key':item['key'],'family':family,'title':item['title'],'fact':item['facts'],
            'source_time':item['as_of'],'source_date':item.get('observation_date'),'direction':item['direction'],
            'horizon':horizon,'confidence':confidence,'importance':item['importance'],'urgency':item.get('urgency','routine'),
            'mechanism':item['why'],'uncertainty':item['gaps'],'sources':item['links'],'facility':facility,
            'duration':None,'operating_state':item.get('operating_state'),'context_only':context_only,
            'international_lng_direction':item.get('international_lng_direction')}
    result={}
    for asset,by_factor in assets.items():
        drivers=list(by_factor.values())
        material=[item for item in drivers if not item['context_only'] and item['family']!='fomc_decision']
        result[asset]={'asset':asset,'benchmark':BENCHMARKS[asset]['name'],
            'direction':outlook_direction(material),
            'by_horizon':{h:outlook_direction([item for item in material if item['horizon']==h]) for h in HORIZONS},
            'drivers':drivers,
            'unresolved':[item for item in drivers if item.get('operating_state')=='disrupted'],
            'basis':'Conditional fundamental drivers. No market probability.'}
    return result


def refresh(path=commodity.DB, *, now=None):
    now=now or datetime.now(timezone.utc)
    initialize(path)
    context=sources.context_status(path)
    current=build(commodity_alerts.assess(path,now=now),context,now=now)
    with store.connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        for asset,result in current.items():
            old=db.execute('SELECT content_hash,payload FROM commodity_outlook_snapshots WHERE asset=? ORDER BY id DESC LIMIT 1',
                           (asset,)).fetchone()
            digest=store.fingerprint(result)
            if old and old['content_hash']==digest:
                current[asset]=json.loads(old['payload'])
                continue
            previous=json.loads(old['payload']) if old else {}
            new={driver['event_key'] for driver in result['drivers']}
            before={driver['event_key'] for driver in previous.get('drivers',[])}
            result.update(captured_at=now.isoformat(),previous_direction=previous.get('direction'),
                          added_driver_keys=sorted(new-before),retired_driver_keys=sorted(before-new),
                          direction_changed=bool(previous and previous['direction']!=result['direction']))
            db.execute('INSERT INTO commodity_outlook_snapshots(asset,captured_at,content_hash,payload) VALUES(?,?,?,?)',
                       (asset,result['captured_at'],digest,store.encode(result)))
    return current


def history(path=commodity.DB, *, limit=5):
    if not path.exists():
        return {}
    with store.connect(path,readonly=True) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='commodity_outlook_snapshots'").fetchone():
            return {}
        return {asset:[json.loads(row[0]) for row in db.execute(
            'SELECT payload FROM commodity_outlook_snapshots WHERE asset=? ORDER BY id DESC LIMIT ?',(asset,limit))]
            for asset in BENCHMARKS}
