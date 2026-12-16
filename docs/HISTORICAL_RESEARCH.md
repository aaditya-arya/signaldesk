# Historical Learning and Financial Intelligence

Research step dated 9 December 2026. The product direction is recorded in [VISION.md](../VISION.md); append future substantive vision instructions there. This step changes acquisition/research/backend code, not the frontend.

## Actual result

Read [the generated pilot report](../research/archive/pilot-2026-12-09/REPORT.md), [machine-readable evaluation](../research/archive/pilot-2026-12-09/evaluation.json), [event-level CSV](../research/archive/pilot-2026-12-09/events.csv), [complete evidence/feature snapshots](../research/archive/pilot-2026-12-09/snapshots.json) and [one real filing trace](../research/archive/pilot-2026-12-09/example-trace.json).

The report starts with the user's requested scorecard, also available as [scorecard.json](../research/archive/pilot-2026-12-09/scorecard.json). It distinguishes verified facts/events/labels from provisional records, and retains unavailable model metrics as null. Daily price observations provide reaction labels and the requested recent-rally feature; there is no candlestick-pattern analysis. The fundamental inputs are revenue, debt, margins, order book and the announcement facts.

- 18 real calendar-2025 order-win candidates from KEC's official exchange-submission archive; all matching records were selected, without examining returns.
- 18 official submission PDFs, six issuer financial releases and an independently hosted NSE copy of the January filing. The issuer and NSE copies of that filing have identical SHA-256 hashes.
- 16 extracted financial facts with distinct reporting periods, historical asserted public dates, actual collection times, basis, source hashes and excerpts.
- 1,485 actual cached SmartAPI daily bars: 495 each for KEC-EQ, Nifty 50 and Nifty Infrastructure. Original provider response artifacts are retained. The source workspace is opened read-only and must be marked `production`.
- Four official NSE daily price/index reports corroborate 26 OHLC/stock-volume fields on 27 and 28 January 2025. All 26 match the broker cache. This is a spot check, not full data or adjustment verification.
- 17 provisional reactions at each of 1D, 5D, 20D and 60D; one overwritten PDF link is withheld. No intraday outcome backfill is claimed.
- **Zero eligible training labels. No classifier was fitted. Accuracy, calibrated confidence, Brier scores and strategy performance remain undefined.** The figures [calibration.png](../research/archive/pilot-2026-12-09/calibration.png) and [confidence-thresholds.png](../research/archive/pilot-2026-12-09/confidence-thresholds.png) explicitly record that absence; they are not empirical calibration curves. [provisional-reactions.png](../research/archive/pilot-2026-12-09/provisional-reactions.png) shows actual descriptive observations, with their limitations.

Fresh historical acquisition on 9 December was blocked: the v1 candle request returned HTTP 403. An attempt using the documented v2 host also returned HTTP 403, but its failing request stage was not retained. Authentication and candle requests were bounded and read-only; no further retry loop or alternative paid provider was used. The research therefore reuses previously retained real market observations. No fresh broker download is claimed.

## Concrete source defects discovered

1. Archive record 442 is labeled 14 October 2025 and Rs. 1,064 crore. Its generic `PressRelease.pdf` URL now serves a 24 October 2026 announcement with a different amount. The mismatch is flagged and its reactions stay pending.
2. Record 460 is dated 15 December 2025 in the index but 12 December in the PDF. Both dates are retained; provisional measurement uses the conservative later date. It cannot establish an immediate announcement reaction.
3. The press-release Orders listing omitted January records present in the exchange-submission archive. This is why the latter supplies this pilot's candidate cohort. Neither establishes completeness beyond the captured issuer archive.
4. The earliest event lacks a full 20-session pre-event window in the retained cache. Its rally/liquidity inputs remain missing.
5. Financial HTML interleaves quarterly and annual cells. Annual FY25 EBITDA margin is 7.0%, not the 7.8% Q4 figure. The parser now preserves table-column context and distinguishes consolidated from standalone statements. These remain candidates requiring independent review.

## Data and code flow

`tools.historical_backfill acquire` downloads a bounded set of public official documents, retains original bytes and issuer index metadata, and writes a source manifest. It never calls undocumented exchange web APIs or attempts to bypass the broker's 403 responses.

`import-cache` copies the selected real broker history into a separate research SQLite database, retaining original provider collection timestamps, instrument tokens and raw response hashes. `verify-cache` acquires the small explicit set of official NSE reference reports. `build` is network-free: it checks content hashes, extracts PDF facts, joins financial information, engineers interactions, computes daily diagnostics and freezes an immutable build.

The reporting command runs mechanical leakage checks and sample/quality gates. It writes JSON, CSV, Markdown and static Matplotlib figures. Source, protocol, implementation and snapshot hashes identify the inputs. Reports are not stored as live outcomes, and `server/learning.py` was not relaxed to admit backfilled data to operational training.

Storage is in `runtime/historical/research.sqlite3`. The primary tables are `research_artifacts`, `research_receipts`, `research_sources`, `research_facts`, `research_events`, `research_prices`, `research_builds`, `research_snapshots` and `research_runs`. Original artifacts and builds are retained across reruns; counts in a specific report describe its pinned input cohort, while database totals can grow as versions accumulate.

## Point-in-time convention

Historical public availability is separate from acquisition/reconstruction time. An issuer date is an assertion, not independently verified exchange dissemination. The earliest possible issuer/PDF day is the financial/pre-rally information cutoff; the conservative end of the latest date drives provisional entry. Same-day financial releases are excluded when order timing is unknown. CMS creation times, PDF filenames and digital-signature times are not substituted for exchange dissemination timestamps.

For each metric independently, select the latest reporting period and release version available before that cutoff. Annual revenue and annual EBITDA margin remain separate from more recent quarterly net debt and order book. Newer releases' prior-year comparative columns do not become original older-year facts. Standalone financials cannot replace consolidated figures. Age and missing-input gates remain explicit.

The four hypothetical debt/rally scenarios in VISION.md are not observations or labels. Features include order/revenue, net debt including acceptances/revenue, annual EBITDA margin, order book excluding L1/revenue, pre-announcement 20-session return and explicit two- and three-way interactions. Debt is not silently redefined as debt/equity; backlog is not proof of capacity. `priced_in` and forecast probability remain unknown.

## Outcomes and historical memory

The daily protocol enters at the first cached session open after the conservative issuer/PDF date. 1D exits at the close of the next session after entry; 5D, 20D and 60D use the corresponding subsequent-session offsets. These match the original paper pipeline's daily offset convention. They do not measure same-session reactions. All sessions present in any instrument leg must be accounted for; missing or zero-volume stock bars stay pending.

Excess return is stock return minus the mean market and sector return. It is a relative research measure, not automatically the return of a tradable portfolio. Unhedged stock profit and cost scenarios are treated separately. Unknown calendar/price-action coverage prevents verified labels even when raw measurements can be calculated.

Historical matching enforces industry/event compatibility, distinct canonical identity and outcome completion before the subject information cutoff. It uses deterministic structured feature distances, not semantic embeddings or a learned probability. Verified comparisons are the default. An explicit provisional option exposes quarantined descriptive examples. The function supports multiple company identifiers, but this pilot contains one company and therefore does not demonstrate cross-company intelligence.

## Evaluation implementation versus executed evaluation

The evaluator implements chronological 60/20/20 partitions by event day, cross-boundary label purging, both-class/sample checks, a logistic model with financial interactions, a separate logistic probability calibrator, constant-rate and historical-retrieval comparisons, Brier/reliability statistics, threshold coverage/accuracy with Wilson intervals, and simplified daily mark-to-market long-only economics.

The economic scenario allows one fully funded long position at a time, avoids overlapping capital reuse, applies 20/50/100 bps round-trip cost scenarios and tracks daily-close drawdown. It does not model intraday fills, spread, market impact, borrow, tax schedules or execution capacity. A turnover participation gate uses a close-times-volume proxy; no actual trading profit is established.

The protocol requires at least 120 eligible events, 20 event days, three companies, and 50/20/20 purged examples with both labels. These are minimum engineering gates, not proof of statistical sufficiency. No fitting ran because this pilot has zero eligible labels. CatBoost/LightGBM adapters are present but their optional packages were not installed and their paths were not exercised on real data. There is no completed rules-baseline comparison, independent review-promotion workflow or model deployment policy. Unit tests use explicitly synthetic, isolated fixtures; none are saved into the real dataset or performance report.

The mechanical audit checks financial publication cutoffs, latest-known versions, pre-event price cutoffs, entry timing, historical comparable outcome cutoffs, canonical duplicates and snapshot/protocol integrity. Passing these checks does not resolve source completeness, financial meaning, historical page revisions, original posting times or corporate actions. The report explicitly states that the historical information set is not independently verified.

## Reproduce on Windows PowerShell

Install the optional reporting dependencies once:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-research.txt
```

The retained database is sufficient for network-free reproduction:

```powershell
.\.venv\Scripts\python.exe -m tools.historical_backfill build
.\.venv\Scripts\python.exe -m tools.evaluate_historical
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

macOS/Linux uses `.venv/bin/python` with the same module arguments. No server needs to run. Reports are under `research/archive/pilot-2026-12-09`; the broker dataset stays local in the ignored runtime directory and should not be assumed redistributable.

To acquire a separate fresh source snapshot, use new database/manifest paths; public pages and generic URLs may have changed:

```powershell
.\.venv\Scripts\python.exe -m tools.historical_backfill acquire --db runtime/historical/new-research.sqlite3 --manifest research/new-snapshot.lock.json
.\.venv\Scripts\python.exe -m tools.historical_backfill import-cache --db runtime/historical/new-research.sqlite3 --manifest research/new-snapshot.lock.json
.\.venv\Scripts\python.exe -m tools.historical_backfill verify-cache --db runtime/historical/new-research.sqlite3 --manifest research/new-snapshot.lock.json
.\.venv\Scripts\python.exe -m tools.historical_backfill build --db runtime/historical/new-research.sqlite3 --manifest research/new-snapshot.lock.json
.\.venv\Scripts\python.exe -m tools.evaluate_historical --db runtime/historical/new-research.sqlite3 --output runtime/historical/new-report
```

That fresh-source run is not guaranteed to match today's captured source hashes. Exact reproduction uses the frozen evidence database. A consistent SQLite backup can be made while the research database is idle:

```powershell
.\.venv\Scripts\python.exe -c "import sqlite3; a=sqlite3.connect('runtime/historical/research.sqlite3'); b=sqlite3.connect('runtime/historical/frozen-pilot.sqlite3'); a.backup(b); b.close(); a.close()"
```

## Read-only integration

On the next normal server start, these endpoints expose the separate research workspace:

| Route | Purpose |
| --- | --- |
| `/api/research/status` | Database statistics, latest evaluation, paper-mode status |
| `/api/research/events` | Frozen event/fact/feature/outcome snapshots |
| `/api/research/events/{id}` | One full evidence trace |
| `/api/research/events/{id}/similar` | Verified historical matches; empty for this pilot |
| `/api/research/events/{id}/similar?provisional=true` | Explicitly unverified descriptive comparisons |
| `/api/research/artifacts/{sha256}` | Retained source download; publisher HTML is served as non-executable text |

`SIGNALDESK_RESEARCH_DB` overrides the research database path. These routes neither start collection nor fit models. Ordinary SignalDesk servers remain stopped after this work; no Telegram messages or trades were sent.

## Next necessary work

Obtain historically verifiable dissemination/financial versions and a permitted broader event archive; establish reviewed calendars and corporate-action/dividend coverage; implement an evidence-backed review-promotion path; add cross-company and cancellation coverage and an explicit rules baseline. Only then create a sufficiently large frozen evaluation cohort, compare models, calibrate probabilities and assess economics on untouched data. OCR, semantic/LLM extraction, broader industry intelligence, survivorship controls, full replay and operational model promotion remain unresolved.
