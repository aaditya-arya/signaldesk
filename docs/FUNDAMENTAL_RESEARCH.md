# Fundamental research workbench

**Keep SignalDesk stopped until the user explicitly asks to start it.** This revision rebuilds offline. `npm run dev` starts Vite only (usually port 5173), proxying API calls to a separately started Python server on 3000. Building files and running non-listening tests do not authorize server startup.

The current results are at **http://127.0.0.1:3000/#research** and [the current report](../research/results/current/REPORT.md). [VISION.md](../VISION.md) records requirements, not completed capabilities. The old single-company pilot is preserved under `research/archive/`; it is superseded for current coverage.

## What this phase actually does

1. `research/universe.json` defines 12 research candidates, provisional business segments, a five-year requested window and the 1,000-priority-candidate milestone. It does not claim that every company has five years of listing history, a complete archive or direct peer status.
2. `tools.epc_backfill` reads configured public issuer archives, honors robots rules, validates HTTPS hosts and certificates, retains original PDF/DOCX bytes, URLs, collection times and hashes, and records inaccessible documents. Raw index entries include routine disclosures and duplicates. They are not all order events. The active manifest is `runtime/historical/epc-sources.json`.
3. `tools.acquire_research_prices` performs fresh, read-only SmartAPI calls with exact instrument resolution. Every request records stage, endpoint, HTTP/provider status, whether authenticated, and sanitized errors. Tokens, passwords and login payloads are omitted. Historical price acquisition never falls back to cached prices. Explicit resume retains earlier successful acquisitions and appends new requests. Instrument-master reuse is separately declared.
4. `server.fundamental` extracts event meaning, confirmation/conditions, order amount, duration and evidence. Automatic PDF text inspection is bounded to 12 pages; the complete original remains reviewable. PDF content signatures are checked even when a publisher sends an incorrect MIME type. DOCX uses its bounded XML text, not Word automation. Mixed/repeated announcements, missing amounts/dates and identity conflicts are held for review.
5. Narrow financial templates and explicit imports of the previous original KEC releases supply contemporaneous financial candidates. Consolidated and standalone values are kept separate; quarterly revenue does not become annual revenue. The snapshot uses financial facts strictly published before the event's earliest plausible date and preserves collection time separately. Stale facts are flagged. KEC's net debt including acceptances and KPIL's reported net debt retain their original definitions.
6. The system calculates order/revenue, order/backlog, book-to-bill when annual order intake exists, annualized materiality when a sourced execution period permits it, reported debt/backlog trends, and prior collected order frequency/size percentiles. Incomplete archives cannot establish true order frequency. Cash-flow position, contract-specific margin, payment milestones and verified incremental earnings often remain unknown. No company margin is treated as a contract margin; no default earnings scenario is invented.
7. `tools.enrich_research_semantics` runs the pinned pretrained `sentence-transformers/all-MiniLM-L6-v2` encoder locally with quantized ONNX weights and the official tokenizer. It supplies semantic suggestions and embeddings to complement grounded extraction and financial similarity. The model revision and file hashes are retained. This is a generic sentence encoder and prototype comparison, not FinBERT, a generative LLM, an independent financial verifier or a calibrated classifier. Filing text is not sent to an external inference service. See the [model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) and [similarity documentation](https://www.sbert.net/docs/sentence_transformer/usage/semantic_textual_similarity.html).
8. Cross-company memory requires the same event/confirmation class and compatible business segment. It compares semantics, materiality, backlog, debt, company profitability, available duration, and prior market/industry conditions. Every match shows sources, the ranking explanation, missing dimensions and its observed outcome. A comparator's outcome must be available before the subject's earliest plausible publication time. Ranking distance and prototype cosine are not confidence scores.
9. Outcomes use real daily stock records and Nifty 50 over aligned sessions. Market-outcomes-v2 explicitly labels the legacy **1D key as entry open to next-session close (two sessions)**, adds entry-session return and uses 5/20/60 actual holding sessions (offsets 4/19/59). A missing stock session does not shift entry. Do not pool old/new horizon protocols. Optional financial and market inputs retain unknown indicators; mandatory feature gates are unchanged. Nifty 50 is the sole outcome benchmark; the archived pilot averaged market and sector returns. Nifty Infra remains context, not a second outcome benchmark.
10. `tools.check_research_prices` acquires selected official NSE bhavcopy/index reports afresh and compares the exact stock/benchmark entry and exit prices. Matching spot checks do not establish corporate-action adjustments, session completeness or historical publication truth.
11. The evaluator admits only independently reviewed, complete, non-stale research labels. It compares a constant rate, fixed fundamental rules, cross-company memory, interaction logistic, CatBoost and LightGBM when the sample gates pass. Training/calibration/test periods are chronological and purged at outcome boundaries. Calibration uses its own period; the test is not used for tuning. Until eligibility passes, accuracy, calibration and model economic performance remain null. There is no meaningful calibration curve to draw without held-out predictions.
12. FastAPI exposes the current generated results through `/api/research/workbench`, `/workbench/events`, event detail and hash-addressed evidence downloads. React shows actual counts, financial facts, comparable events, observed outcomes, acquisition diagnostics, model status and review batches. The page polls every 30 seconds; counts change after a completed research build, not merely because a download starts.

## Eligibility and independent review

| State | Permitted use |
| --- | --- |
| Raw | Collection and inspection; identity, date, amount or duplicate issues can prevent measurement. |
| Provisional | Clearly labeled exploratory comparisons and unadjusted outcome inspection. |
| Research verified | Independently checked source identity, publication availability, financial basis/value, price alignment, corporate actions and calendar. Historical experiments also require complete non-stale features and sample gates. |
| Operational verified | Separate live source/timing/verification and validated model controls. Research approval cannot promote operational records. |

An automatic extraction/check is not an independent review. Generate unchecked review templates by company:

```powershell
.\.venv\Scripts\python.exe -m tools.review_research template runtime/reviews/kec.json --company KEC
```

A named reviewer independent of the extraction must fill every check with an explicit decision, notes and hashes of retained supporting artifacts. Missing/corrupt citations, changed source bindings, unresolved raw-state problems, incomplete reactions and stale/incomplete features prevent promotion. Retain independent exchange/corporate-action/calendar evidence with `research_store.artifact` before citing it. Submit the completed batch and rebuild:

```powershell
.\.venv\Scripts\python.exe -m tools.review_research submit runtime/reviews/kec.json
.\.venv-research\Scripts\python.exe -m tools.run_fundamental_research
```

Review records are append-only and bound to the exact event, financial facts and outcome sources. Changed evidence invalidates the approval. No approvals have been fabricated to make training run. Operational tables and external delivery remain separate.

Resolve common exclusions in batches: confirm original release availability; cross-check consolidated annual/quarterly financial definitions; review corporate actions and calendars across each issuer/date range; reconcile duplicate/mixed announcements; then review exceptions such as ranges and missing execution terms. The page groups these requirements rather than presenting each as an unrelated manual task.

## Reproduce and extend

The app can stay in its existing Python environment. Research challengers use Python **3.11** in `.venv-research`, because platform wheel support differs from the app's Python 3.14. No API credentials enter generated reports or the public frontend.

```powershell
py -3.11 -m venv .venv-research
.\.venv-research\Scripts\python.exe -m pip install -r requirements-research.txt
# Existing workspace: rebuild entirely offline from retained sources and acquired prices.
.\.venv-research\Scripts\python.exe -m tools.run_fundamental_research
# Resume official document collection; earlier document reuse is explicitly recorded.
.\.venv\Scripts\python.exe -m tools.epc_backfill --resume --max-documents 350
# Small disclosed official-PDF supplement, after archive collection has finished:
.\.venv\Scripts\python.exe -m tools.acquire_research_seeds
# Fresh price requests only; stop on rate denial. Do not run multiple collectors concurrently.
.\.venv\Scripts\python.exe -m tools.acquire_research_prices --resume --pace 65 --symbols 'Nifty 50' KEC-EQ KPIL-EQ
# Local pretrained enrichment, followed by a new research build:
.\.venv\Scripts\python.exe -m tools.enrich_research_semantics
.\.venv-research\Scripts\python.exe -m tools.run_fundamental_research
```

macOS/Linux: use the equivalent `python3.11 -m venv .venv-research` and `.venv-research/bin/python` paths. `research/requirements-research.lock.txt` records the actually installed research environment; the semantic runner also needs `onnxruntime` and `tokenizers` in the environment used to run it.

Sources/price manifests live under `runtime/historical/`, original response bytes and immutable source versions in `runtime/historical/epc.sqlite3`, and the active outputs under `research/results/current/`. Do not run two document collectors against the same manifest, or rebuild while expecting a final frozen acquisition count. Rebuild after collection finishes. The report records its exact manifest, price manifest, implementation and model hashes. SQLite snapshots retain prior builds; physical table counts include versions and are different from active cohort counts.

The source collector has explicit bounds: 350 documents in the first archive batch, an explicitly raised 500-document ceiling for the final IRCON continuation, 80 per issuer for subsequent collection, six non-order financial-context documents per issuer, 20MB per response and 60 seconds per transfer. Earlier KEC collection preceded the per-issuer bound and is retained; the small official-PDF supplement is separate. All discovered index candidates remain listed. Bounds and source failures can leave financial history incomplete; they do not imply absence of events. A publicly viewable issuer document and a working broker endpoint do not independently confirm redistribution/operational licensing.

To serve the real paper workspace without starting continuous acquisition:

```powershell
$env:SIGNALDESK_DEMO='0'
$env:SIGNALDESK_ENGINE='0'
npm run build
.\.venv\Scripts\python.exe -m uvicorn server.app:app --host 127.0.0.1 --port 3000
```

## SmartAPI diagnosis

The initial bounded probe authenticated successfully on both hosts. The original host's history request returned authenticated HTTP 403, plaintext `Access denied because of exceeding access rate`, and no Retry-After header. The v2 host returned real history, but later also denied some paced requests. Subsequent spaced requests succeeded intermittently. The exact stage, endpoint, request interval/token, sanitized response and authentication state are recorded in the Research acquisition tab and `runtime/historical/smartapi-diagnostic.json` / `epc-prices.json`.

This is an observed provider rate-denial response, not proof of the underlying quota/account cause. Switching hosts is not a permanent fix. Automated requests stop on rate denial; no proxy rotation, credential rotation, certificate bypass or cache-price substitution is implemented. Reliable bulk service, actual account entitlements, adjustment policy and permitted data usage still require provider confirmation. No support message has been sent on the user's behalf.

## Coverage-memory-v2 and current review changes

Previously, sorting put fewer-than-two-financial-dimension matches last, but the numerical denominator ignored missing dimensions. `server/research_memory.py` now requires all four financial dimensions with non-stale context. Ten dimensions have total weight 13: semantic 2, segment 2, order/revenue 2, backlog/revenue 1, debt/revenue 1, EBITDA margin 1, rally 1, market 1, sector context 1 and duration 1. Bounded distances are in [0,1]; unknowns contribute 1. Removing known data therefore cannot decrease penalized distance. Raw observed-only distance remains separate and cannot establish eligibility.

Evidence quality is a fixed research heuristic: .45 financial coverage + .20 source-reference presence + .15 coverage with fresh context + .20 independent research review. Source presence does not verify authenticity. Retrieval weight is (1 - penalized distance) times the lesser subject/comparator quality times a 730-day half-life decay. Greedy selection discounts previously selected companies by 1/(1 + company count). These weights have not been learned or validated. The audit includes no-decay and 365/730-day alternatives, event/company effective sample sizes and real-input deletion checks. Incomplete candidates appear in a separate excluded list.

Company-held-out evaluation excludes the issuer from training, calibration and retrieval and tests only its future test-period events under the existing purge and partition minima. Fundamental-only ablation removes rally, volume, turnover and their interactions while keeping the same cohort and time partitions. Both are gated, not demonstrated performance. Industry holdout, repeated walk-forward origins, sector/market-model outcome comparisons and full quarterly business-outcome extraction remain missing.

Pre-event volume uses 25 aligned sessions strictly before the earliest possible announcement date. Last-session volume is divided by the previous 20-session median; latest-five mean is compared with the disjoint previous-twenty mean. Fixed 3x/5x flags are exploratory activity context, not directional forecasts. Sources, dates and volumes remain on each event. Historical capitalization categories stay unknown pending dated classification and publication evidence; [AMFI lists](https://www.amfiindia.com/otherdata/categorisation-of-stocks) are the intended source. Do not use current capitalization or future volume to select historical feature records. Retain normal-volume controls.

Guidance and non-contract developments cannot receive order materiality. Classification-table ranges and open-ended amounts are held rather than treated as exact values. Equivalent document text is grouped; distinct text is not merged merely because date/issuer/amount match. Underlying contract identity stays unresolved until supported by evidence. The report and UI expose the audited anomalies and verification waterfall.

Review templates now contain reusable `financial_source_reviews` grouped by company, period, basis and source hash. Fill independent decisions, notes and citations once per shared statement; dependent event checks use `shared_review_ids`. Exact fact-version coverage and every selected statement citation are checked on submission. All other event/calendar/action checks still need independent evidence. Templates approve nothing:

```powershell
.\.venv\Scripts\python.exe -m tools.review_research template runtime/reviews/current-unchecked.json
.\.venv-research\Scripts\python.exe -m tools.run_fundamental_research
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
npm.cmd run build
```

Use the app environment for the full test suite. The separately installed research environment currently has a newer Starlette expecting `httpx2`; its data build/model tools work, but its full TestClient suite needs that dependency reconciled. None of these commands starts a server or sends messages.

Subsequent business observations use later releases solely as company-level outcomes, preserve citations/periods/scope, and never enter pre-event features. They do not establish contract causality. Standalone Bajel and including-L1 Transrail candidates remain separate from the consolidated/excluding-L1 mandatory financial definitions. Standardized quarterly comparisons and broad financial coverage remain incomplete.

## Phase 4 - 10 December 2026

The emphasis is conversion of existing records into reliable financial knowledge. No application redesign or architecture replacement was made. Servers, continuous collectors, trading and external alerts remain stopped or disabled.

`tools.acquire_research_verification` retains official NSE announcement metadata, corporate-action responses and 2024/2025/2026 calendar circulars. NSE redirects to its official `nseindia.in` domain; original local allow-list failures remain in the acquisition ledger. `tools.corroborate_research` compares exact extracted document text with NSE copies, retains dissemination records and matches financial quotations. Replaying retained attachments is explicitly marked as reuse. These are deterministic corroboration records, not an independent person's financial review. `tools.check_research_prices --all-complete` freshly compares all four primary stock/Nifty price legs for every existing complete, non-stale provisional outcome. Empty action responses and base annual calendars do not certify full adjustment histories or every special session.

`server.financial_evidence` reads selected Skipper presentations through a 60-page bound and preserves consolidated, standalone and unresolved scope. Gross debt, acceptances, operating EBITDA excluding forex/JV, reported EBITDA and management cash-flow graphics retain distinct definitions. Million-to-crore conversion is explicit. KEC, Bajel and Transrail quarterly candidates feed fixed next-four-quarter business outcomes with exact source periods. A missing quarter is not replaced by a later year. YoY growth requires an earlier original same-quarter report; zero/negative baselines do not produce misleading growth percentages. Margin changes are kept separately in percentage points. Four consecutive prior quarters can provide trailing revenue only when the latest period is no older than 200 days.

The audit caught and corrected two errors in the new extractor before any promotion: Transrail's conflicting October cover/November release dates, and an annual EBITDA margin selected instead of the quarter's explicitly labeled YoY margin. Publication follows the conservative release dateline/archive bound, never the first printed date. Regression tests cover these cases. Prior unreviewed extraction versions remain in the immutable database; the active build selects current fact versions.

Financial statements can now be independently approved without approving an event or price outcome:

```powershell
.\.venv\Scripts\python.exe -m tools.review_research fact-template runtime/reviews/phase4-financial-review.json --ready-only
# An independent reviewer completes the cited statement checks and attests independence.
.\.venv\Scripts\python.exe -m tools.review_research fact-submit runtime/reviews/phase4-financial-review.json
.\.venv\Scripts\python.exe -m tools.review_research template runtime/reviews/phase4-event-review.json --ready-only
# Event templates include exact official-source evidence; every decision remains unchecked.
.\.venv\Scripts\python.exe -m tools.review_research fundamental-template runtime/reviews/phase4-fundamental-review.json
# After independent annual-revenue review, a reviewer checks event identity/confirmation and publication.
.\.venv\Scripts\python.exe -m tools.review_research fundamental-submit runtime/reviews/phase4-fundamental-review.json
.\.venv-research\Scripts\python.exe -m tools.run_fundamental_research
```

Review values, consolidated/standalone scope, units, periods and original publication evidence once per shared statement. Financial-only approval never approves training labels, alerts or trading. Event promotion still requires canonical contract/event and action/calendar exception review. Exact fact/source bindings invalidate approvals when extraction changes.

`fact-template` without `--ready-only` can also prepare financial-only review for incomplete-model contexts. `fundamental-submit` is separate from market-label promotion: it requires an already independently reviewed, non-stale annual-revenue fact and independently reviewed event identity/confirmation and publication. It does not require a completed future market outcome or price liquidity context. Its binding excludes future prices, and its approval never marks market labels or model training eligible. This allows paper informational research before predictive validation without weakening market-label or operational requirements.

Source reliability, fundamental significance, historical evidence quality and market probability are separate outputs. No composite confidence is formed. Research-verified confirmed orders above the disclosed 15% materiality threshold can generate paper informational text without a trained prediction model; predictive probability stays unavailable and delivery remains disabled. No real alert is claimed while no event has passed independent review.

Nifty 50 remains the primary label. Nifty Infra alternatives are separately versioned descriptive comparisons, not silently averaged or substituted. Market-model abnormal returns and repeated walk-forward origins are still missing. The existing sample and independent-review gates remain unchanged. The current report distinguishes candidate versions, unique claims, source-corroborated records, independent facts/labels and actual model results.

## 11 December: separate experimental learning

The user's latest instruction authorizes descriptive analysis and small-sample fitting on imperfect traceable data. It does not require 120 labels for an experiment or promote a provisional record to an independent validation label. The original validated-track protocol and alert/trading gates are unchanged.

`server/research_experiments.py` attaches evidence tiers to event records and selected fact versions. A means independently reviewed; B requires exact financial quotations in retained exchange copies with original metadata IDs/timestamps/hashes, core financial coverage, exact event corroboration, all primary price legs, base-calendar agreement and no reported action in the holding window; C is provisional/incomplete; D has unresolved contradictions, duplicates, invalid evidence or date/classification conflicts. B is not a guarantee of historical action completeness, financial interpretation or source revision completeness. A current/late corroboration cannot establish what a historical website displayed. Review those limits independently for validation. Unknown/range amounts alone stay C for qualitative research and cannot fill an exact-materiality model input.

The primary experiment uses complete non-stale A/B/C records. A/B-only sensitivity is run separately. Pairwise-available descriptive sensitivity preserves per-question denominators and can include stale fields; it is never the model cohort. Tier counts over parsed source records are not unique-event counts. Issuer retention audits explain the Bajel exclusions rather than asserting the underlying disclosures are useless.

`research/experimental-protocol.json` freezes the current exploratory specifications: earliest 60% of distinct dates train, later dates test, training outcomes purged at the test boundary, minimum eight training/four test observations and two training classes. Those minima merely permit a numerical exercise. Logistic C=0.25, median imputation with missing indicators and standardization are fitted on training only. There is no hyperparameter selection or calibration fit. Specifications are constant rate, company rate, historical memory, order-size logistic, three-input financial health, size/volume/debt-change, and size-plus-memory logistic. Training memory features use only earlier available training outcomes; test memory uses only frozen training issuers/outcomes. Held-company folds exclude that issuer from fitting, preprocessing and retrieval.

Accuracy, Brier, two-bin uncalibrated ECE, exact predictions, coefficients, tier counts, chronological IDs, purged IDs, memory sources and 20/50/100-bps event-level cost scenarios are saved. The reliability plot is explicitly exploratory; no independently verified test labels or confidence bands are implied. Cost results are arithmetic overlapping event-level long returns, not portfolio performance; drawdown remains undefined. No boosted-tree experiment or live deployment is added.

Rebuild both tracks and the frontend's retained research payload without starting a server:

```powershell
.\.venv-research\Scripts\python.exe -m tools.run_fundamental_research
```

Or replay the retained current cohort into the separate experiment files (this does not rebuild the main workbench/API payload):

```powershell
.\.venv-research\Scripts\python.exe -m tools.run_research_experiments
```

Read `research/results/current/EXPERIMENTS.md` and `experiments.json`. The same results appear in Research > Experimental learning when the user deliberately starts the app. `experimental-reliability.png` is a real two-bin diagnostic, separate from the validated-track calibration figure. Use the Python 3.11 research environment for repeatable package/float fingerprints. Full app tests use `.venv`; isolated experimental fit tests also run in `.venv-research`.

The KEC November discrepancy is resolved from retained evidence: exchange record 106044209 is 4 November 2024 21:08:34 IST, and the original issuer/filing dateline says 4 November. The URL's 5-Nov slug is not a publication timestamp. Stored 4-Nov 23:59:59 is a later conservative bound; the audit exposes both times rather than silently rewriting facts or assuming a timezone conversion.
