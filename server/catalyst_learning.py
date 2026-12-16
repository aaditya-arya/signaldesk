"""General catalyst evidence/outcome catalog, separate from verified training.

This stores experimental records, not a fitted model or a promotion decision.
An order/revenue ratio is optional. Rejected model claims are never features.
"""
import json
from pathlib import Path
import re

from . import research_store as store
from .public_research import utc

VERSION='catalyst-evidence-v1'
CATEGORIES=[
    ('administrative',r'trading window|postal ballot|newspaper publication|duplicate share|loss of share'),
    ('business_closure_restructuring',r'closure of (?:business|operations)|discontinu|exit.{0,25}(?:cit|market|business)|restructur|divest|slump sale'),
    ('acquisition_ownership',r'acquisit|merger|demerger|amalgamat|strategic investment'),
    ('debt_financing',r'repayment|redemption|prepay|refinanc|default|insolvency|commercial paper'),
    ('earnings',r'financial result|earnings|quarterly result|revenue.{0,20}(?:profit|loss)'),
    ('order_disclosure',r'bagging|receiving of orders|order (?:win|award)|(?:secur|receiv|award).{0,35}(?:order|contract)|contract award|power purchase agreement'),
    ('capacity_capex',r'capacity addition|capacity expan|new factory|new plant|capital expend'),
    ('trade_competition_policy',r'anti.?dumping|imports?.{0,40}(?:restrict|rubber)|import alert|export restric|safeguard|competitor'),
    ('regulatory_approval',r'usfda|fda approval|regulatory approval|warning letter'),
    ('commodity_pricing',r'natural gas price|crude oil price|commodity|copper price|raw material'),
    ('monetary_government_policy',r'monetary policy|repo rate|policy rate|government|cabinet|budget'),
    ('ownership_transaction',r'promoter|disposal of shares|takeover|securities.{0,20}dispos'),
]


def category(text):
    return next((name for name,pattern in CATEGORIES if re.search(pattern,text,re.I)),'unclassified')


def initialize(path):
    store.initialize(path)
    with store.connect(path) as db:
        db.executescript('''
          CREATE TABLE IF NOT EXISTS catalyst_index(
            id TEXT PRIMARY KEY,url TEXT NOT NULL,company TEXT,public_at TEXT,category TEXT,state TEXT,payload TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS catalyst_records(
            id TEXT PRIMARY KEY,event_id TEXT,company TEXT,category TEXT,public_at TEXT,mode TEXT,payload TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS catalyst_outcomes(
            record_id TEXT NOT NULL,horizon TEXT NOT NULL,observed_after TEXT,payload TEXT NOT NULL,
            PRIMARY KEY(record_id,horizon));
          CREATE TABLE IF NOT EXISTS catalyst_batches(id TEXT PRIMARY KEY,created_at TEXT,payload TEXT NOT NULL);
        ''')


def record(event,analysis,company,*,mode,assessment_id,feature_frozen_at,financial_context=None,failure=None):
    financial_context=financial_context or {}
    cutoff=event.get('published_at') or event.get('public_at')
    revenue=financial_context.get('revenue_evidence') or {}
    # The period end is never treated as the publication time.
    revenue_ok=bool(revenue.get('source_id') and revenue.get('public_at') and cutoff and utc(revenue['public_at'])<=utc(cutoff))
    review=(analysis or {}).get('financial_review') or {}
    reviewed=bool(analysis and analysis.get('financial_review_status')=='completed' and not review.get('unsupported_or_overstated_claims'))
    hyp=next((h for h in (analysis or {}).get('reasoning',{}).get('hypotheses',[]) if h['company_id']==company),{})
    text=' '.join([event.get('title',''),event.get('description',''),(analysis or {}).get('development',{}).get('economic_development','')])
    features={'event_category':category(text),'annual_revenue_cr':financial_context.get('annual_revenue_cr') if revenue_ok else None,
        'fundamental_direction':hyp.get('direction') if reviewed else None,
        'financial_materiality':hyp.get('materiality') if reviewed else None,
        'order_revenue_ratio_pct':None,'execution_months':None,'net_debt_cr':None,'operating_cash_flow_cr':None,
        'affected_segment_profit_cr':None,'company_margin_pct':None,'verified_contract_margin_pct':None}
    r={'schema':VERSION,'event_id':event.get('id'),'company_id':company,'public_at':cutoff,
       'feature_frozen_at':feature_frozen_at,'assessment_id':assessment_id,'origin':mode,
       'source_url':event.get('url') or (analysis or {}).get('event_source',{}).get('source_url'),
       'source_sha256':event.get('source_sha256') or (analysis or {}).get('event_source',{}).get('source_sha256'),
       'evidence_tier':'C','independently_verified':False,'verified_training_eligible':False,
       'features':features,'missing_numeric_features':[k for k,v in features.items() if v is None],
       'financial_feature_evidence':revenue if revenue_ok else None,
       'economic_mechanism':hyp.get('mechanism') if reviewed else None,
       'draft_hypothesis_retained_for_audit':hyp or None,'draft_is_model_feature':False,
       'review_status':(analysis or {}).get('financial_review_status'),'review_findings':review,
       'failure':failure,'market_reaction_probability':None,
       'limitations':['Unadjusted experimental price labels require corporate-action review.','Historical LLM replay is not prospective or uncontaminated out-of-sample validation.'] if 'historical' in mode else ['No automatic promotion to independently verified training.']}
    r['id']=store.fingerprint([VERSION,r['event_id'],company,assessment_id,mode])
    return r


def ingest(path,row,outcomes=()):
    initialize(path)
    if row.get('verified_training_eligible') or row.get('independently_verified'):
        raise ValueError('This experimental bridge cannot promote verified training eligibility')
    with store.connect(path) as db:
        db.execute('INSERT OR IGNORE INTO catalyst_records VALUES(?,?,?,?,?,?,?)',
            (row['id'],row['event_id'],row['company_id'],row['features']['event_category'],row['public_at'],row['origin'],store.encode(row)))
        for outcome in outcomes:
            if not outcome.get('price_source_sha256') or outcome.get('excess_return_pp') is None or outcome.get('stock_return_pct') is None:
                raise ValueError('Outcome requires retained price provenance and actual returns')
            if outcome.get('verified_training_eligible'):raise ValueError('No verified promotion through this bridge')
            item={**outcome,'evidence_tier':'C','verified_training_eligible':False,'direction_label':int(outcome['excess_return_pp']>0),
                'label_meaning':'Positive benchmark-adjusted observed price return, not correct fundamental reasoning',
                'eligible_for_exploratory_feature_experiments':bool(row['source_url'] and row['public_at'] and not row['failure'])}
            old=db.execute('SELECT payload FROM catalyst_outcomes WHERE record_id=? AND horizon=?',(row['id'],item['horizon'])).fetchone()
            if old and old[0]!=store.encode(item):raise ValueError('Conflicting outcome; preserve original and resolve explicitly')
            db.execute('INSERT OR IGNORE INTO catalyst_outcomes VALUES(?,?,?,?)',(row['id'],item['horizon'],item.get('outcome_available_after'),store.encode(item)))


def add_financial_snapshot(row,source_path):
    """Retain dated financial metrics with period/scope; never mix annual and quarterly."""
    from . import business_intelligence as bi
    selected={}
    with store.connect(source_path,readonly=True) as db:
        facts=[json.loads(r[0]) for r in db.execute('SELECT payload FROM research_facts WHERE company=?',(row['company_id'],))]
    for fact in facts:
        if not fact.get('public_at') or utc(fact['public_at'])>utc(row['public_at']):continue
        if fact.get('basis')!='consolidated' or not isinstance(fact.get('value'),(int,float)):continue
        if not fact.get('period_end') or fact['period_end']>fact['public_at'][:10]:continue
        try:
            for sid in fact.get('component_source_ids') or [fact['source_id']]:bi.read_source(source_path,sid)
        except (ValueError,OSError,KeyError):continue
        period=(fact.get('period_start'),fact['period_end'])
        key=(fact['metric'],fact.get('period_days'),fact.get('basis'))
        previous=selected.get(key)
        if not previous or (period[1],fact['public_at'])>(previous['period_end'],previous['public_at']):selected[key]=fact
    row['financial_snapshot']=[{k:f.get(k) for k in ('id','metric','value','unit','basis','period_start','period_end','period_days','public_at','source_id','source_url','source_sha256','evidence','evidence_tier')} for f in selected.values()]
    row['financial_snapshot_limitation']='Source-checked provisional extraction; latest acquired is not necessarily latest available. Annual and quarterly values remain separate.'
    return row


def sync_observed_prospective(source_path,destination):
    """Read real observed tasks across ALL catalysts; never require an order ratio."""
    initialize(destination);count=0;gaps=0
    with store.connect(source_path,readonly=True) as db:
        exists=db.execute("SELECT 1 FROM sqlite_master WHERE name='research_prospective_outcomes'").fetchone()
        if not exists:return {'observed_tasks_ingested':0,'verified_labels_promoted':0}
        tasks=db.execute("SELECT o.payload AS outcome,a.payload AS assessment FROM research_prospective_outcomes o JOIN research_prospective_assessments a ON a.id=o.assessment_id WHERE o.state LIKE 'observed%'").fetchall()
    for task in tasks:
        t=json.loads(task['outcome']);a=json.loads(task['assessment'])
        if 'replay-test' in str(a.get('id','')) or 'REPLAYED_HISTORICAL_TEST' in task['assessment']:continue
        obs=t.get('observation') or {};excess=obs.get('excess_return_pct',obs.get('excess_return_pp'))
        from . import business_intelligence as bi
        hashes={}
        for sid in obs.get('source_ids',[]):
            try:hashes[sid]=bi.read_source(source_path,sid)['sha256']
            except (ValueError,OSError):hashes={};break
        # Unknown provenance never becomes an apparently measured label.
        if excess is None or obs.get('stock_return_pct') is None or not hashes:gaps+=1;continue
        if not obs.get('entry_time') or utc(obs['entry_time'])<=utc(a['analysis_completed_at']):gaps+=1;continue
        e=a.get('original_news') or {};e.setdefault('published_at',a.get('news_publication_at'))
        row=record(e,a.get('analysis'),t['company_id'],mode='live_prospective_observed',assessment_id=a['id'],feature_frozen_at=a['analysis_completed_at'],
            financial_context=(e.get('importance') or {}).get('financial_context'),failure=a.get('failure'))
        row=add_financial_snapshot(row,source_path)
        ingest(destination,row,[{'horizon':t['horizon'],'stock_return_pct':obs['stock_return_pct'],'benchmark_return_pct':obs.get('benchmark_return_pct'),
            'excess_return_pp':excess,'price_source_sha256':hashes,'outcome_available_after':obs.get('exit_day'),'verified_training_eligible':False}]);count+=1
    return {'observed_tasks_ingested':count,'verified_labels_promoted':0,'order_ratio_required':False,'provenance_or_timing_gaps':gaps}


def statistics(path):
    with store.connect(path,readonly=True) as db:
        return {'indexed_announcement_candidates':db.execute('SELECT COUNT(*) FROM catalyst_index').fetchone()[0],
            'index_category_counts':dict(db.execute('SELECT category,COUNT(*) FROM catalyst_index GROUP BY category')),
            'document_states':dict(db.execute('SELECT state,COUNT(*) FROM catalyst_index GROUP BY state')),
            'experimental_records':db.execute('SELECT COUNT(*) FROM catalyst_records').fetchone()[0],
            'observed_experimental_horizon_labels':db.execute('SELECT COUNT(*) FROM catalyst_outcomes').fetchone()[0],
            'independently_verified_training_labels_added':0,'trained_models_added':0}
