"""Local, blinded evaluation of a sample drawn independently of the alert stream."""
from collections import defaultdict
from datetime import datetime
from math import ceil
from statistics import median


def instant(value):
    at = datetime.fromisoformat(value)
    if at.tzinfo is None:
        raise ValueError('Timezone required')
    return at


def exposure_path(edges, cutoff):
    """Require dated, sourced edges throughout a possible indirect exposure."""
    if len(edges)!=3:
        return None
    for edge,roles in zip(edges, [('policy',),('product',),('supplier','competitor')]):
        if (edge.get('role') not in roles or not edge.get('source') or not edge.get('quote')
                or not edge.get('dated') or instant(edge['dated'])>instant(cutoff)):
            return None
    if edges[0].get('to')!=edges[1].get('from') or edges[1].get('to')!=edges[2].get('from'):
        return None
    if not edges[0].get('to') or not edges[1].get('to') or not edges[2].get('from'):
        return None
    return edges[2].get('listed_issuer')


def freeze(db, event, arm, thesis):
    """Both arms must be registered before the common cutoff. Outcomes live separately."""
    required = ('thesis','alternative','invalidation','horizon','evidence_ids')
    if arm not in ('baseline','candidate') or any(not thesis.get(k) for k in required):
        raise ValueError('Incomplete prospective registration')
    from .research_store import stamp,encode
    frozen=stamp()
    if not set(thesis['evidence_ids']).issubset(event['sources']):
        raise ValueError('Missing evidence reference')
    if not event.get('cluster') or not event.get('sources') or instant(frozen)>instant(event['cutoff']) or any(
            instant(event['sources'][k])>instant(event['cutoff']) for k in thesis['evidence_ids']):
        raise ValueError('Evidence cutoff exceeded')
    db.execute("""CREATE TABLE IF NOT EXISTS frozen_review(
        cluster TEXT, arm TEXT, cutoff TEXT, frozen TEXT, source_set TEXT, thesis TEXT,
        PRIMARY KEY(cluster,arm))""")
    shared=encode(sorted(event['sources'].items()))
    prior=db.execute('SELECT cutoff,source_set FROM frozen_review WHERE cluster=?',(event['cluster'],)).fetchone()
    if prior and tuple(prior)!=(event['cutoff'],shared):
        raise ValueError('Comparison requires identical evidence and cutoff')
    db.execute('INSERT INTO frozen_review VALUES(?,?,?,?,?,?)',
               (event['cluster'],arm,event['cutoff'],frozen,shared,encode(thesis)))


def weekly(sample):
    groups=defaultdict(list)
    seen=set()
    for row in sample:
        if not row.get('independent_source') or row['cluster'] in seen:
            raise ValueError('An independent reference and one adjudicated row per cluster are required')
        seen.add(row['cluster'])
        for key in ('all','source/'+row['source'],'type/'+row['event_type']):
            groups[key].append(row)
    result={}
    for key,rows in groups.items():
        sent=[r for r in rows if r['receipts']]
        material=[r for r in rows if r['material']]
        lags=sorted((min(map(instant,r['receipts']))-instant(r['public'])).total_seconds()
                    for r in sent if r.get('public'))
        if lags and lags[0]<0:
            raise ValueError('Receipt predates publication')
        result[key]=dict(n=len(rows),material=len(material),sent=len(sent),
            missed=sum(not r['receipts'] for r in material),
            suppressed=sum(r['screen']=='suppressed' for r in rows),
            recall=sum(bool(r['receipts']) for r in material)/len(material) if material else None,
            incorrect_claims=sum(r['incorrect_claims'] for r in sent),
            repeats=sum(len(set(r['receipts']))-1 for r in sent),
            timing_n=len(lags),median_seconds=median(lags) if lags else None,
            p95_seconds=lags[ceil(.95*len(lags))-1] if lags else None,
            analysis_pct=100*sum(bool(r['verified_analysis'] and r.get('analysis_source')) for r in sent)/len(sent) if sent else None,
            missing_outcomes=sum(r.get('outcome') is None for r in rows))
    return result


def compare(db, labels, holdout_start):
    """Adjudicate paired prospective observations in the later holdout only."""
    import json
    counts={'pairs':0,'missing_outcomes':0,'incremental_findings':0,'directional_n':0,
            'baseline_errors':0,'candidate_errors':0,'candidate_misses':0,'baseline_misses':0}
    for cluster,cutoff,base,trial in db.execute("""SELECT b.cluster,b.cutoff,b.thesis,c.thesis
            FROM frozen_review b JOIN frozen_review c ON b.cluster=c.cluster
            WHERE b.arm='baseline' AND c.arm='candidate'"""):
        if instant(cutoff)<instant(holdout_start):
            continue
        counts['pairs']+=1
        label=labels.get(cluster)
        if not label or instant(label['observed'])<=instant(cutoff):
            counts['missing_outcomes']+=1
            continue
        for arm in ('baseline','candidate'):
            counts[arm+'_errors']+=label[arm]['incorrect_claims']
            counts[arm+'_misses']+=int(label['material'] and not label[arm]['identified'])
        counts['incremental_findings']+=len(set(label['candidate']['verified_findings'])-
                                           set(label['baseline']['verified_findings']))
        for arm,proposal in [('baseline',json.loads(base)),('candidate',json.loads(trial))]:
            if (proposal.get('direction') in ('up','down') and proposal.get('instrument')
                    and proposal['instrument']==label.get('continuous_instrument')
                    and label.get('excess_return') is not None and label['horizon']==proposal['horizon']):
                counts['directional_n']+=1
                correct=label['excess_return']*(1 if proposal['direction']=='up' else -1)>0
                counts[arm+'_correct']=counts.get(arm+'_correct',0)+int(correct)
    return counts
