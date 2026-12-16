# Live paper-research launch — actual results

Snapshot: 2026-12-11T12:37:41.485689+00:00. User-authorized continuous operation, separate from the earlier stopped-only research phase.

Dashboard: **http://127.0.0.1:3000/#engine**. Vite: **http://127.0.0.1:5173/#engine**. Both URLs returned HTTP 200; the built dashboard was also rendered in headless Edge and inspected.

Backend PID **23244**; frontend PID **7292**. Collection, fast extraction, deep research, delivery and maintenance are separate threads in the backend. The legacy bulk acquisition engine is stopped.

| Operational measure | Actual result |
| --- | ---: |
| Distinct retained source links | 111 |
| Official news records ready | 4 |
| Source links with unusable publication times quarantined | 22 |
| Connectivity messages confirmed | 1 |
| Real informational messages confirmed | 4 |
| Pending / completed deep investigations | 15 / 0 |
| Complete experimental historical records | 40 |
| Independently verified labels | 0 |
| Predictive alerts / real trades | 0 / 0 |

Counts are source-link and task counts, not unique verified corporate economic events. Repeated feed links are deduplicated. The connectivity message is excluded from the informational-alert count. All source bytes, publication/acquisition times, exclusions and deferred work are retained.

## Sources and delivery

| Source | Latest feed items | State |
| --- | ---: | --- |
| NSE | 100 | acquired_index |
| RBI | 10 | acquired_index |
| PIB | 20 | acquired_index |

NSE polls every five minutes; RBI and PIB every fifteen minutes, with persistent failure backoff. PIB lacks reliable publication assertions, so those items remain quarantined. Its successful feed acquisition does not make them alert-eligible. BSE/general unfamiliar-company search are still unavailable.

Confirmed real informational deliveries (original official links):

- Level 1: Directions under Section 35A read with Section 56 of the Banking Regulation Act, 1949 – Loknete R.D. (Appa) Kshirsagar Sahakari Bank Ltd., Niphad, Tal. Niphad, Dist. Nashik – Extension of Period — [official source](https://www.rbi.org.in/scripts/BS_PressReleaseDisplay.aspx?prid=64177).
- Level 1: Reserve Bank of India imposes monetary penalty on Consolidated Finvest and Holdings Limited — [official source](https://www.rbi.org.in/scripts/BS_PressReleaseDisplay.aspx?prid=64181).
- Level 1: Reserve Bank of India imposes monetary penalty on SRG Housing Finance Limited — [official source](https://www.rbi.org.in/scripts/BS_PressReleaseDisplay.aspx?prid=64183).
- Level 1: Reserve Bank of India imposes monetary penalty on Globe Fincap Limited — [official source](https://www.rbi.org.in/scripts/BS_PressReleaseDisplay.aspx?prid=64184).

These messages report official disclosures and excerpts, not financial materiality, a recommendation or a market forecast. No current revenue denominator or order/revenue ratio was invented. Levels 1 and 2 are enabled independently; Level 2 also requires source-backed reasoning and a completed critique without flagged unsupported claims. Level 3 is blocked in controls and the delivery queue.

## What works and what remains unproved

- Live acquisition, deterministic source triage, separate queues, official-document processing, real informational Telegram delivery and the existing dashboard were exercised. Pausing/resuming through authenticated controls and stopping/restarting processes preserved news, queued work and sent receipts. The connectivity test was not resent.
- Qualified economic-reasoning models hit local daily free-tier safety limits. Deep investigations remain queued for recovery; no successful new live Level 2 hypothesis is claimed. Unqualified Gemma models are not used merely to avoid the block. Capacity is a local estimate and cannot account for all other project clients.
- Historical maintenance acquired an underrepresented-company index and processed its document queue. The first eligibility refresh found 40 eligible rows and zero new eligible rows, correctly skipping refitting. Index/document growth is not counted as new complete learning data. Original 35- and expanded 40-event study files remain preserved.
- Prospective assessment/outcome scheduling, completed five-minute/daily-bar acquisition and the observer are wired into maintenance, with post-freeze entry and strict session alignment. This launch has no completed prospective market outcomes. Fresh broker acquisition is not claimed until an eligible identified company task actually requests and retains it. Unknown listing identity, corporate actions, sector fit and execution realism remain limitations.
- Unknown Telegram receipts are held for inspection instead of automatic resending. Definitive throttling retries are bounded. Daily caps, spacing and age checks prevent uncontrolled backlog delivery.
- No validated predictor, independently verified label, calibrated probability, automatic model promotion, trading, paid billing or external hosting was added.

## Operate

```powershell
.\tools\Start-SignalDesk.ps1
.venv\Scripts\python.exe -m tools.live_control --collectors on --research on --historical on --telegram on
# Choose alert levels independently
.venv\Scripts\python.exe -m tools.live_control --level1 on --level2 off
# Shutdown this workspace
.\tools\Stop-SignalDesk.ps1
```

Do not run the start helper over the currently running service. Stop preserves paused controls; a later startup requires explicit resume. Foreground backend command: `.venv\Scripts\python.exe -m tools.run_live`; Vite: `npm run dev -- --host 127.0.0.1 --port 5173 --strictPort`. Full controls, thresholds, paths and limitations: [docs/LIVE_PAPER.md](../../../docs/LIVE_PAPER.md). Keep the application running and the computer awake; no Windows startup service was installed.

Verification: 175 unit tests run, 174 passed and one skipped; production frontend build passed. Software tests are not financial-validation results. `live_paper.json` contains exact live counts, process IDs, sources, quotas, receipts and study hashes at this snapshot. Recreate it with `.venv\Scripts\python.exe -m tools.report_live_paper` while the service is running.
