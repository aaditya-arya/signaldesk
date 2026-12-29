# SignalDesk current production investigation - 28 December 2026

**Acceptance: partially demonstrated; deeper intelligence is not fully restored.** Current AWS evidence establishes repaired acquisition/processing, independent market discovery and actual Telegram delivery. It does not establish completed institutional financial investigation, reliable causal explanations across every asset, or calibrated forecast/target accuracy.

The investigation used the existing pinned Tailscale connection to the existing SignalDesk instance. Production data, source history, operating intent, credentials, private networking, Telegram formatting and Level 3/trading controls were preserved. No orders or paid infrastructure were introduced.

## Current installed state

Earlier investigation snapshot: 28 Dec 2026 16:40:19 IST. That snapshot covers the preceding 48 hours; counts from earlier snapshots have their own cutoffs. The later correction release and acceptance evidence are recorded below.
Loaded backend: ce83f6a012d8e24900e7; disk backend: ce83f6a012d8e24900e7; matches: True. Local/production Python hash mismatches: 0.
Final archive: a29c54c3006139e202674b9ed748be89b58243a3a3342ede839ea385275e0ead; 168 verified package files. Controlled updates used consistent database backups and automatic code rollback. Dependency manifests did not change. Saved RUNNING intent was preserved.

Validation: release suite 197 tests and 6 subtests passed; subsequent source, attribution and bounded-retry changes additionally passed 76 focused checks. Frontend production build passed. These checks support the deployment but are not the intelligence acceptance criterion.

## Market-notification correction release

The correction was deployed through the existing code-only updater at **28 Dec 2026 17:29 IST**. The 169-file archive SHA-256 is `1f9332e87c72e7fe45c288a85335ab4c53e273814ee110e61d22354ba3ca04c0`. The updater made backup `/opt/signaldesk-backups/update-20261228T115818Z-995365ce`, preserved **RUNNING** intent, passed collection acceptance, and reported healthy service. Post-deployment diagnostics at 17:31 IST confirm loaded and on-disk backend `d87bf4d688e28a40d8d9`, no restart required, and no service restarts. The deployed [independent-intelligence module](server/independent_intelligence.py) checksum matched the workspace.

The deployed policy keeps price/volume observations as dashboard/background-investigation triggers. A company-movement investigation can enqueue a Telegram message only after a recent retained non-market source is hash-verified and exactly cited, the issuer resolves to an official identity, the financial review completes with no unsupported claims, and the same-issuer finding has high/moderate materiality with a stated basis. Any such message explicitly says the finding is not established as the cause of the move. Failed, stale, unresolved, immaterial or unsupported investigations stay internal. Commodity market-movement investigations remain silent absent that independently source-backed threshold. Independent news, company filings, institutional research, economic releases and natural-gas forecast revisions continue through their own delivery eligibility rules.

The patch release passed **125 release tests plus 6 subtests**, **84 focused notification/research/commodity/delivery tests**, and the frontend production build. Production health and collection acceptance passed; both `market_discovery` and `independent_research` workers were running in the post-release diagnostics.

The read-only post-release snapshot shows legacy `market_reaction` messages already recorded as sent before this release; those receipts were preserved, not rewritten. A newer gas movement alert is retained as `held_internal_market_trigger`. No Telegram delivery after this release was present in the 17:31 IST snapshot. The compact December 27 weather alert remains a separate source-backed notification path. See [deployment acceptance](runtime/production-2026-12-28/deployment-correction.json) and [post-deployment probe](runtime/production-2026-12-28/post-deployment-probe.json).

## What actually prevented useful notifications

| Defect / current condition | Exact branch or persisted evidence | Result |
| --- | --- | --- |
| Missing optional market-cap schema | server/news_importance.py:_dated_market_cap; no such table: market_cap_observations | Financial context aborted the entire fast pipeline. The table now has an additive initialization, and missing evidence returns an explicit gap. |
| Immutable-source reacquisition collision | server/research_store.py:source; Source ... changed; create a new version, never overwrite a locked source | Retries changed collection metadata under a content-derived ID. acquired_source now reuses semantically identical immutable evidence and versions substantive changes; source overwrite rejection remains strict. |
| Commodity follow-up deliberately deferred | server/live_paper.py:deliver, nonurgent commodity deferral during NSE session | Monday weather notice prepared at 11:20 IST was held until 15:35 IST. It was not a market-movement investigation. |
| Incorrect disputed-weather prose | server/telegram_formatter.py severe-disagreement branch | The old text said colder when HDD fell. The renderer now derives the temperature direction; deferred weather is refreshed or held as superseded immediately before delivery. |
| No independent price investigation | Previously news/context-driven paths and outcome-only follow-up | New exact-instrument multi-horizon observations create a durable investigation and factual alert independently of AI/news. |
| AI/provider and validation failures | Router and retained investigation failures in saved snapshots | 503 responses, timeouts, schema and citation/evidence failures remain. HTTP 200 is not counted as completed financial critique. |

The December 26/27 observations were not current production diagnoses. At the start of this task, all eight inspected intelligence code hashes already matched local files. Both engines were enabled, NSE and BSE sources were collecting, and MCX quotes were fresh. Existing directory evidence contained 3,254 NSE and 4,710 BSE current rows; BSE coverage is based on sourced traded-session data, not a claim of every listed company.

## Sunday Natural Gas alert: recovered and checked

Actual Telegram receipt: **27 December 2026, 23:12:37 IST**. The message concerned **2-6 January 2027**, not 28 December-3 January. It reported a warmer US forecast, not a price forecast.
| Model | Previous initialization (UTC) | Latest initialization (UTC) | Same five-day HDD total |
| --- | --- | --- | --- |
| GFS | 27 Dec 06Z | 27 Dec 12Z | 107.450 -> 94.458 (-12.99 HDD) |
| ECMWF | 26 Dec 12Z | 27 Dec 00Z | 118.881 -> 117.133 (-1.75 HDD) |

The totals were independently re-summed from the retained daily forecast grids for the same five valid dates. The grids use the nine US Census divisions (New England, Middle Atlantic, East/West North Central, South Atlantic, East/West South Central, Mountain and Pacific), with the saved sampling/weighting version. Latest GFS acquisition was 27 Dec 17:42:35.304767 UTC; the ECMWF run used in the message was acquired 27 Dec 08:36:33.894904 UTC. Receipt followed the GFS acquisition by about two seconds. Source snapshots preserve initialization, acquisition, first-seen/provider metadata and source hash. Initialization must not be called exact public availability.

This establishes that the alert described a genuine warmer revision in its retained evidence. It does **not** establish causal price impact, predictive accuracy, or an independently reproduced archive from another weather provider.
The independent [NatGasLens report](https://natgaslens.com/wiki/weekly/en/week-2026-12-28) reports GFS warming and ECMWF cooling for 28 Dec-3 Jan, a different seven-day period and comparison. Its disagreement does not directly refute or verify the Sunday five-day alert.

For the user-supplied February NYMEX figures, (2.903 / 3.125 - 1) * 100 = **-7.104%**. This is a previous-settlement return. The retrieved [NEW Cooperative snapshot](https://newcoop.com/more-futures/) instead showed February open 3.017, last 2.930 and change -0.195 at its displayed snapshot time. This corroborates a 3.125 comparison price but does not independently timestamp the user's 2.903 observation. Using the independently reported 3.017 open gives an opening gap of -3.456%; 2.903 would be -3.78% from that open if observed later in the same contract. No timestamp-matched six-hour return was established. NYMEX February and MCX January are kept separate.

## Actual before-and-after delivery

Before repair, Monday's weather notice waited for the equity-session deferral and contained an old price/prose snapshot. After the first update, independent discovery observed **MCX NATURALGAS25JAN27FUT at INR 273.80 versus previous close 291.60 (-6.10%)**, with provider feed time 15:47:37 IST. Its factual alert was enqueued at 15:48:42 IST and a Telegram receipt records **15:48:45 IST**. It explicitly said the cause was unknown; it did not claim a six-hour return or forecast validation.

The ensuing investigation actually ran and retained provider-service/timeout failures, then scheduled bounded retries. The factual delivery did not wait for AI. Initial equity movement delivery was too broad at the 5% fallback; the final initial session/gap floor is 10%, with cross-exchange same-company delivery deduplication. Existing daily limits and saved preferences were preserved. Alert count alone is not evidence of useful analysis.

## Current intake and evidence by asset

| Asset | Received / assigned news | Article detail documents | Independent market events (latest 30 retained rows) | Sent receipts in 48h | Latest sampled price and provider time |
| --- | --- | --- | --- | --- | --- |
| equity | 2970 | see source-kind table | 14 | 15 | GRASIM / 3126.9 / 28 Dec 2026 16:08:11 IST |
| natural_gas | 2 | 0 | 1 | 4 | NATURALGAS25JAN27FUT / 273.9 / 28 Dec 2026 16:39:46 IST |
| crude_oil | 4 | 0 | 0 | 0 | CRUDEOIL19JAN27FUT / 7592.0 / 28 Dec 2026 16:39:45 IST |
| gold | 7 | 0 | 0 | 0 | GOLD05FEB27FUT / 125022.0 / 28 Dec 2026 16:39:46 IST |
| silver | 2 | 0 | 0 | 0 | SILVER05MAR27FUT / 149290.0 / 28 Dec 2026 16:39:46 IST |

Equity incoming feed items: 2970; initially filtered rows: 1948. Derived market observations and institutional index rows are excluded from that incoming-news total. Commodity rows count asset assignments and may overlap; they exclude weather/storage/macro collection and do not imply full article acquisition. Unassigned/insufficiently interpreted commodity news is retained separately in the raw evidence.

Successfully retained research sources by kind:
| Source kind | Distinct retained source IDs | Latest first receipt |
| --- | --- | --- |
| fresh_market | 635 | 28 Dec 2026 16:18:47 IST |
| fresh_market_intraday | 579 | 28 Dec 2026 16:18:58 IST |
| institutional_original_report_via_publisher | 5 | 28 Dec 2026 16:34:47 IST |
| institutional_public_index | 3 | 28 Dec 2026 16:34:43 IST |
| live_historical_index | 18 | 28 Dec 2026 15:23:32 IST |
| official_nse_company_profile_doc | 26 | 28 Dec 2026 16:27:19 IST |
| official_nse_ixbrl | 81 | 28 Dec 2026 16:39:54 IST |
| prospective_official_document | 1909 | 28 Dec 2026 16:39:53 IST |
| verified_market_observation | 14 | 28 Dec 2026 16:15:27 IST |

Recent economic analyses:
| Analyses | With annual revenue context | With historical memory candidates | Financial critique completed |
| --- | --- | --- | --- |
| 255 | 10 | 6 | 152 |

These are measured analysis-record counts, not unique issuer/event counts. Source acquisition is not successful reading, and critique completion is not independent accuracy validation. Per-asset 48-hour model attribution is incomplete in legacy router records; the exact available statuses are retained below rather than inventing zeroes or assigning every model call to equities.

| Retained router status | HTTP status | Attempt records |
| --- | --- | --- |
| None | None | 6 |
| evidence_rejected | 200 | 75 |
| generated_pending_application_validation | 200 | 664 |
| http_error | 503 | 296 |
| invalid_schema | 200 | 97 |
| timeout | None | 127 |
| validated_suppressed | None | 4 |
| validated_suppressed | 200 | 79 |
| validated_suppressed | 503 | 21 |

Queue snapshot (oldest due time is a scheduling value, not a guaranteed original enqueue timestamp):
| Stage | State | Count | Oldest due epoch |
| --- | --- | --- | --- |
| deep | pending | 43 | 1798453524.2547019 |
| monitor_history | pending | 4 | 1798454268.8539784 |

## Exact recovered equity event cohort

All 20 selected real events originally failed on the market-cap schema. A first retry exposed the immutable-source metadata collision; after that repair, all 20 fast jobs completed. Deep investigation is reported separately. Original reasons and retry history were preserved; suppressed/duplicate/admin events were not converted into manufactured alerts.

| Issuer | Stage | Current state | Exact persisted decision |
| --- | --- | --- | --- |
| Gokaldas Exports Limited | fast | completed | Exact document duplicate; retained under its own source link. |
| Dishman Carbogen Amcis Ltd (978323) | fast | completed | Administrative or routine scheduled disclosure without established incremental economics. |
| Unitech Ltd (507878) | fast | completed | Exact document duplicate; retained under its own source link. |
| Western Overseas Study Abroad Ltd (544636) | fast | completed | Economic significance has not been established. |
| Integra Capital  Ltd (531314) | fast | completed | Economic significance has not been established. |
| Noida Toll Bridge Company Ltd (532481) | fast | completed | Economic significance has not been established. |
| Vdeal System Limited | fast | completed | Recent upload describes an older event; not eligible as fresh news without verified incremental change. |
| Panama Petrochem Ltd (524820) | fast | completed | Economic significance has not been established. |
| VLS Finance Ltd (511333) | fast | completed | Economic significance has not been established. |
| Atul Ltd (500027) | fast | completed | Economic significance has not been established. |
| Meta Infotech Ltd (544441) | fast | completed | Document-level administrative/technical triage: filtered_administrative |
| Siemens Energy India Ltd (544390) | fast | completed | Economic significance has not been established. |
| Sudeep Pharma Limited | fast | completed | Economic significance has not been established. |
| C P S Shapers Limited | fast | completed | Economic significance has not been established. |
| Globale Tessile Ltd (544234) | fast | completed | Economic significance has not been established. |
| Shriram Transport Finance Company Ltd (750637) | fast | completed | Exact document duplicate; retained under its own source link. |
| Rita Finance and Leasing Ltd (543256) | fast | completed | Economic significance has not been established. |
| Indiamart Intermesh Limited | fast | completed | Exact document duplicate; retained under its own source link. |
| Bihar Sponge Iron Ltd (500058) | fast | completed | Economic significance has not been established. |
| Zaggle Prepaid Ocean Services Ltd (543985) | fast | completed | Exact document duplicate; retained under its own source link. |
| Bihar Sponge Iron Ltd (500058) | deep | pending | new |
| Globale Tessile Ltd (544234) | deep | pending | new |
| Rita Finance and Leasing Ltd (543256) | deep | pending | new |
| C P S Shapers Limited | deep | pending | new |
| Panama Petrochem Ltd (524820) | deep | pending | new |
| Vdeal System Limited | deep | pending | new |
| Noida Toll Bridge Company Ltd (532481) | deep | pending | new |
| Integra Capital  Ltd (531314) | deep | pending | new |
| Western Overseas Study Abroad Ltd (544636) | deep | pending | new |
| Siemens Energy India Ltd (544390) | deep | pending | new |
| Sudeep Pharma Limited | deep | pending | new |
| Atul Ltd (500027) | deep | pending | new |
| VLS Finance Ltd (511333) | deep | pending | new |

## Institutional research: actual production records

The dedicated public recommendations collector is independent of incoming news and market hours. It discovered 30 report links, retained five targets under exact sourced stock identities, and acquired an original report. Date-only publication is stored explicitly; acquisition time does not become exact publication time. Publisher-index attribution stays distinct from original institutional research and SignalDesk financial analysis. Unknown previous targets, assumptions, horizons and reference prices remain unknown.

| Issuer | Institution | Attributed target (INR) | Review state | Publication precision | Horizon |
| --- | --- | --- | --- | --- | --- |
| TECHM | Motilal Oswal Financial Services | 1130.0 | review_required | date_only_exact_time_unknown | not established |
| BHARTIARTL | Motilal Oswal Financial Services | 2395.0 | review_required | date_only_exact_time_unknown | not established |
| TCS | Motilal Oswal Financial Services | 3000.0 | review_required | date_only_exact_time_unknown | not established |
| INFY | Motilal Oswal Financial Services | 1300.0 | review_required | date_only_exact_time_unknown | not established |
| BAJFINANCE | ICICI Direct | 1145.0 | review_required | date_only_exact_time_unknown | not established |
| TCS | TCS | 3000.0 | quarantined_attribution | date_only_exact_time_unknown | not established |

The five captured financial reviews were blocked by inference failures during observation. No completed institutional recommendation delivery was verified. Provider-blocked reviews now retain sanitized failure reasons and use delayed retries bounded to three attempts. Source sightings, revisions and explicit achieved/missed/abandoned/missing-coverage evidence have append-only ledger support; **automatic long-horizon target outcome collection is not fully wired or production-validated, and institution reliability is not established**. No success rates or missed-target labels were fabricated. A further AI extraction confused an issuer (TCS) with the institution; it was never delivered, is quarantined without rewriting its original payload, and new extractions must match the institution stored with the original publisher report. Alias-unresolved companies remain visible evidence gaps.

## Implemented paths and limits

- News-driven material screening remains active, including outside market hours. Optional financial/context evidence cannot abort a valid filing merely because an optional table is absent.
- Market-driven discovery stores exact exchange/contract identity, observation times, 5m/15m/1h/6h baselines when available, session change and opening gap separately. Historical median/MAD and time-matched volume baselines require sufficient prior sessions; absent history is explicitly marked. Price and volume observations can precede AI.
- Research-driven discovery polls a permitted public report index with a bounded acquisition budget, preserves original links and source bytes, resolves identities and queues financial investigation.
- Material deterministic commodity evidence and model investigations retain persistent theses with supporting/opposing evidence and future checks. Scheduled checks retain source-availability evidence without repetitive notifications. New material evidence/price events drive reassessment.
- The private operations dashboard exposes discovery decisions, source gaps, provider failures and investigation states, alongside existing collection and suppression controls.

Remaining acceptance gaps: model reliability and completed financial reasoning remain insufficient; quote monitoring is a rotating fresh subset rather than full-market tick coverage; initial horizon/volume history must accumulate; live WebSocket streaming was not established by this work (REST FULL quotes were verified); financial cash-flow/valuation evidence and original reports remain incomplete for some issuers; the NYMEX six-hour assertion remains unverified; long-horizon target outcome automation/reliability is not demonstrated. These prevent declaring all eight requested phases fully accepted.

Backup retention: repeated guarded validations created redundant intermediate backup copies and exhausted the updater reserve. The attribution update initially stopped before changing the service. Redundant intermediate backups created by this task were retired only after validating retained database manifests; the original pre-change backup and latest successful backup were preserved, along with all live databases and research evidence. Cleanup is recorded in the evidence below.

## Evidence files

- [Before diagnostic](runtime/production-2026-12-28/before-diagnostic.json)
- [Before event/source/router snapshot](runtime/production-2026-12-28/before-events.json)
- [Final current event decisions and receipts](runtime/production-2026-12-28/completion-acceptance.json)
- [Actual public report index](runtime/production-2026-12-28/institutional-index.html)
- [Recovery candidates](runtime/production-2026-12-28/recovery-candidates.json)
- [Preserved recovery execution](runtime/production-2026-12-28/recovery-after-source-fix.jsonl)
- [Redundant task-backup retirement audit](runtime/production-2026-12-28/backup-retention-cleanup.jsonl)
- [Attribution quarantine audit](runtime/production-2026-12-28/attribution-quarantine.json)
- [Task-backup rotation audit](runtime/production-2026-12-28/backup-retention-rotation.jsonl)

The final backup path and controlled deployment result are retained in runtime/production-2026-12-28/deployment-final.json. Production evidence was collected read-only except for authorized code deployment and the bounded retries of actual failed jobs.
