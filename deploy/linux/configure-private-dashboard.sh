#!/usr/bin/env bash
# Explicit future operator action. Tailscale Serve is private; FastAPI stays on loopback.
set -euo pipefail
test "$(id -u)" -eq 0 || { echo 'Run as root after reviewing tailnet ACLs.' >&2; exit 1; }
command -v tailscale >/dev/null
curl --fail --silent --max-time 3 http://127.0.0.1:3000/api/health >/dev/null
tailscale status >/dev/null
tailscale serve --bg 3000
tailscale serve status
