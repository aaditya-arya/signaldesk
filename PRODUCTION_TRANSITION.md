# Existing EC2 in-place transition — operator procedure

**Scope:** the existing SignalDesk Ubuntu 26.04.1 x86_64 installation at `/opt/signaldesk`. The separate angel instance is excluded. This procedure is **prepared locally, not executed on AWS**. The retained original commodity bootstrap was used for an isolated staging upgrade. Do not run `bootstrap-unified.py` against the existing installation.

## What the update does

The code-only ZIP replaces managed Python, Linux helper, dependency-manifest and built frontend files. It includes `research/universe.json`, `research/model-registry.json` and the small research protocol/reference files. It excludes `.env`, `runtime/`, research results/evidence, SQLite databases, receipts and local operating controls. The updater snapshots old code and any changed virtual environment, backs up root and nested SQLite files through the backup API, performs additive live, equity product, commodity outcome and compact-memory migrations, verifies installed hashes and SQLite integrity, then restores the prior service state. A service that was stopped remains stopped. A service that was running restarts, even if collection intent was STOPPED. A RUNNING collector is separately checked for an actual due source attempt.

Current verified update artifact: `release/signaldesk-update.zip`, **857,976 bytes**, 157 payload files, SHA-256 `c9a5ebea4a3fe987924392be18803030520640ce509caf793dca3d789a42f79b`. Rebuilding changes the hash; the Windows deploy command computes and verifies the archive it actually transfers. Focused offline verification passed **83 tests and 6 subtests**; the frontend production build and PowerShell syntax checks passed.

The update preserves the existing `runtime/operating-focus.json`, saved RUNNING/STOPPED intent and component preferences. A legacy database without an explicit intent derives it from its saved component controls. A fresh cloud database defaults to STOPPED. A failed migration before the new service starts restores the pre-update database backups as well as code. A failure after the replacement service has started rolls back code but retains any newly collected evidence; inspect the backup before considering any manual data restoration.

## One-time Windows private onboarding

Run in PowerShell from the repository root:

```powershell
.\tools\aws-onboard.ps1 -Action Prepare
# Edit deploy/private/aws-connection.json: existing server's Tailscale .ts.net name,
# existing SSH user, local PEM path and independently pinned known_hosts path.
.\tools\aws-onboard.ps1 -Action Verify
.\tools\aws-onboard.ps1 -Action Diagnose
```

`Prepare` creates only the Git-ignored local template. It reports whether Tailscale is installed and gives installation preparation instructions; it does not join a tailnet or contact AWS. `Verify` requires the private Tailscale host, checks the local client, and tests strict-host-key SSH. Do not use a public FastAPI endpoint. The backend stays on `127.0.0.1:3000`. Once a future authorized operator has reviewed tailnet ACLs on the existing host, `deploy/linux/configure-private-dashboard.sh` configures private Tailscale Serve; it is **not run by the deployment command**. The existing private SSH-tunnel dashboard remains available with `.\tools\aws-onboard.ps1 -Action Dashboard`.

## Deployment: one explicit command

After reviewing diagnostics, available disk, the package manifest and a maintenance window, run:

```powershell
.\tools\aws-onboard.ps1 -Action Deploy
```

This runs offline tests and a frontend build locally, creates `release/signaldesk-update.zip`, checks its manifest and SHA-256, checks remote space, transfers only the ZIP and standalone updater over pinned SSH, and invokes the updater at `/opt/signaldesk`. The updater verifies the remote checksum, saves consistent backups under `/opt/signaldesk-backups`, applies additive migrations, checks the application and performs live collection acceptance **only if collection was enabled before the update**. It does not alter saved intent or send test alerts. The expected result is `healthy` for a running service or `updated_service_stopped` for an intentionally stopped service. Inspect the reported backup path and status.

To **select** the 162-record retrospective import explicitly, use:

```powershell
.\tools\aws-onboard.ps1 -Action Deploy -ImportHistorical
```

This additionally transfers the separate `release/signaldesk-historical-knowledge.sqlite3`, verifies its SHA-256, and invokes `tools.import_retrospective` as the `signaldesk` OS user. The import is transactional, idempotent, and rejects any record marked prospective or verified-training eligible. It adds **zero verified labels**. A failed optional import is reported separately; do not claim it succeeded merely because the code update passed.

## Verification and rollback

```powershell
.\tools\aws-onboard.ps1 -Action Status
.\tools\aws-onboard.ps1 -Action Diagnose
.\tools\aws-onboard.ps1 -Action Dashboard
# If the update must be reversed:
.\tools\aws-onboard.ps1 -Action Rollback
```

Check `/api/health`, `/api/system/status`, `/api/live/status?compact=1`, `/api/commodities`, `/api/alert-followups` and the equity company endpoint in the diagnostic output. Paused collection is a valid deployment state. Independently confirm source attempts and freshness after an authorized RUNNING activation. Rollback restores code and any changed virtual environment; it does not erase additive schemas, receipts or post-update evidence. The separate angel instance is never addressed by these tools.

## Actual capability boundary

- Commodity outlook and alerts currently follow deterministic acquisition, arithmetic, freshness and rule-based analysis in `server/commodity_alerts.py` and `server/commodity_outlook.py`. The configured Gemini/model router is used by the **equity deep-investigation path** in `server/live_paper.py`; a Gemini economic investigator is **not connected to commodity outlook production decisions**.
- `server/ng_pre_event.py` is an offline point-in-time study function. No live worker calls it. No NG pre-event trading edge or live forecast is established.
- `server/volume_shockers.py` is included in the code package, but its scanner requires `runtime/volume-shockers-mode.json` to be enabled. The separate `2.0` DriftWatch application and its large archives are excluded. The existing commodity-only installation therefore does **not** gain a working cloud volume-shocker scanner simply from this update.
- The compact historical export contains 162 **retrospective** records, not independently verified training labels. The general learner cannot be presented as calibrated prediction. Automatic trading and Level 3 predictions remain disabled.

## Local staging evidence and remaining uncertainty

The retained original bootstrap archive SHA-256 is `bebfb14461ec8a051338f7c888d8ca38fa4cff2d3e72028503d70d0411089aab`. The offline staging drill extracted its original files and databases, added a fixture `.env`, a zero-byte market database and nested router database, then applied the current update with a fake service controller. It verified STOPPED intent, preserved controls, unified schema creation, an intentionally failed migration with database/code restoration, and explicit code rollback. No actual service, broker or AWS connection was used. See `research/results/unified-cloud-2026-12-25/staging-upgrade.json` after the final drill.

**Unverified until a separately authorized production transition:** actual Ubuntu Python 3.14.4 package installation and ownership, systemd and Tailscale behavior, remote disk headroom, loaded frontend/backend identity, live equity and commodity collection, Telegram delivery, sustained 2 GB resource use and real intelligence quality. Do not enable GitHub Actions deployment from this preparation.
