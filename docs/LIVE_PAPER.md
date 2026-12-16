# Live paper research operation

**Latest state:** the user authorized a restart after V1 checks; services were restarted successfully. [V1 daily guide](V1.md) and [actual results](../research/results/current/V1_STATUS.md) supersede stopped-state instructions below. Existing Level 1/2 selections remain: Level 1 paused, Level 2 enabled; Level 3/trading disabled. The phase bar reports actual checkpoints and uncertain timing. Interface/market scope is frozen; core evidence repair and learning feedback are the priority.

## Latest product and desktop controls

The user's latest instruction is **stop**. Keep all services stopped until the user starts them or explicitly requests a start. Read [current product status](../research/results/current/PRODUCT_STATUS.md) for actual counts and coverage.

Double-click `SignalDesk Control.lnk` in the project folder, or run `.venv\Scripts\pythonw.exe SignalDesk.pyw`, for a small Start/Stop control window. Opening it starts no engine. Start resumes existing operational components and informational delivery with retained alert-level preferences; Stop pauses and terminates matched workspace services. Closing the controller leaves the system in its existing state. Errors are displayed; logs remain in `runtime/logs`.

Normal `Start SignalDesk.cmd` / `tools/Start-SignalDesk.ps1` now starts **one backend**, serving the built frontend at **http://127.0.0.1:3000/#market**. A separate Vite process is unnecessary. Use `tools/Start-SignalDesk.ps1 -Development` only for development. `-CheckOnly` starts nothing. Stop now waits for process exit and liveness checks before reporting remaining PIDs; it does not presume every shutdown delay is a permissions failure.

The primary interface shows market/news/calendar/companies/screener/intelligence. Advanced retains Engine, Research and original imported filings. Ten-second UI polling reads retained data; it does not trigger LLM requests or make old quotes fresh. Daily source refresh and two-minute quote batches run only while collectors are enabled. Volume-baseline screening, full-market rankings and complete calendar/fundamental coverage remain incomplete.

## Selective notification policy (latest correction)

Acquisition and source-level extraction do **not** authorize Telegram. `server/news_importance.py` assigns suppress, digest, investigate or deliver with reasons, evidence quality and unknowns. The dashboard shows these alongside retained documents and corrected local previews. Digest means retained for the research view; automatic scheduled digest delivery is not implemented.

Highly selective is the default. Order/revenue thresholds of 20%, 10% and 5% for highly selective, balanced and broad research are notification preferences, not validated forecasts. They require supported order amounts and recent, scope-compatible consolidated annual revenue. Conflicting/future data, unclear issuer share and repeated disclosures defer delivery. Small orders remain in research. The earlier absolute `min_order_cr` setting remains for compatibility but no longer discards small, relatively significant orders. Other event types need their own economic evidence; unknown materiality never qualifies by itself.

Clarifications need original-version comparison; unchanged resubmissions and administrative correspondence are suppressed. Group acquisitions need incremental economics, and penalties need financial/regulatory consequences. Explicit national policy-rate changes can clear a fast systemic-significance gate without claiming company earnings or market reactions. Other indirect hypotheses require source-connected reasoning, completed automated critique, usable financial context and a separate importance decision. These conservative checks are incomplete; they are not a validated automatic financial verifier.

While running, use `tools.live_control --alert-preference highly_selective` (or `balanced`, `broad_research`). Messages use escaped HTML and IST. Pending messages without the new gate are held; sent receipts are preserved. Level 1 and global Telegram delivery were paused during correction. Do not resume legacy noise.

The router evaluates all eight supplied candidates with task-specific bounded diagnostics and persistent cooldowns. Dynamic selection considers qualification, focused/complex task size, observed diagnostic quality, health and estimated local capacity. Configure `scheduling` in `research/model-registry.json` or `SIGNALDESK_MODEL_DAILY_FRACTION`, `SIGNALDESK_MODEL_MINUTE_FRACTION`, `SIGNALDESK_MODEL_TOKEN_FRACTION` (at most 1.0). Current fractions are .95/.8/.85. Margins cover shared-project uncertainty and conservative token estimation, not actual remaining provider quota. Failed submitted requests/interrupted reservations count because provider accounting is unknown; models skipped before reservation consume no local request. The dashboard separates these counts.

References: [Google rate limits](https://ai.google.dev/gemini-api/docs/rate-limits), [Telegram HTML formatting](https://core.telegram.org/bots/api#html-style). Offline previews: `.venv\Scripts\python.exe -m tools.review_live_alerts`. Explicit probes: `tools.model_routing --benchmark --models <IDs> --max-calls 8 --timeout 35 --fresh`; separate financial-scope probes use `--benchmark-financial`. Neither command starts a server or sends Telegram.

The user authorized live paper research on 11 December 2026, then subsequently requested shutdown and Windows double-click start/stop controls. **Current policy: keep all servers and continuous workers stopped until the user launches them or explicitly requests a start.** Predictive delivery and trading remain disabled.

## Local URLs and startup

- Built dashboard and backend: **http://127.0.0.1:3000/#engine**.
- Vite development frontend: **http://127.0.0.1:5173/#engine**, proxying `/api` to port 3000.
- Live state: `http://127.0.0.1:3000/api/live/status`.

On Windows, double-click **Start SignalDesk.cmd** in the main project folder. It opens the dashboard after both services are ready and resumes collectors, research, historical work and informational Telegram delivery. Existing Level 1/2 selections and thresholds are retained. Double-click **Stop SignalDesk.cmd** to pause work and stop services. Closing the browser or launcher does not stop background work. The command files resolve their own folder, so shortcuts work too.

Alternatively, from the project folder in Windows PowerShell:

```powershell
.\tools\Start-SignalDesk.ps1
```

This starts hidden local processes with logs in `runtime/logs`, and records their PIDs in `runtime/live-launch.json` and `runtime/live-process.json`. It checks installed dependencies, built assets and service readiness, resumes the authorized operational components, and cleans up started services on startup failure. It refuses to start over an occupied application port. The backend also serves the built frontend, so Vite is optional for ordinary use. `-OpenDashboard` opens the browser; `-CheckOnly` validates paths and free ports without starting anything.

Equivalent foreground commands, in two terminals:

```powershell
.venv\Scripts\python.exe -m tools.run_live --port 3000
npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

macOS/Linux: `.venv/bin/python -m tools.run_live --port 3000`; the same npm command works. Stop foreground processes with Ctrl+C. `npm run dev` starts only Vite; the backend and its workers require `tools.run_live`. `npm run build` builds assets without starting a service.

## Pause, resume and shutdown

Dashboard controls require the local control token in `runtime/write-token.txt` (or the existing `SIGNALDESK_WRITE_TOKEN` setting). The token is never returned by an API or persisted in browser storage. Paste it into the password field only when changing controls. The CLI reads it privately:

```powershell
.venv\Scripts\python.exe -m tools.live_control --collectors off
.venv\Scripts\python.exe -m tools.live_control --research off
.venv\Scripts\python.exe -m tools.live_control --historical off
.venv\Scripts\python.exe -m tools.live_control --telegram off
.venv\Scripts\python.exe -m tools.live_control --level1 on --level2 off

# Resume the authorized operational components
.venv\Scripts\python.exe -m tools.live_control --collectors on --research on --historical on --telegram on

# Pause all work, then stop this workspace's recorded processes
.\tools\Stop-SignalDesk.ps1
```

Settings persist across restarts. Stopping pauses the components. The Start launcher explicitly resumes collectors, research, historical work and informational Telegram delivery; starting `tools.run_live` directly retains the paused settings until separately resumed. A pause stops new work; an in-flight network request may finish. Shutdown checks recorded and recoverable process commands against this workspace before terminating them, tolerates missing/stale launch records, and can be repeated when already stopped. No unrelated process is stopped.

## Alert levels and thresholds

1. **Official news:** dated official source acquired, supported disclosure category and an original quotation. Deterministic categories include confirmed orders, contract cancellations, acquisition disclosures, financial results and selected RBI policy/regulatory releases. They are source-level information, not independently verified investment conclusions. Ambiguous amounts are omitted. Revenue and order/revenue ratios remain unavailable unless trustworthy compatible evidence exists; current fast delivery does not invent a denominator.
2. **Fundamental intelligence:** source-backed economic hypotheses from the existing qualified model pipeline, with completed financial critique and no flagged unsupported/overstated claims. Explicitly provisional, conditional, with mechanisms and counterarguments. Unavailable model capacity defers the job without blocking Level 1. This level is enabled but was not demonstrated on a new live event while qualified models were quota-blocked.
3. **Predictive intelligence:** hard-disabled in control validation and delivery enqueueing. No calibrated market probability, trade execution or automatic model promotion is enabled.

The connectivity message is a separate labeled test, sent once for this local delivery ledger. It is not counted as a news event. Current settings enable Levels 1 and 2, cap delivery at 20 messages per UTC day including the test, space deliveries by at least 60 seconds, restrict news alerts to the preceding 24 hours, and apply a ₹100 crore floor when an unambiguous order amount is available. Other supported categories do not require an order value.

Configure thresholds without exposing credentials:

```powershell
.venv\Scripts\python.exe -m tools.live_control --min-order-cr 100 --daily-alert-limit 20 --max-alert-age-hours 24 --delivery-spacing-seconds 60 --live-capacity-reserve-fraction 0.25
```

URL/event and document-content deduplication prevent repeated alerts. Definitive Telegram throttling uses the returned retry delay, with bounded attempts. Transport failures and interrupted `sending` records become **delivery unknown**, because the server may have accepted a message before the response was lost. These are retained for inspection instead of automatically sending duplicates. Telegram API reference: [sendMessage and response parameters](https://core.telegram.org/bots/api#sendmessage).

## Worker responsibilities

- **Collectors:** NSE every five minutes, RBI/PIB every fifteen minutes; persistent source checkpoints and exponential failure backoff. Acquisition does not depend on model availability. Raw feed bytes, source links and publication/acquisition assertions are retained. Undated PIB items are quarantined, not assigned collection time as publication time. No BSE connector or general search capability is implied.
- **Fast worker:** one official document at a time, source-preserving extraction and conservative factual eligibility. All collected items, administrative exclusions and abstentions remain in the ledger. Document failures retry at bounded intervals.
- **Research worker:** durable queue through the existing multi-model router, company evidence, economic analysis, critique and historical candidate retrieval. Models must remain task-qualified. The router protects a configurable share of daily capacity from bulk/research callers while live operation is healthy. Provider free limits and the existing conservative daily safety limits still apply; remaining quota is a local estimate only.
- **Delivery worker:** independently configured Level 1/2 outbox, daily cap, spacing, receipt logging and restart-safe deduplication. No predictive messages or trades.
- **Maintenance:** checks prospective observations every thirty minutes. For identified pending companies it requests fresh read-only SmartAPI daily and five-minute data using the previously working v2 endpoint, retains source responses, and evaluates only completed post-freeze windows. Missing identities, prices, session gaps, corporate actions and sector benchmarks remain explicit. This live broker path is pending a real eligible company task; no new successful broker acquisition is claimed merely because the code exists.
- **Historical work:** hourly rotation over underrepresented Skipper, Transrail, Bajel, Techno Electric and IRCON official indexes, with bounded document acquisition and eligibility review. Already retained documents are skipped. A separate research environment refreshes eligibility at most daily after a new document. Experimental refitting occurs only when new eligible records appear. No independent approvals or model promotion are generated automatically.

## State and scientific limits

`runtime/live-paper.sqlite3` holds incoming source links, controls, persistent jobs, the alert outbox and delivery receipts. The existing `runtime/historical/epc.sqlite3` retains source evidence, immutable assessments and separate future observation tasks. OS locking permits one live-service owner. Unfinished work is recovered after restart; sent or uncertain Telegram messages are not blindly resent.

Fast news observations, where a listed company identity is established, are explicitly **official-news observations without a fundamental hypothesis**. They do not become predictions or independently verified labels. Unknown or unlisted entities are not assigned guessed stock symbols. Market returns are observational, unadjusted and provisional; no causality or executable performance is inferred.

Both original 35-event and expanded 40-event studies remain preserved. New eligibility outputs live in `research/results/live-learning/`; new experimental refits are versioned there. The underlying complete cohort remains two-company concentrated unless new eligible records actually resolve that limitation. A refreshed index or downloaded document is not an additional complete training row. Independent labels remain zero until genuine review occurs.

The dashboard uses the existing layout, with live news, filters/paging, source/worker status, research jobs, model-capacity estimates, evidence, delivery receipts and learner/observation status. Earlier market-data collection is labeled separately; it is not the live worker's heartbeat. The application must remain running and the computer awake for continuous work; no Windows service, automatic login startup, paid search or external hosting was installed.
