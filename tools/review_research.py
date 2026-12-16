"""Append an independently completed review, bound to exact event/source versions.

Templates contain unchecked fields. This command never approves its own extraction.
"""
import argparse
import json
from pathlib import Path
from server import research_store as store
from server.fundamental import DB, CHECKS, workbench

FACT_CHECKS=('financial_values','financial_basis','units_and_currency','reporting_period_and_publication')


def submit_financial(review,db_path=DB):
    """Financial knowledge can be reviewed without first approving stock prices."""
    if review.get('target')!='financial_facts_verified':raise ValueError('Expected financial-only review')
    if not review.get('independent_reviewer') or review.get('independent_of_extraction') is not True:raise ValueError('Named independent reviewer and explicit independence attestation required')
    if review['independent_reviewer'].lower() in ('signaldesk','codex','automatic','llm','model'):raise ValueError('Extraction self-review is not independent verification')
    if not review.get('financial_source_reviews'):raise ValueError('No financial source reviews')
    with store.connect(db_path,readonly=True) as db:
        known={r['id']:json.loads(r['payload']) for r in db.execute('SELECT id,payload FROM research_facts')}
        for batch in review['financial_source_reviews']:
            if not batch.get('fact_bindings'):raise ValueError('No exact financial fact versions supplied')
            selected=[]
            for fid,digest in batch['fact_bindings'].items():
                f=known.get(fid)
                if not f or store.fingerprint(f)!=digest:raise ValueError('Financial fact binding changed or missing')
                if f['basis'] not in ('standalone','consolidated'):raise ValueError('Resolve unknown financial scope before verification')
                selected.append(f)
            for name in FACT_CHECKS:
                check=batch.get('checks',{}).get(name,{})
                if check.get('passed') is not True or not check.get('notes') or not check.get('source_sha256'):raise ValueError('Every financial check needs a decision, notes and retained sources: '+name)
                if not {f['source_sha256'] for f in selected}.issubset(set(check['source_sha256'])):raise ValueError('Every reviewed statement must be cited')
                for sha in check['source_sha256']:
                    source=db.execute('SELECT content FROM research_artifacts WHERE sha256=?',(sha,)).fetchone()
                    if not source or store.fingerprint(bytes(source[0]))!=sha:raise ValueError('Review source missing or corrupt')
    review={**review,'events':[],'created_at':store.stamp()};review['id']=store.fingerprint(review)
    with store.connect(db_path) as db:
        db.execute('CREATE TABLE IF NOT EXISTS research_reviews(id TEXT PRIMARY KEY,created_at TEXT NOT NULL,payload TEXT NOT NULL)')
        db.execute('INSERT INTO research_reviews VALUES(?,?,?)',(review['id'],review['created_at'],store.encode(review)))
    return review['id']


def binding(row):
    return store.fingerprint({'event':row['event'],'facts':row['facts'],'outcomes':row['outcomes'],'flags':row['flags']})


def fundamental_binding(row):
    return store.fingerprint({'event':row['event'],'annual_revenue':row['facts'].get('annual_revenue_cr')})


def submit(review, rows, db_path=DB):
    if review.get('target') not in ('research_verified','fundamental_verified'):raise ValueError('Only paper research/fundamental review is supported; operational approval is separate')
    fundamental_only=review['target']=='fundamental_verified'
    if not review.get('independent_reviewer') or review['independent_reviewer'].lower() in ('signaldesk','codex','model','llm','grounded_patterns_v1','automatic'):
        raise ValueError('A named independent reviewer is required')
    if review.get('independent_of_extraction') is not True:raise ValueError('Reviewer independence must be explicitly attested')
    if not isinstance(review.get('events'),list) or not review['events']:raise ValueError('No event reviews supplied')
    known={r['id']:r for r in rows}
    shared={item['id']:item for item in review.get('financial_source_reviews',[])}
    for item in review['events']:
        row=known.get(item.get('id'))
        if row is None or item.get('evidence_binding')!=(fundamental_binding(row) if fundamental_only else binding(row)):raise ValueError('Missing event or changed evidence binding')
        if row['eligibility'] not in ('provisional','research_verified'):raise ValueError('Resolve raw extraction/identity/date exclusions before promotion')
        if fundamental_only:
            revenue=row['facts'].get('annual_revenue_cr')
            if not revenue or revenue['id'] not in row.get('independently_reviewed_fact_ids',[]):raise ValueError('Independent annual-revenue fact review is required before fundamental event approval')
            if 'stale_annual_revenue_cr' in row['flags']:raise ValueError('Annual revenue is stale')
        elif not row['outcomes'].get('1D'):raise ValueError('Complete aligned outcome required')
        elif row['features']['missing'] or any(f.startswith('stale_') for f in row['flags']):raise ValueError('Complete non-stale protocol financial/context features required')
        turnover=row['pre_context'].get('median_turnover_proxy_inr')
        if not fundamental_only and (not turnover or 100000/turnover>.01):raise ValueError('Protocol liquidity participation limit failed or unknown')
        allowed={row['event']['source_sha256']}|{f['source_sha256'] for f in row['facts'].values()}
        with store.connect(db_path,readonly=True) as db:
            for sid in row['outcomes'].get('1D',{}).get('price_sources',{}).values():
                found=db.execute('SELECT sha256 FROM research_sources WHERE id=?',(sid,)).fetchone()
                if found:allowed.add(found[0])
        for check in (('identity','publication') if fundamental_only else CHECKS):
            evidence=item.get('checks',{}).get(check,{})
            shared_ids=evidence.get('shared_review_ids') or ([evidence['shared_review_id']] if evidence.get('shared_review_id') else [])
            if shared_ids:
                if check not in ('financial_basis','financial_values'):raise ValueError('Only financial checks can use a shared statement review')
                commons=[shared.get(k) for k in shared_ids]
                if any(not c for c in commons):raise ValueError('Shared financial review missing')
                bound={f['id'] for f in row['facts'].values()}
                if not bound.issubset({fid for c in commons for fid in c.get('fact_ids',[])}):raise ValueError('Shared review does not cover exact selected financial fact versions')
                shared_checks=[c.get('checks',{}).get(check,{}) for c in commons]
                if any(c.get('passed') is not True or not c.get('notes') or not c.get('source_sha256') for c in shared_checks):raise ValueError('Every shared statement check needs an independent decision, notes and sources')
                evidence={'passed':True,'notes':'\n'.join(c['notes'] for c in shared_checks),'source_sha256':sorted({h for c in shared_checks for h in c['source_sha256']})}
            if evidence.get('passed') is not True or not evidence.get('notes') or not evidence.get('source_sha256'):
                raise ValueError('Every independent check needs passed=true, notes and cited retained source hashes: '+check)
            for digest in evidence['source_sha256']:
                with store.connect(db_path,readonly=True) as db:
                    found=db.execute('SELECT content FROM research_artifacts WHERE sha256=?',(digest,)).fetchone()
                if not found or store.fingerprint(bytes(found[0]))!=digest:raise ValueError('Cited source unavailable or corrupt')
            if check in ('identity','publication','financial_basis','financial_values','price_alignment') and not allowed.intersection(evidence['source_sha256']):
                raise ValueError('Check must cite the event, its financial evidence or its actual price records')
            if check in ('financial_basis','financial_values') and not {f['source_sha256'] for f in row['facts'].values()}.issubset(set(evidence['source_sha256'])):
                raise ValueError('Financial review must cite every selected statement source')
    review={**review,'created_at':store.stamp()};review['id']=store.fingerprint(review)
    with store.connect(db_path) as db:
        db.execute('CREATE TABLE IF NOT EXISTS research_reviews(id TEXT PRIMARY KEY,created_at TEXT NOT NULL,payload TEXT NOT NULL)')
        db.execute('INSERT INTO research_reviews VALUES(?,?,?)',(review['id'],review['created_at'],store.encode(review)))
    return review['id']


def main():
    p=argparse.ArgumentParser()
    p.add_argument('action',choices=['template','submit','fact-template','fact-submit','fundamental-template','fundamental-submit'])
    p.add_argument('file',type=Path)
    p.add_argument('--company')
    p.add_argument('--ready-only',action='store_true',help='Restrict event templates to complete non-stale provisional primary outcomes')
    args=p.parse_args();rows=workbench()['events']
    if args.action=='fact-template':
        candidates=[r for r in rows if r['eligibility']=='provisional' and (not args.company or r['event']['company']==args.company)]
        if args.ready_only:candidates=[r for r in candidates if not r['features']['missing'] and not any(k.startswith('stale_') for k in r['flags']) and r['outcomes'].get('1D')]
        required={f['id'] for r in candidates for f in r['facts'].values()}
        with store.connect(DB,readonly=True) as db:originals=[json.loads(r[0]) for r in db.execute('SELECT payload FROM research_facts')]
        groups={}
        for f in originals:
            if f['id'] not in required:continue
            key=(f['company'],f['period_end'],f['basis'],f['source_sha256'])
            item=groups.setdefault(key,{'company':key[0],'period_end':key[1],'basis':key[2],'source_url':f['source_url'],'fact_bindings':{},'facts':[],
                'checks':{k:{'passed':False,'notes':'','source_sha256':[]} for k in FACT_CHECKS}})
            item['fact_bindings'][f['id']]=store.fingerprint(f);item['facts'].append(f)
        template={'target':'financial_facts_verified','independent_reviewer':'','independent_of_extraction':False,'financial_source_reviews':list(groups.values())}
        args.file.parent.mkdir(parents=True,exist_ok=True);args.file.write_text(json.dumps(template,indent=2),encoding='utf-8')
        print('Unchecked independent financial-source batches:',len(groups))
    elif args.action=='fact-submit':print('Saved independent financial-only review:',submit_financial(json.loads(args.file.read_text()),DB))
    elif args.action in ('template','fundamental-template'):
        fundamental_only=args.action=='fundamental-template'
        selected=[r for r in rows if r['eligibility']=='provisional' and (not args.company or r['event']['company']==args.company)]
        if fundamental_only:selected=[r for r in selected if r['facts'].get('annual_revenue_cr') and 'stale_annual_revenue_cr' not in r['flags']]
        if args.ready_only:selected=[r for r in selected if not r['features']['missing'] and not any(k.startswith('stale_') for k in r['flags']) and r['outcomes'].get('1D')]
        statements={}
        for r in selected:
            for f in r['facts'].values():
                key=(f['company'],f['period_end'],f['basis'],f['source_sha256'])
                entry=statements.setdefault(key,{'id':store.fingerprint(key),'company':key[0],'period_end':key[1],'basis':key[2],
                     'source_sha256':key[3],'source_url':f['source_url'],'fact_ids':set(),
                     'checks':{k:{'passed':False,'notes':'','source_sha256':[]} for k in ('financial_basis','financial_values')}})
                entry['fact_ids'].add(f['id'])
        for entry in statements.values():entry['fact_ids']=sorted(entry['fact_ids'])
        template={'target':'fundamental_verified' if fundamental_only else 'research_verified','independent_reviewer':'','independent_of_extraction':False,
                  'financial_source_reviews':list(statements.values()),
                  'events':[{'id':r['id'],'evidence_binding':fundamental_binding(r) if fundamental_only else binding(r),'title':r['event']['title'],
                             'checks':{k:{'passed':False,'notes':'','source_sha256':[]} for k in CHECKS}} for r in selected]}
        for item,r in zip(template['events'],selected):
            refs=sorted({store.fingerprint((f['company'],f['period_end'],f['basis'],f['source_sha256'])) for f in r['facts'].values()})
            for k in ('financial_basis','financial_values'):item['checks'][k]={'shared_review_ids':refs}
            match=r.get('source_corroboration',{}).get('matched_record')
            if match:
                cites=[r['event']['source_sha256'],match['metadata_source_sha256'],match['attachment']['sha256']]
                item['checks']['publication'].update(notes='Automated source evidence: exact source text in NSE copy; dissemination '+match['exchange_published_at']+'. Independent review remains unchecked.',source_sha256=cites)
                item['checks']['identity'].update(notes='Exact filing text corroborated. Reviewer must still check canonical economic event/underlying contract repetition.',source_sha256=cites)
            prices=r.get('primary_price_corroboration',{})
            if prices.get('all_four_legs_match'):
                cited={p['source_sha256'] for p in prices['checks']}
                with store.connect(DB,readonly=True) as db:
                    for sid in r['outcomes']['1D']['price_sources'].values():
                        value=db.execute('SELECT sha256 FROM research_sources WHERE id=?',(sid,)).fetchone()
                        if value:cited.add(value[0])
                item['checks']['price_alignment'].update(notes='All four primary price legs match independent official NSE daily reports. Adjustment and calendar completeness remain separate checks.',source_sha256=sorted(cited))
            calendar=r.get('calendar_corroboration',{})
            if calendar.get('source_sha256'):item['checks']['calendar'].update(notes=calendar['status']+'. Review ad-hoc closures and special sessions before approval.',source_sha256=calendar['source_sha256'])
            action=r.get('source_corroboration',{}).get('corporate_action_window')
            if action:item['checks']['corporate_actions'].update(notes='Official query in holding window: '+json.dumps(action['observed_actions'])+'. Review completeness and relevant pre-event context adjustments.',source_sha256=[action['source_sha256']])
            if fundamental_only:item['checks']={k:v for k,v in item['checks'].items() if k in ('identity','publication')}
        if fundamental_only:template['financial_source_reviews']=[]
        args.file.parent.mkdir(parents=True,exist_ok=True)
        args.file.write_text(json.dumps(template,indent=2),encoding='utf-8')
        print('Unchecked event review templates:',len(selected))
    else:print('Saved research-only review:',submit(json.loads(args.file.read_text(encoding='utf-8')),rows))


if __name__=='__main__':main()
