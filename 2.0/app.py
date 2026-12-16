"""Small, stable entrypoint. Existing research tools remain available."""
import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description='DriftWatch: collection and human review; no real orders')
    parser.add_argument('command', choices=['collect', 'service', 'review', 'test', 'volume-scan', 'commodity-tech', 'pattern-review', 'pattern-train', 'pattern-outcomes'])
    args, extra = parser.parse_known_args()
    commands = {
        'collect': [sys.executable, '-u', 'tools/live_dry_run.py'],
        'service': [sys.executable, '-u', 'tools/collect_service.py'],
        'review': [sys.executable, '-m', 'http.server', '5500', '--bind', '127.0.0.1', '--directory', 'web'],
        'test': [sys.executable, '-m', 'pytest'],
        'volume-scan': [sys.executable, '-m', 'driftwatch.volume_surge'],
        'commodity-tech': [sys.executable, '-m', 'driftwatch.commodity_technical'],
        'pattern-review': [sys.executable, '-c', 'import json; from driftwatch.pattern_review import build_commodity_review_pack; print(json.dumps(build_commodity_review_pack(), indent=2))'],
        'pattern-train': [sys.executable, '-c', 'import json; from driftwatch.pattern_classifier import train_and_evaluate; print(json.dumps(train_and_evaluate(), indent=2))'],
        'pattern-outcomes': [sys.executable, '-c', 'import json; from pathlib import Path; from driftwatch.pattern_outcomes import evaluate_historical_bars; print(json.dumps(evaluate_historical_bars(Path("runtime/commodities-tech/bars")), indent=2))'],
    }
    return subprocess.call(commands[args.command] + extra, cwd=ROOT)


if __name__ == '__main__':
    raise SystemExit(main())
