# Runtime business intelligence: complete-cycle workflow

The three requested real cases have completed runtime interpretation, evidence retrieval, Gemini 3.6 economic reasoning and a separate financial critique. These executions do not establish independently correct economics or stock-prediction skill. Current counts, actual models, hypotheses, source citations, earlier developments, observed returns and limitations are in [the current report](../research/results/current/AUTONOMOUS_BUSINESS.md), `autonomous_business.json` and `intelligence_cycles.json` beside it.

## What changed

- The user explicitly switched economic reasoning from Gemini 3.8 Flash to **Gemini 3.6 Flash**. Earlier 3.8 timeouts/503s remain recorded as service failures, not proof of incapability.
- Pydantic single-value `const` is translated to an equivalent one-value `enum` for Gemini. Application validation remains strict; earlier nonconforming outputs remain failed records.
- Transient HTTP/network failures have bounded exponential-backoff retries. Every HTTP attempt is logged and consumes the local call budget. Authentication and HTTP 429 failures are not retried automatically.
- The provider confirmed a Gemini 3.6 free-tier daily limit of 20 requests. `runtime/inference/gemini/quota-state.json` records the provider retry deadline and blocks new clients until it expires. No billing upgrade, built-in search tool or unannounced model substitution was used.
- Active research generated real search queries, selected real primary disclosures and acquired historical ICICI Bank and LIC Housing Finance evidence beyond the original EPC universe. Search results published after the subject event are ineligible for historical exposure.
- Earlier official developments, source-bound observed broker returns and a qualitative confidence/abstention decision now complete the research cycle. New bank/HFC prices were acquired freshly through SmartAPI v2; old prices are reused only with an explicit retained-data label.

## Capability audit

| Component | Actual state |
| --- | --- |
| Original graph | Eleven manually authored provisional relationships and fixed catalyst rules; preserved as a baseline. |
| Document extraction | Real Gemini 3.5 Flash-Lite and explicitly logged 3.6 override requests. Exact source/page/block quotes, hashes, scope, dates and rejected claims retained. |
| Event interpretation | Real structured model calls; actual stage model recorded. Earlier 3.1 service failures and explicit 3.5/3.6 overrides remain visible. |
| Economic reasoning | Real Gemini 3.6 hypotheses, assumptions, counterarguments, unknowns and abstentions. No encoded company/direction answer. |
| Financial challenge | Separate automated critique; reasoning and critique may use the same model. This is not independent assessment. |
| Active discovery | Model plans and source selection with a coding-agent web-search bridge. Local unattended free search connector unavailable. |
| Financial arithmetic | Deterministic Python scenarios, with sourced inputs and assumptions distinguished. No company earnings forecast is invented. |
| External memory | Small researcher-selected pool of original prior developments, runtime interpretation and chronological retrieval. Not a representative causal sample. |
| Outcomes | Real source-bound stock/Nifty daily bars, aligned windows, provenance, timing, missing-series status and explicit cost scenarios. Adjustments remain unverified. |
| FinBERT | Not executed in this study. |
| MiniLM | Existing historical research encoder retained; new external-event retrieval is explicitly lexical. |
| Predictive learning | Frozen 35-order experiment preserved. No external-event model, independent gold accuracy or calibrated probability established. |

## Reproduction and startup policy

Keep `GEMINI_API_KEY` only in private `.env`. Existing research dependencies suffice; no extra SDK, local generative model or model server is needed.

```powershell
# Offline: revalidate actual retained extraction responses.
.\.venv\Scripts\python.exe -m tools.run_business_intelligence --replay-extractions
# Offline: recompute latest cycles from retained analyses, source evidence and prices.
.\.venv\Scripts\python.exe -m tools.complete_intelligence_cycles
# Offline: refresh the report/read-only frontend bundle.
.\.venv\Scripts\python.exe -m tools.run_business_intelligence
# Network: explicit bounded remaining inference, respecting persisted quota cooldown.
.\.venv\Scripts\python.exe -m tools.complete_intelligence_cycles --resume-study --max-calls 14
```

`--acquire-history` acquires missing selected public history sources. `--acquire-prices ICICIBANK-EQ LICHSGFIN-EQ` explicitly requests the bounded two-instrument price acquisition. Existing `tools.run_business_intelligence --analyze` supports explicit classification-model selection, timeout and retry settings. `server/active_research.py` exposes reusable plan, exact search-packet binding, selection, source acquisition and dated extraction steps. Search-result packets are produced by the actual search bridge, not by a model pretending to have searched.

Default commands above are offline except those explicitly marked network. No command starts a listener or continuous collector. Reading `/api/research/business/runtime` invokes no model. Research > Business knowledge displays retained results when the user independently starts the app. Telegram predictions, delivery and trading remain disabled.

## Free-tier constraints and model provenance

Default roles are 3.1 Flash-Lite for classification, 3.5 Flash-Lite for bulk extraction and 3.6 Flash for economic reasoning and financial analysis. Overrides are explicit client settings; `configured_primary_model`, `explicit_model_override`, actual `model`, returned model version, usage, individual attempt ID and retry index are retained. The bounded resume command explicitly selects 3.6 for remaining stages. No alternate role is selected to circumvent a quota denial.

[Google's pricing documentation](https://ai.google.dev/gemini-api/docs/pricing) lists free generation for the selected models but does not provide free built-in Google Search grounding for these Gemini 3.x API requests. No paid grounding was enabled. Remaining request allowance is not invented: the local scheduler follows observed provider quota responses, and other clients may share the account budget. [Rate limits are project- and model-dependent](https://ai.google.dev/gemini-api/docs/rate-limits).

## Evidence and chronology

Original documents, acquisition receipts, sources and immutable hashes remain in the existing SQLite workspace. Runtime requests and responses are retained under `runtime/inference/gemini`; research calls also enter `research_generative_calls`. New assertions use `research_generated_claims`; completed analysis executions use `research_economic_analyses`. Old graph rows and frozen order snapshots are not rewritten.

Document selection is bounded and generic, with optional model-generated research focus. Location numbers remain original PDF pages or clearly marked HTML text blocks. Selected/truncated coverage is explicit. Exact-span matching is not semantic entailment: generic subsidiaries, joint-operation ownership, identity-as-financial-metric and headcount errors are quarantined by general checks. Current ontology exclusions do not delete earlier raw records.

Historical retrieval excludes unknown dates, future evidence, stale claims, conflicting relationships and outcomes not yet observable at the subject event. A model-read SEC filing date remains provisional. An NSE archive timestamp corroborated by the document signature may provide a conservative day-end Tier C bound; conflicts are excluded. This is not an independent exchange receipt or certificate of first availability.

Daily outcome observation enters at the next benchmark session strictly after the event's IST date, then observes five sessions including entry. This conservative convention misses some intraday reaction. Original price rows must match retained broker-source bytes; conflicting versions and missing/zero-volume stock legs are excluded. Nifty-adjusted returns are differences of simple percentage returns. The 50bps round-trip cost is an illustrative long-return scenario, not measured actual costs, portfolio performance or a recommended trade.

## Evaluation limits

`research/runtime-control-reference.json` was frozen before runtime control responses and is kept out of model inputs. It is a source-based assessment prepared by the coding agent, not independent expert gold. Report observable source-constraint agreement separately from independent discovery/direction accuracy, which remains unavailable.

The three main cases were already used during development; they are not untouched test observations. Additional controls are previously unused by this runtime pipeline, not proven unseen in the models' pretraining. A common policy across companies remains one clustered development. Its proposal and final rule are linked disclosures, not independent samples.

Financial materiality stays unknown without sufficient scoped inputs. ICICI's historical 49% repo-linked standalone domestic loans differ from 51% linked to all external benchmarks. A scenario holding the old asset mix constant and fully passing through a 50bp cut implies a 24.5bp reduction in gross yield on that loan book before funding offsets; it does not establish net earnings impact. Company-wide or contract margins, cash flows, product overlap, supplier compliance and geographic revenue cannot be assumed.

Initial automotive reasoning referred broadly to other BIS-regulated jurisdictions, while the cited rule concerns US transactions; that wording requires review. A Chinese joint venture alone does not establish US-bound covered components. Earlier transmission planning undermines any claim that the later government summary is necessarily a new surprise. Independent original timestamps, current entity continuity/TMPV restructuring, complete competitive overlap, unseen expert-reviewed evaluation and reliable market-prediction calibration remain unfinished.

A successful execution is evidence that connected runtime components ran. Its substantive reasoning must still be assessed. No schema-valid response, test pass, additional database row or observed return is treated as a verified financial claim or predictive success.
