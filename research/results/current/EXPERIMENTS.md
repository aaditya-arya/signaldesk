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
