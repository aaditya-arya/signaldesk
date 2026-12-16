"""Public deployment identity; capture backend source identity once on import."""
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def backend_digest():
    files = sorted((ROOT / 'server').glob('*.py')) + [ROOT / 'tools/run_live.py']
    digest = hashlib.sha256()
    for path in files:
        digest.update(str(path.relative_to(ROOT)).replace('\\', '/').encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()[:20]


LOADED_BACKEND = backend_digest()
LOADED_AT = datetime.now(timezone.utc).isoformat()


def status():
    current = backend_digest()
    manifest = ROOT / 'dist/build-info.json'
    frontend = json.loads(manifest.read_text(encoding='utf-8')) if manifest.exists() else {'id': None, 'status': 'legacy_unidentified_build'}
    return {'backend_loaded_id': LOADED_BACKEND, 'backend_disk_id': current,
            'model_registry_disk_id':hashlib.sha256((ROOT/'research/model-registry.json').read_bytes()).hexdigest()[:20],
            'backend_loaded_at': LOADED_AT, 'backend_matches_disk': current == LOADED_BACKEND,
            'restart_required': current != LOADED_BACKEND, 'frontend_served': frontend,
            'external_delivery_hold': os.getenv('SIGNALDESK_DELIVERY_HOLD') == '1'}
