# SignalDesk AWS operator guide — Phase 1.1

For the existing commodity-only EC2 to unified in-place transition, use [PRODUCTION_TRANSITION.md](PRODUCTION_TRANSITION.md). The older RUNNING-intent deployment precondition below has been superseded by separate deployment and collection acceptance checks.

**Target:** existing Sydney EC2, Ubuntu 26.04.1, Python 3.14.4, x86_64, `/opt/signaldesk`, systemd `signaldesk`. This guide supersedes the earlier ARM64 bootstrap instructions for updates. Nothing in Phase 1.1 was run against AWS.

## One-time private Windows connection setup

From PowerShell at the repository root:

```powershell
New-Item -ItemType Directory -Force deploy/private | Out-Null
Copy-Item deploy/aws-connection.example.json deploy/private/aws-connection.json
notepad deploy/private/aws-connection.json
```

Set `host`, `user`, `pem_path` and `known_hosts_path` to the existing SSH connection. The host-key entry in `known_hosts` must already be independently trusted. All scripts enforce strict host verification; they will fail closed for an unknown or changed host key. `deploy/private/` is Git-ignored. The tools use the PEM file path but never read or print its contents. The SSH user needs noninteractive `sudo` for diagnosis, deployment and rollback.

## Routine commands

```powershell
.\tools\aws-diagnose.ps1
.\tools\aws-status.ps1
.\tools\aws-logs.ps1 -Lines 100
.\tools\aws-dashboard.ps1
```

`aws-diagnose.ps1` securely transfers the standalone read-only helper to `/tmp` only when its checksum differs. It does not replace application code or restart the service. Expect JSON with all four last MCX quotes and their source times, collector failures, EIA/weather state, worker health, database locations, Telegram receipt counts and resource usage. `execution_diagnosis.collector_rows` now separates saved operating intent, effective collector enablement, loop heartbeat, actual attempt, skip reason and next source poll; `database_dependencies` checks paths and service-user mode-bit writeability. Configuration is reported only as presence booleans. Older deployments may report `running_version_unavailable`, missing outcome table or missing worker detail; those fields are explicitly marked unavailable. It never prints credentials, raw auth payloads or alert bodies. `aws-status.ps1` shows systemd state and local application health. `aws-logs.ps1` suppresses any line containing sensitive-field names and masks common key patterns. The dashboard command reuses a matching SSH tunnel or chooses a free port from 3000–3010, then opens the browser.

## Controlled code-only deployment

Run only when a restart is intended:

```powershell
.\tools\aws-deploy.ps1
```

The command creates/reuses an isolated local Python 3.14 environment, installs declared dependencies, runs the relevant offline tests, runs `npm ci` and builds the frontend. It creates and verifies a selective ZIP, checks initial remote free space, transfers it and the standalone updater through pinned-host-key SSH, and checks the remote ZIP checksum. The remote updater refuses a previously stopped service, calculates full backup space, stops systemd, backs up every discovered SQLite database through SQLite's backup API, snapshots previous code and the virtual environment if dependencies changed, removes obsolete managed code, applies the new code, installs changed Python dependencies, performs an additive outcome-table migration, starts the service and verifies commodity-only health, all five required API endpoints, a RUNNING collector intent, an actual due public-feed collection attempt, the outcome worker, loaded backend identity and frontend build. A healthy worker heartbeat alone cannot pass deployment. On a failed update it restores prior code and the prior virtual environment, then attempts to restart the prior service. An interrupted apply is recovered on the next deployment command.

**Current production precondition:** the original bootstrap package contains `operating_intent.mode=STOPPED` from the Windows stop button. A code update does not change that user intent. Run the read-only diagnostic first and use an explicit, separately authorized operating-control action to set RUNNING before any deployment health check can pass. Do not edit the SQLite row by hand or treat a process restart as an intent change.

**Protected:** `.env`, `runtime/`, root and nested SQLite databases, research/evidence, learning history, Telegram receipts and private deployment configuration. A code rollback does not roll back a database or erase new evidence. The update ZIP excludes these protected files. Before the first production run, inspect the remote disk and ensure the existing `.venv` and systemd unit match the stated `/opt/signaldesk` layout.

Expected successful terminal result includes JSON `"status":"healthy"`, a backup path and a file count. If a check fails, the command exits with an error; inspect `aws-status.ps1` and the sanitized `aws-logs.ps1`. If automatic rollback cannot recover prior health, leave the service for manual diagnosis rather than treating the update as successful.

## Explicit rollback

```powershell
.\tools\aws-rollback.ps1
```

This restores code and, if changed, the previous virtual environment from the latest successful update snapshot. It does not overwrite production databases or undo additive schema changes. Expected result: `"status":"rolled_back"` and `"database_restored":false`. The prior code should be validated with `aws-status.ps1` and `aws-diagnose.ps1` afterward.

## Offline preparation evidence and limits

- A clean Windows Python **3.14.0** virtual environment was installed from `requirements.txt` and `2.0/requirements-dev.txt`. `truststore` imported successfully; **79 relevant tests passed** (commodity, SmartAPI, live-paper, deployment and old-schema diagnostics). No broker requests or AWS calls were made by these tests. The stated AWS Python 3.14.4 runtime was not exercised.
- Local staging tests used temporary application roots and SQLite databases to check checksum rejection, obsolete-file cleanup, preserved `.env`, nested DB backup and restore, WAL content, dependency rollback, health failure, service-start failure, low disk space and interrupted-update recovery.
- All six PowerShell entry points plus the shared helper parsed successfully. An offline fixture generated SSH config with strict host checking, a pinned known-hosts file and identity-file path.
- **Not yet verified:** actual Ubuntu/x86_64 ownership changes, Python 3.14 Linux wheel installation, `systemctl`/`sudo` behaviour, the remote database layout, real EC2 disk headroom, real health response, restart and rollback. Do not claim production deployment validated until a separately authorized deployment succeeds and the diagnostic report is inspected.
- GitHub Actions remain disabled in `deploy/github-actions-deploy.disabled.yml`, outside `.github/workflows`. No Git push, AWS resource action or production change occurred.

If local execution policy blocks a script, use `powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\aws-diagnose.ps1` for that invocation. This does not change the machine-wide policy.
