# SignalDesk — Post-Fix Targeted Regression Validation

**Validation Date:** 15 December 2026 (20:35–20:43 IST / 15:05–15:13 UTC)  
**Baseline Reference:** [SYSTEM_VALIDATION.md](SYSTEM_VALIDATION.md) (`51 / 100` — **score intentionally NOT increased here** pending independent re-scoring and 5 trading sessions of real observation)  
**Safeguards Honored:** No product/UI scope expansion; no paid credentials activated (`third_gemini.enabled_for_inference: false`); no real trading (`real_trading: false`); no predictive alerts (`predictive_alerts: false`, `market_reaction_probability: null`); zero live Telegram test spam sent; all 4 preserved historical experiment files verified bit-for-bit intact; SignalDesk live backend kept running (`PID 20272`, `backend_matches_disk: true`, `22/22` workers alive).

---

## 1. Before-and-After Measured Summary

| Area / Metric | Before ([SYSTEM_VALIDATION.md](SYSTEM_VALIDATION.md)) | After (Measured 15 Dec, 20:42 IST) | Evidence / Status |
|---|---|---|---|
| **SmartAPI MCX Master & Quotes (`4` commodities)** | `100%` production crash (`39.26 MB` > `30 MB` cap in `smartapi.py:62`) | **PASS (`4/4` MCX)** — atomic validated cache (`43.45 MB`, `169,256` rows, `476.8 ms` cold / `1.4 ms` warm); live quotes `84.9 ms` (`4` fetched, `0` unfetched) + `49` 5m candles each; `4/4` MCX positions registered | `smartapi.py`, `commodity_market.py`; default `read_json()` still enforces `30 MB` cap; `80 MB` applied only inside `load_master()` |
| **Disk Space & Backups** | `8.24 GB` -> `7.41 GB` (`6.90 GiB`) free on `C:`; no DB backups; `39 MB` master blobs stored into `epc.sqlite3` | **`11.07 GiB` (`11.89 GB`) free** after reclaiming 3 old validation snapshots (`~5.0 GB`) & taking `~472 MB` rotated backup (`runtime/backups/20261215T145836Z`) | `tools/backup_databases.py` (`--keep 3`); `epc.sqlite3` grew `+5.37 MB` over `2.48 min` from normal filings/candles (`0` master blobs written) |
| **Deep Queue Backlog** | `759` pending (`356 > 24h` dead backlog competing with fresh news) | **`386` expired (`expired_stale`)**, `368` fresh pending (`613` completed); historical `live_news` & source documents preserved | `live_paper.expire_stale_deep_jobs()`; active `long`/`short` monitored positions excluded from expiry |
| **Personal Monitoring (L1->Award & Risk)** | `"Further to our earlier intimation..."` dropped (`None`); `position_risk` required `high` materiality; MCX UI edits hit HTTP `422` | **PASS** — `lowest_bidder -> awarded` (`status='confirmed'`, same `catalyst_id`, `notice_warranted=True`); `'undetermined'`/`'moderate'` adverse alert delivered via reserved slot; `Monitoring.jsx` routes `MCX:` to `/api/monitoring/commodity-positions/{symbol}` | `monitoring.py`, `live_paper.py`, `src/Monitoring.jsx` |
| **Telegram Dedup & Noise Filtering** | `MPS Limited` sent twice (`9m` apart); `SWARA` trademark -> Acquisition; `ASITCFIN` NCD -> Business closure; `ICICILIFE` ESOP burned LLM calls; `?` mojibake on L0 | **PASS** — real `MPS` PDF+XBRL deduped to `1` alert while distinct contracts (`₹400 Cr` vs `₹650 Cr`) & L1->Award transitions are **both preserved**; `SWARA`, `ASITCFIN` NCD, & `ICICILIFE` ESOP suppressed locally (`filtered_administrative` / `suppress`); L0 `?` normalized to `—` | `live_paper.py`, `screening.py`, `news_importance.py` |
| **Freeport LNG Outage & EIA Crude WoW** | Freeport June 8 2022 incident returned `None`; EIA crude balance WoW `0/9` populated | **PASS (Freeport) / PARTIAL-READY (EIA)** — Freeport incident -> `lng_operations`, `potentially_negative` (US) / `potentially_positive` (intl LNG); EIA live `psw01.2.csv` carries 1 week only (`0/9` direct), but prior-snapshot persistence populates **`9/9`** WoW deltas starting on the next weekly release (`Dec 16`) | `commodity_news.py`, `commodity_sources.py` |
| **Dashboard API Latency & CPU** | `/api/product/overview` `6,753–8,863 ms` (`125.7 KB`, 10s poll); `/api/live/status` `2,162–5,871 ms` (`1.95 MB`, 10s poll); `/api/product/news` `3,265–4,118 ms`; CPU `57–76%` | **`/api/product/pipeline`: `447.4 ms` cold / `3.6 ms` cached (`965 B`)**; **`/api/live/status?compact=1`: `329.1 ms` (`52.4 KB`, -97.3%)**; `/api/product/overview`: `1,830.2 ms`; `/api/product/news?limit=60`: `1,512.8 ms`; CPU `44.4%` single-core avg (`+65.94s` over `148.6s` post-restart) | `product.py`, `app.py`, `live_paper.py`, `MarketWorkspace.jsx` (`npm.cmd run build` clean, `1600` modules) |
| **Outcome Price Collection (`outcome_prices`)** | Broken every 120s on `30 MB` master bug | **RESUMED LIVE** — `status: "fresh_daily_acquisition"` (`15:09:55Z`): `HTTP 200` SmartAPI login + NSE `Nifty 50` (`4` daily + `227` 5m rows) + equity token `760733` (`4` daily + `31` 5m rows) | `live_state['observations']['market_acquisition']` |
| **Backend Parity & Preserved Hashes** | `backend_matches_disk: true`, `22/22` workers, `4/4` hashes | **`PID 20272`**, `backend_matches_disk: true`, **`22/22` workers alive**, **`4/4` experiment SHA-256 hashes match bit-for-bit** | `GET /api/system/status` (`184.9 ms`), SHA-256 verified |

---

## 2. Detailed Regression Evidence

### A. Production MCX Quotes, 5-Minute Candles & Isolated Position Registration (`4/4` Commodities)
Executed via `smartapi.load_master()` + live read-only `SmartAPI` + isolated `monitoring.set_position()` (`post_fix_regression_results.json`):
- **Master Cache:** `runtime/angel-instrument-master.json` (`43,452,824` bytes, `169,256` validated rows, refreshed `2026-12-15T15:05:32Z`). Cold disk parse `476.8 ms`, warm in-process hit **`1.4 ms`** (`master is master2 == True`). Corrupt download fallback verified in unit test (`test_smartapi_allows_over_30mb_only_when_requested_and_validates_master`).
- **Live MCX Quotes (`84.9 ms`, `4` fetched / `0` unfetched) & 5-Minute Candles (`49` bars each) + Isolated Registration (`4/4` active):**
  - **Natural Gas:** `NATURALGAS28DEC26FUT` (token `578249`, exp `2026-12-28`) — LTP **₹360.9** (`15-Dec-2026 20:40:47`), `49` bars (`2,015.5 ms`), registered `MCX:NATURALGAS28DEC26FUT`.
  - **Crude Oil:** `CRUDEOIL18DEC26FUT` (token `576264`, exp `2026-12-18`) — LTP **₹7,044.0** (`15-Dec-2026 20:40:48`), `49` bars (`1,936.6 ms`), registered `MCX:CRUDEOIL18DEC26FUT`.
  - **Gold:** `GOLD05FEB27FUT` (token `559933`, exp `2027-02-05`) — LTP **₹126,241.0** (`15-Dec-2026 20:40:48`), `49` bars (`2,047.2 ms`), registered `MCX:GOLD05FEB27FUT`.
  - **Silver:** `SILVER05MAR27FUT` (token `564619`, exp `2027-03-05`) — LTP **₹151,000.0** (`15-Dec-2026 20:40:48`), `49` bars (`2,141.7 ms`), registered `MCX:SILVER05MAR27FUT`.
- Live `commodity_source_state['mcx']` also resumed cleanly (`20:40:14 IST`, `HTTP 200` SmartAPI login & historical queries for `559933`/`564619`, returning `rows: 0` strictly because the Dec 9 FOMC window `00:20–01:36 IST` fell outside MCX market hours).

### B. Event-Level Deduplication, L1->Award Monitoring & Noise Replays
- **L1->Award Monitoring:** Replayed L1 bid (`KEC`, `Tender No. PGCIL-765KV-PKG4`) followed by *"Further to our earlier intimation, KEC International has received the Letter of Award for Tender No. PGCIL-765KV-PKG4..."* -> transitioned `lowest_bidder -> awarded`, `status='confirmed'`, `same_catalyst_id=True`, `notice_warranted=True`. Genuine negations (*"has not received"*, *"was earlier awarded"*) remained rejected (`None`).
- **Adverse Active Position (`undetermined` Materiality):** Filled `4/5` daily alert slots on a long `KEC` position; adverse `potentially_negative` alert with `financial_materiality='undetermined'` claimed the reserved `position_risk` slot and delivered (`1/1` mocked `telegram_send`).
- **Real `MPS Limited` PDF + XBRL Replay:** Both live `MPS Limited` rows (`REG30_Stock_Exchange_Incorp_Sing.pdf` + `REG30_Restructuring_...xml`) deduplicated to **`1`** alert (`mps_deduped_to_single_alert: true`), while two genuinely different `KEC` contracts within 6h (`₹400 Cr PGCIL-101` vs `₹650 Cr NTPC-202`) and a `KEC` L1->Award stage transition (`lowest_bidder` vs `awarded`) were **all preserved** (`distinct_contracts_both_preserved: true`, `l1_to_loa_transition_both_preserved: true`, `total_enqueued_level2: 5`).
- **Noise Suppression:** `SWARA` trademark (`filtered_administrative` / `suppress`), `ASITCFIN` maturing 10.5% NCD redemption (`suppress` / `administrative`, no restructuring mislabel), and `ICICILIFE` ESOP (`filtered_administrative` / `suppress`).

### C. Why Zero Commodity Notifications Were Delivered (Full Trace + Dry-Run Proof)
1. **End-to-End Trace Across All `14` Live `commodity_alerts.assess()` Items:**
   - **Outbox (`live_alerts`):** **`0`** rows with `commodity_notice` had ever been enqueued. Delivery wiring (`queue_commodity_alerts() -> enqueue_alert() -> deliver()`) was intact; all `14` items were filtered upstream at `live_paper.py:474` (`if not item['fresh'] or (item['importance'] != 'high' and not position_preliminary): continue`):
     - **Age gate (`fresh <= 12h`):** `10 / 14` items were historical (`>5` days old: Dec 10 EIA gas, Dec 9 EIA crude, 8 FOMC releases Jul–Dec 9), and `2 / 14` date-only news leads (OFAC sanctions, Cheniere FID) had `as_of=None` (`fresh=False`).
     - **Importance gate (`importance == 'high'`):** The `2` Dec 15 Open-Meteo weather revisions (`+4.6%` / `-5.9%`) were genuinely below the high-significance HDD thresholds (`importance='watch'`); EIA natural gas storage lacked automatic pre-release consensus (`importance='context'`); EIA crude (`+2.36` vs `-1.81` seasonal median) could not satisfy `confirm and abs(delta) >= 3` because gasoline/distillate WoW deltas were `null`; and FOMC `position_preliminary` required an active opposing MCX position (previously blocked by the 30 MB master crash).
   - **Age limit / daily cap:** Neither `held_age_review` (`12h` commodity cap) nor the `20/day` cap dropped any commodity alert because `0` reached the outbox.
2. **Isolated Dry-Run Delivery Proof (Zero Live Telegram Spam):**
   - In an isolated `commodity.sqlite3` + `live.sqlite3` with a fresh (`-20 min`) Freeport LNG unplanned outage (`official_publisher_detail`) and an active long `NATURALGAS28DEC26FUT` position, `queue_commodity_alerts()` -> `enqueue_alert()` -> `deliver()` (mocked `telegram_send`) produced **`1` sent alert** (`state='sent'`, `message_id=888`):
     > `Active position risk · NATURALGAS28DEC26FUT` / `Commodity · Natural Gas` / `🔴 FREEPORT LNG PROVIDES UPDATE ON UNPLANNED OUTAGE` (`NYMEX Henry Hub`, exact IST timestamp, mechanism, Watch caveats, official source link).

### D. Automated Tests & Preserved Experiment Hashes
- **Modified-Module Unit Suite (`92` tests across `test_smartapi`, `test_validation_fixes`, `test_live_paper`, `test_product`, `test_news_importance`, `test_prospective`, `test_monitoring`, `test_commodity`):** **`92 / 92` passed (`14.768s`, `0` failures)**.
- **Research Experiments (`.venv-research` `tests.test_research_experiments`):** **`8 / 8` passed (`30.314s`)**.
- **Frontend Build (`npm.cmd run build`):** **`1600` modules transformed (`9.66s`)**.
- **Preserved Experiment SHA-256 Hashes (`4/4` Bit-for-Bit Match):**
  - `research/results/current/scorecard.json`: `4eadce043f3140e5e25d325b11afb7004770dfb18a1ae932462502ab4d50b3d5`
  - `research/results/current/experiments.json`: `4e0b281577e6a0ac77eaf79c7f2de75c14f4ff8bf0b2c64bdebff1bb893e52c4`
  - `research/results/historical-expansion/scorecard.json`: `d0b5e9ae892f7cfead080ae8c296cade4b2f4d6a6086d4651a4074f5b9e33758`
  - `research/results/historical-expansion/experiments.json`: `a1bde845e524cc749af654b7e889ea12488d3c53333e016f2fae0c26e23747ae`

---

## 3. Actual Remaining Defects & Operational Notes

1. **Pre-Existing Unrelated Unit Test Failures (3 of 295 in full `.venv` discovery):** `tests/test_intelligence_cycles.py` (2 errors: closed-file `HTTPError` mock & Groq `invalid_schema` fallback) and `tests/test_runtime_business.py` (1 failure on `steel-safeguard-2025` memory retrieval) — pre-existing in untouched files; not introduced by these 5 fixes.
2. **Ongoing `epc.sqlite3` Growth (`4.97 GiB`):** Removing the 39 MB master artifact leak eliminated the main bloat driver, but `epc.sqlite3` still grew `+5.37 MB` over `2.48 min` during active collection/outcome candle ingestion. Monitor `C:` free space (`11.07 GiB` now) during the 5 trading sessions; archive/prune raw binary PDFs if needed after observation.
3. **EIA Crude First-Week WoW Dependency:** Live `psw01.2.csv` carries only the single current release week (`0/9` direct WoW deltas); WoW deltas (`9/9`) will populate automatically starting on the next weekly EIA release (`16 Dec 2026`) using the retained prior-week `crude_oil` snapshot.
4. **Unchanged External / Free-Tier Constraints:** OPEC & BLS CPI remain `HTTP 403 Forbidden` (not bypassed); free-tier Gemini/Groq daily/RPM ceilings still throttle burst deep research; `0` independently verified predictive labels exist (`level3` and `real_trading` remain disabled).
5. **Ready for 5 Trading Sessions of Real Observation:** Live backend `PID 20272` (`http://127.0.0.1:3000`, `22/22` workers alive, `backend_matches_disk: true`) is operational. Refresh any already-open browser tab to pick up the new built frontend bundle.
