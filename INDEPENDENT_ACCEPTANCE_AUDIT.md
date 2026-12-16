# SignalDesk — Independent End-to-End Product Acceptance Audit

**Audit Date:** 2026-12-11 (IST / UTC)  
**Auditor Role:** Independent Senior Software Architect, ML Engineer, Financial Research Analyst & QA Auditor  
**System Audited:** SignalDesk (`c:\Users\AADITYA\Documents\signaldesk`)  
**Frozen AI-Auditor Case Reference SHA-256:** `d21678dee0adde51a6ddf758bf53932cf7e18a29983b995e6b8f3366150a0cd1` (frozen `2026-12-11T17:25:42.314409+00:00` prior to runtime execution)

> [!IMPORTANT]
> **Methodological Disclosure:** Reference assessments in Part 2 (`audit_cases_reference.json`) and exploratory evaluation labels are **AI-auditor assessments, not independent human expert validation**. All runtime tests, SQLite replays, failure injections, and Telegram previews were executed in isolated database copies under `scratch/audit/` with `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` removed, zero external messages sent, zero repo code modified, and all four preserved historical experiment artifacts verified unchanged by SHA-256.

---

## 1. Executive Verdict

### Final Readiness Verdicts

| Scope | Verdict | Decision Basis |
| :--- | :--- | :--- |
| **A. Ready for daily informational paper research** | **CONDITIONAL PASS** | Live market quotes (`1,448`), NSE/RBI ingestion (`367` items), deterministic order-value / unchanged-resubmission rules, grounded LLM + self-critique (`Cases 01, 02, 04, 05, 15, 16`), restart recovery, and live UI (`LiveWorkspace`) work interactively. However, **unattended daily screening is materially impaired** unless P0 bugs are fixed: deterministic pre-screen falsely drops material PPAs/orders/Cabinet schemes (`Cases 01, 02, 03, 10, 11`), PIB RSS is `100%` quarantined (`46/46` items), BSE feeds are `'unavailable'`, non-order NSE announcements cannot qualify for Level 2 Telegram delivery (`news_importance.py:228-238`), financial denominators exist for only `5` EPC firms, and free-tier Gemini/Gemma quota exhaustion + cooldowns deferred `12/20` deep cases under burst testing and left `35` deep jobs backlogged up to `5.15 hours` in production. |
| **B. Ready for validated predictive alerts** | **FAIL** | `0` independently verified outcome labels exist. The `40`-event KEC+KPIL EPC learner (`research_experiments.py`) does **not** beat a constant base-rate baseline out-of-sample (`constant_rate` Brier `0.2149` vs `logistic_order_size` `0.2330`, `logistic_size_plus_memory` `0.2378`; only 1 long trade `-2.73%` after 50 bps). Out of `180` prospective outcome tasks, `0` genuine live outcomes have completed (`3` observed provisional rows belong to a deterministic historical KEC replay), and replayed outcomes do **not** enter learner retraining (`eligible_rows` stayed `40 -> 40`). `market_reaction_probability` is always `null`. |
| **C. Ready for real trading** | **FAIL** | No order execution/OMS exists, no validated predictive edge exists, price series lack verified corporate-action adjustments (`source_adjustments_verified: false`), `30_minutes` intraday outcomes remain unaligned/pending, backtested trade metrics use non-realizable overlapping event windows (`mean_selected_stock_return_after_cost_pct`), and `real_trading` is hardcoded `false`. |

### Separate Capability Readiness Scores (Observed Evidence Only)

No core failure has been averaged away across dimensions.

| Capability | Score | Observed Evidence & Justification |
| :--- | :---: | :--- |
| **News acquisition** | **5 / 10** | Live NSE XBRL/PDF & RBI HTML ingestion runs (`367` items, median lag `15.6m`, `12` NSE + `4` RBI extracted). However, BSE is explicitly `'unavailable'`, PIB RSS points to a Hindi feed lacking `pubDate` causing `46/46` (`100%`) quarantine, and `screen()` mis-defers `Cases 01, 02, 03, 10, 11` (`deferred_relevance_uncertain`). |
| **Financial intelligence** | **5 / 10** | Grounded LLM extraction + self-critique (`financial_review`) is disciplined: it caught `Cases 01, 02, 04, 05, 15` overstatements (including reversing an erroneous `'potentially_negative'` call on Finolex cost-plus copper cuts in `Case 15` and catching an internal Q1/Q2 contradiction in `Case 05`). Weakened by missing non-EPC financial denominators (`5` companies only), Pydantic-forced `'undetermined'` materiality (`business_intelligence.py:72`), conflating a 2% stock drop with `'mixed'` fundamentals (`Case 05`), and missing earnings/penalty/restriction regex rules at `news_importance.py`. |
| **Indirect economic reasoning** | **3 / 10** | Curated `business_knowledge.py` (`11` manual edges across `20` entities) only covers a tiny demonstration. Unattended live claim retrieval uses unweighted lexical overlap across `152` unverified claims: `Case 12` (DGTR CR stainless steel anti-dumping) missed Jindal Stainless (`JSL`) and attributed impact to `VISL` (*Vedanta Iron And Steel*); `Case 15` emitted unlinked `DISCOVERED_9231e88cd26a` instead of `FINCABLES` and ignored `POLYCAB`/`HINDCOPPER`; `Case 04` emitted `DISCOVERED_618abd433c36` instead of parent `CGPOWER`. General web search (`active_research.py:183`) requires an external coding-agent bridge. |
| **Market-wide discovery** | **3 / 10** | Official directory covers `5,514` ISINs (`4,726` BSE, `3,232` NSE, `584` SME) with `1,440` live quoted equities. Beyond ticker search, coverage collapses: `resolve_identity` queries `exchange='NSE'` only (`product.py:154`), failing (`null`) on BSE-only `ANDHRAPET`, partial legal names like `"Dixon Technologies"`, and standalone tickers like `"TMPV"`; only `5` EPC firms have `financial_facts`; `COMPANY_SOURCES` has `3` entries; and `PublicResearch.refresh()` returns `'unresolved'` on unfamiliar issuers (`JNPR`, `RUBICON`, `SUNPHARMA`). |
| **Historical memory** | **3 / 10** | Deterministic `known_from` cutoffs and `16/16` deletion-invariance (`research_memory.py`) prevent look-ahead inside the `40`-row EPC corpus. In live runtime (`screening.py`), bag-of-words retrieval (`score 0.02–0.08`) returned promoter insider buys (`GOKEX`, `SUNDREXOILIPO`) for a Wind PPA (`Case 01`), RBI repo cut (`rbi-april-2025`) for stainless steel AD (`Case 12`) and copper cables (`Case 15`), and a `REPLAYED_HISTORICAL_TEST_NOT_PROSPECTIVE` record for Crompton (`Case 02`). Furthermore, `MarketWorkspace.jsx:88` reads empty `historical_market_comparables` (`[]`) instead of populated `historical_memory_candidates`, hiding all memory matches in the UI. |
| **Actual predictive learning** | **1 / 10** | `35`- and `40`-event experiments reproduce bit-for-bit (`exact_id_match: true`), confirming code hygiene, **not** predictive skill. All learned models underperform `constant_rate` Brier (`0.2149` vs `0.2300–0.2621`) across 16 chronological test events, `0` verified labels exist, intraday alignment fails, and feedback replay leaves learner training rows fixed at `40 -> 40`. |
| **Model resilience** | **6 / 10** | `ModelRouter` cleanly retries `HTTP 503` twice before failover, enforces per-model `HTTP 429` quota backoff while failing over, aborts immediately on project-wide restrictions, enforces `focused`-only capability checks (`deferred_no_qualified_available_model` rather than silent downgrade), and preserves lease state across restarts. Degraded in practice by exhausted `19/19` daily safety caps on `gemini-3.6-flash` / `gemini-3-flash-preview` plus `invalid_response` / `transient_service` cooldowns causing `12/20` deep deferrals under burst load and an `app_schema_valid: 0` telemetry bug in `router.sqlite3`. |
| **Telegram usefulness** | **3 / 10** | HTML templates, UTF-16 chunking, idempotent `live_alerts` keys, and `delivery_unknown` crash safety work well. In practice, pre-pause Level 1 pushed `8` noisy alerts (`DELTIC` unchanged resubmission, `SAIPARENT` repeat clarification, `Globe Fincap` ₹4.5L NBFC penalty, coop-bank Section 35A); Level 2 blocks **all** non-order NSE announcements (`Case 05` Polycab, `Case 07` Sun Pharma, `Case 16` BGR Energy, `Case 04` CG Power); `19.1%` order/revenue misses the `20%` `highly_selective` threshold (`digest`); and every preview hardcodes `"Comparable-event evidence remains insufficient..."` (`news_importance.py:274`). |
| **Operational reliability** | **5 / 10** | Cross-URL SHA-256 dedup, stale `>730d` financial exclusion (`kec_context_2026` rejected -> `2025` `19,914.0 Cr` retained), HTTP 404 retry backoff, and restart lease reclaim all passed controlled fault tests. Under real load, throughput is bottlenecked by deep inference + backlog: `35` pending deep jobs (oldest `18,526s` / `5.15h`), median deep E2E `1,903.2s` (`31.7m`, p95 `3.05h`), `11` pending / `4` failed resolution jobs, and `5` fragmented/dormant pipelines. |
| **Daily-use product readiness** | **4 / 10** | `LiveWorkspace` & `ProductWorkspace` serve real SmartAPI market breadth and live NSE/RBI items. Usability suffers from empty historical comparables in `NewsDetail` (`MarketWorkspace.jsx:88`), mojibake `?` separators across `MarketWorkspace.jsx:48`, `LiveWorkspace.jsx:163,171`, `Research.jsx:98`, and `ProjectGuide.jsx:43`, empty legacy `#imported`/`#outcomes` tables (`events=0`), a stale Dec 8 `#engine` collector (`14,331` candles), and static pre-baked JSON behind `#research` and `BusinessKnowledge`. |

---

## 2. Original Requirements Traceability Matrix

### Classification Taxonomy
- **Working end to end:** Implemented, wired to runtime/API/UI, and verified cleanly on real inputs.
- **Implemented but not demonstrated:** Executable code exists, not exercised/completed on live prospective runs.
- **Partially implemented:** Works for narrow subsets/happy paths, fails across general market/edge cases.
- **Manually assisted:** Requires human curation or an external coding-agent bridge.
- **Hardcoded demonstration:** Static JSON / hardcoded literal / fixed demo data presented as capability.
- **Broken:** Wired in code/UI but fails functionally due to logic mismatch, broken feed, or dead-end gating.
- **Missing:** Required by `VISION.md` / product objective but absent from codebase.

| Original Requirement | Classification | Code, Functions, Tables, Endpoints, Workers | Observed Gap / Notes |
| :--- | :--- | :--- | :--- |
| Live NSE & RBI news discovery | **Working end to end** (partially gated at screen) | `server/live_paper.py`, `server/public_research.py` (`OFFICIAL_SOURCES`), `live_news`, `POST/GET /api/live/status`, daemon worker (`app.py` / `live_paper.py`) | NSE (`314` rows) and RBI (`25` rows) ingest cleanly (`median` lag `15.6m`). `screen()` over-defers real orders/schemes (`Cases 01, 02, 03, 10, 11`). |
| BSE corporate filing discovery | **Missing** / Explicit Stub | `server/public_research.py:18-19` (`'bse': {'url': None, 'kind': 'unavailable'}`) | Zero BSE announcements enter `live_news`. |
| PIB government policy discovery | **Broken** | `server/public_research.py:21-27` (`ModId=6&Lang=1&Regid=3`), `live_news` | Feed currently emits Hindi releases with no `pubDate`, causing `46/46` PIB items to be `'quarantined_publication'`. |
| Official PDF / XBRL acquisition & text extraction | **Working end to end** | `server/extraction.py`, `server/screening.py` (bounded page pack selector), `research_artifacts`, `research_sources` | Downloaded & packed PDFs up to `36` pages (`1.54 MB` `Case 07`) and `18` pages (`6.48 MB` `Case 17`). Retries transient 404/download failures cleanly. |
| Security directory & exact issuer resolution | **Partially implemented** | `server/product.py` (`search`, `resolve_identity`, `securities` table in `runtime/market.sqlite3`), `GET /api/product/overview`, `GET /api/product/search` | `5,514` ISINs indexed and `search()` finds queries cleanly; `resolve_identity` queries `exchange='NSE'` only (`product.py:154`), missing all `4,726` BSE rows, partial names (`"Dixon Technologies"`), and standalone tickers (`"TMPV"`). |
| Financial statement extraction & revenue scaling | **Partially implemented** (EPC-only) | `server/financial_evidence.py`, `server/fundamental.py`, `research_facts` (`runtime/historical/epc.sqlite3`), `server/news_importance.py` (`_financial_context`) | Works accurately for `5` EPC firms (`BAJEL, KEC, KPIL, SKIPPER, TRANSRAILL`, `326` facts) with 730-day freshness check (`Case 0` KEC `₹19,914 Cr`). Absent for the other `5,509` ISINs; `PublicResearch.refresh()` fails `'unresolved'` beyond `COMPANY_SOURCES` (`3` firms). |
| Deterministic triage & unchanged-disclosure suppression | **Partially implemented** | `server/news_importance.py` (`assess`, order & unchanged-resubmission regex), `server/live_paper.py` (`_screen_event`) | Reliably detects confirmed rupee order values (`CROMPTON ₹53.2 Cr`) and explicit unchanged resubmissions (`DELTIC`). Lacks rules for earnings jumps, insolvencies, operational cease-and-desist restrictions (`Case 09`), or minor penalties (`Case 10`). |
| Grounded LLM event classification, hypothesis & self-critique | **Working end to end** (subject to model availability) | `server/business_intelligence.py` (`classify_development`, `reason`, `critique`), `server/model_router.py`, `server/gemini.py`, `research_generative_calls` | Strong evidence hygiene and adversarial critique on `Cases 01, 02, 04, 05, 12, 15, 16`. Materiality field locked to `Literal['undetermined']` (`business_intelligence.py:72`). Choked under burst/depleted quota (`12/20` blocked). |
| Materiality assessment | **Partially implemented** / Structural Block | `server/business_intelligence.py:72` (`materiality: Literal['undetermined']`), `server/news_importance.py:92-120` | Deterministic ratio works ONLY when `order_value_cr` AND in-window EPC `annual_revenue_cr` exist; all LLM hypotheses lock materiality to `'undetermined'`. |
| Indirect multi-company economic reasoning | **Manually assisted** / **Broken** at scale | `server/business_knowledge.py` (`11` manual edges), `server/screening.py` (lexical claim retrieval), `server/active_research.py` (`external_agent_web_bridge_required`) | Live lexical retrieval across `152` unverified claims failed `Case 12` (picked `VISL` instead of `JSL`), omitted `CGPOWER` parent (`Case 04` `DISCOVERED_*`), and omitted `FINCABLES`/`POLYCAB` (`Case 15`). Unattended external search does not exist (`active_research.py:183`). |
| Historical memory comparison | **Broken** (UI) / **Partially implemented** (Backend) | `server/research_memory.py` (EPC cohort), `server/screening.py:188,306` (`historical_memory_candidates`), `src/MarketWorkspace.jsx:88` (`historical_market_comparables`), `server/news_importance.py:274` | `research_memory.py` passes leakage & deletion-invariance checks for EPC orders. Live lexical memory returns unrelated hits (`0.02–0.08`) including synthetic `replay-test`; UI reads empty `historical_market_comparables` (`[]`); Telegram hardcodes insufficient-evidence string. |
| Autonomous predictive learning & outcome tracking feedback loop | **Implemented but not demonstrated** (Tracking) / **Broken** (Feedback Loop) | `server/research_experiments.py`, `server/research_evaluation.py`, `tools/observe_prospective.py`, `tools/refresh_live_learning.py`, `tools/expand_historical_learning.py`, `research_prospective_outcomes` | Reproduces static `35`/`40`-event KEC+KPIL studies. `observe_prospective` creates `180` tasks (`75` future market data, `75` pending identity, `26` pending intraday, `3` deterministic replay provisional), `0` genuine live outcomes completed, and observed/replayed outcomes NEVER enter training (`40 -> 40`). |
| Selective Telegram delivery & crash safety | **Partially implemented** / **Broken** (Level 2 non-orders) | `server/news_importance.py:228-238`, `server/live_paper.py` (delivery worker, `live_alerts`, `live_delivery_log`), `/api/live/status` | Formatting, UTF-16 sizing, dedup, `sent`/`delivery_unknown` persistence work cleanly. `level1` sent `8` unfiltered alerts before pause; `level2` blocks every non-order NSE filing (`Case 05, 07, 16`); `19.1%` order fails `20%` `highly_selective` bar. |
| Frontend product & research UI | **Partially implemented** (Mix of live + stale/static/broken views) | `src/main.jsx`, `src/LiveWorkspace.jsx`, `src/MarketWorkspace.jsx`, `src/Research.jsx`, `src/BusinessKnowledge.jsx`, `src/Engine.jsx`, `src/Dashboard.jsx`, `src/Workflows.jsx` | `ProductWorkspace` shows live quotes (`1,448`) & live `live_news`; `MarketWorkspace.jsx:88` breaks historical links; `?` mojibake across 4 JSX files; `/api/workspace` has `0` events leaving `#imported` & `#outcomes` empty; `#engine` shows stopped Dec 8 collector (`14,331` candles); `#research` and `BusinessKnowledge` render static pre-baked JSONs. |

### Architecture Fragmentation: 5 Overlapping / Disconnected Pipelines
Inspection identified five parallel pipelines coexisting across `server/`, `tools/`, and SQLite stores (`signaldesk.sqlite3`, `runtime/live-paper.sqlite3`, `runtime/market.sqlite3`, `runtime/historical/epc.sqlite3`, `runtime/inference/gemini/router.sqlite3`):
1. **Legacy manual/fixture dashboard (`app.py`, `paper.py`, `intelligence.py`):** Uses `signaldesk.sqlite3` (`events=0`, `outcomes=0`, `paper_runs=0`). Powers `/api/workspace` and Advanced `#imported`/`#outcomes` (currently empty tables).
2. **Legacy 12-instrument collector (`engine.py`):** Uses `engine_*` tables in `signaldesk.sqlite3` (`engine_instruments=12`, `engine_candles=14,331`, `engine_filings=81`, `engine_documents=2`). Halted since Dec 8, still wired into collapsed UI `#engine`.
3. **Historical EPC learner (`research.py`, `fundamental.py`, `research_memory.py`, `research_evaluation.py`, `research_experiments.py`, `tools/expand_historical_learning.py`):** Operates on `runtime/historical/epc.sqlite3` (`1.16 GB`) for `KEC` & `KPIL` (`40` records) -> outputs static JSONs (`workbench.json`, `scorecard.json`) rendered by `#research`.
4. **Curated knowledge graph & agent-bridge active research (`business_knowledge.py`, `active_research.py`, `tools/complete_intelligence_cycles.py`):** `20` entities, `11` manual edges, external coding-agent web search bridge -> writes static `business_knowledge.json` (`3` companies / Sep 2024 transmission policy).
5. **Live paper product (`live_paper.py`, `screening.py`, `business_intelligence.py`, `news_importance.py`, `product.py`, `model_router.py`, `gemini.py`):** Active daemon PID `8020` on `127.0.0.1:3000`, using `live-paper.sqlite3`, `market.sqlite3`, `router.sqlite3`, and reading/writing claims into `epc.sqlite3`.

---

## 3. All 20 Autonomous Financial Intelligence Test Cases (Part 2)

All 20 cases were constructed from real public Indian equity disclosures/news and stored in `scratch/audit/audit_cases_inputs.json` alongside raw binary payloads (`case_01_doc.bin` .. `case_20_doc.bin`). Expected outcomes (`audit_cases_reference.json`) were **AI-auditor reference assessments (not independent human expert validation)**, frozen before execution (`SHA-256: d21678dee0adde51a6ddf758bf53932cf7e18a29983b995e6b8f3366150a0cd1`), and withheld from runtime inputs.  
Runtime execution (`scratch/audit/run_20_cases.py`) ran the unmodified pipeline (`ProductDirectory`, `_screen_event`, bounded document extraction, `news_importance.assess`, `screening.py` -> `classify`/`reason`/`critique`, and post-analysis `news_importance.assess`) against an isolated copy of the live `router.sqlite3` and `epc.sqlite3` snapshot.

### Summary Scorecard Across All 20 Cases
- **PASS:** `1` (`Case 17` — deterministic `unchanged_resubmission` suppression at `fast_decision`).
- **PARTIAL PASS:** `6` (`Cases 01, 02, 04, 05, 15, 16` — deep pipeline completed cleanly with strong grounded critique, but degraded by screen misses, missing denominators, `DISCOVERED_*` unlinked IDs, price-drop conflation, or post-gate/historical defects).
- **FAIL:** `1` (`Case 12` — DGTR stainless steel anti-dumping investigation misattributed to `VISL`, missed `JSL`, matched `rbi-april-2025`).
- **BLOCKED:** `12` (`Cases 03, 06, 07, 08, 09, 10, 11, 13, 14, 18, 19, 20` — blocked in deep inference by authentic quota exhaustion of flagship models `19/19` + `invalid_response` / `transient_service` cooldowns on `gemma-4-26b-a4b-it`, `gemma-4-31b-it`, `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-4-hydrogen`, `gemini-3.8-flash` during burst replay).

---

### Case 01 — Genuinely material confirmed order (`Juniper Green Energy Limited` / `JNPR`)
- **Source & Publication Timestamp:** NSE filing (`https://nsearchives.nseindia.in/corporate/JGEL2025_11122026222008_2026_12_11_Regulation_30_JGEL_GUVNL_PPA_Gamma_2.pdf`), pub `11-Dec-2026 22:20:22` (`2026-12-11T16:50:22+00:00`, `publisher_feed_assertion_not_independently_verified`).
- **Information Supplied to SignalDesk:** Title `Juniper Green Energy Limited`, description of GUVNL 50 MW Wind Power PPA, `256,391` byte raw PDF (`[1, 2]/2` pages packed). No ticker/answer injected.
- **Actual Affected Companies Discovered:** `JNPR` (*Juniper Green Energy Limited*, `official_security_directory`, `HYP[0]`: `potentially_positive`).
- **Actual Financial Reasoning Generated:** Recognized 25-year PPA via wholly-owned subsidiary *Juniper Green Gamma Two Private Limited* expected to generate `~INR 47.00 crore` annual revenue from Dec 10, 2028 (`SCSD`).
- **Financial Calculations & Supporting Evidence:** Extracted `50 MW` & `~INR 47.00 crore` exact quote from PDF & XBRL claim; `fast_fact=None` (deterministic order regex missed PPA format); no revenue denominator ratio calculated (`JNPR` `research_facts = 0`).
- **Materiality Assessment:** Forced `'undetermined'` (`evidence_limits` explicitly noted parent revenue unavailable and SCSD deferred to Dec 2028).
- **Historical Comparisons Retrieved:** `3` candidates returned (`GOKEX` PIT insider share purchase `0.0714`, `SUNDREXOILIPO` promoter share purchase `0.0625`, Synthimed Labs SHA `0.0526` — all noisy lexical mismatches, `outcomes: unavailable`); UI `historical_market_comparables: []`.
- **Counterarguments & Unknowns:** Noted commissioning risk, 25-year operational/degradation/regulatory risk, unknown actual commissioning date and final CAPEX, and unknown parent consolidated revenue share.
- **Critique Results (`completed`, `quant=False`):** Flagged hypothesis overstatement (`"realized consistently"` over 25 years vs `"Expected Annual Revenue" ~INR 47 Cr`), missing CAPEX/OPEX, and missing `JNPR` total revenue.
- **Alert Eligibility:** `screen_status = deferred_relevance_uncertain` (would have been dropped before queue in live daemon); `fast_decision = investigate`; `post_decision = investigate` (`Completed reasoning does not establish notification importance, current exposure or incremental economics`).
- **Processing Time & Models Used:** `56.11s` | `['gemini-3.1-flash-lite', 'gemma-4-26b-a4b-it', 'gemma-4-31b-it']`.
- **Unsupported Claims:** None unflagged (`financial_review` explicitly caught the `"realized consistently"` extrapolation).
- **Expected vs Actual (AI-Auditor Reference):** Expected `JNPR` (`potentially_positive`), material or requires denominator, `investigate_or_deliver_if_revenue_known` vs Actual discovered `JNPR` (`potentially_positive`), deferred at deterministic screen, `investigate` post-gate, garbage historical matches.
- **Verdict:** **PARTIAL PASS**

---

### Case 02 — Financially insignificant order (`Crompton Greaves Consumer Electricals Limited` / `CROMPTON`)
- **Source & Publication Timestamp:** NSE filing (`https://nsearchives.nseindia.com/corporate/Crompton123_11122026191221_SEIntimation.pdf`), pub `11-Dec-2026 19:12:33` (`2026-12-11T13:42:33+00:00`).
- **Information Supplied:** Title `Crompton Greaves Consumer Electricals Limited`, description of 5,000 additional solar rooftop units (`Rs. 53.2 Crore excl. GST`, NREDCAP), `321,787` byte PDF (`[1, 2]/2` pages).
- **Affected Companies Discovered:** `CROMPTON` (`HYP[0]`: `potentially_positive`).
- **Financial Reasoning:** 5,000 units (`Rs. 53.2 Crore`) provide near-term revenue (~3 months) under CAPEX/Utility-Led Aggregation with APEPDCL and a project partner.
- **Financial Calculations & Evidence:** `fast_fact` extracted `order_value_cr: 53.2` deterministically (`"The company disclosed a confirmed order worth INR 53.20 crore"`). `annual_revenue_cr: null`, `order_revenue_ratio_pct: null` (Crompton missing from `research_facts`).
- **Materiality Assessment:** `undetermined` (failed to recognize `<1%` insignificance vs ~₹7,800+ Cr annual scale due to missing financial denominator).
- **Historical Comparisons Retrieved:** `1` candidate (`replay-test-kec-20250501`, `0.0556` — synthetic KEC test record!), UI `historical_market_comparables: []`.
- **Counterarguments & Unknowns:** Payment delays in government CAPEX schemes, unnamed partner margin/revenue split, thin competitive-bidding margins, unknown net profit/unit and delay penalties.
- **Critique Results (`completed`, `quant=False`):** Flagged unsupported assumptions (`"near-term revenue stream"` ignores payment lags; `"execution strength"` based on 38,699 unit count lacks profitability evidence) and missing total revenue/cost data.
- **Alert Eligibility:** `screen_status = deferred_relevance_uncertain`; `fast_decision = investigate` (`order_win`); `post_decision = investigate`.
- **Processing Time & Models Used:** `80.58s` | `['gemini-3.1-flash-lite', 'gemma-4-26b-a4b-it']` (plus intermediate `transport_or_response_error` retries across `3.1-flash-lite`, `3.5-flash-lite`, `3.8-flash`).
- **Unsupported Claims:** Caught by `financial_review`.
- **Expected vs Actual (AI-Auditor Reference):** Expected `CROMPTON`, immaterial `<1%`, `digest_or_suppress` vs Actual missed deterministic screen (`deferred_relevance_uncertain`), extracted `₹53.2 Cr` cleanly but lacked revenue denominator to suppress/digest, retrieved synthetic replay row.
- **Verdict:** **PARTIAL PASS**

---

### Case 03 — Routine order large in absolute terms (`Larsen & Toubro Limited` / `LT`)
- **Source & Publication Timestamp:** L&T Press Release (`https://www.larsentoubro.com/pressreleases/2026/2026-07-20-lt-wins-orders-mega-for-metals-minerals-business`), pub `20-Jul-2026 15:00:00` (`2026-07-20T09:30:00+00:00`).
- **Information Supplied:** Title `Larsen & Toubro Limited`, description `L&T Wins Orders (Mega*) for Metals & Minerals Business`, `3,241` bytes HTML text (`[1]/1`).
- **Affected Companies Discovered:** Security directory resolved `(LT, Larsen & Toubro Limited, NSE)`; classification completed (`EPC orders for iron ore, steel, and zinc processing`, unknowns: `[Project values, completion dates, client identities]`); deep reasoning not executed.
- **Financial Reasoning / Calculations / Materiality / Historical / Critique:** None (`DEEP_DEC=deferred`, `post_decision=None`, `historical_memory_candidates=[]`).
- **Counterarguments & Unknowns (classification level):** Correctly flagged undisclosed exact rupee values (`unknowns=['Project values', ...]`).
- **Alert Eligibility:** `screen_status = deferred_relevance_uncertain`; `fast_decision = investigate` (`unclassified`).
- **Processing Time & Models Used:** `17.86s` | `['gemini-3.1-flash-lite', 'gemini-3.5-flash-lite']` -> `InferenceError: gemini-4-hydrogen / routing: deferred_no_qualified_available_model`.
- **Unsupported Claims:** None emitted.
- **Expected vs Actual (AI-Auditor Reference):** Expected `LT`, routine `4-6%` unquantified (`Mega` band `₹10k–15k Cr` vs `>₹2.5L Cr` rev), `investigate_or_digest` vs Actual mis-deferred at pre-screen (`deferred_relevance_uncertain`) and blocked before deep reasoning.
- **Verdict:** **BLOCKED**

---

### Case 04 — Order cancellation (`CG Power and Industrial Solutions Limited` / `CGPOWER`)
- **Source & Publication Timestamp:** Business Standard (`https://www.business-standard.com/markets/capital-market-news/cg-power-industrial-solutions-update-on-order-from-chittaranjan-locomotive-works-125112400125_1.html`), pub `24-Nov-2025 10:30:00` (`2025-11-24T05:00:00+00:00`).
- **Information Supplied:** Title `CG Power and Industrial Solutions Limited`, description `CG Power & Industrial Solutions update on cancellation of Loco Kavach order from Chittaranjan Locomotive Works`, `2,197` bytes (`[1]/1`).
- **Affected Companies Discovered:** Top-level `security_identity` resolved `(CGPOWER, NSE)`, **HOWEVER** `HYP[0]` emitted `company_id = DISCOVERED_618abd433c36` (*G.G. Tronics India*) instead of `CGPOWER` despite retrieving `CG Power & Industrial Solutions --owns_subsidiary--> G.G. Tronics India`!
- **Financial Reasoning:** `potentially_negative` — cancellation due to approval timelines delays near-term revenue at subsidiary G.G. Tronics, partially mitigated by retained eligibility for upcoming bulk tenders.
- **Financial Calculations & Evidence:** None (`fast_fact=None`; cancellation monetary value not disclosed in article).
- **Materiality Assessment:** `undetermined`.
- **Historical Comparisons Retrieved:** `2` irrelevant hits (`replay-test-kec-20250501` `0.0435`, `transmission-earlier-context-2024` `0.0256`); UI `[]`.
- **Counterarguments & Unknowns:** Order was `'Developmental'` (possibly R&D/low-margin); bulk tender eligibility preserved; unknown contract value, sunk ISA/RDSO costs, and bulk tender probability.
- **Critique Results (`completed`, `quant=False`):** Flagged `"immediate revenue loss"` and `"material component"` claims as unsupported without contract value or subsidiary revenue share.
- **Alert Eligibility:** `screen_status = investigate`; `fast_decision = investigate`; `post_decision = investigate` (`"Resolve listed security identities before sending company-specific indirect hypotheses"` — blocked by its own failure to map subsidiary to `CGPOWER`).
- **Processing Time & Models Used:** `38.86s` | `['gemini-3.1-flash-lite', 'gemini-3.5-flash-lite', 'gemma-4-26b-a4b-it']`.
- **Unsupported Claims:** Caught by `financial_review`.
- **Expected vs Actual (AI-Auditor Reference):** Expected `CGPOWER` (`potentially_negative`, moderate subsidiary backlog loss) vs Actual good nuanced economic reasoning & critique, but misbound hypothesis ID to unlinked `DISCOVERED_618abd433c36` instead of `CGPOWER`.
- **Verdict:** **PARTIAL PASS**

---

### Case 05 — Major earnings improvement (`Polycab India Limited` / `POLYCAB`)
- **Source & Publication Timestamp:** Upstox News (`https://upstox.com/news/market-news/earnings/polycab-india-q2-earnings-net-profit-jumps-49-to-989-crore-revenue-rises-53-shares-fail/article-201906/`), pub `20-Oct-2026 16:00:00` (`2026-10-20T10:30:00+00:00`).
- **Information Supplied:** Headline `Polycab India Q2 FY27 financial results: Net profit jumps 49% YoY to Rs 989 crore, revenue rises 53%`, `2,653` bytes (`[1]/1`).
- **Affected Companies Discovered:** `POLYCAB` (*Polycab India Limited*, `NSE`, `HYP[0]`).
- **Financial Reasoning:** Identified `+53%` YoY revenue growth and `+62%` EBITDA growth driven by wires & cables infrastructure demand, **BUT assigned `direction = 'mixed'`** because the source mentioned a `2%` stock drop (`"discrepancy between realized financial performance and investor expectations"` — conflating market reaction with fundamental strength). Notably spotted an internal contradiction in the Upstox article (Q2FY27 headline vs Q1FY27 `₹990 Cr` body text).
- **Financial Calculations & Evidence:** `fast_fact=None` (no deterministic earnings rule); `evidence_refresh_requests: 4` triggered (`POLYCAB` absent from `research_facts`).
- **Materiality Assessment:** `undetermined`.
- **Historical Comparisons Retrieved:** `2` irrelevant hits (`transmission-earlier-context-2024` `0.0811`, `rbi-april-2025` `0.05`); UI `[]`.
- **Counterarguments & Unknowns:** Share price `-2%` despite strong beat; revenue inflation via copper pass-through vs organic volume; FMEG segment drag; fiscal period discrepancy.
- **Critique Results (`completed`, `quant=False`):** Flagged `"significant operational leverage"` and the `2%`-drop expectations inference as unsupported; listed missing volume-vs-price, FMEG, and baseline margin inputs.
- **Alert Eligibility:** `screen_status = investigate`; `fast_decision = investigate`; `post_decision = investigate` (`event_type=unclassified` — NSE non-order dead-end).
- **Processing Time & Models Used:** `37.89s` | `['gemini-3.1-flash-lite', 'gemma-4-31b-it']`.
- **Unsupported Claims:** `"operational leverage"` & expectation-gap claim caught by `financial_review`; fundamental direction `'mixed'` misclassified.
- **Expected vs Actual (AI-Auditor Reference):** Expected `POLYCAB`, `potentially_positive`, `material_earnings_expansion` vs Actual caught source contradiction and lacked financial context (`4` refresh requests), but rated fundamental direction `'mixed'` on stock drop and cannot deliver NSE earnings via Telegram.
- **Verdict:** **PARTIAL PASS**

---

### Case 06 — Financial deterioration (`Ola Electric Mobility Limited` / `OLAELEC`)
- **Source & Publication Timestamp:** Sahi News (`https://www.sahi.com/news/ola-electric-reports-q2-revenue-of-421-crore-versus-690-crore-yoy`), pub `06-Nov-2026 18:00:00` (`2026-11-06T12:30:00+00:00`).
- **Information Supplied:** Revenue drop `-39% YoY` (`₹421 Cr` vs `₹690 Cr`), net loss `₹362 Cr`, `4,381` bytes (`[1]/1`).
- **Affected Companies Discovered:** Resolved `(OLAELEC, Ola Electric Mobility Limited, NSE)`; classification ran (`revenue contraction and narrowed net loss`).
- **Reasoning / Calculations / Materiality / Historical / Critique:** Deep reasoning deferred (`DEEP_DEC=deferred`, `post_decision=None`).
- **Alert Eligibility:** `screen_status = investigate`, `fast_decision = investigate` (`unclassified`).
- **Processing Time & Models Used:** `10.50s` | `['gemini-3.1-flash-lite']` -> `InferenceError: gemini-4-hydrogen / routing: deferred_no_qualified_available_model`.
- **Expected vs Actual:** Blocked before deep hypothesis generation.
- **Verdict:** **BLOCKED**

---

### Case 07 — Meaningful acquisition (`Sun Pharmaceutical Industries Limited` / `SUNPHARMA`)
- **Source & Publication Timestamp:** NSE filing (`https://nsearchives.nseindia.com/corporate/SUNSEC_11122026191730_Sun_Organon_Completion_SE_Intimation.pdf`), pub `11-Dec-2026 19:17:48` (`2026-12-11T13:47:48+00:00`).
- **Information Supplied:** Completion of Organon & Co. acquisition, `1,544,823` bytes PDF (`[1, 23, 2, 4, 10, 13, 3, 8]/36` pages packed).
- **Affected Companies Discovered:** Resolved `(SUNPHARMA, NSE)`; `fast_fact` emitted generic `{'category': 'Acquisition disclosure'}` with all numeric fields `null`.
- **Reasoning / Calculations / Materiality / Historical / Critique:** Deferred at classification (`InferenceError: gemini-3.5-flash-lite / generateContent: transport_or_response_error`, `attempts=[('gemini-3.1-flash-lite', 'transport_or_response_error'), ('gemini-3.5-flash-lite', 'http_error'), ('gemini-3.5-flash-lite', 'transport_or_response_error')]`).
- **Alert Eligibility:** `screen=investigate`, `fast=investigate`, `deep=deferred`.
- **Processing Time & Models Used:** `22.42s` | `models=[]`.
- **Expected vs Actual:** Packed 8/36 pages & resolved `SUNPHARMA`; blocked by LLM errors.
- **Verdict:** **BLOCKED**

---

### Case 08 — Internal restructuring without incremental economics (`NBCC (India) Limited` / `NBCC`)
- **Source & Publication Timestamp:** NSE filing (`https://nsearchives.nseindia.com/corporate/NBCC_11122026133632_IntimationofDateofHeraingNSEBSE11122026.pdf`), pub `11-Dec-2026 13:38:50` (`2026-12-11T08:08:50+00:00`).
- **Information Supplied:** MCA hearing date fixation for Scheme of Arrangement merging wholly-owned subsidiary HSCC into parent NBCC (`294,312` bytes, `[1]/1`).
- **Affected Companies Discovered:** Resolved `(NBCC, NSE)`.
- **Alert Eligibility & Deterministic Gap:** `screen_status = investigate`, `fast_decision = investigate` (`unclassified`) — **did NOT filter/suppress procedural hearing notice on wholly-owned subsidiary merger**. Deep blocked immediately (`0` attempts).
- **Processing Time & Models Used:** `3.56s` | `[]` | `InferenceError: gemma-4-26b-a4b-it / routing: deferred_no_qualified_available_model`.
- **Verdict:** **BLOCKED**

---

### Case 09 — Significant regulatory penalty / restriction (`ECL Finance & EARCL` / `EDELWEISS`)
- **Source & Publication Timestamp:** RBI Press Release (`https://rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid=57994`), pub `29-May-2024 18:00:00` (`2024-05-29T12:30:00+00:00`).
- **Information Supplied:** Section 45L(1)(b) / Section 30A SARFAESI cease-and-desist supervisory restrictions against ECL Finance & EARCL (`6,600` bytes, `[1, 2]/2`).
- **Affected Companies Discovered:** `security_identity = (None, None, None)` — failed to resolve unlisted operating subsidiaries to listed parent `EDELWEISS`.
- **Alert Eligibility & Deterministic Gap:** `screen=investigate`, `fast_decision = investigate`, **`event_type = 'unclassified'`** (`news_importance.py` does NOT recognize `"cease and desist"` supervisory restrictions). Deep blocked immediately.
- **Processing Time & Models Used:** `3.24s` | `[]` | `deferred_no_qualified_available_model`.
- **Verdict:** **BLOCKED**

---

### Case 10 — Financially immaterial penalty (`SRF Limited` / `SRF`)
- **Source & Publication Timestamp:** NSE filing (`https://nsearchives.nseindia.com/corporate/ekta_maheshwari_11122026210438_NewPDFPenalty.pdf`), pub `11-Dec-2026 21:05:31` (`2026-12-11T15:35:31+00:00`).
- **Information Supplied:** Customs redemption fine `₹1,00,000` + penalty `₹25,000` (`₹1.25 lakh`), `237,953` bytes PDF (`[1]/1`).
- **Affected Companies Discovered:** Resolved `(SRF, NSE)`.
- **Alert Eligibility & Deterministic Gap:** `screen_status = deferred_relevance_uncertain`, `fast_decision = investigate` (`event_type='unclassified'` — failed to detect ₹1.25 lakh minor penalty). Deep blocked.
- **Processing Time & Models Used:** `2.61s` | `[]` | `deferred_no_qualified_available_model`.
- **Verdict:** **BLOCKED**

---

### Case 11 — Domestic government policy (`Cabinet ₹11,000 Cr CIE Manufacturing Scheme`)
- **Source & Publication Timestamp:** PIB Release (`https://www.pib.gov.in/PressReleasePage.aspx?PRID=2341185&reg=48&lang=2`), pub `25-Nov-2026 16:00:00` (`2026-11-25T10:30:00+00:00`).
- **Information Supplied:** Union Cabinet ₹11,000 Cr Construction & Infrastructure Equipment manufacturing scheme (`6,037` bytes, `[1, 2]/2`).
- **Affected Companies Discovered:** None (`(None, None, None)`).
- **Alert Eligibility & Deterministic Defect:** **`screen_status = deferred_relevance_uncertain`**! A major ₹11,000 Cr Cabinet industrial manufacturing policy from PIB fails SignalDesk's deterministic pre-screen before LLM ever sees it. Deep blocked.
- **Processing Time & Models Used:** `2.82s` | `[]` | `deferred_no_qualified_available_model`.
- **Verdict:** **BLOCKED**

---

### Case 12 — International trade restriction (`DGTR Anti-Dumping Investigation: CR Flat Stainless Steel`)
- **Source & Publication Timestamp:** DGTR initiation notice (`https://www.dgtr.gov.in/en/anti-dumping-cases/anti-dumping-investigation-concerning-imports-cold-rolled-flat-products`), pub `01-Oct-2026 15:00:00` (`2026-10-01T09:30:00+00:00`).
- **Information Supplied:** Initiation of anti-dumping investigation into 300/400 series cold rolled flat stainless steel from China PR, Indonesia, and Vietnam (`1,057` bytes HTML, `[1]/1`).
- **Affected Companies Discovered:** **`VISL`** (*Vedanta Iron And Steel Limited*) ONLY (`HYP[0]`: `undetermined`). Completely missed Jindal Stainless (`JSL`) and downstream stainless steel consumers because SignalDesk lacks market-wide company product profiles (`ENTERO` & `LT` also retrieved by lexical noise).
- **Financial Reasoning:** Generic macro hypothesis that anti-dumping investigation "may alter domestic market competition or input costs for steel manufacturers", guessed onto `VISL` purely via broad claim `"manufacture and sale of iron, steel, their alloys"`.
- **Financial Calculations & Evidence:** None (`quant=False`); cited `VISL` claim (`score=0.064`) that didn't mention stainless 300/400 series.
- **Materiality Assessment:** `undetermined`.
- **Historical Comparisons Retrieved:** `1` unrelated candidate: `rbi-april-2025` (`Monetary Policy Statement`, `score=0.0227`), UI `[]`.
- **Counterarguments & Unknowns:** Noted `VISL` may produce different steel grades, investigation may not result in duties, and `VISL` could be a consumer rather than producer.
- **Critique Results (`completed`, `quant=False`):** Flagged assumption that `VISL` makes 300/400 series CR flat stainless steel as unsupported and rejected irrelevant `ENTERO`/`LT` claims.
- **Alert Eligibility:** `screen=investigate`, `fast=investigate`, `post_decision = investigate` (`Ambiguous, proposed or irrelevant development lacks established incremental significance`).
- **Processing Time & Models Used:** `29.51s` | `['gemini-3.1-flash-lite', 'gemma-4-26b-a4b-it']`.
- **Unsupported Claims:** Hypothesis selected wrong company (`VISL`) on unverified grade overlap; critique flagged it; no alert delivered.
- **Expected vs Actual (AI-Auditor Reference):** Expected domestic stainless producers (`JSL`) vs downstream users or principled abstention due to absent product claims (`abstain=True`) vs Actual misattributed to `VISL` without abstaining (`abstention_reason=None`), missed `JSL`, matched RBI repo cut as comparable.
- **Verdict:** **FAIL**

---

### Case 13 — Competitor disruption (`Dabur India Silvassa USFDA Warning Letter & Import Alert`)
- **Source & Publication Timestamp:** Business Standard (`https://www.business-standard.com/companies/news/usfda-issues-warning-letter-to-dabur-over-cgmp-lapses-at-silvassa-plant-126080501758_1.html`), pub `05-Aug-2026 18:00:00` (`2026-08-05T12:30:00+00:00`).
- **Information Supplied:** USFDA CGMP warning letter + Import Alert 66-40 at Silvassa OTC/drug plant (`4,841` bytes, `[1]/1`).
- **Affected Companies Discovered:** `security_identity=(None, None, None)` (headline hyphenated `'Dabur India Limited - USFDA...'` missed exact directory lookup); classification succeeded cleanly (`USFDA Warning Letter and Import Alert Issued to Dabur India`, status `reported_development`); deep blocked before hypothesis/competitor link.
- **Alert Eligibility:** `screen=investigate`, `fast=investigate`, `deep=deferred`.
- **Processing Time & Models Used:** `14.89s` | `['gemini-3.5-flash-lite']` -> `deferred_no_qualified_available_model`.
- **Verdict:** **BLOCKED**

---

### Case 14 — Commodity-price increase (`ATF Price Hike +5.46% to ₹121.28/L`)
- **Source & Publication Timestamp:** Upstox (`https://upstox.com/news/market-news/stocks/indi-go-spice-jet-shares-drop-amid-atf-price-hike-why-aviation-sector-outlook-looks-cautious/article-199576/`), pub `01-Sep-2026 11:37:00` (`2026-09-01T06:07:00+00:00`).
- **Information Supplied:** State OMC ATF hike `+₹6.28/L (+5.46%)` (`4,534` bytes, `[1]/1`).
- **Affected Companies Discovered:** `security_identity=(None, None, None)`; classification ran (`IndiGo, SpiceJet shares drop amid ATF price hike`); deep deferred.
- **Alert Eligibility:** `screen=investigate`, `fast=investigate`, `deep=deferred`.
- **Processing Time & Models Used:** `16.57s` | `['gemini-3.5-flash-lite']` -> `deferred_no_qualified_available_model`.
- **Verdict:** **BLOCKED**

---

### Case 15 — Commodity-price decrease (`Copper Price Tumble -> Indian Cable Makers Cut Prices`)
- **Source & Publication Timestamp:** The Daily Brief by Zerodha (`https://thedailybrief.zerodha.com/p/copper-ai-us-tariffs-prices-falling-mgnrega-rural-employment`), pub `25-Nov-2026 18:00:00` (`2026-11-25T12:30:00+00:00`).
- **Information Supplied:** Global LME copper falling from `$14,875` to `<$12,000/tonne`; Finolex 5–6% / 3% cable price cuts (`18,148` bytes, `[1, 2, 3]/3` pages).
- **Affected Companies Discovered:** **`DISCOVERED_9231e88cd26a`** (`Finolex`) ONLY — failed to map `Finolex Cables` to listed `FINCABLES`, and failed to emit hypotheses for `POLYCAB` (even though `POLYCAB` claims scored `#4` and `#5` in `RETRIEVED_CLAIMS`!), `RR Kabel`, or copper producers (`HINDCOPPER`).
- **Financial Reasoning:** Reasoned Finolex cut prices `5-6%` (copper-armoured) and `3%` (house wires) to maintain a cost-plus model — **but mislabeled direction `'potentially_negative'`** solely from price cuts!
- **Financial Calculations & Evidence:** Extracted exact `5-6%` and `3%` price-cut quotes; no margin/revenue calculations (`quant=False`).
- **Materiality Assessment:** `undetermined`.
- **Historical Comparisons Retrieved:** `1` unrelated candidate: `rbi-april-2025` (`0.0204`), UI `[]`.
- **Counterarguments & Unknowns:** Competition vs cost-plus pass-through; FIFO/LIFO inventory replacement lag; unknown copper revenue share.
- **Critique Results (`completed`, `quant=False`):** **High value catch** — explicitly refuted the LLM's directional label: `"The 'potentially_negative' direction... is unsupported; the text describes a cost-plus model where price cuts follow cost reductions, implying margin neutrality"`.
- **Alert Eligibility:** `screen=investigate`, `fast=investigate`, `post_decision = investigate` (`Resolve listed security identities...`).
- **Processing Time & Models Used:** `74.10s` | `['gemini-3.5-flash-lite', 'gemma-4-26b-a4b-it', 'gemma-4-31b-it']`.
- **Unsupported Claims:** Directional error flagged by critique.
- **Expected vs Actual (AI-Auditor Reference):** Expected multi-company mixed effects (`FINCABLES`, `POLYCAB`, `HINDCOPPER`) vs Actual single unlinked `DISCOVERED_*` Finolex hypothesis with `'potentially_negative'` label later corrected by self-critique, and nonsensical `rbi-april-2025` comparable.
- **Verdict:** **PARTIAL PASS**

---

### Case 16 — Debt or liquidity development (`BGR Energy Systems Limited` / `BGRENERGY` NCLAT IBC)
- **Source & Publication Timestamp:** NSE filing (`https://nsearchives.nseindia.com/corporate/BGRENERGY_11122026185316_IBCintimation11Dec2026.pdf`), pub `11-Dec-2026 18:53:56` (`2026-12-11T13:23:56+00:00`).
- **Information Supplied:** Intimation of NCLAT insolvency proceeding adjournment to Jan 27, 2027 (`228,434` bytes, `[1]/1`).
- **Affected Companies Discovered:** `BGRENERGY` (*BGR Energy Systems Limited*, `NSE`, `HYP[0]`: `undetermined`).
- **Financial Reasoning:** Reasoned adjournment delays finality of IBC insolvency resolution; avoided speculating on unattached NCLAT order text.
- **Financial Calculations & Evidence:** None (`quant=False`; `BGRENERGY` absent from `research_facts`).
- **Materiality Assessment:** `undetermined`.
- **Historical Comparisons Retrieved:** `1` unrelated candidate: `transmission-earlier-context-2024` (`India Hydroelectric and Pumped Storage Capacity Development Update`, `0.0294`); UI `[]`.
- **Counterarguments & Unknowns:** Correctly distinguished procedural adjournment from dismissal/admission; noted missing NCLAT order text, debt/claim amounts, and creditor-vs-debtor nature.
- **Critique Results (`completed`, `quant=False`):** Flagged assumption that proceeding is `"material"` and prolonged timeline hurts `"financial stability"` as unquantified without debt/claim numbers.
- **Alert Eligibility:** `screen=investigate`, `fast=investigate`, `post_decision = investigate`.
- **Processing Time & Models Used:** `54.62s` | `['gemini-3.1-flash-lite', 'gemma-4-26b-a4b-it']`.
- **Unsupported Claims:** Flagged by `financial_review`.
- **Expected vs Actual (AI-Auditor Reference):** Expected `BGRENERGY`, `potentially_negative` (solvency distress risk), `investigate` vs Actual `BGRENERGY`, `undetermined`, `investigate` — sound refusal to fabricate order terms, but missed baseline insolvency negativity, lacked debt balance context, and matched hydroelectric storage news as historical comparable.
- **Verdict:** **PARTIAL PASS**

---

### Case 17 — Unchanged financial resubmission (`Delta Autocorp Limited` / `DELTIC`)
- **Source & Publication Timestamp:** NSE filing (`https://nsearchives.nseindia.com/corporate/DELTIC_11122026180937_Delta_final.pdf`), pub `11-Dec-2026 18:14:08` (`2026-12-11T12:44:08+00:00`).
- **Information Supplied:** Machine-readable resubmission of Q2 financial results (`6,481,460` bytes PDF, `[1, 2, 15, 9, 10]/18` pages packed).
- **Affected Companies Discovered:** `(DELTIC, Delta Autocorp Limited, NSE)`.
- **Financial Reasoning & Calculations:** Deterministic `fast` gate parsed explicit unchanged text cleanly without needing LLM (`order/result=no new financial results`).
- **Alert Eligibility:** `screen=investigate`; **`fast_decision = suppress`** (`event_type='unchanged_resubmission'`, `reason='Explicitly unchanged resubmission; no new financial results.'`). *(Note: `run_20_cases.py` forced deep step afterward which failed on quota, whereas real production skips deep when `fast` suppresses. Note however that pre-pause live Level 1 HAD delivered `DELTIC` before Level 1 was turned off.)*
- **Processing Time & Models Used:** `16.97s` (deep blocked) | `fast` suppression deterministic (`0` LLM tokens needed).
- **Expected vs Actual:** Exact match (`suppress`).
- **Verdict:** **PASS** *(Level 2 deterministic suppression; Level 1 pre-pause had sent it)*

---

### Case 18 — Duplicate or repeated announcement (`Patel Engineering Limited` / `PATELENG`)
- **Source & Publication Timestamp:** NSE filing (`https://nsearchives.nseindia.com/corporate/PATELENG_11122026175609_NSE_Intimation_Final_Revised_signed.pdf`), pub `11-Dec-2026 17:57:13` (`2026-12-11T12:27:13+00:00`).
- **Information Supplied:** Word-clarification filing replacing `"declared"` L1 with `"emerged"` as L1 on Dorjilung 1,125 MW hydro project (`2,690,840` bytes PDF, `[1, 2, 5, 3, 4]/5` pages).
- **Affected Companies Discovered:** `(PATELENG, NSE)`.
- **Alert Eligibility & Deterministic Gap:** `screen=investigate`, `fast_decision = investigate` (`event_type='unclassified'` — failed to recognize `'Final_Revised'` / clarification repeat of earlier L1 intimation); deep blocked.
- **Processing Time & Models Used:** `1.19s` | `[]` | `deferred_no_qualified_available_model`.
- **Verdict:** **BLOCKED**

---

### Case 19 — Unfamiliar company outside original universe (`Rubicon Research Limited` / `RUBICON`)
- **Source & Publication Timestamp:** NSE filing (`https://nsearchives.nseindia.com/corporate/9823522970_11122026205640_RRLSEintimationSatarasiteUSFDAinspectionupdate11Dec2026.pdf`), pub `11-Dec-2026 20:57:42` (`2026-12-11T15:27:42+00:00`).
- **Information Supplied:** USFDA EIR receipt for Satara manufacturing facility (`376,008` bytes, `[1]/1`).
- **Affected Companies Discovered:** Resolved `(RUBICON, Rubicon Research Limited, NSE)` cleanly from official directory; Part 4 test confirmed `profile_financials_count=0`, `profile_claims_count=0`, `PublicResearch.refresh('RUBICON')='unresolved'`. Deep blocked.
- **Alert Eligibility:** `screen=investigate`, `fast=investigate`, `deep=deferred`.
- **Processing Time & Models Used:** `0.89s` | `[]` | `deferred_no_qualified_available_model`.
- **Verdict:** **BLOCKED**

---

### Case 20 — Ambiguous development / appropriate abstention (`Dr. Reddy's Laboratories` / `DRREDDY`)
- **Source & Publication Timestamp:** NSE filing (`https://nsearchives.nseindia.com/corporate/DRREDDY_11122026221431_SE_intimation_Reg30_Market_Rumour_Verification_signed.pdf`), pub `11-Dec-2026 22:14:43` (`2026-12-11T16:44:43+00:00`).
- **Information Supplied:** Regulation 30(11) Market Rumour Verification response (`272,457` bytes, `[1]/1`).
- **Affected Companies Discovered:** Resolved `(DRREDDY, NSE)`.
- **Alert Eligibility:** `screen=investigate`, `fast=investigate`, `deep=deferred`.
- **Processing Time & Models Used:** `0.94s` | `[]` | `deferred_no_qualified_available_model`.
- **Verdict:** **BLOCKED**

---

## 4. Evidence, Provenance & Reproduction Commands

All original historical experiment files and production databases remained untouched during the audit:

### Verified Unchanged Artifact SHA-256 Hashes (`scratch/audit/baseline_hashes.json`)
- `research/results/current/scorecard.json`: `4eadce043f3140e5e25d50b11afb7004770dfb18a1ae932462502ab4d50b3d5` (verified match)
- `research/results/current/experiments.json`: `4e0b281577e6a0ac77eaf79c7f2de75c14f4ff8bf0b2c64bdebff1bb893e52c4` (verified match)
- `research/results/historical-expansion/scorecard.json`: `d0b5e9ae892f7cfead080ae8c296cade4b2f4d6a6086d4651a4074f5b9e33758` (verified match)
- `research/results/historical-expansion/experiments.json`: `a1bde845e524cc749af654b7e889ea12488d3c53333e016f2fae0c26e23747ae` (verified match)

### Live System & Isolated Audit Commands
All scripts are preserved in `C:\Users\AADITYA\.gemini\antigravity\brain\2369cec3-0cef-4f14-ac60-af46ffcec8a2\scratch\audit\`:

```powershell
# Part 2: 20-case benchmark execution (uses isolated scratch/audit/ copies, TELEGRAM_* unset)
& "c:\Users\AADITYA\Documents\signaldesk\.venv\Scripts\python.exe" "C:\Users\AADITYA\.gemini\antigravity\brain\2369cec3-0cef-4f14-ac60-af46ffcec8a2\scratch\audit\run_20_cases.py"
& "c:\Users\AADITYA\Documents\signaldesk\.venv\Scripts\python.exe" "C:\Users\AADITYA\.gemini\antigravity\brain\2369cec3-0cef-4f14-ac60-af46ffcec8a2\scratch\audit\dump_20_cases.py"

# Part 3: Historical 35/40-event reproduction, memory deletion invariance & isolated outcome replay
& "c:\Users\AADITYA\Documents\signaldesk\.venv-research\Scripts\python.exe" "C:\Users\AADITYA\.gemini\antigravity\brain\2369cec3-0cef-4f14-ac60-af46ffcec8a2\scratch\audit\audit_learner.py"

# Part 4 & 5: Market-wide funnel, issuer resolution, unfamiliar-issuer acquisition & throughput metrics
& "c:\Users\AADITYA\Documents\signaldesk\.venv\Scripts\python.exe" "C:\Users\AADITYA\.gemini\antigravity\brain\2369cec3-0cef-4f14-ac60-af46ffcec8a2\scratch\audit\audit_discovery_and_throughput.py"

# Part 5 & 6: Controlled 9-mode failure injection & 10-case Telegram preview/dedup/crash-safety test
& "c:\Users\AADITYA\Documents\signaldesk\.venv\Scripts\python.exe" "C:\Users\AADITYA\.gemini\antigravity\brain\2369cec3-0cef-4f14-ac60-af46ffcec8a2\scratch\audit\audit_resilience_and_telegram.py"
```

---

## 5. Historical Learner Audit Findings (Part 3)

### Exact Experiment Reproduction
Using `.venv-research\Scripts\python.exe` against the backed-up `epc.sqlite3` (`audit_learner.py` -> `learner_audit_results.json`):
1. **35-Event Experiment (`repro_35`) — `exact_id_match: true`:**
   - Snapshot cohort ID: `62440cb1f736ee4f1535ac0677debf61ca3095afbadeabcfdcfc3f2c4828d9f5` (`n=35`).
   - Out-of-sample metrics: `constant_rate` (acc `0.6429`, Brier `0.2324`, ECE `0.0528`, 0 trades); `historical_similarity` (acc `0.6429`, Brier `0.2324`, ECE `0.0947`, 0 trades); `company_rate` (acc `0.6429`, Brier `0.2773`); `logistic_order_size` (acc `0.6429`, Brier `0.2615`); `logistic_financial_health` (acc `0.6429`, Brier `0.2812`); `logistic_volume_debt_change` (acc `0.5714`, Brier `0.2890`, 1 long trade, `-2.7317%` after 50 bps); `logistic_size_plus_memory` (acc `0.6429`, Brier `0.2596`).
2. **40-Event Expansion (`repro_40`) — `exact_id_match: true`:**
   - Snapshot cohort ID: `0fe00126162c103536fea5feb49b5128c1d6e248fed18f7a03275854e4a53c8f` (`n=40`: `KEC 24`, `KPIL 16`; `Tier B 25`, `Tier C 15`; chronological split `train=24`, `test=16`, `purged=0`).
   - Out-of-sample test metrics (`test=16`):
     - `constant_rate`: acc `0.6875`, Brier `0.2149`, ECE `0.0048`, `0` trades.
     - `historical_similarity`: acc `0.6875`, Brier `0.2027`, ECE `0.0186`, `0` trades (`5` positives/`11` negatives in test).
     - `company_rate`: acc `0.6875`, Brier `0.2193`, ECE `0.0257`, `0` trades.
     - `logistic_order_size`: acc `0.6875`, Brier `0.2330`, ECE `0.0169`, `0` trades.
     - `logistic_financial_health`: acc `0.6875`, Brier `0.2300`, ECE `0.0367`, `0` trades.
     - `logistic_volume_debt_change`: acc `0.6250`, Brier `0.2621`, ECE `0.1206`, `1` long trade (`-2.7317%` after 50 bps cost).
     - `logistic_size_plus_memory`: acc `0.6875`, Brier `0.2378`, ECE `0.0269`, `0` trades.
   - Company Holdouts (`experimental_only`): KEC held (`train=8, test=8`, `constant_brier=0.1900`, `logistic_size_brier=0.1872`); KPIL held (`train=16, test=8`, `constant_brier=0.2361`, `logistic_size_brier=0.2841`).

### Inspection Across All 14 Learner Dimensions
1. **Event identity & deduplication:** Deterministic hash IDs + `canonical_key` / URL receipt dedup exist in `research.py`; cross-company holdouts check leakage. Memory candidates still retain duplicate/related policy strings with caveat flags.
2. **Point-in-time financial features:** Strict `public_at` / `known_from` <= cutoff filtering (`research_memory.py`, `news_importance.py`); **16/16 deletion-invariance checks passed** on `epc-document-KEC-b4a7bea1b067b6b22ae2` (`19` candidates), proving future-row deletion invariance.
3. **Cross-company similarity:** In the `40`-event EPC corpus (`research_memory.py`), weighted feature similarity operates over structured order/debt ratios; in live runtime (`screening.py`), similarity degrades to noisy word-overlap (`method: lexical_overlap_not_calibrated_semantic_or_economic_similarity`).
4. **Missing-feature handling:** Imputed with train-split medians / missing indicators inside logistic pipelines (`research_evaluation.py`), preventing test-to-train median leakage.
5. **Historical price outcomes:** Daily bars stored in `research_prices` (`11,842` rows across `12` symbols, `2021-12-09` to `2026-12-11`); intraday series scarce (`300` rows in `research_intraday_prices`).
6. **Corporate-action adjustments:** **Unverified** — all observed outcomes explicitly record `"source_adjustments_verified": false` and `"corporate_action_adjustments": "unverified"`.
7. **Benchmark & sector adjustments:** Excess returns subtract `Nifty 50`; `"sector_benchmark": "pending"` on all observed outcomes (no sector-adjusted return computed).
8. **Training-label eligibility:** **`independently_verified_labels = 0`**. All `40` labels come from provisional heuristic extraction (`25` Tier B, `15` Tier C) on two stocks (`KEC`, `KPIL`).
9. **Chronological evaluation:** Strict chronological train/test ordering with purge-gap support (`train=24, test=16, purged=0`) implemented cleanly (`research_evaluation.py`).
10. **Calibration:** `reliability_bins` & 2-bin ECE reported honestly (`exploratory_uncalibrated_ece_two_bins`). Zero post-hoc Platt/isotonic calibration exists, and small sample (`n=16` test) cannot validate probability calibration.
11. **Look-ahead leakage:** Enforced cleanly in `research_memory.py` and `research_evaluation.py` via cutoffs and purge support; verified by `16/16` deletion checks.
12. **Survivorship & selection bias:** Severe — corpus consists entirely of `2` active EPC firms (`KEC` `24`, `KPIL` `16`) and Tier B/C confirmed orders (`research_builds`), excluding delisted peers, cancellations, and non-EPC sectors.
13. **Model promotion:** Blocked by design in `research/model-registry.json` & `V1_STATUS.md` — all models carry `experimental_only` / unpromoted status; `market_reaction_probability` remains `null`.
14. **Prospective outcome tracking & Isolated Feedback-Loop Replay (`replay_outcomes.json`):**
    - In `runtime/historical/epc.sqlite3`, out of `180` prospective outcome tasks (`research_prospective_outcomes`), **`0` genuine prospective observations have completed** (`75` `pending_future_market_data`, `75` `pending_instrument_identity`, `26` `pending_intraday_series`, `1` `pending_aligned_intraday_data`; the only `3` `observed_provisional_unadjusted` rows belong to the developer's deterministic KEC `2025-05-01` historical replay).
    - **Isolated Replay Result (explicitly tagged `REPLAYED_HISTORICAL_TEST_NOT_PROSPECTIVE`, `assessment_id: 12cc0fa46ba63076...`):**
      - Created `4` tasks. `observe_prospective` computed `1_session` (`+0.3140pp` excess; `-0.0429%` after 50 bps), `5_sessions` (`+0.2210pp` excess; `-0.4357%` after 50 bps), and `20_sessions` (`+21.4041pp` excess; `+23.0500%` after 50 bps), all marked `observed_provisional_unadjusted`, while `30_minutes` remained `pending_aligned_intraday_data` (`Stock/benchmark intraday evidence missing or conflicting`).
      - `comparable_memory()` successfully retrieved the replayed event (`1` hit).
      - **Feedback-Loop Disconnection Proven:** **`eligible_rows_before_replay = 40` -> `eligible_rows_after_replay = 40` (`new_eligible_rows_ingested_into_learner = 0`)**. Because `research_prospective_outcomes` rows are provisional/unverified (`independently_verified_label: false`) and no automated cohort builder ingests prospective events/labels back into `research_builds` or triggers `refresh_live_learning.py`, observed outcomes do **not** update learner weights or model calibration.

**Verdict on Predictive Learning:** **No predictive advantage has been established.** Logistic models perform worse than a constant base-rate coin on out-of-sample Brier score (`0.2300–0.2621` vs `0.2149`) and produce negative after-cost return (`-2.73%`) on the sole triggered test trade. Passing unit tests and deterministic chronological code demonstrate sound evaluation scaffolding, not predictive learning.

---

## 6. Market-Wide Discovery, Operational Resilience & Throughput Findings (Parts 4 & 5)

### Part 4 — Market-Wide Discovery Funnel (`discovery_and_throughput.json`)
A security directory with thousands of tickers does not establish market-wide intelligence. The empirical coverage funnel shows a cliff after raw ticker lookup:

| Funnel Stage | Count / Scope | Source |
| :--- | :--- | :--- |
| Security directory (`securities`) | **`5,514` distinct ISINs** (`4,726` BSE, `3,232` NSE, `584` SME; all with broker tokens) | `runtime/market.sqlite3` |
| Live broker market quotes | **`1,440` equities** (`1,448` total quotes incl. indices) | `runtime/market.sqlite3` |
| Live news items / mapped ISINs | **`367` news items** -> **`286` matched across `156` ISINs** (`100%` NSE/RBI; `0` BSE; `46/46` PIB quarantined) | `runtime/live-paper.sqlite3` |
| Companies with generated lexical claims | **`42` (live DB snapshot) / `43` (`epc.sqlite3`)** (`152` unverified claims total) | `epc.sqlite3` |
| Companies with prospective hypotheses | **`26`** | `epc.sqlite3` |
| Companies with extracted financial facts | **`5`** (`BAJEL, KEC, KPIL, SKIPPER, TRANSRAILL` — `326` facts) | `epc.sqlite3` |
| Configured `COMPANY_SOURCES` scrapers | **`3`** (`IRCON, KEC, icici_bank`) | `server/public_research.py:21` |
| Historical ML learner complete cohort | **`2`** (`KEC, KPIL` — `40` events) | `research/results/historical-expansion/` |
| Independently verified labels | **`0`** | `epc.sqlite3` |

- **Issuer Resolution Probe (`12`+ issuers):** `product.search()` succeeded on `9/9` quoted company searches, including newly listed (`SWIGGY`) and SME (`SBTAPES`). However, **`resolve_identity()` returned `null`** (`unresolved_listed_identity`) for:
  1. Partial legal names (`"Dixon Technologies"` vs `"Dixon Technologies (India) Limited"`).
  2. BSE-only listed equities (`"ANDHRA PETROCHEMICALS LTD."` / `ANDHRAPET`, because `product.py:154` hardcodes `AND exchange='NSE'`).
  3. Standalone tickers (`"TMPV"` when not passed in `event['ticker']`).
  4. Former brand names (`"Zomato"` vs renamed `"Eternal Limited"` -> `ETERNAL`), while unlisted `"Melhor Mansions LLP"` was properly left unresolved (`null`).
- **Unfamiliar Company Acquisition (`JNPR, RUBICON, SUNPHARMA`):** All `3` have `profile_financials_count = 0`. Calling `PublicResearch.refresh()` on every one returned **`status: "unresolved"`** with `"No configured official company index/identifier; general company/product discovery search remains unavailable."`, and `news_importance._financial_context()` returned `{}`.

### Part 5A — Controlled Failure Injection Results (`resilience_and_telegram.json`)
| Failure Mode | Observed Pipeline Behavior | Result |
| :--- | :--- | :--- |
| **1. HTTP 429 Quota Exhaustion** | Model-scoped `429` recorded `daily_quota` (`not_before_epoch=1797062400.0`) on `gemini-3.1-flash-lite` in SQLite and immediately failed over to `gemini-3-flash-preview` (while skipping `gemma-4` via `task_not_qualified`!). Project-wide `429` (`project_restriction`) halted all models cleanly without cascading retries. | **PASS** (model-scoped); safe abort on project cap |
| **2. HTTP 503 Provider Failure** | Primary retried twice (`attempts_count: 3`), then failed over to `gemini-3-flash-preview` and passed deterministic validation. | **PASS** |
| **3. Model Timeout & No-Downgrade** | Timed-out primary failed over to qualified `gemini-3-flash-preview`. When only unqualified lightweight models remained for a `focused` complex task, `ModelRouter` refused silent downgrade and returned `deferred_no_qualified_available_model` (`skipped_count: 10`, `focused_rejected: true`). | **PASS** |
| **4. Missing Financial Info** | `_financial_context` returned `{}`; importance gate stayed conservative (`decision: "investigate"`, `"Economic significance has not been established"`). | **PASS** (safe abstention, zero hallucinated ratios) |
| **5. Failed Document Download (404)** | Worker kept job `state: "pending"`, incremented `attempts` `1 -> 2`, preserved HTTP 404 reason (`"Official acquisition/extraction: HTTPError HTTP Error 404: Not Found"`). | **PASS** |
| **6 & 8. Restart & Worker Interruption** | Running jobs had lease reset (`state: "pending", lease: 0.0`); in-flight `sending` alert moved safely to **`delivery_unknown`** (preventing duplicate Telegram delivery); completed `sent` alerts remained `sent`; expired leases reclaimed cleanly (`"Interrupted work awaiting reclaim"`). | **PASS** |
| **7. Duplicate News Acquisition** | Identical URL second insert ignored (`1` row kept); cross-URL identical PDF SHA-256 matched `url-1`. | **PASS** |
| **9. Stale Financial Evidence** | Out-of-window (`>730d`) facts rejected (`usable_as_current: false`), triggering `evidence_refresh_requests: 1` (`financial_evidence_stale_or_period_unknown`); KEC test rejected `2026` stale cutoff and resolved `2025` `₹19,914.0 Cr`. | **PASS** |

### Part 5B — Operational Throughput & Bottleneck Measurements (`discovery_and_throughput.json`)
- **Ingestion latency (`n=321`):** median `937.49s` (`15.6m`), mean `1,849.65s`, p95 `6,090.09s` (`1.69h`), max `31,555.41s`.
- **Fast screening stage:** active median `2.07s` (`n=4`); end-to-end (including queue wait) median `23.98s` (`n=21`, p95 `140.43s`, max `1,035.48s`).
- **Deep investigation stage:** active median `66.62s` (`n=7`, p95 `121.72s`); **end-to-end median `1,903.22s` (`31.7 min`, `n=35`), p95 `10,967.73s` (`3.05 hours`), max `12,574.72s` (`3.49 hours`)**.
- **Queue backlog & throughput:** **`35` pending deep jobs** (oldest age **`18,526.34s` = `5.15 hours`**); `23` deep jobs completed in the last hour; resolution queue has `8` completed, `4` failed, `11` pending, `2` running; `router_tasks` has `210` completed, `2` failed, `96` pending, `2` running (`2` unresolved reservations).
- **Per-model reliability in production `router.sqlite3`:** Flagship `gemini-3.6-flash` (`43` attempts, `32` ok, `19/19` local daily cap reached) and `gemini-3-flash-preview` (`19` attempts, `7` ok, `7` 503s, `3` timeouts, `19/19` daily cap reached) exhaust daily safety caps rapidly; fallback models suffer heavy error rates (`gemini-3.5-flash-lite`: `139` attempts -> `74` ok, `43` 503s, `20` `invalid_response`; `gemini-3.1-flash-lite`: `151` attempts -> `84` ok, `27` 503s, `34` `invalid_response`; `gemma-4-26b-a4b-it`: `59` attempts -> `40` ok, `16` 503s).
- **Largest Operational Bottleneck:** **Free-tier Gemini/Gemma model availability + strict `ModelRouter` safety caps combined with serial multi-call LLM inference queues** (4+ LLM calls per deep event: extraction/classification -> reasoning -> critique), creating a `31.7-minute` median / `5.15-hour` backlog delay and causing `12/20` deep deferrals under burst load.

---

## 7. Telegram Acceptance & Product Usability Findings (Parts 6 & 7)

### Part 6 — Telegram Mixed-Batch Replay & Live Delivery Audit
Zero external Telegram messages were sent during this audit. Inspection of production `runtime/live-paper.sqlite3` confirmed `live_delivery_log` remains unchanged at **`9` historical rows**: `1` connectivity test (`lvl=0`) and **`8` pre-pause `LEVEL 1 · OFFICIAL NEWS` deliveries**, which included minor RBI penalties on unlisted NBFCs (`Globe Fincap`, `SRG Housing`), a cooperative bank Section 35A notice, an unchanged financial resubmission (`Delta Autocorp / DELTIC`), and a repeated financial clarification (`Sai Parenterals / SAIPARENT`) — confirming why `level1` was paused (`level1=false`) in live controls.

Isolated 10-case mixed-batch replay (`audit_resilience_and_telegram.py` -> `resilience_and_telegram.json`, HTML lengths `644–1,054` UTF-16 chars):

| Replay Case | `decision` | `event_type` | Assessment & Quality Finding |
| :--- | :--- | :--- | :--- |
| **1. Material order (`KEC ₹3,800 Cr` / `₹19,914 Cr` rev = `19.1%`)** | **`digest`** (suppressed from deliver!) | `order_win` | Explains what happened, exact order/revenue/ratio `19.1%`, risk, source link. **Defect:** `highly_selective` threshold defaults to `20%`, suppressing a material `19.1%` order! Hardcodes historical placeholder (`news_importance.py:274`). |
| **2. Immaterial order (`KEC ₹200 Cr` = `1.0%`)** | `digest` | `order_win` | Properly suppressed from push alerts (`1.0% < 20%`). Contains historical placeholder. |
| **3. Unchanged resubmission (`DELTIC`)** | `suppress` | `unchanged_resubmission` | Properly suppressed (`"Explicitly unchanged resubmission; no new financial results"`). |
| **4. Repeated clarification (`SAIPARENT`)** | `digest` | `results_clarification` | Properly caught duplicate original pages and held from push delivery. |
| **5. Routine director appointment (`SAMMAANCAP`)** | `suppress` | `administrative` | Properly suppressed (`"Routine governance/personnel update"`). |
| **6. RBI Policy Rate Cut (`prid=60600`)** | `deliver` | `monetary_policy_change` | Clear macro summary, explains borrowing/funding channel, notes risks & source link. Hardcodes historical placeholder. |
| **7. RBI ₹4.5L Penalty (`Globe Fincap`)** | `investigate` | `monetary_penalty` | Held from delivery (`"Penalty amount alone does not establish material business impact"`), flags unlisted/denominator unknowns. |
| **8. RBI Cease & Desist (`ECL Finance`)** | **`investigate`** (broken classification) | **`unclassified`** | **Defect:** Failed to classify operational restriction; preview displays `"Economic significance has not been established."` |
| **9. NSE Acquisition post-LLM (`SUNPHARMA` Organon)** | **`investigate`** (dead-end gate) | **`unclassified`** | Explains acquisition, strategy, integration risk — **yet `news_importance.py:228-238` blocks Level 2 delivery** (`"Completed reasoning does not establish notification importance, current exposure or incremental economics"`). |
| **10. PIB Indirect Policy post-LLM (`CIE Scheme` -> `LT`)** | `deliver` | `indirect_economic_catalyst` | Correctly formats catalyst, conditional beneficiary, mechanism, risk (`"Scheme outlay is not company revenue"`), source link. Hardcodes historical placeholder. |

- **Delivery Persistence & Deduplication Proof:** Isolated SQLite replay confirmed cross-source same-SHA dedup (`dedupe_same_sha_returned_same_key: true`), mocked Telegram send (`mocked_sent_count: 1`, `sent`, `attempts: 1`), Level 2 quarantine (`held_importance_review`), and interrupted send transition (`delivery_unknown`).

### Part 7 — Product Usability Inspection (6 Primary Sections + Advanced Tools)
- **Primary Sections (`src/main.jsx`, `LiveWorkspace.jsx`, `MarketWorkspace.jsx`, `Research.jsx`, `BusinessKnowledge.jsx`):**
  1. **Live Paper / Today (`LiveWorkspace` + `MarketWorkspace` Overview):** Displays real SmartAPI indices (`SENSEX 84605.19`, `NIFTY 25921.8`), live `1,448` stock breadth, sector heat, earnings calendar, and live operational alerts/controls.
  2. **Important / Screening News (`MarketWorkspace` NewsFeed + NewsDetail):** Real operational feed (`367` items). **Critical UI Bug (`src/MarketWorkspace.jsx:88`):** `NewsDetail` reads `analysis?.historical_market_comparables || []` (always `[]` in live items) while ignoring `historical_memory_candidates` (e.g., `3` items present in `/api/product/news`), always displaying `"Comparable evidence is insufficient..."`. **Mojibake:** Literal `?` separators appear in `src/MarketWorkspace.jsx:48`, `src/LiveWorkspace.jsx:163,171`, `src/Research.jsx:98`, `src/ProjectGuide.jsx:43`.
  3. **Market Explorer & Company Profile (`MarketWorkspace`):** `1,440` equities with live quotes work cleanly; unfamiliar companies show `0` financial facts.
  4. **Historical Research (`Research.jsx`):** Renders static pre-baked `research/results/current/workbench.json` (`35`/`40`-event KEC+KPIL cohort), disconnected from live prospective observations.
  5. **Business Knowledge (`BusinessKnowledge.jsx`):** Renders static pre-baked `business_knowledge.json` (`3` companies / Sep 2024 transmission policy).
  6. **Project Guide / Status (`ProjectGuide.jsx`):** Accurate explanatory documentation (contains `?` mojibake at line `43`).
- **Advanced Tools (`#imported`, `#outcomes`, `#paper`, `#collector`, `#engine`, `#workflows`):**
  - `#imported` & `#outcomes` (`/api/workspace`): Display **empty tables** (`events: []`, `outcomes: []` in `signaldesk.sqlite3`).
  - `#engine`: Collapsed `<details>` panel displays **stopped Dec 8 legacy collector** state (`14,331` candles, `81` filings).
  - `#paper`, `#collector`, `#workflows`: Legacy manual/fixture controls unrelated to the live daemon in `live_paper.py`.

---

## 8. Critical Defects (Prioritized)

| Severity | Location | Defect & Observed Impact |
| :---: | :--- | :--- |
| **P0** | `server/news_importance.py:228-238` | **NSE Non-Order Delivery Dead-End:** Only `'pib'`/`'rbi'` non-order catalysts can reach `deliver` post-LLM. Major NSE earnings surges (`Case 05`), M&A (`Case 07`/`9_nse`), insolvencies (`Case 16`), and USFDA alerts (`Case 19`) are permanently trapped at `investigate`. |
| **P0** | `server/public_research.py:21-27` & `:18-19` | **Broken PIB Feed & Absent BSE Feed:** PIB RSS (`ModId=6&Lang=1&Regid=3`) returns Hindi items with no `pubDate` (`46/46` quarantined), and BSE is hardcoded `'unavailable'`. Zero government policy news or BSE-only filings reach live screening. |
| **P0** | `server/live_paper.py` (`_screen_event`) | **Pre-Screen False Drops:** Deterministic pre-screen marked genuine Wind PPA (`Case 01`), solar rooftop order (`Case 02`), L&T Mega (`Case 03`), and ₹11,000 Cr Cabinet CIE policy (`Case 11`) as `deferred_relevance_uncertain`, dropping them before LLM classification. |
| **P0** | `server/business_intelligence.py` + `server/screening.py` (`resolve_identity` usage) | **Unlinked `DISCOVERED_*` Hypotheses:** Failed to resolve `G.G. Tronics -> CGPOWER` (`Case 04`) despite `owns_subsidiary` claim + top-level `CGPOWER` identity, and emitted `DISCOVERED_9231e88cd26a` for `Finolex` instead of `FINCABLES` (`Case 15`), breaking post-gate alerts. |
| **P0** | `server/product.py:154` | **BSE-Blind & Exact-Only Identity Lookup:** `resolve_identity` queries `AND exchange='NSE'` only and requires exact legal-name equality, returning `null` for `4,726` BSE rows, `"Dixon Technologies"`, and `"TMPV"`. |
| **P0** | `server/screening.py` / `tools/refresh_live_learning.py` | **Disconnected Historical Feedback Loop:** Prospective outcome observations (`research_prospective_outcomes`) never enter training cohorts (`eligible_rows` stays `40 -> 40`), and lexical live retrieval returns unrelated promo/macro noise (`score 0.02–0.08`, incl. `replay-test` test rows). |
| **P1** | `src/MarketWorkspace.jsx:88` | **UI Broken Historical Field Mapping:** Reads empty `historical_market_comparables` (`[]`) instead of `historical_memory_candidates`, hiding all retrieved historical events from `NewsDetail`. |
| **P1** | `server/news_importance.py:274` | **Hardcoded Historical Placeholder in Telegram:** Every rendered Telegram message prints `"Comparable-event evidence remains insufficient for a validated market prediction."` regardless of retrieved evidence. |
| **P1** | `server/news_importance.py` (`assess`) | **Missing Deterministic Event Rules & Threshold Tuning:** Fails to detect `"cease and desist"` operational restrictions (`Case 09`, `'unclassified'`), minor Reg 30 penalties (`Case 10`), or L1 repeat clarifications (`Case 18`); `20%` `highly_selective` threshold downgraded `19.1%` order (`Case 01_tg`) to `digest`. |
| **P1** | `server/gemini.py` / `server/model_router.py` | **Router Telemetry & Quota Bottleneck:** `router.sqlite3` logs `app_schema_valid: 0` across all rows because `record()` runs before `business_intelligence` sets `application_schema_valid = True`; serial 4-call LLM chain with `19/19` daily cap causes `5.15h` backlog & `12/20` burst deferrals. |
| **P2** | `src/MarketWorkspace.jsx:48`, `LiveWorkspace.jsx:163,171`, `Research.jsx:98`, `ProjectGuide.jsx:43` | **Frontend Mojibake & Dead Legacy Tabs:** Corrupted `?` punctuation in UI text; empty `#imported`/`#outcomes` tables (`events=0`); dormant Dec 8 `#engine` panel. |

---

## 9. Missing Capabilities (vs Original Objective)

1. **Automated Financial Statement Acquisition Beyond 5 EPC Firms:** No XBRL balance-sheet/P&L parser or Screener/BSE/NSE financials ingestion exists for the `5,509` non-EPC listed companies (`PublicResearch.refresh()` fails `'unresolved'`; `active_research.py` requires manual agent web bridge).
2. **Corporate-Action & Benchmark-Sector Price Adjustments:** Split/bonus/dividend verification (`source_adjustments_verified=false`) and NSE sector-index attribution (`sector_benchmark=pending`) are unimplemented.
3. **Intraday Market Data Coverage:** Missing aligned 1-minute / 30-minute intraday feeds (`30_minutes` horizon stuck at `pending_aligned_intraday_data`).
4. **Company-Product & Supply-Chain Knowledge Base:** No market-wide structured product/segment/input-output mapping across Indian listed firms (`Cases 12, 13, 14, 15` could not reliably map indirect winners/losers).
5. **BSE Corporate Announcement Ingestion & English PIB Feed:** Complete absence of BSE announcement acquisition and broken PIB RSS feed.
6. **Non-Order Quantitative Financial Evaluators:** No revenue/EPS/debt/penalty-vs-equity/EBITDA denominator scaling for quarterly results, M&A deal values, insolvency claims, or regulatory penalties.
7. **Validated Predictive Model & Live Prospective Calibration Loop:** Zero predictive signal established above constant base rate; no calibrated horizon-specific probability model promoted or closed-loop updated from verified post-event outcomes.

---

## 10. Prioritized Minimum Work Required to Finish V1

### Stage 1 — Minimum Fixes Required for Solid Daily Informational Research (`V1-Info`)
1. **Fix Pre-Screen & Non-Order Delivery Rules (`server/live_paper.py`, `server/news_importance.py`):**
   - Route Reg 30 PPA/LOA, financial results, acquisitions, insolvency/IBC, USFDA/regulatory restrictions, and Cabinet/DGTR policy releases cleanly past `_screen_event` (`investigate`), while adding deterministic `cease and desist` / `import alert` restriction rules and minor-penalty (`<₹10L` or `<0.1%` scale) suppression.
   - Allow NSE non-order analyses that pass self-critique (`financial_review_status='completed'`) with confirmed company identity and material mechanism to qualify for `deliver` under `news_importance.py:228-238`, and lower or make configurable the `20%` `highly_selective` order threshold (e.g., `10%–15%`).
2. **Fix PIB RSS & Security Resolution (`server/public_research.py`, `server/product.py`):**
   - Switch PIB RSS to the English endpoint (`Lang=1` check vs `Lang=2` / PIB JSON/HTML release index with parsed IST dates) and add BSE corporate announcements feed.
   - Update `product.py:154` (`resolve_identity`) to search `NSE` + `BSE` (`status='current'`), normalize suffixes/punctuation (`"Dixon Technologies"`), index alias/symbol mappings (`"TMPV"`, `"Finolex"` -> `FINCABLES`), and map subsidiaries when parent `owns_subsidiary` / top-level `security_identity` is present (`Cases 04, 15`).
3. **Automate Baseline Financial Denominators for NSE/BSE Listed Firms:**
   - Parse NSE/BSE XBRL financial results (trailing 12M revenue, PAT, debt, equity) on demand whenever a company passes `_screen_event` and lacks in-window `research_facts`, unlocking real materiality ratios across the entire listed market.
4. **Fix Historical Memory Noise & UI/Telegram Display:**
   - Exclude synthetic `replay-test-*` rows from live retrieval; require domain/event-type/entity match instead of `0.02`-score bag-of-words noise; fix `src/MarketWorkspace.jsx:88` to render `historical_memory_candidates` and replace hardcoded `news_importance.py:274` text; fix `?` mojibake and hide empty legacy `#imported`/`#outcomes`/`#engine` panels when inactive.
5. **Relieve Deep Queue Bottleneck & Router Telemetry (`server/gemini.py`, `server/business_intelligence.py`):**
   - Collapse classification + claim extraction or pre-filter more noise deterministically to halve LLM calls per item; update `router.sqlite3` `application_schema_valid` post-validation so router telemetry reflects true schema pass rates; review `19/19` local safety limits on free-tier keys.

### Stage 2 — Additional Prerequisites Before Predictive Alerts (`V1-Predictive`, Currently FAIL)
1. Collect at least `200+` multi-sector, multi-regime events (positive orders, cancellations, earnings beats/misses, penalties, macro policies) with **verified corporate-action-adjusted price returns**, sector-index benchmarks, and independent/audited labels (`independently_verified_labels > 0`).
2. Close the feedback loop so verified `research_prospective_outcomes` (excl. synthetic replays) can enter chronological evaluation cohorts cleanly, and enforce a strict out-of-sample promotion gate beating `constant_rate` on Brier score, calibration (ECE), and cost-adjusted returns before enabling `market_reaction_probability` or Level 3 alerts.
