# SignalDesk — independent final V1 release check

**Verdict: NOT READY — CRITICAL BLOCKERS REMAIN**

Audit: 12 December 2026, approximately 10:20–10:38 IST. Scope: controlled informational paper research from Monday, 14 December. This is an audit of executable code and the running application, not a new implementation phase. No product code, build, daemon state, delivery preferences or original experiments were changed. No audit Telegram messages were sent.

## 1. Why the interface is blank and investigations wait

**The blank drawer is reproduced against the actual running application.** At a scrolled Market news card, the dialog title was at `top=-1014.55px` in a `1000px` viewport. The drawer contained 1,542 characters; React reported no exception. Its fixed overlay inherited a transformed containing block from the animated workspace/page, producing a 2,856px-high drawer with its content above the viewport. The persistent header also appeared above the overlay. Opening a card near the top of News showed the content. This is a layout defect, not missing investigation data.

Relevant code: `src/MarketWorkspace.jsx:80`, `src/product.css:80`, the workspace animation in that stylesheet, and `src/theme.css:256`. The smallest correction is a viewport-mounted dialog, such as a portal outside the transformed ancestors, with a bounded scrollable height and appropriate overlay stacking. Verify a card after scrolling, then closing, keyboard focus and the top-of-page case. No correction was applied during this audit.

**“Waiting for retry” describes several different conditions.** The initial consistent database snapshot contained 31 pending deep jobs: 21 with `Qualified reasoning capacity unavailable; fast pipeline remains active`, five citing 3.1 Flash-Lite response errors, two 3.5 Flash-Lite response errors, two router deferrals and one Gemma response error. Some had reached ten attempts. These are persisted jobs, not proof of active investigation throughout the displayed elapsed time.

The router snapshot showed local daily safety limits on `gemini-3.6-flash`, `gemini-3.8-flash` and `gemini-3-flash-preview`. Some qualified smaller models remained locally available. These are local reservations and limits, not independently known remaining Google project quota. Recent retained response records also included **HTTP 200 failures of citation/schema/company-claim checks**, alongside genuine HTTP 503 service failures. The generic `transport_or_response_error` status is therefore an inadequate diagnosis. Retrying invalid evidence output indefinitely will not necessarily resolve it.

`LivePaper.deep()` schedules an uncompleted analysis for another attempt after 1,800 seconds. Queue time, model availability, evidence validation and active processing must be interpreted separately. The application did complete work during the audit; it is not completely stopped.

## 2. Actual state against the original vision

The intended product is: acquire PDFs/news, discover direct and indirect business exposure, investigate sourced financial significance, challenge conclusions, retrieve comparable developments, send selective informational alerts, freeze assessments and learn from subsequent outcomes. It is broader than an order-win predictor.

Latest captured live overview, **10:38 IST**:

| Measurement | Observed | Meaning |
|---|---:|---|
| Retained news links | 416 | Source links, not verified unique economic events |
| Acquired documents | 81 | Documents available for processing |
| Deterministic fact extractions | 13 | Event-level fast extraction; not the total financial-fact table |
| Completed initial investigations | 43 | Processing completions, not correctness judgments |
| Automatically reviewed provisional hypotheses | 8 | Dashboard's useful-hypothesis flag; not independent validation |
| Currently alert-eligible items | 0 | The still-running daemon's stored gate decisions |
| Pending investigations | 31 | Separate from completed counts |
| Completed corrections / failed corrections | 19 / 14 | Processing outcomes, not validated economic accuracy |
| Expanded historical experimental cohort | 40 | Preserved historical study; narrowly concentrated in KEC/KPIL |
| Independently verified training labels | 0 | No validated predictive release |
| Genuine observed prospective outcomes in snapshot | 0 | 312 observation tasks remain pending |

These counts are not a nested conversion funnel. The daemon continued running while snapshots were taken: initial completions/reviewed hypotheses were 42/7 and the final overview was 43/8.

| Vision capability | Present status |
|---|---|
| Official acquisition and PDF/document inspection | Working within configured publishers; access restrictions and failed acquisitions remain |
| Structured financial extraction and evidence storage | Implemented and freshly demonstrated for an additional issuer; provisional, not independent verification |
| Reusable business knowledge | Implemented; successful cold/warm reuse demonstrated; coverage is incomplete |
| Direct and indirect economic reasoning with critique | Implemented and demonstrated in some retained cases; reliability on unfamiliar evidence is insufficiently established |
| Active research into unknown companies/products | Partial: configured official indexes and directory/product-name leads; general unattended open-web search remains unavailable |
| Cross-company historical memory | Implemented with relevance/noise guards; limited outcome-backed coverage and no validated prediction authority |
| Selective Level 2 Telegram route | Current code passed a real retained hypothesis through mocked delivery; production has not demonstrated a delivered Level 2 alert |
| Outcome observation and experimental feedback | Persistence and order-event experimental conversion exist; no genuine completed prospective outcomes in this snapshot |
| Adaptive, independently validated market learner | Not achieved; original studies remain experimental and probabilities remain unavailable |

The main application stack remains React/Vite, Python/FastAPI, SQLite and the Gemini/Gemma task router. A directory of 5,514 security identities does not mean 5,514 researched businesses. The production snapshot had 326 stored financial-fact rows and 174 stored generated claims; neither count establishes that all rows are current, eligible or correct. Its reported financial-company coverage was five.

## 3. Corrections checked in executable code

| Claimed correction | Independent finding |
|---|---|
| Current NSE integrated financial filing acquisition | Present in `acquire_nse_financials`; fresh official HTTP acquisition succeeded for HAVELLS |
| Financial materiality no longer permanently undetermined | `Hypothesis` accepts high/moderate/low/negligible/undetermined and carries a basis; financial context reaches analysis |
| Company knowledge reuse | `acquire_company_knowledge` exists; observed warm reuse required zero financial requests and reused five claims |
| Cross-exchange identity and product discovery | Directory resolution and product-name matching code exist; a product probe returned real leads, but the first lead did not acquire corroborating financial/segment evidence |
| Indirect-claim specificity | Retrieval requires at least two overlapping terms and a minimum similarity score for non-direct claims |
| Call-budget headroom | Guards at remaining calls >=5 / >=3 exist; live deep budget is eight; offline guard test passed |
| Invalid response no longer causes a global model cooldown | Current Gemini code excludes `invalid_response` from global model blocking; corresponding test passed |
| New prioritization and maintenance guards | Present in queue claim/maintenance code; unit checks passed |
| NSE non-order Level 2 eligibility | Current gate admitted a real retained acquisition analysis; verified through isolated assessment, not a fabricated “completed” model case |
| Historical display and alert text | Current JSX reads `historical_memory_candidates`; rendered alert contains actual retrieved context and qualifications |
| Outcome return-key bridge | Recognizes real `excess_return_pct` plus legacy `excess_return_pp`; provisional conversion remains separate from verified eligibility |

Code existence does not establish production adoption or financial correctness. See the next sections.

## 4. The nine reported completed RC cases cannot receive independent correctness passes

The reports cite `scratch/audit/audit_cases_reference.json`, `audit_cases_inputs.json`, raw case documents, `remediation_20_plus_3_results.json`, `v1_rc_retest_results.json`, `suite_1_results.json` and `learner_remediation_results.json`. **They were not present in this workspace. `scratch/audit` itself was absent.** Searches found no RC retest artifact. The surviving `research/results/intelligence-evaluation/frozen-reference.json` is an earlier historical-document evaluation with different case IDs and must not be substituted for the missing 20+3 reference.

The cited original reference digest is `d21678dee0adde51a6ddf758bf53932cf7e18a29983b995e6b8f3366150a0cd1`. Without its bytes and actual retest outputs, matching that digest, original source packs, chronology, complete reasoning and critiques cannot be checked. Markdown summaries are insufficient for the requested independent grading.

| Claimed completed case | What an independent assessment must establish | Audit finding |
|---|---|---|
| 03 — LT orders | Exact order/value band, point-in-time company scale, significance without invented margins | Original RC evidence/output unavailable; unverified |
| 04 — CGPOWER cancellation | Correct issuer, actual cancellation, contemporary financial denominator and economic exposure | Original RC evidence/output unavailable; unverified |
| 05 — POLYCAB results | Financial improvement separately from stock movement; scoped period/units and materiality | Original RC evidence/output unavailable; unverified |
| 11 — Cabinet CIE | Correct policy scope and exposure; distinguish justified abstention from failed discovery | Original RC evidence/output unavailable; abstention is not a correctness pass |
| 16 — BGRENERGY | Debtor/creditor role, actual court action, solvency implications without invented outcome | Original RC evidence/output unavailable; unverified |
| 20 — DRREDDY | Whether disclosure is truly routine/negligible versus a new development | Original RC evidence/output unavailable; unverified |
| 02 — CROMPTON | Small relative scale, partner's share, correct denominator and digest decision | Reported low/digest result is plausible; critique-flagged completion is not independent approval |
| 12 — DGTR/JSL | Exact covered product, domestic competitive exposure and no generic steel misattribution | Reported JSL connection is plausible; unresolved critique and missing raw evidence prevent approval |
| H1 — HAL | Genuine held-out evidence, 6,500 Cr order scale, point-in-time denominator and execution risks | Reported moderate materiality is plausible; unresolved critique and missing raw evidence prevent approval |

**Independent correctness passes awarded: zero of these nine, because the required acceptance evidence is unavailable.** This does not mean all nine are financially incorrect. Successful cases were not rerun to manufacture replacement acceptance evidence. Reference assessments themselves were described as AI-auditor assessments, not human expert labels.

## 5. Fresh evidence and one bounded blocked-case retry

**Unseen financial/knowledge check: HAVELLS.** Acquired official NSE integrated filing bytes in a new isolated SQLite database. The source explicitly reports consolidated audited FY 1 April 2025–31 March 2026, units in lakhs, and revenue from operations `22,52,777.00` lakh. Independent reading of that table confirms the parser's `22,527.77` crore conversion. The source also states quarterly revenue `6,70,520.00` lakh, or `6,705.20` crore. Eight financial facts and five segment claims were extracted. Cold acquisition took 20.06 seconds and two counted financial requests; warm knowledge reuse took 0.115 seconds, zero financial requests and reused five claims. No LLM call was required. No operational verification status was granted.

Source: https://nsearchives.nseindia.in/corporate/ixbrl/INTEGRATED_FILING_INDAS_152199_22042026203154_iXBRL_WEB.html

**Unseen indirect product probe.** The acquired HAVELLS segment “Cables” produced directory leads DCG, DYCL and FINCABLES without supplying an issuer answer. A bounded acquisition for the first new lead, DCG, returned no extracted financial facts or segment claims and zero retrieved business claims. This demonstrates lead generation and honest withholding, **not successful autonomous company-specific indirect reasoning**. No hypothesis was invented for the lead. The broad product-research capability remains partial.

**Previously blocked case 19 — RUBICON.** Fetched the real 11 December official Satara EIR filing afresh, read its single page, and froze a new audit reference before inference. The original RC input/reference was missing, so this is explicitly a reconstructed follow-up, not a rerun scored against the lost reference. The expected distinction was Satara VAI versus Toronto NAI, with no invented site revenue, all-clear/import-ban interpretation or price probability.

Ran one session with five maximum provider attempts, 25-second per-call timeout, no automatic same-model retry, no billing or qualification override, and an isolated quota ledger copied from the existing ledger with exhausted limits/cooldowns retained. The retained document was explicitly reused inside that session. Actual calls:

1. Classification, 3.1 Flash-Lite: HTTP 200, citation rejected.
2. Classification, 3.5 Flash-Lite: schema/evidence validation succeeded.
3. Profile extraction, 3.1 Flash-Lite: HTTP 200, citation rejected.
4. Profile extraction, 3.5 Flash-Lite: HTTP 200, citation rejected.
5. Economic reasoning, Gemma 4 26B: HTTP 200, unsupported company/claim reference rejected.

Result after 56.61 seconds: **deferred; zero completed economic analyses, zero alerts**. This failure was evidence validity, not demonstrated quota exhaustion. The successful classification was not rerun. No further attempts were made. Cases 07, 09, 13, 18 and H3 were not blindly replayed without their original frozen inputs; their RC status remains unverified/deferred. Fast suppression of a repeated clarification does not require spending deep-model quota simply to label a case “complete.”

## 6. Telegram eligibility, suppression and delivery

Reassessed seven real retained, automatically reviewed hypotheses with current on-disk code and original retained source packs in the audit snapshot. JNPR's conditional PPA hypothesis and Entero's acquisition hypothesis reached `deliver`. Wipro RSUs, Alkem, Dhara Rail, PB Fintech and the incomplete Crompton order case remained held for investigation. No fake LLM analysis was created to make the positive test pass.

The JNPR preview passed through the actual enqueue/delivery code with **mocked Telegram transport**, producing one mock receipt. Re-enqueueing and recreating the service did not produce a second send. An explicitly injected unsupported-claim negative control was held. Administrative filtering, unknown-receipt handling and level controls also passed existing offline tests. This proves the local gate-to-worker path, **not actual Telegram end-to-end receipt under the corrected release**.

The production log remained nine receipts: one connectivity message and eight Level 1 messages, latest `2026-12-11T13:03:28.787860+00:00`. It contains no Level 2 delivery proof. Production settings remained `telegram=true`, `level1=false`, `level2=true`, `level3=false`, `highly_selective`. They were not changed. The corrected gate is more permissive than the running daemon's stored decisions, which currently show zero eligible items.

One preview labels a PPA as an “earnings update” because the fallback event classifier matches “revenue” in the source. The body preserves the expected revenue, 2028 start, uncertainty and counterargument. Fixing this category label is a focused post-release improvement unless further evidence shows a misleading economic conclusion. Automatically reviewed does not mean independently verified.

## 7. Runtime version, startup, shutdown and persistence

`/api/system/status` identifies PID **23944**. Its creation time is **02:34:16 UTC / 08:04:16 IST**. Corrected files were subsequently saved: `news_importance.py` at 04:10:34 UTC, `public_research.py` at 04:15:12 UTC, and `screening.py`/`live_paper.py` at 04:27:57 UTC. `tools/run_live.py` invokes Uvicorn without reload. The loaded worker modules predate these corrections; source-file inspection alone cannot certify this daemon as the corrected release. **A controlled restart is required. None was performed.**

The actual served JS/CSS hashes match the current `dist` files (`index-DVzr8Xrs.js`, `index-DJj60g7i.css`), built at 04:33 UTC. Thus the frontend assets are current while the backend process is stale. There is no immutable loaded-backend build ID in the status response; process/file times and launch configuration establish the deployment mismatch.

Startup/shutdown PowerShell scripts parsed with zero syntax errors. Static review confirms workspace-process ownership checks, hidden process launch, readiness polling and bounded shutdown waits. Existing isolated tests passed persistent queue deduplication, leases, task claiming, service recreation, delivery deduplication, disabled levels and unknown Telegram receipts. Startup code recovers interrupted work and places in-flight sends in `delivery_unknown` instead of resending blindly.

**The live process was not stopped/restarted as a release test.** A full real startup/shutdown cycle with this corrected backend therefore remains an authorized deployment check, not a result claimed here. Normal start intentionally resumes collectors/research/historical/Telegram while retaining alert-level selections; merely opening `SignalDesk.pyw` does not start the engine.

## 8. Learning, verification and preservation

The experimental converter recognizes real `excess_return_pct` observations and maps provisional order-event outcomes to Tier C with `eligible_for_training=false`. The existing isolated fixture exercising this distinction passed. It is software test data, not a real training observation or performance measurement. No fabricated outcomes were added to production and no models were refitted during this audit.

The snapshot contained 312 prospective tasks: 196 `pending_future_market_data`, 77 `pending_intraday_series` and 39 `pending_instrument_identity`. No observed rows were available to independently demonstrate a real newly completed live label entering training; the converter returned zero real candidates.

The current converter requires an order/revenue ratio and constructs order-oriented features. Non-order regulatory/policy/commodity events without that ratio are excluded from this experimental cohort. Their frozen assessments/outcome tasks are retained, but the broader economic-event learner is not implemented by this bridge. This is an explicit learning-coverage limitation, not permission to relabel all developments as confirmed orders or weaken verified training.

Independent verification is not inferred from LLM critique. Market probabilities remain null; Level 3 and real trading remain disabled. All four preserved current/historical-expansion experiment and scorecard files match the exact SHA-256 digests listed in the release documents. Production business/live databases were read with consistent SQLite backups; audit evidence, inference and mocked deliveries used separate databases. The daemon's own ongoing writes were not frozen or replaced. Delivery controls remained identical at the final check.

Software check: `python -m unittest discover -s tests -v` ran **218 tests in 23.993 seconds: 217 passed, one skipped, zero failed**. The skipped research-env test was not counted as a pass. No rebuild or new dependency installation was performed. Passing software tests do not establish economic reasoning accuracy.

## 9. Smallest release correction and sign-off list

**Proven release-blocking defects/deployment issues:**

1. Correct the blank scrolled news drawer and verify the real scrolled interaction. Reading company evidence is a core daily-use action.
2. After an authorized controlled restart, verify the corrected backend and current frontend together. Until then production is not running the release being claimed. Check preserved queue recovery and one eligible informational alert through the controlled delivery path.

**Required acceptance evidence before sign-off:**

3. Restore the original frozen 20+3 reference, input/source packs and actual nine completed RC outputs. Independently grade them without treating critique-flagged completions or abstentions as correctness. Resolve/retest remaining genuinely blocked cases in bounded quota windows, retaining successful stages; the new Rubicon attempt specifically requires evidence-valid claims/reasoning, not another generic transport retry. This is an acceptance-evidence gap plus an observed failed unseen case, not a claim that all missing cases are proven code defects.

No broad redesign, new intelligence components, higher billing tier, forced model pass or predictive release is necessary to address this list.

**Improvements/explicit limitations, not additional V1 scope:** remove market-index/mover panels from the core experience; clarify validation-versus-provider retry reasons; improve product leads and publisher coverage; correct PPA fallback labels; expand non-order experimental features and the historical cohort; obtain permitted BSE news access; resolve price/intraday/corporate-action gaps. Benchmark data remains useful internally for outcome measurement even if Nifty/Sensex panels are removed from the interface.

The requested panel removals were not implemented because this release-check instruction expressly prohibited implementation changes. An exact percentage of the original vision would be misleading: several mechanisms work, but reliable autonomous investigations and outcome-supported learning remain incomplete.

## Evidence retained

Compact evidence: `research/results/final-release-check-2026-12-12/`. Runnable audit harnesses, larger isolated SQLite snapshots, source bytes and inference records: `runtime/final-release-check/`. The main evidence files are `browser-results.json`, `scrolled-card.png`, `served-assets.json`, `unseen-evidence.json`, `unseen-product.json`, `case19-audit-reference.json`, `case19-results-summary.json`, `delivery-results.json`, `preservation.json`, `overview-final.json`, `preserved-study-hashes.json` and `unit-tests.log`.

The harnesses can acquire public evidence or consume bounded inference quota when explicitly rerun; do not treat them as passive report viewers or rerun successful cases automatically. No existing scratch RC artifacts were fabricated or silently replaced by this audit.
