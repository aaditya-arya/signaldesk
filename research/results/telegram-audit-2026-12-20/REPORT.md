# Last 15 Telegram deliveries ? audit, 20 December 2026

Verdict: not demonstrated reliable enough to follow as a trading signal. This is a source/timing audit, not a prediction-performance backtest. Originals and receipts remain unchanged. No message was resent.

All times IST. ?Published assertion? is the stored publisher/feed time, not independently established earliest dissemination. Event occurrence, upload, acquisition and delivery are separate.

| Receipt / company | Published assertion | Acquired | Delivered | Finding |
|---|---|---|---|---|
| 99 Minutes of the Monetary Policy Committee Meeting, December 2 to 4, 2026 | 18 Dec 17:00:00 | 18 Dec 17:17:45 | 18 Dec 17:25:58 | FAIL: minutes of Dec 2?4 meeting presented as new policy decision; page date Dec 18 is publication of minutes. |
| 98 Man Infraconstruction Limited | 18 Dec 17:15:04 | 18 Dec 17:17:40 | 18 Dec 17:23:49 | FAIL: Nov 3 contract reuploaded Dec 18; summary mixed buyback and another contract; related-party flag is true in source. |
| 97 Unitech International Ltd (531867) | 18 Dec 17:08:42 | 18 Dec 17:17:58 | 18 Dec 17:19:54 | FAIL: results for September 2025 include CIRP admission dated June 26, 2025; not a new insolvency event. |
| 96 Aksh Optifibre Ltd (532351) | 18 Dec 17:12:39 | 18 Dec 17:17:58 | 18 Dec 17:18:52 | FAIL: lender assignment dated Dec 10, with existing June CIRP and appellate supervision; not a new admission. |
| 95 Natural gas | 17 Dec 23:30:00 | Not in delivery record | 18 Dec 15:35:01 | PARTIAL: forecast window dates present, but model initialization is not publication time; prior run/data arithmetic not independently revalidated. |
| 94 Aurionpro Solutions Limited | 18 Dec 15:09:30 | 18 Dec 15:10:22 | 18 Dec 15:13:03 | FAIL: July 30 contract reuploaded Dec 18; wrong acquisition category and mixed unrelated bank contract. |
| 93 Tega Industries Limited | 18 Dec 14:06:01 | 18 Dec 14:07:14 | 18 Dec 14:08:27 | FAIL: Sep 18 event reuploaded Dec 18; INR 1,260,000,000 = 126 Cr; subsidiary/parent scope confused. |
| 92 Arshiya Ltd (506074) | 18 Dec 13:58:57 | 18 Dec 14:00:23 | 18 Dec 14:00:30 | FAIL: prior notice of 21st creditors meeting, not a new insolvency admission. |
| 91 Adani Energy Solutions Ltd (539254) | 18 Dec 12:44:02 | 18 Dec 12:45:24 | 18 Dec 12:47:27 | PARTIAL: actual PPA execution Dec 18 at 12:21 IST; source states subsidiary and 2500 MW including 750 MW greenshoe. Realization of cash flow remains conditional. |
| 90 Consolidated Construction Consortium Limited | 17 Dec 16:39:50 | 17 Dec 16:45:54 | 18 Dec 11:50:26 | PARTIAL: 403 Cr stated in source; received next day, not fresh same-session news; structured awarding/receiving roles need reconciliation. |
| 89 Neueon Corporation Limited | 18 Dec 11:35:57 | 18 Dec 11:46:32 | 18 Dec 11:48:53 | FAIL: source event date Sep 30; wrong freshness despite Dec 18 XBRL timestamp. |
| 88 Natural gas | 18 Dec 11:41:03 | Not in delivery record | 18 Dec 11:41:10 | UNVERIFIED: technical detector now disabled; delivered alert lacks full date on observed bar, raw candle calculation not revalidated here. |
| 87 Vedanta in talks with Odisha for fresh bauxite supplies at current rates | 17 Dec 19:35:55 | 18 Dec 10:41:47 | 18 Dec 11:34:59 | PARTIAL: publisher confirms first publication Dec 17 19:35 IST and disputed 5600 Cr; next-day delivery delayed 15+ hours. |
| 86 KEC International Limited | 18 Dec 11:18:10 | 18 Dec 11:26:09 | 18 Dec 11:33:30 | PARTIAL: event Dec 17 vs upload Dec 18; 2135 Cr source-supported; rendered annual-revenue comparison not backed by the alert financial_context. |
| 85 Natural gas | 17 Dec 21:00:00 | Not in delivery record | 18 Dec 10:41:53 | PARTIAL: weekly observation ending Dec 11, release asserted Dec 17, delivery Dec 18; historical EIA archive not independently retrieved in this check. |

## What was fixed

- Structured historical occurrence dates older than three days relative to upload are held for incremental-change verification, not announced as fresh. This conservative rule may hold genuinely late first disclosures; original-time discovery remains required.
- RBI minutes cannot pass the new-policy-rate fast gate.
- Existing insolvency in financial results, debt assignment and routine creditor-meeting notices cannot pass the new-admission fast gate.
- Current event summaries explicitly mixing other prospective source IDs are held. This is a narrow safeguard, not a complete semantic contamination detector.
- Explicit unscaled INR/Rs amounts render in crore/lakh, preserving existing units, GST qualifiers and foreign-currency figures. ?1,260,000,000 becomes ?126 Cr, not ?121 Cr.
- NG weather titles show absolute forecast dates; facts explain UTC calendar days and the Day 1 anchor. The timestamp is explicitly model initialization, not independently verified public availability.
- Publisher/feed timestamps now carry an explicit earliest-publication qualification.
- Renderer no longer substitutes numeric materiality-basis text for a repetitive explanation unless structured annual revenue context is available.

## Evidence and limits

Fresh source checks succeeded for all 12 noncommodity URLs: 11 matched retained bytes; RBI dynamic HTML changed hash. Exact earliest exchange dissemination was not independently retrieved for every filing; filenames and digital signatures are not proof of first public availability. Tega source explicitly states 2026-09-18 occurrence. The official issuer index also lists the September disclosure; contemporaneous reports corroborate the old event.
Three commodity messages were inspected, but their original full numerical inputs were not independently reconstructed here. EIA historical URL retrieval failed; the precise forecast run-comparison arithmetic and old technical bar calculations remain unverified. Do not count them as passes.
Latency computed from publisher assertions is not earliest-news latency. Publication-to-delivery delays and per-record acquisition delays are in audit-results.json. Old-event republishing is materially more serious than ordinary queue delay.
No API-key changes, paid services, trading, predictions, startup, Telegram delivery or database rewriting were performed.

## Retest outcome

The original noncommodity documents were replayed through the corrected importance gate without making model calls or changing delivery records. All four materially old XBRL events (Tega, Aurionpro, Man Infra and Neueon) were held; RBI minutes went to digest; the Arshiya creditors-meeting notice was suppressed; Aksh lender assignment and Unitech results were held for correct interpretation. These are regression checks of the audited cases, not independent unseen accuracy validation. Other alerts without a reusable validated assessment were held rather than manufactured into qualifying examples.

36 focused notification/financial-importance/timestamp tests passed, including exact INR conversion, historical-event gating, policy minutes, existing insolvency and production NG weather generation/rendering. The additional continuous-commodity suite exposed an existing medium-horizon test expectation mismatch (`watch` versus `developing`); its threshold logic was not changed or weakened in this work. The earliest weather fixture failed because it omitted `latest_source`; the fixture was corrected. No live financial reasoning outcome was independently validated by these software tests.

The system remains stopped. Changes take effect on the next authorized startup. No historical correction messages were automatically sent.

## Source links checked

- Tega original issuer archive: https://www.tegaindustries.com/investor/stock-exchange (lists 18 September disclosure).
- Tega Dec upload: https://nsearchives.nseindia.in/corporate/xbrl/REG30_PARA_B_19890_WebXMLFile_20261218_140600622.xml (explicit September 18 event date; INR 1,260,000,000 = ?126 Cr).
- RBI minutes: https://www.rbi.org.in/scripts/BS_PressReleaseDisplay.aspx?prid=64220 (December 2?4 meeting, published December 18).
- Vedanta: https://www.business-standard.com/companies/news/vedanta-in-talks-with-odisha-for-fresh-bauxite-supplies-at-current-rates-126121701163_1.html (first publication December 17, 19:35 IST).

NG interpretation: the December 17 18:00 UTC model run corresponds to 23:30 IST. The configured Day 1 anchor is December 18 UTC; Days 6?10 are December 23?27 and Days 11?15 are December 28?January 1. These are forecast-valid dates, not trading sessions, not a promised price-move period, and not evidence of exact model publication time. HDD means heating degree days, a temperature-demand indicator, not a gas-price prediction. Monthly LNG figures from September are lagged context, not current daily feedgas data; stale context selection remains an unresolved quality issue.
