# Dashboard, personal monitoring and inference changes ? 20 December 2026

## Running product

The latest backend was deployed through controlled restart; saved settings, production databases and queues were preserved. No fictional user positions were written to production. Predictions/trading remain disabled. The current price snapshot is historical because NSE is closed.

## UI and monitoring

One Segoe UI/system font stack now covers headings, controls and body text. Light/dark palettes share the same hierarchy. The opening workspace highlights scanner counts, daily coverage, complete candle grids, source time and the distinction between replay and live. Stock rows show ticker, company, price change, volume ratio, traded/average shares, and expandable evidence.
Monitoring now opens without manually copying a control token when used from the same-origin loopback website. An HttpOnly SameSite=Strict cookie uses the existing local write token. Session creation and cookie-authenticated writes require loopback and exact Origin; nonloopback/foreign-origin requests are rejected. Bearer authentication still works for existing integrations. There is no API-key exposure.
Company-name search returns official NSE ticker choices. Entry price and date are visible; active long/short entries require those fields in the browser. Saved positions are persistent. Quantity enables marked P&L before costs; no quantity means percentage comparison only. A price observation older than the entry date produces no P&L.
Active NSE watchlist/long/short quotes refresh at most once per minute during regular market hours through the existing scanner client, in batches of 50 and rotating larger lists. Closed-market observations remain dated and stale. BSE-only or missing broker identities have unavailable prices rather than substituted values. Position quote tracking does not broaden automatic document research beyond the enabled shortlist. Source-backed thesis updates depend on separately available issuer evidence. No automatic exits or trades.

## FinBERT

Installed Xenova ONNX conversion of ProsusAI/finbert at pinned revision 8f269abebfdd9009d7d9b5e96af7e5c6bfe50b20. Model size 110,717,965 bytes. Upstream LFS SHA-256 checked; config/tokenizer and provenance saved in runtime/models/finbert-onnx. Completed model needs about 106 MiB plus tokenizer/config; duplicate partial downloads were removed after verification. Downloader can reuse a verified installation.
CPU inference succeeded. Actual configuration maps class 0 positive, 1 negative, 2 neutral; the loader reads and checks this mapping rather than assuming it. Short example warm calls were approximately 9?18 ms, initial load about 1.05 seconds. These are local measurements on short text, not full-market latency promises.
Five illustrative sentences were checked. FinBERT labels profit growth positive, debt default negative, a routine notice neutral; it labels a loss-making closure negative despite the possible cash-burn benefit. This is direct evidence that sentiment cannot substitute for company economics. Neither lexicon nor FinBERT has been shown superior for SignalDesk financial decisions.
On twelve retained real source packs, replacing the lexicon feature with actual FinBERT outputs changed zero final importance/narrative records. This is downstream sensitivity on known cases, not independent unseen-model validation. FinBERT remains supplementary, with a labelled lexicon fallback if model files are missing. Text is truncated to bounded token/context length, and English model sentiment is not a price probability.

## TF-IDF rules

The deployed local model is TF-IDF (sublinear token counts, IDF weighting, L2 normalization) plus logistic regression. Its training artifact reports 2,917 training and 730 chronological validation documents. Labels were distilled from SignalDesk model/rule outputs, not an independently reviewed financial truth set.
Runtime requires a stored class gate, at least 50 total validation examples, a class-specific probability threshold, an exact source quote and confirmed issuer identity for economic developments. Routine classification cannot shortcut protected material/earnings-call phrases or related monitoring exposure.
Found and fixed: runtime had trusted saved gates even where stored class precision was below its documented 92% floor. Debt had 90% on 10 covered validation examples; operations had 88.89% on 9. These are now rejected as local shortcuts. Order gate probability is 0.90 (8 covered examples), routine class 0.75 (71), binary routine 0.85 (77); these tiny evaluation counts remain limitations, not calibrated probabilities or evidence of trading skill.
After enforcement, the retained Arshiya creditors-meeting example no longer receives an accepted local debt shortcut. Source-date, procedural-notice and financial-critique gates remain authoritative.

## Providers

Three distinct Gemini credential slots were configured and eligible under the existing free-project setting: primary, secondary, premium. All three authenticated to model-list HTTP 200. A one-model check using unqualified gemini-2.5-flash-lite was deferred locally with zero generation requests; this was qualification, not provider quota exhaustion.
Subsequent checks used a ready qualified gemini-3.5-flash-lite route on each slot. All three made exactly one provider request and returned HTTP 200 plus the expected connected JSON word. This proves generation connectivity for that model/key at that time, not reasoning quality or remaining quota. No quota counters or model qualifications were bypassed.
Groq credentials are excluded by runtime code even if the environment key remains present. Historical Groq receipts/configuration are retained for audit. No Groq generation is needed for the new route. Billing settings were not changed.

## Verification

51 focused tests passed across personal controls, monitoring, notification quality, scanner logic, financial importance and timestamps. The entry PUT/read-back check used a temporary database. Browser checked actual localhost data: both themes, search by Reliance, visible entry field, authenticated monitoring HTTP 200, no page exceptions and no mobile document overflow. Stock summaries were checked after fixing inherited flex styling.
Evidence: provider-status.json, qualified-generation-checks.json, scheduler-state.json, finbert-check.json, real-filings-sentiment-check.json and browser-check.json in this directory. Screenshots saved for both themes and monitoring.
No real trading-day quote refresh or new independently correct financial investigation was demonstrated during this weekend check. No user position was fabricated.