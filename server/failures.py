"""Operational failure categories shared by inference, research and queues."""
import json
import socket
import urllib.error


class EvidenceFailure(ValueError):
    def __init__(self, message, kind='missing_company_evidence'):
        self.kind = kind
        super().__init__(message)


def classify(exc):
    if isinstance(exc, EvidenceFailure) and exc.kind=='worker_lease':
        return {'kind':exc.kind,'retryable':True,'message':str(exc),'not_before_epoch':getattr(exc,'not_before_epoch',None)}
    record = getattr(exc, 'record', {})
    if record:
        kind = record.get('failure_kind') or ('model_capacity' if record.get('status') == 'deferred_no_qualified_available_model' else 'invalid_schema')
        return {'kind': kind, 'retryable': kind in ('daily_quota', 'minute_quota', 'transient_service', 'transport_failure', 'timeout', 'model_capacity'),
                'http_status': record.get('http_status'), 'model': None if kind=='model_capacity' else record.get('model'),
                'role':record.get('role'),
                'message': record.get('sanitized_message') or str(exc)[:500],
                'not_before_epoch': record.get('retry_not_before_epoch')}
    if isinstance(exc, EvidenceFailure):kind = exc.kind
    elif isinstance(exc, (TimeoutError, socket.timeout)):kind = 'timeout'
    elif isinstance(exc, urllib.error.URLError):
        kind = 'timeout' if isinstance(exc.reason, (TimeoutError, socket.timeout)) else 'transport_failure'
    elif isinstance(exc, OSError):kind = 'transport_failure'
    elif isinstance(exc, json.JSONDecodeError) or type(exc).__name__ == 'ValidationError':kind = 'invalid_schema'
    elif 'Explicit inference call budget exhausted' in str(exc):kind = 'request_budget'
    else:kind = 'invalid_schema'
    return {'kind': kind, 'retryable': kind in ('timeout', 'transport_failure'), 'message': str(exc)[:500]}
