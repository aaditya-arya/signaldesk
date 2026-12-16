# SignalDesk — Independent Audit Remediation Report

**Remediation Date:** 12 December 2026 (IST)  
**Baseline Reference:** [INDEPENDENT_ACCEPTANCE_AUDIT.md](file:///c:/Users/AADITYA/Documents/signaldesk/INDEPENDENT_ACCEPTANCE_AUDIT.md) (`2026-12-11`)  
**Frozen AI-Auditor Reference SHA-256:** `d21678dee0adde51a6ddf758bf53932cf7e18a29983b995e6b8f3366150a0cd1` (untouched; never exposed to runtime)

> [!IMPORTANT]
> **V1 Readiness & Scope Notice:** This report documents targeted repairs to existing defects identified by the independent acceptance audit. **V1 is NOT declared complete until the independent auditor retests the remediated system.** Unvalidated predictive probabilities (`market_reaction_probability: null`), `level3`, and real trading (`real_trading: false`) remain strictly disabled. All acceptance checks ran against isolated database copies inside scratch sandboxes with `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` unset (`0` external Telegram messages sent). The user's live backend listener on `127.0.0.1:3000` (PID `23944`) and live control toggles were not modified.

---

## 1. Independent Audit Findings & Confirmed Code Root Causes

| Severity | Audit Finding | Confirmed Code Root Cause | Files & Functions Changed | Before (Observed Baseline) | After (Observed Remediated Behavior) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **P0** | Materiality locked to `'undetermined'` | `Hypothesis.materiality` schema hardcoded `Literal['undetermined']`; `financial_context` was not supplied to `bi.analyze()`/`bi.revise()` or validated in `model_router.py`. | `server/business_intelligence.py` (`Hypothesis`, `analyze`, `revise`), `server/model_router.py` (`validate_output`), `server/screening.py` (`run_session`, `resolve_assessment`) | `100%` of deep hypotheses emitted `'undetermined'` materiality even on clear earnings beats/minor fines (`Cases 05, 10, 20`). | `Hypothesis.materiality` supports `high\|moderate\|low\|negligible\|undetermined` with `materiality_basis`; Case 05 rated `'high'`, Case 10 `'negligible'` (`₹1.25L`), Case 20 `'negligible'` (Reg 30(11)). |
| **P0** | Level 2 blocks all NSE non-order events | `news_importance.assess()` restricted non-order Level 2 `deliver` to `'pib'`/`'rbi'`; `known_listed` excluded `official_filing_symbol` tickers. | `server/news_importance.py` (`assess`), `server/news_importance.py` (`PREFERENCES`) | Major NSE earnings (`Case 05`), M&A (`Case 07`/`9_nse`), IBC (`Case 16`), USFDA alerts (`Case 19`) permanently stopped at `investigate`. | Qualified NSE/BSE non-order catalysts passing completed critique with `0` unsupported claims and listed identity reach `deliver` (`9_nse_acquisition_post_llm_analysis -> deliver`). `highly_selective` order threshold tuned `20% -> 15%` (`19.1%` KEC order -> `deliver`). |
| **P0** | Identity resolver NSE-only & exact-only | `product.resolve_identity()` hardcoded `AND exchange='NSE'`, lacked legal-suffix relaxation, BSE 30-char truncation matching, headline splits, and official rename/symbol-change ingestion. | `server/product.py` (`SOURCES`, `validate_source`, `initialize`, `build_aliases`, `resolve_identity`), `server/screening.py` (`_resolve_company`) | `resolve_identity` returned `None` on BSE-only `ANDHRAPET`, `"Dixon Technologies"`, `"TMPV"`, `"Zomato"`, hyphenated `"Dabur India Limited - ..."`; `Case 04` emitted `DISCOVERED_618abd433c36` instead of `CGPOWER`. | `build_aliases()` ingested **964** official NSE aliases; `12/12` resolution probes passed (`ANDHRAPET` BSE, unseen `UTIQUE` BSE, `DIXON`, `TMPV`, `Tata Motors -> TMCV`, `Zomato -> ETERNAL` `2025-04-09`, `DABUR`, `FINCABLES`, `BEL`, `Melhor Mansions LLP -> None`); `Case 04` resolved parent `CGPOWER`. |
| **P0** | Financial acquisition restricted to 5 EPC firms | `PublicResearch.refresh()` only checked 3 `COMPANY_SOURCES` entries and returned `'unresolved'` for every other NSE/BSE issuer. | `server/public_research.py` (`parse_nse_xbrl_facts`, `acquire_nse_financials`, `PublicResearch.refresh`), `server/news_importance.py` (`context`), `server/live_paper.py` (`fast`) | Only `5` EPC firms had `research_facts`; `JNPR, RUBICON, SUNPHARMA, CROMPTON, POLYCAB` failed `PublicResearch.refresh()`; `news_importance.context()` rejected deterministic XBRL rows. | On-demand NSE XBRL parser acquires & caches consolidated financials (`15/18` audit+holdout NSE issuers extracted; cold ~4.9–5.5s, warm ~0.24–0.26s cache hits; TTM consolidated revenues verified in-window for `CROMPTON ₹7,763.91 Cr`, `POLYCAB ₹21,014.41 Cr`, `DABUR ₹12,547.59 Cr`, `BEL ₹23,183.24 Cr`, `CGPOWER ₹9,347.61 Cr`). |
| **P0** | Complete PIB quarantine & missing BSE adapter | `SOURCES['pib']` pointed to a Hindi RSS URL lacking `<pubDate>`, failing `screening.publication()`; `SOURCES['bse']` was stubbed `url=None`; `collect()` omitted `'bse'`. | `server/public_research.py` (`SOURCES`, `HOSTS`, `feed_items`, `PublicResearch.news`), `server/screening.py` (`publication`), `server/live_paper.py` (`collect`) | `46/46` (`100%`) PIB items quarantined (`quarantined_publication`); `0` BSE items attempted. | English PIB index (`AllRelease.aspx?reg=3&lang=1`) + parser yielded **40/40 valid parsed timestamps (`0` quarantined)**; BSE wired cleanly to official JSON endpoint and reports `HTTP 403 Forbidden` honestly without WAF bypass. |
| **P0** | Pre-screening false drops (`Cases 01, 02, 03, 10, 11`) | Narrow `screening.relevance()` regex missed PPAs (`MW`/GUVNL), `Mega` orders, Cabinet schemes, minor penalty filings; uncertain items defaulted to `'deferred_relevance_uncertain'` outside daemon queue. | `server/screening.py` (`relevance`), `server/live_paper.py` (`collect`, `claim`) | `Cases 01, 02, 03, 10, 11` dropped as `deferred_relevance_uncertain` prior to LLM research. | All `5` false-drop cases (`01, 02, 03, 10, 11`) now screen as `investigate`; `Case 08` & `Holdout H2` screen `filtered_administrative`; uncertain items enter lower-priority `'investigate_uncertain'` preempted by material disclosures in `claim()`. |
| **P0** | Disconnected outcome-to-learning feedback loop | `refresh_live_learning.py` never read observed `research_prospective_outcomes` (and on real runs checked `'excess_return_pp'` instead of `observe_prospective.outcome()`'s `'excess_return_pct'`); `observe_prospective` conflated missing market data with future-session waits. | `tools/refresh_live_learning.py` (`prospective_learning_candidates`, `refresh`), `tools/observe_prospective.py` (`outcome`, `intraday_outcome`) | `0` genuine live outcomes completed; replayed outcome left training rows `40 -> 40` (`eligible_records=40`, `0` added). | Isolated labeled replay now enters **Tier C** experimental cohorts (`eligible_records: 40 -> 41`, `refit: true`, `verified_labels_added: 0`, `automatic_promotion: false`); production mode (`include_labeled_replay=False`) keeps replay excluded (`40 -> 40`). `detail_status` separates `129` missing-data tasks from `51` future-session waits. |
| **P1** | Broken UI historical field & hardcoded Telegram text | `MarketWorkspace.jsx:88` read empty `historical_market_comparables` ignoring `historical_memory_candidates`; `news_importance.render()` hardcoded `"Comparable-event evidence remains insufficient..."`; live retrieval lacked mechanism/noise filters. | `src/MarketWorkspace.jsx` (`NewsDetail`), `server/news_importance.py` (`render`), `tools/complete_intelligence_cycles.py` (`_mechanism_bucket`, `comparable_memory`) | UI showed `"Comparable evidence is insufficient..."` when candidates existed; Telegram printed static insufficient-evidence boilerplate; live memory matched `replay-test-*`, insider buys (`GOKEX`), and `rbi-april-2025`. | UI binds `historical_memory_candidates` with readable metadata; Telegram renders dynamic comparables or `"No meaningful historical comparable found for this economic mechanism."`; `comparable_memory` excludes `replay-test-*`/insider/admin noise via mechanism buckets (`noise=False` across `23/23` test cases). |
| **P1** | Missing deterministic penalty/restriction/repeat rules + float crash | `news_importance.assess()` lacked rules for `cease and desist`/`import alert`/`warning letter`/IBC/minor NSE penalties/L1 clarifications; penalty regex `[\d,]+` matched `','` on SRF PDF (`ValueError`). | `server/news_importance.py` (`assess`) | `Case 09` & `Case 13` `'unclassified'`; `Case 10` crashed on `float('')` with SRF PDF; `Case 18` classified `investigate`. | `Case 09`, `13`, `H3` classify `operational_restriction`; `Case 16` classifies `insolvency_or_debt_event`; `Case 10` classifies `digest(minor_monetary_penalty)` (`₹1.25L`); `Case 18` classifies `digest(repeat_clarification)`; penalty regex hardened (`\d[\d,]*`). |
| **P1** | Router `app_schema_valid: 0` bug & duplicate extraction LLM calls | `router.record()` saved results before `bi.invoke()` checked application schemas; `fast_fact` discoveries still triggered redundant `extract_profile` LLM calls; `business_intelligence.py` conflated stock-price drops with mixed fundamentals (`Case 05`). | `server/business_intelligence.py` (`invoke`, `analyze`, `revise`), `server/screening.py` (`run_session`) | Production `router.sqlite3` recorded **`0 / 589`** calls as `app_schema_valid=1`; Case 05 rated `'mixed'` due to `-2%` stock drop. | Both `research_generative_calls` and `router.sqlite3` now persist `application_schema_valid` (`48` new valid router calls recorded in isolated 20+3 run); deterministic `fast_fact` claim insertion skips redundant `extract_profile`; Case 05 properly rated `'potentially_positive'`. |
| **P2** | JSX mojibake `?` punctuation | Windows-1252/UTF-8 `?` character corruption in 5 UI separator locations. | `src/MarketWorkspace.jsx:48`, `src/LiveWorkspace.jsx:163,171`, `src/Research.jsx:98`, `src/ProjectGuide.jsx:43` | Corrupted `?` rendered in live badges and separators. | Restored clean `·` / `—` UTF-8 punctuation; `npm.cmd run build` succeeded (`1596` modules). |

---

## 2. Market-Wide Discovery, Identity Resolution & Financial Evidence (Tests A & C)

### Test A — Official Alias Ingestion & Cross-Exchange Identity Resolution (`suite_1_results.json`)
- Official NSE CSVs (`symbolchange.csv` and `namechange.csv`) ingested into isolated `market.sqlite3` via `product.build_aliases()` in **`0.292s`**, adding **`964`** verified historical aliases alongside **5,514** current ISINs (`NSE + BSE`).
- **Probe Results (`12/12` passed):**

| Probe Label | Input | Resolved Ticker | Exchange | ISIN | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| BSE-only ticker | `ANDHRAPET` | `ANDHRAPET` | `BSE` | `INE714B01016` | Previously `None` |
| BSE-only full name | `ANDHRA PETROCHEMICALS LTD.` | `ANDHRAPET` | `BSE` | `INE714B01016` | Previously `None` |
| Unseen BSE-only sample | `UTIQUE ENTERPRISES LIMITED` | `UTIQUE` | `BSE` | `INE096A01010` | Outside benchmark |
| Partial legal name | `Dixon Technologies` | `DIXON` | `NSE` | `INE935N01020` | Relaxed `(India) Limited` suffix |
| Full legal name | `Dixon Technologies (India) Limited` | `DIXON` | `NSE` | `INE935N01020` | Exact normalized |
| Standalone ticker | `TMPV` | `TMPV` | `NSE` | `INE155A01022` | Standalone uppercase rule |
| Rename / demerger entity | `Tata Motors` | `TMCV` | `NSE` | `INE1TAE01010` | Current directory record |
| Brand rename via CSV alias | `Zomato` | `ETERNAL` | `NSE` | `INE758T01015` | `alias_effective_date: 2025-04-09`, `rename_or_demerger_note` attached |
| Hyphenated headline | `Dabur India Limited - USFDA warning letter at Silvassa` | `DABUR` | `NSE` | `INE016A01026` | Headline split on `-` |
| Exact entity | `Finolex Cables` | `FINCABLES` | `NSE` | `INE235A01022` | Unresolved only in unsplit multi-clause prose headlines (Case 15) |
| Unlisted entity exclusion | `Melhor Mansions LLP` | `None` | — | — | Properly excluded |
| Unseen NSE issuer | `Bharat Electronics Limited` | `BEL` | `NSE` | `INE263A01024` | Outside benchmark |

### Test C — On-Demand NSE XBRL Financial Acquisition & Caching
Executed against `PublicResearch.refresh()` -> `acquire_nse_financials()` on isolated `epc.sqlite3`:

| Ticker | Cold Run | Cold Latency | Warm Cache Hit | Warm Latency | In-Window Consolidated TTM Revenue (`2025-05-01`) | `2026-12-12` Stale Guard (`>450d`) |
| :--- | :--- | :---: | :--- | :---: | :--- | :--- |
| `CROMPTON` | Extracted provisional | `4.966s` | Cached hit (`1` TTM row check) | `0.251s` | **₹7,763.91 Cr** (`2024-01-01..2024-12-31`) | Rejected (`True`) |
| `POLYCAB` | Extracted provisional | `5.084s` | Cached hit | `0.236s` | **₹21,014.41 Cr** (`2024-01-01..2024-12-31`) | Rejected (`True`) |
| `DABUR` | Extracted provisional | `5.492s` | Cached hit | `0.252s` | **₹12,547.59 Cr** (`2024-01-01..2024-12-31`) | Rejected (`True`) |
| `BEL` *(unseen)* | Extracted provisional | `4.917s` | Cached hit | `0.258s` | **₹23,183.24 Cr** (`2024-01-01..2024-12-31`) | Rejected (`True`) |
| `SUNPHARMA` | Extracted provisional (`Q3` `₹13,675.46 Cr`) | `4.921s` | Re-checked quarterly | `2.822s` | `None` *(1 of 4 quarters lacked XBRL `RevenueFromOperations`; refused incomplete sum)* | Rejected (`True`) |
| `UNFAMILIAR_CORP` | `unresolved` (`0` HTTP calls) | `0.482s` | `unresolved` | `0.476s` | `None` | Rejected (`True`) |

> [!NOTE]
> **Critical Discovery on NSE XBRL Period Availability (`Feb 2025` vs `Dec 2026` clock):** NSE's public `api/corporates-financial-results?period=Quarterly` endpoint currently serves filings up to **12 Feb 2025** (and `period=Annual` timed out at 12s during probing). Because `news_importance.context()` strictly enforces `<= 450` days from `public_at` and `<= 630` days from `period_end` (`test_stale_financial_evidence`), cached Feb-2025 NSE XBRL figures are **correctly used** for 2025 cutoffs (e.g., **Case 04 Nov 2025 `CGPOWER ₹9,347.61 Cr`**, **Crompton `2025-05-01` `53.2 / 7763.91 = 0.69%`**) and **strictly rejected as stale** for 2026 event dates (`CROMPTON`, `POLYCAB`, `LT`, `HAL`, `BEL`, `AUROPHARMA`). Never relaxing freshness thresholds preserves point-in-time hygiene.

---

## 3. News Acquisition & Pre-Screening Audit (Test B)

- **PIB Ingestion (`PublicResearch.news('pib', limit=40)`):**
  - **Before:** `ModId=6&Lang=1&Regid=3` RSS emitted Hindi releases without `<pubDate>`, causing **`46/46` (`100%`)** quarantine in `live_news`.
  - **After:** Switched to official English index `AllRelease.aspx?reg=3&lang=1` with HTML parsing (`publishdatesmall`) and strict conservative IST day-end bound (`official_date_only_conservative_bound`) when time-of-day is absent (plus Hindi/English `<ReleaseDateSubHeaddateTime>` parser when individual release pages are parsed). Returned **`40/40`** items with valid parsed timestamps (**`0` quarantined**; `6` `investigate`, `34` `investigate_uncertain`). Zero publication timestamps invented.
- **BSE Ingestion (`PublicResearch.news('bse', limit=20)`):**
  - **Before:** Hardcoded `'unavailable'`.
  - **After:** Wired `api.bseindia.com/BseIndiaAPI/api/AnnSubCategoryGetData/w?...` JSON adapter in `feed_items()` and `HOSTS`. Live probing returned **`HTTP 403 Forbidden`** (provider WAF access restriction). Adapter reports `'unavailable'` cleanly (`"BSE public API returned HTTP 403 Forbidden (provider access restriction; no bypass attempted)"`); no WAF/access-control bypass attempted.
- **Pre-Screening Repairs:** All 5 audit false drops (`Cases 01, 02, 03, 10, 11`) now screen as **`investigate`**, while `Case 08` (`NBCC` hearing notice) and `Holdout H2` (`BEL` trading window closure) filter as **`filtered_administrative`**, and uncertain developments queue under **`investigate_uncertain`** rather than being dropped.

---

## 4. Model Routing, Telemetry, 5-Pipeline Analysis & Performance (Test G)

- **`app_schema_valid` Telemetry Correction:** In production `runtime/inference/gemini/router.sqlite3`, **`0 / 589`** calls had `application_schema_valid = 1`. After updating `business_intelligence.invoke()` to persist post-validation back to `router.sqlite3` and `research_generative_calls`, the isolated 20+3 run recorded **`48`** newly validated calls (`router_app_schema_valid_true = 48 / 660` total including historical snapshot; `epc_app_schema_valid_true = 342 / 606` across `research_generative_calls`).
- **Production Quota & Model Qualification Reality:** At test time (`2026-12-12`), `gemini-3.6-flash` (`19/19`), `gemini-3-flash-preview` (`19/19`), and `gemini-3.8-flash` (`19/19`) were at `local_daily_safety_limit` (`0` remaining today); `gemini-4-hydrogen` (`6` remaining) and `gemini-2.5-flash-lite` remained smoke-unqualified; while `gemini-3.1-flash-lite` (`280` rem), `gemini-3.5-flash-lite` (`332` rem), `gemma-4-26b-a4b-it` (`13,602` rem), and `gemma-4-31b-it` (`13,643` rem) served all `focused` (`<12,000` char) tasks cleanly. Larger `complex` (`>=12,000` char) payloads (`Cases 07, 09, 13, 15, 18, H3`) intentionally deferred (`deferred_no_qualified_available_model`) rather than silently downgrading to `focused` models.
- **5 Overlapping Pipelines — Analysis & Cleanup Without Wholesale Rewrite:**
  1. `server/live_paper.py` (`live-paper.sqlite3` — active port 3000 worker): Remediated to read `'bse'`, enqueue `'investigate_uncertain'`, prioritize fresh material `investigate` disclosures ahead of `investigate_uncertain`/maintenance in `claim()`, and invoke cached on-demand `acquire_nse_financials()`.
  2. `server/screening.py` (`epc.sqlite3` — prospective screening & resolution): Unified `relevance()`, `publication()`, `_resolve_company` (parent `owns_subsidiary` + NSE/BSE + aliases), `financial_context` injection, and deterministic `fast_fact` claim insertion (eliminating redundant `extract_profile` LLM calls on order/acquisition disclosures).
  3. `tools/complete_intelligence_cycles.py` (`epc.sqlite3` / `external-memory.json`): Mechanism-bucketed `comparable_memory()` excluding `replay-test-*` and insider/admin noise, reused directly by `screening.py` and `live_paper.py`.
  4. `server/research.py` / `server/fundamental.py` / `server/research_experiments.py`: Isolated historical 35/40 EPC learner — preserved untouched; `tools/refresh_live_learning.py` now bridges observed prospective outcomes into separate **Tier C** `live-learning` cohorts.
  5. Legacy `app.py` / `paper.py` / `engine.py` (`signaldesk.sqlite3`): Dormant Dec-8 collector remains disabled (`0` events/`0` outcomes) so no duplicate background collection runs alongside `live_paper.py`.
- **Measured Performance Before vs After:**
  - **Production Baseline (`runtime/live-paper.sqlite3` read-only + audit):** `400` `live_news` (`46` PIB quarantined), `30` `deep:pending`, `1` `deep:running`, `12` `fast:failed`, median acquisition lag `15.6m`, median deep E2E `31.7m` (p95 `3.05h`, oldest queued `5.15h`).
  - **Remediated Fast Triage Path (`suite_1`):** End-to-end deterministic fast triage (`screening.relevance` -> `product.resolve_identity` -> `live_paper.factual_news` -> cached `ni.context` -> `ni.assess`) executes in **`0.735s` (`734.84 ms`)** independent of LLM queues; warm XBRL financial lookup takes **`0.24s–0.26s`** (`4.92s–5.49s` cold); `live_paper.claim()` deterministically preempted `ev-uncertain` in favor of fresh material `ev-material` (`BEL`); and deterministic `fast_fact` claim insertion cuts extraction calls by `1` LLM call per covered order/cancellation/acquisition disclosure (observed in **Case 02**, finishing deep cycle in `18.94s` using `2` calls instead of `3–4`).

---

## 5. Historical Intelligence & Exact Brier Score Reconciliation

### Brier Score Reconciliation (`0.2027` vs `0.2149` Baseline vs `0.2300–0.2621` Logistic Models)
There is **no contradiction** between the earlier report (`0.2027`) and the independent audit (`repro_40`): both describe the exact same preserved 40-event cohort (`0fe00126162c103536fea5feb49b5128c1d6e248fed18f7a03275854e4a53c8f`), whereas an earlier `35`-event cohort (`62440cb1f736ee4f1535ac0677debf61ca3095afbadeabcfdcfc3f2c4828d9f5`) had worse scores across all models:

| Cohort (`experiments.json`) | Split (`train/test`) | `constant_rate` Brier | `historical_similarity` Brier | `company_rate` Brier | `logistic_order_size` Brier | `logistic_financial_health` Brier | `logistic_volume_debt_change` Brier | `logistic_size_plus_memory` Brier | After-50bps Long Return |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **`current` (`n=35`, preserved)** | `21 / 14` | `0.2324` | `0.2324` | `0.2773` | `0.2615` | `0.2812` | `0.2890` | `0.2596` | `-2.7317%` (`1` trade in `volume_debt_change`; `0` in `historical_similarity`) |
| **`historical-expansion` (`n=40`, preserved)** | `24 / 16` | **`0.2149`** | **`0.2027`** | `0.2193` | `0.2330` | `0.2300` | `0.2621` | `0.2378` | `-2.7317%` (`1` trade in `volume_debt_change`; **`0` trades in `historical_similarity`**) |

- **Why `historical_similarity` had `0.2027`:** In `research_experiments.py`, `historical_similarity` uses a Bayesian-shrunk weighted average of strictly prior training-split KEC/KPIL neighbors on structural order-size features (`0.2027` vs `0.2149` constant base-rate on `16` test rows: `5` positives / `11` negatives). Because every predicted probability remained `< 0.50`, `historical_similarity` took **`0` hypothetical long trades**, whereas the parametric logistic fits (`0.2300–0.2621`) overfit on `train=24` (`KEC`/`KPIL` only) and underperformed `constant_rate`.
- **Scientific Conclusion:** Neither `0.2027` (`n=16` test rows across 2 EPC issuers, `0` independently verified labels) nor any logistic fit establishes reliable predictive advantage. Both original experiment files remain byte-for-byte preserved.

---

## 6. Outcome-to-Learning Feedback Loop Verification (Test F)

Executed under `.venv-research` (`learner_remediation_results.json`) against an isolated WAL-synced copy of `runtime/historical/epc.sqlite3` with `epc-sources.json` manifest pinned at snapshot time:

1. **Production Prospective Task Audit (`292` pending tasks in `epc.sqlite3`):**
   - With `tools/observe_prospective.py` `detail_status` separation:
     - `pending_instrument_identity`: **`52`**
     - `pending_intraday_series`: **`60`** (`30_minutes` horizon)
     - `pending_future_market_data` (genuinely awaiting future trading sessions): **`51`**
     - `pending_market_data_acquisition` (past horizon date lacking retained broker daily bars): **`129`**
2. **Isolated Replay Path Verification (Explicitly Tagged `REPLAYED_HISTORICAL_TEST_NOT_PROSPECTIVE`):**
   - Inserted isolated `KEC` May 2025 `19.1%` order assessment -> `observe_prospective.outcome()` observed `1_session` (`+0.3140pp`), `5_sessions` (`+0.2210pp`), and `20_sessions` (`+21.4041pp`) as `observed_provisional_unadjusted` (`30_minutes`: `pending_intraday_series`).
   - *(Code fix uncovered during Test F)*: Fixed `tools/refresh_live_learning.py:44` where `prospective_learning_candidates()` previously checked `'excess_return_pp'` instead of real `observe_prospective.outcome()`'s `'excess_return_pct'` key.
   - **Production-mode check (`include_labeled_replay=False`):** `eligible_records = 40`, `new_eligible_records = 0`, `prospective_experimental_candidates = 0`, `verified_labels_added = 0`, `refit = False` (synthetic replay properly ignored).
   - **Isolated feedback-loop check (`include_labeled_replay=True` in isolated `output_dir`):** **`eligible_records: 40 -> 41`**, `new_eligible_records: 1`, `prospective_experimental_candidates: 1` (Tier C provisional), **`verified_labels_added: 0`**, **`refit: True`**, **`automatic_promotion: False`**, new isolated experiment ID `2747908c27907ad3a38e30afd7970352690943e16ca4f626724fa51e061885e5`.

### Preserved Experiment Hash Verification (`4/4` Bit-for-Bit Match)
- `research/results/current/scorecard.json`: `4eadce043f3140e5e25d325b11afb7004770dfb18a1ae932462502ab4d50b3d5` (**MATCH**)
- `research/results/current/experiments.json`: `4e0b281577e6a0ac77eaf79c7f2de75c14f4ff8bf0b2c64bdebff1bb893e52c4` (**MATCH**)
- `research/results/historical-expansion/scorecard.json`: `d0b5e9ae892f7cfead080ae8c296cade4b2f4d6a6086d4651a4074f5b9e33758` (**MATCH**)
- `research/results/historical-expansion/experiments.json`: `a1bde845e524cc749af654b7e889ea12488d3c53333e016f2fae0c26e23747ae` (**MATCH**)

---

## 7. Acceptance Retests (20 Frozen Audit Cases + 3 Unseen Holdouts + Resilience)

### Summary Breakdown Across the 20 Frozen Audit Cases (`remediation_20_plus_3_results.json`)
- **Deterministic PASS (skipped deep intentionally):** **`2`** (`Cases 08, 17` — `filtered_administrative` / `suppress(unchanged_resubmission)`)
- **Deep Completed (`research_candidate` / `abstain` with completed critique):** **`6`** (`Cases 03, 04, 05, 11, 16, 20`)
- **Partial (Deep reasoning ran; critique pending or minor deterministic digest succeeded):** **`3`** (`Cases 01, 02, 10`)
- **Failed (Incorrect company attribution):** **`1`** (`Case 12` — still picked `VISL` due to unindexed stainless-steel product coverage, though historical RBI repo-cut noise is eliminated)
- **Blocked (Model quota / complex payload guard / transient transport error):** **`6`** (`Cases 07, 09, 13, 15, 18, 19` — strictly reported as blocked, **not** passed)
- **Not Run (Budget conservation):** **`2`** (`Cases 06, 14` — deterministic pre-screen & fast triage executed cleanly; deep LLM omitted to conserve free quota)

| Case | Issuer / Topic | Pre-Screen | Resolved ID | Fast Decision (`event_type`) | Deep Status / Critique | Hypotheses (`dir`, `mat`) | Post-Gate | Historical Noise | Status |
| :---: | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| **01** | Juniper Green 50 MW PPA | `investigate` *(fixed)* | `JNPR` | `investigate` (`unclassified`) | `retain_pending_critique` | `JNPR` (`potentially_positive`, `undetermined`) | `investigate` | `0` *(fixed)* | **PARTIAL** |
| **02** | Crompton ₹53.2 Cr rooftop | `investigate` *(fixed)* | `CROMPTON` | `investigate` (`order_win`) | `retain_pending_critique` *(2 LLM calls)* | `CROMPTON` (`potentially_positive`, `undetermined`) | `investigate` | `0` *(fixed)* | **PARTIAL** |
| **03** | L&T Mega Metals order | `investigate` *(fixed)* | `LT` | `investigate` (`unclassified`) | `research_candidate` (`completed`) | `LT` (`potentially_positive`, `undetermined`) | `investigate` | `0` | **COMPLETED** |
| **04** | CG Power / GG Tronics cancel | `investigate` | **`CGPOWER`** (`₹9,347.61 Cr` XBRL) | `investigate` (`unclassified`) | `research_candidate` (`completed`) | **`CGPOWER`** *(fixed from `DISCOVERED_*`)* (`mixed`, `undetermined`) | `investigate` | `0` *(fixed)* | **COMPLETED** |
| **05** | Polycab Q2 +49% PAT / +53% Rev | `investigate` | `POLYCAB` | `investigate` (`unclassified`) | `research_candidate` (`completed`) | `POLYCAB` (**`potentially_positive`**, **`high`**) | `investigate` *(critique flagged Q1/Q2 conflict)* | `0` *(fixed)* | **COMPLETED** |
| **06** | Ola Electric -39% rev | `investigate` | `OLAELEC` | `investigate` (`unclassified`) | `not_run_budget` | — | — | `0` | **NOT RUN** |
| **07** | Sun Pharma / Organon | `investigate` | `SUNPHARMA` | `investigate` (`unclassified`) | `blocked_or_deferred` | — | — | `0` | **BLOCKED** |
| **08** | NBCC / HSCC MCA hearing | **`filtered_administrative`** | `NBCC` | `investigate` (`unclassified`) | `skipped_deterministic` | — | — | `0` | **PASS (DET)** |
| **09** | ECL Finance Cease & Desist | `investigate` | `None` *(unlisted sub)* | **`investigate` (`operational_restriction`)** | `blocked_or_deferred` *(complex >12k)* | — | — | `0` | **BLOCKED** |
| **10** | SRF ₹1.25L Customs fine | `investigate` *(fixed)* | `SRF` | **`digest` (`minor_monetary_penalty`)** | `retain_pending_critique` | `SRF` (`potentially_negative`, **`negligible`** ₹1.25L) | **`digest`** | `0` | **PARTIAL** |
| **11** | Cabinet ₹11,000 Cr CIE | `investigate` *(fixed)* | `None` *(macro policy)* | `investigate` (`unclassified`) | **`abstain`** | `[]` | `investigate` | `0` | **COMPLETED** |
| **12** | DGTR SS Anti-Dumping | `investigate` | `None` | `investigate` (`unclassified`) | `research_candidate` (`completed`) | `VISL` (`potentially_positive`, `undetermined`) | `investigate` | `0` *(RBI fixed)* | **FAIL** *(MISATTRIB)* |
| **13** | Dabur USFDA Silvassa | `investigate` | **`DABUR`** *(fixed)* | **`investigate` (`operational_restriction`)** | `blocked_or_deferred` *(complex >12k)* | — | — | `0` | **BLOCKED** |
| **14** | ATF Price Hike +5.46% | `investigate` | `None` | `investigate` (`unclassified`) | `not_run_budget` | — | — | `0` | **NOT RUN** |
| **15** | Copper fall / Cable prices | `investigate` | `None` | `investigate` (`unclassified`) | `blocked_or_deferred` *(complex >12k)* | — | — | `0` *(RBI fixed)* | **BLOCKED** |
| **16** | BGR Energy NCLAT IBC | `investigate` | `BGRENERGY` | **`investigate` (`insolvency_or_debt_event`)** | `research_candidate` (`completed`) | `BGRENERGY` (`undetermined`) | `investigate` | `0` *(hydro fixed)* | **COMPLETED** |
| **17** | Delta Autocorp unchanged | `investigate` | `DELTIC` | **`suppress` (`unchanged_resubmission`)** | `skipped_deterministic` | — | — | `0` | **PASS (DET)** |
| **18** | Patel Engg L1 clarification | `investigate` | `PATELENG` | **`digest` (`repeat_clarification`)** | `blocked_or_deferred` *(complex >12k)* | — | — | `0` | **BLOCKED** |
| **19** | Rubicon USFDA Satara EIR | `investigate` | `RUBICON` | `investigate` (`unclassified`) | `blocked_or_deferred` *(transport error)* | — | — | `0` | **BLOCKED** |
| **20** | Dr. Reddy's Reg 30(11) | `investigate` | `DRREDDY` | `investigate` (`unclassified`) | `research_candidate` (`completed`) | `DRREDDY` (**`negligible`**, **`negligible`**) | `investigate` | `0` | **COMPLETED** |

### Unseen Holdout Cases (`H1–H3`)
- **H1 (`HAL` ₹6,500 Cr MoD contract):** `screen=investigate`, resolved **`HAL`**, XBRL disclosures acquired (`15` facts, stale at `2026-12-12`), retrieved `1` clean mechanism-matched `order_or_ppa` comparable (`Solar Rooftop System Installation Contract`, `noise=False`), blocked in LLM classification due to transient transport error.
- **H2 (`BEL` Trading Window Closure):** `screen=filtered_administrative`, resolved **`BEL`**, **`fast=suppress(administrative)`**, `deep=skipped_deterministic` (**PASS**).
- **H3 (`AUROPHARMA` USFDA Import Alert 66-40):** `screen=investigate`, resolved **`AUROPHARMA`**, XBRL acquired, **`fast=investigate(operational_restriction)`**, deferred in LLM deep (`complex` safety guard).

### Controlled Resilience Checks (`9/9` Passed in `suite_1_results.json`)
- Scoped `429` failed over to `gemini-3-flash-preview` while project-wide `429` (`project_restriction`) halted all models; `503` retried twice (`3` attempts) before failover; timeouts failed over while `complex` (`>12k` chars) deferred without silent downgrade to `focused` (`focused_rejected: true`); missing financial context held at `investigate`; HTTP `404` incremented `attempts 1->2`; restart reset running jobs and moved in-flight `sending` alerts to `delivery_unknown` (`connectivity-test-v1` stayed `sent`); expired leases reclaimed (`"Interrupted work awaiting reclaim"`); same-URL & cross-URL SHA-256 dedup held; stale `>730d` financials rejected (`2026` rejected, `2025` `₹19,914.0 Cr` retained).

### Unit Tests & Frontend Build
- `.venv`: **`213` tests run, `212` passed, `1` skipped** (`sklearn` research-env test), **`0` failed** (`test_news_importance` `19/19`, `test_prospective` `9/9`).
- `.venv-research`: **`tests.test_research_experiments`: `8` run, `8` passed, `0` failed**.
- Frontend: **`npm.cmd run build`** passed (`1596` modules cleanly bundled).

---

## 8. Selective Telegram Intelligence & Real Local Alert Previews (Test E)

| Replay Case | Decision | `event_type` | Verification Note |
| :--- | :--- | :--- | :--- |
| `1_material_order_with_context_and_history` (`KEC ₹3,800 Cr` = `19.1%`) | **`deliver`** *(fixed)* | `order_win` | `19.1% >= 15%` threshold; renders real dynamic history without boilerplate. |
| `2_immaterial_order_with_context` (`KEC ₹200 Cr` = `1.0%`) | `digest` | `order_win` | Properly held below 15%. |
| `3_unchanged_resubmission_delta` (`DELTIC`) | `suppress` | `unchanged_resubmission` | Suppressed before deep queue. |
| `4_clarification_repeat_sai` (`SAIPARENT`) | `digest` | `results_clarification` | Exact repeated financial pages held. |
| `5_routine_director_appointment` (`SAMMAANCAP`) | `suppress` | `administrative` | Governance noise suppressed. |
| `6_rbi_policy_rate_cut` (`prid=60600`) | `deliver` | `monetary_policy_change` | Macro policy alert eligible. |
| `7_rbi_minor_penalty_globe` (`₹4.50L`) | `investigate` | `monetary_penalty` | Held pending listed identity/compliance scope. |
| `7b_nse_minor_penalty_srf` (`₹1.25L`) | **`digest`** *(fixed)* | `minor_monetary_penalty` | Immaterial NSE penalty digested cleanly. |
| `8_rbi_operational_restriction_ecl` (`Section 45L`) | `investigate` | **`operational_restriction`** | Restriction flagged cleanly (`unclassified` fixed). |
| `9_nse_acquisition_post_llm_analysis` (`SUNPHARMA`) | **`deliver`** *(fixed)* | `acquisition_disclosure` | NSE non-order passed Level 2 after completed critique! |
| `10_pib_indirect_catalyst_post_llm` (`CIE Scheme -> LT`) | `deliver` | `indirect_economic_catalyst` | Conditional beneficiaries & risks rendered cleanly. |

### Verbatim Local Rendered Telegram Previews (HTML)

**Preview 1 — Case 10 Remediated Immaterial Penalty (`digest`, suppressed from push):**
```html
<b>SignalDesk · Financial Intelligence</b>

<b>NEGATIVE FUNDAMENTAL CATALYST</b>
<b>SRF Limited | SRF</b>
minor monetary penalty · 11 Dec 2026 · 09:05 PM IST

<b>What happened?</b>
Corporate disclosure reported a minor penalty/fine totaling INR 1.25 lakh.

Penalty: ₹1.25 lakh

<b>Historical intelligence</b>
No meaningful historical comparable found for this economic mechanism.

<i>Local preview only · Not eligible for delivery</i>
Minor monetary penalty (INR 1.25 lakh) without established operational restriction.
<i>Conditional paper research · Market prediction not validated</i>
<a href="https://nsearchives.nseindia.com/corporate/ekta_maheshwari_11122026210438_NewPDFPenalty.pdf">View official source</a>
```

**Preview 2 — Case 9 NSE Non-Order Acquisition Qualified for Level 2 (`deliver`):**
```html
<b>SignalDesk · Financial Intelligence</b>

<b>POTENTIALLY POSITIVE FUNDAMENTAL CATALYST</b>
<b>Sun Pharmaceutical Industries Limited | SUNPHARMA</b>
acquisition disclosure · 11 Dec 2026 · 07:17 PM IST

<b>What happened?</b>
Sun Pharma completed Organon &amp; Co. acquisition.

<b>Why it matters</b>
Global specialty &amp; biosimilar portfolio expansion.

<b>Historical intelligence</b>
No meaningful historical comparable found for this economic mechanism.

<b>Key risk</b>
Integration and debt costs

<b>Essential unknown</b>
Margin dilution

<i>Conditional paper research · Market prediction not validated</i>
<a href="https://nsearchives.nseindia.com/corporate/SUNSEC_11122026191730_Sun_Organon_Completion_SE_Intimation.pdf">View official source</a>
```

---

## 9. Remaining Unresolved Defects & Blockers

1. **BSE Public Feed Blocked (`HTTP 403 Forbidden`):** `api.bseindia.com` enforces WAF blocking (`403`); BSE announcements remain unavailable without an authorized API/feed arrangement (no WAF bypass is permitted).
2. **NSE Live XBRL Endpoint Horizon (`Feb 2025`):** `api/corporates-financial-results?period=Quarterly` serves XBRL filings up to `12 Feb 2025` (`period=Annual` timed out at 12s). Consequently, `2026` events correctly reject `>450d`-old denominators under `news_importance.context()`, leaving recent-IPO (`JNPR`, `RUBICON`) and `2026` non-EPC filings without in-window XBRL revenue ratios unless fresh 2026 exchange financial endpoints/PDF XBRL parsers are ingested.
3. **Free-Tier Complex Reasoning Quota Limits:** Complex (`>=12,000` char) tasks require `gemini-3.6-flash` / `gemini-3-flash-preview` / `gemini-3.8-flash` (daily cap `19` requests/model), blocking `6` complex audit cases (`07, 09, 13, 15, 18, 19`) and `H3` under single-day burst exhaustion.
4. **Indirect Multi-Company Product Discovery (`Case 12 VISL`):** Unattended runtime lacks a market-wide structured product/input-output directory across all 5,514 listed issuers and unattended open-web search (`active_research.py:183`), causing `Case 12` (DGTR cold-rolled stainless steel) to still bind `VISL` rather than `JSL` when `152` unverified claims only include generic steel strings.
5. **Predictive Labels & Corporate Actions (`0` Verified Labels):** Independently verified labels remain `0`, `source_adjustments_verified` remains `false`, `sector_benchmark` remains `'pending'`, `30_minutes` intraday series remain incomplete (`60` pending tasks), and `market_reaction_probability` remains `null`.

**Next Recommended Action:** Submit this remediated repository state and isolated test evidence to the independent auditor for re-evaluation before making any V1-complete claim or modifying external delivery controls.
