# Historical Learning and Financial Intelligence - reproducible pilot

Research date: 9 December 2026. This is a retrospective, single-issuer evidence pilot. It is not a validated forecasting or trading system.

Run: `92f1bbb3f67301ebed5cfa246a496853337fe3967ad6f354e666373c97f5d847`
Build: `cb8773810b8c8cfdb89a749cd8d86596468a1d02c4f179b193f1caae0b20c3ee`

**Result: 18 real filing candidates, 0 eligible training labels, no deployed predictions.**

## Requested scorecard

Financial fundamentals provide the explanatory inputs. Price records supply observed market outcomes and the requested recent-rally context; no candlestick-pattern strategy is implemented. Software tests do not establish predictive accuracy.

| Metric | Current result |
| --- | --- |
| Total historical announcements collected | 18 |
| Total unique corporate events | 0 verified; 18 provisional groups (17 usable documents) |
| Total verified financial facts | 0 (16 extracted candidates) |
| Total completed training labels | 0 |
| Earliest historical event date | 2025-01-03 (issuer index date) |
| Latest historical event date | 2025-12-15 (issuer index date; usable PDFs end 2025-12-12) |
| Companies / industries | 1 / 1 (KEC / infrastructure EPC) |
| Successfully matched historical events | 0 verified comparable matches; 17 provisional filing-to-price outcomes |
| Out-of-sample prediction accuracy | Unavailable: no fitted model or test predictions |
| Calibration error (ECE / Brier score) | Unavailable: no out-of-sample probabilities |
| Performance after estimated trading costs | Unavailable: no evaluated model trades |

Index dates are issuer assertions. December index date is 15 Dec 2025 while its PDF says 12 Dec. The mismatched 2026 PDF is excluded from usable-document coverage.
 These counts describe the frozen historical pilot. Separate live feed source records and raw archive-index metadata are not added to its curated event count.

Fresh historical acquisition was blocked: the v1 candle request returned HTTP 403; an attempt using the documented v2 host also returned HTTP 403, but its failing request stage was not retained. This run uses the real previously retained SmartAPI cache. No fresh candle acquisition is claimed.

## Database and source coverage

| Item | Count |
| --- | ---: |
| artifacts | 33 |
| companies | 1 |
| distinct_price_bars | 1485 |
| events | 18 |
| facts | 16 |
| meta | 1 |
| prices | 1485 |
| receipts | 34 |
| source_bytes | 20054976 |
| sources | 34 |

The pilot selects all order-win candidates dated in calendar 2025 from one captured issuer exchange-submission archive. It does not establish exchange-wide completeness, cancellations coverage or a representative small/mid-cap universe.

## Real filing-to-outcome trace

Example: archive record 385, Press Release - KEC International wins New T&D Orders of Rs. 1,445 Crores.
Official PDF: https://www.kecrpg.com/media/stockExchangeMedia/PressRelease24012025.pdf
PDF SHA-256: `e023a1ed866cb36f0e4f055bee1636a0a644827613a959b77b79c49da9691d65`.
The issuer and NSE copies of this January filing have identical bytes. The filename's time is not treated as verified dissemination time.

- annual_ebitda_margin_pct: 6.1 (consolidated); period 2024-03-31; dated source available conservatively after 2024-05-07T23:59:59.999999+05:30; actually collected 2026-12-09T08:09:48.850830+00:00; source https://www.kecrpg.com/press-release/earnings/financial-performance-for-quarter-&-year-ended-31-march-2024.
- annual_revenue_cr: 19914.0 (consolidated); period 2024-03-31; dated source available conservatively after 2024-05-07T23:59:59.999999+05:30; actually collected 2026-12-09T08:09:48.850830+00:00; source https://www.kecrpg.com/press-release/earnings/financial-performance-for-quarter-&-year-ended-31-march-2024.
- net_debt_including_acceptances_cr: 5265.0 (consolidated); period 2024-09-30; dated source available conservatively after 2024-11-04T23:59:59.999999+05:30; actually collected 2026-12-09T08:09:49.766725+00:00; source https://www.kecrpg.com/press-release/earnings/financial-performance-for-quarter-&-half-year-ended-30-september-2024_5_Nov_24.
- order_book_excluding_L1_cr: 34088.0 (consolidated); period 2024-09-30; dated source available conservatively after 2024-11-04T23:59:59.999999+05:30; actually collected 2026-12-09T08:09:49.766725+00:00; source https://www.kecrpg.com/press-release/earnings/financial-performance-for-quarter-&-half-year-ended-30-september-2024_5_Nov_24.

Materiality: 7.2562%. Pre-announcement 20-session rally: -25.4763%. No pricing-in conclusion is inferred from the rally.

| Horizon | Entry | Exit | Stock return % | Excess return pp | State |
| --- | --- | --- | ---: | ---: | --- |
| 1D | 2025-01-27 | 2025-01-28 | -7.3807 | -6.8780 | provisional_unadjusted |
| 20D | 2025-01-27 | 2025-02-21 | -9.7912 | -8.2811 | provisional_unadjusted |
| 5D | 2025-01-27 | 2025-02-01 | -1.3544 | -2.8386 | provisional_unadjusted |
| 60D | 2025-01-27 | 2025-04-28 | -13.5561 | -19.9656 | provisional_unadjusted |

Excess = stock return - (market return + sector return) / 2. Entry is the first benchmark-session open strictly after the conservative end of the issuer/PDF date. 1D exits at the close of the next session after entry, matching the existing paper pipeline's session-offset convention; it is not a same-day close reaction. Only daily horizons are available here. Daily open execution, calendar completeness, adjustments and original posting time remain assumptions or unresolved gates.

## Independent price spot checks

26/26 requested OHLC/stock-volume fields match official NSE reports for 27 and 28 January 2025. See market-cross-checks.csv and the retained official reports. This spot check does not validate every price, calendar session or corporate action. Index volume is omitted: the broker reports zero whereas exchange reports provide traded volume.

## Leakage audit

Mechanical status: **pass**. Detected violations: 0.

- financial_publication_cutoffs: 72 checks.
- pre_event_price_cutoffs: 18 checks.
- entry_after_conservative_publication: 68 checks.
- retrieval_outcome_availability: 75 checks.
- source_artifact_sha256_integrity: 33 checks.

Passing timestamp checks does not verify original posting times, financial meaning, source completeness, corporate actions or revision history. These remain eligibility gates.

Public-time reconstruction and actual acquisition time remain distinct. The live learner's availability gates were not weakened. Retrospective records never enter operational training tables.

## Evaluation and confidence

| Candidate | State | Test predictions | Brier score |
| --- | --- | ---: | --- |
| logistic_interactions | not_fitted | 0 | undefined |
| catboost | not_fitted | 0 | undefined |
| lightgbm | not_fitted | 0 | undefined |

No classifier was fitted on the quarantined pilot. Calibration and confidence-threshold plots explicitly show that there are no eligible out-of-sample predictions; they contain no fabricated performance points. Accuracy, average strategy gains/losses, drawdown and calibrated confidence are undefined. No 1,000-event evaluation is claimed.

The evaluator implements chronological 60/20/20 event-day partitions, cross-boundary outcome purging, explicit financial interactions, separate probability calibration, constant-rate and historical-retrieval comparisons, confidence coverage/accuracy with Wilson intervals, and a simplified daily mark-to-market long-only portfolio with non-overlapping capital and 20/50/100 bps cost scenarios. Logistic fitting uses the existing Python baseline. CatBoost and LightGBM are optional dependency adapters; they were not installed, fitted or evaluated in this run. There is no completed rule-baseline comparison or production model-promotion workflow.

Thresholds are fixed in the protocol and are not tuned on test results. A fitted candidate would still need independent validation and prospective paper results. Future test-set reuse and multiple comparisons need a fresh untouched evaluation period.

## Blocking reasons

- Need 120 eligible labels; have 0
- Need 3 eligible companies; have 0
- Need 20 eligible event days; have 0
- train: need 50 purged examples and both classes; have 0
- calibration: need 20 purged examples and both classes; have 0
- test: need 20 purged examples and both classes; have 0

## Data quality exclusions

| Reason | Events |
| --- | ---: |
| adjustments_unverified | 18 |
| archive_pdf_date_disagreement | 2 |
| calendar_not_independently_verified | 18 |
| canonical_identity_not_independently_verified | 18 |
| financial_review_not_independent | 18 |
| liquidity_gate_failed_or_unknown | 1 |
| missing_pre_event_sessions | 1 |
| pdf_amount_mismatch | 1 |
| publication_time_not_exchange_verified | 18 |

Specific source problems are listed in events.csv and snapshots.json. The 14 October 2025 archive link named PressRelease.pdf currently serves a 24 October 2026 announcement for a different amount; its reactions are withheld. The December archive date is 15 December while the PDF is dated 12 December; both dates are retained and the later date drives provisional entry. Missing pre-event history is left missing.

## Unresolved limitations

- Single current-survivor issuer, one selected year and order wins only; not a representative cross-company event sample
- Issuer asserted dates and current CMS history do not independently establish historical dissemination; discrepancies are flagged
- Financial template extraction has not received independent accounting/semantic review; missing/stale facts are excluded
- Prices are real cached SmartAPI observations but adjustments, revisions and corporate-action coverage are unverified
- Benchmark cached sessions are not an independently audited exchange calendar; daily-open execution and daily-close drawdown are approximations
- Other news and overlapping order batches can confound event reactions; causal news attribution is not established
- Archive selection and cross-exchange canonicalization need independent completeness review; generic filenames may have been overwritten
- Liquidity uses close-times-volume as a turnover proxy; market impact, spread, borrow constraints and intraday fills are not modeled
- No prospective validation, calibrated confidence, model deployment or external alert delivery is claimed
- The acquisition/parser adapter currently covers KEC only. Historical retrieval supports multiple company identifiers, but this pilot does not demonstrate cross-company memory.
- No FinBERT/LLM semantic engine, OCR, independent review-promotion workflow or automatic corporate-action/calendar verification has been built in this step. Order-batch amounts may aggregate multiple contracts; duration, taxes, JV shares and contract economics remain missing.
- Financial values are rounded issuer press-release figures, not reconstructed audited statement line items. Debt means net debt including acceptances, not gross debt or debt/equity; backlog/revenue is not independently verified execution capacity.
- Source versioning preserves what was downloaded today. It cannot recover historical versions that the issuer has already replaced or prove that archived financial pages were never revised.
- Read-only research APIs and the CLI expose evidence; there is no research frontend update or live alert delivery.

## Reproduce offline

From the repository root, with the retained research database:

```powershell
.\.venv\Scripts\python.exe -m tools.historical_backfill build
.\.venv\Scripts\python.exe -m tools.evaluate_historical
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The report pins manifest, protocol, source and implementation hashes. Re-running on the frozen database is network-free. The dataset contains broker data and stays local under runtime; public source availability and fresh HTML hashes can change. See docs/HISTORICAL_RESEARCH.md for acquisition, database backup and environment setup.
