# Existing EC2 unified deployment preflight — 26 December 2026

**Decision: prepared for a controlled in-place code update; not live as a unified engine.** No deployment, restart, operating-intent change, broker request, Telegram send, order, deletion or action on the separate angel instance occurred in this check.

## Private connection

- Saved target changed in Git-ignored `deploy/private/aws-connection.json` to `ubuntu@100.78.184.9` using the existing PEM path. The PEM contents and permissions were not read or changed.
- The SSH handshake presented ED25519 fingerprint `SHA256:usL6vWcxbRPiEDWGXElTWvxa0+Xdy6XI98NdTrXoBjk`, exactly matching the independently supplied SSM fingerprint. The same key was already pinned for the older public IP. The Tailscale IP was then pinned in the existing known-hosts file; strict host checking and a private SSH command succeeded.
- The enhanced read-only helper was transferred to `/tmp` and executed. Sanitized output: [diagnostic.json](diagnostic.json).

## Actual production state at 13:28:40 UTC / 18:58:40 IST

| Area | Observed |
|---|---|
| Service | `signaldesk.service` active, PID 9116; started 25 Dec 06:58:34 UTC; 0 restarts; enabled at boot; user/group `signaldesk`; `Restart=on-failure`; `MemoryMax=1,572,864,000` bytes; backend loopback port 3000 |
| Loaded build | Backend `73f1b89fb3873c2dc670` matches installed files; frontend `1618d6c3788d6bf2e2` built 22 Dec. This is the older commodity-only build. |
| Operating state | `commodities_only`; saved intent **STOPPED** since 22 Dec 14:57:11 UTC, origin `windows_stop_button`. Saved collector preference is true; effective collector state is false. Worker heartbeats continue, but collector attempts are skipped because of saved intent. |
| MCX | Four retained quotes last acquired 18 Dec 11:49 UTC / 17:19 IST; last quote attempt at 11:49 UTC. They were about eight days old at diagnosis. No post-STOPPED quote attempt was recorded. |
| EIA / weather / news | Gas and crude EIA source attempts last 18 Dec. Latest gas report retained for week ending 11 Dec. GFS and ECMWF succeeded 21 Dec around 14:40 UTC. News feeds last succeeded 18 Dec. Several auxiliary sources had access-denied or transport/parse failures on 21 Dec; the common present skip reason is STOPPED intent. |
| SmartAPI | Required broker key names are present in `.env`; no retained authentication failure. Current authentication validity is **unverified** because no broker request was made. |
| Telegram | Bot/chat configuration present. 101 retained `sent` receipts; latest 21 Dec 06:26:37 UTC / 11:56:37 IST. Delivery worker heartbeats are current, but no new delivery is shown after STOPPED intent. A new send was neither attempted nor proven. |
| Resources | Process RSS 72.0 MiB, CPU sample 0.7%; host available RAM about 1.46 GB. Disk 19.59 GB total, 15.75 GB free. `.venv` 46.5 MB; runtime 386.3 MB. Production venv `pip check` passed; Python 3.14.4 x86_64. |
| Data | `runtime/live-paper.sqlite3` 217,927,680 bytes; `commodity.sqlite3` 122,687,488; nested router 53,248; root `signaldesk.sqlite3` 19,472,384; tiny retained equity historical DB 159,744. `.env` is mode 600, owned by `signaldesk`. Existing databases and focus file are service-user writable. |

The older `/api/health` returned HTTP 200 and called the process `running` despite STOPPED collection. `/api/live/status?compact=1` returned **HTTP 500**, consistent with the missing `product_state` table reported previously. The current update initializes this required shared schema through its additive migration and separates paused health from active collection acceptance.

**Diagnostic side effect:** a subsequent GET of the old `/api/product/companies?limit=1` invoked that build's schema initialization and changed the zero-byte `runtime/market.sqlite3` to 77,824 bytes. This GET was intended as a read-only endpoint probe, but the old endpoint was not read-only. The new schema was left in place to preserve production state. No controls, receipts, source evidence or service state were changed. Future pre-update diagnostics should avoid this old endpoint.

## Upgrade safety and limits

- The verified selective update is `release/signaldesk-update.zip`, 857,976 bytes, SHA-256 `c9a5ebea4a3fe987924392be18803030520640ce509caf793dca3d789a42f79b`. It excludes `.env`, runtime databases, receipts and evidence. The updater backs up nested/root SQLite, snapshots old code/venv, applies additive migrations and preserves STOPPED intent. The original-bootstrap staging drill succeeded, including deliberate migration failure and restoration; see [staging-upgrade.json](../unified-cloud-2026-12-25/staging-upgrade.json).
- Production has enough measured disk headroom for the package, existing databases, code/venv snapshot and updater reserve. The service is enabled at boot, strict SSH and noninteractive `sudo` for the read-only helper work, and the production venv passes `pip check`.
- Actual target-host dependency upgrade, service restart, new endpoint health, simultaneous equity/commodity workers, broker login, provider access, Telegram delivery and sustained 2 GB load are **not yet verified**. The existing market/equity research databases are small or cold; unified schema creation is not evidence of complete equity data coverage. Commodity economic conclusions remain deterministic in the current code; Gemini is not yet a live commodity reasoning stage. NG pre-event research and cloud volume-shocker scanning remain offline/disabled.
- The service must **not** be described as live collection merely because systemd is active. After a separately authorized deployment, saved STOPPED intent must be changed explicitly and source attempts, fresh observations and Telegram receipts verified. This audit did not perform that activation.
