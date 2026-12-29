# SignalDesk investigation capability: retained-evidence review

## Scope and result

This is a local code-and-record review, not a deployment or live-market test. No AWS service was contacted or restarted, no broker configuration or order was touched, and no Telegram message was sent. The previews below are retained or local-only rendered text.

The revised commodity path is no longer just a summary prompt: it can plan questions, select from a closed set of read-only snapshot collectors, reassess frozen theses, and produce an optional critique. The equity path now retrieves historical and financial context, active theses, and has an earlier relevance gate. These are implementation capabilities, not proof of improved financial conclusions. A fresh, genuine model comparison could not be completed: provider tests returned HTTP 429/quota errors, so this review did not retry them. No new AI-generated answer or critic finding is claimed for the eight scenarios.

## Execution trace

### Commodity investigation

1. `live_paper` considers only fresh items and calls [`warrants_ai_investigation`](server/commodity_ai.py). The gate admits `breaking_material`, cross-commodity impacts, severe weather-model disagreement, or an evolving-fundamental item in a cross-driver conflict. Otherwise it returns `skipped_deterministic_sufficient`.
2. The evidence pack contains dated title/facts, source authority and up to four source links; deterministic direction and magnitude; forecast and opposing factors; outlook; EIA storage and crude balances; gas-flow snapshots; verified consensus only when independently verified; market-price context explicitly marked as not a verified reaction; freshness/source metadata; prior analogues and active theses. External event text is bounded and screened for instruction-like text.
3. For an admitted event, the first model response is a typed plan: primary and alternative hypotheses, evidence required on both sides, missing facts, independent questions, source requests, financial transmission, horizon, and invalidation conditions.
4. Source requests are limited to five names (`official_market_context`, `weather_forecasts`, `storage_and_flows`, `positioning_and_macro`, `historical_memory`), with at most three per plan. They read already-retained snapshots; they do not fetch arbitrary URLs, execute commands, or follow instructions embedded in documents. Each result is limited to 12,000 characters.
5. A second response assesses the plan plus collected evidence using asset-specific methods for natural gas, crude, gold, or silver. The prompt distinguishes missing from contradictory evidence and forbids fabricated prices, expectations, historical samples, probabilities, and numeric weights.
6. A third call is attempted only for a non-abstaining `breaking_material` conclusion. It receives the original evidence, plan, and proposed assessment. This is a separate critic role, **not an independent human or necessarily a different model**. A failed critique is recorded as unavailable; it is not labelled reviewed.
7. A successful assessment may freeze a thesis and append reassessments. Original thesis content is immutable; updates are separate rows and use the classifications `new_information`, `confirmation`, `strengthening`, `weakening`, `contradiction`, `invalidation`, `already_known`, or `insufficient_evidence`.
8. `live_paper` stores the plan, collected evidence, critique status and result. The Telegram formatter adds AI reasoning only when there is a non-abstaining investigation and the critique status is `reviewed` or `not_required`; otherwise the deterministic message remains. The mobile renderer exposes the mechanism, evidence-weighting explanation, checks, and critic note when eligible.

The commodity implementation therefore uses two model calls for a planned investigation and at most three when a critic is required. The gate, strict schemas, input bounds, allowlisted collectors and deterministic fallback are testable safeguards. They do not establish that a real model asked useful questions or improved a market conclusion.

### Equity investigation

`screening.relevance` runs on feed items before document acquisition and model classification. Routine trading-window notices and ordinary director appointments are filtered; resignation, fraud, auditor concerns and other material governance signals remain investigable. PIB announcements need specific economic-policy relevance. Filtered items do not enter the document/model queue.

For an investigable filing, the equity workflow can attach point-in-time issuer identity, source-backed financial facts, dated market-cap context, company claims/relationships, comparable-history candidates and active theses before reasoning and critique. The active thesis is also supplied to the critique, and reassessments must correspond to a thesis actually provided. Equity thesis creation is enabled on the live screening path, not on every generic analysis call.

The available market-cap input is a **dated six-month average**, not current capitalization. `market_cap_cr` stays null; a dated average is separately labelled. The retained 15-event context check found financial facts for 9/15 cases, dated average market capitalization for 10/15, and provisional comparable-history candidates for 8/13 listed cases. These are input-availability counts, not completed or independently validated investigations. Some comparable candidates may be weak matches.

BSE name matching is not used as a proxy for BSE universe coverage. The product coverage record explicitly says no complete official BSE listing-directory feed is retained; the latest official BSE UDiFF traded-equity file is reported as traded-session coverage only, not full-listing coverage. See [`product.py`](server/product.py) and its focused coverage test.

## Demonstrations against retained evidence

Labels used below:

- **Retained evidence**: source records and/or preview existed before this review.
- **No new model run**: the revised engine did not generate a fresh investigation, question list, or critic finding for that scenario.
- **Preview**: exact saved local preview text, not a message sent during this task. When no matching preview exists, that is stated rather than fabricated.

### A. Colder natural-gas forecast with high storage

- **Actual input and evidence:** On 15 Dec 2026, the retained GFS days 6-10 forecast moved from 100.0 to 104.7 HDD (+4.7 HDD, +4.6%); ECMWF moved from 109.4 to 111.6 (+2.2, +2.0%). The retained EIA release for the week ending 4 Dec reported 3,811 Bcf, 169 Bcf or 4.6% above its 3,642 Bcf five-year average. A later release for the week ending 11 Dec recorded 3,756 Bcf versus 3,537 Bcf (+6.2%); its 55 Bcf draw was 50 Bcf smaller than the 105 Bcf seasonal draw. That later figure is follow-up evidence, not information available to the 15 Dec forecast.
- **Additional investigation / calculations:** The retained EIA CSV and two weather-model runs were compared. Forecast change is not forecast level versus normal. No verified pre-release market consensus, production response, actual heating demand, or LNG-flow change is retained.
- **Memory, alternatives, critic:** No event-specific validated analogue or active-thesis reassessment is recorded. Alternatives are forecast reversal, mild realized temperatures, high storage, production, LNG exports and pipeline constraints. No independent model critic ran on this retained event.
- **Conclusion:** Cold revisions increase near-term heating-demand risk, but storage remains materially above its seasonal norm. Direction and market surprise remain unconfirmed without consensus and subsequent demand/flow evidence.
- **Follow-up:** Next forecast runs, the next EIA report, actual temperature/HDD observations, production and LNG flows; invalidate the weather leg if the revisions reverse.
- **Exact retained previews:**

```text
<b>Commodity · Natural Gas</b>
⚪ <b>EIA storage release</b>
NYMEX Henry Hub
<b>Published (EIA)</b> · 10 Dec 2026 · 09:00:00 PM IST

US Lower 48 storage changed -23 Bcf to 3,811 Bcf for the week ending 2026-12-04. Stocks are +4.6% relative to the five-year average.

<b>Why it matters</b>
The withdrawal or injection changes available inventoried gas.

<b>Watch</b> · Pre-release market consensus is unavailable. Forecasts and five-year averages are separate comparisons.

<i>Official data checks · No AI</i>
<a href="https://ir.eia.gov/ngs/wngsr.csv">Source 1</a>
```

```text
<b>Commodity · Natural Gas</b>
🟢 <b>US heating forecast revision</b>
NYMEX Henry Hub
<b>Forecast run (UTC converted to IST)</b> · 15 Dec 2026 · 11:30:00 AM IST

Days 6–10 (2026-12-21 to 2026-12-25 UTC), population-weighted where available. GFS 100.0 → 104.7 HDD (+4.6, +4.6%).

<b>Why it matters</b>
The revised window points to higher potential heating demand.

<b>Watch</b> · Deterministic forecasts and a regional grid proxy. Verify subsequent runs, inventories and actual gas use.

<i>Official data checks · No AI</i>
<a href="https://single-runs-api.open-meteo.com/v1/forecast?latitude=42.36%2C39.95%2C41.88%2C41.59%2C33.75%2C36.16%2C32.78%2C39.74%2C38.58&amp;longitude=-71.06%2C-75.16%2C-87.63%2C-93.62%2C-84.39%2C-86.78%2C-96.8%2C-104.99%2C-121.49&amp;models=gfs_global&amp;run=2026-12-15T06%3A00&amp;timezone=GMT&amp;hourly=temperature_2m&amp;temperature_unit=fahrenheit&amp;forecast_hours=384">Source 1</a>
```

### B. Crude geopolitical escalation without confirmed physical disruption

- **Evidence match:** The closest retained crude case is the 8 Dec OFAC Iran-related designation of the tanker HAO FAN, not a retained report of the requested tanker attack. The record states a Nicaragua flag and secondary-sanctions risk; it does not establish lost production, a blocked route, cargo volume, duration, or substitute supply.
- **Additional investigation / calculations:** The retained OFAC notice was checked against its crude alert record. No affected barrel quantity is available, so no supply-loss or earnings calculation is supportable. This is sanctions/shipping-risk evidence, not a verified physical disruption.
- **Memory, alternatives, critic:** No measured same-mechanism price analogue is recorded for this case. Plausible alternatives are a compliance/insurance cost confined to the named vessel or counterparties, rerouting, or no material change in physical flows. The stored rule-based counterargument says physical output, cargo volumes, timing and substitute supply still need evidence; this is not an independent AI critic.
- **Conclusion:** Geopolitical/shipping risk can add a risk premium, but a headline or designation alone does not establish a barrel loss. Retain as a watch item, not a confirmed supply shock.
- **Follow-up:** Verify vessel position, cargo, ownership/charter and route; corroborate any production/export interruption and duration; compare timestamped futures with pre-event expectations.
- **Exact retained preview:**

```text
<b>Commodity · Crude Oil</b>
⚪ <b>Iran-related Designations; Counter Terrorism Designations and Designation Removal; Counter Narcotics and Russia-related Designations Removals</b>
NYMEX WTI
<b>Data date</b> · 2026-12-08 (publication time unavailable)

HAO FAN (H7CZ3) Crude Oil Tanker Nicaragua flag; Secondary sanctions risk: See Section 2 of E.O.

<b>Why it matters</b>
Oil-related licences or restrictions can change which transactions, shipping services or buyers are permitted.

<b>Watch</b> · Physical output, cargo volumes, timing and substitute supply still need evidence.

<i>Official data checks · No AI</i>
<a href="https://ofac.treasury.gov/recent-actions/20261208">Source 1</a>
```

### C. Gold rising despite higher rates

- **Actual input:** The retained 18 Dec gold assessment followed the ECB rate decision. The record has MCX gold at -0.023% at 30 minutes and +0.0087% at 120 minutes. This is effectively flat over the recorded windows, not evidence of a meaningful rally while rates rose. The older commodity audit also found that the ECB feed row was only a title, and was incorrectly interpreted as “mixed”; the article body stated a 25 bp increase.
- **Additional investigation / calculations:** The price response is compared only over the recorded intervals. No verified release consensus, real-yield move, dollar/FX move, ETF/central-bank flow, or positioning evidence was retained. The returns do not isolate the rate decision as cause.
- **Memory, alternatives, critic:** No validated event-specific gold analogue or independent critic is recorded. A flat response could reflect expectations already priced, offsetting safe-haven buying, currency effects or unrelated flows; these remain alternatives, not findings.
- **Conclusion:** The retained data fails to demonstrate the requested “gold rising” case. It supports only a small, mixed short-horizon observation and an unresolved causal story.
- **Follow-up:** Retrieve the full ECB release and pre-event consensus; align EUR/USD, USD, real yields and MCX FX-adjusted prices; check gold ETF/central-bank flows and positioning. Invalidate the thesis if a clean comparable price window is unavailable.
- **Telegram preview:** No exact 18 Dec ECB preview is retained. The FOMC preview in the commodity replay is a different event and must not be presented as this investigation's preview.

### D. Silver weakening while gold strengthens

- **Actual input:** The retained 18 Dec records do not match this premise: gold is -0.023% at 30 minutes and +0.0087% at 120 minutes; silver is +0.1165% at 30 minutes. The stored figures therefore do not establish silver weakness against a strengthening gold market.
- **Additional investigation / calculations:** The contemporaneous short-window returns were compared; the retained file does not establish an equivalent silver 120-minute result or a statistically meaningful divergence. No gold/silver ratio, copper demand, industrial data, USD/real-yield decomposition or positioning series is attached.
- **Memory, alternatives, critic:** No validated relative-value analogue or critic output is retained. Alternatives include industrial-demand weakness, different liquidity/positioning, contract/FX effects or simply noise; none is confirmed.
- **Conclusion:** The requested divergence is unavailable in the retained evidence. Do not infer it from a generic silver-vs-gold prompt.
- **Follow-up:** Require synchronized contract prices, a defined time window, gold/silver ratio, copper/industrial indicators, and separate monetary and industrial mechanisms. Invalidate if the divergence is absent in verified price data.
- **Telegram preview:** None for this divergence; no matching alert or new AI conclusion exists.

### E. Neueon conflicting inter-company loan disclosures

- **Evidence check:** The requested loan disclosures are **not present in the retained Neueon evidence**. The retained documents are order/MOU/termination disclosures: a civil-renovation work order for Rs 25 crore, dated 30 Sep 2026 but reported on 18 Dec; an older Elcom procurement MOU referring to about Rs 150 crore of potential orders; and a termination statement that no steps had been taken and termination had no impact. They are not inter-company loans and do not constitute a loan-disclosure conflict.
- **Financial calculation:** The Rs 25 crore contract is about 156.5% of retained annual revenue of Rs 15.9731 crore. That is a gross contract-value/revenue comparison only: it does not establish recognized revenue, execution, margin, cash collection, or profit. The source's Sep 30 event date also makes the Dec 18 feed timestamp an unsafe freshness proxy.
- **Memory, alternatives, critic:** Earlier filings are retained as company history, but no validated loan thesis or loan reconciliation exists. The key alternative is that the apparent “conflict” is a category/date mismatch between order announcements, not financing. No independent AI critic is recorded for the requested loan scenario.
- **Conclusion:** Abstain on the loan thesis. Investigate the work-order's age and execution separately; do not turn MOU pipeline into booked orders or infer a loan.
- **Follow-up:** Obtain the actual loan filings, counterparty identity, principal, date, terms, repayment and related-party status; reconcile amendments against original source hashes. Expire the alert if no loan evidence is found.
- **Exact local-only corrected preview for the retained work-order event (not a loan finding):**

```text
⚪ <b>Neueon Corporation Limited | NEUEON</b>
Historical event republished · uncertain fundamental impact
<b>Published (NSE feed)</b> · 18 Dec 2026 · 11:35:57 AM IST

<b>What happened</b>
Economic significance has not been established.

<i>Local preview only</i> · Economic significance has not been established.

<a href="https://nsearchives.nseindia.in/corporate/xbrl/REG30_PARA_B_7462_WebXMLFile_20261218_113556806.xml">View official source</a>
```

### F. Confirmed Indian-company order

- **Actual input:** Saatvik Green Energy's official filing says its wholly owned subsidiary accepted a framework EPC subcontract for up to 100 MW AC of solar projects in Maharashtra. Execution is approximately 12 months from NTP, around 31 Jan 2028. The order is confirmed as an event, but the counterparty is unnamed beyond “leading renewable energy player.”
- **Additional investigation / calculations:** The retained filing states capacity and schedule but no rupee value. The retained fast fact has no order value, revenue denominator, or order/revenue ratio; no numerical financial materiality can be calculated.
- **Memory, alternatives, critic:** The retained case was pending/deferred for deep research. No active thesis, validated company comparable, or independent critic result is available. Alternatives include delayed NTP, execution/capacity constraints, subcontract economics, payment terms and undisclosed margins.
- **Conclusion:** A confirmed operating-pipeline addition is supported. Its financial magnitude and profitability are undetermined; do not translate 100 MW into revenue or profit.
- **Follow-up:** Verify NTP, EPC value, milestone/payment terms, execution capacity, margin and subsequent progress filings. Invalidate the near-term timing if NTP is delayed beyond the disclosed estimate.
- **Exact retained local preview:**

```text
🟢 <b>Saatvik Green Energy Limited | SAATVIKGL</b>
Order win · potentially positive fundamental impact
<b>Published (BSE feed)</b> · 15 Dec 2026 · 07:04:06 PM IST

<b>What happened</b>
The company disclosed a confirmed order.

<b>Why it matters</b>
The development changes the disclosed contract pipeline. Financial magnitude and profitability require further context.

<b>Watch</b> · Contract profitability, execution timing and payment terms may limit the eventual financial benefit.

<i>Local preview only</i> · Confirmed contract retained for event-specific economics; no mandatory order/revenue percentage applies.

<i>Source checks · No AI</i>
<a href="https://www.bseindia.com/xml-data/corpfiling/AttachLive/54fcfa1a-78e6-40fc-a02d-f7d3bd17b092.pdf">View official source</a>
```

### G. External government policy with an indirect Indian-company channel

- **Actual input:** A retained US BIS final rule restricts covered connected-vehicle hardware/software tied to PRC or Russian persons; the source says it takes effect 17 Mar 2025. This is the requested external-policy case.
- **Additional investigation and history:** The prior retained AI cycle made three calls (classification, reasoning, financial critique). It retrieved the 26 Sep 2024 connected-vehicles proposal as related prior history. The reasoning proposed a potentially negative Tata Motors/JLR channel through a China JV.
- **Alternatives and critic:** The critic found no evidence that JLR's China JV uses covered PRC-origin VCS/software in vehicles sold into a BIS-regulated market. It also found no evidence of exposure volume, vehicle/component value, compliance costs, redesign costs or substitution costs. The reasoning's exposure claim depended on those unverified assumptions. A China-only JV market or separate supply chain could avoid the assumed channel.
- **Financial calculation:** None is justified. The retained record has no exposed sales, affected components, cost per unit or compliance expense.
- **Conclusion:** The model's initial negative hypothesis is **not** the final supported conclusion. The retained result is provisional `retain_and_observe`, financial materiality undetermined, and no validated company-specific direction. One earlier related proposal exists; there is no measured same-mechanism outcome sample. The record itself warns that independent validation is absent.
- **Follow-up:** Obtain supplier/BOM evidence, JLR US-market volumes and jurisdictional applicability, plus redesign and compliance costs. Reassess only when company-specific exposure is sourced.
- **Critic:** This is the only one of the eight scenarios with a retained model critique. It is useful evidence of the critic catching an unsupported transmission link, but it is an older run, not a run of the revised engine.
- **Telegram preview:** None. The retained cycle has `external_delivery=false`; an unsupported company-specific impact did not produce an alert.

### H. Abnormal stock volume and price movement

- **Actual input:** KRSNAA's 18 Dec 2026 replay recorded +15.389% price change and relative volume 271.68x; the retained volume was 11,995,826 shares against a 44,154-share baseline. The overall historical replay covered 1,544 rows against a declared 1,565-name universe, not a complete universe claim.
- **Additional investigation:** The bounded pass found one candidate filing (an investor-call transcript from 7 Nov), reviewed 103 index candidates and suppressed 23 administrative items. Two LLM extraction requests were made, both rejected by citation validation; no analysis or catalyst was established. Processing time was 22.388 seconds including the bounded pass. This is a failed extraction, not a critic result.
- **Financial context, memory, alternatives:** The retained KRSNAA financial context is empty and no matched causal historical event is validated. A stale disclosure, corporate action, low float, data/adjustment error or unrelated market flow are alternative hypotheses only.
- **Conclusion:** Treat as a price/volume anomaly requiring investigation, not evidence of a cause. The alert was suppressed because economic significance was not established.
- **Follow-up:** Reconcile raw exchange trades and corporate actions, verify timestamp/split adjustments and official filings, then compare later sessions. Invalidate the anomaly if the raw volume/price series does not reproduce.
- **Exact recorded preview:**

```text
SUPPRESSED — Economic significance has not been established.
Analysts/Institutional Investor Meet/Con. Call Updates Krsnaa Diagnostics Limited has informed the Exchange about Transcript
https://nsearchives.nseindia.in/corporate/KRSNAA_07112026191611_543328_Signed__1_.pdf
```

## Before/after evidence and measured limits

| Measure | Retained earlier run / reported baseline | Revised local implementation evidence |
| --- | --- | --- |
| Commodity replay | 15 retained cases; 0 AI requests; 6.312 s total recorded processing. | New path permits 2 calls per admitted investigation and a third critic call only for non-abstaining breaking-material items. No successful new provider run was completed. |
| Genuine AI output | Five retained cross-domain cycles record three call IDs each (15 calls total). Tokens and per-call latency are absent from the cycle artifact. Independent labels: 0; external delivery and trading: false. | No new genuine answer or critique for A-F/H. Provider returned 429/quota errors during an earlier local runtime test; no successful usage record was available. |
| KRSNAA anomaly pass | Two extraction requests; citation validation failed; 22.388 s end-to-end; no conclusion. Token usage is not retained. | The existing bounded workflow suppresses the unsupported-cause preview; no new rerun was made. |
| Equity context | Prior production audit reported 0/15 financial context and 0/15 historical memory. | Retained-source attachment check: financial facts 9/15; dated six-month average market cap 10/15; provisional comparable candidates 8/13 listed events. These are input coverage, not successful reasoning or validated matches. |
| Routine notices | Prior audit reported six calls for a routine trading-window closure and eight for a management-change notice. | Routine trading-window closure is filtered before document/model work (0 downstream calls by control flow). Critical deep runs have a client budget ceiling of six; unexpected resignations, auditor concerns and fraud remain investigable. No production replay measured actual post-change counts. |
| Financial materiality | Prior audit baseline did not attach these contexts. | Six-month average market cap is clearly distinguished from current cap. Current cap remains unverified. Missing order amount, margins, cash/debt, counterparty exposure or expectations remain missing rather than estimated. |

The requested same-event, before/after quality comparison is **not available**. No genuine revised-engine answers were produced for the same eight events, and prior records do not retain token usage for the relevant cycles. The saved 15-case deterministic replay is not an AI-quality gold set. Passing tests cannot substitute for independent financial labels or outcome validation.

## Deployment readiness

The new work remains local and is not deployed. The existing AWS production application was not inspected or modified by this review. Do not treat this report as deployment approval: the provider quota blocked the requested genuine inference comparison, seven scenarios lack fresh AI plan/critic output, some requested evidence (notably the Neueon loan conflict and the silver/gold divergence) is absent, and no independent financial-quality validation exists. The tested code update is prepared locally; deploy only after provider availability, same-event live-model evaluation and independent review are restored.

## Retained artifacts

- [Commodity replay and previews](research/results/system-validation-2026-12-15/commodity/RUNTIME_OUTPUTS.json)
- [Equity source packs](research/results/system-validation-2026-12-15/equity/selected-source-packs.json)
- [Retained AI cycles and critiques](research/results/current/intelligence_cycles.json)
- [Neueon source and corrected preview audit](research/results/telegram-audit-2026-12-20/REPORT.md)
- [Volume-shocker research briefs](research/results/volume-shockers-2026-12-18/research-briefs.json)
- [Code audit snapshot](INTELLIGENCE_AUDIT.md)
