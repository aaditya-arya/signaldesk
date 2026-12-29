# DriftWatch 2.0

Start here (local, paper/research only):

```powershell
.\.venv\Scripts\python.exe app.py service
.\.venv\Scripts\python.exe app.py collect --telegram
.\.venv\Scripts\python.exe app.py review
.\.venv\Scripts\python.exe app.py test
```

`service` waits for weekday NSE hours and restarts daily collection while this computer stays awake. It is not an exchange holiday calendar, OS startup service, or cloud deployment. Failure retries wait at least 15 minutes. Stop via `runtime/collector/STOP`; the current session exits using its STOP file. A market holiday may still produce an attempted session. Never run another collector against the same account concurrently.

`review` serves only `web/` at http://127.0.0.1:5500 (not the project root or `.env`). It contains frozen copies of the existing early-watch and labelled review pages. This is not yet a live auto-updating review feed.

The working structure is `app.py` (commands), `driftwatch/` (engine), `configs/` (new pipeline design settings), `tools/` (research/operations), `web/` (human review), `tests/` (checks), and `runtime/` (private generated data). Older root config files remain in place because existing tools depend on them; `configs/pipeline.json` is a proposal, not active simulator settings. Universe floor is now above Rs 600 crore using the dated AMFI average; the next discovery rebuilds the saved universe.

The older engine below now leaves historical downloads paused unless explicitly launched with `--resume-history`.

## Supervised live Telegram session and deferred historical download

`python tools/run_engine.py` supervises today's `--telegram` live scanner, sending
short startup/end notices, pattern photos and health updates every 15 minutes.
It uses the frozen current detector, not the unvalidated recency proposal.
Pause an active bulk history job with its STOP file and wait for it to exit first;
the supervisor checks the shared collector lock before starting live work.
The partial historical bank seeds newer prior-session candles where available.

After the live scanner finishes normally at 16:00 IST, the supervisor resumes the
same historical job and dates automatically, with progress updates every 15 minutes.
An early live failure leaves history paused and sends an interruption notice.
It does not schedule tomorrow's startup or place trading orders. Keep the computer
awake and connected. `runtime/engine/latest.json` points to engine status, session
and STOP file; `telegram-status.jsonl` records acknowledged status-message IDs.
Creating the engine STOP file stops live work/history and cancels the queued resume.

## Download two trading weeks of five-minute candles

```powershell
.\.venv\Scripts\python.exe tools/download_history.py
# Resume the SAME job and dates after an interruption:
.\.venv\Scripts\python.exe tools/download_history.py --resume runtime/history-downloads/JOB_DIRECTORY
```

This download-only command uses the saved filtered universe and local SmartAPI
credentials. It resolves the last ten completed sessions from RELIANCE's traded
reference dates, requests one prior session for baseline context, and excludes
the current incomplete session. It does not independently certify that dates
missing from the reference were exchange holidays.

`runtime/history/latest-download.json` points to the job and STOP-file path.
`job.json` records status, heartbeat, progress, retry waits, actual dataset dates
and errors by type. Create its STOP file to stop safely. Resuming reuses saved
candles; it does not silently change the original anchor to newer dates.

Data is stored under `runtime/history/5m/FIRST_LAST/candles/TOKEN.json` as
`[timestamp, open, high, low, close, volume]`. Timestamps are candle OPEN times in
IST. `quality/TOKEN.json` reports each requested session's expected 75 candles,
missing opens (including 09:15), duplicates and zero-volume bars. Only returned
adapter rows are audited; missing candles are never fabricated. `summary.json`
distinguishes attempted/processed securities, actual rows, empty results, errors,
complete grids and grids with gaps. Newly listed or suspended stocks can naturally
have missing sessions. The selected universe is a dated snapshot, not a historical
membership reconstruction, so this dataset alone does not remove survivorship bias.

Requests are paced at least 2.1 seconds apart and throttling retries the same
security after increasing waits up to five minutes. The job is resumable, not
guaranteed to finish within a fixed time. Do not start the live collector or another
historical batch against the same account while it downloads. Local collector and
historical locks prevent overlap with the provided commands. No Telegram, chart,
detector scoring or orders are started. Live monitoring remains a separate test of
timeliness, reconnects and delivery; historical candles seed the research dataset.

Quiet upward/downward drift notifications for NSE cash-market securities, using
only five-minute candles. Angel One SmartAPI supplies detection data. The default
alert image is a **TradingView browser screenshot**. Angel web login is not used
in this flow. SmartAPI authentication is still needed for data. No orders are placed.

## What you actually use

The daily flow is **Angel 5-minute candles → drift detector → TradingView screenshot
→ Telegram photo**. The review page is only for improving detector quality.

Regular NSE cash-session candles open at **09:15, 09:20, …, 15:25 IST**: 75 bars
on a complete day. The last bar closes at **15:30**; there is no new 15:30 bar.
Only closed bars are scored, with a short data-arrival buffer. Scanning begins
at market open, but a drift requires 15–30 bars plus earlier baseline history.
Missing provider bars stay missing; they are never replaced with invented prices.
`--check-angel` also saves a per-session coverage report beside the exported CSV.
Temporary local review charts show the entire session axis; the future remains blank.

From this folder, run `python main.py` for normal live alerts. Historical testing
uses separate commands below and labels its messages as tests/backtests.

## Angel chart setup and Telegram verification

For a single complete rehearsal using a real cached Angel setup:

```powershell
.\.venv\Scripts\python.exe main.py --test-cycle NSE:AEROFLEX
```

This runs the production detector on cached actual Angel candles, captures the
actual broker chart and sends at most one photo labelled END-TO-END HISTORICAL
TEST. On first use it opens the dedicated browser and waits for manual sign-in,
selection of AEROFLEX NSE, 5m and Volume, then Enter. It does not force a signal
or bypass chart checks. The image is the current visible view, not a historical
reconstruction. `runtime/cycle-test-*.json` records the stage and Telegram ack.

While web login is deferred, an explicit temporary-image rehearsal is available:

```powershell
.\.venv\Scripts\python.exe main.py --test-cycle NSE:AEROFLEX --temporary-chart
```

This sends one image drawn locally from those same real Angel candles. Both image
and caption say TEMPORARY LOCAL CHART. It tests detection, rendering and Telegram
photo upload; it does **not** test Angel's browser screenshot step or change the
production chart source.

```powershell
.\.venv\Scripts\python.exe main.py --setup-chart
```

Run this command in **your own local terminal** so its Edge window is visible to
you. Python does not fill or submit web login credentials or request/resend OTPs.
Use an existing saved session, or sign in yourself when you choose. Complete any
OTP, broker consent and MPIN directly in the browser, never in
chat. A login in another Edge/Brave profile does not sign in this dedicated profile.
Open RELIANCE NSE, select 5-minute
candlesticks and Volume, then press Enter in the terminal. Setup attempts to save
a verified preview. Do not open the same `runtime/angel-browser-profile` elsewhere.
The target is `https://www.angelone.in/trade/tradeone/chart`.

```powershell
# One preview; no Telegram.
.\.venv\Scripts\python.exe main.py --preview-chart NSE:RELIANCE
# Up to three actual screenshots (one large, mid and small cap); no drift claim.
.\.venv\Scripts\python.exe main.py --verify-angel-charts
```

Verification prepares all images before uploading any. The ticker, 5-minute
interval, OHLC data and Volume must be readable; failures prevent posting.
Captions say CHART VERIFICATION ONLY. A manifest records acknowledged Telegram
message IDs. A transport timeout leaves delivery uncertain; do not blindly repeat.

**Integration status:** actual Angel DOM selectors and stock switching still need
validation in a logged-in browser. Browser access from the agent was unavailable.
The adapter supports `angel_chart_*_selector` overrides in `config.json` for a
different embedded-chart layout. It never substitutes a Python candlestick image
when Angel capture fails. Do not describe mocked browser tests as a successful
real screenshot test.

## Universe and missing-data accounting

`min_market_cap_crore` is 1000, strictly greater than the floor. All configured NSE
equity series are considered, including small caps. Exchange `NSETEST` symbols
are rejected during discovery **and** when reading an older saved list.

The initial cap source is AMFI's official NSE six-month average full market cap,
currently dated **30 June 2026**. This is a snapshot, **not today's spot market
cap**. IPOs, renames and missing entries can be absent. A current daily market-cap
source is still needed for an exact current-market filter. Unknown capitalisation
is excluded and reported, never assumed to exceed the floor.

`runtime/universe.json` is a security directory, not candle data. Its line count
depends on JSON formatting. See `universe-summary.json` for category counts,
`universe-excluded.json` for test/below-floor/missing-cap exclusions, and
`universe-cap-unmatched.json` for eligible source symbols absent from the selected
Angel series. Candles are stored separately under `runtime/week/.../candles`.

```powershell
.\.venv\Scripts\python.exe main.py --universe-only
.\.venv\Scripts\python.exe main.py --audit-cache
```

The audit uses only downloaded candles, needs no credentials and sends nothing.
`detector-audit.json` records candidate outcomes and scores for every evaluated length,
missing 5-minute opens, zero volumes, uncached stocks and retained stock/day
signals. Rejection counts are ordered hard-guard outcomes or below-score outcomes, not independent feature failures.
An incomplete cache cannot establish the whole-market signal count.

## Credentials and environment

Run commands from `C:\Users\AADITYA\Documents\python-ml\2.0` using the project
Python. Dependencies are installed in `.venv`; for a fresh installation:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
# Only if .env does not already exist:
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Fill `.env` locally; it is git-ignored. Never overwrite a populated `.env` or put
credentials in source code or chat.

```dotenv
ANGEL_API_KEY=your_smartapi_api_key
ANGEL_CLIENT_CODE=your_client_id
ANGEL_PIN=your_mpin
ANGEL_TOTP_SECRET=your_base32_authenticator_setup_secret
TELEGRAM_BOT_TOKEN=your_bot_token
TELEGRAM_CHAT_ID=your_chat_or_channel_id
```

The TOTP secret is the setup secret behind the authenticator enrollment QR,
not a changing six-digit code. The program generates that code locally. Keep your
computer clock synchronized. Telegram values can be blank for all dry runs.
The bot must have permission to post to the configured destination.

## Test Angel history first

```powershell
.\.venv\Scripts\python.exe main.py --check-angel NSE:RELIANCE
```

Checks authentication and downloads seven calendar days of actual completed
FIVE_MINUTE candles. Prints five recent OHLCV rows and saves
`runtime/angel-history/RELIANCE-EQ_5m.csv`. Works with past sessions while the
market is closed, subject to broker availability. No Telegram, browser, orders
or streaming is started. Credentials and session tokens are not printed.

## Five-session historical replay: count before sending

```powershell
# Short plumbing check (first 20 universe entries; not representative coverage).
.\.venv\Scripts\python.exe main.py --replay-week --dry-run --limit 20

# Entire saved NSE universe. No Telegram delivery.
.\.venv\Scripts\python.exe -u main.py --replay-week --dry-run
```

The runner reads `runtime/universe.json`, or discovers it if missing. Refresh it
explicitly with `main.py --universe-only` if needed. Saved lists are re-filtered
against the cap source before replay. Empty data is recorded as missing coverage.

Session dates are taken from actual positive-volume RELIANCE reference candles
within a 21-calendar-day lookback. The last **five completed regular sessions**
are selected, excluding a currently open session. Holidays with no traded
reference candles are skipped. Special weekend sessions are outside the regular
session filter. If five sessions cannot be resolved, the run fails visibly.

One reference request resolves the dates. Each other uncached stock needs one
request spanning those sessions (excluding retries). Rows are cached in
`runtime/week/FIRSTDATE_LASTDATE/candles/TOKEN.json`. The reference stock's data
is reused. The initial 1-second test encountered Angel throttling. History batch
requests are now paced at **at least 2.1 seconds apart**, with the existing local
hourly budget and 60/120/240-second backoff retries on the SAME security. Persistent
throttling stops the run visibly instead of skipping the remaining universe.
There is no weekend rate-limit exemption. A full uncached 3600-security fetch
takes at least about two hours, plus latency and backoff. The filtered snapshot
currently has 1363 securities, so an uncached run needs at least about 48 minutes
at that pacing, plus latency/backoff. Cached data is reused.
Do not run another history scanner on the same account concurrently.
A file lock prevents duplicate weekly runs in this project.

Every endpoint and length 15?30 is scanned. Baseline candles may come from prior
sessions; the pattern itself never crosses sessions. The **highest-scoring passing
window per stock/day** is retained. That is retrospective selection, unlike live
mode, which alerts on the first passing latest endpoint subject to cooldown.
No future candles enter an individual score. Counts are setups, not profitability.
With 15 observed bars the earliest detection is 10:30 IST, assuming prior baseline
data exists. The first session in an old five-day cache has no earlier context;
its morning remains unscannable until that older data is downloaded. New fetches
request seven additional calendar days of baseline context; cached data is never
invented to fill it.

Outputs in `runtime/week/FIRSTDATE_LASTDATE/`:

- `summary.json`: progress/status, settings snapshot, counts per day, signal
  records, empty responses, failures, cache hits and sample chart paths.
- `signals.csv`: all retained historical signals.
- `first_rejections` and `candle_quality` in the summary explain rejected windows and missing data.
- `candles/`: cached real Angel candles, reused when rerunning.
- `summary-limit-N.json`: separate smoke-test report when `--limit N` is used.

`runtime/week-scan.log` records progress every 20 securities. Check the report's
`status` before treating counts as final. Ctrl+C saves partial progress; rerun the
same command to reuse cached candles. Failed fetches are retried on a subsequent
run, while successful (including empty) responses remain cached. Default dry runs
do not capture images. Historical alert screenshots show Angel's current visible
chart and can include candles after the historical signal. Captions state this.

After a full dry run finishes and its counts/charts have been reviewed, explicitly
send a small capped batch:

```powershell
.\.venv\Scripts\python.exe main.py --replay-week --send-backtest --max-photos 3
```

A completed dry-run report with matching settings, detector version and exact
universe tokens is required. Default send cap is
10, maximum 25 per invocation. Captions say **BACKTEST - not a live signal** and show
the historical date/time. `sent.json` suppresses repeat delivery per token/day.
State is saved only after Telegram acknowledges delivery. A timeout/crash after
remote acceptance can still lead to a duplicate; there is no delivery idempotency
key. Failed/partial dry runs cannot be used to send until rerun successfully.

## CSV replay

`chart_source` is currently `tradingview`. Screenshots use the current browser
chart, including in CSV replay; they do not reconstruct the CSV or historical
signal time. Captions distinguish the detection source from the image source.
The old local renderer remains an explicit `local_diagnostic` option for developer
fixtures, and is never an automatic fallback for failed broker screenshots.

The generated examples have 20 baseline rows plus 24 pattern rows. They are
synthetic and labelled as such; they are never confused with live Angel data.

```powershell
# Offline detector suite; network access is blocked by test fixtures.
.\.venv\Scripts\python.exe -m pytest -q

# Detection only: the first qualifying shorter upward drift is expected.
.\.venv\Scripts\python.exe main.py --replay samples/quiet_drift.csv --dry-run

# Detect and capture the current TradingView chart, no Telegram.
.\.venv\Scripts\python.exe main.py --replay samples/quiet_drift.csv --capture-only

# No qualifying signal: no chart and no message.
.\.venv\Scripts\python.exe main.py --replay samples/noise.csv

# After configuring Telegram: one labelled REPLAY TEST photo.
.\.venv\Scripts\python.exe main.py --replay samples/quiet_drift.csv
```

CSV headers: `timestamp,open,high,low,close,volume`. Times are candle OPEN times;
ISO offsets are recommended, naive times are interpreted as IST. Rows must be
ordered, unique, finite and aligned to regular five-minute NSE bars. Include at
least `baseline + window_min` rows. Zero-volume rows are accepted by the loader but
fail detection. A replay sends at most one photo per invocation. Its freshness
and production cooldown checks are bypassed, so rerunning can send another test.
Replay reports are saved to `runtime/replay-FILENAME.json`.

For Telegram alone, use any saved PNG/JPEG:

```powershell
.\.venv\Scripts\python.exe main.py --test-telegram PATH_TO_VERIFIED_ANGEL_SCREENSHOT.png
```

Expected: one photo labelled DRIFTWATCH TEST; no Angel login or browser is used.

## Live scanning

During a regular trading session:

```powershell
.\.venv\Scripts\python.exe main.py --dry-run
# Check health/warm-up logs; Ctrl+C, then enable actual notifications:
.\.venv\Scripts\python.exe main.py
```

The NSE cash instrument universe includes configured EQ, BE, BZ, SM, ST and SZ
series, filtered by the dated market-cap source described above. It excludes BSE, derivatives, indices and other
series. `universe.json` lists exact entries and live coverage modes.

One Angel account has a documented maximum of three streams with 1000 token
subscriptions each. The first 3000 securities in symbol order stream QUOTE data;
overflow receives slower historical checks (15-minute pause plus scan time by
default). The current 1363-entry filtered snapshot fits the stream capacity, but
missing/stale quotes can still prevent screening a stock at a five-minute close.
Other programs can consume the same account limits.
Weekly replay is REST-only and is not constrained by the 3000 simultaneous tokens.

Live startup warms history in the background. Quote bars are only a preliminary
screen; cumulative day volume is differenced, first partial bars and reconnect
interruptions are discarded. Every candidate is checked against actual closed
Angel historical candles before alerting. Screens can miss patterns after quote
gaps or in thinly traded securities. This is not a lossless exchange trade tape.

Positive-volume continuous patterns are required. Broker gaps and zero-volume
rows do not get silently filled. Health logs show observed stream tokens, warmed
symbols and pending delivery. A subscribed token does not prove usable data.
Delivery is serial, queued candidates older than 240 seconds are dropped, and
successful live alerts have a 120-minute symbol/direction cooldown. Dry-run state
is separate. Stop with Ctrl+C; restart each morning for a fresh login/universe.
The process exits on a date change or after 16:00 IST. Expired authentication
requires restart. No exchange holiday calendar is bundled.

## Scored detector v5

Every closed endpoint tests windows of 15-30 candles, using 20 earlier baseline
candles. Alert threshold remains 75/100. The five base components still total 100:
colour 25, slope 25, smallness 20, volume 15, gentleness 15. Signed wick pressure
adds -5 to +5 and a gentle volume rise can add up to 3; final score is clipped to 0-100.

Body/range limits take the MAXIMUM of the preceding-baseline limit, the pattern-local
limit and existing ATR/tick/price floors. Either size reference can accept a candle.
Both references use body multiplier 1.5 and range multiplier 1.8; ATR and price
floors also take the more forgiving of baseline/local values.
Tick/price floors remain: body max(2 ticks, 0.02% of local price, 0.25 local ATR),
range max(4 ticks, 0.04% of local price, 0.8 local ATR). Tick assumption is INR 0.05.
Smallness uses 90th percentiles. The v4 local-only strictness is removed. Limits cannot be lower than either reference.

Body/range exceptions: at most 1 for 15-19 candles, 2 for 20-23, and 3 for 24-30.
One adjacent pair per window is permitted within that total allowance. Three
consecutive exceptions or a second separate adjacent pair are hard rejections.
Each exception still costs 2 points. Volume exceptions are separate.
A body/range above 5 times its effective local limit, or volume above 5 times
baseline median volume, is a hard explosion rejection.

Pattern mean volume gets full volume credit through 1.4 times baseline median.
Larger means lose credit softly. Two candles above 1.8 times baseline median are
free volume exceptions, even if adjacent; each additional one costs 2 points.
There is no hard rejection for a third ordinary volume exception. This resolves
"no explosion" as the hard volume rule while allowing two ordinary spikes freely.
A positive volume regression with R-squared >= 0.3 and fitted growth <= 100% of
mean volume may earn up to 3 bonus points. Flat/falling volume has no missing-bonus
penalty. A last-candle spike alone does not satisfy the gentle-trend check.

Gentle rate is abs(net move percent)/(observed bars + missing slots). Quality is
rate/0.02 below 0.02%, full from 0.02% to 0.20% per bar, then
max(0, (3 - rate/0.20)/2). It is half credit at 0.40% and zero at 0.60% per bar.
The existing penalty 30*(1-quality) remains in addition to the 15-point component.

Wick pressure is the mean per-candle (support wick - rejection wick)/range.
For UP, lower is support and upper is rejection; DOWN mirrors this. Zero-range
bars contribute zero. Pressure times 5 adds or subtracts score points. Rejection
wick >50% of range creates a time-stamped SOFT flag and costs 1 point per flag,
capped at 4. These wicks never hard-reject a window by themselves. Flags and
pressure appear in Telegram captions; no message is sent by offline evaluation.

Colour remains soft: full credit at 60% non-doji directional bodies OR signed
net closes >= 5*N/24. Dojis are neutral. Slope contributes 25*R-squared, with
fitted direction required to agree with net movement. The unchanged close-step
guard rejects any absolute step >40% of absolute total net movement.

Data/session guards remain: valid ordered closed bars, positive pattern volume,
usable baseline, same-session pattern, and at most one missing bar (3-point
penalty, never fabricated). Live freshness, REST confirmation and cooldown remain.

Signals also record descriptive preceding-baseline metrics: net move, high-low
range percent, directional efficiency, median body/range percentages, and size
ratios versus the pattern. No sleeping-baseline requirement or bonus was added.
A flat net return alone does not prove a quiet range or low volume.

The original scored v3 implementation and settings are frozen in
`driftwatch/detector_v3.py` and `configs/scored-v3.json` for before/after checks.
The v4 implementation/configuration are also frozen in `detector_v4.py` and
`configs/scored-v4.json`. The hybrid v5 comparison is in
`reports/hybrid-v5-2026-11-23/index.html`. The 34 screenshot rechecks and the separate unlabelled 40-window cache comparison
are in `reports/calibration-v4-2026-11-23/index.html`. Screenshot observations are
not numerical detector classifications without matched raw candles and cutoffs.

## Cached comparison and visual ground truth

```powershell
# No network, browser or Telegram; uses existing real Angel candles.
.\.venv\Scripts\python.exe main.py --rescore-cache
# Smaller integration check:
.\.venv\Scripts\python.exe main.py --rescore-cache --limit 5
```

Outputs live under `runtime/week/FIRST_LAST/scored-v5/`. `summary.json` compares
current counts with the preserved strict detector/config, records all candidate guard
outcomes, and explicitly lists stocks lacking prior context for the first day.
The existing v2/v3 reports and candle cache are preserved. No Telegram batch is sent during tuning.

A frozen **40-chart review set** is prepared: 20 model candidates (both directions)
and 20 controls/borderline cases. These are **not human ground-truth labels**.
Open `visual-review/index.html`, judge each chart at its cutoff, select Quiet
drift / No drift / Unsure, and download `labels.json`. Images are explicitly
unlabelled temporary local renderings of the actual cache. Model scores are not
shown in the review page. Aim for at least 20 human positives and 20 negatives;
if the first set does not supply that balance, add more reviewed examples.

```powershell
.\.venv\Scripts\python.exe main.py --evaluate-labels PATH_TO_LABELS.json
```

Evaluation uses the current configuration with frozen candle contexts and tests all combinations of colour targets 0.55/0.60/0.65 and alert
scores 70/75/80/85. It reports TP/FP/FN/TN, precision, recall and F1 separately for
training and held-out stocks. All days of one stock remain in one split, so
neighboring contexts cannot leak between splits. Unsure/unlabelled cases are not
counted; undefined metrics stay null. Dataset fingerprints prevent pairing labels
with the wrong set. Parameters are never automatically changed using holdout
results. A curated balanced set measures agreement on that set, not market-wide
precision, profitability or exhaustive recall.


## Live dry-run case collection

### Price-only cutoff labels (before further detector changes)

Open `runtime/cutoff-review/2026-11-24/index.html` to label 40 exact cutoffs.
Volume has no role in these human labels and is hidden, along with predictions
and scores. The page contains no future candles. Twenty symbol-disjoint control
examples remain reserved and are not included in the page. Sampling categories
are price proxies for variety, not known YES/NO labels.

Choose Ongoing UP, Ongoing DOWN, Drift ended/reversed, Sideways/chop, Fast/spike,
or Unsure, then click **Download training labels**. This exports
`cutoff-training-labels.json`; no labels or accuracy are inferred automatically.
Do not use the older threshold-grid evaluator for this new format. After training
labels exist, compare the frozen detector with the provisional six/three-bar
recency hypothesis offline; lock that choice before revealing the reserved set.
The current detector's volume rules are unchanged. Recognition labels and trading
returns remain separate. `READ_ME.txt` in the pack describes the evaluation and
chronological first-alert replay protocol and limitations of truncated live cases.

To build a separate frozen pack from local saved data (no APIs or Telegram):

```powershell
.\.venv\Scripts\python.exe tools/prepare_cutoff_labels.py --output runtime/cutoff-review/NEW_PACK
```

For Telegram testing, stop the old collector using its STOP file, then run:

```powershell
.\.venv\Scripts\python.exe tools/live_dry_run.py --telegram --resume runtime/live/PREVIOUS_SESSION
```

This freezes the current detector/settings, resumes saved candle context, and sends
new broker-confirmed signals as **LIVE TEST** TradingView photos. It never opens
Angel's website. TradingView's observed feed is 15 minutes delayed; its image may
lag the Angel signal. Captions state the chart delay. The browser checks 5-minute
candles, Volume and IST, and dismisses observed promotional overlays.
`session.json` records `telegram_enabled`, confirmed-case and delivered-photo
counts separately. `delivered.jsonl` records acknowledged Telegram message IDs.
The shared `runtime/live/telegram-alerts.json` preserves the two-hour per-stock,
per-direction cooldown across test restarts. Old dry-run cases are not replayed.

`python tools/live_dry_run.py` starts a single locked collector using the current
settings. SmartAPI authentication reads the local `.env`; no web login, browser,
Telegram or order action occurs. The detector source and settings are frozen per
session, so editing the working tree does not silently change a running scan.

`runtime/live/latest.json` points to the active session directory. `session.json`
records process ID, version/hash/settings, feed freshness, history access and case
counts. `scanner.log` records health. `cases/` and `confirmed.jsonl` contain
REST-confirmed signals with exact preceding candles and detection/start/end times.
`screened/` contains preliminary candidates that may use sampled quotes; those are
NOT broker-confirmed ground truth. `latest-screen-bars.json` keeps the latest
sampled context every five minutes. Prior cached sessions seed the baseline;
current-day candles are never manufactured from old data.

New collections additionally retain all collected current-session rows in
`broker-candles/TOKEN.json` (actual historical OHLCV) and
`screening-candles/TOKEN.json` (mixed quote screen and seeds). These archives
preserve earlier candles when the detector's rolling window moves on.
`data-coverage.json` lists missing completed broker bars and explicit 09:15
opening-candle coverage per security. A late start still requires successful
historical backfill to obtain morning bars. Missing candles are never filled.

Historical rate limits trigger a shared 60-second client cooldown. Warm-up waits
60/120/240 seconds and retries the same security, then pauses history warm-up if
throttling persists. Streaming continues, but preliminary cases remain unconfirmed
when REST cannot verify them. Fresh quote coverage is recorded separately from
prior-cache coverage; stock count alone does not prove healthy data access.

To stop, create the file named by `stop_file` in `runtime/live/latest.json`.
The collector exits at 16:00 IST as well. Do not start another live collector or
historical batch on the same account while this one is running.

## Optional developer image modes

`chart_source` currently selects the public TradingView browser capture. Its
profile is `runtime/browser-profile`; its feed can be delayed. `--headless` hides
the browser. `angel_browser` remains an optional adapter for later manual setup.

## Files

- `main.py`: CLI, live queue and lifecycle.
- `driftwatch/market.py`: Angel login/history, instrument discovery, streams.
- `driftwatch/detector.py`: pure pattern rules.
- `driftwatch/charts.py`: local OHLCV candlestick/volume rendering.
- `driftwatch/angel_chart.py`: actual broker-chart screenshot adapter and checks.
- `driftwatch/universe.py`: dated cap source, strict floor, exclusion reports.
- `driftwatch/audit.py`: cached detector and missing-data diagnostics.
- `driftwatch/verification.py`: at most three labelled Telegram chart test photos.
- `driftwatch/week.py`: historical cache, session resolution, counts and reviewed sends.
- `driftwatch/replay.py`: CSV replay.
- `driftwatch/delivery.py`: Telegram upload, live duplicate state, legacy browser capture.
- `tests/`: network-blocked regression tests, including real PNG rendering.
- `.env`, `.venv/`, `runtime/`, browser profiles and images are git-ignored.

Official references:
[Angel SDK](https://github.com/angel-one/smartapi-python),
[SmartAPI limits](https://smartapi.angelone.in/docs/MarketData),
[Telegram sendPhoto](https://core.telegram.org/bots/api#sendphoto).
