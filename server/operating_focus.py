"""User-selected research scope, independent of process health and saved intent."""
import json
from pathlib import Path

FILE = Path(__file__).resolve().parents[1] / 'runtime/operating-focus.json'
ASSETS = frozenset({'natural_gas', 'crude_oil', 'gold', 'silver'})
MODES = frozenset({'equities_only', 'commodities_only', 'unified', 'stopped'})


def mode():
    try:
        value=json.loads(FILE.read_text(encoding='utf-8')).get('mode')
        return value if value in MODES else 'stopped'
    except (OSError, ValueError):
        return 'stopped'


def commodities_only():
    return mode() == 'commodities_only'


def equities_enabled():
    return mode() in ('equities_only','unified')


def commodities_enabled():
    return mode() in ('commodities_only','unified')
