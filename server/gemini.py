"""Central task-qualified free model routing. Never invoked by server startup.

All attempts share an explicit local budget and persistent scheduler. Only public
evidence belongs in prompts. No built-in tools or billing changes are performed.
"""
import json
import math
import urllib.error
import urllib.request
import uuid
import time
import re
import random
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone
from pathlib import Path

from . import groq, research_store as store
from .config import load_environment
from .model_router import RouterState, SLOT_ORDER, credential_slot, project_health_key, reset_epoch, validate_output, VERSION
from .failures import classify, EvidenceFailure

ROOT = Path(__file__).resolve().parents[1]
ROLES = {
    'classification': 'gemini-3.1-flash-lite',
    'extraction': 'gemini-3.5-flash-lite',
    'financial_analysis': 'gemini-3.6-flash',
    'economic_reasoning': 'gemini-3.6-flash',
}
BASE = 'https://generativelanguage.googleapis.com/v1beta/models/'
LIVE_REQUEST_OPTIONS = {'timeout':35,'minimum_interval':1}


def provider_schema(value):
    """Gemini supports enum; encode Pydantic single-value const without relaxing it."""
    if isinstance(value, list):return [provider_schema(v) for v in value]
    if not isinstance(value,dict):return value
    # Nested array/string bounds can explode serving-grammar state counts.
    # Keep the complete original schema for strict local validation in the router.
    result={k:provider_schema(v) for k,v in value.items() if k not in ('const','minLength','maxLength','minItems','maxItems')}
    if 'const' in value:result['enum']=[value['const']]
    return result


def compact_prompt_schema(value):
    """Trim non-structural schema metadata for Gemma prompts; full schema still validates output."""
    if isinstance(value, list):return [compact_prompt_schema(v) for v in value]
    if not isinstance(value, dict):return value
    return {k:compact_prompt_schema(v) for k,v in value.items() if k not in ('title','description','default')}


def parse_object(text):
    """Accept one complete JSON fence from Gemma; never repair incomplete JSON."""
    wrapped=re.fullmatch(r'\s*```(?:json)?\s*\n(.*)\n```\s*',text,re.DOTALL)
    result=json.loads(wrapped.group(1) if wrapped else text)
    if not isinstance(result,dict):raise ValueError('Expected a JSON object')
    return result


class InferenceError(RuntimeError):
    def __init__(self, record):
        self.record = record
        if record.get('provider') == 'router' and record.get('status') == 'deferred_no_qualified_available_model':
            super().__init__(f"Routing deferred for {record.get('role', 'inference')}: no qualified model is currently available")
        else:
            super().__init__(f"{record['model']} / {record['stage']}: {record.get('failure_kind') or record['status']}")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # Never forward credentials to a redirect target.


class Gemini:
    def __init__(self, *, log_dir=None, max_calls=6, max_input_chars=60000, max_output_tokens=4096,
                 timeout=50, max_retries=1, backoff_seconds=3, minimum_interval=4, models=None,
                 registry_path=None, probe=False, priority='research'):
        if not 1 <= max_calls <= 48:
            raise ValueError('Use an explicit bounded call budget between 1 and 48')
        load_environment(ROOT / '.env')
        self.log_dir = Path(log_dir or ROOT / 'runtime/inference/gemini')
        self.quota_path=self.log_dir/'quota-state.json'
        self.max_calls, self.calls = max_calls, 0
        self.max_input_chars, self.max_output_tokens = max_input_chars, max_output_tokens
        if not 1 <= timeout <= 120 or not 0 <= max_retries <= 2 or not 0 <= backoff_seconds <= 20:
            raise ValueError('Timeout/retry settings exceed bounded research limits')
        self.timeout, self.max_retries, self.backoff_seconds = timeout, max_retries, backoff_seconds
        self.minimum_interval, self.last_call = minimum_interval, 0
        self.models = dict(ROLES)
        self.attempts=[]
        self.router=RouterState(self.log_dir,registry_path)
        self.probe=probe
        self.priority=priority
        if models:
            if any(m not in self.router.registry['models'] for m in models.values()):
                raise ValueError('Only explicitly selected free-tier model IDs are allowed')
            self.models.update(models)
        self.overrides=models or {}
        self.blocked_models = set()
        self.service_not_before={}
        self.opener = urllib.request.build_opener(NoRedirect())

    def credential(self, config):
        return self.router.credentials.get(credential_slot(config),'')

    def generate(self, role, instructions, evidence, schema):
        if not self.router.credentials:raise ValueError('No inference API key is configured and enabled')
        evidence_json=store.encode(evidence)
        evidence=json.loads(evidence_json)
        schema=json.loads(store.encode(schema))
        evidence_sha256=store.fingerprint(evidence_json.encode())
        if schema.get('title') == 'Reasoning' and not evidence.get('retrieved_business_evidence', {}).get('claims'):
            raise EvidenceFailure('No source-backed company relationships supplied; acquire evidence or abstain before reasoning')
        if len(evidence_json)+len(instructions)>self.max_input_chars:
            raise ValueError('Public evidence exceeds configured input character bound')
        if self.calls>=self.max_calls: raise ValueError('Explicit inference call budget exhausted')
        chain=list(self.router.registry['routes'][role])
        configured_primary=self.overrides.get(role,chain[0])
        configured_chain=list(chain)
        complexity='focused' if len(evidence_json)+len(instructions)<12000 else 'complex'
        if not self.probe and role not in self.overrides:
            chain=self.router.order(role,chain,complexity)
        if role in self.overrides:
            chain=[self.overrides[role]]+[m for m in chain if m!=self.overrides[role]]
        if self.probe:chain=chain[:1]
        payload={'role':role,'instructions':instructions,'evidence':evidence,'schema':schema,
                 'max_output_tokens':self.max_output_tokens,'prompt_version':store.fingerprint(instructions),
                 'schema_version':store.fingerprint(schema),'probe':self.probe,
                 'probe_model':chain[0] if self.probe else None}
        if schema.get('title')=='BatchInterpretation':
            payload['input_contract']='complete_document_with_optional_citation_index'
        task_id=self.router.task(payload)
        cache_models={model for model in chain if self.router.registry['models'][model]['free_tier']
                      and (self.probe or role in self.router.registry['models'][model]['qualified_tasks'])}
        cached=self.router.claim(task_id,(self.timeout+45)*self.max_calls+120,cached_models=cache_models)
        if cached:
            try:
                validate_output(cached['output'],schema,evidence)
            except Exception:
                # Retain the original response log, but do not strand the task
                # behind a cached output that fails the current quality checks.
                self.router.finish(task_id,reason='Cached output failed current quality validation; retry via qualified routing')
                self.router.block(cached['model'],time.time()+60,'cached_output_quality_failure')
                self.router.claim(task_id,(self.timeout+45)*self.max_calls+120,cached_models=cache_models)
            else:
                return {**cached,'cache_hit':True,'task_id':task_id}
        last=None; skipped=[]; due=[]; requested=configured_primary; quality_failures=0; blocked_accounts=set()
        attempted_accounts=set(); service_failed_families=set()
        if not self.probe and not self.overrides and chain[0]!=configured_primary:
            availability=self.router.availability()
            for model in configured_chain[:configured_chain.index(chain[0])]:
                state=availability[model]
                reason='task_not_qualified' if role not in state['qualified_tasks'] else ','.join(state['reasons']) or 'dynamic_quality_capacity_selection'
                skipped.append({'model':model,'reason':reason,'not_before_epoch':state['not_before_epoch']})
        try:
            for index,model in enumerate(chain):
                config=self.router.registry['models'][model]
                provider=config.get('provider','gemini')
                account=project_health_key(config)
                if account in blocked_accounts or not self.credential(config):
                    skipped.append({'model':model,'reason':'provider_blocked_or_unconfigured'});continue
                if not self.probe and complexity=='complex' and config.get('reasoning_complexity')=='focused' and role in ('economic_reasoning','financial_analysis'):
                    skipped.append({'model':model,'reason':'focused_reasoning_only_split_large_task'});continue
                if not config['free_tier'] or (not self.probe and role not in config['qualified_tasks']):
                    skipped.append({'model':model,'reason':'task_not_qualified'});continue
                later_accounts={
                    project_health_key(candidate)
                    for candidate in (self.router.registry['models'][other] for other in chain[index+1:])
                    if candidate['free_tier'] and role in candidate['qualified_tasks'] and self.credential(candidate)
                }-{account}-blocked_accounts
                for attempt in range(self.max_retries+1):
                    if self.calls>=self.max_calls or len(service_failed_families)>=3:break
                    if account in attempted_accounts and self.max_calls-self.calls<=len(later_accounts):break
                    request=self._request(model,instructions,evidence,schema)
                    if store.fingerprint(self.request_evidence(request))!=evidence_sha256:
                        raise EvidenceFailure('Provider request changed the original evidence payload','invalid_schema')
                    # Conservative token upper bound (~2.5 bytes/token vs ~3.4 observed) avoids 3.5x byte over-reservation on 16k TPM models.
                    reserved=math.ceil(len(store.encode(request).encode())/2.5)+512
                    call_id=uuid.uuid4().hex
                    unavailable=self.router.reserve(model,call_id,reserved,priority=self.priority)
                    if unavailable:
                        deadline,reason=unavailable
                        skipped.append({'model':model,'reason':reason,'not_before_epoch':deadline})
                        due.append(deadline);break
                    attempted_accounts.add(account)
                    try:
                        record=self._generate(role,instructions,evidence,schema,attempt=attempt,
                            model=model,request=request,call_id=call_id,task_id=task_id,
                            requested=requested,skipped=skipped,reserved=reserved,evidence_sha256=evidence_sha256)
                        if self.priority in ('live','live_critical') and record.get('created_at'):
                            self.router.service_recovered(model,record['created_at'])
                        self.router.finish(task_id,record)
                        return record
                    except InferenceError as exc:
                        last=exc; r=exc.record
                        kind=r['failure_kind']
                        if kind in ('missing_company_evidence', 'unsupported_financial_reasoning'):
                            raise
                        if kind in ('invalid_schema', 'citation_validation_failed', 'invalid_response'):
                            quality_failures += 1
                            if quality_failures >= 2:raise
                        if kind in ('authentication','project_restriction'):
                            blocked_accounts.add(account)
                            if not later_accounts:
                                raise
                            skipped.append({'model':model,'reason':kind})
                            break
                        if provider=='groq' and kind in ('daily_quota','minute_quota'):
                            deadline=r['retry_not_before_epoch']
                            due.append(deadline)
                            skipped.append({'model':model,'reason':kind,'not_before_epoch':deadline})
                            break
                        if kind in ('permanent_request','safety_block'):
                            raise
                        if self.priority in ('live','live_critical') and kind in ('transient_service','timeout'):
                            # Give the next qualified model family a chance now, bounded to 3 families
                            # per generate() call so one request never cascades across every failing model.
                            remote_family=config.get('remote_model') or (model.split(':',1)[1] if ':' in model else model)
                            service_failed_families.add(remote_family)
                            deadline=self.router.defer_service(model,r.get('retry_delay_seconds',0))
                            r['retry_not_before_epoch']=deadline
                            due.append(deadline)
                            skipped.append({'model':model,'reason':kind,'attempt_id':r['id'],'not_before_epoch':deadline})
                            if len(service_failed_families)>=3:
                                raise
                            break
                        retry=kind in ('transient_service','timeout') and attempt<self.max_retries and self.calls<self.max_calls
                        if retry:
                            delay=min(40,self.backoff_seconds*(2**attempt)+random.uniform(0,self.backoff_seconds))
                            delay=max(delay,r.get('retry_delay_seconds',0))
                            if delay<=40:
                                time.sleep(delay);continue
                        deadline=r.get('retry_not_before_epoch') or time.time()+min(300,max(30,self.backoff_seconds*2))
                        if kind not in ('invalid_response','invalid_schema','citation_validation_failed'):
                            self.router.block(model,deadline,kind)
                        due.append(deadline)
                        skipped.append({'model':model,'reason':kind,'attempt_id':r['id'],'not_before_epoch':deadline})
                        break
                if self.calls>=self.max_calls or len(service_failed_families)>=3:break
            if last:
                if due and last.record.get('failure_kind') in ('transient_service','timeout','daily_quota','minute_quota','transport_failure'):
                    last.record['retry_not_before_epoch']=min(due)
                raise last
            raise InferenceError({'id':task_id,'provider':'router','model':requested,'stage':'routing',
                'role':role,'retry_not_before_epoch':min(due) if due else None,
                'created_at':store.stamp(),'status':'deferred_no_qualified_available_model','skipped_models':skipped})
        except Exception as exc:
            terminal=isinstance(exc,InferenceError) and exc.record.get('failure_kind') in ('permanent_request','safety_block','missing_company_evidence','unsupported_financial_reasoning')
            self.router.finish(task_id,reason=str(exc),due=min(due) if due else time.time()+60,terminal=terminal)
            raise

    def _request(self, model, instructions, evidence, schema):
        config=self.router.registry['models'][model]
        if config.get('provider')=='groq':
            return groq.request_body(model,instructions,evidence,schema,min(self.max_output_tokens,config['output_tokens']))
        request={'contents':[{'role':'user','parts':[{'text':store.encode(evidence)}]}],
                 'generationConfig':{'maxOutputTokens':min(self.max_output_tokens,config['output_tokens'])}}
        if config['structured_output']=='native_json_schema':
            request['systemInstruction']={'parts':[{'text':instructions}]}
            request['generationConfig'].update(responseMimeType='application/json',responseJsonSchema=provider_schema(schema))
            if config.get('thinking_level'):
                request['generationConfig']['thinkingConfig']={'thinkingLevel':config['thinking_level']}
        else:
            # Gemma adapter uses a compact schema prompt while keeping full strict local validation.
            request['contents'][0]['parts'][0]['text']=instructions+'\nReturn ONLY a JSON object matching this schema:\n'+store.encode(compact_prompt_schema(schema))+'\nPUBLIC EVIDENCE:\n'+store.encode(evidence)
            request['generationConfig']['thinkingConfig']={'thinkingLevel':config.get('thinking_level','minimal')}
        return request

    @staticmethod
    def request_evidence(request):
        if 'messages' in request:
            user_data=json.loads(request['messages'][1]['content'])
            if request['response_format']['json_schema']['name']=='FilingClassification':
                return user_data['evidence']
            return user_data
        content=request['contents'][0]['parts'][0]['text']
        return json.loads(content.rsplit('\nPUBLIC EVIDENCE:\n',1)[-1])

    def _generate(self, role, instructions, evidence, schema, *, attempt, model, request, call_id,
                  task_id,requested,skipped,reserved,evidence_sha256):
        self.calls += 1
        delay = self.minimum_interval - (time.monotonic()-self.last_call)
        delay=max(delay,self.service_not_before.get(model,0)-time.monotonic())
        if delay > 0:time.sleep(delay)
        self.last_call = time.monotonic()
        started=time.monotonic()
        config=self.router.registry['models'][model];provider=config.get('provider','gemini')
        groq_call=provider=='groq'
        remote_model=config.get('remote_model',model)
        key=self.credential(config)
        record = {'id': call_id, 'created_at': store.stamp(), 'provider': provider,
            'model': model, 'role': role, 'stage': 'chat_completions' if groq_call else 'generateContent',
            'endpoint':groq.ENDPOINT if groq_call else BASE + remote_model + ':generateContent',
            'credential_slot':credential_slot(config),
            'configured_primary_model':requested, 'explicit_model_override':role in self.overrides,
            'requested_model':requested,'fallback_reason':list(skipped) or None,'task_id':task_id,
            'router_version':VERSION,'prompt_version':store.fingerprint(instructions),'schema_version':store.fingerprint(schema),
            'schema_title':schema.get('title'),'quality_probe':self.probe,
            'reserved_input_token_upper_bound':reserved,
            'request_sha256':store.fingerprint(request),'evidence_sha256':evidence_sha256,'request':request,
            'input_evidence':evidence,
            'account_tier': 'free_user_declared_not_independently_verified',
            'status': 'pending', 'automatic_retries': attempt, 'attempt_index':attempt, 'attempt_count':attempt+1,
            'configured_timeout_seconds':max(self.timeout, config.get('min_timeout_seconds', 0)), 'external_delivery': False}
        def redact(text):
            for secret in self.router.credentials.values():
                if secret:text=text.replace(secret,'[REDACTED]')
            return text
        try:
            auth={'Authorization':'Bearer '+key,'User-Agent':'SignalDesk/0.3'} if groq_call else {'x-goog-api-key':key}
            req = urllib.request.Request(record['endpoint'], data=store.encode(request).encode(),
                headers={**auth,'Content-Type':'application/json'}, method='POST')
            with self.opener.open(req, timeout=record['configured_timeout_seconds']) as response:
                raw = response.read(2_000_001)
                record['http_status'] = response.status
                if groq_call:
                    record['provider_rate_limits'] = groq.rate_limit_headers(getattr(response,'headers',{}))
            if len(raw) > 2_000_000:
                raise ValueError('Response exceeds 2MB bound')
            payload = json.loads(raw)
            record['response'] = payload
            if groq_call:
                record['usage']=groq.request_usage(payload)
                record['returned_model_version']=payload.get('model')
                result=parse_object(groq.response_content(payload))
                if request['response_format']['json_schema']['name']=='FilingClassification':
                    result=groq.restore_filing_classification(result,request,evidence['documents'][0])
            else:
                record['usage'] = payload.get('usageMetadata', {})
                record['returned_model_version'] = payload.get('modelVersion')
                candidates = payload.get('candidates', [])
                if len(candidates) != 1 or candidates[0].get('finishReason') != 'STOP':
                    raise ValueError('Blocked, absent or incomplete candidate; never repair into a claimed success')
                parts = candidates[0].get('content', {}).get('parts', [])
                result = parse_object(''.join(p.get('text', '') for p in parts if not p.get('thought')))
            if not isinstance(result, dict):
                raise ValueError('Expected a JSON object')
            validate_output(result,schema,evidence)
            record['validation_result']='schema_and_deterministic_evidence_checks_passed_not_independent_verification'
            record['output'] = result
            record['status'] = 'generated_pending_application_validation'
        except urllib.error.HTTPError as exc:
            # Retain useful diagnostics, redact the credential even if echoed.
            try:
                raw = redact(exc.read(30000).decode('utf-8', errors='replace'))
            except (ValueError, OSError):
                raw = ''
            record.update(status='http_error', http_status=exc.code,
                sanitized_response=raw, retry_after=exc.headers.get('Retry-After'))
            try:
                body=json.loads(raw)
                error=body.get('error') if isinstance(body,dict) else None
            except ValueError:
                error=None
            error=error if isinstance(error,dict) else {}
            details=error.get('details')
            details=[d for d in details if isinstance(d,dict)] if isinstance(details,list) else []
            delays=[]
            for d in details:
                if 'retryDelay' in d:
                    try:delays.append(float(d['retryDelay'].rstrip('s')))
                    except (ValueError,TypeError):pass
            header=record['retry_after']
            if header:
                try:delays.append(float(header))
                except ValueError:
                    try:delays.append(max(0,parsedate_to_datetime(header).timestamp()-time.time()))
                    except (ValueError,TypeError):pass
            record['retry_delay_seconds']=max(delays or [0])
            record['failure_kind']='permanent_request'
            if exc.code in (500,502,503,504):record['failure_kind']='transient_service'
            if exc.code in (401,403):record['failure_kind']='authentication' if exc.code==401 else 'project_restriction'
            if groq_call and error.get('code')=='json_validate_failed':
                record['failure_kind']='invalid_schema'
            elif exc.code in (400,404) and any(x in raw.lower() for x in ('not supported','unsupported','not found for api version')):
                record['failure_kind']='unsupported_capability'
            if exc.code==429 and groq_call:
                limits=groq.rate_limit_headers(exc.headers)
                message=error.get('message','').casefold()
                daily_requests=limits.get('remaining_requests')==0
                daily_tokens='tokens per day (tpd)' in message
                daily=daily_requests or daily_tokens
                reset=limits.get('reset_requests_seconds' if daily_requests else 'reset_tokens_seconds') if not daily_tokens else None
                delay=max(delays) if delays else (reset if reset is not None else 60)
                deadline=time.time()+delay
                self.router.block(model,deadline,'provider_quota_cooldown')
                record.update(failure_kind='daily_quota' if daily else 'minute_quota',
                              retry_not_before_epoch=deadline,provider_rate_limits=limits)
            elif exc.code==429:
                violations=[v for d in details if isinstance(d.get('violations'),list)
                            for v in d['violations'] if isinstance(v,dict)]
                violation_models=[v['quotaDimensions'].get('model') for v in violations
                                  if isinstance(v.get('quotaDimensions'),dict) and v['quotaDimensions'].get('model')]
                scoped=bool(violations) and len(violation_models)==len(violations)
                daily=any('perday' in str(v.get('quotaId','')).lower()
                          or 'per_day' in str(v.get('quotaMetric','')).lower() for v in violations)
                deadline=max(time.time()+max(delays or [60])+2,reset_epoch() if daily else 0)
                scope='model' if scoped else 'project'
                limits=re.findall(r'limit:\s*(\d+)',str(error.get('message','')))
                quota={'observed_at':store.stamp(),'not_before_epoch':deadline,
                    'not_before_utc':datetime.fromtimestamp(deadline,timezone.utc).isoformat(),
                    'observed_limit':int(limits[0]) if limits else None,'record_id':record['id'],
                    'scope':scope,'status':'provider_quota_response_not_a_paid_upgrade'}
                record.update(failure_kind='daily_quota' if daily else 'minute_quota',quota_cooldown=quota,
                    retry_not_before_epoch=deadline)
                if not scoped:
                    self.router.block(project_health_key(config),deadline,'provider_quota_cooldown')
                else:
                    slot=credential_slot(config)
                    prefix='' if slot=='primary' else (f'gemini-{slot}:')
                    for reported in set(violation_models):
                        aliased=prefix+reported
                        if aliased!=model and aliased in self.router.registry['models']:
                            self.router.block(aliased,deadline,'daily_quota' if daily else 'minute_quota')
                with self.router.connect() as db:
                    db.execute('BEGIN IMMEDIATE')
                    quotas=json.loads(self.quota_path.read_text(encoding='utf-8')) if self.quota_path.exists() else {}
                    quotas[model]=quota
                    if scoped:
                        slot=credential_slot(config)
                        prefix='' if slot=='primary' else (f'gemini-{slot}:')
                        for reported in set(violation_models):
                            aliased=prefix+reported
                            if aliased!=model and aliased in self.router.registry['models']:
                                quotas[aliased]=quota
                    temporary=self.quota_path.with_name(self.quota_path.name+'.'+record['id']+'.tmp')
                    temporary.write_text(json.dumps(quotas,indent=2),encoding='utf-8')
                    temporary.replace(self.quota_path)
            if record['failure_kind'] in ('authentication','project_restriction'):
                self.router.block(project_health_key(config),time.time()+86400,record['failure_kind'])
            exc.close()
        except Exception as exc:
            failure=classify(exc)
            record.update(status='evidence_rejected' if failure['kind'] in ('citation_validation_failed','missing_company_evidence','unsupported_financial_reasoning') else failure['kind'], error_type=type(exc).__name__,
                sanitized_message=redact(str(exc))[:1000])
            record['failure_kind']=failure['kind']
            record['validation_result']='rejected'
            if record.get('response',{}).get('promptFeedback',{}).get('blockReason') or any(c.get('finishReason') in ('SAFETY','PROHIBITED_CONTENT','BLOCKLIST') for c in record.get('response',{}).get('candidates',[])):
                record['failure_kind']='safety_block'
        record['latency_seconds']=round(time.monotonic()-started,3)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        # A final redaction protects logs from a provider accidentally echoing headers.
        encoded = redact(json.dumps(record, indent=2, ensure_ascii=False, allow_nan=False))
        (self.log_dir / (record['id'] + '.json')).write_text(encoded, encoding='utf-8')
        record = json.loads(encoded)
        self.attempts.append(record)
        self.router.record(record)
        if record['status'] != 'generated_pending_application_validation':
            raise InferenceError(record)
        return record
