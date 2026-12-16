"""Summarize sustained live fallback exhaustion without making provider calls."""
from datetime import datetime, timezone

from .model_router import inference_credentials
from .notification_time import time_in_ist

LIVE_ROLES={'classification':'Classification','economic_reasoning':'Economic analysis',
            'financial_analysis':'Financial review'}
QUOTA_REASONS={'provider_quota_cooldown','daily_quota','minute_quota',
               'local_daily_safety_limit','local_daily_token_limit','local_minute_or_token_limit'}
REASON_LABELS={'provider_quota_cooldown':'provider 429 cooldown','daily_quota':'provider daily quota',
    'minute_quota':'provider rate limit','local_daily_safety_limit':'local daily cap',
    'local_daily_token_limit':'local daily token cap','local_minute_or_token_limit':'local minute cap',
    'provider_service_cooldown':'provider service cooldown','transient_service':'provider service failure',
    'timeout':'request timeout','transport_failure':'network failure',
    'authentication':'credential rejected','project_restriction':'provider access restriction'}


def model_label(model):
    if model.startswith('gemini-secondary:'):
        return model.split(':',1)[1]+' (Google key 2)'
    if model.startswith('gemini-premium:'):
        return model.split(':',1)[1]+' (Google key 3)'
    if model.startswith('groq:'):
        return 'Groq '+model.split(':',1)[1]
    return model+' (Google key 1)'


def blocked_routes(router, availability):
    configured=inference_credentials()
    blocked={}
    for role in LIVE_ROLES:
        models={name:availability[name] for name in router.registry['routes'].get(role,())
                if configured.get(availability[name]['credential_slot'])
                and router.registry['models'][name]['free_tier'] and role in availability[name]['qualified_tasks']}
        if (models and all(item['reasons'] for item in models.values())
                and any(QUOTA_REASONS.intersection(item['reasons']) for item in models.values())):
            blocked[role]=models
    return blocked


def incident_text(router, blocked, *, since, now):
    models={name:state for route in blocked.values() for name,state in route.items()}
    statuses={429:'rate limit',401:'credential rejected',403:'access restricted',
              500:'service failure',502:'service failure',503:'service unavailable',504:'gateway timeout'}
    attempts={}
    placeholders=','.join('?' for _ in models)
    with router.connect() as db:
        rows=db.execute(f"""SELECT model,at,json_extract(result,'$.http_status') AS status,
            json_extract(result,'$.failure_kind') AS failure
            FROM calls WHERE result IS NOT NULL AND at>=? AND model IN ({placeholders}) ORDER BY at""",
            (min(since,now-86400),*models))
        for row in rows:
            model,at,status,failure=row
            if status==200:
                attempts.pop(model,None)
            elif status in statuses or failure in ('transport_failure','timeout'):
                reason=f'HTTP {status} {statuses[status]}' if status in statuses else REASON_LABELS[failure]
                attempts.setdefault(model,{}).setdefault(reason,at)
    timeline=sorted((at,model,reason) for model,records in attempts.items() for reason,at in records.items())
    lines=['⚠️ SignalDesk · AI fallback exhausted',
           'Every configured fallback is temporarily unavailable for '+', '.join(LIVE_ROLES[role] for role in blocked)+'.',
           'Affected research will resume as capacity returns. Collection and source-only alerts remain independent.']
    if timeline:
        lines+=['','Recent observed responses, in time order']
        for at,model,reason in timeline[-12:]:
            lines.append(f'• {time_in_ist(datetime.fromtimestamp(at,timezone.utc).isoformat())} · {model_label(model)} · {reason}')
    lines+=['','Current holds']
    groups={}
    for model,state in models.items():
        reasons=', '.join(dict.fromkeys(REASON_LABELS.get(reason,reason.replace('_',' ')) for reason in state['reasons']))
        groups.setdefault(reasons,[]).append(model_label(model))
    for reasons,names in groups.items():
        lines.append('• '+', '.join(names)+' · '+reasons)
    earliest=min(state['not_before_epoch'] for state in models.values())
    lines+=['','Earliest scheduled retry window · '+time_in_ist(datetime.fromtimestamp(earliest,timezone.utc).isoformat())]
    return '\n'.join(lines)
