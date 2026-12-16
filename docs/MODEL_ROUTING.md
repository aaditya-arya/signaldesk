# Bounded free-tier model routing

All runtime generative research uses `server/gemini.py` and its shared router. The editable [registry](../research/model-registry.json) records exact API IDs resolved from authenticated official model metadata, context/output limits, native/local JSON adapters, displayed RPM/TPM/RPD and task qualifications. Candidate order expresses the user's initial preference, not a measured quality ranking. Embedding endpoints cannot receive generative tasks. Decision 1 exposes `createDecision`, not `generateContent`, and remains disabled pending a separate evaluation and quota check.

Only free-tier, task-qualified models are eligible. Existing retained experimental executions qualify the original task assignments; additional assignments require the public-source smoke checks. These checks are coding-agent-defined scope, quotation, offsetting-channel and abstention checks. They are not independent expert benchmarks. The compound smoke set is small and does not establish discovery recall, broad economic competence or predictive value. Failed, unavailable and offline-revalidated responses remain distinguishable in the retained benchmark artifact.

The Gemma adapter requests a JSON object in the prompt, accepts a single complete JSON code fence, and validates locally against the identical JSON Schema. It never repairs incomplete JSON. Gemma uses the documented minimal thinking setting in these bounded smoke tests; broader reasoning quality remains to be evaluated. No tools, grounding charges or billing upgrades are enabled.

## Failure and scheduling policy

| Condition | Action |
|---|---|
| Model-specific daily quota response | Persist deadline, at least next midnight Pacific and any longer provider delay; try the next qualified model |
| Model-specific minute quota | Persist RetryInfo/Retry-After delay; try another qualified model |
| Ambiguous/project-wide quota or HTTP 401/403 | Persist project stop; no rotation to evade restrictions |
| HTTP 500/502/503/504 or transport timeout | Bounded exponential backoff with jitter, then persistent model circuit and qualified fallback |
| Unsupported model capability | Circuit model, record error, try qualified alternative |
| Malformed permanent request or provider safety rejection | Terminal task failure; correction required, no automatic resubmission |
| Invalid JSON/schema/citation/financial-scope response | Reject response; try another qualified model |
| Every qualified model unavailable | Retain unfinished task; return explicit deferral |

The SQLite router ledger atomically reserves requests and conservatively estimates input tokens using UTF-8 bytes plus framing allowance. Actual returned usage replaces estimates. Safety budgets use 80% of RPM, 85% of input TPM and 90% of RPD. Oversized prompts are deferred for evidence selection rather than silently truncated. The client-wide `max_calls` counts every network attempt across all retries and fallback models. Retained old attempts seed local daily accounting. Local counts are not the remaining shared project quota; the same project may be used elsewhere. An interrupted request remains a reservation with unknown response/usage rather than an invented success or failure.

The local key remains private. Google documents project-scoped quotas and midnight-Pacific daily resets: [rate limits](https://ai.google.dev/gemini-api/docs/rate-limits). Free input/output availability was checked against [official pricing](https://ai.google.dev/gemini-api/docs/pricing). Gemma adapters follow [official hosted Gemma documentation](https://gemma.ai/deployment/gemini-api/). These sources do not expose remaining project capacity or independently attest the account's billing state. Billing was not enabled.

## Checkpoints and recovery

Tasks persist their public evidence, prompt/schema fingerprints, output bound, status and lease. Identical completed stages reuse validated outputs; changing source evidence, prompt or schema creates a new task. Model probes include model identity in the cache key, preventing one model from receiving credit for another's output. Immutable attempt logs retain requested/actual model, fallback reasons, per-model retry index, usage, latency and deterministic validation result. Statistical or independently reviewed correctness is a separate question.

No daemon starts automatically. Automatic selection/recovery occurs on the next bounded research execution. A due unfinished stage can also be resumed explicitly:

```powershell
.venv\Scripts\python.exe -m tools.model_routing
.venv\Scripts\python.exe -m tools.model_routing --resume --max-calls 4
```

The first command is offline status/snapshot only. `--resume` sends a bounded number of requests for due non-probe tasks, respecting cooldowns and leases. It stores completed stage checkpoints; rerun the original pipeline command to assemble its downstream analysis. It does not silently replay an entire extraction pipeline or start a continuous worker. Failed permanent requests and quality probes are excluded from automatic recovery.

Explicit bounded checks, when capacity is available:

```powershell
.venv\Scripts\python.exe -m tools.model_routing --benchmark --models gemini-4-hydrogen,gemma-4-31b-it --max-calls 4
.venv\Scripts\python.exe -m tools.model_routing --demo --max-calls 6
```

The demo resumes the three existing source-bound real cases, preserving earlier classifications. It can defer honestly when no qualified reasoning model is available. The existing completed analyses and original order study remain available regardless of provider outages. Servers, collectors, Telegram delivery and trading stay disabled.

## Remaining limits

- No independent economic reasoning gold set or model ranking exists. The two common smoke cases do not measure general discovery, historical recall or financial accuracy.
- Model metadata proves advertised capability, not available inference quota. Persistent health is observed state, not a guarantee about future availability.
- Evidence gates check JSON, exact quotations, company/claim linkage and restricted financial scope. They cannot automatically establish causal validity or entailment of every economic assertion.
- The active-search connector still requires the coding-agent bridge. No free unattended web-search credential was added.
- Background recovery is intentionally off. Stage checkpoint recovery is implemented; full unattended workflow orchestration is not claimed.
- No new verified training labels, market probabilities or trading performance follow from routing tests.
