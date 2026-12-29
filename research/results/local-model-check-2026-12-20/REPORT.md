# API and local-model check ? 20 December 2026

System started at user request; actual status endpoint confirmed running backend matches disk, nine active workers, historical session 2026-12-18 with 65 left and 72 right candidates. Services remain running. No old messages were manually resent.

## What the counts mean

- 4,945 prospective source records represent 3,895 unique document hashes.
- 201 company-profile document records; 360 shortlist-document records represent 348 unique hashes.
- Deduplicated across those three source categories: 4,438 document hashes. These are acquired sources, NOT 4,438 verified financial extractions.
- API extraction-role records: 1,517; application-schema-valid records: 942. Retries, multiple documents per request and repeated documents mean calls cannot be equated to documents or verified facts.
- API classification: 5,042 call records / 2,980 schema-valid. Economic reasoning: 4,522 / 2,387. Financial analysis: 3,609 / 1,590. Snapshot includes activity from 11 December onward, not a clean isolated API-only experiment.
- Exact unique documents successfully extracted in a strictly API-only period cannot be established from these aggregates; no isolated API-only period boundary was recorded.

## Component effects

FinBERT weights/tokenizer are absent. The current supplementary scorer is a word-based financial lexicon. Code search found its result recorded as sentiment_feature; it is not an independent delivery condition or extracted-fact replacement. MiniLM is a separate retrieval aid, not a generator of source facts.
The TF-IDF/logistic classifier is installed. It can classify and suppress high-confidence routine documents before the deep model queue. It can therefore affect exposure to evidence, despite not generating financial implications. Source excerpts and citations still require validation.
Retained analysis classification methods: [{"method": "not_recorded", "analyses": 1868}, {"method": "local_distilled_tfidf_logreg_v1", "analyses": 29}, {"method": "official_filing_exact_span_v1", "analyses": 17}, {"method": "provider", "analyses": 542}]. Missing methods must not be counted as provider-only or local-only evidence.

## Source-based sensitivity check

Twelve retained noncommodity messages were tested with the local sentiment feature forced positive/negative/neutral. Decision and narrative fields were identical in all twelve. This is a deterministic downstream sensitivity check, not a new generative-model ablation or independent truth benchmark.
Seven local classifications were accepted as reported developments; none of these twelve was accepted as irrelevant. Arshiya routine creditors-meeting text was classified broadly as debt_or_solvency. Tega and Aurionpro old contracts were recognised as contracts, but that label does not establish novelty. The source-date and procedural-notice gates hold them.
No external LLM calls or Telegram sends were made by the check. The normal running application remains authorized to process eligible work independently.
37 focused alert-quality, importance and timestamp tests pass. They do not establish current live model reliability.

## Next required validation

Use a separate frozen, source-evidenced unseen corpus with first-publication dates, parent/subsidiary identity, current economic event and misleading administrative cases. Compare identical source packs with provider-only classification versus local routing; count material false suppressions, wrong directions, numerical errors, source contamination, latency and API calls. Do not promote confidence labels based only on these audited twelve.