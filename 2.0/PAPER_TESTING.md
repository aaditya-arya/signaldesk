# Intraday paper experiment and alert timing

No real orders or money are used. `driftwatch/paper.py` has no broker imports. The implemented runner is **offline chronological replay**, not an active live forward paper trader. Live forward deployment still needs an authoritative candle feed for open virtual positions and persistent position/session recovery; it is not enabled here.

## Timing changes

`fast_text_alerts` is enabled in `config.json` and the Telegram live wrapper. The flow is now **authoritative candle confirmation → immediate Telegram text → separate bounded screenshot queue**. A failed/slow screenshot does not prevent the initial text. Text says “pattern detected, not an entry instruction.” This removes chart capture from the critical alert path, but does not guarantee instant delivery or remove REST/network/Telegram latency. Existing processes require restart to load changed code/configuration.

Text-send intents persist before HTTP in `fast-text.sqlite3` under the session runtime. Unknown/pending sends suppress retries for that token/direction until manual reconciliation, including later cutoffs. This can lose notifications after a crash before sending, but avoids blindly duplicating a possibly delivered message. Successful text marks the existing cooldown; follow-up photos do not create a second signal. Background warm-up yields while confirmations are queued, and repeated screening reuses unchanged candle results instead of recalculating all lengths every two seconds. Actual confirmation still uses fresh Angel OHLCV.

The recorded-session audit in `runtime/drift-review/2026-12-06/earliest-signal-audit.json` found earlier passing cutoffs in 16 of 23 cases (median difference across all cases five minutes). These are reconstructed archived prefixes, not proof the same candles/quote samples were available then, nor proof humans would accept those earlier patterns. Current 15–30-bar confirmation still needs at least 75 minutes of pattern candles. This pattern-duration constraint cannot be removed just by speeding up delivery.

An **offline-only 8–14-bar developing candidate** is available for testing earlier recognition. Its scores/precision are unvalidated and not directly comparable with the confirmed-window score. Live detector windows and threshold were not changed. Review earlier cutoff examples before enabling developing alerts.

## Entry rules used in the paper prototype

Two independent virtual accounts receive the same chronological, pivot-qualified setups:

1. Immediate baseline: enter at the first actual five-minute bar open after signal availability (candle close plus an eight-second availability assumption).
2. Wick pullback: after DOWN, short on a bounce near an earlier confirmed upper wick, one tick below that high. Mirror after UP: buy one tick above an earlier lower wick.

The precise provisional interpretation chooses the **most recent confirmed swing wick** in the last 20 candles, with two completed neighbours on each side, excluding the newest candles. A short pivot must be above current price and have an actual upper wick; a long pivot must be below current price and have a lower wick. Confirmation uses only candles available at the setup cutoff. If no qualifying pivot exists, neither account invents an entry. This operationalizes the agreed ₹101 high / ₹100.95 short example for a ₹0.05 tick; the swing-selection rule remains a research hypothesis.

Research defaults in `paper-config.json`: ₹100,000 starting cash, ₹250 planned risk including normal-stop costs/slippage, ₹10,000 notional cap, no leverage, one position or pending order per account, at most three trades/day, ₹750 realized daily-loss cutoff, pending limit expiry 30 minutes, last entries before 15:00, square-off at the 15:15 bar open. Stop is beyond the pivot by the larger of two ticks or 0.25× recent median true range; target is 2× entry-to-stop price risk. Gap losses can exceed planned risk. These are explicit provisional assumptions, not validated optimums or recommendations.

Prices cannot fill before the decision; missing executable bars, gaps in the archive, unresolved positions and intrabar fill/exit ambiguity are flagged rather than assigned invented P&L. Stops take precedence when both stop and target are touched in a later bar. Limit-touch fills are only an OHLC approximation, without quote depth, queue position, partial fills or exact execution latency. An unresolved position/pending exposure blocks further trades in that virtual account for the day. Reported ending realized cash is not final equity when exposure remains unresolved.

## Costs

As requested, fixed **₹20 per executed order**: ₹40 for one entry plus one exit, before other charges. Simulated cancellation or an unfilled order has no execution brokerage. This fixed assumption can exceed the actual Angel capped plan on small trades.

NSE equity intraday only: sell-side STT 0.025%, buy-side stamp 0.003%, SEBI ₹10/crore turnover, 18% GST on modeled brokerage/service levies. Since 1 March 2026, exchange ₹306.99/crore and IPFT ₹0.01/crore, both sides; before that, from 1 October 2024, ₹297 and ₹10/crore respectively. The cost module rejects dates outside its stated schedule rather than silently applying current rates forever. Slippage assumption is five bps adverse on market entry/exit; a simulated limit fill never violates its limit. STT is rounded to rupees and fee components to paise for this trade-level model; actual aggregated contract-note rounding/account-specific charges can differ. No DP charges for squared-off intraday positions; penalties, broker auto-square-off, calls/trades or failed-delivery charges are not modeled. Rates do not apply to MCX or F&O.

Sources checked: [Angel pricing](https://www.angelone.in/exchange-transaction-charges), [NSE circular FA73061](https://nsearchives.nseindia.com/content/circulars/FA73061.pdf). Actual intraday eligibility of every EQ stock is not verified merely by its series.

## Reproduce

```powershell
.\.venv\Scripts\python.exe tools\paper_compare.py --cache runtime/week/2026-11-16_2026-11-20 --output runtime/paper/NEW_CURRENT --limit 20
.\.venv\Scripts\python.exe tools\paper_compare.py --cache runtime/week/2026-11-16_2026-11-20 --output runtime/paper/NEW_DEVELOPING --limit 20 --developing
```

The pilot uses the first 20 alphabetically sorted current-universe EQ names, with no outcome-based replacements; each day/stock contributes its **first** passing window, never best-of-day. Accounts process candidates globally in chronological order with the above capital/risk limits. Current-universe selection is biased historically; this small reused sample is not a holdout.

Current-window pilot (`runtime/paper/pilot-current-v2-2026-12-06/report.json`): immediate mode eight closed trades, realized -₹726.41, two unresolved missing-bar exposures; wick mode one closed trade, realized -₹59.79, three ambiguous entry bars, nine no-fills. Developing-window pilot: four immediate closed trades, realized -₹243.06 with unresolved exposures; one wick closed trade, realized -₹82.04, with ambiguous entries. These sparse, incomplete ledgers cannot establish that either entry style or earlier detector is better. Full settings, statuses and per-trade cost breakdowns are stored with the reports.

Next: verify earlier cutoffs visually, acquire complete small-session follow-through data, agree/freeze the provisional swing/stop/exit rules, then forward-test both accounts on the same authoritative live data. Keep pattern agreement, alert latency, fill realism and net trading performance as separate measurements.
