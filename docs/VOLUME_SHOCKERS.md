# Volume Shockers — active workflow

The default workspace loads persisted rankings immediately, including while NSE is closed. It resolves the latest completed session from the 2026 NSE calendar (CMTR71775), then loads 21 official daily Bhavcopies: the observation session and up to 20 preceding sessions. Missing files are reported, never interpreted as proof of an exchange holiday. The November 8 Muhurat exception is recognised; its nonstandard candle grid does not qualify as a complete regular-session intraday baseline. Calendar coverage beyond 2026 needs an official update.

The universe is every identified NSE identity above ₹600 crore in the saved AMFI June 30, 2026 average-capitalisation snapshot, including otherwise unmatched cap-source symbols for daily coverage. This is **not current spot market capitalisation**. Missing identities, no matching daily rows and absent broker tokens are explicit gaps; REIT/other-unit identities in the original cap source are not silently claimed as ordinary equity coverage.

## Scanning

- Left: positive change of at least 3% from previous close and relative volume of at least 2. Daily replay uses completed-session volume divided by the mean of up to 20 strictly earlier sessions, minimum five. Live screening uses cumulative volume through equivalent closed five-minute bars in at least five complete prior sessions. Quote volume and compared closed-bar volume are separate fields. A missing aligned baseline cannot qualify a stock.
- Right: at least 12 closed candles; recent-window gain ≥0.8%, nondecreasing-close proportion ≥60%, maximum pullback ≤1%, path efficiency ≥35%, no single positive bar contributing over half of total positive increments, and nonzero volume in at least 80% of candles. The recent window is at most 24 bars. Volume can taper, including after an outlier. These transparent screening defaults are not validated predictive rules or evidence of institutional ownership.
- Intraday histories use SmartAPI FIVE_MINUTE requests, persistent per-issuer/session caches, existing provider pacing and retry backoff. Completed-session caches are immutable; current-session data refreshes at most once per five-minute interval. The worker progressively acquires every daily-positive issuer with a resolved broker token, prioritising shocks first. Full right-side coverage is therefore progressive and explicitly counted.

## Research and delivery

Only selected issuers enter document/reasoning jobs. Recent material developments are processed first; three yearly index slices progressively build an issuer archive. Retained documents and frozen analyses are reused before downloading again. Each source is hash checked. Original exchange publication timestamps bound document eligibility; exact source excerpts remain distinguishable from verified financial facts. Cache keys include source hash and knowledge cutoff.

Financial briefs distinguish direction, materiality, novelty, evidence quality, critique and essential unknowns. Missing company-graph claims no longer automatically block a **direct, officially identified issuer** from reasoning over its own filing. Indirect connections still need exposure evidence. Claims from the event's own source can be retrieved at exactly its publication timestamp; unrelated same-time or future claims remain excluded. All model output still passes citation and critique validation.

A single financial interpretation uses the existing qualified model router and bounded call budget. Transport/timeouts may receive one delayed application retry; evidence-rejected output is not endlessly retried. Pending evidence-only previews can later be analysed; successful analyses are not rerun. A frozen old assessment is labelled reuse, not independent correctness validation.

Historical snapshots and their research previews **never send Telegram**. The delivery SQL independently rejects replay selection. Live Level 1/2 delivery continues to require a fresh selected ticker plus existing source, financial-importance, novelty, critique, age and deduplication checks. Predictions and trading stay disabled.

The old pattern/commodity workers remain excluded from the active worker set. The legacy manual scan endpoint returns 409 while this mode is enabled. Source and archives remain available for rollback; required parsers and data have not been deleted.

## Reproduce and inspect

```powershell
.\.venv\Scripts\python.exe -m tools.replay_volume_shockers
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\Start-SignalDesk.ps1 -OpenDashboard
```

Replay uses only candles closed by each observation cutoff. Its acquired intraday subset was prioritised using completed-day results, so it is **not an unbiased full-market historical backtest**. The dated universe also has survivorship limitations. LLM historical reconstructions cannot eliminate pretrained future knowledge. No predictive accuracy is claimed.

See `research/results/volume-shockers-2026-12-18/REPORT.md` for actual evidence and unresolved limitations. No historical message was sent. No databases, original research, dependencies or required archives were moved to junk in this completion step.
