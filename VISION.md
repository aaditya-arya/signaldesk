# Historical bootstrap and live workflow ? 18 December 2026

Volume Shockers must remain populated from the latest completed official session when markets are closed. The active workflow now uses market-wide Bhavcopy rankings, equivalent-time intraday volume, persistent candle coverage and source-cached issuer research. Historical replay and current live observations must be visibly distinct; replay can never generate external notifications. Right-side sustained rises allow controlled pullbacks and tapering volume, without asserting institutional ownership. Direction, materiality, novelty and evidence quality remain separate. See docs/VOLUME_SHOCKERS.md for active rules and actual coverage limitations; the initial implementation notes below are historical context, not the current intraday algorithm.

# SignalDesk product vision

## Phase 3 · Continuous financial intelligence

- Maintain a sourced timeline from the first notice through confirmation, execution, cancellation or resolution. Give exact tender or package references precedence over headline similarity. Keep an L1 bid awaiting an award until a subsequent filing establishes that award.
- Track personal positions and investment theses manually. Prioritize material developments for active positions and tracked catalysts while reserving processing time for fresh market-wide news. Measure publication, acquisition, assessment and delivery separately. Aim for a five-to-ten-minute alert where source access and evidence permit.
- Treat the catalyst score as an explainable research priority. Store financial direction, source confidence and lifecycle status separately. Preserve original thesis text, supporting evidence, risks and revisions across exits and restarts.
- Reuse dated company financials, confirmed upcoming events and source-backed historical precedents. Missing returns or missing corporate-action checks stay visible. Add targeted backfill where live cases reveal gaps.
- Use the existing dashboard, workers and Telegram bot. Private monitoring commands affect research preferences only. Automated trading, broker order execution and unvalidated probabilities remain disabled.

## Market-wide live research universe — 14 December 2026

- Research is event-driven: monitor the broad market cheaply, then acquire/reuse deeper company information when significant news, earnings or another business development warrants it. Do not build a complete financial dossier for every directory company before screening news.
- Remove fixed order/revenue percentages from notification eligibility. Order size, backlog, execution period and source-disclosed contract margins are contextual features. Do not infer a contract margin from the issuer's company-wide margin. Profit calculations without established inputs must be labelled scenarios.
- Keep verified source facts, conditional economic interpretation and speculative hypotheses separate. Supported informational alerts can precede deep research; follow-ups need new evidence rather than a model's rewording. No generic blocked-research messages, technical tips, administrative noise or duplicate alerts.
- Operational targets: all identified eligible companies monitored; original publication times verified where available; acquisition under 60 seconds where permitted; straightforward initial analysis under 90 seconds; deep research under five minutes where feasible; zero duplicate alerts and unsupported factual claims; visible source failures with recovery; retrospective measurement of missed important news. These are targets, not measured achievements or guarantees.
- Acquire only relevant, sourced financial context: market cap/enterprise value; revenue/EBITDA/PAT; margins; debt/cash/interest; valuation; products/segments/geography; contract economics; restructuring savings/cash burn/lost revenue; and real volume/benchmark-adjusted outcomes. Missing inputs remain explicit and do not automatically invalidate a supported qualitative direction.

- Cover listed Indian businesses from approximately INR 1,000 crore total market capitalization through the largest companies, including Reliance and TCS, across accessible NSE and BSE sources. Do not restrict live intelligence to the original 12-company infrastructure study. Market capitalization is a coverage criterion, not an order-value threshold or a financial-impact score.
- Establish market-cap coverage using dated, sourced total capitalization or compatible price/share-count evidence. Until that data exists, report the qualifying-company count as unknown; directory membership is not proof of complete coverage above the threshold. Avoid excluding companies merely because their market cap has not been acquired.
- Keep company identity coverage, news acquisition coverage, financial/business knowledge and eligible learning records separately measured. A 5,514-company identity directory does not mean 5,514 companies are continuously researched or financially understood.
- Qualifying informational and fundamental Telegram delivery is authorized for ongoing local operation. Preserve source checks and selective importance gates; unvalidated predictive probabilities and trading remain disabled. Exact earnings magnitude and historical-comparable availability are not universal prerequisites for a supported qualitative research alert.

## Real-market intelligence evaluation — 12 December 2026

- Judge the product on sourced financial understanding, affected-company discovery, useful conditional conclusions, historical comparisons and actual subsequent outcomes. Use varied real catalysts, including closures, refinancing, earnings, acquisitions, competition, commodity prices and policies; do not restrict learning to orders or judge fundamental correctness by a later stock rally.
- Ten real cases were evaluated in stopped-service, offline historical replay. Assessments froze before fresh broker returns were revealed. This is not prospective validation: publication archives and pretrained-model hindsight remain limitations. See [REAL_MARKET_TEST.md](research/results/current/REAL_MARKET_TEST.md).
- Unknown earnings magnitude does not automatically invalidate a supported conditional direction. Keep facts, assumptions and counterarguments distinct; a segment-wide loss does not prove every exited location was loss-making, and scheduled debt redemption does not prove net debt or interest expense fell.
- The new general experimental catalog preserves multiple event categories, period-aware financial context and actual return provenance without requiring an order/revenue ratio. It remains separate from the preserved 40-event experiment and independently verified training. No prediction authority or automatic verified promotion was added.
- Fix the demonstrated bottlenecks after this diagnostic evaluation: unread scanned tables, incomplete business exposure, invalid model citations, excessive extraction/classification work and generic blocked previews. Do not launch another broad dashboard or architecture phase.

## Operational completion check — 12 December 2026

- The intended experience centers on important news, sourced business intelligence, historical memory and measured learning. Complete that existing cycle before expanding product scope. See [OPERATIONAL_COMPLETION.md](research/results/current/OPERATIONAL_COMPLETION.md).
- Current acceptance remains **NOT READY — CRITICAL BLOCKERS REMAIN**. Actual runtime checks repaired the blank drawer and distinguished provider failures from invalid evidence. A fresh RailTel case reached a supported qualitative conclusion after correction, but no selected case earned a Level 2 alert. Indirect discovery and a genuine matured outcome remain unproven.
- Original audit artifacts were recovered with matching hashes. Three old remediation holdouts were synthetic fixtures and must not count as real unseen-news validation. Preserve the originals and the explicit correction to their interpretation.
- Stop the whole engine when the user requests it. Restart authorization does not authorize Telegram messages; external delivery needs approval of a specific eligible alert. Experimental observations never become independently verified labels automatically.

## V1 Release Candidate - 12 December 2026

- **Scope Freeze & Release Status:** SignalDesk is frozen at **V1 Release Candidate** for informational paper research (see `RELEASE_READINESS.md`). No UI redesign, Groww-like expansion, predictive probabilities (`market_reaction_probability: null`), `level3`, or `real_trading` are authorized.
- **Release-Critical Improvements Delivered:** Added current 2026 SEBI Integrated Filing iXBRL parsing (`acquire_nse_financials()` + Ind-AS segments), automatic on-demand company knowledge accumulation & cache reuse (`acquire_company_knowledge()`), non-hardcoded cross-exchange product discovery (`discover_by_product_terms()`), indirect specificity filtering (`Case 12` `VISL` eliminated -> `JSL` cleanly matched), fresh queue prioritization ahead of historical maintenance, per-request `invalid_response` skipping, and call-budget protection for `bi.analyze()`.
- **Honest V1 Limitations & Pending Sign-Off:** BSE announcements return `HTTP 403 Forbidden` without bypass (explicit V1 limitation); final independent re-audit across quota-deferred cases (`07, 09, 13, 18, 19, H3`) awaits fresh free-tier quota windows.

## Independent audit remediation - 12 December 2026

- Completed structural remediation against [INDEPENDENT_ACCEPTANCE_AUDIT.md](INDEPENDENT_ACCEPTANCE_AUDIT.md) without expanding scope, adding dashboards/trading UI, or altering live port 3000 / external delivery controls. Read [AUDIT_REMEDIATION.md](AUDIT_REMEDIATION.md).
- Unlocked `Hypothesis.materiality` from `Literal['undetermined']` with explicit `materiality_basis`; removed the NSE/BSE non-order Level 2 delivery dead-end; lowered the `highly_selective` order threshold from `20%` to `15%`; fixed pre-screen false drops (`investigate` / `investigate_uncertain` queue priority preemption); hardened `news_importance.assess()` rules (`operational_restriction`, `minor_monetary_penalty`, `repeat_clarification`, `insolvency_or_debt_event`); replaced hardcoded Telegram/UI historical placeholders; and fixed `app_schema_valid` router telemetry persistence.
- Extended `resolve_identity()` across both NSE and BSE plus `964` official NSE rename/symbol-change aliases (`symbolchange.csv` / `namechange.csv`); added cached on-demand official NSE XBRL consolidated financial acquisition (`acquire_nse_financials()`); restored English PIB feed timestamp parsing (`40/40` valid vs `46/46` quarantined) while keeping `api.bseindia.com` `HTTP 403` access restrictions unbypassed; and separated missing market data acquisition from genuine future-session waits while enabling clearly labeled isolated Tier C replay cohorts (`40 -> 41`, `0` verified promotions).
- V1 is **not** declared complete pending independent re-audit. Unvalidated predictive probabilities (`market_reaction_probability: null`), `level3`, and real trading remain strictly disabled.

## V1 scope freeze and useful financial intelligence - 11 December 2026

- Complete the existing news → affected companies → financial significance → historical comparison → evidence/importance gate → selective Telegram → future observation cycle. V1 is daily-use paper research, not a validated stock predictor or an institutional financial terminal.
- Freeze directory, basic market/calendar, interface, animations and operating controls. Do not add portfolio management, advanced charts, technical indicators, comprehensive financial-statement pages or additional dashboards. Further changes should fix core research failures and improve useful output.
- Investigations must resolve critique with bounded research or retain narrower supported conclusions. Prioritize fresh material developments; reuse checked sources and company facts. Do not repeatedly regenerate unsupported claims, lower eligibility or use an arbitrary minimum dataset size to block exploratory learning.
- Make each development's phase, blocker and measured elapsed time visible. ETA ranges require relevant measured job timings; queued/provider-blocked work has no promised completion time. Critique-flagged means unsupported evidence/assumptions, not a negative stock prediction.
- Keep corporate identity, transaction status and financial scope explicit. Proposed CCPS investment is not completed ownership; distribution is not production; a target's losses are not the parent's losses. Expose missing parent materiality rather than assume liquidity, margins or earnings benefits.
- Preserve TMPV/JLR as an indirect-exposure research requirement, never a predetermined positive conclusion. Distinguish expanding business knowledge, accumulated historical memory and validated predictive learning.
- Retain suppressed/abstained cases and timestamped revisions to reduce selection bias. Freeze research before future outcomes, preserve original experiments, and keep independent labels distinct from automatically reviewed hypotheses. A missing prediction probability must not block an otherwise well-supported fundamental alert.
- Preserve highly selective Telegram gating. A reviewed hypothesis is not automatically important enough to notify. Keep probabilities and trading disabled until separate validation/authorization. See `research/results/current/V1_STATUS.md` and `docs/V1.md` for the actual demonstration and remaining blockers.

## 11 December 2026 - Market-wide workspace and honest operational visibility

- Keep a broad official security directory separate from quote, news, financial-knowledge and historical-learning coverage. The initial EPC cohort must not restrict company discovery. Match exact issuer identities and group current dual listings by ISIN; do not invent historical rename/demerger continuity.
- Present Market, Stocks in News, Calendar, Companies, Screener and Intelligence as the primary experience. Keep diagnostics and research tools under Advanced. Connect each number to its actual processing stage, with interactive evidence and updated counts. Color, motion and readability serve understanding rather than fabricated progress.
- Run deterministic document/market/calendar work independently of LLM success. Keep bounded deep research and qualification out of the fast path. Measure useful outcomes and latency; more completed jobs are not automatically better intelligence.
- Separate abstentions, critique-flagged hypotheses, pending critique, reviewed provisional hypotheses and alert eligibility. Preserve critique and essential missing inputs alongside the hypothesis. Never replace the historical learner with an LLM explanation.
- Use provider timestamps and actual observations for market views. Identify sampled quote coverage, missing volume baselines and incomplete corporate calendars. No invented price series, volume shocks, financial facts, market-cap classes or predictions.
- Offer explicit desktop Start/Stop controls; opening the controller must not start the engine. Respect the latest user shutdown request. The current implementation and limitations are in `research/results/current/PRODUCT_STATUS.md`.

## 11 December 2026 - Selective intelligence and notification correction

SignalDesk is a selective financial intelligence screener, not a corporate-announcement forwarding service. Official provenance, economic novelty and financial importance are separate judgments. Preserve every incoming source, duplicate, rejection, deferment and abstention; never train only on alerted events.

- Assign separate suppress, digest, investigate or deliver decisions. Highly selective is the default; balanced and broad research preferences never weaken evidence or predictive validation. Zero alerts is acceptable. Unknown significance never qualifies automatically.
- Distinguish unchanged resubmissions and clarifications from new results, incremental acquisitions from group transfers/completion notices, fines from operational restrictions, and similarly named listed issuers. Compare original versions where available. A minority buyout is not necessarily economically neutral just because its targets were subsidiaries.
- Assess event-specific economics: relative order size and duration, acquisition consideration/earnings, actual results changes, regulatory severity, policy transmission, debt, margins and cash flow. A small absolute order can matter greatly to a small company. Ratios are descriptive financial context, not market probabilities or universal importance scores.
- Evaluate all eight supplied Gemini/Gemma candidates with bounded, task-specific quality checks. Retest transient failures after cooldown. Route using complexity, observed diagnostic quality, token capacity, health and local remaining capacity. Valid JSON alone is insufficient. Focused economic reasoning and financial critique require separate qualification.
- Distinguish local safety budgets from provider quota responses and temporary service failures. Make margins configurable up to declared provider limits. Count failed submitted requests conservatively, expose unresolved reservations and never present local accounting as a shared-project balance. No billing activation or restriction bypass.
- Use escaped Telegram HTML, clear issuer/ticker, complete event-specific summaries, fundamental direction, IST publication time, supported financial figures, risks and official links. Omit boilerplate, repetitive unavailable fields and invented confidence. Retrospective previews are not new alerts.
- Re-evaluate the eight actual noisy alerts with source evidence and retained reasons. Preserve the 35/40-event studies, immutable prospective assessments and independent validation. Predictive alerts and trading remain disabled.

The attachment requests running acquisition with Level 1 paused. On receipt, all services were already stopped by the preceding shutdown request. Changes and bounded probes proceed without starting servers; the runtime restart preference was requested separately. See `research/results/current/INTELLIGENCE_CORRECTION.md` and `ALERT_REVIEW.md`.

## 11 December 2026 - Operational paper research and freshness

Treat the completed runtime cases as the first successful intelligence prototype, not predictive validation. Avoid another major architecture phase; check other agents' changes at a practical, shallow level and concentrate on a bounded operational paper path.

- Replace dependence on coding-agent search with permitted runtime source interfaces, starting with official exchange, government, regulator and issuer indexes/feeds. State when broad search, unfamiliar-company discovery or a particular source is unavailable. Never bypass restrictions or invent search results.
- When a critique or dated financial input exposes stale/missing information, actively seek a newer disclosure published before the event cutoff. Keep reporting period, filing/publication time and current collection time separate. A newer document does not prove that its financial metric is newer or relevant.
- Preserve ICICI's standalone domestic loan-book denominator; do not describe it as total asset share. Separate manufacturing location, actual regulated components, subsidiary activity, parent revenue geography and the US rule's geographic reach. Test anticipation and incremental information.
- Keep sourced hypotheses, fundamental significance, financial materiality, historical comparisons and market probabilities distinct. The LLM must not replace the learner. Track negative reactions and unsuccessful or abstained hypotheses as well as positive outcomes, without selecting examples by subsequent price moves.
- Prepare evidence-backed local paper previews with sources, affected companies, assumptions, counterevidence, financial unknowns, historical evidence and retain/observe/abstain reasons. No invented confidence or externally delivered predictions.
- Persist immutable pre-outcome hypotheses for future prospective runs, resumable jobs, deduplication and outcome tasks. Historical reconstructions must never be relabeled as forecasts timestamped before already-known outcomes.
- The next independent quality milestone is at least 20 unfamiliar real developments across several mechanisms, with reference assessments frozen before execution and independent review where available. Do not report this evaluation as completed until it has actually run.
- Keep the existing 35-event experiment, negative results and independent verification gates. Free API use only; servers, continuous collectors, Telegram delivery and trading remain off until explicitly requested.

This is the durable record of the user's product direction. Append substantive future instructions with their date. Keep proposed capabilities distinct from implemented and validated capabilities. The current implementation status belongs in the research reports and handoff.

**Product identity:** SignalDesk is a financial intelligence system for understanding how real-world developments affect listed businesses, remembering comparable situations and learning from their consequences. Order announcements are the initial research case, not the boundary of the product.

## 9 December 2026 — Historical Learning and Financial Intelligence

Prioritize data quality and scientific validity over frontend polish or feature count. Build a historical backfill rather than waiting years for live announcements.

The system should combine complementary engines:

1. **Semantic intelligence:** understand the event; distinguish confirmed orders from MoUs and L1 status; identify risks; extract financial facts with source evidence.
2. **Historical intelligence:** remember comparable announcements across companies and retrieve their actual subsequent market reactions. Comparability must use only information and outcomes available before the subject decision.
3. **Industry and financial intelligence:** relate order size to contemporaneous revenue, debt, margins, prior order book, capacity, industry conditions and competitors.
4. **Prediction and confidence:** compare explicit-interaction logistic models with nonlinear candidates such as CatBoost and LightGBM, then calibrate and evaluate them on chronological unseen events. No single model is expected to do all these jobs.
5. **Alert or abstain:** evidence and validation determine whether an event deserves a paper alert. External delivery remains disabled until separately enabled.

The user's four hypothetical 50% order/revenue scenarios illustrate interactions, not deterministic labels or training data:

| Order/revenue | Debt | Recent rally | Hypothetical interpretation |
| --- | --- | --- | --- |
| 50% | Low | None | Strong positive |
| 50% | High | None | Moderate positive |
| 50% | Low | +40% | Possibly priced in |
| 50% | High | +40% | Possibly negative |

These examples must never be inserted as real observations, used to fabricate performance, or treated as proof that a rally establishes pricing-in. Observed outcomes determine labels.

### Historical reconstruction

- A 2022 event must use financials publicly available in 2022, never 2026 financials or later restatements silently substituted for original releases.
- Preserve both historical public-availability time and actual collection/reconstruction time. Backfilled research must not pretend the system observed an event live.
- Retain official announcements, financial evidence, source dates/times and hashes. Missing facts and uncertain timing require explicit flags or exclusion.
- Demonstrate a complete pipeline using real historical announcements and real market data.

### Scientific evaluation

- Use chronological train/calibration/test partitions, purging and information-availability checks; prevent duplicate events and overlapping outcomes from contaminating evaluation.
- Compare rules, historical retrieval, logistic models and nonlinear candidates when data permits.
- Evaluate accuracy and coverage as confidence thresholds rise. Confidence scores must come from actual out-of-sample models/calibration, not invented heuristics.
- Report average gains and losses, transaction-cost sensitivity, liquidity, drawdown and benchmark-adjusted outcomes. Directional accuracy alone is insufficient.
- Produce reproducible evaluation outputs, database statistics, leakage checks, calibration plots and detailed unresolved limitations.
- Never fabricate training records, metrics, confidence scores or completed functionality. If evidence or sample size prevents an evaluation, report that result explicitly.

### Working policy

Prioritize research over frontend polish. Use bounded read-only acquisition for backfills and keep alerts and trading in paper mode. Do not start or restart any SignalDesk server without a new explicit user request. Offline builds and tests do not authorize a listener. No visual redesign is requested.

## 9 December 2026 - Fundamental focus and required scorecard

The user clarified that financial/fundamental analysis is the focus and asked why candles were being collected. Treat daily price records as the evidence for subsequent market-reaction labels, benchmark adjustment, evaluation and the previously requested recent-rally context. Do not infer a request for candlestick-pattern strategies. A completed software test is separate from a completed predictive evaluation.

Keep these metrics prominent in the research report and machine-readable outputs:

- Total announcements collected, with the dataset scope stated.
- Total unique corporate events, separating provisional groups from verified identities.
- Total verified financial facts, separately from extracted candidates.
- Total completed training labels, separately from provisional reaction calculations.
- Earliest and latest historical event dates, preserving source-date disagreements.
- Companies and industries covered.
- Successfully matched historical events, distinguishing verified comparables from price matches.
- Out-of-sample prediction accuracy.
- Calibration error.
- Performance after estimated trading costs.

Unavailable evaluation metrics must remain undefined, never presented as zero performance. Keep historical research counts separate from live unverified feed-source records, and do not count retained raw index metadata as curated events.

## 9 December 2026 - Multi-company fundamental intelligence demonstration

Demonstrate predictive value as soon as eligible evidence permits; avoid expanding infrastructure without a concrete research need. Daily prices support outcome measurement and benchmark adjustment, never candlestick-pattern screening.

1. Diagnose SmartAPI failures with exact stage, endpoint, sanitized response and authentication state. Acquire prices afresh through permitted sources; explicitly identify offline reuse. Preserve source responses and never fabricate prices.
2. Expand toward 10–15 transmission, power infrastructure and EPC issuers and five available historical years. Initial candidates include KEC, KPIL, Skipper, Techno Electric, Bajel and Transrail. Aim for 1,000 candidates, subject to real availability, listing history and source access. Broader EPC companies are contextual comparators, not automatically direct peers.
3. Extract event meaning, confirmation/conditions/repetition, amount, duration and supporting spans. Compare orders with contemporaneous revenue, backlog, historical order frequency/size and industry orders. Include profitability, debt and cash flow when sourced. Unknowns remain unknown. Company margins are not contract margins; earnings effects are explicitly labeled scenarios.
4. Retrieve historical cross-company events using semantics, segment, financial materiality, duration, economics, health and conditions. Show sources, similarity explanations, missing dimensions and observed reactions. Require comparator outcomes to precede the subject announcement.
5. Maintain raw, provisional, research-verified and operationally verified states. Provisional exploratory analysis is allowed and conspicuously labeled. Independent review with citations and batch exclusion resolution must precede promotion; research status alone never authorizes operations.
6. Once enough eligible labels exist, compare constant-rate, fundamental rules, historical memory, interaction logistic, CatBoost and LightGBM. Use chronological purged partitions, independent calibration and untouched tests. Report accuracy, calibration, coverage, uncertainty and costs. Never loosen standards to force fitting.
7. Separate estimated fundamental significance from historically supported market-reaction probability. Positive economics can accompany negative returns. Do not attribute a fall to an announcement without causal evidence.
8. Show real counts, evidence, financial context, cross-company matches, outcomes, model results and prioritized blockers in the existing localhost application. Consolidate redundant generated reports while preserving frozen evidence and reproducibility. Keep all external delivery and trading disabled.

The user's two-company order/revenue/duration example is illustrative only. Do not assign its hypothetical three-year execution duration to KEC's real Rs 1,445 crore filing. Maintain this document as future vision is refined.


## 9 December 2026 - Coverage-aware memory, unseen companies and active small/midcaps

The user explicitly requests that the server be stopped. Keep SignalDesk frontend/API/continuous collectors stopped until the user asks to start them. `npm run dev` starts Vite only; it does not start the Python API or collectors. Preserve unrelated local applications.

- Missing financial information must never make resemblance look stronger. Require explicit core financial coverage; penalize missing features with a fixed denominator. Show raw similarity separately from coverage, missing penalties and evidence quality. Demonstrate the behavior on real KEC/KPIL inputs and regression tests. Scores and effective sample sizes are descriptive, never predictive probabilities.
- Report issuer concentration, financial coverage by issuer, diversity of retrieved companies, effective event/company sample sizes and time-decay sensitivity. One issuer with many announcements is not many independent companies.
- Evaluate both future chronological holdouts and genuinely unseen companies: exclude a held company from training, calibration and retrieval. Industry holdout follows once more than one industry family has eligible coverage. Use walk-forward evaluation when implemented and sufficiently supported; do not describe a single split as walk-forward.
- Give substantial acquisition coverage to smallcaps and midcaps and stocks with unusually expanded volume. Volume is market context alongside fundamental analysis, not a candlestick-pattern screener. Define relative-volume windows and retain normal-activity controls. Historical model inputs must use strictly pre-event volume and dated capitalization classifications available at the decision date; subsequent volume cannot determine historical feature eligibility. Volume adjustments, liquidity, listing/delisting and survivorship biases need explicit checks.
- Audit management guidance, confirmed orders, conditional awards, L1 status, letters of intent, MoUs, amendments, repeated disclosures and cancellations separately. Do not use historical order references or company classification-table bands as a new contract amount. Keep document, announcement, provisional event and unresolved underlying-contract identities distinct. Date disagreements and ambiguous/open-ended amounts require review, not silent correction.
- Automate reliable deterministic checks with retained evidence. Hash integrity, unit/date templates and model self-review do not establish independent verification. Reuse independent financial statement reviews by exact company/period/scope/source/fact version; review issuer/calendar/corporate-action ranges in batches. Review exceptions rather than rechecking the same statement for every event.
- Expand point-in-time revenue, profitability, precisely defined debt, cash flow, backlog, intake, working capital and duration coverage beyond KEC/KPIL. Keep standalone/consolidated and including/excluding-L1 definitions distinct. Do not fill missing contract margins with company margins.
- Learn subsequent company business outcomes separately from stock reactions: reported revenue/EBITDA, cash flow, debt and backlog conversion at suitable horizons. Changes in company-wide results are subsequent developments, not proven effects of one contract. Annual and quarterly observations must not be conflated.
- Version market outcome protocols and display exact holding intervals. Distinguish entry-session return, entry to next-session close, and five/twenty actual holding-session returns. Compare market, sector and estimated market-model abnormal returns only under separately identified validated protocols.
- Compare simple ratios, historical memory and all model challengers; add fundamental-only versus fundamental-plus-market-context ablations. Keep independent calibration and untouched test periods, accuracy/precision/recall/Brier/calibration/coverage/uncertainty and after-cost results. Unexecuted or blocked evaluations stay undefined.
- Allow future paper informational alerts for independently verified material events with no claimed directional probability; predictive alerts require separate validated calibration. External messages and trading stay disabled.

This entry incorporates both attached review notes. Requirements above are product direction; the current report must state actual implementation, remaining gaps, exact verification waterfall and minimum external review needed. Retain scientific evidence when consolidating generated reports.

## 10 December 2026 - Phase 4: financial validation and actual learning

The existing multi-company implementation is accepted. Prioritize validating existing records over aggressive collection, new models, visual redesign or architectural changes. Financial intelligence is the objective; market reactions support it.

The two attached notes reaffirm the similarity, classification, issuer-diversity and fundamental-business-outcome requirements above. Their 103-event/47-fact counts refer to an earlier state; current results must use the audited active cohort. Financial statement review should be independent of stock-price approval so factual financial knowledge can be validated first, once per exact company/period/scope/source version.

Automate deterministic checks against reliable official sources while clearly separating corroboration, model extraction and independent financial interpretation. Retain real exchange publication evidence, corporate actions, calendars, exact financial units/scope/periods, integrity checks and duplicate identities. Do not count an agent checking its own extraction as independent review.

Complete financial coverage beyond KEC/KPIL, including original annual/trailing revenue, precisely defined debt, profitability, operating cash flow, backlog/intake, working capital and disclosed execution periods. Report unresolved scope and conflicting dates. Quarter and annual columns, reported and adjusted profit, gross and net debt, and standalone and consolidated statements are not interchangeable.

Record subsequent company developments at fixed quarterly horizons, distinguish them from market labels, and do not attribute company-wide performance to an individual contract. Confidence must have four separate assessments: source reliability, fundamental significance, historical evidence quality and market prediction probability. The illustrative 100/85/42 scores in the supplied note are fictional; do not store or imitate them as real scores or average them.

Keep the existing learning gates. Execute actual baseline/rules/retrieval/logistic/CatBoost/LightGBM evaluation only when eligible labels and purged partitions support it; use company holdouts, walk-forward validation, ablations, independent calibration and untouched tests. Report undefined metrics honestly when blocked. Paper informational fundamental alerts can exist without a predictive model once event facts are verified; predictive alerts remain disabled pending evaluation and calibration.

Deliver actual verification counts and a waterfall, exact remaining review tasks and the minimum independent assistance or licensed evidence required. Do not relax verification, invent confidence/performance, send external alerts or start a server to manufacture a demonstration.

## 11 December 2026 - Experimental learning before validated deployment

The user distinguishes permission to experiment from permission to trust a prediction. The 120-label threshold is an engineering safeguard for the validated track, not a scientific law or a prerequisite for descriptive statistics and small logistic experiments. Permit real, explicitly provisional experiments now without altering validated eligibility or inventing independent approvals.

Maintain four evidence tiers alongside existing operational states: A independently verified against original authoritative evidence including meaning and timing; B automatically corroborated with traceable official exchange evidence, consistent values, deterministic financial checks and no detected conflict; C provisional evidence suitable for restricted exploration/sensitivity; D conflicting/unreliable evidence excluded from learning until resolved. Automatic corroboration is never called independent verification. Reserve a separately identified independently reviewed dataset for high-quality validation.

Unknown or range amounts alone must not make the entire disclosure unreliable. Retain it for qualitative research with its unknowns; do not convert a classification band or an open-ended amount into an exact order value. Show exclusion/retention reasons by issuer, separate document copies from unique economic events and distinguish financial-memory coverage from weaker qualitative matches.

Start with descriptive relationships and simple regularized logistic regressions, not boosted trees. Test order/revenue, unusual pre-announcement volume, debt changes, issuer differences and historical information beyond order size. Use chronological outcome purging, training-only preprocessing, source/tier sensitivity and company holdouts where feasible. Report class balance, baseline comparisons, sample sizes, missingness, calibration limitations and simple cost assumptions. Tiny concentrated samples do not establish reliable confidence intervals, causal effects or investable performance.

Check source/publication discrepancies against original exchange records. Retain exact exchange dissemination time separately from conservative date-only availability bounds; a URL slug is not historical availability evidence. Never move information earlier without source evidence.

Experimental probabilities cannot enable Telegram predictions or trading. Preserve the validated track and operational standards; a complete experimental fit is not a validated financial intelligence system. Keep all servers and collectors stopped unless explicitly requested. Continue recording future vision changes here.

## 11 December 2026 - Business knowledge and event-first intelligence

The system must eventually start either from a company or from a global development, government announcement, policy change or industry shock. It should discover potentially affected listed businesses even when the news does not name them. General positive/negative sentiment cannot establish company-specific economics.

Build business knowledge gradually for every research-universe company: subsidiaries and ownership, products, customers, competitors and actual product overlap, geographic revenue, suppliers, raw materials, regulations and industry economics. SQLite entity/relationship tables are sufficient initially; no Neo4j migration is requested. Retain source spans, source dates, validity/availability, entity identity, scope, evidence quality and unknown exposure amounts. Corporate restructurings and ownership changes require temporal versions. A subsidiary link does not imply 100% ownership, geographic revenue or earnings exposure.

Investigate these distinct catalyst families over time; these are research directions, not verified events or finished adapters:

- Trade restrictions affecting products/competitors: examine possible substitution and competitive benefits, with actual overlap and component restrictions checked.
- Increased European defence spending: investigate eligible exporters and component suppliers.
- Rising copper prices: distinguish producers from input-consuming cable businesses, including pass-through/hedging.
- Railway capex changes: investigate equipment, EPC and supplier exposure.
- Competitor factory closures: check substitute products, customer qualification and spare capacity.
- Semiconductor export restrictions: investigate constrained inputs, domestic production and substitution opportunities.
- Falling gas prices: distinguish gas consumers and producers, including inventory effects.
- Regulatory product warnings: identify equivalent products and approved competing suppliers.
- New factories: investigate equipment, construction and automation supply chains.
- Competitor contract wins: distinguish an industry-demand signal from possible market-share loss.
- Anti-dumping duties: examine product/geography-specific import competition and potential downstream costs.

The intended layers complement each other: semantic extraction/embeddings/FinBERT where useful; business relationships; evidence-backed economic reasoning with an LLM where beneficial; financial materiality; historical economic-event memory; and an evaluated statistical learner. A single model must not be described as solving all layers. A mapped relationship is not proof of causal impact, a market forecast or a validated confidence score.

The first 35-event order experiment only examined narrow features from two infrastructure companies. Its lack of improvement over the baseline neither tests nor disproves the broader vision. Trade, policy, competitive, demand and indirect-subsidiary mechanisms need their own sourced evidence, comparable histories and outcome evaluation. Financially positive developments can coincide with negative excess returns.

The supplied TMPV/JLR/Chinese-auto-restrictions example and diagram are illustrative only. Do not import their ticker mapping, ownership, product overlap, policy applicability or competitive direction as verified facts. Resolve the actual listed entity, corporate structure, jurisdiction, product rules and time period before using a real case.

Future intelligence alerts should explain the catalyst, economic transmission, company connection, potential business impact and counterarguments. Keep fundamental direction, financial materiality, comparable historical evidence and market-reaction probability separate. Missing materiality or a missing calibrated probability stays unavailable. Include source evidence. A paper hypothesis preview is not a qualified predictive alert; no external delivery or trading is authorized.

## 11 December 2026 - Autonomous business understanding, economic reasoning and Gemini

The user clarified that a manually populated graph and a library of event rules demonstrate a mechanism, not autonomous economic reasoning. Preserve the existing research while building reusable document-to-knowledge extraction and unfamiliar-news reasoning with actual pretrained runtime inference. Do not encode expected company/direction answers and describe them as discoveries.

- Build sourced, dated business profiles across the initial twelve companies, then bounded automotive, commodity-sensitive and pharmaceutical coverage. Include ownership/subsidiaries, products and segments, geographic economics, customers, suppliers, competitors and product overlap, inputs, capacity, regulation and demand drivers. Keep unknowns and partial document coverage explicit.
- Separate complementary roles: LLM extraction and reasoning, optional FinBERT sentiment, semantic retrieval, deterministic financial calculations and the existing statistical learner. Downloaded model files are not evidence of an executed capability.
- Runtime event interpretation must distinguish proposals, final rules, implementation, repetition and anticipation, then discover direct and indirect business exposure from dated evidence. Reason about revenue, costs, margins, demand, competitive position and offsetting risks. Missing evidence should lead to an explained abstention.
- Hypotheses must separate source facts from causal assumptions, fundamental direction, materiality and market-reaction probability. Government expenditure is not company revenue; historical company margins do not establish contract margins. Financial scenarios require explicit assumptions and consistent arithmetic.
- Investigate actual US connected-vehicle restrictions and historical Tata/JLR ownership without retroactive TMPV mapping, assumed competitor overlap or a predetermined positive conclusion. Component restrictions and limited substitution may outweigh any benefit.
- Demonstrate at least three distinct real economic mechanisms with actual model calls, prompts, retrieval, sources, counterarguments, unknowns and limitations. A common policy affecting several companies is one clustered event, not several independent shocks.
- Evaluate reasoning separately from market prediction: interpretation, exposure discovery, unsupported relationships, direction errors, counterarguments, grounding, timing, arithmetic and appropriate abstention. Use unfamiliar real events plus irrelevant/ambiguous controls. Independently assessed gold labels remain distinct from model self-critique and fixture tests.
- Keep generated/source-matching assertions provisional. Automate deterministic checks and quarantine conflicts without discarding raw evidence. Do not claim independent verification from exact quotes or a second model. Preserve existing independent/operational gates and the frozen order experiment.
- The user added a private Gemini API key and selected Gemini 3.8 Flash for complex economic reasoning, Gemini 3.6 Flash for financial analysis, Gemini 3.5 Flash-Lite for bulk extraction, and Gemini 3.1 Flash-Lite for classification/extraction. Use these exact model roles with bounded requests under the user's free-tier constraint; record actual availability/quota failures and token usage. No silent model substitution, paid upgrade, retry storm or credential logging.
- Record actual runtime outcomes, including incomplete or blocked functionality. A listed model is not necessarily available for generation. Do not invent successful economic reasoning, confidence, financial impact or market results when the provider fails.
- Continue using SQLite, the existing frontend and paper-only outputs. Do not start servers or continuous collectors without a new explicit user request. Do not send Telegram predictions or trade.

## 11 December 2026 - Complete the first intelligence cycle before expanding architecture

The user explicitly changed the economic reasoning choice to **Gemini 3.6 Flash**. Gemini 3.8 timeouts and HTTP 503 responses demonstrated runtime unavailability, not inability to reason. Confirm documented free availability and actual account responses, retain every actual model choice, and permit transparent, explicitly configured alternatives. Stay within free allowances: bounded exponential-backoff retries for transient failures, configurable timeouts, per-run budgets and persistent quota cooldowns; no paid upgrades or quota-evasion loops.

Temporarily prioritize completion and replication over frontend redesign or more disconnected infrastructure. Finish three real developments: government transmission investment (industry demand and exposure), US connected-vehicle restrictions (products, geography, subsidiary links and counterarguments), and RBI rate reduction (different consequences for lenders, borrowers and rate-sensitive businesses). Resolve publication/effective dates and anticipation; distinguish the January 2025 regulation from any later news example. Do not preselect a beneficiary or encode the expected direction. Explain small or negligible significance when the available evidence supports it; otherwise retain uncertainty.

Build bounded active research alongside retrieval. If existing knowledge lacks relevant products, companies, ownership, geography, competitors or supply chains, the system should identify the missing knowledge, formulate targeted searches, discover companies beyond its original universe, acquire permitted authoritative disclosures, check and persist newly sourced relationships, and revisit the hypothesis. Search snippets are leads, not verified claims or historical publication evidence. Report unavailable search/source capabilities explicitly. Newly acquired assertions remain provisional until appropriately verified.

Maintain three distinct learning objectives:

1. **Business knowledge:** improve the sourced understanding of companies, products, subsidiaries, geography and industry economics.
2. **Historical memory:** retain comparable developments and observed business/market consequences with decision-time availability.
3. **Predictive learning:** eventually learn and validate which combinations anticipate specified market reactions.

Business knowledge and historical memory can deliver value before reliable predictive ML is possible. A successful LLM analysis does not establish stock-prediction skill. Preserve the existing 35-event experiment and its negative findings, experimental/validated separation, evidence tiers and operational gates.

The end-to-end research cycle is ingestion, event interpretation, company discovery, sourced business evidence, economic hypotheses, deterministic financial materiality/scenarios, earlier comparable evidence, outcome observation and confidence/abstention. Every stage must show real inputs, model calls, sources, assumptions, counterevidence, unknowns and failures. Do not count schema validity, database growth or software tests as independent economic reasoning quality.

After the three cases, replicate on previously unused real developments and irrelevant/immaterial controls. Keep expected reference assessments out of runtime inputs, prepare evidence-backed references separately and before outputs where possible, and distinguish agent/model assessments from independent expert gold labels. Measure discovery, unsupported claims, direction/scope errors, grounding and appropriate abstention only to the extent the evaluation design supports them. Preserve all server/collector, Telegram and trading restrictions.

## 11 December 2026 - Intelligent multi-model routing and failover

All generative research components route through a centralized free-tier model registry and scheduler (`server/model_router.py`, `server/gemini.py`, `research/model-registry.json`) rather than hardcoding a single model. Exact API model identifiers are resolved from official authenticated model metadata, with candidate chains separated by task role (`extraction`, `classification`, `preliminary_reasoning`, `economic_reasoning`, `financial_analysis`).

- **Smoke-qualified gating:** A model enters production routing for a task only after passing capability and quality smoke checks (`qualified_tasks`), separate from `candidate_tasks`. Complex reasoning must never silently downgrade to an unqualified model; if every task-qualified model is unavailable, defer the task cleanly in the persistent queue.
- **Persistent quota, health, and token scheduling:** Handle daily quota exhaustion (`429` per-day), minute limits (`429` per-minute), HTTP 503, timeouts, invalid responses, and unsupported capabilities separately. Enforce conservative local safety margins below displayed RPM/TPM/RPD limits (especially Gemma's 16,000 TPM bound), bounded exponential backoff with jitter, per-model circuit breakers, and persistent stage checkpoints. Authentication failures (`401`) and project-wide restrictions (`403` / ambiguous `429`) stop rotation immediately.
- **Quality preservation & token optimization:** Validate JSON schema, exact source-span citations, company/claim linkage, and financial scope during fallback; record requested model, actual model, fallback reason, attempt count, token usage, prompt/schema versions, and validation result on every attempt. Use existing Python extraction, MiniLM retrieval, and focused evidence selection to keep prompts compact.
- **Separate non-generative endpoints:** Investigate `gemini-decision-1` (`createDecision`) and `gemini-embedding-001` / `gemini-embedding-2` (`embedContent`) separately from generative routing.
- **Preserved safeguards:** Free API usage only, credentials kept in local `.env`, no paid billing, servers/collectors kept stopped, external alerts/trading disabled, and existing order-event experiments, evidence tiers, and independent verification gates intact.

## 11 December 2026 — Historical and prospective learning together

The product must learn from consequences, not only produce plausible analysis. Historical expansion and prospective research are simultaneous priorities. Historical work reconstructs information available at each event and evaluates measured outcomes; prospective work records what the system actually concluded before its observation window. Both share sourced business knowledge and historical memory. Neither schema-valid LLM output nor growing document counts establish predictive skill.

- Run bounded incoming-news sessions over available permitted feeds, retain all inputs and exclusions, and avoid manually selecting only interesting or successful examples. Keep continuous collectors and servers stopped until explicitly requested.
- Freeze publication, acquisition, completion, evidence, model, company identity, fundamental direction, unknown materiality, memory, decision and version. Use actual completion to define prospective entry eligibility; do not backdate conclusions to the original news time. Preserve exclusions, abstentions and failures alongside candidates.
- Observe actual future benchmark-adjusted outcomes for specified horizons; missing prices, corporate actions, sector fit and trading costs must remain explicit. No observation can be fabricated because a task was scheduled.
- Expand usable historical features and outcome records, including additional issuers. Scope-compatible facts and point-in-time timing take priority over filling fields. Preserve the original 35-event experiment and independent verification gates; new small-sample fits remain experimental and separately versioned.
- Distinguish source mentions, discovered affected listed companies, completed hypotheses, selected candidates, frozen versions and independently verified labels. A company mentioned in a filing is not automatically an economically affected investment candidate.
- Runtime acquisition through source-specific indexes is useful but does not establish general unfamiliar-company/product discovery. Quarantine missing publication times. Unsupported research should defer rather than invent relationships, exposure or confidence.
- Freeze reasoning reference cases before outputs; distinguish coding-agent diagnostics from independent gold assessment. Explicitly report narrow checks, constrained outputs, missing financially immaterial cases, scope errors and residual LLM pretraining leakage.
- Current measured progress is in [RESEARCH_PROGRESS.md](research/results/current/RESEARCH_PROGRESS.md): the historical experimental cohort grew to 40, but the first fresh prospective company hypothesis remains blocked. Report that gap directly rather than substituting software-test counts for intelligence progress.

## 11 December 2026 — Authorized live paper-research use

The user now authorizes application servers, monitored continuous official news acquisition, research workers and informational Telegram delivery. A later stop instruction overrides this authorization. Keep the existing interface; prioritize usable information while business knowledge, historical memory and validated predictive learning continue on separate tracks.

- Separate the fast factual pipeline from deep model-based investigation. Official dated source information and reliable deterministic extraction can be displayed and delivered even when every reasoning model is unavailable. Unknown revenue, materiality or company identity must remain unknown.
- Offer independent Telegram levels: (1) source-backed official material news; (2) explicitly provisional economic/fundamental hypotheses with evidence, counterarguments and critique; (3) calibrated predictive intelligence, disabled until genuinely independently validated. Never invent a probability to make an alert look useful. Real trading remains disabled.
- Continue acquisition during model outages. Persist checkpoints, exclusions, queued investigations, backoff, alert eligibility and delivery receipts. Quarantine undated sources; avoid administrative floods. Reserve free inference capacity for live work and obey provider restrictions. A repeated source or unknown delivery receipt must not generate repeated messages automatically.
- Expose live news, fundamental effects/unknowns, evidence, pending and failed tasks, model availability, informational delivery, learner progress and observations in the existing dashboard. Clearly separate live operation from historical studies and earlier collectors.
- Preserve immutable prospective assessments before observing future outcomes. Source-level news observations are distinct from economic hypotheses; neither is automatically a verified training label. Market prices measure consequences, not candlestick prediction patterns.
- Continue bounded historical acquisition beyond KEC/KPIL and refresh experimental eligibility. Refit only on actual new eligible data, version results separately, preserve the 35/40-event experiments and never automatically promote an unvalidated model.
- Provide persistent independent pause/resume controls for collectors, generative work, historical work and informational alerts. Document actual URLs, process status, shutdown and unresolved operational blockers. No paid billing, order execution, hidden external hosting or fabricated performance.

### Readability and motion preference

The user requests larger readable typography, fluid motion, meaningful graphs and easier scrolling. Use real ledger/queue counts for operational charts; never invent market trends or confidence for visual effect. Preserve light/dark themes, reduced-motion behavior, keyboard access, clear source evidence and explicit limits on displayed history. Prefer sticky section navigation, bounded lists and useful filtering over an indefinitely long page. These presentation changes must preserve acquisition, research eligibility, delivery controls and the separation between experimental and validated results.

### User-operated start and stop - 11 December 2026

The user requested immediate shutdown and simple Windows launchers for the whole system. Keep servers and continuous workers stopped until the user starts them or explicitly requests a start. Provide double-click Start/Stop files that manage dashboard services and workers together, preserve saved research and queue state, and leave unrelated processes alone. Starting explicitly resumes the previously authorized informational paper operation; predictive alerts and trading remain disabled. Closing a browser must not be confused with stopping background work.


### Core workspace interaction — 14 December 2026

- Keep the primary experience to Important news, Intelligence, Historical memory and Learning. Company lookup and diagnostics remain secondary; index quotes, market movers and trading screens are outside the primary workspace.
- Use readable typography, light/dark themes and restrained motion. Make retained counts, filters, company coverage and evidence inspectable.
- Show real named research checkpoints on news cards and in their drawers. Distinguish active work, pauses, failed evidence checks, skipped routine analysis and recorded decisions. Stage position is not completion percentage or financial confidence.
- Display operating controls truthfully. A connected website does not mean collection, research or Telegram is enabled. Interface changes must preserve saved operational settings.
# Current operating direction — Volume shockers, 18 December 2026

The opening workspace is Volume shockers. SmartAPI supplies price versus previous close and traded volume. The top block has price/volume shocks on the left and sustained rising price on the right, allowing volume to taper. These observations do not prove institutional buying. Block 2 is reserved until the user defines it.

Financial document acquisition, interpretation and Telegram delivery are restricted to the active shortlist. Legacy pattern, commodity and broad historical workers are bypassed in this mode, with source retained for rollback. Existing evidence requirements remain intact; price movement does not establish positive fundamentals.

Initial visible defaults: price gain at least 3% with volume at least twice the mean prior full-session volume; sustained rise requires four increasing observations spanning at least five minutes with continued cumulative trading volume. These are screening settings, not validated predictive rules. A minimum of five prior sessions is required for a volume baseline; up to twenty are used. Intraday/full-day comparison is conservative and is not time-of-day relative volume.

Only disposable clutter moves to junk with a manifest. Original research, source documents, databases and receipts remain evidence rather than disposable processed files.



## Telegram source fidelity ? 20 December 2026

A new exchange upload must not be equated with a new economic event. Preserve event occurrence, first public availability when evidenced, latest upload, acquisition and delivery separately. Telegram publication labels must state their basis and must never imply independently verified earliest dissemination from a feed assertion alone. Render explicit INR amounts in crore/lakh without inventing units or converting foreign exchange. Weather alerts must name exact forecast-valid calendar dates and distinguish initialization from public availability. Existing proceedings, minutes and procedural notices must not become new financial catalysts. Audit evidence is in research/results/telegram-audit-2026-12-20/REPORT.md.


## Personal monitoring and model boundaries ? 20 December 2026

The user explicitly wants a coherent futuristic but readable interface and a simple company-name + entry-price monitoring flow. Price snapshots and performance must retain their observation dates and never pretend stale prices are live. Manual monitoring does not enable execution. Groq is disabled; Gemini primary, secondary and premium slots remain. Quantized FinBERT is installed for supplementary financial text sentiment, but cannot replace source facts, event novelty or economic reasoning. Word-based sentiment has no demonstrated superiority. Local TF-IDF shortcuts must enforce their documented precision floor and retain evaluation provenance; teacher-output agreement is not independent factual correctness. See research/results/ui-monitoring-2026-12-20/REPORT.md.
