#!/usr/bin/env bash
# Install root-owned at /usr/local/sbin/signaldesk-deploy after manual review.
set -euo pipefail
test "$#" -eq 2 || exit 2
[[ "$1" =~ ^/tmp/signaldesk-update-[0-9a-f]{16}\.zip$ ]] || exit 2
[[ "$2" =~ ^[0-9a-f]{64}$ ]] || exit 2
test -f /usr/local/libexec/signaldesk-deployment.py || exit 2
exec /usr/bin/python3 /usr/local/libexec/signaldesk-deployment.py apply "$1" "$2"
