# SignalDesk — Multi-Model Routing & Benchmark Report

Snapshot: `2026-12-16T05:14:12.197259+00:00`. Local accounting only; other applications may consume the same project quotas. Bounded resume command only; no background process is started.

| Measure | Value |
| --- | ---: |
| Local retained attempts | 6674 |
| Reserved requests without response record | 29 |
| Fallback attempts | 5394 |
| Actual input tokens | 14012233 |
| Actual output tokens | 2367765 |
| Unfinished tasks | 2014 |

## Task Routes

| Role | Candidate Chain | Currently Qualified Models |
| --- | --- | --- |
| `extraction` | `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemma-4-31b-it`, `gemma-4-26b-a4b-it`, `gemini-secondary:gemini-3.5-flash-lite`, `gemini-secondary:gemini-3.1-flash-lite`, `gemini-secondary:gemma-4-31b-it`, `gemini-secondary:gemma-4-26b-a4b-it`, `gemini-premium:gemini-3.5-flash-lite`, `gemini-premium:gemini-3.1-flash-lite`, `gemini-premium:gemma-4-31b-it`, `gemini-premium:gemma-4-26b-a4b-it` | `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-secondary:gemini-3.5-flash-lite`, `gemini-secondary:gemini-3.1-flash-lite`, `gemini-premium:gemini-3.5-flash-lite`, `gemini-premium:gemini-3.1-flash-lite` |
| `classification` | `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-3-flash-preview`, `gemini-3.6-flash`, `gemma-4-26b-a4b-it`, `gemma-4-31b-it`, `groq:qwen/qwen3.8-27b`, `gemini-secondary:gemini-3.5-flash-lite`, `gemini-secondary:gemini-3.1-flash-lite`, `gemini-secondary:gemini-3-flash-preview`, `gemini-secondary:gemini-3.6-flash`, `gemini-secondary:gemma-4-26b-a4b-it`, `gemini-secondary:gemma-4-31b-it`, `gemini-premium:gemini-3.5-flash-lite`, `gemini-premium:gemini-3.1-flash-lite`, `gemini-premium:gemini-3-flash-preview`, `gemini-premium:gemini-3.6-flash`, `gemini-premium:gemma-4-26b-a4b-it`, `gemini-premium:gemma-4-31b-it` | `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-3-flash-preview`, `gemini-3.6-flash`, `groq:qwen/qwen3.8-27b`, `gemini-secondary:gemini-3.5-flash-lite`, `gemini-secondary:gemini-3.1-flash-lite`, `gemini-secondary:gemini-3-flash-preview`, `gemini-secondary:gemini-3.6-flash`, `gemini-premium:gemini-3.5-flash-lite`, `gemini-premium:gemini-3.1-flash-lite`, `gemini-premium:gemini-3-flash-preview`, `gemini-premium:gemini-3.6-flash` |
| `preliminary_reasoning` | `gemma-4-31b-it`, `gemma-4-26b-a4b-it`, `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-secondary:gemma-4-31b-it`, `gemini-secondary:gemma-4-26b-a4b-it`, `gemini-secondary:gemini-3.5-flash-lite`, `gemini-secondary:gemini-3.1-flash-lite`, `gemini-premium:gemma-4-31b-it`, `gemini-premium:gemma-4-26b-a4b-it`, `gemini-premium:gemini-3.5-flash-lite`, `gemini-premium:gemini-3.1-flash-lite` | `gemma-4-26b-a4b-it`, `gemini-3.1-flash-lite`, `gemini-secondary:gemma-4-26b-a4b-it`, `gemini-secondary:gemini-3.1-flash-lite`, `gemini-premium:gemma-4-26b-a4b-it`, `gemini-premium:gemini-3.1-flash-lite` |
| `economic_reasoning` | `gemini-4-hydrogen`, `gemini-3.6-flash`, `gemini-3.5-flash`, `gemini-3.7-flash`, `gemini-3.8-flash`, `gemini-3-flash-preview`, `gemma-4-31b-it`, `gemma-4-26b-a4b-it`, `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `groq:openai/gpt-oss-120b`, `gemini-secondary:gemini-4-hydrogen`, `gemini-secondary:gemini-3.6-flash`, `gemini-secondary:gemini-3.5-flash`, `gemini-secondary:gemini-3.7-flash`, `gemini-secondary:gemini-3.8-flash`, `gemini-secondary:gemini-3-flash-preview`, `gemini-secondary:gemma-4-31b-it`, `gemini-secondary:gemma-4-26b-a4b-it`, `gemini-secondary:gemini-3.5-flash-lite`, `gemini-secondary:gemini-3.1-flash-lite`, `gemini-premium:gemini-4-hydrogen`, `gemini-premium:gemini-3.6-flash`, `gemini-premium:gemini-3.5-flash`, `gemini-premium:gemini-3.7-flash`, `gemini-premium:gemini-3.8-flash`, `gemini-premium:gemini-3-flash-preview`, `gemini-premium:gemma-4-31b-it`, `gemini-premium:gemma-4-26b-a4b-it`, `gemini-premium:gemini-3.5-flash-lite`, `gemini-premium:gemini-3.1-flash-lite` | `gemini-3.6-flash`, `gemini-3.8-flash`, `gemini-3-flash-preview`, `gemma-4-26b-a4b-it`, `gemini-3.1-flash-lite`, `groq:openai/gpt-oss-120b`, `gemini-secondary:gemini-3.6-flash`, `gemini-secondary:gemini-3.8-flash`, `gemini-secondary:gemini-3-flash-preview`, `gemini-secondary:gemma-4-26b-a4b-it`, `gemini-secondary:gemini-3.1-flash-lite`, `gemini-premium:gemini-3.6-flash`, `gemini-premium:gemini-3.8-flash`, `gemini-premium:gemini-3-flash-preview`, `gemini-premium:gemma-4-26b-a4b-it`, `gemini-premium:gemini-3.1-flash-lite` |
| `financial_analysis` | `gemini-3.6-flash`, `gemini-3.5-flash`, `gemini-3.7-flash`, `gemini-3-flash-preview`, `gemini-4-hydrogen`, `gemini-3.8-flash`, `gemma-4-31b-it`, `gemma-4-26b-a4b-it`, `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `groq:openai/gpt-oss-120b`, `gemini-secondary:gemini-3.6-flash`, `gemini-secondary:gemini-3.5-flash`, `gemini-secondary:gemini-3.7-flash`, `gemini-secondary:gemini-3-flash-preview`, `gemini-secondary:gemini-4-hydrogen`, `gemini-secondary:gemini-3.8-flash`, `gemini-secondary:gemma-4-31b-it`, `gemini-secondary:gemma-4-26b-a4b-it`, `gemini-secondary:gemini-3.5-flash-lite`, `gemini-secondary:gemini-3.1-flash-lite`, `gemini-premium:gemini-3.6-flash`, `gemini-premium:gemini-3.5-flash`, `gemini-premium:gemini-3.7-flash`, `gemini-premium:gemini-3-flash-preview`, `gemini-premium:gemini-4-hydrogen`, `gemini-premium:gemini-3.8-flash`, `gemini-premium:gemma-4-31b-it`, `gemini-premium:gemma-4-26b-a4b-it`, `gemini-premium:gemini-3.5-flash-lite`, `gemini-premium:gemini-3.1-flash-lite` | `gemini-3.6-flash`, `gemini-3-flash-preview`, `gemma-4-31b-it`, `gemma-4-26b-a4b-it`, `gemini-3.5-flash-lite`, `groq:openai/gpt-oss-120b`, `gemini-secondary:gemini-3.6-flash`, `gemini-secondary:gemini-3-flash-preview`, `gemini-secondary:gemma-4-31b-it`, `gemini-secondary:gemma-4-26b-a4b-it`, `gemini-secondary:gemini-3.5-flash-lite`, `gemini-premium:gemini-3.6-flash`, `gemini-premium:gemini-3-flash-preview`, `gemini-premium:gemma-4-31b-it`, `gemini-premium:gemma-4-26b-a4b-it`, `gemini-premium:gemini-3.5-flash-lite` |

## Registered Generative Models

| Model | RPM / TPM / RPD | Attempts | Schema Successes | Reliability | Mean Latency (s) | Input Tokens | Smoke | Qualified Tasks |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| `groq:qwen/qwen3.8-27b` | Provider-managed | 190 | 65 | 34.2% | 1.54 | 179294 | 0/0 | `classification` |
| `groq:openai/gpt-oss-20b` | Provider-managed | 13 | 3 | 23.1% | 1.18 | 15786 | 0/0 | Pending |
| `groq:openai/gpt-oss-120b` | Provider-managed | 167 | 85 | 50.9% | 1.69 | 335299 | 0/0 | `economic_reasoning`, `financial_analysis` |
| `gemma-4-26b-a4b-it` | 30/16000/14400 | 521 | 173 | 33.2% | 8.46 | 613480 | 2/2 | `economic_reasoning`, `financial_analysis`, `preliminary_reasoning` |
| `gemma-4-31b-it` | 30/16000/14400 | 270 | 94 | 34.8% | 22.20 | 276229 | 0/2 | `financial_analysis` |
| `gemini-2.5-flash-lite` | 10/250000/20 | 3 | 0 | 0.0% | 1.35 | 0 | 0/0 | Pending |
| `gemini-3-flash-preview` | 5/250000/20 | 85 | 48 | 56.5% | 18.79 | 263736 | 2/2 | `classification`, `economic_reasoning`, `financial_analysis` |
| `gemini-3.1-flash-lite` | 15/250000/500 | 1766 | 1235 | 69.9% | 4.05 | 5063719 | 2/2 | `classification`, `economic_reasoning`, `extraction`, `preliminary_reasoning` |
| `gemini-3.5-flash-lite` | 15/250000/500 | 1223 | 651 | 53.2% | 3.00 | 2693836 | 0/2 | `classification`, `extraction`, `financial_analysis` |
| `gemini-3.6-flash` | 5/250000/20 | 98 | 66 | 67.3% | 26.07 | 307916 | 0/2 | `economic_reasoning`, `financial_analysis`, `extraction`, `classification` |
| `gemini-3.8-flash` | 5/250000/20 | 85 | 20 | 23.5% | 35.04 | 91021 | 2/2 | `economic_reasoning` |
| `gemini-4-hydrogen` | 5/250000/20 | 24 | 8 | 33.3% | 20.70 | 8908 | 1/2 | Pending |
| `gemini-3.7-flash` | 5/250000/20 | 3 | 1 | 33.3% | 27.28 | 518 | 1/2 | Pending |
| `gemini-3.5-flash` | 5/250000/20 | 4 | 1 | 25.0% | 21.74 | 518 | 1/2 | Pending |
| `gemini-secondary:gemma-4-26b-a4b-it` | 30/16000/14400 | 165 | 41 | 24.9% | 8.28 | 167763 | 2/2 | `economic_reasoning`, `financial_analysis`, `preliminary_reasoning` |
| `gemini-secondary:gemma-4-31b-it` | 30/16000/14400 | 78 | 15 | 19.2% | 15.68 | 45202 | 0/2 | `financial_analysis` |
| `gemini-secondary:gemini-2.5-flash-lite` | 10/250000/20 | 0 | 0 | — | — | 0 | 0/0 | Pending |
| `gemini-secondary:gemini-3-flash-preview` | 5/250000/20 | 19 | 12 | 63.2% | 17.80 | 53807 | 2/2 | `classification`, `economic_reasoning`, `financial_analysis` |
| `gemini-secondary:gemini-3.1-flash-lite` | 15/250000/500 | 475 | 345 | 72.6% | 4.59 | 1237441 | 2/2 | `classification`, `economic_reasoning`, `extraction`, `preliminary_reasoning` |
| `gemini-secondary:gemini-3.5-flash-lite` | 15/250000/500 | 409 | 187 | 45.7% | 3.58 | 628163 | 0/2 | `classification`, `extraction`, `financial_analysis` |
| `gemini-secondary:gemini-3.6-flash` | 5/250000/20 | 19 | 3 | 15.8% | 18.31 | 11990 | 0/2 | `economic_reasoning`, `financial_analysis`, `extraction`, `classification` |
| `gemini-secondary:gemini-3.8-flash` | 5/250000/20 | 19 | 0 | 0.0% | 18.24 | 0 | 2/2 | `economic_reasoning` |
| `gemini-secondary:gemini-4-hydrogen` | 5/250000/20 | 0 | 0 | — | — | 0 | 1/2 | Pending |
| `gemini-secondary:gemini-3.7-flash` | 5/250000/20 | 0 | 0 | — | — | 0 | 1/2 | Pending |
| `gemini-secondary:gemini-3.5-flash` | 5/250000/20 | 0 | 0 | — | — | 0 | 1/2 | Pending |
| `gemini-premium:gemma-4-26b-a4b-it` | 30/16000/14400 | 116 | 40 | 34.5% | 9.95 | 132559 | 2/2 | `economic_reasoning`, `financial_analysis`, `preliminary_reasoning` |
| `gemini-premium:gemma-4-31b-it` | 30/16000/14400 | 35 | 3 | 8.6% | 20.62 | 8327 | 0/2 | `financial_analysis` |
| `gemini-premium:gemini-2.5-flash-lite` | 10/250000/20 | 0 | 0 | — | — | 0 | 0/0 | Pending |
| `gemini-premium:gemini-3-flash-preview` | 5/250000/20 | 19 | 6 | 31.6% | 20.29 | 25517 | 2/2 | `classification`, `economic_reasoning`, `financial_analysis` |
| `gemini-premium:gemini-3.1-flash-lite` | 15/250000/500 | 474 | 310 | 65.4% | 6.78 | 1201749 | 2/2 | `classification`, `economic_reasoning`, `extraction`, `preliminary_reasoning` |
| `gemini-premium:gemini-3.5-flash-lite` | 15/250000/500 | 361 | 198 | 54.9% | 3.49 | 649455 | 0/2 | `classification`, `extraction`, `financial_analysis` |
| `gemini-premium:gemini-3.6-flash` | 5/250000/20 | 17 | 0 | 0.0% | 14.31 | 0 | 0/2 | `economic_reasoning`, `financial_analysis`, `extraction`, `classification` |
| `gemini-premium:gemini-3.8-flash` | 5/250000/20 | 16 | 0 | 0.0% | 15.45 | 0 | 2/2 | `economic_reasoning` |
| `gemini-premium:gemini-4-hydrogen` | 5/250000/20 | 0 | 0 | — | — | 0 | 1/2 | Pending |
| `gemini-premium:gemini-3.7-flash` | 5/250000/20 | 0 | 0 | — | — | 0 | 1/2 | Pending |
| `gemini-premium:gemini-3.5-flash` | 5/250000/20 | 0 | 0 | — | — | 0 | 1/2 | Pending |

## Active Health Blocks & Quota Cooldowns

- Health block `groq:openai/gpt-oss-120b`: `provider_quota_cooldown` until epoch `1797398130`
- Health block `gemini-premium:gemini-3.8-flash`: `daily_quota` until epoch `1797408002`
- Health block `gemini-premium:gemini-3.6-flash`: `daily_quota` until epoch `1797408003`
- Health block `gemini-3.5-flash`: `daily_quota` until epoch `1797408004`
- Health block `gemma-4-26b-a4b-it`: `provider_service_cooldown` until epoch `1797398183`
- Health block `gemma-4-31b-it`: `timeout` until epoch `1797398078`
- Health block `gemini-premium:gemma-4-26b-a4b-it`: `provider_service_cooldown` until epoch `1797398182`
- Quota cooldown `gemini-3.6-flash`: `provider_reported_free_tier_daily_limit` (limit 20), not before `2026-12-11T08:00:03.608840+00:00`
- Quota cooldown `gemini-premium:gemini-3.6-flash`: `provider_quota_response_not_a_paid_upgrade` (limit 20), not before `2026-12-16T08:00:02.894731+00:00`
- Quota cooldown `gemini-premium:gemini-3.8-flash`: `provider_quota_response_not_a_paid_upgrade` (limit 20), not before `2026-12-16T08:00:02.307317+00:00`
- Quota cooldown `gemini-3.5-flash`: `provider_quota_response_not_a_paid_upgrade` (limit 20), not before `2026-12-16T08:00:03.849961+00:00`

## Separate Investigation (Excluded from Generative Routing)

- `gemini-decision-1`: method `createDecision`, output_token_limit `1`, enabled `False` — Different API, no task quality tests or supplied quota; excluded from generative routing
- `gemini-embedding-001`: methods `embedContent, countTextTokens, countTokens, asyncBatchEmbedContent`, in `2048`, RPM/TPM/RPD `100/30000/1000`, generative `False`
- `gemini-embedding-2`: methods `embedContent, countTextTokens, countTokens, asyncBatchEmbedContent`, in `8192`, RPM/TPM/RPD `100/30000/1000`, generative `False`

## Caveats

- Smoke checks are coding-agent-defined deterministic checks on two public-source excerpts, not independent expert validation or market-reaction forecasts.
- Local request/token counts track this client ledger only and do not reflect remaining shared project quota.
- This report command starts no service and sends no alerts. Runtime operating controls and the latest user instruction determine live operation; predictive alerts and trading remain disabled.
