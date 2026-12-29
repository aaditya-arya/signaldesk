#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
test "$(uname -m)" = x86_64
test "$(python3 -c 'import sys; print(sys.version_info[:2] == (3, 14))')" = True
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install --only-binary=:all: -r requirements-cloud.txt
# Optional CPU models are excluded from the minimum production footprint.
# Install requirements-models.txt only after ARM64 wheel and RAM checks.
test -f dist/index.html || { echo 'Build frontend locally and copy dist/ first' >&2; exit 1; }
.venv/bin/python -m pip check
