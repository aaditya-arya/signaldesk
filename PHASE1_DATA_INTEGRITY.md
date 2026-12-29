# Commodity Phase 1 — data integrity and outcome repair

**23 December 2026. Local code and retained local evidence only.** SignalDesk was not started. AWS was not contacted, changed, restarted or deployed. No orders or external alerts were sent.

End-of-work process check found no local SignalDesk Python or Node process. Local port 3000 was held by an existing `ssh.exe` process, which was left untouched; its presence does not verify or change the remote application.

## Implemented

1. **MCX quote lifecycle.** The API now recomputes quote age on every read, retaining the exact symbol, token, expiry, broker feed time and acquisition time. It labels each asset LIVE, DELAYED, STALE, MARKET CLOSED, UNAVAILABLE or AUTHENTICATION FAILED. The last known price stays visible with its timestamp. The assessment ledger accepts only a LIVE quote. Quote retries use separate delays for rate limits, authentication, provider failure, transport failure and unavailable instruments. Collector diagnostics include attempt/success times, latency, failure category, retry time and data age. The market-session calendar uses MCX's separate morning/evening holiday schedule for 2026 and its 22 December 2026 circular for 2027. Special sessions and later years require a refreshed exchange calendar. Source: [MCX 2026 calendar](https://www.mcxindia.com/market-operations/trading-surveillance/trading-holidays), [MCX/TRD/719/2026](https://www.mcxindia.com/docs/default-source/circulars/english/2026/december/circular-719-2026.pdf).
2. **Inventory evidence.** An ordinary gas withdrawal no longer counts as independent bullish support. Absolute change, seasonal deviation, captured consensus surprise and stock surplus are separate fields from one evidence group. Individual estimates are not market consensus. Operator-supplied consensus remains provisional; only independently verified pre-release consensus may trigger the verified breaking gate. Expectations are append-only and ineligible if captured after release. Monthly production and LNG flows remain structural context.
3. **News and assessments.** A title-only ECB lead is insufficient evidence. The collector attempts the official article body, retains its document and timestamps, and keeps failed-detail leads in raw storage without promoting them. The main analytical feed contains only interpreted leads. The assessment now separates direction, sufficiency, freshness, investigation status, horizon and contradiction; one `mixed` driver does not make every commodity mixed. The dashboard receives a freshly computed current outlook while prior snapshots stay frozen.
4. **Outcomes.** The legacy done-set now treats only terminal 120-minute observations as complete. A dedicated worker is selected in commodity-only mode. The new additive table identifies each outcome by assessment, exact contract and horizon: 5, 15, 30, 60, 120, 240 minutes and next session. It stores the broker's raw candle response, measured return, directional excursions where direction exists, missing/closed/expired conditions, rollover proximity and overlapping assessments. It refuses token or expiry substitution. Publication-to-acquisition latency is recorded when the frozen driver has both times; delivery latency is explicitly unavailable until a receipt can be linked. Frozen assessments are never rewritten.
5. **Repair.** `python -m tools.repair_commodity_outcomes` listed six local records with 30-minute outcomes and still-pending 120-minute status. It was run read-only. `--apply` is an explicit future broker-backed, idempotent repair for those IDs; it was not run during this offline phase. A 120-minute observation was not inferred from 30-minute data.

## Verification

- Focused offline Python tests: **41 passed**, covering the retained Dec 18 stale quote, Dec 17 ECB title-only interpretation, 55 Bcf draw versus 105 Bcf seasonal draw, six incomplete records, exact-contract horizon replay and SmartAPI session tests.
- Python compile checks and `npm run build`: passed.
- An additional broad `test_live_paper.py` run had **one environment-only import failure**: this host's `python` environment lacks `truststore`, which is declared in both requirements manifests. Its other selected tests passed. This was not treated as a commodity intelligence pass.
- The real AWS broker, service health, price freshness, candle availability, Telegram state, RAM and CPU remain **unverified**. The local database's last retained MCX feed is from **18 December**, which says nothing conclusive about the AWS instance on 23 December.

## Read-only AWS diagnosis

After separately transferring this code, an operator can run:

```bash
cd /opt/signaldesk
python3 deploy/linux/diagnose-readonly.py
```

It reads local service/status endpoints and SQLite databases and prints no environment values or request headers. Its model count distinguishes all router calls from commodity calls; the current commodity outlook path does not invoke Gemini. This script has **not** been run on AWS.

## Git and deployment preparation

- Local Git branch: `main`; one remote named `origin`. Loose objects: **73.89 MiB**. Tracked files: **454**; largest tracked file about **3.20 MB**. No tracked `.env`, private-key filename or SQLite database was found. The current workspace has substantial pre-existing uncommitted/untracked work; nothing was pushed, deleted or rewritten.
- The bootstrap archive remains separate. A code-only update is produced by `python -m tools.package_update` and checked by `python -m tools.verify_update release/signaldesk-update.zip`. It contains Python application code, Linux scripts/service template, dependency manifests and locally built `dist/`. It omits `.env`, runtime databases, retained evidence, research data, receipts, logs, caches and model weights. The update manifest records per-file sizes and SHA-256 checksums. The final archive path and hash are reported by the packaging command.
- `deploy/github-actions-deploy.disabled.yml` is outside `.github/workflows`, so it cannot deploy. It describes offline checks, selective packaging, private transfer, SQLite backup, health validation and code rollback. The deploy job also has an explicit false guard. Deployment requires review, configured secrets, a pinned SSH host key and a separately authorized action.
- `deploy/linux/update-code-only.sh` is an operator-run template. It backs up SQLite via the backup API before touching code, copies only code/build paths, checks `/api/health` and restores prior code on failure. It has not been executed on Linux or AWS; its installed-path, user and rollback behaviour require a real staging test before production use.

## Migration and remaining limits

The outcome table is additive and created on worker initialization. Existing rows and frozen assessments remain intact. Back up all SQLite databases before any deployment. The revised backup script includes root and nested runtime SQLite files. Old 30-minute results remain legacy evidence; they are not silently converted into new horizons.

This is a data-integrity repair, **not** a validated intelligence or prediction system. There is still no commodity-specific Gemini investigation, independent AI critique, learned feedback into future direction or calibrated probability. Those were deliberately outside Phase 1. Data-source reliability, exact AWS state, Telegram delivery and actual outcome accuracy require deployment-time evidence.
