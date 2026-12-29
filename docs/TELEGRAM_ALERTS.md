# Current short-message format

Company alerts: issuer/ticker and direction, source publication time, what happened, why it matters, one main risk, optional sourced historical comparison, source link and evaluator attribution when available. Explicit unscaled INR values are displayed in crore/lakh; currency and GST qualifiers remain intact.

Commodity alerts: commodity and catalyst, correctly labelled source/model time, key data, why it matters, one contrary factor plus an essential evidence gap when needed, source link. Forecasts show absolute UTC calendar-date windows, not unexplained trading-day counts. Model initialization is not independently established first public availability. HDD/CDD are heating/cooling-demand indicators, not price predictions. Long supporting-factor lists, generic monitoring lists and unrelated quote/FX lines are omitted. Detailed assessments stay in retained records.

The earlier upload-versus-event-date, policy-minutes and existing-insolvency safeguards still apply. This is a shorter presentation, not a relaxed eligibility policy or evidence of predictive accuracy. See research/results/telegram-audit-2026-12-20/SHORT_PREVIEWS.md. Those formatting fixtures are explicitly fictional; retained-message retests are separately marked. No external messages were sent.

---

# How SignalDesk decides what reaches Telegram

## Where an announcement can stop

| Step | What SignalDesk checks |
|---|---|
| Collect and triage | Exchange, regulator, government and news feeds provide leads. SignalDesk records the source time, checks for repeats and filters routine administration and standalone technical commentary. An item can appear in the news view without qualifying for a message. |
| Read the original | The fast worker opens the filing, resolves the issuer and extracts supported facts. A clear development such as a confirmed business milestone can qualify for a Level 1 informational alert. An ordinary contract usually goes to research. A tender bid and an awarded contract are different stages. |
| Investigate and critique | The research worker assesses what changed, who is exposed, how it affects the business, whether it adds new information and which assumptions remain. A Level 2 alert requires a supported development and a completed automated critique without unsupported claims. Unclear cases stay in research, and unavailable models defer work. |
| Deliver | The outbox checks the enabled alert level, current policy version, age, duplicates, spacing and daily cap. Delivery records the provider receipt. A completed investigation can still end in no notification. |

Order value relative to revenue is context. No fixed 15% order/revenue cutoff controls delivery. The catalyst score helps schedule personal research. Alerts do not require a historical comparable or a market probability. Active positions and tracked catalysts get priority while source checks still apply.

## Reading the alert times

The message body shows the original exchange or publisher timestamp, when the feed item arrived, and when SignalDesk received the source document. Times include seconds in IST. An unresolved publication time is shown as unavailable. Commodity timing distinguishes EIA publication, scheduled release, forecast run, data observation date and source receipt. Telegram's own message timestamp is the time the bot sent the alert.

## 14 December 2026 check, around 7:21 p.m. IST

- The last recorded message was **Sar Televenture**, a Level 2 acquisition alert. The exchange feed timestamp was **3:17:52 p.m. IST**, SignalDesk acquired it at **3:18:34 p.m.**, and Telegram accepted message **104** at **3:20:42 p.m.** The provider receipt shows acceptance by Telegram. [Original filing](https://nsearchives.nseindia.in/corporate/SARTELEVENTURE2023_14122026151712_Stock_Exchange_Disclosure.pdf)
- SignalDesk retained **788 new source links since 3 p.m. IST**. Of **256 pending deep investigations** from that window, **248** recorded no qualified model available at the time of routing. **29** deep investigations had a failed state, mainly invalid output or citation validation. The outbox was empty. Telegram and Levels 1 and 2 were enabled. The cap was **20 daily messages**, **60 seconds** between alerts and **24 hours** maximum news age. The log showed **12 sent messages** against the cap.
- RITES illustrates a separate blocker. The contract entered research, but the critique held the claim that it represented incremental business. The filing did not establish whether it replaced expiring agreements. [RITES filing](https://nsearchives.nseindia.in/corporate/RITES_14122026153058_IntimationSigned.pdf)

## Commodity sources to evaluate

| Commodity | Indian reference | Global price or catalyst source |
|---|---|---|
| Gold and silver | [IBJA AM and PM bullion rates](https://ibjarates.com/index.html) for domestic spot reference. [MCX end-of-day files](https://www.mcxindia.com/market-data/bhavcopy) for Indian futures. | [LBMA benchmarks](https://www.lbma.org.uk/prices-and-data/about-lbma-dauly-auction-prices), subject to [ICE data licensing](https://www.ice.com/iba/about). |
| Crude oil | [MCX end-of-day files](https://www.mcxindia.com/market-data/bhavcopy) for Indian futures and [PPAC prices](https://ppac.gov.in/prices/petroleum-prices-and-under-recoveries) for Indian crude context. | [EIA Open Data](https://www.eia.gov/opendata/) for Brent and WTI. [EIA releases](https://ir.eia.gov/) for scheduled US inventory data. |
| Natural gas | [MCX end-of-day files](https://www.mcxindia.com/market-data/bhavcopy) for Indian futures and [PPAC domestic gas notices](https://ppac.gov.in/natural-gas/gas-price) for applicable Indian prices. | [EIA Open Data](https://www.eia.gov/opendata/) for Henry Hub and [EIA releases](https://ir.eia.gov/) for US storage. |

Angel One documents MCX support in [SmartAPI](https://smartapi.angelone.in/docs/MarketData). SignalDesk's current market-data client permits NSE and BSE. Intraday MCX monitoring would require integration and a check of the existing account's access and limits.

Keep each series distinct by market, currency, unit, timestamp and contract expiry. Start with scheduled price observations and releases. For a company-specific alert, establish the issuer's exposure and account for hedging and cost pass-through before assigning a business direction.

## Model service errors

Google's HTTP 503 means the generation service was temporarily unavailable. The provider can return it even when the project has quota left. SignalDesk stores provider overload separately from HTTP 429 quota responses and from its own daily request counters. [Google's troubleshooting guide](https://aistudio.google.com/docs/troubleshooting)

For live research, a 503 or timeout now puts that model on a shared cooldown. The worker tries the next qualified model immediately. Repeated failures increase the cooldown, and a successful generation clears the failure streak. When all compatible models are blocked, the job keeps its place with a retry time. Source collection, deterministic filing checks and Telegram delivery continue independently.

On 15 December the key authenticated successfully, but Gemma 4 26B returned an HTTP 503 citing high demand. The Gemma 4 31B and Gemini 4 Hydrogen probes timed out. The fallback models were left unqualified for classification. Several existing classifiers had reached SignalDesk’s local daily safety caps, scheduled to reset at 1:30 p.m. IST that day.
