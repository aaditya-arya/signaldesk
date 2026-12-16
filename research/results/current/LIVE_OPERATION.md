# Live local operation — 14 December 2026

## Quiet-period investigation — initial check 11:02 IST

The initial running application had collected 10 distinct links in the preceding 45 minutes: seven NSE, one Business Standard, one RBI and one PIB. Four Level 2 messages had actual Telegram receipts today; the latest was Hyundai at 10:16:07 IST. There was no unsent financial-alert backlog. No new message was therefore a notification-eligibility issue, not proof that no news had arrived.

Specific findings: Patanjali Foods' board notice to consider a buyback and Tikona's board outcome had been discarded by the generic administrative filter. Aurionpro's contract story failed model company/claim validation after two requests. KCP encountered HTTP 503. NSE had successfully refreshed at 10:55:43 IST before a DNS failure; the previous transport retry policy then imposed ten minutes. BSE remained HTTP 403. Several other feeds also experienced intermittent DNS or connection resets. Available qualified models remained, although some larger models had reached local daily safety limits.

Three earlier publisher alerts carried the incorrect category “insolvency or debt event”: CSM's contract, Shriram Finance's deposit repricing, and Aditya Birla Real Estate's expansion targets. Inspection found unrelated recommended insolvency headlines in whole-page extraction. This is an actual classification defect, not evidence of issuer insolvency. The original messages, source bytes, assessments and receipts are preserved.

Focused corrections loaded in backend `3cec7abc9486139e2eaf`, PID 3312: read article bodies without recommendations; classify reviewed events from the event's own structured description; resolve canonical issuer names/tickers from source-cited direct mentions; distinguish publisher evidence; retain buyback considerations and board outcomes for inspection; and shorten transient DNS/transport retries to 30–120 seconds without treating access-denial 403 as a transient DNS error. Two filtered notices were returned to the normal fast queue, without prefilled conclusions. Policy version is `economic-importance-v4`. Original frozen assessments were not rewritten.

Important operating-state qualification: before the controlled reload, the saved controls snapshot already had collectors, research, historical work and Telegram all paused. The backend was reloaded with those saved controls preserved. The user has been asked whether that pause was intentional; no override has been made while clarification is pending. Thread heartbeats alone do not establish that enabled work is progressing. A single operational correction for the three wrong Telegram categories is queued, not yet delivered at this snapshot; it is explicitly excluded from financial-news delivery counts and creates no training record.

Remaining core work: reliable multi-channel acquisition and freshness monitoring; event-driven market-cap/financial enrichment and publication/issuer validation; better financial extraction, including scanned tables; bounded recovery from evidence and company-binding failures; correct peer-issuer return attribution in historical memory; and genuine observed-outcome feedback with separate experimental and verified eligibility. At the observed outcome snapshot, 976 tasks had been checked and zero newly observed outcomes were reported. No validated predictive capability is claimed. Complete sourced coverage of the INR 1,000 crore-plus universe and a measured missed-material-news rate remain unestablished.

Evidence: `runtime/live-operation-2026-12-14/intake-filter-recovery.json`, `dns-check-after-intake-fix.json`, `telegram-category-correction.json`, and `pre-intake-diagnosis-controls.json`. No interface redesign or broad benchmark was undertaken.

## Core recovery update — 09:54 IST

This update supersedes the startup-only snapshot below. The running backend is PID 6536, identity `6f6cdeaac8782c4b594f`, matching disk. The source implementation and notification policy are now updated; frontend unchanged. All nine worker slots reported running and Telegram delivery remained enabled without a process hold.

- Removed mandatory order/revenue percentage cutoffs from fast and reviewed alert eligibility. The ratio remains context. Reviewed qualitative significance can qualify without a revenue denominator; missing inputs remain visible and unsupported claims remain blocked.
- Added bounded preliminary notices for source-explicit contract milestones, disclosed loss-making exits and listed-business operational restrictions. This is not permission to send every contract. A repeated model paraphrase without additional source evidence or financial context does not automatically create a second alert.
- Added four normal-runtime publisher feeds: Business Standard companies, earnings and market news, plus Economic Times markets. All four acquired indices successfully, alongside RBI and PIB. Publisher reports are linked as publisher reports in notifications; they are not original exchange filings. NSE still returned HTTP 403. BSE remains access-restricted; the inherited four-hour retry delay was shortened to the new bounded retry policy.
- Fresh eligible work is prioritized ahead of older tasks. Duplicate feed sightings are counted in batches rather than requiring repeated per-link state writes. Financial refresh is event-driven, and a known NSE denial is respected during fast-path enrichment rather than issuing the same blocked requests for each event.
- Live timestamps distinguish original publisher assertion, modification and acquisition. Date-only values remain bounds rather than publication times. Reconciled 124 legacy live records against retained source evidence without changing frozen assessments. Resumed live research now preserves the event's retained timestamp instead of rebuilding a date-only cutoff.
- Adjusted reasoning/critique instructions to distinguish revenue visibility, realized revenue and profit; unknown costs do not alone disprove a supported qualitative mechanism. These changes do not establish independently measured reasoning accuracy.
- At the snapshot: 146 links newly acquired since 09:15 IST, including 114 publisher links (many historical feed entries, not 114 fresh developments). Initial analysis completed for 55 publisher items, with a median 122.76 seconds from acquisition. The under-90-second target is not yet met. Initial catch-up acquisition delays are not steady-state latency measurements. Qualifying financial alerts sent today: 0.
- The 5,514-identity directory is retained. Complete sourced market-cap coverage above INR 1,000 crore and an independently measured missed-news rate remain unestablished; no count or coverage percentage was fabricated. The requested operational and financial targets are recorded in VISION.md.

Actual sanitized metrics: `runtime/live-operation-2026-12-14/core-recovery-metrics.json`. Focused policy, timestamp, persistence and research checks passed (65 tests); this is software evidence, not proof of useful financial intelligence or predictive performance. Existing databases and experiments are preserved. The application remains running.

The user explicitly authorized startup and ongoing delivery of qualifying informational and fundamental research alerts. The system is to remain running until the user stops it. This supersedes earlier instructions to stop at the end of a check. No release-readiness verdict or predictive validation is implied.

## Actual startup and controls

- Backend PID 9428 started at 03:51:45 UTC / 09:21:45 IST. Its loaded backend identity `4f4bf3b4b2e259020af9` matched disk at initial verification; served frontend identity is `beef798efbf59297086e`. No application implementation or frontend was changed for this startup. A later status reported an identity mismatch after the running qualification worker updated `research/model-registry.json` at 09:23:41 IST: the current identity digest includes this mutable registry. No server source file was modified, and no restart was performed merely to clear that flag. New router instances read the registry from disk.
- Collectors, research, historical maintenance, Telegram, Level 1 and Level 2 are enabled. The process delivery hold is off. Highly selective importance checks remain in place, with a saved limit of 20 messages daily and at least 60 seconds between sends.
- Level 3, predictive alerts and real trading remain disabled. No billing was enabled.
- One backend owns the live database lock. The configured pool has two fast workers, two research workers and one each for collection, delivery, qualification, market refresh and maintenance. The Windows virtual-environment launcher and its child are not two independent application instances.
- The dashboard is available at http://127.0.0.1:3000 and was opened during startup.

## Connectivity and actual limitations

- Telegram `getMe` and `getChat` succeeded against the configured bot and destination. This checks bot/chat access, not a newly delivered financial alert. No filler test message was sent.
- SmartAPI login returned HTTP 200 and provider success. The actual outcome worker's historical-price request subsequently returned HTTP 403, with provider text `Access denied because of exceeding access rate`. Market acquisition is therefore not fully working. No cached price was substituted as a fresh result.
- Gemini model listing succeeded. Actual classification, economic reasoning and financial review requests returned HTTP 200. A Gemma timeout and a schema rejection were also observed; the running router used alternative models. Successful generation alone is not verified financial correctness.
- RBI acquired 10 index entries and PIB acquired 30. NSE and BSE returned HTTP 403. Bounded direct checks of the official NSE RSS and corporate-announcement endpoints also returned 403; no access-control bypass was attempted. Full exchange-wide fresh filing coverage cannot currently be claimed.
- Latest retained PIB item in the snapshot: “Prime Minister meets Chancellor of Germany on the sidelines of G20 Summit, Miami,” acquired at 09:22:29 IST. Its publication basis is date-only; the stored acquisition-bound timestamp is not an independently established exact release time. Latest RBI publication assertion was 09:00 IST for “Money Market Operations as on December 11, 2026.”

## Fresh work before backlog

106 pending fast/deep/correction tasks outside the current 24-hour alert window were deferred until 15:45 IST today. Their original due times and the reason were retained in task payloads and the operational receipt. Nothing was deleted or declared completed. Already running jobs were allowed to finish. Historical collection remains enabled and is opportunistic behind pending live research.

At 09:25:24 IST, the queue snapshot showed 127 pending deep jobs (26 due immediately), 7 pending fast jobs (2 due immediately), and 1 pending correction. One deep job, one fast job and one correction were active. The active deep job had taken approximately 199 seconds; this is elapsed time, not a promised ETA. Subsequent counts will change while workers run.

Qualifying financial alerts delivered on 14 December, counted by IST calendar day: **0** at this snapshot. The existing nine delivery receipts were retained. Live delivery is enabled, but no new eligible financial alert had completed the delivery pipeline. Evidence gates were not relaxed to create one.

Outcome collection and learning maintenance were launched, but a new completed outcome-to-learning result had not yet been established at the snapshot. Rate-limited market access and retained identity gaps remain blockers. Experimental and independently verified training eligibility remain separate.

## Operational receipts

Sanitized snapshots are in `runtime/live-operation-2026-12-14/`: `connectivity.json`, `status-initial.json`, `status-final.json`, and `session-priority.json`. The connectivity receipt predates the later history-request rate-limit failure; consult the final status for that failure.

No databases or original experiments were removed. No comprehensive benchmark or redesign was run. Keep the machine awake and connected for this local process to continue operating; the application does not run when the computer is asleep or powered off.
