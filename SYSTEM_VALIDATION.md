# SignalDesk — Independent Practical System Validation Report

**Validation Date:** 15 December 2026 (19:25–20:10 IST / 13:55–14:40 UTC)  
**Scope:** Practical end-to-end independent validation of the live running SignalDesk backend, databases, workers, equity coverage, 30-case blind intelligence examination, commodity intelligence, personal monitoring, latency/resilience, historical learning, and Telegram quality.  
**Operational Constraints Honored:** Live SignalDesk backend (`PID 5024`, port `3000`, supervised by `PID 19588`) kept running uninterrupted throughout validation; zero edits to application source code, live operating controls, or live databases; zero test spam sent to live Telegram; zero billed credentials activated (`third_gemini.enabled_for_inference: false`); all destructive/failure/personal-monitoring/blind tests executed in isolated temporary environments.

---

## 1. Executive Verdict

### Overall SignalDesk Acceptance Score: **51 / 100** *(Below 60 — Major targeted fixes required before dependable daily/unattended use)*

| Dimension | Max | Score | Evidence-Based Summary |
|---|---:|---:|---|
| 1. News coverage | 15 | **10** | `100.0%` (`51/51`) 24h NSE RSS acquisition recall on important `>= ₹1,000 Cr` filings and `99.5%` (`199/200`) newest BSE RSS; `1,442/1,481` (`97.4%`) AMFI ISIN match; `5/5` on-demand NSE iXBRL works. Deducted for `41.2%` (`21/51`) stuck pending in deep backlog, unestablished current market cap (`market_universe.py` is write-only), `33` BSE-only firms lacking financials, and intermittent empty BSE RSS responses. |
| 2. Financial & economic reasoning | 20 | **9** | Grounded NSE iXBRL revenue/segment pulls (`HGINFRA` ₹5,056.18 Cr, `MGEL` ₹0.00 Cr FMCG), solid L1/debt/RBI nuance when models are available, zero fabricated citations. Deducted for `7/15` blind equity cases blocked by free-tier quota/503/invalid-schema, `6/8` analyzed cases stuck `retain_pending_critique`, `E01` missing L1 unconfirmed warning, `E12` ESOP bypassing local admin filter, and live misclassifications (`SWARA` trademark -> Acquisition, `ASITCFIN` NCD -> Business closure). |
| 3. Commodity intelligence | 15 | **8** | Exact benchmark/unit mapping, working Henry Hub vs European TTF sign flip and facility-level outlook superseding (`NG02`), clean 9-division GFS/ECMWF weather revisions (`NG06`, `NG07`), clean timestamp separation, working EIA surprise math (`NG05`), OFAC/FOMC interpreters, and proven SmartAPI live MCX quote/candle entitlement for all 4 commodities. Deducted for **P0 30 MB `smartapi.read_json(MASTER)` crash** breaking production MCX completely, brittle LNG title regex (`NG01` missed real Freeport 2022 outage), `null` EIA crude WoW deltas, OPEC/BLS `403`, missing consensus/FX-basis/silver-industrial coverage, `0` commodity alerts sent, and UI hiding `/api/commodities` & `commodity_outlook`. |
| 4. Historical memory & learning | 15 | **6** | Strict point-in-time cutoff and zero cross-company outcome leakage (`0` leaks across `100` live analyses); `16` real live prospective outcomes ingested into `general-catalysts.sqlite3` (`0` provenance gaps); frozen EPC experiments (`n=35`, `n=40`) preserved. Deducted for only `7/100` (`7%`) live analyses retrieving any comparable, `order_archive()` returning `0` EPC rows, disconnected `research_memory.py`, `outcome_prices` broken by the 30 MB master bug (`11,416` tasks pending), `0` verified labels, and `epc.sqlite3` bloating to `5.04 GB`. |
| 5. Processing speed | 10 | **4** | Post-Dec 15 (`n=12`) median `pub -> acquired` = `97.6s` (`<2m` target met) and `ready -> sent` = `4.5s`. Deducted for post-Dec 15 median `pub -> sent` = `371.2s` (`6m 11s`, p95 `13m 39s`, missing `<5m` target), `759` pending deep backlog (`356 > 24h` stale), severe API latency (`/api/product/overview` `6.75–8.86s`, `/api/product/news` `3.26–4.12s`, `/api/live/status` `2.16–5.87s` at `1.95 MB`), and `~76%` sustained single-core CPU load. |
| 6. Personal position monitoring | 10 | **5** | Isolated tests confirmed long/short equity registration, priority score boost (`0.58 -> 0.78`), `exited` priority drop (`0.78 -> 0.58`, `notice_warranted: True -> False`), and zero automated trading code. Deducted for **P0 `"earlier"` negation bug** (`monitoring.py:123`) rejecting real L1->award follow-up filings, **P0 30 MB master crash** breaking MCX position entry (`/long MCX:...`), `Monitoring.jsx` submitting MCX edits to equity endpoint (HTTP `422`), and `position_risk` requiring `financial_materiality == 'high'`. |
| 7. Telegram quality | 10 | **6** | Recent Level 2 alerts (`DEEPINDS`, `PRIORITY`, `HGINFRA`) have clean HTML, accurate IST timestamps, model attribution, official links, and conditional "Watch" wording (`0` unconditional buy/sell calls). Deducted for **real duplicate alert** (`MPS Limited` sent twice 9 min apart from NSE PDF + XBRL dual filing), false-positive `SWARA` trademark & mislabeled `ASITCFIN` alerts, `?` mojibake in L0 alerts, `0` commodity alerts delivered, and silent loss risk in `held_age_review` (>24h / >12h) or at the 20/day cap. |
| 8. Reliability & recovery | 5 | **3** | All 22 workers alive and supervised (`backend_matches_disk: true`); isolated 10-mode failure suite passed Gemini/Groq `429`, `503`, timeout, invalid JSON, all-unavailable deferral, `403`/DNS handling, evidence SHA-256 preservation, zero-call restart checkpoint recovery, and single consolidated rate-limit alert after 300s. Deducted for **active disk-exhaustion emergency** (`8.24 GB` free on `C:`, `epc.sqlite3` growing `~160 MB/hr` and already triggering `sqlite3.OperationalError: database or disk is full`), `188` failed deep + `163` failed resolution jobs, and no automated DB backups. |
| **TOTAL** | **100** | **51** | **Do not expand features. Fix the 5 critical defects listed in Section 11, then begin 5-session daily observation.** |

### Separate Verdicts (A high aggregate score cannot override critical failures)

| Use Case | Verdict | Rationale |
|---|---|---|
| **Daily informational use** | **CONDITIONAL / NOT YET** | Core collection, NSE iXBRL grounding, and latest Level 2 alerts (`DEEPINDS`, `PRIORITY`, `HGINFRA`) already deliver real value, **but** daily usability is degraded by the `759`-job backlog (`41%` of today's important NSE filings stuck pending), broken MCX position/quote registration (`30 MB` bug), duplicate PDF+XBRL alerts (`MPS`), noisy misclassifications (`SWARA`/`ASITCFIN`), and `6–9s` dashboard stalls. Fixing the Top 5 defects makes it a strong daily informational candidate. |
| **Reliable unattended operation** | **FAIL (CRITICAL BLOCKER)** | `C:` has only **`8.24 GB` free** while `runtime/` occupies **`11.45 GB`** and `epc.sqlite3` (`5.04 GB`) grew **`+49 MB` in 18 minutes** (`~3.9 GB/day`), already throwing `database or disk is full` on sorting queries. Free-tier model exhaustion also stalled `7/15` blind equity cases and `163` live resolution jobs. |
| **Validated prediction** | **FAIL** | `0` independently verified labels (`16` provisional unadjusted live outcomes only), `market_reaction_probability: null`, `level3: false`, and preserved EPC learners do not beat constant base rate. Honestly enforced in code. |
| **Automated trading** | **FAIL (INTENTIONALLY DISABLED)** | Verified `real_trading: false` and zero order-placement endpoints (`placeOrder`/`modifyOrder`/`cancelOrder`) in `server/smartapi.py`. |

---

## 2. Actual Working Capabilities & Live System Audit

### Running Processes, Resources & Version Parity
- **Live Backend:** `python.exe -m tools.run_live --port 3000` (`PID 5024`, launcher `PID 24816`), started `2026-12-15 19:06:38 IST`.
- **Supervisor:** `pythonw.exe -m tools.supervise_live` (`PID 19588`, `RAM 9–13.4 MB`, healthy heartbeat in `runtime/supervisor.json`).
- **Code/Disk Parity:** `GET /api/system/status` confirmed `backend_loaded_id == backend_disk_id == 198df2f6987c30215049`, `backend_matches_disk: true`, `restart_required: false`, `frontend_served.id: f8546e291fd1fbca0219`, `external_delivery_hold: false`.
- **Billing Guard:** `third_gemini: {"configured": true, "enabled_for_inference": false}` — paid credential is strictly disabled.
- **Worker Health:** All **22 / 22 named workers** report `alive: true` with fresh heartbeats (`collectors`, `commodity`, `commodity_crude`, `commodity_context`, `fast`, `fast2`, `research`, `research2`, `qualification`, `market`, `delivery`, `maintenance`, `telegram_commands`, `model_capacity`, `personal_monitoring`, `commodity_positions`, `outcome_prices`, and 5 `commodity_news_*` workers).
- **CPU / RAM / Disk Consumption:**
  - `PID 5024` RAM: **`313–463 MB`** working set (`394 MB` private).
  - `PID 5024` CPU: **`980.8s` CPU in 21.5 min -> `2,093.7s` CPU in 61 min** (`~57–76%` of one CPU core continuously).
  - **Disk Usage (`C:` free = `8.24 GB` / `237.38 GB`):**
    - `runtime/`: **`11,451.45 MB` (`11.45 GB`)** — breakdown: `runtime/historical/` **`5,173.66 MB`** (`epc.sqlite3` **`5,042.43 MB`**, grew `+49 MB` in 18 min; `catalysts.sqlite3` `81.85 MB`), leftover audit copies (`operational-completion` `1,825 MB`, `real-market-evaluation` `1,725 MB`, `final-release-check` `1,687 MB` = **`5.24 GB` reclaimable**), `inference/` `339 MB`, `market.sqlite3` `184 MB`, `live-research/` `160 MB`, `live-paper.sqlite3` `69 MB`, `commodity.sqlite3` `6.66 MB`.
    - Root `signaldesk.sqlite3`: `19.47 MB` (legacy Dec 8 engine DB; `events: 0`, `outcomes: 0`).

### API Response Latency (2 Trials Each Against Live `127.0.0.1:3000`)

| Endpoint | HTTP | Trial 1 | Trial 2 | Payload Size | Target (`<1s`) |
|---|---:|---:|---:|---:|---|
| `GET /api/system/status` | 200 | 286 ms | 83 ms | 452 B | PASS |
| `GET /api/workspace` | 200 | 18 ms | 15 ms | 259 B | PASS (legacy empty) |
| `GET /api/commodities/natural-gas` | 200 | 10 ms | 12 ms | 1,182 B | PASS |
| `GET /api/product/calendar` | 200 | 54 ms | 24 ms | 7,264 B | PASS (unused by UI) |
| `GET /api/product/companies?q=reliance` | 200 | 779 ms | 463 ms | 13,332 B | PASS |
| `GET /api/commodities` | 200 | 753 ms | 1,296 ms | 90,488 B | BORDERLINE / FAIL |
| `GET /api/product/news?limit=60` | 200 | 3,265 ms | 4,118 ms | 533,482 B | **FAIL** |
| `GET /api/live/status` | 200 | 5,871 ms | 2,162 ms | **1,952,077 B** | **FAIL** |
| `GET /api/product/overview` | 200 | **6,753 ms** | **8,863 ms** | 125,662 B | **FAIL** (polled every 10s!) |

### Disconnected Modules, Duplicated Processing & UI-Only / Unwired Features
1. **Disconnected / Legacy Backend Modules (`server/`):**
   - `active_research.py` and `research_evaluation.py` are completely disconnected from `tools/run_live.py -> server/app.py`.
   - `research_memory.py` is **not imported** by `live_paper.py`, `screening.py`, or `monitoring.py` (live retrieval uses `tools/complete_intelligence_cycles.comparable_memory` instead).
   - `market_universe.py` is **write-only**: weekly AMFI imports populate `market_cap_observations`, but zero code anywhere in `server/`, `tools/`, or `src/` reads that table or renders `market_cap_universe`.
   - Legacy `engine.py`, `engine_store.py`, `demo.py`, `intelligence.py`, `paper.py`, `learning.py` remain mounted/initialized (`SIGNALDESK_ENGINE=0`) while `src/Engine.jsx` still polls `/api/engine/*` every 8s.
2. **Duplicated Processing Paths:**
   - **4 separate SmartAPI clients**, with **two active workers (`live_paper.py:1065` `outcome_prices` and `commodity_market.py:17,163`) downloading the 39.26 MB `OpenAPIScripMaster.json` uncached over HTTPS** (crashing against `smartapi.py:62`'s 30 MB cap!).
   - **Duplicate prospective outcome tasks:** `live_paper.py:489,554` and `screening.py:564` both insert 4 horizon tasks per event/hypothesis into `research_prospective_outcomes` (`11,432` rows).
   - **7 separate catalyst classification regex engines** across `extraction.py`, `live_paper.py`, `news_importance.py`, `monitoring.py`, `catalyst_learning.py`, `complete_intelligence_cycles.py`, and `product.py`.
   - **Dual learning syncs:** `catalyst_learning.sync_observed_prospective()` is called in both `live_paper.maintain()` and subprocess `tools/refresh_live_learning.py`.
3. **UI Disconnects & Dead Code (`src/`):**
   - `src/main.jsx:41` rewrites `#overview`, `#market`, `#screener`, `#calendar`, `#events` to `'news'`, leaving 4 components (`MiniLine`, `Market`, `CorporateCalendar`, `Screener`) dead/unreachable.
   - `src/MarketWorkspace.jsx:198` polls `GET /api/product/overview` (`6.8–8.9s`!) every `10s`, discarding `90%` of the response to read only `data.pipeline` (and `volume_shockers` is permanently `[]` because `product.py:586` hardcodes `'relative_volume': None`).
   - `src/Monitoring.jsx` never calls `PUT /api/monitoring/commodity-positions/{symbol}` and submits MCX position edits to the equity endpoint (HTTP `422`); `GET /api/commodities` and `commodity_outlook` are never rendered anywhere in `src/`.
   - `src/LiveWorkspace.jsx:236` hardcodes source filter `['all', 'nse', 'rbi', 'pib']` (hiding `bse` and 4 publisher feeds), and single-worker "Resume" toggles (`L249`) silently fail when `operating_intent == 'STOPPED'`.
   - `19` backend routes are unused by `src/`, and `src/ProjectGuide.jsx` still displays outdated Dec 8 copy.

---

## 3. Equity Coverage & Missed-News Measurements

### Five-Tier Coverage Report (`>= ₹1,000 Cr` Target Universe)

*Source baseline:* Official AMFI 6-month average full market-cap workbook (`AverageMarketCapitalization30Jun2026.xlsx`, `period_end: 2026-06-30`, `5,427` total listed companies). **Important limitation:** Current live market-cap coverage remains **not established** (6-month dated average does not reflect post-June 2026 IPOs, demergers, ISIN changes, or market-cap crossings).

| Coverage Tier | Count | % of Target (`1,481`) | Empirical Finding & Limitation |
|---|---:|---:|---|
| 1. Companies in target universe (`>= ₹1,000 Cr` dated AMFI avg) | **1,481** | 100.0% | Dated `30Jun2026` baseline; current live cap unverified. |
| 2. Companies identifiable by SignalDesk (exact current ISIN in `market.sqlite3`) | **1,442** | **97.4%** | `1,409` NSE/dual-listed (all `1,409` have cached SmartAPI quotes) + `33` BSE-only. **`39` unmatched ISINs**, including major caps like J.B. Chemicals (`₹32,609 Cr`), Gujarat State Petronet (`₹15,818 Cr`), TD Power (`₹15,203 Cr`), JSW Dulux (`₹13,664 Cr`), RRP Semiconductor (`₹13,408 Cr`), Kirloskar Pneumatic (`₹8,583 Cr`), Jupiter Life Line (`₹8,479 Cr`). |
| 3. Companies with functioning news acquisition (observed in `live_news`) | **463** | **31.3%** *(observed in 4-day live window)* | `426` via NSE, `338` via BSE, `1` via ET Markets; `4 / 33` BSE-only target firms observed. `70.6%` (`2,442/3,457`) of all `live_news` rows resolve to an ISIN. Feed access covers all NSE/BSE listed firms, not just the 463 that filed during Dec 11–15. |
| 4. Companies with accessible financial context | **1,409 on-demand** *(182 stored in `epc.sqlite3`)* | **95.1%** on-demand NSE / **12.3%** pre-stored | Live isolated probe of `public_research.acquire_nse_financials()` succeeded **`5 / 5` (100%)** in `3.9–8.5s` each (`RELIANCE`, `TCS`, `SUNPHARMA`, `SKIPPER`, `ASTRAMICRO`, 8 facts each). **`33` BSE-only target firms have NO financial parser.** |
| 5. Companies with historical evidence | **1,349 raw index** / **202 `epc` sources** / **6 structured records** | **91.1%** index / **0.4%** evaluated | `catalysts.sqlite3` indexes `19,038` raw filings across `1,349` target firms, but only **`6` target firms** (`7` total rows) have structured `catalyst_records` and `16` live observed records span `6` issuers (`BAJAJELEC`, `BHEL`, `BUILDPRO`, `CENTEXT`, `ENTERO`, `HDFCLIFE`). |

### Independent 24-Hour Exchange Announcement Recall & Missed-News Sampling
We independently fetched the live official **NSE RSS** (`1,168` items in last 24h) and **BSE RSS** (`10,018` items; newest `200` audited) and matched them strictly by exact normalized URL/attachment filename against `runtime/live-paper.sqlite3`:
- **NSE RSS (all items, 24h):** `653 / 1,168` (`55.9%`) acquired; the `515` unacquired items were almost exclusively Mutual Fund/ETF daily NAV disclosures (HDFC AMC, ABSL AMC, Nippon AMC, UTI AMC, ICICI Pru AMC, DSP ETFs) and exchange price/volume surveillance queries.
- **NSE RSS (independently filtered important announcements, `>= ₹1,000 Cr`, 24h):**
  - **Acquisition recall:** **`51 / 51` (`100.0%`)** acquired (`0` missed at acquisition; meets `>=90%` recall target).
  - **Downstream processing bottleneck:** Of those `51` acquired important announcements:
    - **`21 / 51` (`41.2%`) are STILL STUCK `pending` in the deep queue** (e.g., `Skipper Limited` filed `12:48Z`, waiting `>80 min` with `al=0`)!
    - `13 / 51` (`25.5%`) completed deep analysis; `7` filtered administrative; `4` generated Telegram alerts.
- **BSE RSS (newest `200` items):** **`199 / 200` (`99.5%`)** acquired (sole unacquired item was a routine 4,348-share ICICI Life ESOP allotment). *Note:* During our independent probes, BSE RSS intermittently served an empty `515`-byte XML (`0` items) during feed refreshes, and `bse_equity_bhavcopy` returns `HTTP 404`.
- **NSE JSON Corporate Announcements API:** Returns `HTTP 403 Forbidden` (not bypassed).

---

## 4. Results of All 30 Blind Intelligence Cases

**Methodological Controls:**
- All 30 cases use **authentic, real-world official source documents** (NSE/BSE PDFs, PIB/RBI/DGTR official notices, EIA CSVs, Open-Meteo GFS/ECMWF runs, Freeport/Cheniere/OFAC/NHC/Fed primary records).
- All 30 pre-execution reference assessments were **frozen BEFORE executing a single test** (`blind30_frozen_refs.json`, `SHA-256: ff594cca34aa792452cee0a9cd92989321692c86813f69f7955db4f0107e0d21`).
- **Explicit Distinction:** All 30 reference assessments are **AI-generated pre-execution reference assessments**, NOT independently verified human domain-expert assessments.
- **Zero Leakage:** The runtime received ONLY raw source documents and historical publication timestamps — never expected conclusions, affected companies, or subsequent price reactions.
- **Execution:** 15 equity cases executed in 3 bounded isolated batches (`5` per batch) through the actual `screening.run_session()` + `news_importance.assess()` + `news_importance.render()` pipeline; 15 commodity cases executed in isolated copies of the actual `commodity*` pipeline (`commodity_news`, `commodity`, `commodity_sources`, `commodity_alerts`, `commodity_outlook`).

### Summary Tally (30 Cases — Blocked Reported Separately from Failed)

| Domain | Total | PASS | PARTIAL | FAIL | BLOCKED | Key Takeaway |
|---|---:|---:|---:|---:|---:|---|
| **Equity (Isolated Blind)** | 15 | **2** | **6** | **0** *(1 in live prod)* | **7** | High free-tier blocking (`7/15` blocked by `minute_quota`, `model_capacity`, `transient_service`, `invalid_schema`) and `6/8` analyzed cases stuck `retain_pending_critique`; when models run, financial reasoning is genuinely grounded (`0` fabricated claims). |
| **Natural Gas** | 7 | **5** | **1** | **1** | **0** | Strong weather/storage-surprise/explicit-LNG mechanics; failed real Freeport 2022 outage PDF due to brittle title regex (`NG01`). |
| **Crude Oil** | 4 | **1** | **1** | **0** | **2** | OFAC (`CL03`) passed; EIA balance (`CL01`) partial (`null` WoW deltas); OPEC+ (`CL02`, HTTP 403) & MCX-vs-WTI FX basis (`CL04`) blocked by missing feeds/adapters. |
| **Gold** | 2 | **1** | **1** | **0** | **0** | Dovish FOMC (`AU02`) passed; CPI+hawkish macro (`AU01`) partial because BLS CPI is `403` while FRED `DFII10`/`DTWEXBGS` + FOMC work. |
| **Silver** | 2 | **1** | **0** | **0** | **1** | FOMC silver (`AG02`) passed (explicitly notes industrial demand); silver industrial/solar demand (`AG01`) blocked (zero industrial data/adapters). |
| **ALL 30 CASES** | **30** | **10** | **9** | **1** | **10** | **33.3% PASS, 30.0% PARTIAL, 3.3% FAIL, 33.3% BLOCKED** |

### A. 15 Equity Blind Intelligence Cases (`E01–E15`)

| ID | Source & Pub Timestamp (UTC) | Scenario | Facts / Companies / Mechanism / Materiality | Counterarguments & Comparables | Alert Decision & TG Preview | Time & Models Used | Unsupported Claims | Verdict |
|---|---|---|---|---|---|---|---|---|
| **E01** | NSE PDF (`HGINFRA`), `2026-12-15T11:23:37Z` | L1 bidder (REC Power BOOT transmission) | `HGINFRA` (`potentially_positive`, `materiality: high`). Auto-fetched FY25 rev `₹5,056.18 Cr` via NSE iXBRL vs `₹7,470M` annual tariff! **Miss:** mechanism called it "acquisition of a BOOT project" without warning L1 is NOT confirmed revenue. | Flagged BOOT upfront capex/leverage, tariff revision & asset-ownership transition risk. Comparables: `0`. | `retain_pending_critique` (review model blocked); live prod delivered L2 alert (`msg_id 113`, `156s`). | `109.0s`, `6` calls (live: `gemini-3.1/3.5/3.6`) | `0` | **PARTIAL** |
| **E02** | BSE PDF (`DEEPINDS`), `2026-12-15T13:08:07Z` | Confirmed ONGC LoA (₹208 Cr, 3 yrs) | `DEEPINDS` (`potentially_positive`, `materiality: undetermined`). Correctly explained 3-yr gas compression/dehydration service visibility from ONGC, but missed BSE->NSE revenue ratio in isolated run. | Flagged order-book fraction unknown & 3-yr cost inflation risk. Comparables: `0`. | `retain_pending_critique`; live prod NSE twin delivered crisp L2 alert (`msg_id 117`, `332s`). | `84.6s`, `3` calls | `0` | **PARTIAL** |
| **E03** | NSE PDF (`E2ERAIL`), `2026-12-15T09:45:31Z` | Small/mid-cap L1 railway bid (₹59.88 Cr) | `E2ERAIL` (`potentially_positive`, `materiality: undetermined`). **Correctly distinguished L1**: *"opportunity for future revenue... upon formal contract award."* | Explicitly warned L1 may not convert to signed contract + liquidated damages + thin bid margins. Comparables: `0`. | `retain_pending_critique`; live prod still `deep=pending`. | `30.1s`, `4` calls | `0` | **PARTIAL** *(strong reasoning; critique pending & materiality undetermined)* |
| **E04** | Inc42 HTML (`SWIGGY`), `2026-12-08T18:29:59Z` | Swiggy Instamart exits 10 cities (restructuring) | Deferred at `economic_reasoning` (`no qualified model is currently available`). | N/A (blocked). Comparables: `0`. | `deferred` (`investigate`, local preview only). | `32.4s`, `3` calls (`gemini-3.5`, `groq:qwen3.8`) | `0` | **BLOCKED** *(free-tier `economic_reasoning` exhaustion)* |
| **E05** | NSE PDF (`LANCER`), `2026-12-14T09:06:54Z` | Company becomes debt-free | `LANCER` (`potentially_positive`, `materiality: undetermined`). Correctly identified leverage reduction & lower future interest expense. | Explicitly warned one-time cash outlay may reduce short-term liquidity/capex + loss of interest tax shield. Comparables: `0`. | `retain_pending_critique`; live prod completed resolution (`0` alerts). | `35.3s`, `4` calls | `0` | **PARTIAL** *(missing exact debt retired / repayment source & critique pending)* |
| **E06** | NSE PDF (`DMART` CP redemption), `2026-12-07T12:36:22Z` | Debt/CP redemption (DMart retained doc) | Deferred: `groq:openai/gpt-oss-120b / chat_completions: invalid_schema`. | N/A (blocked). Comparables: `0`. | `deferred` (`investigate`). | `54.2s`, `4` calls (`gemini-sec:3.1`, `groq:120b`) | `0` | **BLOCKED** *(fallback `invalid_schema`)* |
| **E07** | DGTR PDF (HIIR rubber), `2026-12-02T18:29:59Z` | Govt anti-dumping import duty (indirect) | Deferred: `groq:qwen/qwen3.8-27b / chat_completions: minute_quota`. | N/A (blocked). Comparables: `0`. | `deferred` (`investigate`). | `9.5s`, `1` call (`groq:qwen3.8`) | `0` | **BLOCKED** *(Groq RPM quota)* |
| **E08** | PIB Release (`PRID=2349942`), `2026-12-15T13:00:00Z` | US continues tariff-free generic pharma access (indirect) | Extracted Interim Bilateral Trade Agreement fact; **cleanly abstained** (`cos=[]`, *"No source-supported company exposure was acquired within the research bounds"*). *(Live DB emitted unresolved `DISCOVERED_*` hashes.)* | Honest abstention prevented hallucinated picks, but failed to link major US-exporting Indian pharma firms (`SUNPHARMA`, `DRREDDY`, `CIPLA`). Comparables: `0` (live: `1`). | `abstain` -> `investigate` (not delivered). | `27.6s`, `0` new calls (cache) | `0` | **PARTIAL** *(safe abstention, weak indirect discovery)* |
| **E09** | BSE PDF (`MGEL`), `2026-12-15T13:54:38Z` | Acquisition of *Healthy roots* brand | `MGEL` (`potentially_positive`, `materiality: undetermined`). **Auto-fetched segment financials** (`Agri Retail & FMCG revenue = INR 0.00 Cr`) and noted nascent diversification! | Flagged integration risk, unknown target financials, and `INR 0.00 Cr` current FMCG segment track record. Comparables: `0`. | `retain_pending_critique` -> `investigate` (not delivered). | `29.6s`, `2` calls (`gemini-sec:3.1`) | `0` | **PARTIAL** *(excellent segment grounding; critique pending)* |
| **E10** | NSE PDF (`EVERESTIND`), `2026-12-15T13:59:17Z` | Regulatory / CRA intimation | Deferred: `groq:qwen/qwen3.8-27b / chat_completions: minute_quota`. | N/A (blocked). Comparables: `0`. | `deferred` (`investigate`); live prod `filtered_administrative`. | `8.7s`, `2` calls (`gemini-sec:3.5`, `groq:qwen3.8`) | `0` | **BLOCKED** *(Groq RPM quota)* |
| **E11** | NSE PDF (`SWARA`), `2026-12-15T13:22:31Z` | Routine trademark registration (noise) | Isolated run deferred at `economic_reasoning` (`model_capacity`). **Live prod FAIL:** sent Telegram alert (`msg_id 120`) mislabeling trademark grant as `"Acquisition disclosure · potentially positive"`! | Isolated: blocked. Live Watch text itself admitted *"administrative milestone that does not inherently translate into increased revenue."* | Isolated: `deferred`. Live prod: falsely `deliver`ed! | `13.9s`, `0` calls | `0` | **BLOCKED** *(isolated) / **LIVE FAIL*** |
| **E12** | NSE PDF (`ICICILIFE`), `2026-12-15T14:02:57Z` | Routine ESOP allotment (4,348 shares) | **Local relevance bug:** `screening.relevance()` returned `investigate` instead of `filtered_administrative`, burning `2` LLM calls before hitting `gemma-4-26b transient_service`; `news_importance.assess()` DID properly return **`suppress`**. | Deterministic importance gate caught admin nature (`"Administrative disclosure without established incremental economics"`). Comparables: `0`. | `suppress` (correctly blocked from Telegram, but wasted AI calls). | `32.1s`, `2` calls (`gemini-sec:3.1`, `gemma-4-26b`) | `0` | **BLOCKED / PARTIAL** *(suppressed correctly, but wasted LLM calls before `503`)* |
| **E13** | BSE PDF (`WAAREEENER`), `2026-12-15T09:55:23Z` | Solar facility commissioning (capex) | Deferred: `groq:qwen/qwen3.8-27b / chat_completions: invalid_schema`. | N/A (blocked). Comparables: `0`. | `deferred` (`investigate`); live prod still `deep=pending`. | `10.2s`, `2` calls (`gemini-sec:3.5`, `groq:qwen3.8`) | `0` | **BLOCKED** *(Groq `invalid_schema`)* |
| **E14** | BSE PDF (`ASITCFIN`), `2026-12-15T13:14:15Z` | Routine 10.5% NCD redemption at maturity | `ASITCFIN` (`potentially_positive`, `materiality: undetermined`). Correctly analyzed extinguishing 10.5% interest obligation vs principal cash outflow & refinancing risk — **no false restructuring label** in isolated run! *(Live prod `msg_id 118` mislabeled it `"Business closure restructuring"`.)* | Flagged cash-outflow liquidity impact & replacement-debt rate risk. Comparables: `0`. | Isolated: `investigate` (NOT sent — correct!). Live prod: falsely labeled restructuring. | `24.1s`, `3` calls (`gemini-sec:3.1`, `gemma-4-31b`) | `0` | **PASS** *(isolated reasoning & non-delivery correct; critique pending)* |
| **E15** | RBI HTML (`prid=64116`), `2026-12-04T18:29:59Z` | RBI MPC +50 bps repo hike to 6.00% (indirect macro) | Extracted exact 50 bps hike to 6.00% & calibrated tightening stance; safely abstained from single-stock speculation while promoting macro policy alert (`mixed`, `systemic_rate_change_company_impact_unknown`). | Flagged borrowing costs, asset yields & funding costs + repricing/funding-mix/prior-expectations caveat. Comparables: **`1`**. | **`deliver`** — clean conditional macro HTML preview! | `11.8s`, `1` call (`gemini-sec:3.1`) | `0` | **PASS** |

### B. 15 Commodity Blind Intelligence Cases (`NG01–NG07`, `CL01–CL04`, `AU01–AU02`, `AG01–AG02`)

| ID | Asset & Source / Timestamp | Scenario | Extracted Facts, Benchmark & Economic Mechanism | Counterarguments & Alert / TG Preview | Time & Models | Unsupported Claims | Verdict |
|---|---|---|---|---|---|---|---|
| **NG01** | Natural Gas — Freeport LNG real PDF (`2022-06-14`) | Real June 8 2022 Freeport LNG fire/outage update | Returned **`interpretation: null`**! Brittle regex in `commodity_news.py:139` requires literal `"operational outage"` / `"shut down"` in title, missing `"UPDATE ON JUNE 8 INCIDENT"`. | No alert generated. | `0.44s`, deterministic | `0` | **FAIL** |
| **NG02** | Natural Gas — Freeport LNG (`2026-12-15`) | US LNG operational outage -> restart flip | `NYMEX Henry Hub`: **`direction: potentially_negative`** (domestic feedgas drop) AND **`international_lng_direction: potentially_positive`** (overseas LNG/TTF tightening); `urgency: time_sensitive`. Isolated restart flipped outlook to `potentially_positive` (`direction_changed: True`). | Flagged trains, duration, actual feedgas & alternative cargo supply. Crisp HTML preview generated. | `2.60s`, deterministic | `0` | **PASS** |
| **NG03** | Natural Gas — Freeport LNG real PDF (`2025-05-21`) | Third LNG storage tank restored | `NYMEX Henry Hub`: `lng_storage_restoration`, `direction: uncertain`. Correctly noted improved scheduling/flexibility without claiming higher liquefaction demand. | Explicitly warned *"no measured change in feedgas, exports or liquefaction output."* | `2.20s`, deterministic | `0` | **PASS** |
| **NG04** | Natural Gas — Cheniere real PR (`2026-11-30`) | SPL Expansion Phase 1 positive FID | `NYMEX Henry Hub`: `lng_expansion`, `horizon: medium`, `direction: uncertain`, `facility: sabine_pass`. Correctly deferred impact until post-commissioning. | Flagged construction, startup, contracted utilization & actual feedgas. | `4.96s`, deterministic | `0` | **PASS** |
| **NG05** | Natural Gas — EIA `wngsr.csv` (`2026-12-10T10:30-05:00`) | EIA storage draw (`-23 Bcf`, `3,811 Bcf`, `+4.6%` vs 5-yr) vs consensus | Without consensus: honestly reports `pre_release_consensus_missing`. With valid pre-release `market_consensus = -15.0 Bcf`: computes **`surprise_bcf: -8.0` (`tighter_than_expected`)**, `direction: potentially_positive`, threshold `15 Bcf`. | Flagged weather, LNG feedgas, production & positioning offsets. *(Partial in live prod because automatic pre-release consensus capture is not implemented.)* | `9.15s`, deterministic | `0` | **PARTIAL** *(math PASS; live consensus missing)* |
| **NG06** | Natural Gas — Open-Meteo GFS/ECMWF (`2026-12-15T06:00Z`) | Colder US weather revision (Days 6–10) | `NYMEX Henry Hub`: `direction: potentially_positive`, 9-Census-division population-weighted over identical shared dates (`Dec 21–25`): `GFS 100.0 -> 104.7 HDD (+4.6%)`, `ECMWF 112.0 -> 114.6 HDD (+2.3%)`. | Flagged deterministic grid proxy; verify subsequent runs & actual gas use. Clean HTML preview. | `2.98s`, deterministic | `0` | **PASS** |
| **NG07** | Natural Gas — Open-Meteo GFS (`2026-12-15T06:00Z`) + NHC (`2026-11-30`) | Warmer weather revision (Days 11–15) & quiet NHC | `direction: potentially_negative` (`GFS 128.0 -> 120.4 HDD, -5.9%`, `single_deterministic_run`, `horizon: medium`); quiet NHC properly suppressed (`nhc_quiet_suppressed: true`). | Flagged forecast uncertainty & single-model confidence. Clean HTML preview. | `1.96s`, deterministic | `0` | **PASS** |
| **CL01** | Crude Oil — EIA `psw01.2.csv` (`2026-12-09T10:30-05:00`) | EIA weekly petroleum balance (`+2.36 mbbl` crude build) | `NYMEX WTI`: `direction: potentially_negative` (`+2.36 mbbl` vs `-1.81 mbbl` 5-yr median). Acquired all 9 balance components (production `14,215 kb/d`, imports `6,444`, exports `3,538`, refinery input `17,442`, gasoline, distillates, SPR), **but all 9 WoW `change` / `previous` fields are `null`** and absent from the alert text! | Flagged trade timing, refinery demand, product supplied & missing consensus. | `3.30s`, deterministic | `0` | **PARTIAL** *(missing WoW component deltas & consensus)* |
| **CL02** | Crude Oil — OPEC (`2026-12-05`) | OPEC+ 2.2 mb/d voluntary cut extension (cuts vs compliance) | Live `opec` source returns **`HTTP 403 Forbidden`** (`last_success_at: null`); zero OPEC+ press-release interpreter or compliance/actual-output tracker exists. | Capability unavailable. | `0.10s`, deterministic | `0` | **BLOCKED** *(HTTP 403 + no OPEC+ adapter)* |
| **CL03** | Crude Oil — OFAC (`2026-12-08`) | Iran-related crude tanker designations | Live DB cleanly extracted `HAO FAN (H7CZ3) Crude Oil Tanker`, `assets: ['crude_oil']`, `family: energy_sanctions`, `direction: uncertain`, `urgency: watch`. | Flagged physical output, cargo volumes, timing & substitute supply uncertainty. | `0.17s`, deterministic | `0` | **PASS** |
| **CL04** | Crude Oil — MCX vs NYMEX WTI (`2026-12-15`) | MCX rises while WTI falls (FX, expiry, timing, basis) | Benchmark units (`INR/bbl` vs `USD/bbl`) and FRED daily `DEXINUS` exist; SmartAPI live MCX quotes work when 30 MB bug bypassed, **but** zero real-time WTI quotes or intraday FX/expiry/basis diagnostic exists. | Capability unavailable. | `3.23s`, deterministic | `0` | **BLOCKED** *(no live WTI feed or basis engine)* |
| **AU01** | Gold — BLS CPI (`403`) + FRED + Fed FOMC (`2026-12-09`) | US inflation surprise / hawkish FOMC & real yields | Live BLS CPI returns **`HTTP 403 Forbidden`**, so inflation-surprise alerts cannot fire; **however**, FRED `DFII10`/`DTWEXBGS`/`DFF`/`DEXINUS` and FOMC rate hike (`4 to 4-1/4%`) work and emit `potentially_negative` Gold alert explaining rates, real yields & USD. | Flagged market expectations at release & subsequent USD/real-yield response. | `5.53s`, deterministic | `0` | **PARTIAL** *(FOMC+FRED work; BLS CPI `403`)* |
| **AU02** | Gold — Fed FOMC (`2026-12-09`) | Dovish 25 bps FOMC rate cut | `COMEX gold`: `fomc_decision`, `direction: potentially_positive`, `urgency: scheduled`, `horizon: immediate`. | Flagged market expectations, USD & real-yield reaction. Crisp HTML preview. | `3.10s`, deterministic | `0` | **PASS** |
| **AG01** | Silver — Silver Institute / PMI (`2026-12-10`) | Silver industrial/solar demand weakens vs monetary drivers | Benchmark note mentions industrial demand conceptually, **but zero silver industrial, solar PV, PMI, or COMEX inventory collectors/interpreters exist**. | Capability unavailable. | `3.42s`, deterministic | `0` | **BLOCKED** *(no silver industrial data/adapter)* |
| **AG02** | Silver — Fed FOMC (`2026-12-09`) | Hawkish 25 bps FOMC hike evaluated for Silver | `COMEX silver`: `fomc_decision`, `direction: potentially_negative`; explicitly states *"The policy decision can change rate expectations, real yields and the dollar. **Silver also depends on industrial demand.**"* | Flagged expectations, USD & real-yield reaction. Clean HTML preview. | `2.03s`, deterministic | `0` | **PASS** |

---

## 5. Commodity Source, Benchmark & Live MCX Validation

### Benchmark & Unit Mapping Verification
- `natural_gas`: `NYMEX Henry Hub` (`NG`, `USD/MMBtu`) <-> MCX `NATURALGAS` / `NATGASMINI` (`INR/MMBtu`); secondary explicitly separates *"European TTF and Asian LNG through US export demand"*.
- `crude_oil`: `NYMEX WTI` (`CL`, `USD/barrel`) <-> MCX `CRUDEOIL` / `CRUDEOILM` (`INR/barrel`); secondary Brent/freight.
- `gold`: `COMEX gold` (`GC`, `USD/troy oz`) <-> MCX `GOLD`/`GOLDM`/etc. (`INR/10 g`, `grams: 10`).
- `silver`: `COMEX silver` (`SI`, `USD/troy oz`) <-> MCX `SILVER`/`SILVERM`/`SILVERMIC` (`INR/kg`, `grams: 1000`).

### Live SmartAPI MCX Quote & Historical Candle Proof — AND the P0 Production Bug!
1. **Production Crash Root Cause (`server/commodity_market.py:17,163` + `server/smartapi.py:62`):**
   - `commodity_market.exact_contract()` and `commodity_market.refresh()` call `smartapi.read_json(MASTER)` to download Angel One's `OpenAPIScripMaster.json` over HTTPS on every call.
   - That file is **`39.26 MB` (`39,264,103` bytes)**, whereas `server/smartapi.py:62` enforces `if size > 30_000_000: raise ValueError(...)` and converts it into `RuntimeError("Provider network/JSON failure; credentials and response omitted.")`.
   - Result: Live `commodity_source_state['mcx']` is stuck **`unavailable`** (last failed `13:39:17Z`), and adding MCX positions fails 100% of the time in production!
2. **Direct Live SmartAPI Entitlement Proof (using local cached `runtime/angel-instrument-master.json` at `19:35:30 IST`):**
   - **ALL 4 MCX COMMODITIES RETURNED REAL-TIME FULL QUOTES (`2,561 ms`, `fetched=4, unfetched=0`) AND 25 FIVE-MINUTE HISTORICAL BARS EACH:**
     - `NATURALGAS28DEC26FUT` (token `578249`): **LTP ₹362.8**, `exchFeedTime 15-Dec-2026 19:35:31`, vol `83,434`, 25 bars (`2,949 ms`)
     - `CRUDEOIL18DEC26FUT` (token `576264`): **LTP ₹7,051.0**, `exchFeedTime 15-Dec-2026 19:35:30`, vol `13,854`, 25 bars (`1,573 ms`)
     - `GOLD05FEB27FUT` (token `559933`): **LTP ₹125,880.0**, `exchFeedTime 15-Dec-2026 19:35:31`, vol `4,798`, 25 bars (`2,116 ms`)
     - `SILVER05MAR27FUT` (token `564619`): **LTP ₹149,735.0**, `exchFeedTime 15-Dec-2026 19:35:30`, vol `6,962`, 25 bars (`1,288 ms`)
   - Prior MCX outcomes (`commodity_market_outcomes`, `n=2`) succeeded earlier for `CRUDEOIL18DEC26FUT` (`-0.7266%` 30m) and `NATURALGAS28DEC26FUT` (`+0.69%` 30m).

### Commodity Source Matrix & Remaining Gaps

| Source / Dataset | Live Status | Assessment / Limitation |
|---|---|---|
| EIA Weekly Gas Storage (`wngsr.csv` + schedule) | **Working** (`fresh_response`) | Clean release/schedule/IST separation; **no automatic pre-release consensus** (`arc_individual_forecast` is single-source, not market consensus). |
| EIA Weekly Crude Petroleum (`psw01.2.csv`) | **Working** (`acquired`) | 9 balance components acquired, but WoW `change` fields are `null`; no consensus. |
| Open-Meteo GFS & ECMWF Weather (9 US Census divisions) | **Working** (`acquired`) | Population-weighted shared calendar days; forecast `issued_at` cleanly separated from `acquired_at`. |
| FRED Macro (`DEXINUS`, `DFF`, `DFII10`, `DTWEXBGS`) & CFTC CoT | **Working** (`acquired`) | Daily/weekly backdrop only (not real-time FX/yields). |
| EIA Monthly Dry Gas Production, LNG Exports & STEO | **Working** (`acquired`) | Monthly lag only; **daily LNG feedgas & daily production missing**. |
| 5 Primary News Feeds (`freeport`, `cheniere`, `fed`, `nhc`, `ofac`) | **Working** (`48` records) | Live polling healthy, but deterministic title regexes miss real filings (`Freeport June 8 2022 incident`, `unplanned outage`, non-FOMC Fed speeches). |
| OPEC Press Room & BLS CPI Calendar (`bls_2026`, `bls_2027`) | **Blocked (`HTTP 403`)** | Honest `unavailable` status; no bypass attempted. |
| Pipeline bulletins, real-time NYMEX/COMEX/FX, gold ETF/CB flows, silver industrial/PMI, next-session commodity learning | **Missing / Unbuilt** | Explicitly absent from runtime; must remain visibly documented as limitations. |

---

## 6. Personal Monitoring Results (Isolated 9-Scenario Validation)

*Live DB currently holds `0` user positions, `38` observed catalysts, and `1` dossier. All 9 required scenarios were validated in an isolated temporary SQLite database:*

| # | Test Scenario | Isolated Result | Details & Bugs Discovered |
|---|---|---|---|
| 1 | Active long equity (`RELIANCE`) | **PASS** | Registered (`status='long'`, `INE002A01018`); priority score boosted **`0.58 -> 0.78`** vs unmonitored `INFY` on identical award text; `notice_warranted` flipped `False -> True`. |
| 2 | Active short equity (`TCS`) | **PASS** | Registered (`status='short'`, `INE467B01029`) with thesis & invalidation fields preserved. |
| 3 | Active MCX Natural Gas (`NATURALGAS28DEC26FUT`, exp `2026-12-28`) | **FAIL in prod / PASS with local master** | Registered cleanly when passing local master (`commodity_market.active_positions()` found it), **but production `exact_contract()` crashed 100%** on the `30 MB` `smartapi.read_json(MASTER)` bug! |
| 4 | Active MCX Crude Oil (`CRUDEOIL18DEC26FUT`, exp `2026-12-18`) | **FAIL in prod / PASS with local master** | Same as #3 (`exact_contract` + `Monitoring.jsx` editing MCX positions hits HTTP `422`). |
| 5 | Unresolved L1 bidding catalyst (`KEC`, `PGCIL-765KV-PKG4`) | **PASS** | Created `family='contract'`, `stage='lowest_bidder'`, `status='pending'`, `reference='PGCIL-765KV-PKG4'`, `score=0.48`. |
| 6 | Upcoming equity earnings / corporate calendar | **PARTIAL** | `monitoring.upcoming()` works cleanly; `market.sqlite3` holds `8` upcoming corporate calendar events (`2` results, `3` board meetings, `2` fund raises, `1` split); zero live reminders sent yet (`0` active positions). |
| 7 | Upcoming commodity economic release & expiry reminders | **PARTIAL** | EIA schedule (`Dec 16` crude, `Dec 17` gas at `21:00 IST`) is accurate; `commodity_reminders()` gates on `self.private_telegram()` (`PERSONAL_TELEGRAM_CHAT_ID` check + live MCX positions). |
| 8 | Final award resolving previously tracked L1 bid | **FAIL on standard filing wording / PASS without `"earlier"`** | **CRITICAL BUG (`server/monitoring.py:123`):** Filing starting with standard NSE/BSE boilerplate *"Further to our **earlier** intimation, KEC has received the Letter of Award..."* was **completely dropped (`None`)** by the negation guard on `"earlier"`! Removing `"earlier"` cleanly resolved the exact same `catalyst_id` (`lowest_bidder -> awarded`, `status='confirmed'`, `notice_warranted=True`). |
| 9 | Position manually marked as `exited` (`RELIANCE`) | **PASS** | Status updated to `exited`; priority immediately dropped **`0.78 -> 0.58`** and `notice_warranted` flipped **`True -> False`**. |
| — | No automated trade execution | **PASS** | Confirmed `real_trading: false` and zero order-placement APIs in `server/smartapi.py`. |

---

## 7. Latency, Throughput & Backlog Measurements

### Live Alert End-to-End Latency (`live_alerts` `n=37`, `live_delivery_log` `n=37`)

| Cohort & Stage | Sample `n` | Min | Median | p95 | Max | Target |
|---|---:|---:|---:|---:|---:|---|
| **ALL alerts:** `pub -> acquired` | 34 | 24.2s | 164.9s (`2m 45s`) | 59,980s (`16.7h`) | 66,038s | `<2m` |
| **ALL alerts:** `acquired -> alert_ready` | 34 | 13.9s | 190.7s (`3m 11s`) | 25,941s (`7.2h`) | 74,839s | — |
| **ALL alerts:** `alert_ready -> Telegram sent` | 37 | 1.2s | **4.5s** | 100.5s (`1m 41s`) | 4,857s | — |
| **ALL alerts:** `pub -> Telegram sent` | 34 | 115.9s | 576.4s (`9m 36s`) | 68,559s (`19.0h`) | 74,959s | `<5m` |
| **POST-Dec 15 10Z (post-upgrade):** `pub -> acquired` | **12** | 31.6s | **97.6s (`1m 38s`)** | 377.7s (`6m 18s`) | 532.1s | **PASS (med) / FAIL (p95)** |
| **POST-Dec 15 10Z:** `acquired -> alert_ready` | **12** | 47.8s | **202.6s (`3m 23s`)** | 711.6s (`11m 52s`) | 968.8s | — |
| **POST-Dec 15 10Z:** `pub -> Telegram sent` | **12** | 156.0s | **371.2s (`6m 11s`)** | **818.5s (`13m 39s`)** | 1,107.0s | **FAIL (`>5m`)** |

### 24-Hour Fresh Acquisition Latency by Provider (`live_news`)
- `nse` (`n=652`): median **`120.8s`** (`2m 01s`), p95 `7,018s` (catch-up burst).
- `bse` (`n=746`): median **`196.1s`** (`3m 16s`), p95 `7,297s`.
- `pib` (`n=53`): median `454.5s` (`7m 35s`); `rbi` (`n=7`): median `472.2s` (`7m 52s`); `bs_companies` (`n=24`): `1,866s`; `et_markets` (`n=31`): `1,930s`.

### Queue Depth, Backlog Staleness & Throughput (`live_jobs`)
- **Deep research queue:** `568` completed, **`759` pending**, **`188` failed**, `2` running, `2` suppressed.
  - **Staleness breakdown of `759` pending deep jobs (by `acquired_at`):** `<1h = 6`, `<6h = 188`, `<24h = 403`, **`>24h = 356` (`46.9%`!)** — median age **`8.6 hours`**, max **`97.7 hours`**. Because `max_alert_age_hours = 24`, those `356` jobs can NEVER alert yet still compete with fresh news for free-tier LLM capacity!
- **Resolution queue:** `184` completed, `29` pending, **`163` failed** (primarily `deferred_no_qualified_available` & `citation_validation_failed`).
- **Fast queue:** `2,289` completed, `1` pending, `45` failed (`14x` disallowed host, `6x` `>20 MB`, `3x` float-parse `''`).
- **LLM Requests & Tokens per Investigation (`router.sqlite3` `calls` `n=4,665`):**
  - Median tokens/call: `gemini-3.1-flash-lite` `2,358` (`1,109/1,771` app-valid), `gemini-3.5-flash-lite` `2,878` (`540/1,140`), `groq:openai/gpt-oss-120b` `4,491` (`56/107`), `groq:qwen/qwen3.8-27b` `5,196` (`26/83`), `gemma-4-26b-a4b-it` `9,486` (`110/471`).
  - Typical full equity investigation consumes `2–4` model calls (~`8k–25k` tokens total).

---

## 8. AI Routing & Isolated Failure-Recovery Results

### Live Free-Tier Model Availability Snapshot (15 Dec, 19:33 IST)
- **Exhausted (`local_daily_safety_limit`, ~18h wait):** Primary `gemini-3.1-flash-lite` (`475/475`), plus primary & secondary `gemini-3-flash-preview`, `3.6-flash`, and `3.8-flash` (`19/19` each; note `3.8-flash` had `100%` failure `38/38`).
- **Service Cooldown (HTTP `503`):** `gemini-3.5-flash-lite`, `gemma-4-26b-a4b-it`, `gemma-4-31b-it` (high error streak `5`, `gemma-4-31b` `40/44` failed).
- **Groq Cooldown:** `groq:openai/gpt-oss-120b` in `provider_quota_cooldown` (`1,872s`); `groq:qwen/qwen3.8-27b` available for `classification` only (hit `minute_quota` under burst).
- **Available:** `gemini-secondary:gemini-3.1-flash-lite` (`319` reserved today) — leaving **`financial_analysis` (critique)** severely starved, which caused `6/8` blind equity cases to stall at `retain_pending_critique`.

### Isolated 10-Mode Failure Injection Results (Zero Live Quotas Touched)

| Failure Mode Tested | Result | Verified Behavior |
|---|---|---|
| 1. Gemini HTTP `429` (`RESOURCE_EXHAUSTED`) | **PASS** | Recorded quota cooldown & switched to next qualified model with **`evidence_sha256_preserved: true`**. |
| 2. Groq HTTP `429` (rate limit) | **PASS** | Blocked Groq slot & fell back seamlessly to `gemini-3.1-flash-lite` with **`evidence_sha256_preserved: true`**. |
| 3. Provider HTTP `503` (`UNAVAILABLE`) | **PASS** | Live priority immediately deferred overloaded model & failed over without stalling worker. |
| 4. Provider Request Timeout (`TimeoutError`) | **PASS** | Escalated service cooldown & switched cleanly to next fallback model. |
| 5. Invalid Model Output (`{BROKEN_JSON`) | **PASS** | Rejected malformed JSON & switched cleanly; succeeded on attempt 5 (`gemini-secondary:gemini-3.6-flash`). |
| 6. Unsupported Citations (`model_router.py:103-113`) | **PASS** | Deterministically checks `{'source_id','page','quote'}` exact normalized span match against supplied source pages, raising `EvidenceFailure('citation_validation_failed')` without blaming provider transport. |
| 7. All Qualified Providers Unavailable | **PASS** | Raised `InferenceError` cleanly (`deferred_no_qualified_available_model`) without silent downgrade. |
| 8. Source HTTP `403` (`PublicResearch.fetch`) | **PASS** | Caught cleanly without crashing collector loop (`classified: transport_failure`). *(Minor caveat: `retryable: true` means permanent `403`s like OPEC/BLS keep retrying on poll interval.)* |
| 9. Network / DNS Interruption (`URLError`) | **PASS** | Caught cleanly (`classified: transport_failure, retryable: true`). |
| 10. Process Restart Checkpoint Recovery | **PASS** | Re-instantiated `Gemini` on persisted SQLite `RouterState` -> **`cache_hit: true`**, identical output, **`0` new network calls**. |
| 11. Consolidated Rate-Limit Incident Alert | **PASS** | `0` alerts across 5 polls `<300s`, then **exact single alert** (`alerts_after_3_polls_past_300s: 1`) once exhaustion persisted `>=300s`; zero spam repeats! |

---

## 9. Historical Memory & Learning Results

- **End-to-End Trace (`epc.sqlite3` -> `general-catalysts.sqlite3` -> `historical_library.candidates()`):**
  - `research_prospective_outcomes` (`n=11,456` rows): **`16` `observed_provisional_unadjusted`**, `7,917` `pending_future_market_data`, `2,551` `pending_intraday_series`, `900` `pending_instrument_identity`, `69` `pending_aligned_intraday_data`, `3` `pending_contiguous_intraday_window`.
  - Isolated execution of `catalyst_learning.sync_observed_prospective(epc.sqlite3 -> iso_gen)` cleanly ingested all **`16` live observed outcomes** (`mode: live_prospective_observed`, `provenance_or_timing_gaps: 0`, `verified_labels_promoted: 0`) across `6` issuers (`BAJAJELEC`, `BHEL`, `BUILDPRO`, `CENTEXT`, `ENTERO`, `HDFCLIFE`).
- **Live Archive Retrieval Reality:**
  - `historical_library.candidates()` returned `21` candidates for `order_disclosure` (`5` with outcomes) and `24` for `acquisition`/`restructuring` (`5` with outcomes), with **`0` cutoff leaks** and **`0` cross-company outcome attachment leaks**.
  - **HOWEVER:** `historical_library.order_archive()` returned **`0` `frozen_epc_research_archive` records**, `research_memory.py` is disconnected from live runtime, and only **`7 / 100` (`7%`)** of the latest live `research_economic_analyses` retrieved ANY historical comparable (`0` future leaks, `0` cross-issuer leaks).
- **Learning Bottleneck:** Because `outcome_prices` (`live_paper.py:1065`) hits the `30 MB` `smartapi.read_json(MASTER)` crash every 120s, live price observation is currently reporting `{"tasks_checked": 200, "observed": 0}`!
- **Preservation & Honesty:** Preserved frozen experiments (`research/results/current/experiments.json` `189 KB`, `research/results/historical-expansion/experiments.json` `260 KB`) are intact and untouched; provisional unadjusted outcomes are strictly distinguished from independently verified labels (`0` verified promotions).

---

## 10. Telegram Quality Assessment (All 37 Real Sent Notifications Audited)

*Audited all `37` sent rows in `live_alerts` / `live_delivery_log` (`3` L0, `11` L1, `23` L2; `0` commodity alerts):*

- **What Works Well (Latest Dec 15 Level 2 Alerts, `#30–#36`):**
  - Clean structured HTML (`What happened`, `Why it matters`, `Watch`), exact IST publication timestamps (`15 Dec 2026 · 06:40:56 PM IST`), explicit per-stage AI model attribution (`Classification`, `Analysis`, `Review`), official NSE/BSE links, zero fabricated facts, and proper conditional language (e.g., `DEEPINDS` `msg_id 117`: *"estimated maximum over three years, not guaranteed annual revenue"*).
- **Concrete Defects Observed in Real Sent Alerts:**
  1. **Duplicate Telegram Alert Sent (Violates Target = 0):** `MPS Limited` was sent **twice 9 minutes apart** (`#31` `msg_id 114` at `11:41:41Z` from NSE PDF `REG30_Stock_Exchange_Incorp_Sing.pdf`, and `#32` `msg_id 115` at `11:50:52Z` from NSE's companion XBRL `REG30_Restructuring_...xml`) because deduplication checks only `event_id`/`source_sha256`, not `(company_key, event, time_window)`.
  2. **False-Positive Noise Alert (`#36`, `msg_id 120`):** `Swara Baby Products Limited (SWARA)` routine trademark registration (`Reg30GrantofTrademark.pdf`) was sent as **`🟢 Acquisition disclosure · potentially positive fundamental impact`** even though its own Watch line stated *"Trademark registration is an administrative milestone that does not inherently translate into increased revenue or profitability."*
  3. **Category Mislabeling (`#35`, `msg_id 118`):** `Asit C. Mehta Financial Services (ASITCFIN)` routine redemption of maturing 10.5% NCDs was labeled **`🟡 Business closure restructuring`**.
  4. **Mojibake Artifacts:** System L0 alerts (`#14`, `#37` `msg_id 4`) still render literal `?` (`SignalDesk ? Telegram connection test`).
  5. **Zero Commodity Delivery:** `0 / 37` real alerts were commodity updates despite `14` active `commodity_alerts.assess()` items.
- **Silent Alert-Loss Pathways Identified in `server/live_paper.py:679-748`:**
  - **Backlog Expiry:** Any important filing sitting `>24h` (`>12h` for commodities) in the `759`-job deep backlog is silently moved to `held_age_review` (`L737-738`).
  - **Strict `position_risk` Gate:** Active-position priority and the `4` reserved daily slots trigger **only** when `financial_materiality == 'high'` (`L680`), so adverse news on an active position with `'moderate'` or `'undetermined'` materiality gets zero protection.
  - **Hard 20/day Cap:** Once `sent >= 20`, even a 5th `position_risk == 1` alert is held until midnight IST (and expired if `>24h`).

---

## 11. Critical Defects & Five Highest-Impact Minimal Recommended Fixes

*Strictly limited to the 5 highest-impact minimal fixes required to finish this version of SignalDesk and begin 5-session daily validation — no UI redesign, no new modules, no architectural rewrites:*

1. **Fix the 30 MB `smartapi.read_json(MASTER)` crash & reuse the cached instrument master (`server/smartapi.py:62`, `server/commodity_market.py:17,163`, `server/live_paper.py:1065`)**
   - Raise `smartapi.read_json()`'s byte bound from `30_000_000` to `80_000_000` AND read the local daily-cached `runtime/angel-instrument-master.json` (refreshing at most once per 24h) instead of re-downloading `39.26 MB` on every call and re-storing it in `epc.sqlite3`.
   - **Impact:** Simultaneously fixes live MCX position registration (`/long MCX:...`), live MCX quotes, MCX release outcomes, `outcome_prices` learning ingestion, AND stops `epc.sqlite3` artifact bloat.

2. **Eliminate disk exhaustion risk & expire stale `>24h` deep backlog (`runtime/`, `server/live_paper.py`)**
   - Reclaim `5.24 GB` of old validation copies in `runtime/` (`operational-completion`, `real-market-evaluation`, `final-release-check`), stop storing redundant multi-megabyte blobs in `epc.sqlite3`, add a simple daily SQLite backup script (`.backup` to a rotated archive), and auto-expire or deprioritize deep jobs older than `max_alert_age_hours` (`356/759` pending jobs) so fresh filings & active-position updates stop waiting behind dead backlog.
   - **Impact:** Removes the imminent `C:` disk-full crash (`8.24 GB` free, `~3.9 GB/day` growth) and directly brings `pub -> Telegram` latency down toward the `<5m` target.

3. **Fix Personal Monitoring L1->Award `"earlier"` rejection & active-position alert protection (`server/monitoring.py:123`, `server/live_paper.py:680`, `src/Monitoring.jsx:33`)**
   - Narrow `monitoring.py:123`'s negation window so standard follow-up preamble (*"Further to our earlier intimation..."*) does not discard final `Letter of Award` filings; allow `'moderate'`/`'undetermined'` adverse events on active positions to qualify for `position_risk` priority; and route MCX position edits in `src/Monitoring.jsx` to `PUT /api/monitoring/commodity-positions/{symbol}`.
   - **Impact:** Restores end-to-end L1->Award tracking and guarantees active equity/MCX positions actually receive protected priority alerts.

4. **Add cross-format/cross-exchange Telegram deduplication & fix noisy misclassifications (`server/screening.py`, `server/news_importance.py`, `server/live_paper.py`)**
   - Deduplicate `live_alerts` by `(company_key, semantic_category, 6h_window)` so NSE PDF+XBRL (`MPS Limited`) and NSE+BSE dual filings never emit duplicate Telegram alerts; filter routine ESOP allotments (`ICICILIFE`) and trademark grants (`SWARA`) locally before burning LLM quota; fix maturing NCD redemptions (`ASITCFIN`) being labeled `"Business closure restructuring"`; and fix `?` mojibake in L0 alerts.
   - **Impact:** Hits `0` duplicate Telegram messages, eliminates noisy false-positive alerts, and conserves scarce free-tier LLM capacity for genuine catalysts.

5. **Fix `6.8–8.9s` dashboard API latency & brittle commodity title regexes (`src/MarketWorkspace.jsx:198`, `server/live_paper.py:status()`, `server/commodity_news.py:139`, `server/commodity_sources.py`)**
   - Stop `MarketWorkspace.jsx` from polling full `GET /api/product/overview` every `10s` (use a lightweight pipeline-only summary endpoint `<200ms`) and slim `/api/live/status` (`1.95 MB` -> paginated/compact) to slash continuous `76%` CPU usage; broaden `commodity_news.interpret()` to inspect document text and common outage phrasing (`"unplanned outage"`, `"incident"` + `"liquefaction"` + `"outage/shutdown"`), and persist previous-week EIA crude balance rows so week-over-week deltas populate instead of `null`.
   - **Impact:** Brings dashboard views under the `<1s` target, reduces CPU load dramatically, and prevents missing real LNG outages like Freeport's June 2022 incident.

---

*End of independent validation report. All raw test artifacts, frozen pre-execution references (`SHA-256: ff594cca34aa792452cee0a9cd92989321692c86813f69f7955db4f0107e0d21`), and isolated logs are retained in the validation scratch directory.*
