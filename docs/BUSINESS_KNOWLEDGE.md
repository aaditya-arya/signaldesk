# Business knowledge and event-first financial intelligence

SignalDesk's objective is to understand business consequences, not only order announcements. This first implementation supplies a small, inspectable business-relationship layer. It does not claim general economic understanding or validated market predictions.

1. **Storage uses the existing research SQLite database.** `research_business_entities` stores stable research identities; `research_business_relationships` stores typed, sourced assertions; `research_business_developments` stores retained real catalysts; `research_business_runs` preserves deterministic snapshots. No Neo4j service or new database deployment is required.

2. **Relationships carry their evidence and limits.** Each seed assertion must match an exact span on an original retained page and the original artifact hash. It records source ID/URL/hash, page, known-from timestamp, geography, scope, provisional status, unknown ownership/revenue fractions and validity caveats. Unknowns are not zero. Quote agreement is not independent financial verification.

3. **The first seed is deliberately small.** All twelve configured companies have research identities, but only KEC, KPIL and Skipper have mapped business assertions. The seed includes transmission activity/products, reported PGCIL customer relationships, KPIL's named LMG subsidiary/Swedish T&D activity and Skipper's steel-billet input/tower manufacturing. LMG's full legal identity and ownership fraction are unresolved. Geographic activity is not geographic revenue. Competitors, suppliers and company-specific regulatory applicability are not filled from guesses or from generic peer lists.

4. **The real catalyst is a dated government report.** [PIB release 2057980](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2057980), posted 23 September 2024 at 18:38 IST, discusses finalisation of a multi-year transmission plan. The whole page is retained with its receipt and hash. This report may repeat earlier information; no first-disclosure or surprise-event claim is made. Its plan total is not procurement already awarded or company revenue.

5. **The initial discovery path is explicit.** A curated rule maps that report to transmission-demand exposure in India. Bounded traversal starts at each listed company, follows at most two ownership links and then matches a specific business-activity edge. The target geography must be on that actual business edge. An unrelated parent geography cannot turn a Swedish subsidiary's project into Indian exposure. Common customers or a common sector do not automatically establish competing products, substitute capacity or profits.

6. **Temporal restrictions are conservative.** Relationship availability must strictly precede the catalyst. Expired, disputed, future and more-than-365-day-old assertions do not route in the default demonstration. A missing end date does not establish perpetual ownership/activity. This is a historical 2024 replay, not a fully current 2026 company map. Company registry entries themselves are configured research identities, not independently audited historical listing/entity resolution.

7. **Three hypotheses are produced, not three predictions.** KEC/KPIL/Skipper have source-supported earlier domestic transmission activity. That creates a possible demand connection despite none being named in the policy text. Procurement share, geography-specific revenue, margins, financing and incremental earnings are unquantified. Competition, capacity, working capital, execution delays and prior anticipation are counterarguments. No market outcome or policy-comparable sample is fabricated.

8. **The components remain separate.** Source reliability describes retained official evidence without inventing confidence; fundamental direction is conditional; financial materiality is undetermined; comparable historical evidence for this catalyst family has not been acquired; market-reaction probability is unavailable. The 35-order-event experiment is not validation of this graph, policy reasoning or broader vision.

9. **Paper previews explain the reasoning.** They include catalyst, economic transmission, actual business path, potential impact, counterarguments, fundamental direction, materiality, comparable-evidence availability, market-probability availability and sources. They do not invoke Telegram, change the existing alert gate, approve facts or place orders. A hypothesis preview is not a qualified informational/predictive alert.

10. **The routing code also distinguishes commodity roles.** Structured input-price increase/decrease rules can distinguish consumers and producers, but only isolated method fixtures test these opposite directions. No real commodity-shock backtest, general news classifier or validated commodity model is claimed. Unsupported catalyst types return no mapping rather than a fabricated exposure chain.

11. **The interface and API are read-only.** Research > Business knowledge shows the retained historical catalyst, companies found, sources, paper previews, relationship inspector and missing dimensions. `/api/research/business` returns the snapshot; `/api/research/business/companies/{id}` inspects a configured company's direct and subsidiary relationships. The company inspector preserves assertions and their timestamps; only discovery applies the dated routing filter. No server is started to create these files.

12. **Remaining layers need evidence and evaluation.** Autonomous relationship extraction, robust entity resolution, ownership changes, geographic revenue, equivalent products, supplier dependencies, legal policy scope, contract pass-through, spare capacity, quantified earnings scenarios, economic-event comparables, independent review and calibrated market models remain unfinished. The user-supplied TMPV/JLR example is an illustration, not a seeded company-policy fact.

Offline replay:

```powershell
.\.venv\Scripts\python.exe -m tools.build_business_knowledge
```

Explicit one-page fresh official-policy acquisition, followed by the build:

```powershell
.\.venv\Scripts\python.exe -m tools.build_business_knowledge --acquire-policy
```

Acquisition uses the existing public-source reader's HTTPS host checks, robots rules, size limits and time bounds. A failed fresh request must not be silently substituted with a retained response. Normal replay is explicitly offline.

Read [the current business demonstration](../research/results/current/BUSINESS_KNOWLEDGE.md), [the snapshot](../research/results/current/business_knowledge.json), [the seed assertions](../research/business-knowledge-seed.json) and [VISION.md](../VISION.md). Existing order-study outputs stay separate; graph assertions and hypotheses do not increment verified facts, market labels or evaluated prediction counts.
