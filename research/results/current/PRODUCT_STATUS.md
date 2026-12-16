# Market workspace and operating controls — 11 December 2026

**Historical snapshot:** the subsequent [V1 correction and authorized restart](V1_STATUS.md) supersede this stopped-state report. SignalDesk was restarted after the user explicitly confirmed it. The counts and implementation notes below describe the earlier market-workspace milestone. No Telegram message, trade or predictive alert was sent during that earlier work.

## What changed

1. Restored a consistent, colorful workspace with light/dark themes, readable text, fluid card/counter/bar transitions, reduced-motion support and mobile navigation. Six primary sections: Market, Stocks in News, Calendar, Companies, Screener and Intelligence. Historical research, diagnostics, imports, outcomes and the simulator remain under Advanced.
2. Connected the main news interface to the actual collector ledger. The old Events page read a different structured-import table; `#events` now opens Stocks in News. Structured imports remain available separately.
3. Separated security-directory coverage from acquired news, quotes, financial knowledge and the experimental learning cohort. The original twelve-company research universe is preserved; it no longer limits directory search or exact listed-issuer identification in new research.
4. Added real index/sector quotes, a monitored equity subset, timestamped observations, official schedules and searchable company profiles. Profiles display available evidence and missing financial coverage explicitly. Current ISIN groups do not assert historical issuer continuity after renames or demergers.
5. Added automatic product refresh while collectors are enabled: daily bounded source/directory/calendar checks and batched SmartAPI quote checks, normally every two minutes. The frontend polls retained product views every ten seconds, animating changed values. Reading a product page does not invoke an LLM.
6. Separated collection, document acquisition, fact records, completed investigations, reviewed provisional hypotheses and alert eligibility. The intelligence view exposes abstentions, critique failures and pending critiques, with missing financial inputs in the detail drawer.
7. Added bounded second document and research workers, moved model qualification out of the research critical path, limited direct-issuer extraction to one issuer per investigation, and retained quota/cooldown/claim protections. These changes are implemented and locally checked; sustained live throughput improvement has **not** been measured because services remain stopped.
8. Added `SignalDesk.pyw` and a local `SignalDesk Control.lnk` with Start/Stop/Open dashboard/View logs. Opening the controller starts no engine. Ordinary startup serves built assets from the backend, avoiding a separate Node/Vite process. `-Development` explicitly adds Vite. Existing alert-level selections remain in force when the user starts the system.
9. Shutdown now waits for termination and polls actual process liveness before reporting failure. It reports remaining process IDs and specific errors instead of assuming a permissions problem. Only workspace-matched processes are eligible for termination.

## Actual retained data

| Measure | Count / result |
| --- | ---: |
| Current supported equity ISIN groups | 5,514 |
| Official NSE mainboard + SME security rows | 3,232 |
| BSE equity rows in the acquired traded-session file | 4,726 |
| Retained news links | 265 |
| Exact official-directory news matches | 203 |
| Acquired news documents | 53 |
| News records with deterministic fact extraction | 10 |
| Completed deep investigations | 9 |
| Completed abstentions | 3 |
| Investigations flagged by financial critique | 5 |
| Investigations awaiting critique | 1 |
| Reviewed useful hypotheses under the current gate | 0 |
| Deep jobs queued | 41 |
| Current importance decisions eligible to alert | 0 |
| Successfully acquired SmartAPI quotes | 68: 2 broad indices, 6 sector indices, 60 equities |
| Acquired upcoming calendar entries | 16 |
| Observed acquisition-to-investigation median / p95 | 201.35 / 603.60 seconds, n=9 |

Counts are a processing snapshot, not a single nested experimental cohort or model performance. Historical fast-job completion timestamps were not retained; fast latency is unmeasured, not estimated. Queue ages and hourly counts vary with the clock, including while the system is stopped.

The nine completed investigations are **not nine validated financial conclusions**. For example, Cupid's provisional land/healthcare expansion hypothesis was challenged for unsupported operating-leverage assumptions and missing capex/revenue information. The drawer preserves that critique rather than presenting the hypothesis as an established opportunity. No independently verified labels or validated predictive advantage were added.

## Sources, acquisition and reproduction

- NSE: mainboard and SME equity CSVs, official board-meeting and corporate-action endpoints.
- BSE: official 11 December 2026 equity bhavcopy, **traded-session coverage only**, not a complete listing/suspension master.
- Angel One: fresh instrument master and read-only FULL quotes. A bounded login and two quote batches returned 68/68 requested observations. The quotes were acquired after the session; each observation retains its provider timestamp and is labeled latest available rather than live.
- Raw bodies, SHA-256 provenance and acquisition timestamps are retained in `runtime/market.sqlite3`; bounded acquisition bodies also remain under `runtime/market-product/`. Failed refreshes retain older evidence explicitly, never relabel it fresh.

Commands from the project root (none starts a server):

```powershell
# Explicit replay of retained directory/calendar source bodies
.venv\Scripts\python.exe -m tools.prepare_market_product
# Explicit bounded fresh acquisition, optional real quote check
.venv\Scripts\python.exe -m tools.prepare_market_product --acquire --quotes
# Capture API results in-process, with all workers disabled
.venv\Scripts\python.exe -m tools.capture_product_review
npm.cmd run build
.venv\Scripts\python.exe -m unittest discover -s tests -q
.\tools\Start-SignalDesk.ps1 -CheckOnly
```

Machine-readable review evidence: `runtime/product-ui/actual-counts.json`, `api-snapshots.json` and `browser-results.json`. Browser checks replayed **real retained responses and production-built assets** through browser request interception; no application server, collector or LLM was started. Six routes, theme switching, news drawer/Escape, Swiggy search/profile, calendar, critique categorization and reduced motion passed without browser exceptions. Desktop 1440px and mobile 390px layouts were checked; body text is 16px. Screenshots are in the same directory. Build passed; 201 tests ran, one skipped. Startup prerequisites and repeated shutdown passed. A full new live start/stop cycle was deliberately not run under the current shutdown instruction.

## Remaining product limitations

- No completed new end-to-end investigation or measured sustained live throughput improvement in this stopped session. Provider quotas, evidence acquisition and critique still constrain useful output; more workers alone do not solve those constraints.
- No validated predictive probability or tradable advantage. Original 35/40-event studies and independent-review requirements remain unchanged.
- Price coverage is a rotating subset; movers are **not full-market rankings**. One captured point cannot form a time-series chart. Further actual observations are needed. No synthetic sparkline is drawn.
- Unusual-volume rankings remain unavailable until comparable prior-session volume, session timing and adjustment checks are acquired. Raw volume is not treated as a volume shock. Small/mid-cap market-cap classification is not yet sourced.
- BSE untraded/suspended coverage, broad historical symbol/ISIN continuity, complete BSE calendars, IPOs and payment dates remain incomplete. Board consideration and a declared corporate action are different records; schedule entries are not unique completed business events.
- Exact issuer resolution deliberately leaves ambiguous or unmatched names unresolved. Legacy hashed discovered-company IDs are not automatically merged. Some retained business claims and outcomes remain linked to older research identifiers; broad prospective outcome acquisition is still narrower than directory search.
- Most directory companies lack acquired company fundamentals. The current directory does not imply five thousand financially understood businesses. Unfamiliar-product web discovery remains limited by the existing unattended connector capabilities.
- Automatic financial critique is not independent verification. Critique-flagged outputs stay visible for research but do not qualify as useful reviewed hypotheses or Telegram intelligence.
- The desktop shortcut contains this workspace's absolute path. If the folder is moved, run `SignalDesk.pyw` with the new environment's `pythonw.exe` or recreate the shortcut. Closing the controller does not stop services; use Stop.
