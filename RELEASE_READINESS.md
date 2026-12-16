# SignalDesk — V1 Release Candidate Readiness

**Release Candidate Date:** 12 December 2026 (IST)  
**Product Scope:** Informational Paper Research Only *(Frozen — No UI Redesign, Predictive Alerts, or Trading)*  
**Prior Audit & Remediation:** [INDEPENDENT_ACCEPTANCE_AUDIT.md](INDEPENDENT_ACCEPTANCE_AUDIT.md) · [AUDIT_REMEDIATION.md](AUDIT_REMEDIATION.md)

> [!IMPORTANT]
> **Release Verdict — Conditional V1 Release Candidate (Informational Paper Operation Only):** Core release-critical blockers for current 2026 NSE official financials, on-demand company knowledge caching, cross-exchange/non-hardcoded issuer & indirect product resolution, queue prioritization, and offline call-budget guards are implemented and verified. Full V1 sign-off remains subject to independent re-audit confirmation across quota-deferred cases (`07, 09, 13, 18, 19, H3`) in fresh free-tier quota windows. Predictive probabilities (`market_reaction_probability: null`), `level3`, and `real_trading` remain strictly disabled.

---

## 1. Working Capabilities

1. **Current 2026 Official Financial Evidence & Segments (`server/public_research.py`, `server/news_importance.py`)**
   - `acquire_nse_financials()` prioritizes NSE's current SEBI Integrated Filing iXBRL endpoint (`https://www.nseindia.in/api/integrated-filing-results?index=equities&symbol={ticker}`) before falling back to legacy quarterly XBRL, parsing audited consolidated FY (`31-MAR`) and quarterly Ind-AS filings into `research_facts` (`official_nse_ixbrl_deterministic`, `evidence_tier='B'`).
   - Deterministically extracts Ind-AS business segment disclosures into `research_generated_claims` (filtering blank, numeric, and `"Not applicable"` wrapper rows).
   - Preserves strict point-in-time freshness guards (`<= 450` days from `public_at` and `<= 630` days from `period_end` relative to `cutoff`) in `news_importance.context()`.

2. **Automatic On-Demand Company Knowledge Accumulation & Reuse (`server/public_research.py`, `server/screening.py`)**
   - `acquire_company_knowledge()` acquires consolidated 2026 iXBRL financials/segments, reuses valid cached `<= 365d` claims when present, or fetches at most `1` recent NSE Investor/Earnings Presentation PDF to build reusable business claims on demand without pre-populating all `5,514` issuers.
   - Direct issuer disclosures now include a citation-checked deterministic mention fallback (`classification_citation_checked_not_llm_verified`) plus an explicit call-budget guard (`rem >= 5` / `rem >= 3` in `server/screening.py`, `max_calls=8` in `LivePaper.deep()`) so knowledge extraction never starves downstream economic reasoning.

3. **Market-Wide Discovery & Specificity Guard (`server/product.py`, `server/business_intelligence.py`)**
   - Cross-exchange security directory covers `5,514` NSE/BSE securities plus `964` ingested NSE name/symbol aliases (e.g., `Zomato -> ETERNAL`, `ANDHRAPET` BSE, `UTIQUE` BSE, `DIXON`, `CGPOWER`, `RUBICON`, `HAL`, `AUROPHARMA`).
   - `discover_by_product_terms()` screens `5,514` directory descriptions with generic token suppression (`_GENERIC_PRODUCT_TERMS`), while `retrieve_claims()` enforces `len(overlap) >= 2 and score >= 0.08` on indirect claims and prompts guard against broad generic category misattribution (`Case 12` eliminated `VISL` and cleanly identified `JSL` via its stainless steel iXBRL segment).

4. **Prioritized Fast & Deep Processing + Selective Telegram (`server/live_paper.py`, `server/gemini.py`, `server/news_importance.py`)**
   - Deterministic fast triage (`relevance -> resolve_identity -> factual_news -> context -> assess`) runs in `~0.735s` independent of LLM queues; `LivePaper.claim()` prioritizes fresh material `investigate` events ahead of `investigate_uncertain`; `LivePaper.maintain()` defers historical maintenance whenever `fast` or `deep` live jobs are pending.
   - `server/gemini.py` skips prompt-level `invalid_response` errors for the current call instead of triggering a 30-second global model cooldown.
   - Telegram alerts render dynamic historical comparables (excluding `replay-test-*` and insider/admin noise) or explicit insufficiency notices; duplicate resubmissions (`Case 17`, `Case 18`), administrative filings (`Case 08`, `H2`), and minor monetary penalties (`Case 10`) are suppressed/digested deterministically.

5. **Experimental Learning Feedback Loop Preserved (`tools/observe_prospective.py`, `tools/refresh_live_learning.py`)**
   - Both frozen historical experiments (`n=35` and `n=40`) match baseline SHA-256 hashes bit-for-bit (`4/4`), and isolated labeled replay verified `eligible_records: 40 -> 41` (`refit: True`, `verified_labels_added: 0`, `automatic_promotion: False`).

---

## 2. Explicit V1 Limitations

- **Missing BSE Corporate Announcements Feed (Honest Access Constraint):** `api.bseindia.com` returns `HTTP 403 Forbidden` (WAF access restriction). SignalDesk does not bypass provider access controls; real-time BSE corporate news ingestion is unavailable in V1 and reported transparently as `unavailable`. (BSE-only equities still resolve in `product.py`.)
- **Zero Verified Predictive Labels & Disabled Forecasting/Trading:** Prospective outcomes currently contain `0` independently verified predictive labels. `market_reaction_probability` stays `null`, and `level3` / `real_trading` remain hard-disabled.
- **Free-Tier API Quota & Transport Ceilings:** Operating strictly under existing local `.env` free-tier Google AI Studio limits (no billing enabled) means heavy burst sessions deplete per-minute/daily budgets or hit transient `generateContent: transport_or_response_error`, deferring deep LLM jobs cleanly rather than downgrading complex prompts or fabricating outputs.
- **Recent IPOs Without Audited Full-Year `31-MAR` Filings:** Newly listed companies (e.g., `JNPR`) accurately acquire available quarterly revenue and segment disclosures and honestly abstain on annual-revenue materiality (`materiality='undetermined'`) until a full consolidated fiscal filing or 4 contiguous quarters exist.
- **Incomplete Intraday & Corporate-Action Label Verification:** Production `epc.sqlite3` tracks `292` pending prospective observation tasks (`52` missing identity, `60` missing intraday `30_minutes`, `129` missing historical broker bars, `51` awaiting future sessions); automated verified-label promotion remains disabled.

---

## 3. Classification of Remaining Issues

| Classification | Item | Current Status / Impact | Next Action |
| :--- | :--- | :--- | :--- |
| **Release Blocker** | Independent Auditor Sign-Off Across Quota-Blocked Cases | Cases `07, 09, 13, 18 (deep), 19 (deep), H3` deferred in V1-RC isolated run due to free-tier API transport/quota exhaustion (and Case 07 pre-fix call budget, now patched and offline unit-tested). | Independent auditor executes gradual retest across fresh free-tier quota windows before declaring full V1 sign-off. |
| **Post-Release Improvement** | BSE Corporate Announcements Feed | `api.bseindia.com` returns `HTTP 403 Forbidden`. Missing BSE live filings documented as explicit V1 limitation. | Integrate an officially permitted BSE dissemination feed if/when authorized access becomes available. |
| **Post-Release Improvement** | Product Discovery Token Noise (`discover_by_product_terms`) | Case 12 logged stray `prod_discovered=['GERMAN', 'MAGNUS']` alongside proper LLM selection of `JSL`. | Expand non-product adjective/origin stopwords (`300`/`400`/country terms) in `server/product.py`. |
| **Post-Release Improvement** | TTM Synthesis for Newly Listed Issuers (`JNPR`) | `JNPR` Q2 `₹344.658 Cr` and segment extracted cleanly, but `annual_revenue_cr` stays `None` lacking 4 quarters. | Auto-synthesize consolidated TTM once 4 contiguous iXBRL quarters accumulate (helper already unit-tested). |
| **Post-Release Improvement** | Prospective Broker Price & Intraday Verification | `0` genuine completed live outcomes (`129` missing daily bars, `60` intraday gaps). | Continue bounded live SmartAPI observation during active market sessions to populate Tier C experimental data. |

---

## 4. Combined Acceptance & V1-RC Verification Results

All isolated retests ran with `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` unset (`0` external messages sent) and left the user's port `3000` live service, `live_delivery_log` (`9` rows, latest `2026-12-11T13:03:28+00:00`), and `live_state` controls completely untouched.

### A. Software Tests, Build & Preserved Experiment Hashes (After Final Edit)
- **`.venv` Unit Suite:** `218` tests run — **`217` passed, `1` skipped** (`sklearn` research-env check), **`0` failed** (`26.202s`), including new offline call-budget guard test `test_screening_call_budget_guard_preserves_analyze_headroom`.
- **`.venv-research` Experiment Suite (`tests.test_research_experiments`):** **`8` run, `8` passed, `0` failed** (`66.288s`).
- **Frontend Build (`npm.cmd run build`):** Built cleanly in `15.49s` (`1596` modules).
- **Preserved Experiment SHA-256 Hashes (`4/4` Match):**
  - `research/results/current/scorecard.json`: `4eadce043f3140e5e25d325b11afb7004770dfb18a1ae932462502ab4d50b3d5`
  - `research/results/current/experiments.json`: `4e0b281577e6a0ac77eaf79c7f2de75c14f4ff8bf0b2c64bdebff1bb893e52c4`
  - `research/results/historical-expansion/scorecard.json`: `d0b5e9ae892f7cfead080ae8c296cade4b2f4d6a6086d4651a4074f5b9e33758`
  - `research/results/historical-expansion/experiments.json`: `a1bde845e524cc749af654b7e889ea12488d3c53333e016f2fae0c26e23747ae`

### B. V1-RC Check 1 & Check 2 — Live 2026 iXBRL Financials & Knowledge Reuse (`v1_rc_retest_results.json`)

| Check / Ticker | Cold Latency & Status | Warm Cache Latency & Status | FY26 Consolidated Revenue (`period_end`) | Extracted Ind-AS Segments / Claims |
| :--- | :--- | :--- | :--- | :--- |
| `CROMPTON` | `4.703s` provisional (`8` facts) | `0.077s` `cached_financial_facts_reused` | **₹8,095.52 Cr** (`2026-03-31`) | `Electric Consumer Durables`, `Lighting Products`, `Butterfly Products` |
| `POLYCAB` | `2.752s` provisional (`8` facts) | `0.056s` `cached_financial_facts_reused` | **₹28,883.792 Cr** (`2026-03-31`) | `Wires and Cables`, `FMEG`, `EPC` |
| `JNPR` | `4.593s` provisional (`10` facts) | `3.995s` re-checked | `None` *(recent IPO; Q2 FY27 extracted)* | `Sale of electricity through renewable projects` |
| `RUBICON` | `4.100s` provisional (`8` facts) | `0.033s` `cached_financial_facts_reused` | **₹1,753.956 Cr** (`2026-03-31`) | `Pharmaceutical` |
| `SUNPHARMA` | `2.652s` provisional (`8` facts) | `0.030s` `cached_financial_facts_reused` | **₹58,462.04 Cr** (`2026-03-31`) | `Pharmaceuticals` |
| `BEL` | `2.333s` provisional (`8` facts) | `0.029s` `cached_financial_facts_reused` | **₹27,610.11 Cr** (`2026-03-31`) | `[]` *(single consolidated defense segment reporting)* |
| `JSL` | `8.064s` provisional (`8` facts) | `0.038s` `cached_financial_facts_reused` | **₹42,954.66 Cr** (`2026-03-31`) | `Manufacturing of Stainless Steel and Stainless Steel Products` |
| **Check 2: `DIXON`** | `profile_docs_acquired: 1`, `claims_extracted: 2`, `reused: 1` | **`profile_docs_acquired: 0`, `claims_extracted: 0`, `reused: 3`** (`cached_financial_facts_reused`) | Audited/provisional reused on warm call | Verified automatic company knowledge accumulation & zero-LLM warm reuse |

### C. Combined Audit & V1-RC Acceptance Breakdown (20 Frozen Cases + 3 Unseen Holdouts)

- **Established Passes Preserved From [AUDIT_REMEDIATION.md](AUDIT_REMEDIATION.md) (Not Re-Run):**
  - **Full Deep Completed (`6`):** Cases `03` (`LT`), `04` (`CGPOWER`), `05` (`POLYCAB`, `potentially_positive`, `high`), `11` (Cabinet CIE `abstain`), `16` (`BGRENERGY`, `insolvency_or_debt_event`), `20` (`DRREDDY`, `negligible`).
  - **Deterministic Filter/Suppress Passes (`3`):** Case `08` (`NBCC` `filtered_administrative`), Case `17` (`DELTIC` `suppress(unchanged_resubmission)`), Holdout `H2` (`BEL` trading window `filtered_administrative`).
  - **Partial Retained (`1`):** Case `10` (`SRF` `₹1.25L` `fast=digest(minor_monetary_penalty)`, `negligible`).
  - **Not Run in Remediation Run (`2`):** Cases `06` (`OLAELEC`), `14` (`ATF` hike) — pre-screen `investigate` passed; deep omitted to save quota.
  - **Resilience (`9/9`) & Learner (`40 -> 41` replay):** Verified cleanly in `AUDIT_REMEDIATION.md`.

- **Gradual V1-RC Retest (`11` Target Cases in `v1_rc_retest_results.json`):**

| Case | Topic | Resolved Ticker & FY26 Revenue | Fast Gate (`event_type`) | Deep / Hypothesis Outcome | Honest V1-RC Classification |
| :---: | :--- | :--- | :--- | :--- | :--- |
| **01** | Juniper Green 50 MW PPA | `JNPR` (`None` — recent IPO) | `investigate` (`unclassified`) | `retain_pending_critique` (`JNPR potentially_positive`, `undetermined`) | **PARTIAL** *(correct abstention without FY revenue; critique pending)* |
| **02** | Crompton ₹53.2 Cr rooftop | `CROMPTON` (`₹8,095.52 Cr`) | **`digest` (`order_win`, `0.66%`)** | `retain_critique_flagged` (`completed`, **`materiality='low'`** `0.66%`), `post=digest` | **FULL PASS** *(upgraded from Partial; live FY26 materiality resolved)* |
| **07** | Sun Pharma acquisition | `SUNPHARMA` (`₹58,462.04 Cr`) | `investigate` | `blocked_or_deferred` (`Explicit inference call budget exhausted` prior to Step 2 fix) | **BLOCKED** *(revenue acquired; budget guard patched post-run & unit-tested)* |
| **09** | RBI ECL Finance / Edelweiss ARC | `None` (unlisted subsidiary) | `investigate` (`operational_restriction`) | `blocked_or_deferred` (`gemma-4-26b-a4b-it` transport error) | **BLOCKED** *(fast classification works; deep quota/transport blocked)* |
| **12** | DGTR Stainless Steel AD | Indirect (`JSL` via segment) | `investigate` | `retain_critique_flagged` (`completed`, **`JSL potentially_positive`**; `VISL` fixed) | **FULL PASS** *(upgraded from Fail; `VISL` misattribution eliminated)* |
| **13** | Dabur USFDA Silvassa | `DABUR` (`₹13,192.57 Cr`) | `investigate` (`operational_restriction`) | `blocked_or_deferred` (`gemini-3.5-flash-lite` transport error) | **BLOCKED** *(FY26 revenue & restriction gate work; deep transport blocked)* |
| **15** | Copper tumble / cables | Indirect | `investigate` | `retain_critique_flagged` (`completed`, **`FINCABLES mixed`**) | **PARTIAL PASS** *(upgraded from Blocked; indirect copper link reasoned)* |
| **18** | Patel Engg L1 clarification | `PATELENG` (`₹5,102.742 Cr`) | **`digest` (`repeat_clarification`)** | `blocked_or_deferred` (`gemini-4-hydrogen: deferred_no_qualified_available_model`) | **BLOCKED (DEEP) / PASS (FAST)** |
| **19** | Rubicon USFDA Satara EIR | `RUBICON` (`₹1,753.956 Cr`) | `investigate` | `blocked_or_deferred` (`gemma-4-26b-a4b-it` transport error) | **BLOCKED (DEEP) / PARTIAL (FIN)** *(unfamiliar issuer + FY26 rev acquired)* |
| **H1** | Unseen HAL ₹6,500 Cr order | `HAL` (`₹33,088.82 Cr`) | `investigate` | `retain_critique_flagged` (`completed`, **`HAL potentially_positive`, `moderate` `19.6%`**) | **FULL PASS** *(upgraded from Blocked; unseen issuer end-to-end)* |
| **H3** | Unseen Aurobindo Import Alert | `AUROPHARMA` (`₹33,653.08 Cr`) | `investigate` (`operational_restriction`) | `blocked_or_deferred` (`gemini-3.1-flash-lite` transport error) | **BLOCKED** *(unseen issuer + FY26 rev + restriction gate work; deep blocked)* |

> Across the combined `20 + 3` benchmark (`23` items total), `12` items now have verified completions (`9` deep completed/`full pass` `[03, 04, 05, 11, 12, 16, 20, 02, H1]` + `3` deterministic filter/suppress passes `[08, 17, H2]`), `3` are Partial Passes (`[01, 10, 15]`), `0` remain Failed (`Case 12` repaired), `6` remain Deep-Blocked by free-tier quota/transport (`[07, 09, 13, 18, 19, H3]`), and `2` (`[06, 14]`) await normal queue execution under fresh quota.

---

## 5. Controlled Daily Paper Operation Instructions

1. **Preserve User-Controlled Startup & Delivery Invariants**
   - Use **Start SignalDesk.cmd** (or desktop shortcut `SignalDesk Control.lnk` / `SignalDesk.pyw`) to launch or inspect the dashboard at **`http://127.0.0.1:3000/#market`**, and **Stop SignalDesk.cmd** to stop cleanly.
   - Do **not** alter `runtime/live-paper.sqlite3` alert controls unless deliberately adjusting paper preferences via `.\.venv\Scripts\python.exe -m tools.live_control`. Keep `level3=false`, `real_trading=false`, and `alert_preference=highly_selective`. Live `.env` credentials stay local only.
   - Offline alert preview inspection (without sending Telegram): `.\.venv\Scripts\python.exe -m tools.review_live_alerts`.

2. **Record Across Several Normal Trading Sessions (No Numerical Alert Quotas)**
   Track these 8 operational measurements after each daily paper session:
   1. **News acquisition & processing latency** (median `fast` triage time vs deep queue E2E duration).
   2. **Meaningful developments discovered** (direct NSE corporate catalysts, indirect macro/commodity mechanisms, administrative suppressions).
   3. **Important developments missed** (including BSE-only announcements omitted due to the `HTTP 403` V1 limitation).
   4. **Useful Telegram alerts** (count and event categories delivered under `level1`/`level2`).
   5. **False or unsupported alerts** (any factual mismatch, wrong issuer attribution, or missing caveat).
   6. **Queue age & model availability** (oldest pending `deep` job age, daily quota remaining per model family in `router.sqlite3`).
   7. **Newly acquired company knowledge** (unfamiliar NSE issuers whose 2026 Integrated iXBRL financials, Ind-AS segments, or presentation claims cached automatically).
   8. **Newly observed outcomes & eligible learning records** (`research_prospective_outcomes` observations moving out of `pending_future_market_data`, plus `refresh_live_learning.py` `eligible_records` count).
