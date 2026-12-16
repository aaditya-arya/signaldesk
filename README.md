# SignalDesk

**Latest operating state (11 December 2026):** the user authorized restarting the running instance after checks. SignalDesk is running on port 3000 with existing informational alert settings; Level 1 remains paused, Level 2 enabled, predictions/trading disabled. Use the controller to stop/start it. See [V1 operating guide](docs/V1.md) and [actual V1 correction results](research/results/current/V1_STATUS.md). `npm run dev` starts only Vite (port 5173); `.venv\Scripts\python.exe -m tools.run_live` starts the backend and live workers on port 3000. `npm run build` starts no service.

## Windows double-click controls

**Latest workspace:** [market product status and actual data](research/results/current/PRODUCT_STATUS.md). Six primary sections now connect market observations, collected news, official schedules, broad company search, screening and intelligence. The 12-company EPC study remains a separate research cohort.

**Preferred desktop control:** double-click **SignalDesk Control.lnk**, or run `.venv\Scripts\pythonw.exe SignalDesk.pyw`. Opening it starts no services; use its **Start system** and **Stop system** buttons. Normal startup now runs one backend serving the built website. Vite is only added with `tools/Start-SignalDesk.ps1 -Development`.

**Notification correction:** Level 1 is paused while previous noisy alerts are reviewed. [Current correction results](research/results/current/INTELLIGENCE_CORRECTION.md) and [the eight-alert review](research/results/current/ALERT_REVIEW.md) describe selective importance gates, corrected previews and routing. Starting preserves your Level 1/2 selections. Official acquisition alone no longer qualifies a Telegram alert.

After the initial setup below, use these files in this folder:

- **[Start SignalDesk.cmd](<Start SignalDesk.cmd>)** starts the backend with the built frontend, collectors, research and historical workers; resumes informational Telegram delivery using your existing Level 1/2 selections; and opens the dashboard. Model quota limits still apply. Predictions and trading stay disabled.
- **[Stop SignalDesk.cmd](<Stop SignalDesk.cmd>)** pauses work and stops this workspace's services. Saved data, queues and delivery receipts are retained. It is safe to use again when already stopped.

Closing the browser or launcher window does not stop the background system. Use the Stop file. No administrator access or Python file association is needed. Startup errors stay visible; service logs are in `runtime/logs`.

Live inference tries task-qualified models with `GEMINI_API_KEY`, then `2nd_GEMINI_API`, then `premium_api_key` when its project is confirmed as Free, and finally `GROQ_API_KEY` or `groq_api`. Adding the third key by itself leaves its generation route inactive. If its Gemini API project is on the Free tier, set `SIGNALDESK_PREMIUM_FREE_PROJECT=1` in the local `.env`. Paid models require a separate usage decision. Credential status and model availability appear at `/api/live/status`. The model catalog and the rate limit dashboard answer different questions. Google applies quotas by project. [Google API pricing](https://aistudio.google.com/docs/pricing) · [Google API rate limits](https://aistudio.google.com/docs/rate-limits)

A fallback reuses the same source pages, publication times, financial inputs and instructions. Each attempt records the same evidence fingerprint and its own provider, credential slot and validation result. Provider-specific JSON formatting and the Groq filing citation index preserve the original evidence. Schema, citation and financial checks still apply before a result can be used.

[Commodity intelligence](commodity.md) covers the natural gas storage collector, release timing and the roadmap for weather revisions, crude oil, gold and silver.

A financial intelligence research workspace for Indian equities. It aims to connect real-world developments to business exposure, comparable histories and measured outcomes. Order announcements are the initial research case. The original demo includes eight fictional NSE and BSE filings and Telegram alert previews.

Read [the point-by-point project journey](PROJECT_JOURNEY.md) for where SignalDesk started, the changes made, the current real results and what remains incomplete (snapshot: 11 December 2026).

The interface now includes persistent light/dark themes, colorful research panels, fluid motion and responsive navigation. Open **Project guide** in the app, or read [implementation status, technology stack and processing order](docs/PROJECT_STATUS.md), for what works and what remains to be built.

## Historical Learning and Financial Intelligence

Latest: [paired historical and prospective research results](research/results/current/RESEARCH_PROGRESS.md). The expanded experimental cohort has 40 records in a separate artifact directory; the original 35-record study remains frozen. A bounded fresh-source screening collected 60 feed items / 57 distinct links but has not yet completed a prospective company hypothesis. See the report for actual failures, model usage and offline reproduction. No server or continuous collector is started by the reporting commands.

The [bounded paper-research pass](docs/PAPER_RESEARCH.md) checks financial freshness, queues pre-cutoff disclosure refreshes and prepares local previews. `.venv\Scripts\python.exe -m tools.paper_research` runs offline; `--acquire --max-requests 6` explicitly requests bounded runtime official-source acquisition. It starts no server or collector. General unattended company-discovery search and predictive validation remain incomplete.

The [runtime Gemini study](research/results/current/AUTONOMOUS_BUSINESS.md) now includes completed Gemini 3.6 economic reasoning and financial-critique executions for three real cases, separate from the earlier manually seeded graph. Agent-assisted active research discovers companies beyond the original universe. Earlier official developments, observed benchmark-adjusted outcomes, source evidence, criticism and quota failures are retained; correct economics and predictive skill remain unvalidated. [Implementation, bounded commands and limitations](docs/AUTONOMOUS_BUSINESS.md) describe the free-tier workflow. Replay cycles offline with `.venv\Scripts\python.exe -m tools.complete_intelligence_cycles`. Results appear in Research > Business knowledge; reading the interface makes no inference requests and starts nothing.

The initial [business-knowledge demonstration](research/results/current/BUSINESS_KNOWLEDGE.md) adds sourced SQLite relationships and event-first company discovery. Research > Business knowledge shows a real historical government-policy report, business connections, conditional economic hypotheses and explicit gaps. Replay offline with `.\.venv\Scripts\python.exe -m tools.build_business_knowledge`. The broader trade/competition/subsidiary vision remains largely untested; current paper previews have no calibrated probability and cannot deliver alerts or place trades.

Small-sample experimental learning now runs separately from the validated predictive track. Offline command: `.\.venv-research\Scripts\python.exe -m tools.run_fundamental_research`. Read [experimental results](research/results/current/EXPERIMENTS.md), [the protocol](research/experimental-protocol.json) and [research documentation](docs/FUNDAMENTAL_RESEARCH.md). Research > Experimental learning shows evidence tiers, descriptive hypotheses, actual simple logistic fits, chronological/company holdouts and an explicitly uncalibrated reliability diagnostic. Provisional experiments cannot enable Telegram predictions or trading; the 120-label validated-track gate remains intact.

The active phase is multi-company fundamental research. Open **http://127.0.0.1:3000/#research** to inspect real filings, financial context, cross-company memory, fresh acquisition diagnostics and explicit model blockers. Read [the current results](research/results/current/REPORT.md), [reproduction and review workflow](docs/FUNDAMENTAL_RESEARCH.md) and [VISION.md](VISION.md).

The former KEC-only pilot is archived under `research/archive/`. Provisional historical outcomes are distinct from independently reviewed training labels. CatBoost and LightGBM are installed in the Python 3.11 research environment; a pinned pretrained semantic encoder runs locally. No validated market-reaction probabilities or model performance are claimed while eligibility remains blocked. External delivery and trading remain paper-only.

Phase 4 prioritizes verification of existing records. The research view now includes official NSE corroboration, scoped quarterly financial candidates, subsequent business quarters and separate confidence assessments. Financial statements can be independently reviewed before market outcomes through `tools.review_research fact-template` / `fact-submit`; see the workflow guide. Source agreement alone never becomes an independently reviewed training label.

## Run the real-data engine with your .env

After the dependency installation and frontend build below, place your private Angel/Telegram configuration in `.env` and run:

```powershell
.\.venv\Scripts\python.exe -m tools.run_engine
```

macOS/Linux: `.venv/bin/python -m tools.run_engine`. Open `http://127.0.0.1:3000/#engine`. This continuously collects actual SmartAPI history, official NSE RSS disclosures, media leads and linked filing PDFs in a separate real-data workspace. It checks the Telegram connection and keeps delivery in paper mode. [Engine operation and limits](docs/ENGINE.md) explains the initial universe, review gates, outcome collection and chronological learning baseline. Stop any existing server on port 3000 first, or use `--port 3002`.

## Run the demo

Install Node.js 22.12+ (or Node.js 24 LTS) and Python 3.10+. Extract the source ZIP and open a terminal in the extracted `signaldesk` folder, where `package.json` and this file are located.

### macOS and Linux

```sh
npm ci
npm run build
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn server.app:app --host 127.0.0.1 --port 3000
```

### Windows PowerShell

```powershell
npm.cmd ci
npm.cmd run build
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn server.app:app --host 127.0.0.1 --port 3000
```

Open `http://127.0.0.1:3000/#imported` and keep the terminal running. The first demo start creates a separate SQLite database with eight fictional filings. The demo needs no API credentials. The six primary product pages read retained real-data coverage when available; the original illustrative demo is under Advanced > Imported filings. Open `http://127.0.0.1:3000/docs` for the API schema.

If port 3000 is busy, choose a free port in the Uvicorn command and open that port in the browser. For frontend development with hot reload, run `npm run dev` alongside the API on port 3000.

Give your coding agent this folder and [AGENT_HANDOFF.md](AGENT_HANDOFF.md) when you are ready to connect real data.

## Paper pipeline and verified data access

The first paper pipeline now accepts reviewed, locally saved official filing text, retains source evidence, schedules horizon jobs, and calculates outcomes from aligned stock/market/sector candles. A read-only SmartAPI collector is included. [Data access verification](docs/DATA_ACCESS.md) records the successful account checks and remaining exchange-source and adjustment blockers.

After building the frontend and installing the backend dependencies, run the isolated fictional pipeline example:

```powershell
.\.venv\Scripts\python.exe -m tools.paper_demo
```

On macOS/Linux, use `.venv/bin/python -m tools.paper_demo`. Open `http://127.0.0.1:3001` and review **Filing to outcome**. This uses its own fixture database and keeps all alerts in paper mode. See [the paper pipeline guide](docs/PAPER_PIPELINE.md) for real evidence imports, SmartAPI collection, measurement conventions, and tests.

## Import your own data

Set `SIGNALDESK_DEMO=0` and provide a private `SIGNALDESK_WRITE_TOKEN` when starting the server. The real-data workspace starts empty in a separate SQLite database. Set `SIGNALDESK_DB` to customize the storage path. Authorize writes with the `Authorization: Bearer <token>` request header.

| Endpoint | Payload |
| --- | --- |
| `POST /api/events` | Normalized exchange filing, including a stable source ID, timezone-aware publication timestamp, order value in crore, and the annual revenue figure available at publication. Include the source URL for verified filings. |
| `PUT /api/events/{id}/outcomes` | Horizon (`5m`, `15m`, `1h`, `1D`, `5D`, `20D`, or `60D`), measurement timestamp, and aligned stock, market, and sector returns in percentage points. |
| `POST /api/simulate` | Order value, annual revenue, comparable count, directional reaction count, and optional verification flags and thresholds. |

Retries using the same exchange and source ID or the same event and horizon are idempotent. For cross-exchange disclosures of the same corporate event, select a canonical filing before import. Use the exchange's trading calendar and corporate-action-adjusted prices when preparing outcome measurements.

## How the MVP scores filings

- Materiality is the order value divided by annual revenue. The default filter requires at least 15%.
- A real filing takes a snapshot of verified events in the same sector and contract category, with materiality between half and twice the subject filing's. Only outcomes observed before the publication time enter the snapshot.
- Excess return is stock return minus the equal-weight market and sector return. A win counts a positive excess return as a directional success. A cancellation counts a negative excess return.
- By default, the alert rule requires at least 25 comparable next-day outcomes and a 95% Wilson lower bound of at least 75%. Filing authenticity, verified facts, contract status, and market expectations also affect eligibility.
- Captured outcomes become available to later filings. Existing filing snapshots stay fixed.

The app accepts normalized data and reviewed paper evidence through the API. The continuous engine collects SmartAPI candles, official NSE RSS disclosures, media leads and linked PDFs, and extracts text candidates. Reviewed paper outcomes can be updated from its cache. A chronological supervised/calibration baseline is gated on sufficient verified real labels; no validated prediction is claimed. OCR, a licensed BSE feed, independent price-adjustment verification, complete historical replay, and Telegram delivery remain future work. The Telegram preview can be copied from the event's alert assessment.
