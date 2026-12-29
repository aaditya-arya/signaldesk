# SignalDesk intelligence and reasoning audit

**23 December 2026 · local repository and retained local SQLite only.** No SignalDesk service was started, no AWS process or database was inspected, and no credential was read or disclosed. The local database's latest MCX batch is from 18 December. Conclusions about what the *running AWS instance* did after that date require its worker status, source-state row, logs, and `/api/commodities` response. The three cases below are retained operational records, not independently validated predictions.

## 1. Why the four MCX prices show 18 December

**Confirmed locally:** `runtime/commodity.sqlite3` has 85 `mcx_benchmarks` versions. The latest was acquired **18 December 2026, 17:19:02 IST**, with broker feed times **17:19:00–01 IST** for all four contracts. The source-state row says `acquired` at that time and has no later attempt. It does not prove the AWS worker failed; this is a local copy.

Path: [SmartAPI authentication and session reuse](server/smartapi.py#L139) → [authenticated FULL quote request](server/smartapi.py#L300) → [30-second commodity quote worker](server/live_paper.py#L536) and [worker method](server/live_paper.py#L643) → [nearest unexpired MCX contract resolution, exact symbol/token match and feed-time parse](server/commodity_market.py#L83) → [versioned SQLite capture](server/commodity_sources.py#L73) → [latest captured batch, without an age limit](server/commodity_sources.py#L80) → [API response, cached 30 seconds](server/app.py#L700) → [hero cards and analyst sheet](src/CommoditiesView.jsx#L74).

The quote collector labels a quote `fresh` **at acquisition** if the broker feed timestamp is within five minutes. That label is persisted. On a later failed refresh, the exception path records `unavailable`, waits 15 minutes and returns the *last successful* batch. After trading hours or on weekends, it returns without refreshing. The API and UI continue to render the old price; the hero card does not show the feed date, and the analyst sheet shows it only in a later sentence. `freshness: fresh` is therefore historical acquisition status, not current freshness. The UI's 30-second polling cannot create new market data.

The recent local SmartAPI change eliminates repeat login on every short-lived client: process-wide locked session reuse for 20 minutes, one refresh after token rejection, bounded transport retry and login cooldown. Offline tests passed. **AWS deployment version, live authentication, broker permission, quote worker health, exchange session and broker response remain unverified.** A local `ledger_outcomes` task did record broker HTTP 403 on 18 December (`Access denied because of exceeding access rate`), but that was a historical-candle request, not evidence that quote refresh on AWS received 403. Also, the time gate uses weekday and clock, not an MCX holiday calendar.

## 2. How the fundamental conclusion is actually made

The commodity analyst path is predominantly **handwritten deterministic rules**. [Collectors](server/commodity_sources.py) retain EIA, weather, FRED and other observations. [News interpretation](server/commodity_news.py#L112) uses regular expressions, selected sentences and publisher-specific mappings. [Commodity alert decisions](server/commodity_alerts.py#L44) apply fixed magnitude thresholds, directional mappings and a small `importance_score` (`2/4/6/8` by category, +1 fresh, +1 retained consensus). [Outlook assembly](server/commodity_outlook.py#L38) deduplicates by family/facility/horizon, labels evidence, and sets direction to `mixed` if **any** material driver is `mixed` or if at least one potentially positive and one potentially negative driver coexist. There is no weighting by magnitude, reliability, recency within the horizon, or market sensitivity in that final direction function.

| Method | Actual role in the active commodity outlook | Classification |
| --- | --- | --- |
| Hardcoded rules and keyword classification | Main causal classification, direction and alert gates. | Implemented and verified |
| Arithmetic scoring | Fixed thresholds and category priority, not calibrated expected return or financial materiality. | Partially implemented |
| Statistical models | No statistical commodity model on this execution path. | Missing |
| Historical similarity | Prior EIA releases/reactions may be displayed in release research; not consulted by `outlook_direction` or `assess`. | Partially implemented |
| LLM reasoning | Commodity quote, inventory, weather, macro and news-to-outlook path does not call Gemini/Gemma. | Missing in this path |
| Independent hypothesis evaluation | Supporting/opposing notes and later price records exist, but no independent assessor tests the causal mechanism before an outlook is shown. | Partially implemented |

These labels describe this local code path, not the broader equity research components.

## 3. Why all four show “Mixed / evolving”

The UI maps the single backend `mixed` enum to `Mixed / evolving` for every asset ([mapping](src/CommoditiesView.jsx#L33)). The local latest snapshots are all `mixed`, but for different reasons:

- **Natural gas:** weather windows include positive, negative and explicitly mixed revisions. The EIA storage driver is negative while an older monthly LNG-export driver is positive. The final set rule yields mixed.
- **Crude:** the EIA petroleum driver itself is `mixed`: crude stocks drew 2.074 million barrels, 0.8 million more than the five-year seasonal median, while gasoline and distillate stocks built. Consensus is absent. One mixed driver forces the whole outlook mixed.
- **Gold and silver:** the 17 December ECB feed contained only the index title `Monetary policy decisions` locally. [The regex interpreter](server/commodity_news.py#L207) assigns `mixed` when that text has neither a cut nor a hike term. This title-only row is treated as a material, non-context driver. The [original ECB release](https://www.ecb.europa.eu/press/pr/date/2026/html/ecb.mp261217~97b834c192.en.html) states that rates **rose 25 basis points**. The engine did not read that body for this row. Thus `mixed` here is **missing decision detail mislabeled as conflicting evidence**, and then propagated to both metals. Silver also has an older negative copper proxy, but the ECB shortcut alone suffices.

Unknowns such as unavailable ETF flows or consensus are listed separately, which is good, but they do not prevent the unsubstantiated ECB `mixed` label. The final label also conflates genuine conflict with a developing event; those are different concepts.

## 4. The 55 Bcf gas withdrawal versus 105 Bcf seasonal draw

The retained EIA report for the week ending **11 December** has actual change **−55 Bcf**, stocks **3,756 Bcf**, and a five-year average stock level of **3,537 Bcf**. The previous week's five-year average was **3,642 Bcf**, so the seasonal reference changed **−105 Bcf**. These figures and the 17 December release time match the [EIA CSV](https://ir.eia.gov/ngs/wngsr.csv). [Status enrichment](server/commodity.py#L183) computes the seasonal change from the two stock reference levels. No pre-release market consensus was retained.

In [inventory_decisions](server/commodity_alerts.py#L65), the system correctly says the weekly balance was **50 Bcf looser than seasonal** and sets the main storage direction negative because stocks are **219 Bcf / 6.2% above** the five-year stock average. But it also adds “weekly net withdrawal of −55 Bcf reduces working gas inventory” to the **supporting** list. That statement is arithmetically true yet misleading as an independently bullish signal: a December withdrawal is expected, and this one was much *smaller* than its seasonal comparator. The raw draw, seasonal deviation and stock surplus all come from the same EIA release; listing them as separate support/opposition is **not independent corroboration**. It risks double counting one report and confusing absolute direction with market surprise. The code explicitly marks market consensus missing, so no price-surprise conclusion is justified.

## 5. Capability-by-capability assessment

| Capability | Status | Evidence and limit |
| --- | --- | --- |
| Market expectation versus actual | Partially implemented | [Gas surprise](server/commodity.py#L156) and [oil inventory](server/commodity_alerts.py#L65) compare only when pre-release consensus is retained. Otherwise they use a seasonal comparator and state consensus missing. No broader expectations model. |
| Information freshness | Incorrectly implemented | Source and observation dates are stored, but last-good MCX quote remains displayed with its acquisition-time `fresh` label. Older drivers remain directional within 14/120-day windows. |
| Publication timing | Partially implemented | EIA release times and news publication fields are retained. Weather run initialization and acquisition can be mistaken for public availability; some oil decisions use scheduled release time. |
| Already priced-in information | Missing | No pre-event expectations or prior price move is used in commodity direction; boilerplate counterarguments mention the possibility. |
| Contract expiry and rollover | Partially implemented | [Contract selection](server/commodity_market.py#L152) resolves nearest unexpired futures; [outcomes](server/commodity_market.py#L306) retain exact symbol and rollover proximity. A stale quote can still be frozen as an entry; fallback contract resolution can differ from the recorded symbol. |
| Intraday versus structural impact | Partially implemented | [Horizon buckets](server/commodity_outlook.py#L9) and static structural theses exist. No measured conversion from event to intraday/structural price effect. |
| Cross-commodity relationships | Partially implemented | ECB and monetary drivers are copied to both metals; silver adds copper context, gas/crude have distinct rules. No general conditional cross-commodity causal evaluation. |
| Alternative explanations | Partially implemented | Notes identify risks, refined-product offsets and price disagreement. They are template/rule based and not independently checked. |
| Evidence independence | Incorrectly implemented | Multiple factors from one EIA release can appear on opposing sides; title-only ECB `mixed` is treated as evidence. Distinct-source corroboration is not required by `outlook_direction`. |
| Magnitude and materiality | Partially implemented | Numeric thresholds exist for storage, weather, inventories and yields. They are not calibrated to expected market impact or liquidity, and a small absolute move may be large or small relative to expectations. |

## 6. Actual AI-model role

The [model registry](research/model-registry.json) lists Gemini 3.x/4, Gemma 4 and legacy Groq routes for extraction, classification and economic/financial reasoning. [Credential routing](server/model_router.py#L37) enables distinct Gemini slots and explicitly omits Groq; the premium slot requires `SIGNALDESK_PREMIUM_FREE_PROJECT=1`. [Gemini generation](server/gemini.py#L106) accepts instructions, evidence and a schema, and the router records attempts, quota and service deferrals. In the equity worker path, [deep research](server/live_paper.py#L1536) can invoke it with sourced document packs and schema checks. **Those equity research workers are removed from the worker set in commodity-only mode** ([selection](server/live_paper.py#L536)).

For the commodity paths audited here, **no configured LLM is invoked and no commodity-specific model input or model decision exists**. The local commodity database has **zero** `research_generative_calls`. The enabled `model_capacity` worker checks route availability and can report exhausted capacity; it does not convert a commodity outlook into an LLM critique. If Gemini quota is exhausted, the deterministic commodity path continues, while disabled equity deep jobs would otherwise defer. AWS inference receipts were not inspected, so this is a code-path and local-record conclusion, not a claim about every historical AWS call.

## 7. Learning and outcome feedback

The local `commodity_assessment_ledger` contains **13** frozen rows: natural gas 9, crude 2, gold 1, silver 1. Seven are marked `observed_120m`; six remain `pending_outcome`. `commodity_ledger_outcomes` holds 13 fundamental rows (seven 120-minute, six 30-minute) plus 89 correlation rows. [Observation code](server/commodity_market.py#L306) derives contract-specific 30/120-minute returns and excursions, with rollover and scheduled-overlap flags. These are experimental records; no verified predictive model or probability follows.

**Outcomes do not influence subsequent commodity outlooks.** Neither [alert assessment](server/commodity_alerts.py#L472) nor [outlook direction](server/commodity_outlook.py#L38) reads the outcome ledger. [Release research](server/commodity_market.py#L287) may show previous EIA reactions but does not learn a weight. In commodity-only mode, the `market` worker is not selected, but `commodity_context` did call the legacy outcome routine. Its incomplete 120-minute records require investigation of the done-set and broker/data failures.

There is also a concrete completion bug: [the `done` set](server/commodity_market.py#L341) includes *any* existing outcome row. Once a 30-minute row is inserted, the same ledger ID is excluded on future passes, even if its 120-minute horizon later matures. This explains why six local rows have a 30-minute outcome yet remain `pending_outcome`. The oldest NG assessments cluster within hours, and three 18 December assessments share almost the same timestamp, so their reactions are overlapping observations rather than independent training examples. The scheduled-overlap check uses the current upcoming calendar, which may no longer contain past events. The ledger stores derived returns but does not retain the exact raw broker candles used for this outcome calculation, limiting independent replay. A stale previous-day MCX quote may be frozen as `entry_price`, although return calculation uses a pre-event candle.

Selection is concentrated in events passing the rules and in times when data/workers were available. Missing 120-minute bars, broker rate-limit errors and suppressed alerts are not a random sample. No chronological calibration or out-of-sample evaluation is shown for these commodity records.

**Phase 1 update:** a dedicated commodity outcome worker is now selected in commodity-only mode. Its AWS execution remains unverified.

## 8. Why weakly related items reach the dashboard

[The API](server/app.py#L700) returns `commodity_news.recent()` without `interpreted=True`; [recent](server/commodity_news.py#L299) selects by publication date and does not require a commodity interpretation. [The UI](src/CommoditiesView.jsx#L79) takes the first ten rows and labels the section “Official Commodity Feed,” although it also includes secondary market reports. In the local latest ten, **five** have no interpretation; examples include an ECB wage-tracker title and an OFAC designation removal. In the latest 40, **18** rows have no interpretation. Separate rule-driven outlooks can also retain weakly relevant `uncertain` news within their horizon, such as a jet-fuel article in crude context. Display in the feed therefore means *collected*, not *economically relevant or independently researched*.

## 9. Three traced retained assessments

Times below are IST when stated, converted from the retained UTC timestamps. The market returns are locally recorded SmartAPI-derived values, **not independently verified broker candles or causal effects**. Source links substantiate the public event, not the stated price reaction.

Retained source hashes are `eaab028d…e3b331` for the gas CSV, `3c960f93…e781e` for the oil source, and `44ae3a81…45b36` for the ECB **index feed**. The ECB article body was not retained for that classified row. These hashes identify what the local collector stored; mutable public CSV URLs can later serve a newer release.

| Case | Source → assessment | Recorded reaction | Audit finding |
| --- | --- | --- | --- |
| **Natural gas, 18 Dec 10:41:45** | [EIA gas CSV](https://ir.eia.gov/ngs/wngsr.csv), published 17 Dec 21:00 IST, acquired locally 18 Dec 10:41:45; weather run and monthly EIA flows also included. Frozen ID `70d4558bc5c243a9dd39fa6d`: `mixed`, `evolving_fundamental`. | MCX NATURALGAS28DEC26FUT: +0.2686% at 30 min, −1.0445% at 120 min; rollover flag 0. | EIA's −55 Bcf is 50 Bcf looser than the −105 Bcf seasonal draw. The supporting withdrawal note overstates independent bullish evidence. Frozen `entry_price` ₹356 came from a **17 Dec 17:39 IST** quote, roughly 17 hours old. Reaction attribution is unsupported. |
| **Gold, 18 Dec 10:41:49** | [ECB decision](https://www.ecb.europa.eu/press/pr/date/2026/html/ecb.mp261217~97b834c192.en.html), publisher index row acquired locally 18 Dec 10:41:48; also a secondary metals article and older FRED real-yield observation. Frozen ID `5f8fc24586aba1580c024eae`: `mixed`, `outlook_shift`. | MCX GOLD05FEB27FUT: −0.0230% at 30 min, +0.0087% at 120 min; rollover flag 0. | **Failed reasoning:** index title alone was classified `mixed`; the actual ECB article says a 25 bp hike. No release-body/expectation evaluation. Frozen ₹126,250 entry came from a **17 Dec 17:39 IST** quote. Near-zero 120-minute move does not validate the thesis. |
| **Crude, 16 Dec 21:01:00** | [EIA petroleum CSV](https://ir.eia.gov/wpsr/psw01.2.csv), scheduled 16 Dec 21:00 IST, acquired 21:00:43; oil −2.074M bbl, gasoline +3.109M, distillates +0.637M. Frozen ID `b47919fdb95bbfab5ef1ff77`: `mixed`, `outlook_shift`. | MCX CRUDEOIL18DEC26FUT: −0.1253% at 30 min; no 120-minute result, rollover proximity **1**. | The opposing refined-product builds justify caution, but no pre-release consensus was retained. Frozen ₹7,180 entry came from a **20:46 IST** quote. The 30-minute record blocks later completion under the `done` logic. |

## Overall assessment

**Implemented and verified:** local source acquisition records, timestamped storage, rule-based commodity decisions, deterministic arithmetic, four commodity outlook rows, and some experimental market outcomes. **Implemented but unverified:** AWS worker/SmartAPI health, live freshness, ARM64 runtime, live alerts and the actual broker candle calculations. **Partially implemented:** expectation comparison, expiry handling, conditional cross-commodity context, historical memory and follow-up. **Missing:** a commodity LLM reasoning/independent critique path, learned outcome feedback into future conclusions, calibrated materiality and already-priced-in analysis. **Incorrectly implemented:** persistent `fresh` quote presentation, title-only ECB `mixed` inference, independent-support framing of the 55 Bcf withdrawal, and 30-minute outcome completion.

The current engine is a sourced monitoring and rule-based hypothesis system. Its displayed `mixed` labels do not mean it has weighed all important evidence, and its recorded outcomes are not yet a learning loop that changes future reasoning.

## Local investigation-path update

The earlier sections document the retained commodity execution and its limitations at that audit point. A later local implementation adds a selective commodity investigation planner, bounded read-only snapshot collectors, asset-specific methods, append-only theses and an optional critic; the equity path now retrieves source-backed financial/history context and active theses. Routine notices are filtered before expensive model work, while material governance events remain eligible. This is a local capability update, not a claim of deployed or validated financial intelligence.

The eight retained-evidence scenarios, exact local-only previews, code-path trace, call/token/latency limits and explicit unavailable evidence are documented in [INTELLIGENCE_DEMONSTRATION.md](INTELLIGENCE_DEMONSTRATION.md). No Telegram message was sent for that review. A provider quota response prevented a fresh genuine same-event model comparison, so the demonstration distinguishes retained prior AI output from evidence-only replays and cases with no matching evidence or preview.
