# AWS collection failure — local investigation, 24 December 2026

**Deployment status: not ready for an update.** This investigation used the local repository and an isolated extraction of the original bootstrap ZIP. AWS was not contacted or changed. No broker, news or Telegram request was made.

## Confirmed findings

1. **Production status failure:** the supplied AWS log shows `GET /api/live/status?compact=1` failing on `product_state`. The table belongs to `runtime/market.sqlite3` (`server/product.py`), which was intentionally absent from the commodity bootstrap archive. The old `LivePaper.status()` called `product.state('market_cap_universe')` unconditionally. A clean extraction of the original ZIP reproduced `sqlite3.OperationalError: no such table: product_state` at this endpoint. The repaired commodity-only status reports `not_applicable_commodity_only`; equity mode retains the original lookup. No dummy `product_state` table was created.
2. **Bootstrap collection gate:** SHA-256 of the original bootstrap ZIP is `bebfb14461ec8a051338f7c888d8ca38fa4cff2d3e72028503d70d0411089aab`. Its backup of `runtime/live-paper.sqlite3` has component preferences `collectors=true`, `research=true`, `historical=true`, `telegram=true`, but `operating_intent.mode=STOPPED`, origin `windows_stop_button`. Its `runtime/operating-focus.json` selects `commodities_only`.
3. `tools/run_live.py` starts FastAPI; the lifespan constructs `LivePaper`, which selects commodity workers. `LivePaper.loop()` writes `worker:<name>.heartbeat_at` **before** calling a collector. `controls()` applies `operation.snapshot()`; a STOPPED intent makes all effective component controls false. Each commodity acquisition method checks the effective `collectors` flag and returns before calling its provider or writing an attempt. The outcome observer similarly checks `historical`. This exactly explains current heartbeats with old source attempts **if AWS retained the packaged STOPPED intent**. The archive proves the packaged state; only the enhanced read-only AWS diagnostic can confirm the currently persisted production state.
   The loop catches collector exceptions and stores an error category in `worker:<name>`. The context worker also catches and discards a secondary MCX quote exception after other context work; the dedicated quote worker remains separately scheduled. Neither exception path explains a lack of attempts across every EIA, weather, MCX and news source when intent is STOPPED. Source poll times are UTC epoch seconds; the stale dates are not explained by an IST/UTC conversion in this gate.
4. Commodity worker acquisition does not call `product.state()`. The missing equity table caused the status 500, **not a demonstrated collector exception**. The equity `market` worker is excluded from `commodities_only`; its `product.initialize()` was not scheduled. `LivePaper.__init__` previously initialized the historical equity research database even in commodity mode; that unnecessary initialization is now conditional. The commodity collectors now pass the explicit commodity database path to gas, crude and context refresh functions, avoiding default-argument path mismatches in isolated deployments.
5. The original bootstrap ZIP has an older `server/live_paper.py` and `server/app.py`; it does not contain the newer `server/commodity_outcomes.py` or standalone enhanced diagnostic. The newly built code-only update contains them. This explains why local code behaviour must not be assumed to be running on the AWS host before a validated deployment.

## Database and execution paths

| Role | Path | Commodity mode |
| --- | --- | --- |
| Operating intent, component controls, worker heartbeats, Telegram receipts | `/opt/signaldesk/runtime/live-paper.sqlite3` | Required |
| MCX quotes, EIA, weather, public news, outcome state | `/opt/signaldesk/runtime/commodity.sqlite3` | Required |
| Commodity correlation and outcome evidence | `/opt/signaldesk/runtime/signal-correlation.sqlite3` | Used by commodity API |
| Equity directory, `product_state`, market-cap universe | `/opt/signaldesk/runtime/market.sqlite3` | Excluded; status no longer reads it |
| Historical equity research | `/opt/signaldesk/runtime/historical/epc.sqlite3` | Excluded; startup no longer initializes it |

`/api/commodities` uses commodity and correlation data, not the equity product database. `/api/alert-followups` uses the live database. The FastAPI lifespan now skips general equity/paper workspace and engine-store initialization in commodity-only mode; those paths remain available in equity mode.

The original bootstrap lacks both `market.sqlite3` and the historical equity research database by design. In the isolated original-code replay, the status path created `market.sqlite3` and startup created the historical equity database. Neither file was created in the corrected-code replay. This is consistent with the reported zero-byte AWS market file; its exact creation time on AWS is unavailable. A zero-byte file is not evidence of successful equity initialization.

## Reproduction and changes

- Separate clean extractions of `release/signaldesk-commodity-aws.zip` into temporary directories, each with its own databases and no development database access: original endpoint results were `/api/system/status` 200, `/api/live/status?compact=1` `OperationalError`, `/api/commodities` 200, `/api/alert-followups` 200. After overlaying corrected local server code into a second clean extraction, all four returned 200. `/api/health` returned 503 in both probes because workers were intentionally not started for this offline test; this is its expected response in that setup. Original code created the equity market and historical databases during this replay; corrected code did not. The included general paper database retained its original hash under corrected code.
- Isolated worker-cycle test invoked gas, crude, context, MCX quote and all configured news collector methods with mocked provider-boundary responses. All expected source attempts were persisted in `commodity.sqlite3`; neither the equity product nor historical equity database was created. No result was labeled a real provider success.
- The standalone `deploy/linux/diagnose-readonly.py` now reports saved intent, effective enabled state, each collector's last loop heartbeat and last persisted attempt, inferred skip reason, next worker/source time, last error category, last success, absolute database path, service-user mode-bit writeability and configuration-presence booleans. It does not output secret values. A heartbeat is explicitly not called an acquisition attempt.
- The deployment health gate now checks `/api/health`, `/api/system/status`, `/api/live/status?compact=1`, `/api/commodities` and `/api/alert-followups`; it requires RUNNING intent, enabled collectors and at least one actual post-start attempt from a due public feed. A status 500 or heartbeat-only service cannot pass. It neither changes operating intent nor fabricates timestamps.

No `product_state` migration is appropriate in commodity-only mode: the table belongs to an excluded equity feature. The required live controls now have an idempotent, versioned `live_schema_migrations` v1 migration that verifies `live_control_audit` and `operating_intent` without changing a saved STOPPED intent. Commodity tables continue to use their existing idempotent initialization. No production schema was changed during this local repair; the v1 control marker would be added only when corrected code is later deployed. Creating an empty equity table here would hide the wrong dependency.

## Still requiring AWS evidence

- Confirm current production `operating_intent`, effective controls, worker error state and source `next_poll_epoch`. The original ZIP has STOPPED intent, but production may have changed since extraction.
- Confirm `.env` key presence, instrument-master presence, actual process-user write permissions and database locations. The enhanced diagnostic reports these without revealing values.
- Confirm current AWS application code identity and whether the older bootstrap or any later update is loaded. The local archive comparison establishes different versions, but does not identify what AWS is currently executing.
- Confirm whether commodity API calls or provider failures occur after an **explicitly authorized** RUNNING intent. No live collection success can be claimed from the offline mocks.
- Linux Python 3.14.4, systemd restart/rollback and the new health gate have not been exercised on AWS.

## Exact read-only production command, when authorized to connect

```powershell
.\tools\aws-diagnose.ps1
```

This transfers only the checksum-verified standalone diagnostic to `/tmp` and runs it read-only. Inspect `execution_diagnosis.saved_intent`, `execution_diagnosis.collector_rows`, `database_dependencies` and `configuration_presence`. It does not deploy or restart the application.

## Offline validation

The focused isolated Python 3.14 suite passed **79 tests** across diagnostics, collector isolation, deployment, commodity, SmartAPI and live-paper modules. A clean bootstrap extraction reproduced the old API failure and checked the corrected API path. The rebuilt code-only archive `release/signaldesk-update.zip` passed its 136-file manifest and SHA-256 check. These results establish local code behaviour, not AWS production recovery. Production remains unmodified. An additional legacy `TestClient` test was not included in this suite because its newer Starlette installation requires the undeclared `httpx2` test dependency; the five requested endpoints were exercised directly through ASGI in the clean-package replay.
