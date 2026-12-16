# First paper pipeline

Run the original demo with the README commands. For the separate, clearly fictional pipeline demonstration:

```powershell
.\.venv\Scripts\python.exe -m tools.paper_demo
```

On macOS/Linux use `.venv/bin/python -m tools.paper_demo`. Open <http://127.0.0.1:3001>. The runner starts a local server, generates a private in-memory write token, and imports a deterministic evidence bundle through `POST /api/paper/import`. It creates `signaldesk-paper-fixture.sqlite3`; reruns reuse the same event and outcomes. Stop with Ctrl+C.

The detail screen's **Filing to outcome** section shows both evidence excerpts, source-text hashes, seven horizon jobs, and the entry/exit prices for the measured horizon. The synthetic result is:

| Stock | Market | Sector | Excess | After 20 bps estimated costs |
| --- | --- | --- | --- | --- |
| 100 → 104 (+4%) | 200 → 202 (+1%) | 300 → 306 (+2%) | +2.5 percentage points | +2.3 percentage points |

Only one five-minute bar is supplied. All longer horizons remain pending, and the filing's alert remains suppressed. Fixture URLs are illustrative and are never fetched. The fixture calendar is synthetic, not an NSE holiday calendar. Fixture and real database modes cannot be interchanged, and synthetic prices cannot enter a real pipeline run.

## Import a permitted real filing

Start a separate real paper workspace in PowerShell:

```powershell
$env:SIGNALDESK_DEMO = '0'
$env:SIGNALDESK_PAPER_FIXTURES = '0'
$env:SIGNALDESK_WRITE_TOKEN = '<private random value>'
$env:SIGNALDESK_DB = Join-Path $PWD 'signaldesk.sqlite3'
.\.venv\Scripts\python.exe -m uvicorn server.app:app --host 127.0.0.1 --port 3002
```

macOS/Linux equivalent:

```sh
export SIGNALDESK_DEMO=0 SIGNALDESK_PAPER_FIXTURES=0
export SIGNALDESK_WRITE_TOKEN='<private random value>'
export SIGNALDESK_DB="$PWD/signaldesk.sqlite3"
.venv/bin/python -m uvicorn server.app:app --host 127.0.0.1 --port 3002
```

Use a second terminal with the same write token for imports and measurement. The request schema is at <http://127.0.0.1:3002/docs>. Generate an editable **fictional schema example** locally:

```powershell
.\.venv\Scripts\python.exe -c "import json; from pathlib import Path; from tools.paper_fixture import bundle; Path('runtime').mkdir(exist_ok=True); Path('runtime/example-paper.json').write_text(json.dumps(bundle(), indent=2), encoding='utf-8')"
```

Replace every fictional field with reviewed real evidence before importing a real event. In particular:

- Set `evidence.mode` to `real`; supply a reference to your permitted source/agreement. Use canonical exchange/source ID and the actual exchange publication timestamp, with timezone.
- Supply saved filing text and annual-report text, their official exchange URLs/references, actual publication/retrieval times, and verbatim excerpts. The first amount parser handles **one explicit INR/Rs/₹ crore amount per excerpt**. It rejects mismatches. Lakh/FX conversion, PDF/OCR extraction, tax/JV allocation and automatic semantic verification are not implemented.
- A reviewer must verify issuer identity, confirmed win versus cancellation, amount basis, execution period, annual revenue from operations, fiscal period and standalone/consolidated basis. Set the event's verification flags only after that review. URL checks and number matching alone do not establish authenticity or financial meaning. `priced_in` can remain unknown; all such filings are still measured.
- Annual revenue publication must precede event publication. Retrieval and review timestamps must reflect actual availability, not reconstructed historic dates. Use the most recent annual financials that were available then; the adapter checks supplied chronology but does not discover annual reports.
- Supply an explicitly reviewed exchange calendar with complete coverage and every actual session, including holidays/special sessions. Do not generate a real calendar using weekday assumptions. Include at least 60 sessions after the entry session if you want all daily horizons scheduled. Calendar coverage cannot currently be extended on an existing run; prepare it before import.
- Supply exact stock, market and sector symbols/tokens and their exchange. The first adapter requires three distinct instruments on the same exchange. Use `provider: smartapi` for every series. Empty candle lists and `adjustment: unknown` are valid and leave measurements pending. Do not copy the fixture's adjustment attestation. Review adjustment status/source/reviewer and the full covered time window separately for each series.

Import the completed bundle through the local authenticated API:

```powershell
.\.venv\Scripts\python.exe -m tools.import_paper --bundle runtime/real-paper.json --url http://127.0.0.1:3002
```

The returned `id` identifies the event. Open the real workspace's event explorer to inspect the saved evidence. `GET /api/paper/{id}` returns the saved input, provenance and jobs. The existing normalized-event and precomputed-return APIs remain available for other real-data imports; pipeline-owned outcomes must use the price measurement endpoint.

## SmartAPI checks and collection

Use an existing private credential file or shell environment. Only Angel credential names are loaded by the connector; Telegram settings in the same file are ignored. Nothing automatically loads `.env` on server startup.

```powershell
.\.venv\Scripts\python.exe -m tools.check_access --env-file 'C:\path\to\private\.env' --day 2026-12-07
```

This performs read-only login, exact master resolution, and five-minute/daily checks for RVNL and the two selected benchmarks. It writes sanitized observations to `runtime/access-check.json`. It sends no orders or messages.

Collect actual five-minute bars for an imported **real** run, retaining the adjustment declarations already reviewed in its evidence:

```powershell
.\.venv\Scripts\python.exe -m tools.measure_smartapi --env-file 'C:\path\to\private\.env' --url http://127.0.0.1:3002 --event-id 1 --from '2026-12-07T09:15:00+05:30' --to '2026-12-07T15:30:00+05:30'
```

Choose a range covering the entry and due horizons from that run, not these example timestamps. Include all bars required for already completed horizons when rerunning. The collector splits long ranges into 99-day requests, verifies the current exact symbol/token mapping, validates OHLCV and closed bars, and submits prices through `POST /api/paper/{id}/measure`. Historical symbol changes require explicit identity review; a current master is not a historical universe.

`POST /api/paper/{id}/measure` can also accept a fully reviewed `Prices` payload directly, including a newly verified adjustment source/window. Completed values remain immutable; price corrections return 409 for explicit human reconciliation. Each accepted raw batch is retained by hash. Identical values preserve their first provenance even when downloaded again. No background scheduler is installed yet: jobs persist once and this collector/manual endpoint is rerun to fill due measurements.

## Measurement conventions and limits

Entry is the next full five-minute bar after `max(publication, fact review) + execution delay`. Fact review must follow document retrieval. After-close/weekend/holiday entry moves to the next session in the supplied calendar. The first implementation therefore measures an executable paper path after information is available, rather than assuming instant extraction at disclosure time.

Intraday horizons count 1/3/12 complete trading bars. Daily horizons end at the close of the Nth trading session **after the entry session**. Stock and both benchmarks use the same entry open, exit close, and complete intervening five-minute grid. Missing bars, unclosed horizons, unknown adjustments, insufficient adjustment-window coverage and zero-volume stock bars remain pending. There is no forward fill. Indices may have zero volume.

Excess return is stock minus the mean of market and sector returns. Estimated cost is subtracted from that long-stock excess return; it is not a short-sale profit calculation for cancellations. Costs are an input estimate, not a calibrated spread/impact model. Total-return dividends, intrabar execution, actual slippage, price-limit queues and full liquidity/survivorship controls remain future work.

Outcome end time, upstream retrieval time, local availability and event ingestion time are recorded separately. Historical comparables now also require event and outcome **local availability** before publication. Existing databases receive a conservative availability migration at first new-code startup; past availability is not invented. Late backfills consequently do not populate earlier historical snapshots. A dedicated historical replay with verified point-in-time information sets is still required before training. Stored snapshots are not automatically rebuilt.

## Validation

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
npm.cmd run build
```

The API tests cover the complete stored path, authentication, duplicates/conflicts, data isolation, evidence checks, review latency, session scheduling, missing/invalid prices, adjustment and liquidity gates, immutable measurements, and late-data leakage. Read-only connector/collector tests use mocks; the separately retained access reports came from actual authenticated requests. `tools.smoke_ui` is an optional headless Playwright check for the running demo on 3000 and fixture on 3001; install Playwright separately. It uses installed Edge on Windows and Playwright Chromium elsewhere.
