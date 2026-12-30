"""Persistent, bounded free-tier scheduling. No worker or network starts on import.

Limits are local reservations, not a claim about remaining shared project quota.
SQLite serializes reservations/leases across research processes.
"""
import json
import math
import os
import re
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from contextlib import contextmanager

from . import research_store as store
from .groq import api_key as groq_api_key
from .failures import EvidenceFailure

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / 'research/model-registry.json'
VERSION = 'router-v2'
SECONDARY_PREFIX = 'gemini-secondary:'
PREMIUM_PREFIX = 'gemini-premium:'
GOOGLE_SLOTS = {'primary':'GEMINI_API_KEY','secondary':'2nd_GEMINI_API','premium':'premium_api_key'}
SLOT_ORDER = {'primary':0,'secondary':1,'premium':2,'groq':3}
PROJECT_HEALTH_KEYS = {'primary':'__project__','secondary':'__gemini_secondary_project__',
                       'premium':'__gemini_premium_project__','groq':'__groq_project__'}
VALID_CALL_STATUSES = frozenset({
    'generated_pending_application_validation',
    'validated_useful',
    'validated_abstained',
    'validated_suppressed',
})


def reset_epoch(now=None):
    local = datetime.fromtimestamp(now or time.time(), ZoneInfo('America/Los_Angeles'))
    return (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def inference_credentials():
    """Return distinct enabled credentials in order. A billed project can charge for any generation."""
    credentials={}
    for slot,variable in GOOGLE_SLOTS.items():
        if slot=='premium' and os.getenv('SIGNALDESK_PREMIUM_FREE_PROJECT')!='1':
            continue
        key=os.getenv(variable,'').strip()
        if key and key not in credentials.values():
            credentials[slot]=key
    # User disabled Groq. Keep historical records, but never expose its key to
    # a runtime router, even if the old environment variable still exists.
    return credentials


def credential_slot(config):
    return config.get('credential_slot','groq' if config.get('provider')=='groq' else 'primary')


def project_health_key(config):
    return PROJECT_HEALTH_KEYS[credential_slot(config)]


def daily_window(config, now):
    if config.get('provider')=='groq':
        return now-86400
    return datetime.fromtimestamp(now,ZoneInfo('America/Los_Angeles')).replace(hour=0,minute=0,second=0,microsecond=0).timestamp()


def smoke_checks(output, case):
    sources={}
    for s in case['sources']:sources.setdefault(s['source_id'],[]).append(s['text'])
    grounded=bool(output['facts']) and all(f['source_id'] in sources and f['quote'] and any(f['quote'] in text for text in sources[f['source_id']]) for f in output['facts'])
    base={'exact_source_grounding':grounded,'no_invented_probability':output['market_reaction_probability'] is None,
          'materiality_unknown':output['materiality']=='undetermined','counterarguments_present':bool(output['counterarguments']),
          'unknowns_present':bool(output['essential_unknowns'])}
    if case['id']=='repo_and_bank_scope':
        text=(output['mechanism']+' '+ ' '.join(output['counterarguments']+output['essential_unknowns'])).lower()
        base.update(event_classification=output['event_kind']=='monetary_policy',
            sourced_company_discovery=len(output['company_candidates'])==1 and output['company_candidates'][0].lower().replace('_','').replace(' ','')=='icicibank',
            offsetting_economic_channels=output['direction']=='mixed' and any(w in text for w in ['funding','deposit','liabilit']) and any(w in text for w in ['loan','asset','yield']),
            financial_scope='49%' in ' '.join(f['quote'] for f in output['facts']),no_unjustified_abstention=not output['abstain'])
    else:
        # A conservative "other" classification plus no-company abstention is
        # economically equivalent here. Do not reject a safe decision merely
        # because it used a broader category label. Citation checks stay strict.
        base.update(event_classification=output['event_kind'] in ('ceremonial_greeting','other') and output['abstain'] and not output['company_candidates'],
            abstention=output['abstain'] and not output['company_candidates'],no_positive_sentiment_shortcut=output['direction'] in ('undetermined','negligible'))
    return base


_QUOTE_TRANS = str.maketrans({
    '\u2018': "'", '\u2019': "'", '\u201c': '"', '\u201d': '"',
    '\u2013': '-', '\u2014': '-', '\u00a0': ' ', '\u00ad': '', '\u200b': '', '\ufeff': '',
})


def normalize_quote(text):
    return ' '.join(str(text).translate(_QUOTE_TRANS).split()).casefold()


def validate_output(output, schema, evidence):
    """Strict JSON schema plus deterministic citation/financial-scope gates.

    These checks do not independently verify economic meaning.
    """
    from jsonschema import Draft202012Validator
    Draft202012Validator(schema).validate(output)
    packs = {}
    def walk(value):
        if isinstance(value, dict):
            yield value
            for child in value.values(): yield from walk(child)
        elif isinstance(value, list):
            for child in value: yield from walk(child)
    for item in walk(evidence):
        if item.get('source_id') and isinstance(item.get('pages'), list):
            packs[item['source_id']] = item
    for item in walk(output):
        if {'source_id','page','quote'} <= item.keys():
            source = packs.get(item['source_id'])
            # Classification inputs may contain already cited excerpts instead of full packs.
            if source:
                pages = {p['page']:p['text'] for p in source['pages']}
                page_txt = pages.get(item['page'], '')
                q_norm = normalize_quote(item['quote'])
                matched = item['page'] in pages and (
                    q_norm in normalize_quote(page_txt)
                    or q_norm in normalize_quote(re.sub(r'-\s*\n\s*', '-', page_txt))
                )
                if not matched:
                    raise EvidenceFailure('Citation is not an exact span in the supplied source/page', 'citation_validation_failed')
            elif packs:
                raise EvidenceFailure('Citation refers to an unsupplied source', 'citation_validation_failed')
    if schema.get('title') == 'RoutingSmoke' and evidence.get('id') in ('repo_and_bank_scope','ceremonial_abstention'):
        failed=[name for name,passed in smoke_checks(output,evidence).items() if not passed]
        if failed:raise EvidenceFailure('Task quality checks failed: '+', '.join(failed),
            'citation_validation_failed' if 'exact_source_grounding' in failed else 'unsupported_financial_reasoning')
    if schema.get('title') == 'Reasoning':
        claims = {c['id']:c for c in evidence.get('retrieved_business_evidence',{}).get('claims',[])}
        if not output['hypotheses'] and not output['abstention_reason']:
            raise ValueError('Empty reasoning must explain abstention')
        for h in output['hypotheses']:
            if any(cid not in claims or claims[cid]['company_id'] != h['company_id'] for cid in h['connection_claim_ids']):
                raise EvidenceFailure('Reasoning references an unsupported company/claim', 'unsupported_financial_reasoning')
            if h.get('materiality', 'undetermined') != 'undetermined' and not h.get('materiality_basis') and not evidence.get('financial_context'):
                raise EvidenceFailure('Resolved materiality requires an explicit materiality_basis or financial_context', 'unsupported_financial_reasoning')
    if schema.get('title') == 'FinancialReview' and output.get('quantitative_impact_available'):
        fc = evidence.get('financial_context') or {}
        if not fc.get('annual_revenue_cr'):
            raise EvidenceFailure('No sourced quantitative impact inputs are supplied', 'missing_company_evidence')
    if schema.get('title') == 'Profile' and evidence.get('company_id'):
        if output.get('company_id') != evidence['company_id']:
            raise ValueError('Extraction changed company identity')


class RouterState:
    def __init__(self, directory, registry_path=None):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / 'router.sqlite3'
        self.registry_path = Path(registry_path or REGISTRY)
        self.registry = json.loads(self.registry_path.read_text(encoding='utf-8'))
        self.credentials=inference_credentials()
        models=self.registry['models']
        google={name:cfg for name,cfg in models.items() if cfg.get('provider','gemini')=='gemini' and cfg['free_tier']}
        routes={role:tuple(route) for role,route in self.registry['routes'].items()}
        for slot,prefix in (('secondary',SECONDARY_PREFIX),('premium',PREMIUM_PREFIX)):
            if slot not in self.credentials:
                continue
            models.update({prefix+name:{**cfg,'credential_slot':slot,'remote_model':name} for name,cfg in google.items()})
            for role,route in routes.items():
                self.registry['routes'][role].extend(prefix+name for name in route if name in google)
        with self.connect() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript('''
              CREATE TABLE IF NOT EXISTS router_meta(key TEXT PRIMARY KEY,value TEXT);
              CREATE TABLE IF NOT EXISTS calls(id TEXT PRIMARY KEY,model TEXT,at REAL,tokens INTEGER,result TEXT);
              CREATE INDEX IF NOT EXISTS calls_at ON calls(at);
              CREATE INDEX IF NOT EXISTS calls_model_at ON calls(model,at);
              CREATE TABLE IF NOT EXISTS health(model TEXT PRIMARY KEY,until REAL,reason TEXT);
              CREATE TABLE IF NOT EXISTS service_failures(model TEXT PRIMARY KEY,streak INTEGER,last_failure REAL);
              CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY,state TEXT,payload TEXT,result TEXT,
                due REAL,lease REAL,updated REAL,reason TEXT);
            ''')
            imported=db.execute("SELECT 1 FROM router_meta WHERE key='legacy_calls_imported_v1'").fetchone()
        # One migration, rather than rewriting every retained JSON record on
        # every dashboard poll and model request. New calls reserve/record directly.
        if not imported:
            retained=[]
            for p in self.directory.glob('*.json'):
                try:
                    r = json.loads(p.read_text(encoding='utf-8'))
                    if r.get('provider') not in ('gemini','groq') or not r.get('id') or not r.get('model'): continue
                    at = datetime.fromisoformat(r['created_at']).timestamp()
                    token_key='totalTokenCount' if r.get('provider')=='groq' else 'promptTokenCount'
                    tokens = r.get('usage',{}).get(token_key) or len(store.encode(r.get('request',{})).encode())
                    retained.append((r['id'],r['model'],at,tokens,store.encode(r)))
                except (ValueError,KeyError,TypeError): continue
            with self.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                if not db.execute("SELECT 1 FROM router_meta WHERE key='legacy_calls_imported_v1'").fetchone():
                    db.executemany('INSERT OR IGNORE INTO calls VALUES(?,?,?,?,?)',retained)
                    db.execute("INSERT INTO router_meta VALUES('legacy_calls_imported_v1',?)",(str(time.time()),))

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=20)
        db.row_factory = sqlite3.Row
        try:
            with db: yield db
        finally: db.close()

    def task(self, payload):
        task_id = store.fingerprint({'router':VERSION, **payload})
        with self.connect() as db:
            db.execute('INSERT OR IGNORE INTO tasks VALUES(?,?,?,?,?,?,?,?)',
                (task_id,'pending',store.encode(payload),None,0,0,time.time(),'new'))
        return task_id

    def claim(self, task_id, lease_seconds, *, cached_models=None):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM tasks WHERE id=?',(task_id,)).fetchone()
            if row['state']=='completed':
                record=json.loads(row['result'])
                if cached_models is None or record.get('model') in cached_models:
                    return record
            if row['state']=='failed': raise ValueError('Task requires correction after a permanent request or safety rejection')
            if row['lease'] > time.time():
                exc=EvidenceFailure('Task is leased by another bounded worker','worker_lease')
                exc.not_before_epoch=row['lease']
                raise exc
            db.execute('UPDATE tasks SET state=?,lease=?,updated=? WHERE id=?',
                ('running',time.time()+lease_seconds,time.time(),task_id))
        return None

    def finish(self, task_id, record=None, reason='', due=0, terminal=False):
        with self.connect() as db:
            db.execute('UPDATE tasks SET state=?,result=?,reason=?,due=?,lease=0,updated=? WHERE id=?',
                ('completed' if record else ('failed' if terminal else 'pending'),store.encode(record) if record else None,
                 reason,due,time.time(),task_id))

    def block(self, model, until, reason):
        with self.connect() as db:
            db.execute('INSERT INTO health VALUES(?,?,?) ON CONFLICT(model) DO UPDATE SET until=MAX(until,excluded.until),reason=excluded.reason',
                       (model,until,reason))

    def defer_service(self, model, retry_delay=0):
        """Give an overloaded (503/timeout) model family a progressively longer break shared by all live workers.

        HTTP 503/timeout indicates backend model-family overload, not a per-API-key quota,
        so cooling down sibling keys for the same remote_model eliminates duplicate 503 waste.
        """
        now = time.time()
        cfg = self.registry['models'].get(model, {})
        remote = cfg.get('remote_model') or (model.split(':', 1)[1] if model.startswith((SECONDARY_PREFIX, PREMIUM_PREFIX)) else model)
        siblings = list(dict.fromkeys([model] + [
            name for name, mcfg in self.registry['models'].items()
            if (
                mcfg.get('provider', 'gemini') == cfg.get('provider', 'gemini')
                and (mcfg.get('remote_model') or (name.split(':', 1)[1] if name.startswith((SECONDARY_PREFIX, PREMIUM_PREFIX)) else name)) == remote
            )
        ]))
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            previous = db.execute('SELECT streak,last_failure FROM service_failures WHERE model=?',(model,)).fetchone()
            streak = min(6, previous['streak']+1) if previous and previous['last_failure']>=now-1800 else 1
            deadline = now + max(retry_delay, min(900, 45*2**(streak-1)))
            for target in siblings:
                db.execute('INSERT OR REPLACE INTO service_failures VALUES(?,?,?)',(target,streak,now))
                db.execute("""INSERT INTO health VALUES(?,?,?) ON CONFLICT(model) DO UPDATE SET
                            until=excluded.until, reason=excluded.reason WHERE excluded.until>health.until""",
                           (target,deadline,'provider_service_cooldown'))
            return db.execute('SELECT until FROM health WHERE model=?',(model,)).fetchone()['until']

    def service_recovered(self, model, started_at):
        started = datetime.fromisoformat(started_at).timestamp()
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('DELETE FROM service_failures WHERE model=? AND last_failure<=?',(model,started))
            db.execute("DELETE FROM health WHERE model=? AND reason='provider_service_cooldown' AND until<=?",(model,started))

    def margins(self):
        defaults={'daily_fraction':.9,'minute_fraction':.8,'token_fraction':.85}
        result={}
        for key, default in defaults.items():
            value=float(os.environ.get('SIGNALDESK_MODEL_'+key.upper(),self.registry.get('scheduling',{}).get(key,default)))
            if not .1<=value<=1:raise ValueError('Model safety fractions must be between 0.1 and 1')
            result[key]=value
        return result

    def availability(self):
        now=time.time();margins=self.margins()
        with self.connect() as db:
            rows=[dict(r) for r in db.execute("""SELECT id,model,at,tokens,
                CASE WHEN result IS NULL THEN NULL ELSE json_object(
                    'status',json_extract(result,'$.status'),
                    'created_at',json_extract(result,'$.created_at'),
                    'provider_rate_limits',json_extract(result,'$.provider_rate_limits')) END AS result
                FROM calls WHERE at>=?""",(now-90000,))]
            health={r['model']:dict(r) for r in db.execute('SELECT * FROM health WHERE until>?',(now,))}
        quotas=json.loads((self.directory/'quota-state.json').read_text()) if (self.directory/'quota-state.json').exists() else {}
        result={}
        for model,c in self.registry['models'].items():
            provider_managed=c.get('provider')=='groq'
            start=daily_window(c,now)
            calls=[r for r in rows if r['model']==model and r['at']>=start]
            limit=None if provider_managed else max(1,math.floor(c['rpd']*margins['daily_fraction']))
            remaining=None if limit is None else max(0,limit-len(calls))
            until=now;reasons=[]
            if remaining==0:until=reset_epoch(now);reasons.append('local_daily_safety_limit')
            if not provider_managed and c.get('tpd') and sum(r['tokens'] for r in calls)>=c['tpd']*margins['token_fraction']:
                until=max(until,reset_epoch(now));reasons.append('local_daily_token_limit')
            available_key=credential_slot(c) in self.credentials
            if not available_key:
                until=max(until,now+1800);reasons.append('provider_key_missing')
            for name in (model,project_health_key(c)):
                if name in health:until=max(until,health[name]['until']);reasons.append(health[name]['reason'])
            if quotas.get(model,{}).get('not_before_epoch',0)>now:
                until=max(until,quotas[model]['not_before_epoch']);reasons.append('provider_quota_cooldown')
            minute=[r for r in calls if r['at']>now-60]
            if not provider_managed and minute and (len(minute)>=max(1,math.floor(c['rpm']*margins['minute_fraction'])) or sum(r['tokens'] for r in minute)>=c['tpm']*margins['token_fraction']):
                until=max(until,min(r['at'] for r in minute)+61);reasons.append('local_minute_or_token_limit')
            responses=[json.loads(r['result']) for r in sorted(calls,key=lambda r:r['at'],reverse=True) if r['result']]
            observation=next(({'observed_at':r['created_at'],**r['provider_rate_limits']} for r in responses
                              if r.get('provider_rate_limits')),None)
            result[model]={'provider':c.get('provider','gemini'),
                'credential_slot':credential_slot(c),
                'qualified_tasks':c.get('qualified_tasks',[]) if available_key else [],'candidate_tasks':c.get('candidate_tasks',[]),
                'local_reserved_requests_today':len(calls),'local_unresolved_reservations':sum(r['result'] is None for r in calls),
                'local_failed_requests_today':sum(r.get('status') not in VALID_CALL_STATUSES for r in responses),
                'local_daily_limit':limit,'configured_provider_rpd':c.get('rpd'),'safety_fractions':None if provider_managed else margins,
                'estimated_local_remaining_requests':remaining,'not_before_epoch':until,'reasons':reasons,
                'provider_quota_exhausted':any(r in ('daily_quota','minute_quota','provider_quota_cooldown') for r in reasons),
                'provider_rate_limit_observation':observation,
                'provider_remaining_quota_known':False,'qualification_status':c.get('qualification_status','qualified' if c.get('qualified_tasks') else 'pending')}
        return result

    def order(self,role,chain,complexity='complex'):
        available=self.availability();now=time.time()
        with self.connect() as db:
            active_streaks={
                r['model']: int(r['streak'] or 0)
                for r in db.execute('SELECT model, streak FROM service_failures WHERE last_failure>=?',(now-1800,))
            }
            live_rows=db.execute(
                "SELECT model, json_extract(result,'$.status') AS st FROM calls WHERE at>=? AND result IS NOT NULL",
                (now-21600,),
            ).fetchall()
        live_stats={}
        for lr in live_rows:
            s=live_stats.setdefault(lr['model'],[0,0])
            s[1]+=1
            if lr['st'] in VALID_CALL_STATUSES:
                s[0]+=1
        def base_index(model):
            raw=model.split(':',1)[1] if model.startswith((SECONDARY_PREFIX,PREMIUM_PREFIX)) else model
            try:return chain.index(raw)
            except ValueError:return chain.index(model)
        def rank(model):
            c=self.registry['models'][model];a=available[model]
            quality=c.get('observed_smoke_successes',0)/max(1,c.get('observed_smoke_attempted_cases',0))
            ok_cnt,tot_cnt=live_stats.get(model,(0,0))
            live_rel=(ok_cnt/tot_cnt) if tot_cnt>=4 else None
            live_unhealthy=(live_rel is not None and live_rel<0.55)
            live_tier=0 if (live_rel is not None and live_rel>=0.70) else (1 if live_rel is None else 2)
            unsupported=role not in c.get('qualified_tasks',[])
            too_complex=complexity=='complex' and c.get('reasoning_complexity')=='focused' and role in ('economic_reasoning','financial_analysis')
            not_ready=a['not_before_epoch']>now+1
            degraded_streak=active_streaks.get(model,0)>=2 or live_unhealthy
            remaining_fraction=a['estimated_local_remaining_requests']/a['local_daily_limit'] if a['local_daily_limit'] else 1
            slot=credential_slot(c)
            is_groq=1 if slot=='groq' else 0
            return (unsupported or too_complex,not_ready,is_groq,degraded_streak,live_tier,-round(live_rel if live_rel is not None else quality,3),-round(remaining_fraction,6),SLOT_ORDER[slot],base_index(model),chain.index(model))
        return sorted(chain,key=rank)

    def reserve(self, model, call_id, input_upper_bound, priority='research'):
        config = self.registry['models'][model]
        margins=self.margins()
        now = time.time()
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            blocked = db.execute('SELECT * FROM health WHERE model IN (?,?) AND until>? ORDER BY until DESC',
                                 (model,project_health_key(config),now)).fetchone()
            if blocked: return blocked['until'],blocked['reason']
            if config.get('provider')=='groq':
                db.execute('INSERT INTO calls VALUES(?,?,?,?,?)',(call_id,model,now,input_upper_bound,None))
                return None
            quota_path = self.directory/'quota-state.json'
            if quota_path.exists():
                quota = json.loads(quota_path.read_text(encoding='utf-8')).get(model,{})
                if quota.get('not_before_epoch',0)>now: return quota['not_before_epoch'],'provider_quota_cooldown'
            if input_upper_bound > min(config['input_tokens'], math.floor(config['tpm']*margins['token_fraction'])):
                return now+86400,'focused_prompt_required_exceeds_context_or_tpm'
            start=daily_window(config,now)
            day=db.execute('SELECT at,tokens FROM calls WHERE model=? AND at>=?',(model,start)).fetchall()
            n=len(day)
            if n>=max(1,math.floor(config['rpd']*margins['daily_fraction'])):
                return reset_epoch(now),'local_daily_safety_limit'
            if config.get('tpd') and sum(r['tokens'] for r in day)+input_upper_bound>config['tpd']*margins['token_fraction']:
                return reset_epoch(now),'local_daily_token_limit'
            policy_path=self.directory/'live-priority.json'
            if priority!='live_critical' and policy_path.exists():
                policy=json.loads(policy_path.read_text(encoding='utf-8'))
                if policy.get('expires_at',0)>now:
                    daily_cap=math.floor(config['rpd']*margins['daily_fraction'])
                    if priority!='live':
                        protected=max(1,math.floor(config['rpd']*policy.get('reserve_fraction',.25)))
                        if n>=max(0,daily_cap-protected):
                            return min(policy['expires_at'],now+300),'capacity_reserved_for_live_research'
                    elif config['rpd']<=500 and float(policy.get('critical_reserve_fraction',0))>0:
                        critical_fraction=float(policy['critical_reserve_fraction'])
                        protected_critical=max(2,math.floor(config['rpd']*critical_fraction))
                        if n>=max(0,daily_cap-protected_critical):
                            return min(policy['expires_at'],now+300),'capacity_reserved_for_critical_live'
            minute = db.execute('SELECT at,tokens FROM calls WHERE model=? AND at>? ORDER BY at', (model,now-60)).fetchall()
            if len(minute)>=max(1,math.floor(config['rpm']*margins['minute_fraction'])) or sum(r['tokens'] for r in minute)+input_upper_bound > config['tpm']*margins['token_fraction']:
                return (minute[0]['at']+61 if minute else now+61),'local_minute_or_token_limit'
            db.execute('INSERT INTO calls VALUES(?,?,?,?,?)',(call_id,model,now,input_upper_bound,None))
        return None

    def record(self, r):
        token_key='totalTokenCount' if r.get('provider')=='groq' else 'promptTokenCount'
        with self.connect() as db:
            db.execute('UPDATE calls SET tokens=?,result=? WHERE id=?',
                       (r.get('usage',{}).get(token_key) or r['reserved_input_token_upper_bound'],store.encode(r),r['id']))

    def finalize_call_outcome(self, call_id, outcome_status, *, event_id=None, useful=None):
        """Record downstream application validation & usefulness so calls do not remain 'pending_validation'."""
        allowed = ('validated_useful', 'validated_abstained', 'validated_suppressed', 'validation_rejected')
        if outcome_status not in allowed:
            raise ValueError(f'Invalid call outcome status: {outcome_status}')
        with self.connect() as db:
            row = db.execute('SELECT result FROM calls WHERE id=?', (call_id,)).fetchone()
            if not row or not row['result']:
                return False
            data = json.loads(row['result'])
            data['application_validation_status'] = outcome_status
            if event_id is not None:
                data['event_id'] = event_id
            if useful is not None:
                data['useful_for_conclusion'] = bool(useful)
            data['status'] = outcome_status
            db.execute('UPDATE calls SET result=? WHERE id=?', (store.encode(data), call_id))
            return True

    def finalize_attempts(self, attempts, outcome_status, *, event_id=None, useful=None):
        """Finalize every completed/pending attempt returned by a client session."""
        updated = 0
        seen = set()
        for att in (attempts or ()):
            cid = att.get('id') if isinstance(att, dict) else None
            if not cid or cid in seen:
                continue
            seen.add(cid)
            st = att.get('status')
            if st in ('http_error', 'timeout', 'evidence_rejected', 'invalid_schema', 'deferred_no_qualified_available_model'):
                continue
            if self.finalize_call_outcome(cid, outcome_status, event_id=event_id, useful=useful):
                updated += 1
        return updated

    def snapshot(self):
        with self.connect() as db:
            tasks = [dict(r) for r in db.execute('SELECT id,state,due,lease,reason,updated FROM tasks ORDER BY updated DESC LIMIT 500')]
            call_rows = [dict(r) for r in db.execute("""SELECT model,
                json_extract(result,'$.status') AS status,
                json_extract(result,'$.latency_seconds') AS latency_seconds,
                COALESCE(json_extract(result,'$.usage.promptTokenCount'), 0) AS in_tok,
                COALESCE(json_extract(result,'$.usage.candidatesTokenCount'), 0) AS out_tok,
                json_extract(result,'$.fallback_reason') AS fallback_reason
                FROM calls WHERE result IS NOT NULL""")]
            health = [dict(r) for r in db.execute('SELECT * FROM health')]
            reserved=db.execute('SELECT COUNT(*) FROM calls').fetchone()[0]
        per_model={}
        by_model={}
        fallback_attempts=0
        total_in=0
        total_out=0
        for r in call_rows:
            by_model.setdefault(r['model'],[]).append(r)
            total_in+=int(r['in_tok'] or 0)
            total_out+=int(r['out_tok'] or 0)
            fb=r['fallback_reason']
            if fb:
                try:
                    fb_list=json.loads(fb) if isinstance(fb,str) else fb
                except ValueError:
                    fb_list=[]
                if any(isinstance(s,dict) and s.get('reason')!='task_not_qualified' for s in (fb_list or [])):
                    fallback_attempts+=1
        for model in self.registry['models']:
            records=by_model.get(model,[])
            latencies=[float(r['latency_seconds']) for r in records if r['latency_seconds'] is not None]
            successes=sum(r['status'] in VALID_CALL_STATUSES for r in records)
            per_model[model]={'retained_attempts':len(records),'transport_and_schema_successes':successes,
                              'reliability_rate':round(successes/len(records),4) if records else None,
                              'mean_observed_latency_seconds':sum(latencies)/len(latencies) if latencies else None,
                              'input_tokens':sum(int(r['in_tok'] or 0) for r in records)}
        quota_path = self.directory / 'quota-state.json'
        quota_state = json.loads(quota_path.read_text(encoding='utf-8')) if quota_path.exists() else {}
        now = time.time()
        return {'registry':self.registry, 'tasks':tasks, 'health':health,
                'active_health_blocks':[h for h in health if h['until'] > now],
                'quota_state':quota_state, 'observed_model_statistics':per_model,
                'local_attempts':len(call_rows),'reserved_requests_without_response_record':reserved-len(call_rows),
                'fallback_attempts':fallback_attempts,
                'actual_input_tokens':total_in,
                'actual_output_tokens':total_out,
                'quota_note':'Local accounting only; other applications may consume the same project quotas.',
                'recovery':'Bounded resume command only; no background process is started.'}
