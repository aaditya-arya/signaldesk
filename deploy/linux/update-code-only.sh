#!/usr/bin/env bash
# Thin operator wrapper. Windows automation transfers deployment.py separately
# so this also works when the installed production code is older.
set -euo pipefail
archive="${1:?usage: update-code-only.sh ARCHIVE EXPECTED_SHA256}"
expected="${2:?expected archive SHA-256 required}"
exec python3 /opt/signaldesk/deploy/linux/deployment.py apply "$archive" "$expected"
