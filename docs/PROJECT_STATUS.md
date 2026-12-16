# SignalDesk: implementation and processing guide

The current research implementation is described in [FUNDAMENTAL_RESEARCH.md](FUNDAMENTAL_RESEARCH.md) and shown at `http://127.0.0.1:3000/#research`. The sections below document the earlier interface work as of 8 December 2026. Open the live **Project guide** at `http://127.0.0.1:3000/#project` for the same explanation with current collection counts. Source availability and counts change as collection runs; a connection failure is displayed with its retry time.

## This interface update

The second and third supplied references informed the pale ambient background, floating navigation, rounded surfaces and teal, lavender, pink and blue gradient cards. The research overview uses actual engine counts, not illustrative performance numbers.

- Light and dark palettes cover every screen, tables, inputs, dialogs and both SVG and Canvas charts. The Sun/Moon switch remembers its setting in local storage, applies before React starts to avoid a theme flash, and synchronizes across tabs. Light is the initial default.
- The engine has a new coverage overview, an abstract SVG bloom, a verified-label progress bar and cards for leads, saved documents and verified outcomes. The coverage arrow scrolls to market history.
- Motion includes staggered card entrances, an animated bloom and wave, pointer highlights, chart drawing, count transitions when values change and switch/hover feedback. Reduced-motion settings disable animation and smooth scrolling.
- Desktop navigation floats above the workspace. Tablet/mobile navigation uses a drawer; cards rearrange and wide tables scroll within their panels.
- A Project guide screen explains capabilities, stack, processing order and outstanding work. No new forecasting capability is implied by the design.

## What already works

| Capability | Current implementation |
| --- | --- |
| Research UI | Event explorer, order/revenue materiality, point-in-time comparable snapshots, peer context, seven-horizon outcomes, rule simulator and paper Telegram previews. Fictional examples are isolated from the real engine. |
| Live collection | Read-only SmartAPI authentication, exact instrument mapping and closed OHLCV candles; NSE announcement RSS; media RSS leads; linked official PDF downloads and a local document inbox. |
| Reliability and evidence | Original artifacts, hashes, source/first-seen timestamps, SQLite checkpoints, price revisions, single collector lock, heartbeat and persistent source backoff. |
| Extraction | PDF page text, amount/currency/unit and execution-period candidates, company-role checks and explicit review tasks. Extracted candidates are not verified financial facts. |
| Reactions | Raw 5m/15m/1h diagnostics from cached prices. Reviewed paper events can produce benchmark-adjusted outcomes when their identities, calendar, price adjustments and bars pass validation. Raw diagnostics never enter the learner. |
| Learning baseline | Custom logistic fitting plus a separate calibrator, chronological partitions, label purging, constant-rate comparison, Brier scores and reliability bins. Requires 120 verified real 1D labels over at least 20 acquisition days and adequate class coverage. Fitted candidates require independent validation; predictions remain off. |
| Telegram | Bot/destination access checks and local previews. Delivery remains in paper mode. No messages or trades are sent by the engine. |

The configured infrastructure universe has ten stocks plus Nifty 50 and Nifty Infrastructure. See [ENGINE.md](ENGINE.md) for actual symbols and source conventions. Accumulated candles and leads demonstrate acquisition, not a validated prediction model. At this update, the real workspace has no verified outcomes, so learning is waiting for reviewed labels.

## Technology stack

| Layer | Technology | Role |
| --- | --- | --- |
| Frontend | React 19, JavaScript/JSX | Stateful routes, filters, forms, dialogs and live polling |
| Build and visuals | Vite 7, CSS variables, Lucide, SVG, Canvas, local fonts | Bundled UI, persistent themes, gradients, charts and motion; no animation library |
| Backend | Python, FastAPI, Pydantic, Uvicorn | API validation, read endpoints, authenticated writes and frontend serving |
| Persistence | SQLite with WAL | Research records, evidence, candles, jobs, checkpoints, revisions and readiness |
| Worker | Python background thread and local process lock | Periodic collection, backoff and resumable ingestion |
| Sources and extraction | Angel SmartAPI, RSS XML, pypdf, regular expressions | Market history, source records and candidate financial facts |
| Learning | Custom Python logistic baseline and calibration | Gated supervised learning and chronological evaluation |
| Verification | Python unittest, optional Playwright browser scripts | Isolated backend regression tests and browser interaction checks |

## Chronological processing

1. `tools.run_engine` loads `.env`, selects the real SQLite workspace, establishes a private write token and starts FastAPI plus the single acquisition worker.
2. Each cycle reads media RSS and official NSE RSS, retaining source identity, original content and publication/receipt times.
3. The worker downloads allowlisted official filing PDFs and processes the document inbox. Page text and financial candidates are saved; incomplete or ambiguous evidence is flagged.
4. SmartAPI authentication/instrument resolution is established or refreshed as needed. Closed stock and benchmark candles are validated and stored, resuming from checkpoints.
5. Financial and measurement context must be reviewed/imported before a lead becomes a verified paper event. This is a required human/evidence step outside automatic acquisition: canonical identity, contract terms, revenue available at publication, calendar and action coverage must be supplied. Materiality and comparable rules can then run.
6. Existing reviewed paper events are measured from complete aligned prices. Separately, unverified source-timestamp intraday diagnostics are updated. Excess return is stock return minus the average market and sector return over the same horizon. The seven reviewed horizons are 5m, 15m, 1h, 1D, 5D, 20D and 60D.
7. The learner checks eligible verified real 1D labels. Once data gates pass, acquisition days split chronologically into 60% training, 20% calibration and 20% testing; unavailable labels are purged at boundaries. A candidate remains unavailable for deployed predictions.
8. The worker checks Telegram access once, records its heartbeat and waits for the next cycle, normally five minutes. Failures use source backoff. The dashboard refreshes engine state every eight seconds. Restarting resumes persisted collection.

See [PAPER_PIPELINE.md](PAPER_PIPELINE.md) for the reviewed event import contract and measurement conventions, and [DATA_ACCESS.md](DATA_ACCESS.md) for account/source verification.

## Still missing or awaiting validation

- Automatic, evidence-backed point-in-time revenue, margins, debt, order book, execution capacity, peer context and market expectations.
- OCR for scanned filings and deeper semantic extraction. No FinBERT or LLM extraction is integrated.
- Licensed BSE ingestion, full exchange calendars, corporate-action/dividend adjustment verification, source corrections and cross-exchange canonicalization.
- Enough verified real outcomes; full historical replay, survivorship controls, liquidity/slippage modeling and independent validation before prediction deployment.
- Production model promotion, LightGBM/CatBoost and vector memory. The implemented baseline should not be presented as these systems.
- Explicitly enabled Telegram sends, delivery deduplication, broader operational monitoring and an optional OS startup service. Collection currently requires the computer and process to stay running.

## Reproduce UI verification

Build with `npm run build`. With the real engine on port 3000 and the separate paper fixture (`python -m tools.paper_demo`) on port 3001, run:

```powershell
python -m tools.smoke_engine
python -m tools.smoke_theme
```

Playwright is an optional separate installation. Windows scripts use installed Edge; other platforms require Playwright Chromium. The theme check exercises reload persistence, cross-tab synchronization, keyboard activation, all six routes, dialogs, reduced motion, honest empty comparable charts and paper previews, and widths from 320 to 1440 pixels. Optionally pass `--demo http://127.0.0.1:3002` when a separate populated eight-event demo is running to also check Canvas redraw after a theme change. Screenshots are written to `runtime/ui-check`.
