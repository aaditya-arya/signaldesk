"""Explainable importance decisions for dated, source-backed commodity changes."""
from datetime import date, datetime, timedelta, timezone
from html import escape
from urllib.parse import urlsplit

from . import commodity, commodity_news, commodity_sources as sources
from .commodity_benchmarks import BENCHMARKS
from .notification_time import timing_line
from .news_importance import direction_badge
from .public_research import utc

LABELS={'natural_gas':'Natural Gas','crude_oil':'Crude Oil','gold':'Gold','silver':'Silver'}


def decision(asset, key, as_of, title, facts, why, gaps, links, *, magnitude, threshold,
             received_at=None, time_label='Published (source)', observation_date=None,direction='uncertain',
             family=None,horizon='short',evidence_confidence='official_observation'):
    important=abs(magnitude)>=threshold
    return {'asset':asset,'key':key,'as_of':as_of,'title':title,'facts':facts,'why':why,'gaps':gaps,
            'received_at':received_at,'time_label':time_label,'observation_date':observation_date,'direction':direction,
            'links':links,'importance':'high' if important else 'watch',
            'benchmark':BENCHMARKS[asset]['name'],'family':family or key.split(':',1)[0],
            'horizon':horizon,'evidence_confidence':evidence_confidence,
            'urgency':'routine','magnitude':magnitude,
            'explanation':f'Measured change {magnitude:+.2f}. Delivery threshold {threshold:g} in the same units.'}


def inventory_decisions(gas, oil):
    report=gas.get('latest_release')
    if report:
        surprise=report['surprise']
        facts=(f"US Lower 48 storage changed {report['net_change_bcf']:+,} Bcf to {report['working_gas_bcf']:,} Bcf "
               f"for the week ending {report['week_ending']}.")
        average=report.get('five_year_average_bcf')
        deficit=(average-report['working_gas_bcf'])/average if average else None
        if deficit is not None:
            facts+=f" Stocks are {-deficit:+.1%} relative to the five-year average."
        if surprise.get('surprise_bcf') is None:
            review=decision('natural_gas','storage:'+report['week_ending'],report['released_at'],'EIA storage release',
                            facts,'The withdrawal or injection changes available inventoried gas.',
                            'Pre-release market consensus is unavailable. Forecasts and five-year averages are separate comparisons.',
                            [report['source_url']],magnitude=0,threshold=15,
                            received_at=report.get('acquired_at'),time_label='Published (EIA)')
            review.update(importance='context',explanation='No eligible market consensus for this release.',
                          direction=('potentially_positive' if deficit is not None and deficit>=.05 else
                                     'potentially_negative' if deficit is not None and deficit<=-.05 else 'uncertain'))
            yield review
        else:
            delta=surprise['surprise_bcf']
            expected=surprise['expectation']
            review=decision('natural_gas','storage:'+report['week_ending'],report['released_at'],'EIA storage surprise',
                           facts+f" The captured consensus was {expected['expected_net_change_bcf']:+g} Bcf. Surprise {delta:+g} Bcf.",
                           'Storage was looser than expected.' if delta>0 else 'Storage was tighter than expected.' if delta<0 else 'Storage matched expectations.',
                           'Weather, LNG feedgas, production and positioning can offset the inventory signal.',
                           [report['source_url'],expected['source_url']],magnitude=delta,threshold=15,
                           received_at=report.get('acquired_at'),time_label='Published (EIA)',
                           direction='potentially_negative' if delta>0 else 'potentially_positive' if delta<0 else 'uncertain',
                           evidence_confidence='official_actual_and_retained_consensus')
            review['urgency']='scheduled'
            if deficit is not None and deficit>=.05 and delta<=-8:
                review.update(importance='high',explanation='Tighter-than-expected storage reinforced an existing seasonal inventory deficit.')
            yield review
    if oil:
        baseline=oil.get('seasonal_typical_change_million_bbl')
        expectation=oil.get('consensus')
        actual=oil['net_change_million_bbl']
        delta=actual-expectation['expected_net_change_million_bbl'] if expectation else actual-baseline if baseline is not None else 0
        facts=f"US commercial crude stocks changed {actual:+.2f} million barrels to {oil['stock_million_bbl']:.2f} million."
        if expectation:
            facts+=f" Captured consensus {expectation['expected_net_change_million_bbl']:+.2f} million. Surprise {delta:+.2f} million."
        if baseline is not None:
            facts+=f" Same-week historical median {baseline:+.2f} million."
        balance=oil.get('balance') or {}
        for field,label in (('gasoline','Gasoline stocks'),('distillates','Distillate stocks'),
                            ('imports','Crude imports'),('exports','Crude exports'),('refinery_crude_input','Refinery crude runs')):
            row=balance.get(field) or {}
            if row.get('change') is not None:
                unit='million bbl/day' if 'per day' in row['unit'] else 'million bbl'
                facts+=f" {label} {row['change']/1000:+.2f} {unit}."
        product_moves=[balance.get(field,{}).get('change') for field in ('gasoline','distillates')]
        confirm=all(move is not None and move*delta>0 for move in product_moves)
        disagree=all(move is not None and move*delta<0 for move in product_moves)
        why=('Commercial crude and both product inventories moved in a consistent direction.'
             if confirm else 'Product inventories moved against the crude signal.' if disagree
             else 'Crude stocks reflect the balance of production, trade and refinery runs.')
        review=decision('crude_oil','inventory:'+oil['week_ending'],oil['scheduled_at'],'EIA petroleum balance',facts,why,
            'Trade timing, refinery demand and implied product supplied can explain different parts of the balance. Consensus is required to measure an expectations surprise.',
            [oil['source_url'],sources.OIL_HISTORY]+([expectation['source_url']] if expectation else []),
            magnitude=delta,threshold=4 if expectation else 6,received_at=oil.get('acquired_at'),time_label='Scheduled release (EIA)',
            direction='mixed' if disagree else 'potentially_negative' if delta>0 else 'potentially_positive' if delta<0 else 'uncertain',
            evidence_confidence='official_actual_and_retained_consensus' if expectation else 'official_seasonal_comparison')
        review.update(urgency='scheduled',importance='high' if (expectation and abs(delta)>=4 and not disagree
                      or confirm and abs(delta)>=3) else 'watch',
                      explanation=('Unexpected inventory change judged against the captured consensus and product balances.'
                                   if expectation else 'Seasonal deviation assessed alongside gasoline and distillate inventory direction.'))
        yield review


def weather_decisions(weather, now, *, tight_storage=False):
    runs=[(name,run,utc(run['latest_issued_at'])) for name,run in weather.items() if run]
    runs=[item for item in runs if timedelta(0)<=now-item[2]<=timedelta(hours=24)]
    if not runs:
        return
    issue=max(item[2] for item in runs)
    start=issue.date()+timedelta(days=bool(issue.hour))
    for offset,horizon in ((0,'immediate'),(5,'short'),(10,'medium')):
        days=[(start+timedelta(days=offset+day)).isoformat() for day in range(5)]
        for metric,label in (('hdd','heating'),('cdd','cooling')):
            changes=[]
            for model,run,stamp in runs:
                if not all(day in run['daily'] for day in days):
                    continue
                prev=sum(run['daily'][day][metric]['previous'] for day in days)
                latest=sum(run['daily'][day][metric]['latest'] for day in days)
                delta=latest-prev
                changes.append((model,run,stamp,prev,latest,delta,delta/prev if prev else None))
            if not changes:
                continue
            leading=max(changes,key=lambda x:abs(x[5]))
            if abs(leading[5])<2:
                continue
            positive=leading[5]>0
            opposing=any(x[5]*leading[5]<0 and abs(x[5])>=5 for x in changes)
            consensus=len(changes)>1 and all(x[5]*leading[5]>0 and abs(x[5])>=8
                and (x[6] is None or abs(x[6])>=.08) for x in changes)
            solo=abs(leading[5])>=18 and (leading[6] is None or abs(leading[6])>=.15)
            constrained=tight_storage and positive and leading[5]>=10
            high=(horizon!='medium' and (consensus or solo or constrained)
                  and (not opposing or abs(leading[5])>=25))
            direction='mixed' if opposing else 'potentially_positive' if positive else 'potentially_negative'
            facts=f"Days {offset+1}–{offset+5} ({days[0]} to {days[-1]} UTC), population-weighted where available. "
            facts+='; '.join(f"{'GFS' if model.startswith('gfs') else 'ECMWF'} {prev:.1f} → {latest:.1f} {metric.upper()}"
                f" ({delta:+.1f}"+(f", {pct:+.1%}" if pct is not None else '')+')'
                for model,_,_,prev,latest,delta,pct in changes)+'.'
            why=('The models disagree on the direction of the demand revision.' if opposing else
                 f"The revised window points to {'higher' if positive else 'lower'} potential {label} demand.")
            review=decision('natural_gas',f'weather:{start}:{offset}:{metric}:{direction}',max(x[2] for x in changes).isoformat(),
                f'US {label} forecast revision',facts,why,
                'Deterministic forecasts and a regional grid proxy. Verify subsequent runs, inventories and actual gas use.',
                [x[1]['latest_source'] for x in changes],magnitude=leading[5],threshold=18,
                received_at=max((x[1]['latest_acquired_at'] for x in changes),key=utc),
                time_label='Forecast run (UTC converted to IST)',direction=direction,family='weather',horizon=horizon,
                evidence_confidence='multiple_deterministic_runs' if len(changes)>1 else 'single_deterministic_run')
            review.update(importance='high' if high else 'watch',urgency='time_sensitive' if high else 'routine',
                          explanation='Forecast-window significance considers lead time, degree days, relative revision, model agreement and storage tightness.',
                          forecast_evidence=[{'model':x[0],'previous':x[3],'latest':x[4],'change':x[5],
                             'percent_change':x[6]*100 if x[6] is not None else None,'dates':days} for x in changes])
            yield review


def metal_decisions(context, now):
    yields=context['macro'].get('DFII10') or {}
    dollar=context['macro'].get('DTWEXBGS') or {}
    if (yields.get('change') is not None and dollar.get('change') is not None and dollar.get('value',0)>0
            and yields.get('comparison_period')==dollar.get('comparison_period') and yields.get('period')==dollar.get('period')
            and 0<=(now.date()-date.fromisoformat(yields['period'])).days<=2):
        bps=100*yields['change']
        dollar_change=100*dollar['change']/(dollar['value']-dollar['change']) if dollar['value']>dollar['change'] else 0
        if bps*dollar_change>0:
            received=context['received_at'].get('macro')
            if received:
                review=decision('gold','macro:'+yields['period'],received,'US real yields and dollar moved together',
                           f"Over five observations to {yields['period']}, US 10-year real yields changed {bps:+.0f} bp "
                           f"and the broad dollar index changed {dollar_change:+.2f}%.",
                           'A stronger dollar and higher real yields can weigh on gold.' if bps>0 else 'Softer US yields and dollar can support gold.',
                           'ETF flows, central-bank demand and risk sentiment can outweigh this macro relationship.',
                           [yields['source_url'],dollar['source_url']],magnitude=bps,threshold=15,
                           received_at=received,observation_date=yields['period'],
                           direction='potentially_negative' if bps>0 else 'potentially_positive')
                if abs(dollar_change)<1:
                    review['importance']='watch'
                yield review
                yield {**review,'asset':'silver','benchmark':BENCHMARKS['silver']['name'],'importance':'watch',
                       'gaps':'Silver’s industrial demand and physical availability can offset the shared monetary driver.'}
    for asset in ('gold','silver'):
        row=context['positioning'].get(asset) or {}
        if (not row.get('previous_open_interest') or row.get('net_change') is None
                or (now.astimezone(commodity.EASTERN).date()-date.fromisoformat(row['positions_as_of'])).days!=3):
            continue
        shift=100*row['net_change']/row['previous_open_interest']
        received=context['received_at'].get('positioning')
        if not received:
            continue
        review=decision(asset,'positioning:'+row['positions_as_of'],received,'Managed-money positioning shifted',
                       f"CFTC futures-only data dated {row['positions_as_of']} show a {row['net_change']:+,} net-contract "
                       f"change in managed-money positions, {shift:+.1f}% of prior open interest.",
                       'A large change in speculative exposure matters for crowding and reversal risk.',
                       'CFTC positions are delayed. The move alone gives no evidence of a change in industrial demand or physical supply.',
                       [sources.COT_URL],magnitude=shift,threshold=5,
                       received_at=received,observation_date=row['positions_as_of'])
        yield {**review,'importance':'context','explanation':'Delayed positioning is useful context for crowding, not an immediate supply or demand catalyst.'}


def news_decisions(events):
    for event in events:
        result=event['interpretation']
        for asset in result['assets']:
            item=decision(asset,'news:'+event['id'],event['published_at'],result['headline'][:180],
                result['fact'][:400],result['mechanism'],result['counterargument'],[event['url']],
                magnitude=0,threshold=1,received_at=event['acquired_at'],observation_date=event['public_date']
                if not event['published_at'] else None,direction=result['direction'],
                family=result['family'],horizon=result['horizon'],evidence_confidence=event['verification'])
            urgent=result['urgency']=='time_sensitive' and event['verification']=='official_publisher_detail'
            item.update(importance='high' if urgent and event['published_at'] else 'watch',urgency=result['urgency'],
                        news_id=event['id'],facility=result['facility'],operating_state=result['operating_state'],
                        international_lng_direction=result['international_lng_direction'],
                        explanation='Primary-source event and benchmark-specific mechanism. Undisclosed quantities are left open.')
            yield item


def assess(path=commodity.DB, *, now=None, inventory_only=False):
    now=now or datetime.now(timezone.utc)
    context={} if inventory_only else sources.context_status(path)
    oil=commodity.oil_expectations(path,sources.latest_context(path,'crude_oil')) if inventory_only and path.exists() else context.get('crude_oil')
    gas=commodity.status(path)
    updates=list(inventory_decisions(gas,oil))
    if context:
        storage=gas.get('latest_release') or {}
        tight=storage and storage['working_gas_bcf']<=.95*storage['five_year_average_bcf']
        updates.extend(weather_decisions(context['weather'],now,tight_storage=tight))
        updates.extend(metal_decisions(context,now))
        updates.extend(news_decisions(commodity_news.recent(path,interpreted=True)))
    for item in updates:
        item['fresh']=bool(item['as_of'] and timedelta(0)<=now-utc(item['as_of'])<=timedelta(hours=12))
    return updates


def render(item):
    if item.get('observation_date'):
        timing=f"<b>Data date</b> · {escape(item['observation_date'])} (publication time unavailable)"
    else:
        timing=timing_line(item['time_label'],item['as_of'])
    links=' · '.join(f'<a href="{escape(url,quote=True)}">Source {index}</a>'
                     for index,url in enumerate(item['links'],1) if urlsplit(url).scheme=='https')
    return '\n'.join((
        f"<b>Commodity · {LABELS[item['asset']]}</b>",
        f"{direction_badge(item.get('direction'))} <b>{escape(item['title'])}</b>",
        escape(item.get('benchmark',BENCHMARKS[item['asset']]['name'])), timing, '',
        escape(item['facts']), '',
        '<b>Why it matters</b>',escape(item['why']), '',
        '<b>Watch</b> · '+escape(item['gaps']), '',
        '<i>Official data checks · No AI</i>',links,
    ))
