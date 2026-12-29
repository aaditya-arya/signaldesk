# Source review and notification-bot failure audit

Reviewed 4 December 2026 against separately cloned `../research-source`, commit `18c3960` (`Audit trader-reported bot failures and backtest frozen mid-smallcap sample`). The original files remain intact for study. Read `../research-source/docs/TRADER_FAILURE_AUDIT.md`, `docs/CONTEXT.md`, `docs/VALIDATION.md`, `reports/RESULTS.md`, `reports/mid_smallcap/REPORT.md` and `reports/audit/partial_entry_probe.json` there.

## Imported scope

Adapted bounded RSS acquisition, company aliases, explicit publication versus observation times, conservative missing-data handling and prospective evidence archives. Added separate usefulness scoring, materiality/noise gates, persistent news deduplication, delivery limits and uncertain-send reservations. No source strategy, entry/exit, risk sizing, protective order, position-management or broker execution modules are imported or run. Our drift detector remains independent of news; no news veto was added to candle alerts.

## What the source studies actually establish

The fixed **15-minute EMA/ATR trading strategy** is different from our **five-minute drift notification** task. Its reported full / chronological holdout returns after assumed fees/slippage are SBIN -1.82% / -0.53%, RELIANCE -1.16% / -0.49%, HDFCBANK -0.19% / -0.10%. These are three independent accounts, not a combined portfolio.

The eight-name mid/small-cap sample was selected before price downloads, with no outcome-based replacements. Seven names traded; only JSWCEMENT had a positive full-sample baseline (+0.04%), which became negative at higher costs. All seven traded names had negative holdouts under the 30-bps slippage stress. MRF's zero trades reflected the initial notional sizing cap, not evidence of a good strategy. NUVOCO's maximum simulated entry participation was 8.729% of an entire bar's volume, illustrating optimistic fill assumptions.

Retain those losses and caveats. Current constituents create historical selection bias; approximately 60 sessions and small trade counts do not establish robustness. The news archive did not exist for those periods: **these are price-only backtests and provide no measured news-filter benefit**. None of their strategy thresholds or return estimates was transplanted into DriftWatch. No new price downloads or source backtests were executed in this integration.

## Failure checklist against our bot

Guarded means a relevant implemented check exists, not that all live outcomes are proven. N/A means no order execution exists in our notification path; it is not an execution-safety pass.

| Source audit failure | Our status | Evidence / remaining exposure |
|---|---|---|
| Forming candles and future information | Guarded in current candle detection; still needs operational checks | Angel adapter excludes forming/off-grid bars; scorer uses past prefixes. Historical review must be explicitly labelled, and screenshots can show later candles. News rejects future publication/observation times; current feeds are not a historical replay. |
| Overfitting / regime decay | Unvalidated | Synthetic tests verify rules, not visual intent or profitable forecasting. Human cutoff labels and untouched evaluation remain necessary. News usefulness has no labelled precision/recall study yet. |
| Costs, spreads and market impact | N/A for alerts; gap if traded | We send notifications, not fills/P&L. Scores imply no executable price or return. Source cost stress demonstrates why its profitable cells cannot be borrowed. |
| Thin liquidity / participation | Partial for notification relevance | Stale/zero-volume bars are handled, but market-cap selection is not a liquidity model. Nearest MCX expiry can be thin; health now distinguishes fresh from merely returned candles. No spread/depth or tradability guarantee. |
| Partial entry without stop | N/A | No entries or protective orders are submitted. The source's six-of-ten fill probe is a reproduced failure in its execution code; that code was not imported. |
| Duplicate submissions after timeout/restart | Guarded for new news worker; partial for existing drift delivery | News has singleton lock, persistent URL/headline/similarity dedup and pre-send reservations. Unknown news sends are held. Existing drift delivery marks cooldown after acknowledgement and may duplicate after an ambiguous timeout; this remains a gap. Multiple machines bypass local coordination. |
| Cancel acknowledgement versus actual cancellation | N/A | No cancel path in this notification service. |
| Stop/target race | N/A | No managed positions, stops or target orders. |
| Gap through stop or unfilled stop-limit | N/A | No protective order promises; source fill assumptions do not apply to alerts. |
| Local position versus broker mismatch | N/A | No local position book or trading account ownership. Candle/API validation is separate from portfolio reconciliation. |
| Network, stale feed, hours and dead threads | Partial | Bounded requests, retries/backoff, session boundaries, fresh-candle checks, status files and heartbeats exist. Prior equity process stopped with a stale running manifest; the system cannot be called continuously healthy from that field alone. No independent host watchdog, universal holiday calendar or automatic next-day startup. News startup/health failures are recorded; failed feeds yield no headlines. |
| Silent operational drift | Partial | Signal records, delivery message IDs, candle archives and news decisions exist. Missing alerts, missed opportunities and end-to-end latency are not fully evaluated; no p50/p99 monitoring dashboard. |
| News / regime changes | Guarded triage, unvalidated accuracy | Freshness, alias/materiality/source gates, opinion suppression, archives and delivery limits added. No semantic fact checking, verified comprehensive calendar, complete company coverage or demonstrated predictive edge. |
| Survivorship / universe bias | Gap in historical studies | Saved NSE universe uses a dated current market-cap snapshot, not historical membership. Today's nearest MCX contracts must not stand in for historical rolling contracts. |
| Overspending / correlated bots | N/A for market exposure; guarded news volume | No order spending; news limited to three per cycle / five per hour. Separate drift alerts have their own cooldown and are not counted in that news cap. |
| Treating passing tests as live certification | Not claimed | Source validation was mostly offline/public data. Our Telegram delivery acknowledgements are real operational evidence, but do not establish news quality, uninterrupted collection or profitability. |

## Integration verification

New offline tests cover useful versus unrelated/noisy/speculative news, source allowlist, future/stale/naive timestamps, bounded/DTD-free RSS, restart dedup, URL and syndicated-headline dedup, hourly limits and ambiguous Telegram timeouts. The first live dry run returned 32 RSS items with no feed failures. Two initially eligible macro stories exposed an opinion gap; added explicit forecast/commentary checks and repeated the dry run: 32 archived, **zero eligible**, zero headlines sent. This small inspection is not an accuracy benchmark. See runtime logs for later cycles and acknowledged Telegram startup, rather than treating these fixed counts as current status.
