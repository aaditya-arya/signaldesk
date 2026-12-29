# Two-year Angel candle bank

```powershell
.\.venv\Scripts\python.exe tools\download_two_years.py
# Use the job directory shown in runtime/history/latest-long-download.json
.\.venv\Scripts\python.exe tools\download_two_years.py --resume runtime/long-history-downloads/JOB_DIRECTORY
```

The default range is the last two calendar years through yesterday, exclusive of today. A run started 6 December 2026 requests `[2024-12-06 00:00, 2026-12-06 00:00)` IST. It uses the frozen saved NSE universe with the existing market-cap filter, not historical membership or all securities ever listed. Five-minute candles retain their actual 09:15–15:25 opening times and raw Angel OHLCV. Weekend/holiday dates do not generate artificial candles. This downloader does not run the detector, send trades, or submit orders.

The account is paced to at most one request per three seconds; 90-calendar-day chunks stay below Angel's documented 100-day five-minute request cap. There are nine parts per stock for this range (12,267 for 1,363 stocks), so budget at least roughly ten hours of request spacing, plus response time, auditing and rate-limit waits. No fixed completion time is guaranteed. Throttling retries the same request with 60–300-second backoff. Other request errors get bounded retries; repeated errors stop the job. A reference failure stops rather than declaring the rest downloaded. Keep the computer awake and connected.

Files live under `runtime/history/5m-long/START_END/CHUNK/TOKEN.json.gz`, with a SHA-256 sidecar. Each gzip JSON contains token, symbol, request bounds, observation time, actual candle rows and per-session coverage. `candles` rows use `[ISO timestamp, open, high, low, close, volume]`. Read with Python's `gzip.open(path, 'rt')` and `json.load`. Checksums and matching request bounds are verified before cache reuse; partial/corrupt files are re-fetched. Empty successful responses are explicitly stored as empty parts, not presented as complete history. Job counts are rebuilt from verified parts on resume. To investigate/refetch a confirmed empty part later, preserve the old file and its sidecar separately before removing it from the active dataset cache.

The progress pointer is `runtime/history/latest-long-download.json`; its `job_file` records heartbeat, processed/total parts, candle rows, failures and gaps. Create its `stop_file` for a graceful pause. Explicit `--resume` clears the stop request after acquiring the locks. There is a 3-GiB free-space floor; compressed storage should be much smaller than raw JSON, but actual size depends on returned coverage. The job uses the shared scanner/historical locks, so local equity and commodity scanners cannot run concurrently against the same account. The independent news worker can continue. Account sessions are renewed after six hours or a local date change using the saved TOTP configuration, without an Angel website login. Request errors outside that renewal schedule can still require a manual resume.

## Backtest limitations

- Expected sessions are dates with positive-volume RELIANCE candles in each chunk. This handles actual reference-traded dates but does not independently certify absent dates as holidays. Missing reference sessions, special sessions outside the regular NSE grid and raw upstream duplicate/off-grid rows can escape the adapter-level audit. A successful request is not a completeness certificate.
- Empty/short parts can reflect a recent listing, expired/reassigned historical token, provider coverage, suspension or a data problem. The downloader does not guess the cause or synthesize earlier bars.
- Corporate actions, split/dividend adjustment conventions and historical symbol/token continuity require separate validation before interpreting returns. Prices are raw as delivered.
- Current market-cap selection creates survivorship/selection bias in past testing. Delisted and historically eligible excluded stocks are not reconstructed.
- MCX is excluded: downloading the present contract backward for two years would not reconstruct expired futures or a properly rolled series.
- This is a new compressed bank. Existing weekly replay commands do not automatically consume it; a chronological reader and cutoff/holdout evaluation must be wired before running large backtests. Collecting candles alone proves neither pattern accuracy nor profitability.

Source for request span: [Angel SmartAPI historical-data release](https://smartapi.angelone.in/smartapi/forum/topic/4012/release-note-free-historical-data-access-for-indices-nse-nfo-bse-bfo-mcx-and-cds-with-smartapi/1?lang=en-GB).
