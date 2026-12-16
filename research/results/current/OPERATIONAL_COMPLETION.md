# Operational completion check — 12 December 2026

**Verdict: NOT READY — CRITICAL BLOCKERS REMAIN.**

The blank drawer and misleading retry handling were corrected and checked in the actual restarted application. A fresh direct corporate case reached a supported, limited conclusion after correction. Reliable indirect discovery, an observed prospective outcome and actual Level 2 Telegram delivery have not been demonstrated. Code changes and passing checks do not establish V1 completion.

## Deployment and usability

- The user authorized the controlled restart with Telegram held, then instructed that the entire system be stopped at the end. The restarted production daemon was PID **20228**, loaded at **06:26:17 UTC / 11:56:17 IST**.
- Loaded backend **`02cb4846a071903bbd89`** matched the backend on disk. Served frontend **`beef798efbf59297086e`**, built at **05:49:46 UTC**, was identified through the actual status endpoint and build manifest. `/api/system/status` now exposes loaded/disk identities and whether another restart is required.
- The news drawer mounts outside transformed page ancestors, bounds its own scrolling to the viewport and restores focus without scrolling the page. In the final actual-browser check, a card opened after scrolling to **1372px** had its overlay at **0px**, drawer height **1000px**, and visible title at **114.5px** in a 1000px viewport. The top-of-page case also worked. Browser runtime exceptions: **0**. This was the real localhost application and production data, not a mocked page.
- Telegram was held at process level throughout. Saved selectivity, alert levels and limits were preserved during restarts. Stopping at the end intentionally pauses workers; it does not delete queues, databases or delivery receipts.

Evidence: [runtime identity](../operational-completion-2026-12-12/runtime-version.json), [browser measurements](../operational-completion-2026-12-12/browser-results.json), [scrolled drawer](../operational-completion-2026-12-12/scrolled-card.png).

## Failure handling and acquisition corrections

Provider quota, timeout, connection failure, invalid schema, rejected citations, missing company evidence and unsupported financial reasoning now have separate persisted failure categories. HTTP 200 with an invalid quote is recorded as an evidence failure, not a transport failure. Schema/citation output receives at most one alternate model for that input; missing evidence and unsupported reasoning stop same-input model switching. A completed abstention no longer schedules another capacity retry. Active task leases defer to their real expiry instead of being mislabeled invalid responses.

The existing single bounded correction pass remains responsible for acquiring available missing evidence or narrowing a conclusion. A failed correction preserves the original assessment. These rules bound waste; they do not guarantee correct interpretation or successful research. Deep-job request/usage metrics are persisted; correction requests remain available in individual call records and successful correction payloads.

A real acquisition defect was found during the indirect case: PIB's `PressReleseDetail.aspx` URL returned a release-list page instead of the requested article. The corrected collector uses `PressReleasePage.aspx` and verifies the visible release ID. HTML extraction uses the article body, excluding navigation and date/ministry controls. The wrong response and original assessment remain preserved as failed evidence, rather than being replaced silently. PIB index selection also sorts dated release leads before applying its limit, avoiding ministry-order bias. Date-only publication bounds remain explicitly marked and are not exact exchange timestamps.

The changed Gemini key successfully authenticated against the model-list endpoint. Actual research requests also returned HTTP 200. This establishes access, not reasoning accuracy. Existing local quota accounting was not reset merely because the key changed. No billing or model-qualification bypass was enabled.

## Genuine operational demonstrations

Inputs were newly acquired official index leads, absent from the existing source/collector URL set at selection. A bounded intake inserted publisher records into the production queue; normal running fast/deep/correction workers performed the investigations. No company answers, hypotheses, model responses or outcome labels were supplied. This is **assisted selection of fresh operational inputs**, not proof of unattended discovery of those exact links. Other pending deep work was briefly deferred for these checks; original due times were retained for restoration.

Full inputs, source packs, frozen outputs, failures and request attribution are in [operational cases](../operational-completion-2026-12-12/operational-cases.json). Request totals below count stored provider calls containing each case's source evidence, including failed output validation. They exclude local no-request deferrals.

### A — direct corporate financial investigation

**RailTel:** [official filing](https://nsearchives.nseindia.in/corporate/RAILTEL_11122026110917_Railtel_Order_Book_Company_Rep_101226.pdf), exchange assertion **11 December, 11:09:33 IST**; acquired **12 December, 11:47:49 IST**.

- Source: three-year Indian Navy maintenance contract for IP MPLS and captive SATCOM, **₹525.3124 crore including tax**, quarterly billing, completion through 17 December 2029.
- Initial deep work took **64.5 seconds**, consuming **5 requests**. Review rejected claims of margin accretion and stable inflows because costs, net-of-tax revenue and suitable financial denominators were missing.
- The bounded correction took **28.0 seconds**, consuming **3 requests**. It removed those unsupported claims and retained a conditional, potentially positive contract/revenue-visibility hypothesis. Profitability and financial materiality remain **undetermined**. Final review reported no unsupported claims, while retaining the missing inputs.
- Total **8 provider requests**: `gemini-3.1-flash-lite` ×4, `gemma-4-26b-a4b-it` ×3, `gemma-4-31b-it` ×1. Intake to corrected assessment was approximately **7 minutes 22 seconds**, including queue waits.
- Historical retrieval returned **no meaningful comparable events**. Market reaction probability: **unavailable**. Final assessment: **research candidate**, not independently verified. Importance gate: **investigate**, not deliver. **No Telegram alert.**

**Additional direct case, BHEL:** [official filing](https://nsearchives.nseindia.in/corporate/BHEL_11122026152149_order-io-nigeria11122026.pdf), exchange assertion **11 December, 15:22:03 IST**.

- The engine extracted a **₹2,000–2,500 crore** contract range, nine gas-turbine generator packages for Dangote fertilizer projects in Nigeria/Ethiopia and **32-month** execution. It acquired provisional consolidated annual revenue of **₹33,782.18 crore**, FY ended March 2026. A range was not silently converted to a precise fast-path order amount.
- Initial deep analysis took **123.7 seconds / 6 requests**. Review flagged unsupported profit/margin implications. The correction attempted **2 additional requests**, then stopped on **HTTP 200 citation validation failure**. It was not labeled a connection problem or endlessly retried.
- Total **8 requests**: 3.1 Flash-Lite ×4, 3.5 Flash-Lite ×3, Gemma 31b ×1. Final state: **critique flagged; correction blocked**. No meaningful historical comparable or eligible alert emerged. This case is **not** a successful reviewed financial investigation.

### B — indirect economic investigation

Input: [PIB release 2347861](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2347861&lang=2), dated **10 December 2026**: Indian Railways approved **₹468 crore** for development of Lokmanya Tilak Terminus. The original news did not name the proposed listed supplier.

- After correcting the wrong detail endpoint, the actual article was freshly acquired and its release identity checked. The wrong-source attempt remains separately identified and consumed **1 classification request**; it is excluded from successful demonstrations.
- The correct-source deep analysis took **29.5 seconds / 5 requests**. It retrieved VISL industrial-capacity claims and proposed a possible supply relationship. Review correctly found that generic pipe/coke capacity did not establish suitability, procurement participation, a contract, revenue exposure or materiality for this specific project.
- A **2-request** correction removed the hypothesis and **abstained**, citing absent vendor/contractor/procurement evidence. Correct-source total: **7 requests**, 3.1 Flash-Lite ×5, Gemma 31b ×1, 3.5 Flash-Lite ×1. Corrected intake to final decision was approximately **62 seconds**. No meaningful historical comparable, company-specific impact estimate or alert resulted.
- **Demonstration not achieved:** the pipeline processed an unfamiliar external event and suppressed an unsupported connection, but did not autonomously establish a defensible affected Indian listed company. Current lexical knowledge retrieval and bounded official discovery remain insufficient for this case. A conditional industry opportunity does not require a signed vendor contract, but it does require evidenced business/product relevance; that was missing here.

### C — administrative announcement suppression

Input: [Swelect postal-ballot newspaper publication](https://nsearchives.nseindia.in/corporate/SWELECTES_11122026171053_SESL_CL_NewspaperAdvt_11122026Sd.pdf), exchange assertion **11 December, 17:11:05 IST**.

The normal relevance gate froze **`filtered_administrative`** at intake. **0 LLM requests, 0 fast/deep jobs, 0 alerts.** This decision used the official index's title/description; the PDF itself was not acquired for this suppressed case. No financial conclusion or historical outcome was invented. Suppression was demonstrated; detailed document interpretation was not.

### D — matured market outcome and learning

**Blocked by actual chronology and data availability.** No genuine prospective outcome was observed in the final snapshot. The earliest company outcome-entry threshold in the retained baseline was **11 December at 19:42 IST**, after the regular session; these new demonstrations ran on Saturday, 12 December. A completed next-session outcome cannot exist yet under the current entry policy. Identity and intraday-series gaps also remain in other tasks.

At **12:06:41 IST**, the production outcome queue held **460 tasks**: **331** waiting for future market data, **77** for intraday series and **52** for instrument identity; observed outcomes **0**. These are tasks across horizons/revisions, not 460 distinct events. No price was backfilled into a supposedly prospective entry, and no label was fabricated. The separate historical experimental cohort remains 40 records; independently verified training labels remain 0. Non-order developments also lack a demonstrated general experimental-feature bridge.

The requested genuine matured-outcome-to-learning demonstration therefore remains **unperformed**. Persistence and conversion code are not a substitute for that demonstration. [Outcome snapshot](../operational-completion-2026-12-12/outcome-state.json).

### E — actual Level 2 Telegram delivery

**Not demonstrated.** No selected case met the current importance gate. No request for permission to send an unsupported alert was made. All external delivery stayed held; the actual delivery receipt count remained **9** (one earlier connectivity message and eight earlier Level 1 messages), with **no new message and no Level 2 receipt**.

The process supports authorizing one specific eligible Level 2 alert while all other delivery stays held. That path still requires the user's approval of a concrete real alert and an actual Telegram receipt; an isolated mocked send is not operational proof. [Controls and receipt counts](../operational-completion-2026-12-12/delivery-and-controls-before-stop.json).

## Acceptance evidence recovered, with a material qualification

The original audit, remediation and V1 RC files were found in retained `.gemini/antigravity/brain/.../scratch` directories outside this workspace. They were copied unchanged, with original paths, file metadata and hashes in [PROVENANCE.json](../../acceptance/recovered-originals/PROVENANCE.json). **39 recovered-file hashes matched their recorded provenance.** No reference was reconstructed. The original frozen reference hash matches the cited digest:

`d21678dee0adde51a6ddf758bf53932cf7e18a29983b995e6b8f3366150a0cd1`

However, the recovered `run_remediation_20_cases.py` explicitly constructs three **synthetic/public-style** holdout inputs: HAL, BEL and AUROPHARMA. These are software fixtures, not independently acquired official developments. Prior descriptions implying that these three demonstrated unseen real-world correctness must not be relied on. Original files remain preserved. Also, reference case 20 describes an ambiguous rumour response while the underlying document concerns a fire and resumed operations; frozen expected answers themselves require source-based scrutiny.

Recovery resolves the missing-artifact problem. It does **not** independently validate every old case or prove the reported completed investigations correct. No successful benchmark case was repeatedly rerun during this operational check.

The four original scorecard/experiment files retained their pre-check hashes: [preservation evidence](../operational-completion-2026-12-12/preserved-experiments.json).

## What is working, and the smallest remaining acceptance work

Working in the actual application: official document acquisition within access limits; structured extraction; reusable sourced company claims; model routing; financial critique; bounded correction that can narrow a claim; administrative suppression; persistent queues; frozen assessments; and the repaired drawer with identifiable deployment versions.

Still needed before declaring the requested autonomous V1 cycle complete:

1. Establish a genuinely relevant indirect company connection from fresh evidence through the existing research path. Generic lexical overlap is insufficient. Do not solve this by hardcoding a company or relaxing citations.
2. Obtain one useful, sufficiently supported, important Level 2 conclusion; then secure specific delivery permission and record its actual Telegram receipt. The current selected cases do not qualify.
3. Observe a real eligible market outcome after its entry/horizon matures and demonstrate its correct experimental eligibility without promoting it to independently verified training.

BSE acquisition remains restricted by HTTP 403; broad unattended web search is still limited. Free-tier availability, citation failures and missing financial context remain practical limitations. None is solved merely by changing the key. No prediction probabilities, Level 3, billing or trading were enabled. No market charts, dashboard or interface redesign were added in this step.

Shutdown evidence is recorded separately in [shutdown.json](../operational-completion-2026-12-12/shutdown.json). The system is intentionally stopped at the end of this check, as requested.
