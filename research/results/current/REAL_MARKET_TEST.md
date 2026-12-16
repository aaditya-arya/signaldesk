# SignalDesk — real-market intelligence diagnostic

12 December 2026. **The service remained stopped. No Telegram messages, predictions or trades were enabled.**

The system can recognize some financial mechanisms, including the cash-burn versus growth trade-off in the Swiggy story. It does not yet turn that understanding into consistently supported, useful company intelligence. The strongest demonstrated problems are unread scanned financial tables, incomplete company exposure, rejected citations, unsupported certainty and weak final previews. More model requests alone will not resolve them.

## Actual results

**10 real developments; 37 actual model requests; 1 pass, 3 partial, 2 fail, 4 blocked.** These are human diagnostic judgments about financial understanding and end-to-end output, not statistical prediction accuracy. Blocked means the system failed to produce a usable analysis; it does not establish that an uncompleted model's economic reasoning was wrong. The grading was not pre-registered or blinded to subsequently revealed returns.

| Case | Actual development | Diagnostic result | Requests | Processing seconds | What happened |
|---|---|---|---:|---:|---|
| 01 | Swiggy/Instamart network retrenchment, 8 Dec | Partial | 8 | 133.2 | Recognized cash-burn/growth trade-off; critique hit HTTP 503; location-level economics unknown |
| 02 | MAN Industries ₹1,200 crore pipe orders, 2 Dec | Partial | 6 | 65.7 | Calculated approximately 33.7% of annual revenue; review flagged certainty/assumptions; no narrowed reviewed output |
| 03 | L&T Mega defence order from GRSE, 1 Dec | Blocked | 5 | 43.2 | Identified LT and GRSE; reasoning failed company/claim grounding |
| 04 | DGTR halo-isobutene-isoprene rubber findings, 2 Dec | Blocked | 2 | 29.9 | Exact citation validation failed before a usable company analysis |
| 05 | PPAC December natural-gas pricing notification, dated 30 Nov | Blocked | 0 | 5.6 | Scanned PDF had no extractable text; existing pipeline has no OCR stage |
| 06 | Heads UP Ventures September-quarter financial results, 2 Dec | Fail | 6 | 58.1 | Numerical statements were scanned; engine treated financial figures as missing |
| 07 | DMart ₹300 crore commercial-paper redemption, 7 Dec | Partial | 7 | 104.4 | Recognized small relative scale; incorrectly inferred reduced interest burden without refinancing evidence |
| 08 | RBI 50 bp repo-rate increase, 4 Dec | Fail | 1 | 9.7 | Correct policy interpretation; no source-supported affected company found |
| 09 | AXISCADES French subsidiary incorporation, 1 Dec | Blocked | 2 | 33.0 | Citation validation failed; no accepted complete financial analysis |
| 10 | Coforge trading-window closure, 5 Dec | Pass | 0 | 7.4 | Correct administrative suppression |

Sources, publication bounds, identified companies, actual mechanisms, financial context, assumptions, counterarguments, review findings, historical retrieval and gate decisions are preserved per case in [CASE_OUTPUTS.md](../real-market-2026-12-12/CASE_OUTPUTS.md). Raw inputs and individual call records are in [manifest.json](../real-market-2026-12-12/manifest.json) and `cases/01.json` through `cases/10.json` beside it. [Diagnostic scorecard](../real-market-2026-12-12/diagnostic-scorecard.json).

There are important coverage qualifications. L&T's announcement is a **Mega** order, not a demonstrated routine order. AXISCADES' exchange category says Acquisition, but the document describes **subsidiary incorporation**, not a priced external acquisition. The commodity case did not establish a shock against an independently checked prior price. No analyst-consensus series was acquired, so the earnings case measures statement comprehension, not a verified earnings surprise. A profitable-business closure and a major priced acquisition remain untested. These ten cases must not be presented as ten fully covered versions of the requested scenarios.

## How this was run, and what it does not prove

- Inputs were selected by development type and publication metadata, not later stock movements. The original publisher/exchange records and document hashes were retained. The earnings source initially timed out; its successful fresh acquisition through the normal official connector is separately recorded. Failed attempts were not silently replaced by fictional documents.
- Because startup was not authorized, a bounded offline harness called the existing classification, company-identity resolution, company-knowledge acquisition, profile extraction, economic reasoning, financial critique, historical retrieval and importance/formatter functions. Actual Gemini requests were made. This was **not** a live-daemon/collector/queue/Telegram integration test.
- The harness requested company context and event-profile extraction explicitly. It did not reproduce every fast-path/cache shortcut of `LivePaper.deep()`. Its request and processing measurements are therefore measurements of this replay configuration, not a production-wide cost or latency estimate.
- Each case had an eight-call ceiling, with a 64-call overall ceiling. Successful cases/stages were not repeatedly regenerated to improve the score. Two evaluation post-processing errors involving copied historical-price receipts were repaired by retaining and finalizing existing model outputs with **zero additional model calls**. Their original error files remain in `harness-errors/`. They are not counted as financial-intelligence failures.
- Each case used a separate workspace populated with financial facts/claims available by the event cutoff. Subsequent returns were acquired only after all assessments had frozen, and their file hashes were verified before and after the reveal. Reported future financial-fact violations in the exported records: **0**.
- The existing retrieval function excludes claims whose availability equals its cutoff, including freshly extracted event claims at that exact instant. The document itself remains in the prompt, but this strict boundary can reduce relationship coverage in historical replay. This adapter limitation is disclosed rather than attributed wholly to the models.
- Publication dates come from current official indexes/publisher metadata, not independently preserved historical web snapshots. Original-page revisions and pretrained LLM knowledge cannot be excluded. This is **historical replay**, not proof that SignalDesk would have predicted the event before it happened, and not prospective validation.
- Local filtering in this evaluation was the existing deterministic relevance filter; historical business retrieval was lexical. No FinBERT, embedding challenger or predictive model was trained or evaluated in this task.

## Swiggy: what was verified and what the engine actually said

The [original Inc42 report](https://inc42.com/buzz/swiggy-instamart-plans-to-exit-10-cities-amid-business-restructuring/) records publication at **16:32:59 IST on 8 December**, with a same-day update at 17:23:36. A conservative end-of-day availability bound was used. The [exchange clarification](https://nsearchives.nseindia.in/corporate/SWIGGY_09122026131829_Rumour_Verification_-_Stock_Exchange_Intimation_-_IM.pdf) arrived at **13:18:49 IST on 9 December** and discusses an already observed price move. It was **not supplied as pre-rally evidence**.

The runtime identified **SWIGGY** and gave a **mixed** fundamental direction. It recognized possible lower cash burn against lost geographic scale, revenue opportunity and exit costs. The magnitude stayed unknown. That is a reasonable conditional trade-off, rather than a required positive answer chosen because the stock subsequently rose. However, its wording said the exit “reduces cash burn” while the actual loss contribution of the affected locations was unknown; that statement needs conditional treatment. Its financial-review attempt failed with HTTP 503 after the call budget was consumed. No reviewed Level 2 conclusion resulted.

Independent inspection of the [prior official financial filing](https://nsearchives.nseindia.in/corporate/SWIGGY_22102026154451_SE_intimation_Financials_Signed.pdf), published on 22 October, confirms **₹1,306 crore quick-commerce revenue and a ₹764 crore segment loss** for the September quarter (page 8). The runtime separately acquired provisional annual consolidated revenue of **₹23,053 crore**. Neither establishes losses for the particular cities being exited. The ₹895 crore adjusted EBITDA loss quoted by the original news is a **different measure**; it is not the statutory segment result. A separately downloaded shareholder-letter PDF parsed with zero pages and was not accepted as verification of that adjusted measure. [Source review](../real-market-2026-12-12/independent-source-review.json), [rendered segment statement](../real-market-2026-12-12/swiggy-segment-page8.png).

Thus the system recognized the mechanism, but the full requested pre-reaction, supported, useful alert demonstration remains **partial**. Location-level savings, exit costs and market-share effects were not established. No historical restructuring comparable was found.

## A financial failure that is now directly visible

Heads UP Ventures' **consolidated** statement on page 5 contains September-quarter revenue of **₹1,507.85 lakh**, against **₹295.88 lakh**, and profit after tax of **₹13.83 lakh**, against **₹78.21 lakh**. Revenue rose approximately **409.6%**, while reported profit fell approximately **82.3%**.

The engine did not see these figures: pages 2–7 had no extractable text. It read the cover/auditor material and said numerical results were not provided. The figures are visibly present in the [original scanned statement](../real-market-2026-12-12/earnings-consolidated-page5.png).

Even a headline “revenue up, profit down” is incomplete: prior-period other income was **₹102.91 lakh**, against zero in the current quarter. That comparison-base effect matters before concluding that underlying business economics deteriorated. This is **manual post-freeze source review**, not a capability successfully demonstrated by the runtime, and these manually read figures were not fed back as expected model answers.

## Market outcomes: genuinely acquired, separately revealed

SmartAPI login and **nine daily-history requests** returned HTTP 200: Nifty plus eight identified/security-mapped stocks, including GRSE as the L&T transaction counterparty. There were **10 provider requests including login**, no acquisition/mapping failures and no silent cached substitute. Raw responses and sanitized endpoint receipts are retained in [outcomes/reveal.json](../real-market-2026-12-12/outcomes/reveal.json) and its adjacent `*-raw.json` files.

The standard issuer comparison below ends at the first session **strictly after the publication date**. Its reference close is the last close available at the stated publication bound. Intraday/pre-open announcements can therefore span more than one close-to-close session and miss the immediate reaction. A separate next-session-open return is retained. These are descriptive windows, not causal event estimates or executed trading returns.

| Issuer | Reference → next-session close | Stock | Nifty | Excess, percentage points |
|---|---|---:|---:|---:|
| Swiggy | 8 → 9 Dec | +4.36% | +0.11% | +4.25 |
| MAN Industries | 1 → 3 Dec | +1.43% | −0.95% | +2.38 |
| L&T | 30 Nov → 2 Dec | −2.14% | −1.84% | −0.31 |
| Heads UP Ventures | 2 → 3 Dec | +7.10% | −0.08% | +7.18 |
| DMart | 7 → 8 Dec | −0.54% | +0.05% | −0.60 |
| AXISCADES | 30 Nov → 2 Dec | −1.43% | −1.84% | +0.41 |
| Coforge | 4 → 7 Dec | +6.13% | +0.86% | +5.26 |

Swiggy's acquired prices were ₹174.70 at the 8 December close, an intraday high of ₹192.17 on 9 December, and a ₹182.31 close that day. The high was **10%** above the previous close; the closing change was **4.36%**. The 10 December close of ₹192.80 was approximately **10.36%** above 8 December. Intraday and closing measures must not be conflated.

Coforge's administrative notice was correctly suppressed despite its later positive return. A subsequent rally does not prove the notice had financial significance. Similarly, Heads UP's positive return does not excuse the missed statements. The three policy/commodity cases did not identify an accepted listed company, so no arbitrary beneficiary's return was assigned to them. Their benchmark series was acquired, but no company-reaction claim is possible.

All returns remain **provisional and unadjusted for independently verified corporate actions**. Three- and five-session windows are retained only where enough subsequent sessions existed. Illustrative costs of **0.30 percentage points round trip** are shown separately for next-open scenarios; they are not measured execution costs or evidence of a profitable strategy. No prediction accuracy, calibration or trading advantage is claimed.

## What the Telegram previews reveal

[TELEGRAM_PREVIEWS.md](../real-market-2026-12-12/TELEGRAM_PREVIEWS.md) contains the **actual existing formatter output**. It was not rewritten to look successful.

For the Swiggy, MAN Industries, Heads UP and DMart cases, useful portions of the draft reasoning were replaced in the blocked preview by generic text about significance not being established. The model's explanation and the delivery decision are separate; withholding delivery need not erase a readable local explanation. This is a product-output deficiency, not proof that every model failed to understand the event.

The RBI rate-change gate can produce a generic informational policy preview. That is **not** a supported company-specific Level 2 investigation. Level 1 remains disabled in the user's settings, and no message was delivered. Administrative and evidence-rejected cases were suppressed. There were **zero reviewed useful company hypotheses qualifying for Level 2** in this set.

## Why the requests were consumed

| Stage | Requests |
|---|---:|
| Classification | 13 |
| Extraction | 12 |
| Economic reasoning | 8 |
| Financial critique | 4 |
| **Total** | **37** |

Actual models: **3.1 Flash-Lite ×21; Gemini 3 Flash Preview ×8; 3.5 Flash-Lite ×3; Gemma 4 26b ×3; 3.8 Flash ×2**. No model provider or billing settings were changed.

Twenty attempts passed the schema/grounding checks. Seventeen did not: **8 citation failures, 3 schema failures, 1 unsupported company/claim response, 3 service failures and 2 timeouts**. Classification/extraction consumed 25 of the 37 calls. Schema-valid completion is not a correctness score. Shorter cases often stopped early; comparing this average to the previous three-case run would not establish improved efficiency.

The present specific bottlenecks are:

1. **Document reading:** scanned tables are invisible; partially scanned reports can be misrepresented as missing financial information. OCR/document vision and page coverage are the first justified correction.
2. **Financial context:** annual revenue alone does not answer segment profitability, closure savings, refinancing, current cash flow or unusualness of an order. The system stores more financial metrics than it passes into its narrow reasoning context. Period and company/segment scope must remain explicit.
3. **Business exposure:** directory/product-name matching and sparse lexical claims do not reliably discover relevant manufacturers, subsidiaries or rate-sensitive businesses. More securities in the directory do not solve that knowledge gap.
4. **Reasoning/critique:** DMart's scheduled maturity repayment did not establish a net debt or interest-cost reduction. Conversely, reviewers sometimes flagged an explicitly labeled assumption without producing a narrower supported explanation. Conditional direction, verified fact and quantified impact need distinct treatment.
5. **Importance/output:** a fully supported conditional hypothesis should not require exact earnings quantification in every category. The current corporate gate covers several named events but has no explicit restructuring path equivalent to its policy path. This was not isolated as the cause of Swiggy's rejection because its critique also failed. No eligibility requirement was relaxed in this test.
6. **Historical memory:** no meaningful comparable was found for most cases; the RBI case retained one prior policy candidate without establishing a current company hypothesis. Code inspection also found that `comparable_memory()` loops over the **subject** analysis's companies when attaching a prior event's returns. For cross-company comparisons it can therefore attach the wrong issuer's returns. Do not treat those as verified peer outcomes. This needs a focused correction, not a larger similarity model first.
7. **Learning:** old experimental conversion required an order/revenue ratio. The new general catalog removes that structural restriction, but it does not manufacture segment economics, verified labels or reliable predictive learning.

## General historical/experimental path added after freezing outputs

The separate catalog is `runtime/historical/catalysts.sqlite3`. It stores source candidates, original document/price evidence, event categories, period-aware financial snapshots, frozen assessment references and horizon outcomes. Rejected/unreviewed model claims remain audit drafts rather than trusted features. A missing order/revenue ratio does not exclude a closure, debt, earnings, acquisition or administrative record.

Actual final counts:

| Measurement | Count | Meaning |
|---|---:|---|
| Fresh NSE index rows across two windows | 19,624 | 1 Nov–11 Dec publisher index records; not a complete exchange census |
| Distinct PDF-linked source candidates from those indexes | 19,034 | URL deduplication; not economic-event deduplication |
| Catalog source candidates including four other test sources | 19,038 | Includes journalism and government sources with provenance |
| Additional resumable document batches | 16 + 8 | Diverse issuers/categories; zero LLM requests |
| Catalog documents with some extractable text | 32 | Includes test sources; not proof every page was readable |
| Catalog documents with no extractable text | 2 | Partial scans, including Heads UP, are an additional limitation |
| Catalog candidates still index-only | 19,004 | Not researched or training-ready |
| New experimental issuer records | 7 | Six categories; five records are non-order |
| Retained observed horizon labels | 19 | Overlapping 1/3/5-session observations, not 19 independent events |
| Independently verified labels promoted | **0** | Verified requirements remain separate |
| Models fitted in this task | **0** | No predictive or calibration claims |

The index candidates span **2,392 issuer identities**; that is not 2,392 researched businesses. The 40-record legacy experiment was **not** overwritten or relabeled as a 47-record comparable cohort. Its features, protocol and scope differ from this new catalog. The new records include missing features and failed/unreviewed cases. Of the 19 retained horizon rows, 13 pass this bridge's limited exploratory provenance/failure gate; they are still overlapping Tier C observations, not complete or independently verified training examples. [Export snapshot](../real-market-2026-12-12/general-learning-export.json), [final catalog counts](../real-market-2026-12-12/catalog-final-statistics.json), [data checks](../real-market-2026-12-12/general-data-checks.json).

The existing learning-refresh entry point now has a separate general-catalyst feedback step for **genuine observed prospective tasks**, across catalyst types and horizons, requiring retained price provenance and entry after the frozen assessment. The live prospective source currently yielded **0 observed tasks**. This is therefore an implemented, offline-checked connection, not a demonstrated completed live feedback cycle.

Resumable document intake retains failed acquisitions and does not automatically refetch successful documents:

```powershell
.venv\Scripts\python.exe -m tools.backfill_catalysts --index runtime/real-market-evaluation/nse-index-20261116-20261211.json --max-documents 16

# Acquire a fresh bounded historical index window instead of reusing an index:
.venv\Scripts\python.exe -m tools.backfill_catalysts --from-date 2026-10-01 --to-date 2026-10-15 --max-documents 16
```

That command acquires another bounded batch without starting the service or using an LLM. Most metadata candidates remain unclassified or incomplete. Thousands of indexed links do not mean thousands of financially understood events; extending time coverage and supplying economically useful features remain real work.

## Launcher timeout repair and final state

The desktop controller previously used `subprocess.run(capture_output=True)`. Detached descendants can retain its stdout/stderr pipes, making the parent wait for EOF after the controller exits. A harmless detached-child reproduction triggered that timeout class. The revised controller writes to a persistent log file and waits for the controller process itself. The reproduction returned successfully in approximately **0.75 seconds**, while the old pipe-based wait timed out and took approximately **8.8 seconds** to unwind. A genuine controller timeout now reports actual backend responsiveness and a log path instead of displaying only the raw command.

Startup port inspection was narrowed to the required ports. `Start-SignalDesk.ps1 -CheckOnly` passed and started nothing. **Actual full startup was not retested**, because the user explicitly required the service to remain stopped. The fix is supported by the reproduced controller failure mode, not a claim that every cause of the original 180-second timeout has been eliminated. [Controller evidence](../real-market-2026-12-12/controller-check.json).

No frontend, chart or dashboard work was performed. No historical assessment was regenerated after seeing its returns. The four preserved study files still match their original hashes. Existing delivery receipts remain **9**. Saved collectors/research/historical/Telegram switches remain off, Level 3 remains off, and no billing or trading was enabled. [Preservation](../real-market-2026-12-12/preserved-experiments.json), [final stopped-state check](../real-market-2026-12-12/stopped-state.json).

The next justified work is the specific document/evidence/reasoning failures above. This diagnostic does not declare V1 complete or begin another broad product phase.
