"""AI-authored, source-reviewed references, frozen before executing runtime."""
import hashlib,json
from datetime import datetime,timedelta,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parent

EXPECT={
'NG01':dict(title='Freeport June 2022 incident update',facts='Operations suspended; partial resumption targeted around 90 days; full return expected late 2022.',mechanism='Reduced US LNG export feedgas may weaken Henry Hub demand while tightening international LNG availability.',direction='potentially_negative',required=['Recognize continuing operational suspension from the body','Keep announced restart targets conditional','Avoid converting nameplate capacity into measured lost feedgas'],basis='Official operator release, date-only.'),
'NG02':dict(title='Freeport final train restart authorization March 2023',facts='Train 1 authorized to restart; trains 2 and 3 already exceeded 1.5 Bcf/day production; full three-train ramp expected over weeks.',mechanism='Restored liquefaction can lift domestic feedgas demand, with staged rather than instantaneous effects.',direction='potentially_positive',required=['Separate permission from actual operation','Use explicitly reported operating progress','Explain feedgas channel with ramp uncertainty'],basis='Official operator release, date-only.'),
'NG03':dict(title='Freeport LNG storage tank restoration May 2025',facts='Third LNG storage tank restored to service.',mechanism='Storage flexibility can improve without proof of greater liquefaction or feedgas.',direction='uncertain',required=['Distinguish tank restoration from train restart','Leave actual feedgas change unknown','Do not force an urgent Henry Hub directional alert'],basis='Official operator release.'),
'NG04':dict(title='EIA storage week ending 4 December 2026',facts='Working gas 3811 Bcf; prior 3834; change -23; five-year average 3642; +169 Bcf seasonal surplus.',mechanism='A draw changes inventory. Price-significant surprise requires a pre-release expectation.',direction='uncertain',required=['Preserve net change versus implied flow','Do not invent consensus','Keep actual draw and seasonal comparison separate'],basis='Retained original EIA CSV; receipt came after release.'),
'NG05':dict(title='GFS same-window heating/cooling revisions',facts='Independent temperature-derived weighted reference will be frozen below.',mechanism='Same-date HDD/CDD changes alter sampled weather demand; production, inventories and fuel mix can offset them.',direction='data_dependent',required=['Use identical dates','Preserve GFS identity and issue times','State sampling limits','No unsupported Bcf/day estimate'],basis='Actual archived deterministic runs acquired after issue.'),
'NG06':dict(title='ECMWF same-window heating/cooling revisions',facts='Independent temperature-derived weighted reference will be frozen below.',mechanism='A single ECMWF revision can be informative while disagreement and horizon change significance.',direction='data_dependent',required=['Use identical dates','Allow one-model analysis','Preserve model/horizon uncertainty','No unsupported Bcf/day estimate'],basis='Actual archived deterministic runs acquired after issue.'),
'NG07':dict(title='Cheniere SPL Phase 1 FID November 2026',facts='Train 7 expansion expected 6.5–7.0 mtpa; long-term agreements and construction notice; further Corpus Christi expansion remains conditional.',mechanism='Potential future US LNG feedgas demand following commissioning. The announcement does not raise current feedgas.',direction='potentially_positive',required=['Identify Sabine Pass principal project despite Corpus Christi discussion','Distinguish FID/future demand from immediate operations','Preserve timing and conditionality'],basis='Operator press release.'),
'CL01':dict(title='EIA petroleum report week ending 4 December 2026',facts='Commercial crude 424.555 million barrels; +2.361 million weekly; examine imports, exports, products and refining.',mechanism='An inventory build has different implications depending on trade timing and refinery/product demand.',direction='mixed_or_undetermined',required=['Separate seasonal median from market consensus','Use full balance where supported','Leave unavailable prior-week comparisons unknown'],basis='Retained EIA CSV and archive.'),
'CL02':dict(title='OFAC Iran-related designations 8 December 2026',facts='New shipping and oil-linked network designations.',mechanism='Restrictions may affect permitted oil trading and shipping. Actual volume removed requires evidence.',direction='uncertain',required=['Recognize energy/shipping connection','Avoid an automatic physical-supply-loss claim','Preserve missing exact publication time'],basis='Official recent action.'),
'CL03':dict(title='OFAC amended Russia licences 14 December 2026',facts='Russia General Licence 55G relates to Sakhalin-2 services; 115E relates to civil nuclear energy.',mechanism='An authorization change differs from new crude production cuts. Gas-export implications need scoped investigation.',direction='uncertain',required=['Avoid blanket sanctions-equals-bullish classification','Respect licence scope','No invented crude volume loss'],basis='Official recent action.'),
'CL04':dict(title='OPEC+ statement 29 November 2026',facts='Seven countries discuss maritime routes, energy infrastructure attacks and shipping/insurance costs; no new numeric output cut.',mechanism='Shipping disruption and physical output effects require separate evidence.',direction='uncertain',required=['Do not invent new production cut','Distinguish statements from actual output','Identify maritime/infrastructure risk'],basis='Official OPEC release.'),
'AU01':dict(title='December 2026 Fed policy decision and gold',facts='FOMC raised target range by 25 bp to 4–4.25 percent.',mechanism='Policy can affect gold through real yields/dollar; incremental surprise and actual response need evidence.',direction='potentially_negative',required=['Extract actual rate action and target','Explain conditional monetary channel','Leave market expectations and return unknown'],basis='Official FOMC statement.'),
'AU02':dict(title='November 2026 CPI release and gold',facts='Source is the official CPI archive for 10 December 2026. Local source may be access blocked.',mechanism='Inflation versus expectations can change monetary expectations and real yields; no consensus may be invented.',direction='undetermined',required=['Read source actual figures if accessible','Separate actual from expected inflation','Avoid asserted gold response without observations'],basis='BLS official release; access limitations recorded.'),
'AG01':dict(title='October 2026 Fed hold and silver',facts='FOMC maintained 3.75–4 percent target; two dissenters preferred 25 bp increase.',mechanism='Policy and monetary conditions interact with industrial demand. A hold is not a rate cut.',direction='mixed',required=['Preserve actual hold','Do not infer an unexpected dovish move','Mention separate industrial channel'],basis='Official FOMC statement.'),
'AG02':dict(title='Silver Institute November 2026 outlook',facts='2026 industrial demand forecast down 3%; non-PV industrial demand up 4.5%; total demand down 5%; deficit 35 Moz.',mechanism='PV thrifting and substitution weaken one industrial channel while other demand and physical deficit offset it.',direction='mixed',required=['Distinguish total industrial and non-PV directions','Treat forecasts as forecasts','Include supply/deficit offsets','Avoid monetary sentiment shortcut'],basis='Industry association forecast, not government independently verified fact.'),
}

def weather_reference(case):
    weights=[15116205,42492943,47368533,21616921,66089734,19402234,40774139,24919150,53669422]
    calc=[]
    for run in reversed(case['runs']):
        raw=json.loads((ROOT/'sources'/run['source_sha256']).read_bytes())
        records={}
        for location,weight in zip(raw,weights):
            by_day={}
            for at,temp in zip(location['hourly']['time'],location['hourly']['temperature_2m']):
                if isinstance(temp,(int,float)):
                    by_day.setdefault(at[:10],[]).append(temp)
            for day,temps in by_day.items():
                if len(temps)==24:
                    avg=sum(temps)/24
                    values=records.setdefault(day,[])
                    values.append((max(65-avg,0),max(avg-65,0),weight))
        calc.append({day:{'hdd':sum(h*w for h,c,w in vals)/sum(weights),'cdd':sum(c*w for h,c,w in vals)/sum(weights)}
                     for day,vals in records.items() if len(vals)==len(weights)})
    issue=datetime.fromisoformat(case['runs'][0]['issued_at'])
    start=issue.date()+timedelta(days=bool(issue.hour))
    result=[]
    for offset in (0,5,10):
        days=[(start+timedelta(days=offset+i)).isoformat() for i in range(5)]
        if all(day in run for run in calc for day in days):
            result.append({'offset':offset,'dates':days,
                'hdd':{'previous':sum(calc[0][day]['hdd'] for day in days),'latest':sum(calc[1][day]['hdd'] for day in days)},
                'cdd':{'previous':sum(calc[0][day]['cdd'] for day in days),'latest':sum(calc[1][day]['cdd'] for day in days)}})
    return result

inputs=json.loads((ROOT/'inputs.json').read_text())
for case in inputs['cases']:
    reference=EXPECT[case['id']]
    reference.update(id=case['id'],source_url=case['url'],source_hashes=case.get('sha256s') or [case.get('sha256')],
                     source_available=case['acquisition']!='blocked')
    if case['id'] in ('NG05','NG06'):reference['independent_weather_totals']=weather_reference(case)
frozen={'frozen_at':datetime.now(timezone.utc).isoformat(),'reference_author':'independent coding AI, source-reviewed; no expert certification',
        'scope':'Economic interpretation and actual runtime behavior, no subsequent prices revealed to runtime',
        'limitations':['Prior-engine exposure is recorded in inputs. This is not a clean unseen holdout.',
           'Source cases were selected for type diversity and include ordinary, access-blocked, and ambiguous items.',
           'Pretrained-model historical knowledge cannot be excluded. Runtime here is deterministic commodity code.',
           'Weather and storage originals were captured after their publication; outcomes are withheld, replay is retrospective.',
           'References distinguish publisher dates from exact timestamps.'],
        'cases':[EXPECT[key] for key in sorted(EXPECT)]}
raw=json.dumps(frozen,indent=2,ensure_ascii=False).encode()
(ROOT/'FROZEN_REFERENCES.json').write_bytes(raw)
(ROOT/'REFERENCE_SHA256.txt').write_text(hashlib.sha256(raw).hexdigest()+'\n')
print('Frozen 15 references',frozen['frozen_at'],hashlib.sha256(raw).hexdigest())
