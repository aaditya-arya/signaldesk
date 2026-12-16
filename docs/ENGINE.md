# Continuous paper engine

The engine uses the private `.env` in this folder. Start it after installing the README dependencies and building the frontend:

```powershell
.\.venv\Scripts\python.exe -m tools.run_engine
```

macOS/Linux:

```sh
.venv/bin/python -m tools.run_engine
```

Open <http://127.0.0.1:3000/#engine>. Keep the process and computer running for collection. Ctrl+C stops it; rerunning resumes from persisted checkpoints. This starts the real-data database, **not** the fictional demo. If another app occupies 3000, stop it or pass `--port 3002`. The launcher never kills unrelated processes. It does not install an OS startup service.

The launcher loads Angel and Telegram settings, selects the real workspace and acquisition worker, and creates a private local write token in `runtime/write-token.txt` when none is configured. Tokens and sessions are never printed. The `.env`, runtime directory, and databases are excluded from version control. The server binds to loopback only.

## What runs

- **Market acquisition:** current Angel instrument master, exact NSE symbol/token mapping, 14 calendar days of initial five-minute history and 730 days of daily history, followed by incremental collection with a repair overlap. Current session five-minute candles are collected once closed. Daily candles are conservatively retained after their timestamp plus one day. The connector never calls a trading endpoint or starts a trading session/strategy.
- **Initial universe:** RVNL, RAILTEL, IRCON, KEC, KPIL, NCC, NBCC, PNCINFRA, LT and REPL. The two benchmarks are Nifty 50 and Nifty Infrastructure. EQ is preferred; a current BE or SM series is used when EQ is absent. The actual selected series is displayed. REPL currently maps to BE and may have sparse/zero-volume intervals, which remain pending for measurement. There is no market-cap claim or automatic survivorship correction for this focused infrastructure universe.
- **Official announcements:** the [official NSE RSS subscription](https://www.nseindia.in/static/rss-feed) is used as a feed reader. The feed endpoint is `https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml`. No undocumented exchange web API or website crawler is used. Corporate order entries matching the configured universe are retained with their source link, RSS body hash, source timestamp and first acquisition time. Its `DD-Mon-YYYY HH:MM:SS` timestamps lack an offset; this NSE-specific format is explicitly interpreted as IST and preserved as feed publication time, without claiming submission/dissemination latency guarantees.
- **Media leads:** Google News RSS provides additional candidate headlines. The publisher and publication basis remain visible. These are unverified leads, not official financial facts. Customer/beneficiary checks stop a mention such as “contract from NBCC” being treated as an NBCC order win. Ambiguous company roles are held for review. Multiple reports and XML/PDF versions remain separate source records until canonical event review; they are never treated as independent training examples.
- **Official PDF intake:** up to four linked filing PDFs from the allowlisted official archive hosts are downloaded per cycle. The originals and their SHA-256 hashes are retained. `pypdf` extracts page text, amount/unit candidates and execution-period candidates. Local permitted PDFs/text can also be placed in `runtime/inbox`. Empty/scanned pages are marked for OCR/visual review. PDF text extraction is not automatic financial verification. Foreign-currency figures are not converted to INR without reviewed FX evidence, and company background figures must not be mistaken for order values.
- **Raw reaction diagnostics:** cached stock, market and sector bars are aligned for 5m/15m/1h retrospective source-timestamp measurements. Missing bars and zero-volume stock bars stay pending. These are unadjusted diagnostics; media timestamps are not exchange timestamps. They are separate from validated outcomes, never enter the learner, and never trigger alerts. Daily raw diagnostics remain pending until official event/calendar/action review is supplied. A full historical session calendar cannot be inferred from whichever candles happen to be cached.
- **Reviewed outcomes:** existing real `paper_runs` are measured automatically from the cache when the exact reviewed instrument identities, complete bars, reviewed session calendar and action coverage are present. The worker uses the existing immutable-outcome and idempotent-batch API implementation. Unknown price adjustments still block validated measurements. Use [PAPER_PIPELINE.md](PAPER_PIPELINE.md) to import reviewed events and financial evidence.
- **Learning:** a small logistic supervised baseline with a separate logistic calibration fit is implemented in `server/learning.py`. It requires at least 120 verified real 1D labels across at least 20 acquisition days, both outcome classes, and adequate chronological partitions. The earliest 60% of acquisition days train, the next 20% calibrate, and the final 20% test. Labels unavailable before each next partition are purged. Backfilled features that were collected after their outcome ended are excluded. Brier score and reliability bins are recorded against a constant training-rate baseline. A fitted model remains a candidate requiring independent validation; prediction availability and alert deployment stay off. This is not FinBERT, LightGBM or CatBoost, and is not claimed to be a validated market predictor.
- **Telegram:** read-only `getMe` and `getChat` check that the configured bot and destination can be accessed. No `sendMessage`, photo, order, or delivery operation is called. Paper mode is enforced by the engine implementation, regardless of the presence of bot credentials.

Annual revenue available at publication, margins, debt, order book, capacity, peer comparability and market expectations still require evidence. The current engine exposes missing facts and abstains; it does not make up context to produce a materiality ratio or probability. Training readiness is driven only by reviewed real outcomes.

## Persistence and operating behavior

The worker polls every five minutes by default. Rate pacing and the 1800-call local hourly ceiling remain in the read-only connector; other programs share the account's upstream limits. Source failures have persistent exponential backoff beginning at 15 minutes. Telegram, feed and broker failures do not expose response bodies or secrets. Daily broker authentication and instrument-master refresh are supported. A changed token for a stored symbol is held for identity review instead of mixing histories.

Raw artifacts, source receipts, first/last-seen timestamps, price revisions, feed records, PDF evidence, checkpoints, model readiness and heartbeats live in SQLite. A local OS file lock prevents two collectors writing the same workspace concurrently and releases automatically after a process crash. Database leases and progress heartbeats make activity visible. Large first downloads can take a few minutes; the dashboard updates while collection runs. A stale heartbeat is reported after 15 minutes.

The dataset accumulates across restarts. Prices are not assumed split/bonus/dividend adjusted. The engine does not currently include OCR, a licensed BSE feed, automatic financial statement verification, a complete exchange calendar, exchange corrections/cross-exchange canonicalization, a robust slippage model, or a validated forecasting/deployment policy.

## Optional settings

Keep the existing credentials. Add these only when you want different collection settings:

```dotenv
SIGNALDESK_UNIVERSE=RVNL,RAILTEL,IRCON,KEC,KPIL,NCC,NBCC,PNCINFRA,LT,REPL
SIGNALDESK_POLL_SECONDS=300
SIGNALDESK_HISTORY_DAYS=14
SIGNALDESK_DAILY_HISTORY_DAYS=730
SIGNALDESK_MARKET_BENCHMARK=Nifty 50
SIGNALDESK_SECTOR_BENCHMARK=Nifty Infra
```

The universe is capped at 30 stocks and polling at a minimum of 120 seconds. The first connector targets NSE infrastructure shares; changing sectors requires reviewing the benchmark choice. Restart after changing configuration. `--env-file` selects a different private file. Shell variables take precedence over file values. The launcher forces real workspace mode and paper collection mode for this command.

## Inspection endpoints

| Route | Purpose |
| --- | --- |
| `GET /api/engine/status` | Heartbeat, source health, counts, instruments, Telegram check and model readiness |
| `GET /api/engine/filings` | Source records, extracted candidates, raw reactions and saved document metadata |
| `GET /api/engine/candles?symbol=RVNL-EQ&interval=FIVE_MINUTE` | Actual cached OHLCV, labelled with unverified adjustment status |
| `GET /api/engine/documents/{sha256}` | Original retained PDF/text, addressed by content hash |
| `POST /api/engine/refresh` | Wake the collector; bearer write token required and source backoff remains enforced |

The existing normalized-event and reviewed paper-import APIs remain at `/docs`. No browser control exposes credentials.

## Validation

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
npm.cmd run build
```

The suite covers feed timestamp formats and item depth, role ambiguity, nonbusiness “orders”, unit/currency candidates, raw storage and revisions, incomplete bars, document intake, persistent backoff, collector exclusivity, chronological learning purges, credentials handling and the earlier paper pipeline. Network-free tests use isolated databases and synthetic fixtures. Actual acquisition observations are reported separately from those tests.

With the engine running, `python -m tools.smoke_engine` is an optional Playwright browser check. It checks actual collection counts, official-source filtering, the chart, JavaScript errors, and a 390px mobile layout. Install Playwright separately; Windows uses installed Edge, other platforms use Playwright Chromium. Screenshots are written under `runtime/ui-check`.
