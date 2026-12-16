# SignalDesk: current fundamental research

Latest operational and learner snapshot: [RESEARCH_PROGRESS.md](RESEARCH_PROGRESS.md). A separate expanded experiment now has 40 complete records; this report and its original 35-event scorecard remain a frozen historical snapshot. Fresh prospective screening, its incomplete investigations and the 20-case reasoning diagnostic are reported separately without altering these original findings.

Runtime business-intelligence work is reported separately in [AUTONOMOUS_BUSINESS.md](AUTONOMOUS_BUSINESS.md). Gemini 3.6 now completes economic reasoning and critique for the three requested real cases and two runtime controls, with agent-assisted active research, historical evidence and observed outcomes. These provisional research executions do not establish independently correct economics or predictive value and do not change the frozen order cohort or verified counts below.

Build `a4f604e73a13c3596e00ae78f3ef9d39b98ea85b7e010a9912643b9708ec1fc9`. Paper only. Built 2026-12-11T05:15:20.948208+00:00.

This is real multi-company exploratory evidence. Provisional returns are not verified training labels or demonstrated predictive value.

## Experimental learning - separate from validated predictions

Experiment `62440cb1f736ee4f1535ac0677debf61ca3095afbadeabcfdcfc3f2c4828d9f5`. Real provisional observations; all output is experimental. No Telegram predictions or real trading.

The 120-label threshold applies to the validated track. It is an engineering safeguard, not a scientific law or a condition for descriptive analysis and small-sample fitting.

Complete experimental cohort: **35**, tiers {'B': 25, 'C': 10}, companies {'KPIL': 11, 'KEC': 24}. Verified validation labels: **0**.

| Tier | Meaning | Parsed event records |
| --- | --- | ---: |
| A | Independently verified | 0 |
| B | Automatically corroborated | 25 |
| C | Provisional | 98 |
| D | Unreliable or unresolved for learning | 37 |

Tier counts include all parsed source records, including excluded documents; they are not additional unique corporate events. Tiers do not modify raw/provisional/research/operational states. D records stay retained for inspection.

### KEC November 2024 date discrepancy

Original exchange record and release dateline support 4 November. URL slug is not publication evidence. Stored end-of-day is later than dissemination and is a conservative bound, not exact posting time. No timezone conversion correction is warranted.

NSE record 106044209: **2024-11-04T21:08:34+05:30**. [Original exchange release](https://nsearchives.nseindia.in/corporate/KEC_04112024210834_PressReleaseFinancials_signed.pdf); attachment SHA256 `7816e69f8dfac0e224b13f189ed53f05bbb62eec9556696a43b849286ccde05e`, metadata SHA256 `18a406eea1c720d6f813a8d9c0fb72eb5d8c338b35736edb6770d5bcb415e3b9`. Stored bound: `2024-11-04T23:59:59.999999+05:30`. No earlier time is inferred from the URL.

### Descriptive questions - complete cohort

| Input | n | Missing | Pearson | Spearman | Above n | Mean excess above (pp) | Other n | Mean excess other (pp) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| materiality_pct (threshold 10) | 35 | 0 | 0.2519 | 0.1776 | 13 | -1.0052 | 22 | -2.7503 |
| relative_volume (threshold 3) | 35 | 0 | 0.2584 | 0.0714 | 7 | -0.4493 | 28 | -2.5153 |
| debt_change (threshold 0) | 35 | 0 | 0.0680 | 0.2199 | 28 | -2.0519 | 7 | -2.3030 |

Above-threshold debt change means strictly positive change; other thresholds use >=. Group membership, counts, source-linked event IDs and within-company correlations are in experiments.json. Differences are associations, not effects. Pairwise-available sensitivity uses explicit per-question denominators and may include stale context; it is never the model cohort.

### Issuer differences

| Issuer | n | Positive excess fraction | Mean excess (pp) |
| --- | ---: | ---: | ---: |
| KEC | 24 | 0.2917 | -2.7395 |
| KPIL | 11 | 0.3636 | -0.7114 |

### Fixed chronological holdout

Earliest 60% of event dates train; test starts 2025-09-11. Train 21, test 14, purged 0. Training outcomes must finish strictly before test. No fitted calibration or tuning. Logistic L2 C=0.25; scaling/imputation fit on training only. The small minimum (8 train / 4 test / two training classes) permits a numerical experiment and is not a trust criterion.

| Specification | Test n | Accuracy | Brier | Exploratory ECE (2 bins) | Hypothetical long selections | Mean stock return after 50 bps (%) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| constant_rate | 14 | 0.6429 | 0.2324 | 0.0528 | 0 | Undefined |
| historical_similarity | 14 | 0.6429 | 0.2324 | 0.0947 | 0 | Undefined |
| company_rate | 14 | 0.6429 | 0.2773 | 0.0557 | 0 | Undefined |
| logistic_order_size | 14 | 0.6429 | 0.2615 | 0.0679 | 0 | Undefined |
| logistic_financial_health | 14 | 0.6429 | 0.2812 | 0.0639 | 0 | Undefined |
| logistic_volume_debt_change | 14 | 0.5714 | 0.2890 | 0.1103 | 1 | -2.7317 |
| logistic_size_plus_memory | 14 | 0.6429 | 0.2596 | 0.0611 | 0 | Undefined |

Historical similarity uses only cross-company neighbors from the frozen training pool with outcomes known before the subject event. Training memory features likewise use earlier known outcomes only. Company-rate predictions use training observations, with a global fallback for unseen issuers. Compare every fixed specification; do not choose a winner from these test results.

The reliability diagnostic plots uncalibrated model outputs against provisional held-out labels in two fixed bins. It is not evidence of validated calibration. See `experimental-reliability.png`; exact counts and bins are retained in JSON.

Costs subtract fixed round-trip 20/50/100 bps from unhedged stock returns of hypothetical p>=0.5 selections. Excess-return direction and long profitability differ. Overlapping event returns are not an executable portfolio; portfolio drawdown is undefined.

### Evidence and unseen-company sensitivity

A/B-only complete cohort: 25; status experimental_only. Details and the separately run metrics are in experiments.json.

| Held issuer | Train | Test | Status |
| --- | ---: | ---: | --- |
| KEC | 7 | 10 | insufficient_experimental_sample |
| KPIL | 14 | 4 | experimental_only |

The held issuer is excluded from fitting, preprocessing and retrieval. Only one training issuer may remain. Fold results cannot establish generalization to the wider market.

### Retention and exclusions

Unknown/range order sizes alone remain Tier C for qualitative exploration; no exact monetary amount or materiality is invented. They cannot enter an exact-materiality fit without the missing value. Duplicate/date/classification conflicts remain Tier D. Existing operational gates are untouched.

| Issuer | Parsed document records | Existing provisional events | Tier C | Tier D | Unknown/range amount | Complete fit records |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| BAJEL | 33 | 1 | 23 | 10 | 31 | 0 |
| HGINFRA | 15 | 1 | 4 | 11 | 13 | 0 |
| IRCON | 11 | 0 | 9 | 2 | 10 | 0 |
| KEC | 40 | 31 | 17 | 9 | 0 | 24 |
| KPIL | 32 | 28 | 17 | 4 | 1 | 11 |
| NCC | 1 | 1 | 1 | 0 | 0 | 0 |
| PNCINFRA | 1 | 0 | 0 | 1 | 0 | 0 |
| POWERMECH | 1 | 1 | 1 | 0 | 0 | 0 |
| SKIPPER | 9 | 9 | 9 | 0 | 0 | 0 |
| TRANSRAILL | 17 | 17 | 17 | 0 | 0 | 0 |

### Limits on interpretation

- The 120-label threshold is a validated-track engineering safeguard, not a scientific minimum for fitting.
- Only two issuers have complete financial coverage; event-level observations are dependent and selection is not representative.
- No independently verified test labels exist. These are real fits and held-out exploratory measurements, not validated performance.
- Specifications and descriptive questions were chosen after observing earlier descriptive evidence; no external preregistration or untouched scientific confirmation set.
- No fitted calibration, boosted trees, hyperparameter search or automatic best-model selection.
- Missing data are explicit; median imputation and scaling are fitted only on training rows.
- All prices remain provisionally unadjusted; corporate-action completeness, original publication revisions and canonical contract lifecycle can still bias results.
- No causal inference, event independence assumption, reliable confidence interval, portfolio drawdown or live tradability claim.

## Actual cohort counts

| Measure | Count |
| --- | ---: |
| announcements collected | 359 |
| raw index records | 2501 |
| priority announcement candidates | 272 |
| unique corporate events provisional | 89 |
| parsed order events | 160 |
| verified financial facts | 0 |
| extracted financial facts | 177 |
| completed verified training labels | 0 |
| provisional 1D reactions | 88 |
| companies with events | 8 |
| companies with documents | 11 |
| configured companies | 12 |
| business segments | 6 |
| industry families | 1 |
| events with cross company matches | 32 |
| verified comparable events | 0 |
| earliest event date | 2022-09-05 |
| latest event date | 2026-12-03 |
| fresh price bars | 11130 |
| fresh price series | 10 |
| verified unique corporate events | 0 |
| verified price outcomes | 0 |
| complete non stale financial feature records | 35 |
| companies with financial candidates | 5 |
| quarterly financial candidates | 94 |
| unresolved financial scope candidates | 36 |
| paper informational research alerts | 0 |
| independently evaluated predictions | 0 |
| independently verified fundamental events | 0 |
| unique financial claims | 146 |

## Company coverage

| Company | Documents | Provisional events | 1D outcomes | Fresh daily rows |
| --- | ---: | ---: | ---: | ---: |
| KEC International | 92 | 31 | 31 | 1240 |
| Kalpataru Projects International | 49 | 28 | 28 | 1240 |
| Skipper | 60 | 9 | 9 | 1240 |
| Techno Electric & Engineering | 5 | 0 | 0 | 1240 |
| Bajel Projects | 63 | 1 | 1 | 727 |
| Transrail Lighting | 22 | 17 | 17 | 483 |
| Power Mech Projects | 1 | 1 | 1 | 1240 |
| NCC | 1 | 1 | 1 | 1240 |
| HG Infra Engineering | 37 | 1 | 0 | 0 |
| PNC Infratech | 1 | 0 | 0 | 0 |
| Ircon International | 28 | 0 | 0 | 0 |
| Larsen & Toubro | 0 | 0 | 0 | 0 |

## Phase 4: actual source corroboration and financial knowledge

Work in this phase used existing events, retained issuer documents and bounded official NSE corroboration. No server or continuous collector was started. The 103-event figures in the supplied request precede the earlier classification audit; the active cohort is shown above. Official metadata rows and copies of the same filing do not become additional economic events.

Exact extracted-document matches to official NSE attachments: **78**. Primary outcomes with all four independently sourced stock/Nifty entry/exit prices matching: **35**. Outcomes mechanically consistent with the base annual calendar circulars: **72**. Calendar circular years: 2024, 2025, 2026.

**31 existing financial fact quotations** were found exactly in retained NSE copies. This is cross-source text corroboration, not independent financial interpretation. It cannot by itself approve consolidated scope, debt definitions, original posting history or canonical underlying contracts.

The official API responds through NSE's nseindia.in domain. Initial local allow-list rejections of this official redirect are retained separately from provider failures; no access-control bypass was used. Earlier SmartAPI 403 quota problems were not retested or declared fixed.

| Company | Financial candidate versions | Consolidated | Standalone | Unresolved scope |
| --- | ---: | ---: | ---: | ---: |
| BAJEL | 35 | 0 | 35 | 0 |
| KEC | 42 | 42 | 0 | 0 |
| KPIL | 29 | 29 | 0 | 0 |
| SKIPPER | 54 | 17 | 1 | 36 |
| TRANSRAILL | 17 | 17 | 0 | 0 |

There are 146 unique company/metric/scope/period/value/unit claims; candidate-version counts preserve repeated sources and are not independent observations. Newly extracted quarterly and annual facts remain provisional. Skipper's selected financial pages are inspected beyond the former 12-page bound, up to 60 pages per retained financial presentation.

Gross debt is never silently renamed net debt; operating EBITDA excluding forex/JV is not generic reported EBITDA; standalone figures cannot fill consolidated features. Management cash-flow graphics with unresolved scope/sign are separate from statutory operating cash flow. Million-to-crore conversion is explicit in every affected fact. Prior-year columns from a later release are not backdated into earlier information sets.

## Minimum independent review still needed

Financial facts now have an independent review path that does not require approving any stock outcome. Generate `runtime/reviews/phase4-financial-review.json` with `tools.review_research fact-template --ready-only`; a named reviewer independent of extraction must check values, scope, currency/units, reporting periods and original publication evidence once per statement. `fact-submit` records exact fact bindings without enabling model training, event approval or alerts.

For market-label promotion, the remaining work is independent financial interpretation, canonical event/contract review, and calendar/corporate-action exception/completeness review. Official announcement timestamps, retained NSE copies and daily price comparisons are already attached where available. A no-action API response is not a guarantee of complete revision history or an independently validated adjusted series. Do not tick these fields automatically to force labels.

The per-statement batches below show exact sources and dependent events. Independent review needs access to those official records; if the reviewer cannot establish the original timestamp, calendar exceptions or action completeness, that check stays unresolved. No support message, licensed-data purchase or external alert has been sent.

Four separate assessments are exposed: source reliability, sourced fundamental significance, historical evidence quality and market-reaction probability. No combined confidence score is calculated. Paper informational alerts can be generated for independently verified fundamental confirmed orders above the fixed 15% order/revenue threshold. Fundamental review requires independent annual-revenue review and event identity/confirmation/publication checks, without requiring future market outcomes or a predictive model. It never verifies market labels. Their message explicitly has no validated directional probability; external delivery and predictive alerts remain disabled. No real alert has been fabricated to demonstrate this path.

The prepared event-review cohort has **35 events**, **12 shared financial-statement batches**, and **2 companies**. Within that cohort, 35 have exact NSE document matches, 35 have all official primary price legs, and 35 match the base calendar. Generated templates never approve decisions automatically; independent facts/events are counted separately.

Even approving every currently complete record would leave fewer than the unchanged **120-label** validated-track training minimum and fewer than three complete issuers. Completing existing financial contexts and increasing eligible issuer coverage is necessary for that track. Its independently validated calibration/accuracy/economic metrics remain undefined. The separate experimental track above fits small provisional samples without granting validation or delivery authority.

## Concentration, volume and small/midcap coverage

Top-two issuer share: 66.29%; effective number of companies (inverse HHI): 3.74. Only 2 issuers have complete non-stale financial contexts. Exclusions have increased concentration; retrieval diversity cannot repair missing source coverage.

88 events have 25 aligned pre-event sessions; 10 have last-session volume >=3x the preceding 20-session median; 5 have >=5x. Thresholds are fixed exploratory choices, not fitted signals. Latest-five / previous-twenty means use disjoint windows. All input sessions precede the earliest plausible announcement date.

Small/midcap coverage is a priority, but historical category is unknown for every event until dated classification and publication evidence are acquired. No present-day cap classification is substituted into historical features. [Official AMFI classification lists](https://www.amfiindia.com/otherdata/categorisation-of-stocks). Preserve ordinary-volume controls; do not select historical labels using subsequent volume.

## Missing-financial-information audit

Previous behavior sorted events with fewer than two financial dimensions last, but divided distance only by observed weights. This permitted a misleadingly small raw distance. V2 requires all four core financial dimensions and non-stale context, uses 10 fixed dimensions / total weight 13, and replaces each missing contribution with its maximum distance of 1. Raw distance remains separately inspectable. Evidence quality, time decay and company-diversified selection are explicit, unevaluated heuristics; none is predictive confidence.

| Comparator | Date | Raw distance | Penalized distance | Financial fields | Eligible financial peer |
| --- | --- | ---: | ---: | ---: | --- |
| [KPIL](https://kalpataru-projects.s3.ap-south-1.amazonaws.com/pdf-details/KPIL-NEWS&MEDIA-PDF/Nov+24/KPIL_Press+Release_13+Nov+24.pdf) | 2024-11-13 | 0.2486 | 0.3064 | 4/4 | True |
| [KPIL](https://kalpataru-projects.s3.ap-south-1.amazonaws.com/pdf-details/KPIL-NEWS&MEDIA-PDF/Dec_24/KPIL_Press+Release_6+Dec+2024.pdf) | 2024-12-06 | 0.3558 | 0.4054 | 4/4 | True |
| [KPIL](https://kalpataru-projects.s3.ap-south-1.amazonaws.com/pdf-details/KPIL-NEWS&MEDIA-PDF/June%2023/KPIL_Press_Release_25_June_24.docx.pdf) | 2024-06-25 | 0.3286 | 0.3802 | 4/4 | True |
| [KPIL](https://kalpataru-projects.s3.ap-south-1.amazonaws.com/pdf-details/KPIL-NEWS&MEDIA-PDF/July%2023/KPIL_Press_Release_11_July_2024.docx.pdf) | 2024-07-11 | 0.3864 | 0.4336 | 4/4 | True |
| [KPIL](https://kalpataru-projects.s3.ap-south-1.amazonaws.com/pdf-details/press-media-pdf/KPTL_Press%20Release_Orders-2%20Feb%2023_1.docx.pdf) | 2023-02-02 | 0.2362 | 0.5887 | 0/4 | False |

Real-record feature-deletion checks: 20; deleting each known comparator financial input never improved penalized distance or evidence weight: True. This is a diagnostic intervention on existing inputs, not new training records.

Time-decay sensitivity (no decay, 365-day and 730-day half-lives), source-level evidence components, company weights and effective sample sizes are in scorecard.json. The KEC example still draws eligible financial peers from KPIL alone: effective company sample size is 1. It cannot establish broad cross-company generalization.

## Audited extraction anomalies

| Company / document date | Classification | Amount (crore) | State / flags | Source |
| --- | --- | ---: | --- | --- |
| HGINFRA / 2022-12-29 | confirmed_order_candidate | None | raw: index_document_date_disagreement, order_amount_unknown_or_range, repeat_or_incremental_scope_requires_review | [Original](https://www.hginfra.com/_assets/org/f4b20ddc-cd49-4dc5-a5cb-a0e6a0d75694/document/5c11527b59e4f01fc43aff6240ce42eeb4495daf01b5296e475acfe8d49679dd.pdf) |
| HGINFRA / 2024-03-08 | confirmed_order_candidate | None | raw: index_document_date_disagreement, order_amount_unknown_or_range, repeat_or_incremental_scope_requires_review | [Original](https://www.hginfra.com/_assets/org/f4b20ddc-cd49-4dc5-a5cb-a0e6a0d75694/document/2072fdb41d5923426d5a93528b5b9c4f09239f4470b44d851dc13bc437b58a4c.pdf) |
| KPIL / 2026-05-20 | management_guidance | None | raw: not_a_confirmed_contract_event, stale_net_debt_including_acceptances_cr | [Original](https://kalpataru-projects.s3.ap-south-1.amazonaws.com/pdf-details/press-media-pdf/Kalpataru_Projects_eyes____30K_cr_orders_in_FY27_amid_expansion_push___Company_News_-_Business_Standard.pdf) |
| BAJEL / 2026-10-26 | confirmed_order_candidate | None | raw: order_amount_unknown_or_range | [Original](https://www.bajelprojects.com/pdf/FY-2026-27/Exchange-Intimations/IntimationunderReg30OrderTataPowerDharavifinal.pdf) |
| BAJEL / 2026-10-26 | confirmed_order_candidate | 1500.0 | provisional:  | [Original](https://www.bajelprojects.com/pdf/Disclosure-Under-Regulation-46-of-the-LODR/Disclosure-required-under-Reg-30-of-SEBI-LODR/IntimationunderReg30FinalSigned.pdf) |
| BAJEL / 2026-10-26 | confirmed_order_candidate | 1500.0 | raw: possible_duplicate | [Original](https://www.bajelprojects.com/pdf/FY-2026-27/Exchange-Intimations/IntimationunderReg30FinalSigned.pdf) |
| BAJEL / 2026-10-26 | confirmed_order_candidate | None | raw: order_amount_unknown_or_range, possible_duplicate | [Original](https://www.bajelprojects.com/pdf/Disclosure-Under-Regulation-46-of-the-LODR/Disclosure-required-under-Reg-30-of-SEBI-LODR/IntimationunderReg30OrderTataPowerDharavifinal.pdf) |

The KPIL management target no longer gets an order/revenue ratio. Bajel classification bands and open-ended amounts are not exact contract amounts. Two retained copies of the same Bajel disclosure group together; different documents are not merged merely because issuer/date/amount match. Document hash, announcement identity, provisional event identity and unresolved underlying contract identity are separate. HG date disagreements remain raw; no unsupported date correction is made. Generic archive filenames remain source labels; semantic excerpts supply context, not verified event titles.

## Real cross-company example

[KEC — Press Release - KEC International wins New T&D Orders of Rs. 1,445 Crores](https://www.kecrpg.com/media/stockExchangeMedia/PressRelease24012025.pdf) (2025-01-24).

Order/revenue: 7.256201667168825; order/backlog: 4.239028397089885; execution duration: None months. Missing values are unknown, not zero.

| Earlier company | Date | Distance | Observed Nifty-adjusted 1D return (pp) |
| --- | --- | ---: | ---: |
| [KPIL](https://kalpataru-projects.s3.ap-south-1.amazonaws.com/pdf-details/KPIL-NEWS&MEDIA-PDF/Nov+24/KPIL_Press+Release_13+Nov+24.pdf) | 2024-11-13 | 0.3064 | -0.5518 |
| [KPIL](https://kalpataru-projects.s3.ap-south-1.amazonaws.com/pdf-details/KPIL-NEWS&MEDIA-PDF/Dec_24/KPIL_Press+Release_6+Dec+2024.pdf) | 2024-12-06 | 0.4054 | 2.0333 |
| [KPIL](https://kalpataru-projects.s3.ap-south-1.amazonaws.com/pdf-details/KPIL-NEWS&MEDIA-PDF/June%2023/KPIL_Press_Release_25_June_24.docx.pdf) | 2024-06-25 | 0.3802 | -2.5371 |

Each comparator outcome precedes the subject announcement. These are provisional unadjusted comparisons, not predictions or causal explanations. See workbench.json for every financial citation, missing dimension, source hash and price leg.

### Subsequent reported business quarters for the same event

| Quarter end | Reported revenue (crore) | EBITDA (crore) | Revenue YoY | Publication/source |
| --- | ---: | ---: | ---: | --- |
| 2025-03-31 | 6872.0 | 539.0 | 11.467964314679646 | [2025-05-26](https://www.kecrpg.com/press-release/earnings/financial-performance-for-quarter-&-year-ended-31-march-2025-26-05-25) |
| 2025-06-30 | 5023.0 | 350.0 | None | [2025-07-28](https://www.kecrpg.com/press-release/earnings/financial-performance-for-quarter-ended-30-june-2025) |
| 2025-09-30 | 6092.0 | 430.0 | 19.147271660473297 | [2025-11-10](https://www.kecrpg.com/press-release/earnings/financial-performance-for-quarter-&-half-year-ended-30-september-2025-10-11-25) |
| 2025-12-31 | None | None | None | Missing extraction |

These are company-wide quarter results, not effects attributed to the contract. Growth requires an earlier original release for the same prior-year quarter; missing comparatives stay undefined. Fixed missing quarters are not replaced with a more convenient later period.

## Real point-in-time trailing-revenue example

KEC on 2026-04-08: four-quarter revenue 23336.0 crore; order/TTM revenue 10.790195406239286%. This is a provisional sum, separate from reported annual revenue.

- 2024-12-31: 5349.0 crore, published 2025-02-03 ([original](https://www.kecrpg.com/press-release/earnings/financial-performance-for-quarter-&-nine-months-ended-31-december-2024-3-feb-25)).
- 2025-03-31: 6872.0 crore, published 2025-05-26 ([original](https://www.kecrpg.com/press-release/earnings/financial-performance-for-quarter-&-year-ended-31-march-2025-26-05-25)).
- 2025-06-30: 5023.0 crore, published 2025-07-28 ([original](https://www.kecrpg.com/press-release/earnings/financial-performance-for-quarter-ended-30-june-2025)).
- 2025-09-30: 6092.0 crore, published 2025-11-10 ([original](https://www.kecrpg.com/press-release/earnings/financial-performance-for-quarter-&-half-year-ended-30-september-2025-10-11-25)).

## Evaluation

| Model | Status | OOS accuracy | ECE | Performance after costs |
| --- | --- | --- | --- | --- |
| constant_rate | blocked_eligibility | None | None | None |
| fundamental_rules | blocked_eligibility | None | None | None |
| historical_similarity | blocked_eligibility | None | None | None |
| logistic_interactions | blocked_eligibility | None | None | None |
| catboost | blocked_eligibility | None | None | None |
| lightgbm | blocked_eligibility | None | None | None |

Company-held-out validation: blocked_eligibility. The held issuer is excluded from training, calibration and retrieval; only its future test-period events can be scored. Existing 50/20/20 partition minima and both-class requirements apply to every fold. No company-held-out prediction has been evaluated while verified labels are absent.

Fundamental-only vs fundamental-plus-market-context: blocked_eligibility. Same cohort and frozen time partitions; remove rally, volume, turnover and their interactions from fundamental-only models. Retrieval and simple-ratio baselines are reported separately. Industry holdout is blocked by one industry family. Repeated walk-forward origin evaluation is not yet implemented; the current evaluator uses one purged chronological split plus company folds.

## Verification waterfall

| Stage | Remaining | Excluded here |
| --- | ---: | ---: |
| parsed_documents | 160 | 0 |
| economic_identity_date_and_amount | 89 | 71 |
| complete_aligned_outcome | 88 | 1 |
| complete_point_in_time_features | 49 | 39 |
| non_stale_context | 35 | 14 |
| liquidity | 35 | 0 |
| independent_research_verification | 0 | 35 |

45 shared company/period/basis/source financial review batches avoid repeating statement checks for each dependent event. Automated hashes, cutoffs, duplicates and explicit unit checks are mechanical checks only. Independent source publication, exchange calendar and corporate-action evidence remains required.

Additional annual candidates include Transrail consolidated revenue/EBITDA/operating cash flow and backlog including L1, and Bajel standalone revenue/margin. Original definitions are preserved; standalone and including-L1 fields do not fill incompatible mandatory features. They are not independently verified facts.

## Subsequent company business developments

Event detail now lists the first subsequent extracted financial period for each available metric and basis, alongside a pre-event reported baseline where present. These are company-level observations with citations, not contract-specific outcomes or causal attributions. Standardized quarterly revenue/EBITDA/cash-flow growth, confirmed backlog conversion and full cross-issuer coverage remain incomplete; annual amounts are not presented as quarterly growth. Business outcomes never enter decision-time features or market training labels.

`null`/`None` means not evaluated. No empty calibration plot is presented as evidence of calibration. When eligible predictions exist, the same command writes calibration.png.

## Exact blockers

- Need 120 eligible labels; have 0
- Need 3 eligible companies; have 0
- Need 20 eligible event days; have 0
- train: need 50 purged examples and both classes; have 0
- calibration: need 20 purged examples and both classes; have 0
- test: need 20 purged examples and both classes; have 0

## Leakage audit

```json
{
  "financial_fact_cutoff_violations": 0,
  "comparator_outcome_cutoff_violations": 0,
  "pre_event_price_cutoff_violations": 0,
  "entry_day_cutoff_violations": 0,
  "artifact_integrity_violations": 0,
  "ttm_financial_cutoff_violations": 0,
  "ttm_stale_context_violations": 0,
  "quarterly_business_outcome_period_violations": 0,
  "independent_historical_availability_verified": false
}
```

Mechanical cutoff checks cannot verify the historical truth of a publisher date.

## Remaining limitations

- Independently research-reviewed events: 0; other calculated outcomes remain provisional.
- Original publication availability and canonical identity require independent review.
- Corporate-action adjustment and session-calendar review are incomplete.
- Contemporaneous financial context is incomplete across issuers; debt definitions differ and are preserved in cited facts.
- Strict minimum: 120 eligible labels, 3 eligible companies, 20 event days, purged 50/20/20 train/calibration/test minima with both classes.
- Issuer archives are incomplete and not exchange-wide censuses; 1,000 priority candidates is a target, not an achieved count.
- Outcome protocol v2 adds entry-session return and uses 5/20/60 actual holding sessions. Compatibility key 1D explicitly means entry open to next-session close (2 sessions). Older protocols must not be pooled. Intraday dissemination delays are not modeled.
- Returns use unadjusted SmartAPI daily records. Splits, bonuses, dividends and demergers can distort them; all labels remain provisional.
- Nifty 50 remains the primary label benchmark. Separate Nifty Infra comparisons are provisional broad-sector proxies. The old pilot averaged market/sector returns; protocols must not be pooled.
- Observed reactions do not identify causal impact; overlapping news, earnings, market conditions and survivorship/selection bias remain.
- Grounded extraction is narrow and can miss or misclassify mixed orders, ranges, conditions and duration. Independent reviewer approval is not automated.
- Net debt including acceptances (KEC) and reported net debt (KPIL) differ; cross-company health comparisons are approximate and explicitly cited.
- No assumed company-wide margin is applied to a contract. Cash-flow and contract profitability verification remain incomplete.
- No validated reaction probability, predictive accuracy, calibration curve or strategy performance is available. Cost figures attached to outcomes are mechanical long-only scenarios, not backtested model returns.
- Complete mandatory financial contexts remain concentrated in KEC/KPIL. Skipper, Bajel and Transrail candidates add sourced financial knowledge but do not resolve every mandatory definition. Standalone debt, gross debt, unresolved scope and including-L1 backlog cannot fill incompatible consolidated/net-debt/excluding-L1 features. Power Mech and NCC financial coverage is still missing.
- The generic pretrained encoder and prototype labels have not been financially validated. Its historical training-corpus cutoff is not independently certified; semantic assistance does not establish point-in-time model availability.
- Only a subset of configured archives and available periods was acquired. A disclosed small official-PDF supplement is not an exhaustive or representative historical sample. No dedicated BSE historical adapter was added.
- Public documents are collected for personal research; crawler policies are honored. Operational usage, redistribution and provider licensing require confirmation.
- Historical small/midcap classification has not been acquired; current volume context does not establish market-cap coverage or predictive value.
- Repeated walk-forward origins and estimated market-model abnormal returns remain unimplemented. Separate sector comparisons do not establish validated sector-adjusted training performance.
- Fixed next-four-quarter outcomes and sourced YoY comparisons are available where original reports exist; broad quarterly coverage, statutory cash flow, working capital and contract-specific backlog conversion remain incomplete. Company results are not causal contract labels.
- Paper informational research alerts are implemented but no real event has been independently approved to generate one. External delivery and predictive alerts remain disabled.
- Daily next-session outcomes can miss the immediate response to intraday announcements. Actual NSE dissemination evidence is exposed where corroborated; no intraday execution claim is made.

## Reproduction

See `docs/FUNDAMENTAL_RESEARCH.md`. Source/price manifests and implementation hashes are in scorecard.json. Current generated outputs replace prior current outputs; immutable database source versions and snapshots remain.
