# SignalDesk AWS readiness — 22 December 2026

**Status: deployment prepared, ARM64 execution unverified. SignalDesk remains stopped.**

## Repository audit

| Area | Current evidence | Deployment decision |
| --- | --- | --- |
| API and frontend | FastAPI/Uvicorn, React/Vite. [tools/run_live.py](tools/run_live.py) binds 127.0.0.1 and serves the built dist directory through [server/app.py](server/app.py). | Build dist on the development machine and copy it with the source. |
| Worker topology | One backend process starts independent daemon threads. Commodity focus starts roughly 15 worker loops, including per-feed collectors. A supervisor restarts dead threads with bounded backoff. | Use one systemd backend instance. No separate Windows supervisor. |
| Windows coupling | [SignalDesk.pyw](SignalDesk.pyw), PowerShell launchers, Task Scheduler installer and [tools/supervise_live.py](tools/supervise_live.py). File locks in [tools/process_guard.py](tools/process_guard.py) and [server/live_paper.py](server/live_paper.py) already use fcntl on Unix. | Linux service invokes tools.run_live directly. Desktop controls remain Windows-only. |
| Storage | SQLite in runtime/, WAL mode, plus source artifacts and model cache. Measured local runtime/ is **11.01 GiB**, of which historical/ is **8.94 GiB**, inference/ **0.66 GiB**, models/ **0.13 GiB**. Runtime/ also has market.sqlite3 ~357 MB, live-paper.sqlite3 ~218 MB, commodity.sqlite3 ~123 MB, instrument master ~44 MB. | Copy the minimum needed databases and evidence only after measuring. Use SQLite backup API. A 20 GB disk needs a measured free-space margin. |
| Dependencies | requirements.txt includes FastAPI, Uvicorn, pypdf, jsonschema, BeautifulSoup and truststore. requirements-models.txt adds numpy, ONNX Runtime and tokenizers. | Base install excludes optional local model weights and CPU inference. ONNX Runtime has published aarch64 wheels, but this project has not executed them on ARM64. |
| Credentials | Explicit .env loader, local write token, SmartAPI, Gemini and Telegram. Groq code remains archived and disabled in routing. | Keep .env private, chmod 600. No credentials in systemd unit or Git. |
| Data inputs | SmartAPI REST, MCX quotes, EIA, Open-Meteo, FRED, CFTC, central banks, operator feeds and permitted news. | Source failures and stale observations must stay visible. |

## Resource and correctness gates

- Target normal RSS below **1.3 GB**. No ARM64 measurement has been made, so this is a target. The unit uses a 1.5 GB hard ceiling. Measure peak RSS for at least a full market day before claiming the target.
- Current WebSocket integration is absent. SmartAPI REST quote polling is bounded to 30 seconds when MCX is open. Short-lived clients now reuse a locked process-wide login session for up to 20 minutes, then reauthenticate. An early broker token rejection triggers one refresh and retry. Login failure enters a 60-second cooldown; transient login and quote failures receive at most one immediate retry. This was tested with mocked transport, not a live broker session.
- Daily NG production, LNG feedgas and several gold, silver and crude drivers are unavailable or delayed. Monthly EIA production, consumption and exports display their observation month.
- Receipt-based alert outcomes currently cover 5, 15 and 60 minutes plus a bounded two-hour path when minute bars are complete. The 30-minute, four-hour and next-trading-day receipt outcomes are outstanding. A separate commodity ledger has 30- and 120-minute observations.
- Cross-commodity economic hypotheses require source-specific exposure and a documented transmission mechanism. One geopolitical headline must not automatically set four bullish directions.
- Current dashboard access is local loopback only. SSH tunnelling is the intended private access path. Do not expose port 3000 in an AWS security group.

## Verification performed

Windows-host offline tests and frontend build passed. File locking has a Unix branch. No Ubuntu ARM64 instance, image, container or emulator was executed. No AWS resource was created. Pricing and free-tier eligibility require checking the account and region at provisioning time.

## Pre-deployment correction, 23 December 2026

`tools/package_aws.py` builds `release/signaldesk-commodity-aws.zip` from application Python source, built `dist`, Linux helpers, pinned `requirements-aws-arm64.txt`, configuration templates and four SQLite backups made through the backup API. It includes the public broker instrument master, operating focus and model registry. It excludes `.env`, local model weights, inference cache, logs, Git, Windows virtual environment, `node_modules`, and the 9.4 GB historical equity research database. Existing local data is untouched. `PACKAGE_MANIFEST.json` records each file's size and SHA-256 hash. See [AWS_DEPLOYMENT.md](AWS_DEPLOYMENT.md) for transfer, ownership, private configuration and separate installation/start commands. The systemd unit remains disabled and stopped after installation.

All packaged Python files parsed with the Python 3.12 grammar. The current Windows machine has Python 3.11, 3.13 and 3.14 but not 3.12, so no native 3.12 execution was possible here. The pinned Pydantic Core and rpds-py versions have published CPython 3.12 manylinux ARM64 wheels; installation and runtime operation on Ubuntu ARM64 remain unverified. WebSocket and other unfinished commodity features were not changed in this correction.
