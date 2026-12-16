# Selective intelligence and notification correction

Snapshot: 2026-12-11T13:58:46.889534+00:00.

The existing services were stopped by the preceding user request. This correction used offline replay and explicit bounded original-document/model requests. No server or Telegram delivery was started. Runtime restart preference was requested because the attachment asks to keep acquisition running, but no service was running on entry.

## Actual operational counts

| Measure | Actual result |
| --- | ---: |
| Retained distinct source links | 162 |
| Retained documents replayed | 25 |
| Feed-level administrative exclusions | 37 |
| Source-level importance decisions | {"digest": 1, "investigate": 22, "not_assessed": 137, "suppress": 2} |
| Exact document duplicate links in retained ledger | 0 |
| New-policy notifications selected / delivered | 0 / 0 |
| Prior informational messages, preserved receipts | 8 |
| Deep-job states | {"pending": 23, "suppressed": 2} |
| Full test suite | 197 run; 196 passed; 1 skipped |
| Frontend production build | Passed |

Source links, acquired documents, investigations and financial events are different units. Legacy feed-duplicate removal totals were not logged and cannot be reconstructed honestly from the unique-link count. The new repeated-feed counter starts with the correction and is distinct from document-content duplicates. Source-level extraction counts are not important-news counts. Suppressed investigations are not counted as completed economic analyses.

## The eight actual Telegram alerts

| Development | Corrected action | Evidence / unresolved economics |
| --- | --- | --- |
| [Directions under Section 35A read with Section 56 of the Banking Regulation Act, 1949 – Loknete R.D. (Appa) Kshirsagar Sahakari Bank Ltd., Niphad, Tal. Niphad, Dist. Nashik – Extension of Period](https://www.rbi.org.in/scripts/BS_PressReleaseDisplay.aspx?prid=64177) | suppress | Existing cooperative-bank restrictions extended; no evidenced listed-company or systemic exposure. |
| [Reserve Bank of India imposes monetary penalty on Globe Fincap Limited](https://www.rbi.org.in/scripts/BS_PressReleaseDisplay.aspx?prid=64184) | investigate | Penalty amount alone does not establish material business impact; distinguish compliance findings from restrictions. |
| [Reserve Bank of India imposes monetary penalty on SRG Housing Finance Limited](https://www.rbi.org.in/scripts/BS_PressReleaseDisplay.aspx?prid=64183) | investigate | Penalty amount alone does not establish material business impact; distinguish compliance findings from restrictions. |
| [Reserve Bank of India imposes monetary penalty on Consolidated Finvest and Holdings Limited](https://www.rbi.org.in/scripts/BS_PressReleaseDisplay.aspx?prid=64181) | investigate | Penalty amount alone does not establish material business impact; distinguish compliance findings from restrictions. |
| [Avio Smart Market Stack Limited](https://nsearchives.nseindia.in/corporate/BARTRONICS1_11122026104040_NSE_reply_on_financial_result.pdf) | investigate | Clarification/correction is not a new results announcement; establish incremental changes first. |
| [Delta Autocorp Limited](https://nsearchives.nseindia.in/corporate/DELTIC_11122026180937_Delta_final.pdf) | suppress | Explicitly unchanged resubmission; no new financial results. |
| [Sai Parenterals Limited](https://nsearchives.nseindia.in/corporate/SAIPARENTERALS_10122026114202_ClarificationFR.pdf) | digest | All acquired original financial pages repeat in this clarification; no incremental economic effect established by the new cover letter. |
| [Kalpataru Limited](https://nsearchives.nseindia.in/corporate/ravi_sah_11122026182757_Reg_30_disclosure_-_Purchase_of_shares_of_AREPL_and_AREDPL_by_KPL.pdf) | investigate | Group acquisition/completion needs incremental economics; it is not automatically an internal transfer or a material new acquisition. |

[Full source hashes, inspection scope and corrected previews](ALERT_REVIEW.md). Delta is explicitly unchanged. The cooperative-bank extension has no established listed-company/systemic exposure. Sai is digest-only: a fresh NSE original was acquired and all 15 pages match clarification pages 3-17 after whitespace normalization. Avio still needs the separately published earlier version. The three penalties need issuer/exposure/financial-severity corroboration; none is called immaterial merely because its amount is small.

Kalpataru Limited is **KALPATARU, not KPIL**. Its annexure describes acquisition of an additional 16.67% in two existing subsidiaries and entitlement to full project surplus/cash flows. Group membership does not make this economically neutral. Parent financial significance, incremental expectations and transaction economics remain unresolved. The bounded existing-worker retry remained queued after its explicit inference-call budget was exhausted; it is not a completed economic analysis.

## Model routing: what actually changed

- All eight supplied Gemini/Gemma IDs are economic-reasoning candidates. Dynamic routing considers task qualification, focused versus complex input size, retained diagnostic quality, health, estimated local capacity and token bounds. Larger tasks still defer when only focused models are suitable; general automatic decomposition is not complete.
- **Gemini 3.1 Flash-Lite** is qualified for focused economics. A fresh routed request selected it instead of unavailable/unqualified higher-priority candidates and passed the exact-quote, scope, offsetting-channel and abstention checks. An earlier schema-valid attempt failed application-quality checks and is retained in the demonstration artifact; it is not claimed as a valid conclusion.
- **Gemma 4 26B A4B IT** joined focused economics through explicit revalidation of retained responses. The corrected criterion accepts conservative ceremonial `other` + no-company abstention, rather than requiring one exact category word. Citation and financial checks were unchanged. No new provider success was invented by this offline revalidation.
- **Gemini 3.5 Flash-Lite** separately passed financial-critique scope tests. Economics qualification no longer silently qualifies unrelated extraction/audit tasks. Gemini 3.6 Flash and 3 Flash Preview retain their prior experimental task qualifications.
- Hydrogen/3.8/Gemma31 have actual quality, timeout or HTTP 503 failures in the retained diagnostics. They remain candidates with bounded retry cooldowns. No transient failure establishes that a model is intrinsically incapable. Smoke diagnostics are narrow coding-agent checks, not independent expert qualification or predictive performance.
- Runtime rejects invalid citations/schema/smoke quality before fallback; the financial pipeline separately requires a completed critique without flagged unsupported claims. These safeguards cannot establish that every plausible economic argument is correct.

| Model | Current qualified roles | Local remaining / limit | Current blockers |
| --- | --- | ---: | --- |
| gemma-4-26b-a4b-it | economic_reasoning, preliminary_reasoning | 13673 / 13680 | Subject to provider response and task eligibility |
| gemma-4-31b-it | Candidate only | 13674 / 13680 | Subject to provider response and task eligibility |
| gemini-3-flash-preview | classification, economic_reasoning, financial_analysis | 0 / 19 | local_daily_safety_limit |
| gemini-3.1-flash-lite | classification, economic_reasoning, extraction, preliminary_reasoning | 460 / 475 | Subject to provider response and task eligibility |
| gemini-3.5-flash-lite | classification, extraction, financial_analysis | 448 / 475 | Subject to provider response and task eligibility |
| gemini-3.6-flash | economic_reasoning, financial_analysis, extraction, classification | 0 / 19 | local_daily_safety_limit |
| gemini-3.8-flash | Candidate only | 18 / 19 | Subject to provider response and task eligibility |
| gemini-4-hydrogen | Candidate only | 10 / 19 | Subject to provider response and task eligibility |

These are local estimates, not provider balances. Current safety fractions are daily .95, minute .8, tokens .85; a declared 20 RPD gives a local limit of 19. The dashboard distinguishes local safety stops from provider quota responses and reports failed requests and unresolved reservations. Submitted failures may consume provider capacity and are not blindly refunded. Locally skipped models consume no reservation. No accounting reset, paid billing or provider restriction bypass occurred.

[Exact router status](model_routing.json), [economic diagnostic attempts](model_benchmarks.json), [financial-scope diagnostics](financial_model_benchmarks.json), [runtime routing demonstration](routing_demonstration.json), [bounded real-news investigation](bounded_news_investigation.json). Provider remaining quota is unknown.

## Alert behaviour and dashboard

- Official acquisition is stored independently of importance. New documents retain reasons and previews even when no phone notification qualifies. Old pending messages lacking the new gate are held; sent/unknown receipts are not resent.
- Highly selective is default. Relative order-size thresholds (20/10/5 percent for highly selective/balanced/broad research) are explicit notification preferences, not validated predictions. They require a recent, earlier-published, scope-compatible consolidated revenue source and exact source spans. Small orders are no longer discarded by the old absolute-value floor. Other events require different economic evidence.
- Escaped Telegram HTML provides issuer/ticker when evidenced, IST publication time, complete summaries, supported figures, financial meaning, historical-evidence limits, risks and official links. It omits unsupported ratios, generic boilerplate and price confidence. No test image/example was inserted as a real event.
- The existing dashboard displays importance decisions/reasons, corrected withheld previews, selectivity controls and local-versus-provider quota distinctions. Production build passed; no running-browser acceptance check was performed in this stopped state.

## Remaining limitations

- Zero new-policy alerts qualified in this replay. Financial-result change detection, parent/acquisition denominators, broad listed-company identity coverage (unknown security mappings cannot send company-specific indirect hypotheses), acquisition economics, penalty materiality and independent semantic verification are incomplete. A conservative gate is not a complete financial intelligence engine.
- The full Kalpataru worker cycle still did not complete within its bounded call budget. Automatic retries retain checkpoints; model availability, citation failures and per-cycle budgets remain operational blockers.
- Scheduled Telegram digests are not implemented; digest decisions remain in the local research view. Runtime prospectively collecting, rendering and delivering a newly qualified corrected alert has not been demonstrated in this stopped session.
- No predictive advantage, calibrated market probability or new independently verified label is claimed. Both original 35-event and expanded 40-event artifacts passed SHA-256 preservation checks. Rejected/deferred developments remain available for research.
- Level 1 and global Telegram delivery remain paused. Collectors/dashboard were already stopped. Start/Stop files remain available; starting resumes operational components but retains Level 1/2 selections. Trading and Level 3 stay disabled.

## Reproduce

```powershell
.venv\Scripts\python.exe -m tools.review_live_alerts
.venv\Scripts\python.exe -m tools.model_routing
.venv\Scripts\python.exe -m unittest discover -s tests -q
npm.cmd run build
```

The commands above do not start a server or send Telegram. `tools.review_live_alerts --apply` updates only notification metadata and queue decisions. `tools.model_routing --benchmark ... --fresh` and `--benchmark-financial ...` explicitly request bounded inference and must remain within free limits. See [operation and API references](../../../docs/LIVE_PAPER.md).
