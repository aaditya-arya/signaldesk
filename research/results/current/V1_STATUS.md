# V1 financial intelligence correction — 11 December 2026

**Operating state:** the user explicitly authorized restarting the running instance after checks. It was restarted successfully; the backend, collectors, research, historical work and existing Level 2 informational delivery are running at http://127.0.0.1:3000. Level 1 remains paused; Level 3 and trading remain disabled. This supersedes the preceding stopped-state snapshot. [Daily operating guide](../../../docs/V1.md).

## What is complete in this change

- A phase bar on each news item and its detail drawer: actual document/classification/fact/reasoning/critique/history checkpoints, queue/retry state, elapsed time, missing evidence and correction status. There is no invented completion percentage. Remaining-time ranges require at least five measured active-job durations; otherwise the UI says ETA unavailable. Retry eligibility is distinguished from a completion deadline.
- Automatic bounded correction of critique-flagged/pending-review investigations. The same two research workers devote one in four turns to repairs, preserving fresh-news priority. A correction re-inspects the original, discovers at most one relevant official same-issuer disclosure from the collected feed ledger, reuses already retained sources, and uses existing configured disclosure refresh routes where available. It corrects the event interpretation, narrows reasoning and repeats critique once. Failures remain explicit; production corrections do not loop indefinitely.
- Corrected XML preparation: namespace/context boilerplate no longer displaces transaction amounts and financial fields. A stable fact projection preserves tag names, units, context references, source hashes and a clear partial-reading scope.
- Current issuer claims are prioritized over generic lexical matches. Source/date checks remain in force. Existing facts are reused after ontology checks. Proposed investments do not establish completed ownership; distribution does not establish production; an entity name alone does not establish a subsidiary.
- Focused reasoning inputs permit qualified lightweight fallbacks when larger models are unavailable. Complete evidence/retrieval audits remain local. Smaller excerpts have explicit reading limits; qualification and citation requirements were not lowered.
- Revised assessments are appended with parent IDs and new freeze/entry times. The original records and original 35/40-event experiments are unchanged. Prior frozen news, including abstentions, can enter historical candidate retrieval with availability checks. New mapped source observations are no longer limited to events with fast facts or the original twelve companies; pending-price acquisition rotates rather than always selecting the first three symbols.

No new dashboard, charting system, market/calendar expansion, portfolio/trading feature or dependency was added. The existing interface and controls are retained.

## Real evidence and corrections

| Case | Evidence and corrected result | Operational decision |
| --- | --- | --- |
| Entero Healthcare | The XML and separately collected official board-outcome PDF establish a ₹20 crore CCPS investment in GenWorks, subject to closing conditions, expected by 31 March 2027. Conditional distribution rights and a future call option are distinct from acquiring the entire company/business. Target FY2025–26 turnover is ₹84.56 crore; PAT is −₹42.96 crore and net worth −₹37.67 crore in the provisional/unaudited figures. Parent-level earnings significance and ownership percentage remain unestablished. The final corrected hypothesis passed automatic critique with no flagged claims. | **One reviewed provisional hypothesis. Telegram withheld**: notification importance/current parent exposure is not established. No stock probability. |
| Fusion CX | The earlier reasoning incorrectly borrowed Kapston's promoter-sale record. The corrected conclusion concerns Fusion CX's designated-person sale only. The review passed; transaction scale/materiality remain incomplete. | Narrow factual conclusion, direction undetermined; no alert. |
| Cupid | Provisional LOI for a 9.287-acre plot and proposed 99-year lease for a healthcare manufacturing/logistics project. Definitive arrangements, capex, lease cost and revenue impact remain unknown. Unsupported operating-leverage claims were removed. | Narrow conditional development, direction/materiality undetermined; no alert. |
| Sundrex | The pending review completed. The retained filing describes a promoter-group purchase of 3,200 shares at ₹31.70, totaling ₹1,01,440. It does not establish a strategic shift or fundamental opportunity. | Small ownership transaction retained; no alert. |

Sources:

- [Entero original XBRL](https://nsearchives.nseindia.in/corporate/xbrl/REG30_Restructuring_22516_WebXMLFile_20261211_212358149.xml), [official board-outcome PDF](https://nsearchives.nseindia.in/corporate/ENTERO_11122026195704_BM_Outcome_Genworks.pdf).
- [Fusion CX official filing](https://nsearchives.nseindia.in/corporate/FUSIONCX_11122026215105_StockExchangeIntimationReg7withFORMCSabirAli.pdf).
- [Cupid official filing](https://nsearchives.nseindia.in/corporate/CUPID_11122026193031_Disclosure_under_Reg_30_Letter_of_Intent_WB.pdf).
- Sundrex's original URL, source hash, quotations, analysis and lineage are retained in `v1_status.json`.

The correction found the relevant Entero PDF in the actual collected ledger without a coding-agent search bridge. Reuse is explicitly recorded; it is not relabeled a fresh acquisition. The paper conclusion is conditional, not independent financial verification. The automated output's minority-investment wording must not be taken as a verified ownership percentage.

A separate deterministic replay of the retained Antelopus director-appointment filing returned suppress: routine governance/personnel update without established incremental economics. It used zero LLM calls and sent nothing. The source/hash/decision audit is in runtime/v1-review/routine-check.json.

## Measured results and limitations

The snapshot at **16:57:47 UTC / 22:27:47 IST** contains **361 retained links, 71 acquired documents, 13 fast fact records, 28 completed initial investigations and one useful reviewed provisional hypothesis**. There are 11 abstentions, 13 critique-flagged cases, no pending critique in those completed results, and additional narrow/uncertain conclusions. There are zero alert-eligible importance decisions. These are processing counts, not a nested experimental cohort, and continue changing while running.

The four selected correction cases completed automatic review; three yielded narrow/neutral conclusions and one yielded a conditional directional hypothesis. The final Entero pass took **19.497 seconds**, using Gemini 3.1 Flash-Lite for classification and reasoning. A Gemma 4 31B critique request failed; Gemini 3.5 Flash-Lite completed the fallback critique. This is a case timing, not a sustained throughput claim.

Across the retained bounded correction runs, **24 distinct submitted requests** were recorded: 15 generated responses pending application validation, five HTTP failures and four transport/response validation failures. Total measured provider request time was **210.108 seconds**; this is not total wall-clock effort or a model-quality accuracy score. Earlier attempts hit an adapter bug, oversized focused inputs and non-exact extraction quotes. Those failures are preserved. Rejected responses did not create accepted facts. See `runtime/v1-review/` for the immutable run audits.

At this snapshot, observed acquisition-to-initial-investigation median/p95 were **1,096.10 / 8,682.45 seconds, n=28**, including queue/provider delays and old runs. They must not be presented as typical remaining time for a new item. Sustained post-fix throughput is not established. The live API was checked after restart and showed actual classification and correction/reasoning phases with timestamps for running jobs.

Build, 206 tests (one skipped), 90 in-process API paths and desktop/mobile browser interactions passed. Browser replay used actual retained API responses and verified the phase bar in the news drawer; no fabricated progress/market series was added. The restart was authorized separately and verified through live API responses. All four preserved study hashes match.

## V1 is not yet declared complete

- No newly eligible highly selective Telegram intelligence alert was demonstrated. Actual held previews are in [V1_PREVIEWS.html](V1_PREVIEWS.html); they were not manually sent. A passed critique does not automatically establish notification importance.
- The four correction examples are direct corporate developments. Broader autonomous indirect company discovery from unfamiliar global news remains incompletely demonstrated; existing historical policy/rate studies remain separate evidence, not new prospective successes.
- The runtime can discover related official documents from its ledger and existing configured issuer routes. It is not an unrestricted general-web company-discovery engine; absent sources/dates and unresolved identities remain blockers.
- Future outcomes are scheduled, not fabricated. Broad prospective identity support does not establish historical continuity or corporate-action adjustments. Independent labels and validated predictive probabilities were not created.
- Frozen news memory now expands with actual assessments, but its lexical candidates are not proven economically comparable samples. Historical acquisition remains concentrated in the existing EPC setup; broader historical multi-industry backfill remains unfinished.
- Automated critique can miss errors; sources, scope and unknowns still need review. Stable daily useful output and sustained provider capacity remain to be demonstrated through operation.

These are operational/evidence limitations. **A validated stock-prediction model is not a prerequisite for V1 fundamental intelligence.** Scope remains frozen; further work should improve useful evidence-backed output and follow-up rather than add product surfaces.

Reproduce without starting services or sending Telegram:

```powershell
.venv\Scripts\python.exe -m tools.complete_v1             # audit only
.venv\Scripts\python.exe -m tools.v1_status              # measured snapshot + held previews
.venv\Scripts\python.exe -m tools.capture_product_review  # in-process API capture, workers disabled
```

`tools.complete_v1 --infer --max-calls 12` explicitly permits bounded real inference. A completed correction is reused, not repeatedly regenerated. The manual related-evidence revisit flag was used during development after fixing the evidence adapter; it is not an unattended retry policy.
