# Aggressive developing-drift watch

The requested live early-watch profile is separate from the original confirmed detector. Configuration is in `developing-profile.json`. No entry/exit orders are generated.

It evaluates 6–12 **completed five-minute candles** (30–60 minutes of pattern) with the original 20 preceding baseline candles. With a usable previous-session baseline, the first six-candle setup can be eligible at 09:45 IST. Without prior baseline data it becomes eligible later. It does not use the unfinished current candle, predict a bottom/top, or guarantee a subsequent continuation.

Candidate smallness, slope, colour, volume, outlier, distribution and gentle-move checks use the existing scorer, with threshold 75 retained. A short-window score is not calibrated to have the same precision as the old score. New early-only recency checks require the latest three closing moves to make net directional progress of at least 15% of the window's total price progress and a directional closing extreme within the last two closes (half-tick equality tolerance). Every passing length is checked, so rejecting a stale high-scoring window does not hide another acceptable length. These parameters are explicit hypotheses, not results from label optimization.

Live alerts use `EARLY DRIFT WATCH`, with the direction of the current pattern, not “sell now” or “buy now.” Confirmed text delivery is independent of follow-up screenshots. Authoritative Angel confirmation, freshness limits, persisted deduplication/cooldowns and missing-bar checks remain active. An early signal is not promoted to confirmed after its cooldown automatically; the current deployment runs one selected profile, not both simultaneous notification streams.

## Select mode

```powershell
# New live sessions now default to developing early watch
.\.venv\Scripts\python.exe tools\live_dry_run.py --telegram --profile developing
# Collect without Telegram
.\.venv\Scripts\python.exe tools\live_dry_run.py --profile developing
# Compare against the preserved confirmed profile
.\.venv\Scripts\python.exe tools\live_dry_run.py --profile confirmed
# The main live entrypoint also supports this switch
.\.venv\Scripts\python.exe main.py --profile developing --dry-run
```

The supervisor uses this wrapper and therefore selects developing for new sessions. Existing running processes need restart. Frozen sessions retain their profile/settings unless explicitly overridden; developing source, profile settings and source fingerprint are saved with new live manifests. The confirmed core is also frozen for that session. No live engine was started during this Sunday implementation, and no bulk historical download was resumed.

## Timing audit and visual check

`tools/evaluate_early_watch.py` replayed actual saved candles chronologically for the first 100 alphabetically sorted EQ stocks in the dated current universe, 16–20 November. Each stock/day contributes its first passing cutoff per profile. The early mode produced 319 candidate stock-days; confirmed produced 209. There were 151 pairs with the same initial direction: 132 early-mode cutoffs earlier, seven equal, twelve later; median difference 35 minutes earlier. Another 28 paired stock-days had opposite initial directions. Median early pattern length was 35 minutes.

These comparisons are conditional timing measurements, not recall, precision or profitability. Different detected directions and additional candidates may be noise. Reconstructed historical prefixes also do not reproduce quote sampling, REST latency or whether the data was available in real time. Current membership/symbol selection biases remain.

Review `runtime/early-watch/2026-12-06/index.html`: 24 deterministically sampled first-early-cutoff charts, actual available full-session context, future candles hidden, gold candidate window and blue cutoff. No actual earlier live delivery is claimed. Your old labelled November/December review files and answers are preserved; old labels are not copied to new cutoffs. The new page has a distinct dataset ID. Your labels should answer whether the gradual motion appears to be forming at that marker, ignoring volume and future outcomes. This positive-selected diagnostic sample cannot establish recall; ordinary independent windows and untouched validation are still required.

The previous `paper_compare.py --developing` flag is a legacy offline **8–14-bar** pilot without the new early recency checks. Its P&L must not be attributed to this new 6–12-bar profile. The new early watch has not yet been validated as an entry strategy.
