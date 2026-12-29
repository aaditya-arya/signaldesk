# SignalDesk existing EC2 deployment — 26 December 2026

**Status:** Unified application deployed and operating in RUNNING mode on the existing SignalDesk EC2. Collection is partially live. Angel One SmartAPI and several external sources still fail from this host; no live MCX quote was established. This is an operational report, not a claim of complete intelligence quality or sustained 2 GB suitability.

## Deployment and preservation

- Connected through the pinned Tailscale SSH host `100.78.184.9`. The ED25519 fingerprint matched the independently supplied `SHA256:usL6vWcxbRPiEDWGXElTWvxa0+Xdy6XI98NdTrXoBjk` before trust was added. No separate EC2 instance was contacted.
- Saved protected copies of `.env`, `operating-focus.json` and the systemd unit under `/opt/signaldesk-backups/pre-unified-20261226`. No contents or credentials were printed.
- Verified and transferred selective `release/signaldesk-update.zip` (857,976 bytes; SHA-256 `c9a5ebea4a3fe987924392be18803030520640ce509caf793dca3d789a42f79b`). Applied it in place; no fresh bootstrap was used.
- The updater saved code and virtual environment, then backed up seven root/nested SQLite databases using SQLite's backup API to `/opt/signaldesk-backups/update-20261226T133804Z-c73d714c`. All seven backup files passed a separate read-only `PRAGMA quick_check`. The deployment journal is `healthy`; saved STOPPED intent was preserved through migration, then explicitly changed for activation.
- The `product_state` schema is present and `/api/live/status?compact=1` now returns HTTP 200. All six deployment health endpoints returned HTTP 200. Loaded backend `3ba4546d3fd6c24b6549` matched installed backend; served frontend `4f8b7672c26bbc8966ef`. No restart was required after the final load.
- Service was stopped for the supported cloud-mode change, configured to `unified` / `RUNNING` with collectors, research, historical and Telegram preferences on, Level 1 and Level 2 on, Level 3 off, then started. systemd remains enabled at boot, `Restart=on-failure`. Trading and predictive delivery remain disabled.

## Private dashboard and Telegram

- Tailscale Serve runs in the background at **https://signaldesk.tailc26b07.ts.net/**, proxying `127.0.0.1:3000`. The URL returned HTTPS 200 from the Windows laptop, including `/api/health`. Serve reports **tailnet only**; Funnel was not enabled. Port 3000 listens on loopback only. Android access requires the device to be joined to the same tailnet and permitted by its ACL.
- The configured system destination accepted exactly one clearly labelled deployment test message, Telegram message **74**. The send API returned `status=sent`; this direct test is not a `live_delivery_log` row.
- After activation, the normal delivery pipeline sent two Level 2 messages, IDs **75** (Natural Gas) and **76** (Neueon). Neither was an old queued alert: both alert records were created after activation. The NG notice referenced an observation at 06:00 UTC and was sent at 13:40:57 UTC; the Neueon publisher timestamp was 12:04:31 UTC and it was sent at 13:50:34 UTC. The Neueon alert's “What happened” paragraph ended mid-sentence; this is a real alert-quality defect and its financial interpretation was not independently validated in this deployment check.

## Actual acquisition and 15-minute watch

Activation began **13:39:44 UTC / 19:09:44 IST**. Final snapshot was **13:55:09 UTC / 19:25:09 IST**. The same service PID **14673** remained active with **0 restarts**. `MemoryCurrent` was **859,275,264 bytes (~819 MiB)**; `MemoryPeak` **955,813,888 bytes (~912 MiB)**. CPU sample was **15.1% of one core**; accumulated service CPU was **141.9 seconds**. Disk free was **14,910,222,336 bytes**, down from **15,750,471,680 bytes** before transfer, backups, migrations and acquisition. This short watch does not prove sustained suitability.

| Source/path | Observed result |
|---|---|
| NSE, BSE and PIB | Fresh items acquired. The final sample included a BSE item published 13:53:12 UTC and acquired 13:54:48 UTC; an administrative item was filtered. NSE/RBI/PIB and several company/market feeds reported successful index pulls. |
| Equity directory | 3,254 current distinct ISINs in the production product database. Market-cap-universe refresh attempted at 13:41 UTC but failed with `URLError`; full market-cap coverage is not proven. |
| Instrument master | Refreshed to 171,940 instruments. Active nearest NG contract resolved to `NATURALGAS25JAN27FUT`, not the retained expiring December 28 contract. Crude, gold and silver next contracts also resolved. |
| MCX/SmartAPI | Latest retained four quotes remain from 18 December. The quote refresh did not run during the Saturday market closure. A separate broker login attempt failed; credential-free HTTPS from EC2 to both allowed Angel One hosts timed out, while the Windows machine reached the host. Current credentials were therefore **not** proven invalid or valid. Broker-dependent outcome acquisition is blocked. |
| EIA gas | Fresh collector response succeeded 13:39:48 UTC. The retained gas report's observation period must still be read separately from acquisition time. |
| EIA crude | Attempted again at 13:54:54 UTC; `access_denied`. Last retained success remains 18 December. |
| Weather | GFS and ECMWF acquisition succeeded around 13:40 UTC. |
| Other sources | NHC succeeded again at 13:55 UTC. OPEC, STEO, BLS and EIA press had access-denied failures; FRED/Freeport had transport failures; OFAC had invalid source data. These are isolated provider failures, not deployment rollback conditions. |
| Gemini router | 108 calls recorded during the watch: 80 generated responses pending application validation, 16 HTTP errors, 6 timeouts, 4 evidence rejections, 1 invalid schema and 1 unrecorded. Actual model use is proven; reasoning correctness is not. |
| Queues and memory | Due fast jobs fell from 963 at 13:50 to 852 at 13:55; due deep jobs from 37 to 36. Compact memory rose from 29 to 40 events and 28 to 39 frozen assessments. Observed horizons and validated feedback stayed at 0. |

## Remaining operational failures

1. **Live broker prices and broker-dependent outcomes:** EC2 cannot complete a connection to either SmartAPI host. Diagnose EC2 outbound path/provider access before treating this as a key problem. The application distinguishes the current Saturday market closure from that broker-path failure.
2. **EIA crude and auxiliary public feeds:** access/transport/data failures remain visible and retry on their existing schedules; no observation was fabricated.
3. **Equity coverage and latency:** market-cap refresh failed, and the retained fast queue is still large despite falling during the watch. The directory count is not proof of complete eligible-company coverage.
4. **Alert quality:** one actual post-activation Level 2 alert contained an incomplete sentence. Delivery worked, but this check did not independently establish that its reasoning was correct.

Rollback remains available from the tested updater and backup path. It was not invoked because deployment health passed and the remaining failures are provider/data and alert-quality issues. Production remains **RUNNING**. No AWS resources were created, no Windows application was started, no GitHub Actions were enabled and no orders were placed.

Evidence: [initial diagnostic](diagnostic-initial.json), [early snapshot](snapshot-early.json), [final diagnostic](diagnostic-final.json), [final snapshot](snapshot-final.json), [final resources](resources-final.txt).
