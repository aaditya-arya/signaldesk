# SignalDesk commodity intelligence

## Commodity focus selected on 22 December 2026

Live research is scoped to natural gas, crude oil, gold and silver. Equity collection, volume scanning, company research and equity alerts are disabled by the saved operating focus. The saved worker intent remains stopped until the user starts the system. The commodity dashboard opens first.

Natural gas research tracks MCX contract quotes, EIA storage versus its dated five-year reference, separate pre-release expectations, GFS and ECMWF forecast revisions, heating demand, production, domestic consumption and LNG exports. Production, consumption and realized exports currently come from monthly EIA releases. Monthly observations must not be described as daily live flows. MCX quotes poll no more frequently than 30 seconds during the exchange session. Quote volume spikes, open interest, NOAA-specific forecasts and daily production or feedgas require source and coverage work.

Crude research tracks WTI and Brent references, MCX contracts, EIA crude and refined-product stocks, OPEC releases, operator disruptions and sourced geopolitical news. API inventory expectations, rig counts, China demand, strategic reserve changes and complete refinery utilization need their own verified feeds and timing checks.

For every sent commodity alert, retain the Telegram receipt time and the exact MCX contract known before sending. Observe its subsequent minute bars and record data gaps. A price move cannot establish that the alert caused it. The existing receipt observer measures a bounded two-hour window. Five-minute, 15-minute, one-hour, four-hour and next-day outcome fields must be implemented and validated before any predictive accuracy claim. Automatic trading remains disabled.

Explain what changed in commodity supply, demand or financial conditions, how it differed from market expectations, and whether the evidence changes the fundamental outlook. Record observed market reactions separately, with their own source, contract and time window.

## Operating scope

1. Collect permitted primary releases and operator notices around the clock. Keep the original publisher date or timestamp, occurrence time when provided, acquisition time, document hash and verification basis. Repeated headlines and routine watch items belong in research memory.
2. Maintain an outlook for every asset with immediate, short-term and medium-term drivers. Track what changed, what reinforced or offset the previous view, how fresh the evidence is and what remains unresolved. Use observed returns only as feedback for future research.
3. Use scheduled and deterministic checks for known events. Use hosted AI selectively when interpreting new, conflicting evidence becomes useful. The collectors, rule-based event interpretation and outlooks run with zero AI requests. SignalDesk remains on free-tier services and runs in paper mode.
4. Prioritize important updates for exact user-marked MCX contracts and active equities. Use the existing Telegram outbox, spacing, age limits, anti-duplicate controls and incident-level model failure notices.

## Benchmark and contract identity

| MCX group | Primary global reference | Other relevant context | MCX quote basis |
| --- | --- | --- | --- |
| Natural gas | NYMEX Henry Hub (NG) | TTF and Asian LNG can affect US feedgas through export demand and available capacity | INR per MMBtu |
| Crude oil | NYMEX WTI (CL) | Brent, shipping routes and physical supply | INR per barrel |
| Gold | COMEX gold (GC) and global spot gold | USD/INR, local premiums and import conditions | INR per 10 g |
| Silver | COMEX silver (SI) and global spot silver | USD/INR, industrial demand and physical basis | INR per kg |

The official MCX 2026 energy specifications use the corresponding NYMEX front-month settlement and the applicable USD/INR reference rate on the MCX last trading day. Gold and silver international prices are economic references for locally specified MCX contracts. The instrument master supplies the exact symbol, token and expiry for a position or observation. Research records source timestamps and contract identity and avoids rolling into another expiry mid-window. Daily FRED reference prices and same-date FX conversions are dated context. CME futures entitlements and synchronized overseas/MCX basis require their own observations. [MCX natural gas](https://www.mcxindia.com/products/energy/natural-gas) · [MCX crude oil](https://www.mcxindia.com/products/energy/crude-oil) · [MCX gold](https://www.mcxindia.com/products/bullion/gold) · [MCX silver](https://www.mcxindia.com/products/bullion/silver) · [CME metals](https://www.cmegroup.com/markets/metals/metals-product-guide)

## Economic transmission examples

These are interpretation examples. They represent hypothetical conditions and contain no trading probabilities.

- **Freeport LNG unexpectedly shuts down.** A verified loss of liquefaction can reduce US feedgas demand and leave more gas in the domestic market. That can weigh on Henry Hub while reduced cargo supply can support international LNG and TTF. A restoration can reverse those channels. Use the reported trains, timing and actual flows to estimate impact. The FERC listed terminal capacity is a reference, not the volume lost. A tank returning to service improves flexibility without establishing that liquefaction or feedgas increased. [Freeport newsroom](https://freeportlng.com/contact-media/newsroom) · [FERC terminal map](https://www.ferc.gov/sites/default/files/2026-11/LNG%20Maps%20for%20the%20Web%20%282026-11-17%29%20-%20Exports.pdf)
- **TTF rises 15%.** Look for evidence of additional US LNG feedgas demand, spare US export capacity and redirected cargoes before concluding Henry Hub or MCX gas should react. TTF, Henry Hub and MCX have their own balances, contracts and currency exposure.
- **A colder ten-day forecast.** A revision from 208 to 255 cumulative HDD on the same dates adds 47 HDD, or 22.6%. It can support heating demand. High storage, rising production or a forecast the market already anticipated can weaken the effect. A large ECMWF revision is worth following before GFS confirms it. Record further revisions and disagreement. A Bcf/day demand estimate requires validation on actual gas consumption.
- **An 8 Bcf tighter-than-expected gas release.** The same surprise matters more when stocks are already low relative to their seasonal reference. An ordinary injection in a comfortable balance has a different interpretation.
- **A crude build with rising net imports.** Distinguish extra incoming supply from a build caused by lower refinery runs or weak product demand. A refinery outage can reduce crude demand and tighten refined products at the same time. OPEC+ quota changes, physical production, shipping delays and SPR releases have different timelines and effects.
- **A Fed cut alongside weakening manufacturing demand.** Softer real yields and a weaker dollar can support gold. Silver shares that monetary channel while lower industrial demand can offset it. Compare with expectations at the release and observed yields and dollar moves before calling it a surprise.

## Source sequence and coverage

The first continuous sources are the Freeport LNG newsroom, Cheniere press-release feed, OFAC Recent Actions, NHC Atlantic outlook and Federal Reserve monetary releases. They run on independent 5–10 minute schedules through the permitted-source collector. Publisher notices, confirmed operating changes, regulatory changes, forecasts and historical releases carry separate evidence and urgency fields. The LNG registry records Freeport, Sabine Pass, Corpus Christi and Plaquemines capacity and geographic exposure. The capacity snapshots describe FERC’s listed plants and trains as of 17 November 2026. [Freeport](https://freeportlng.com/contact-media/newsroom) · [Cheniere](https://lngir.cheniere.com/news-events/press-releases) · [OFAC](https://ofac.treasury.gov/recent-actions) · [NHC feeds](https://www.nhc.noaa.gov/mobile/rss.html) · [Fed feeds](https://www.federalreserve.gov/feeds/feeds.htm)

For gas, track residential/commercial weather demand, power generation, dry gas production, LNG feedgas, pipelines, storage, seasonal balance, term structure, positioning and international LNG. For crude, track the US balance, WTI/Brent, OPEC+ targets and output, product inventories, refinery utilization, shipping, sanctions, demand revisions and term structure. Gold and silver share monetary catalysts. Gold also needs ETF flows, central-bank purchases and physical demand. Silver also needs solar and industrial demand, China, refining, mine supply and inventories.

Inventory and central bank release collectors follow published schedules where available. The position quote collector is designed for one broker batch per minute during the standard MCX session when there are active marked positions. Weather runs are acquired when available, CFTC is weekly context, and monthly observations keep their actual reporting period. Candidate sources include official pipeline electronic bulletin boards, Venture Global, EIA-930 power generation, Natural Gas Intelligence, RBN Energy, OPEC, IEA, public BEA/BLS releases, GDELT discovery, CME and ICE. Candidate listings convey neither access permission nor a real-time entitlement.

## Coverage and source candidates

| Commodity | Drivers to investigate | Candidate sources |
| --- | --- | --- |
| Natural gas | US weather revisions, storage, LNG exports, production, heating and cooling demand, pipeline disruptions | EIA storage and open data, NOAA CPC and GFS, ECMWF Open Data, Baker Hughes, CFTC and MCX |
| Crude oil | OPEC+ output, US inventories, global demand, refining, geopolitical restrictions and physical supply disruptions | EIA petroleum data and STEO, OPEC, IEA where accessible, JODI, Baker Hughes, PPAC and US Treasury OFAC |
| Gold | US real yields, dollar strength, Fed policy, central bank buying, ETF flows and geopolitical uncertainty | FRED, Federal Reserve, BLS, World Gold Council, CFTC, IBJA and LBMA subject to access terms |
| Silver | Gold and monetary forces, industrial and solar demand, Chinese activity, mine supply and futures positioning | FRED, Federal Reserve, BLS, Silver Institute, CFTC, IBJA and LBMA subject to access terms |

Use Angel One SmartAPI first for licensed intraday MCX observations if the account supports the contract and history. Verify instrument identity, expiry and timestamp before comparing MCX moves with Henry Hub or another global benchmark. Track USD/INR, contract rolls and local trading hours. Some candidate feeds are delayed or require permission.

## First implementation · US natural gas storage

1. The collector reads the public EIA weekly CSV. It archives the original bytes and SHA-256, retains distinct report versions, and records the official timestamp, reporting week and actual acquisition time. The US Lower 48 figures include stock, net change, implied flow and historical references. [Official EIA report](https://www.eia.gov/naturalgas/storage/)
2. The collector reads EIA's holiday calendar and uses the next date printed in the report. It converts US Eastern time to IST with time zone rules. The standard Thursday 10:30 a.m. ET release is 9:00 p.m. IST during US standard time and 8:00 p.m. during US daylight time. The next release is 17 December 2026 at 9:00 p.m. IST. EIA lists an exception on 23 December at 10:30 p.m. IST. [Official EIA schedule](https://ir.eia.gov/ngs/schedule.html)
3. A sourced estimate can be captured through the command line. To qualify for a surprise calculation, a market consensus for the same reporting week and weekly net-change measure must have been published and captured before the actual release time. Individual forecasts are retained as a distinct input. The supplied source and excerpt remain operator-reported, pending independent verification.
4. Surprise equals reported net change minus expected net change, in Bcf. A positive surprise means looser storage than expected, including a smaller draw. A negative surprise means tighter storage than expected. Total inventories relative to their five-year average provide context. The direction of the price response remains a separate observation.

The first fresh acquisition was on 15 December 2026. The 10 December EIA release reported **3,811 Bcf**, a **23 Bcf draw** and stocks **169 Bcf above** their five-year average. A post-release industry recap cites an expected 29 Bcf draw. That would imply a **+6 Bcf** looser-than-expected result. This retrospective illustration stays outside the prospective comparison because SignalDesk had no retained pre-release consensus for that week. [EIA report](https://www.eia.gov/naturalgas/storage/), [Industry recap](https://backwardata.com/briefing/2026-12-10)

Check the latest retained data at [the local natural gas endpoint](http://127.0.0.1:3000/api/commodities/natural-gas). On Windows use `.\.venv\Scripts\python.exe -m tools.commodity status` to read it, replace `status` with `refresh` for a fresh fetch, or use `expectation --help` for the expectation fields. Use `.venv/bin/python` on macOS or Linux. The module uses its own SQLite database and makes zero LLM requests for storage or scheduling.

## Market drivers and release research

| Area | What SignalDesk collects and compares |
| --- | --- |
| Natural gas | EIA storage and seasonal reference, monthly dry production and LNG export volumes, and archived NOAA GFS and ECMWF IFS temperature runs via Open-Meteo. The two weather models use the same eight equally weighted US city grid points. Each comparison uses complete, overlapping UTC dates and a 65 °F degree-day base. The sample is a regional heating and cooling proxy. |
| Crude oil | EIA commercial stocks excluding the Strategic Petroleum Reserve. Prior week stocks come from the same release archive. The historical same-week median uses available observations from the previous five years. Production and other tabulated EIA fields provide balance-sheet context. |
| Gold and silver | FRED real yields, broad dollar, effective federal funds rate and USD/INR, plus CFTC futures-only positions for COMEX gold and silver, NYMEX natural gas and physical WTI. The data show dated changes in financial conditions and positioning. |
| Calendar | EIA gas and crude weekly releases with holiday exceptions in IST, EIA STEO dates, and FOMC meeting dates. The BLS and OPEC collector reports publisher access failures. A small set of calendar entries reviewed against the official pages is marked as manually verified. |

The [commodities endpoint](http://127.0.0.1:3000/api/commodities) and [Engine diagnostics](http://127.0.0.1:3000/#engine) show source and stage status. Use `.\.venv\Scripts\python.exe -m tools.commodity overview` for retained JSON or `refresh-all` for a fresh collection. The application polls each source independently and preserves the last successful response if a feed fails.

- **Before release.** The upcoming EIA date is paired with available dated forecasts. The first automatically captured forecast was Arc Research’s **71.4 Bcf withdrawal** for the week ending 11 December. It is an individual model estimate. The source date is conservatively bounded to the end of the US Eastern day. A sourced, pre-release market consensus remains a separate input to the surprise calculation. [Arc Research natural gas](https://www.getarcresearch.com/commodities/natural-gas)
- **At release.** Capture actual EIA stocks and their weekly change. Crude’s latest collected result was a **2.361 million barrel build** to **424.555 million barrels**, for the week ending 4 December. The subsequent release is scheduled for **16 December at 9:00 p.m. IST**. [EIA petroleum report](https://www.eia.gov/petroleum/supply/weekly/), [Release schedule](https://www.eia.gov/petroleum/supply/weekly/schedule.php)
- **After the market window.** Use one dated MCX contract from Angel One’s instrument master throughout the observation. Compare the close immediately before release with the close 30 minutes later, requiring all exact, traded five-minute bars in between. The first verified windows returned **+0.69%** for December natural gas after the 10 December release and **−0.73%** for December crude after the 9 December scheduled release. These are observed moves. The research view only joins forecast runs captured before the event. [Angel One historical data API](https://smartapi.angelone.in/docs/Instruments)

## Telegram importance

Qualifying updates use headings such as **Commodity ? Natural Gas**. They carry the benchmark, observed fact, economic mechanism, uncertainty and source. Importance, evidence confidence, direction, urgency and horizon are stored separately. The initial contextual rules are explicit research preferences and remain subject to validation.

- Gas keeps the 15 Bcf surprise feature. A tighter surprise of at least 8 Bcf can also qualify when stocks are at least 5% below their five-year average. Expectations must have been captured before release.
- Crude uses a captured consensus when available. A surprise of at least 4 million barrels can qualify when product inventories do not contradict it. A seasonal difference of at least 3 million barrels requires corroborating gasoline and distillate changes. A seasonal comparison is labelled accordingly. Missing prior-period data remains unknown.
- Weather can qualify on a single large near-term revision. Two-model confirmation, relative revision, storage tightness and lead time inform importance. Opposing models are labelled mixed. Medium-term revisions remain watch items until supported by nearer-term evidence.
- Official confirmed LNG operating disruptions and restorations can qualify when their source publication time and facility identity are established. Capacity, actual flow loss and duration stay unknown unless the source establishes them.
- Fed decisions and sanctions licences are retained as research context. Conditional active-position risk can justify a preliminary notice. A policy decision alone does not establish an unexpected change in actual yields, physical supply or prices.
- Daily FRED macro observations and weekly CFTC positioning are slower context. Commodity numerical calculations continue during hosted AI outages.

Gas storage and crude inventories retain separate release workers and saved publisher schedules. Continuous primary news sources have independent workers. Active equity and commodity risk comes first in the shared Telegram queue, followed by time-sensitive inventory releases. Other eligible alerts use their age in the outbox. When active positions exist, up to four slots within the saved daily cap are reserved for position risk. A reached limit is persisted as a visible delivery-capacity state. Saved daily limits and delivery spacing still apply.

Manually register a position using the authenticated existing monitoring API with an exact MCX futures symbol at `PUT /api/monitoring/commodity-positions/{symbol}`, or the private Telegram command `/long MCX:EXACT_SYMBOL` or `/short MCX:EXACT_SYMBOL`. Positions retain the broker token and expiry and use the existing thesis and revision records. Quotes use the existing SmartAPI client and label stale or missing feed timestamps. Expiry reminders occur five, two and zero calendar days before expiry. Mark exits explicitly through monitoring.

Outlook snapshots preserve per-driver evidence and horizon, opposing factors, additions and retired factors. A terminal restoration supersedes the preceding outage at the same facility. Old unresolved outages require current operating-status verification. The read-only commodities endpoint exposes history, acquired news and source status.

Telegram shows a single source time when available. The gas CSV provides its publication timestamp. Crude uses the labelled EIA schedule, and weather uses the labelled forecast run time. FRED and CFTC alert observations show their data date when the publication time is missing. Receipt times stay in the research records for latency measurement.

## Implementation status and unresolved coverage

Implemented in the existing pipeline are the benchmark registry, five primary news collectors, versioned population-weighted weather runs, fixed-date forecast windows, contextual importance, broader EIA balance extraction, source-backed facility references, persistent outlook snapshots, exact-contract monitoring, shared position-risk priority and general news outcome observations over 5, 30 and 60 minutes where complete MCX data exists.

The first live acquisition check retrieved real Fed decisions, OFAC energy-related notices and Freeport's tank-restoration statement. GFS and ECMWF yielded 15 and 14 shared forecast days respectively using the new sampling version. These source checks establish access and calculation. Historical articles stay historical and cannot qualify as fresh breaking alerts.

Still requiring acquisition or validation are an automatic pre-release consensus feed, daily LNG feedgas and production measurements, pipeline bulletin adapters, hourly power-generation data, demand-weighted weather grids, ensemble/extended-range forecasts, a validated HDD/CDD-to-Bcf/day model, OPEC+ actual production, real-time global futures and FX entitlements, term structure, gold ETF and central-bank flows, silver physical/industrial series, next-session commodity outcomes and validated commodity prediction models. Missing physical inputs stay explicit.

BLS calendars and OPEC pages returned HTTP 403 in the source check. Candidate pipeline URLs tested returned 404 and need verified current adapters. The free EIA data API requires a registered key for hourly power queries. CME public quotes are delayed and access-restricted in this environment. Exact MCX contracts can be checked through the existing broker entitlement. [EIA API registration](https://www.eia.gov/opendata/register.php) ? [CME delayed data](https://www.cmegroup.com/trading/about-all-delayed-quotes.html)

Weather data comes from the Open-Meteo Single Runs API for personal non-commercial research. The model horizons differ and incomplete windows stay unavailable. Population weights come from the Census division table. FRED provides dated macro and spot references. CFTC provides delayed position observations. [Open-Meteo](https://open-meteo.com/en/docs/single-runs-api) ? [Census divisions](https://tigerweb.geo.census.gov/tigerwebmain/Files/acs25/tigerweb_acs25_division_2020_tab20_us.html) ? [FRED](https://fred.stlouisfed.org/) ? [CFTC](https://publicreporting.cftc.gov/stories/s/Disaggregated-Futures-Only/ubmb-6exi/)


## Live verification on 15 December 2026

The deployed backend exposes the five continuous source collectors, archived outlooks and nine-division weather sample. The acquisition pass retained 45 official publisher records. Six had a supported deterministic interpretation, including Fed decisions, an OFAC energy notice and Freeport's storage-tank restoration. The new weather sample retained two comparable runs per model, with 15 shared GFS days and 14 shared ECMWF days. No fresh high-importance commodity item qualified during that verification.

The speed investigation found an outcome loop repeatedly rebuilding the security directory across more than 10,000 pending outcome tasks. A local 20-check comparison measured 3.094 seconds with repeated lookup and 0.064 seconds using a single directory snapshot. The daemon now checks 200 least-recently-checked outcomes per batch and yields before the next pass. Broker acquisition runs in a separate worker and HTTP downloads have an overall deadline. On the actual restarted daemon, a 200-task outcome batch completed and the experimental feedback sync ran successfully. The stored observed total was 16, with verified-label promotion still zero.

The broker MCX quote probe waited on instrument-master transfer and did not establish live quote access for all four commodities. Exact-contract observation and quote code therefore still requires that live entitlement demonstration. The source status endpoint exposes the failure and retains the prior dated evidence.

The authenticated monitoring API and Telegram commands allow the user to enter exact-contract positions. No user position was fabricated during verification. The saved Telegram daily limit and spacing remain in force, with a documented reserve for active-position risk.


The continuation speed fix also moved per-card progress calculation after news pagination and replaced repeated news-history searches with an event lookup. The dashboard status endpoint serializes its JSON directly. On the final deployed process the version endpoint responded in 0.28 seconds and the six-card news request in 4.34 seconds during active workers. Background queues and source latency still affect completion time. These measurements describe specific local requests.
