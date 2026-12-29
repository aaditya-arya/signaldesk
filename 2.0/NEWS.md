# Filtered news alerts

The source repository was cloned separately into `../research-source` at commit `18c3960`. Its `src/angelbot/context.py` supplies useful ideas: bounded Google News RSS parsing, explicit observation times and prospective archives. It is a keyword veto for entries, not a trained news model. This implementation adapts those ideas into an independent alert service; it does not import that package, trade entries/exits, stop handling, or its strategy. Existing drift rules and scoring are unchanged.

## Run

```powershell
# Fetch and score live feeds without Telegram
.\.venv\Scripts\python.exe tools\run_news.py
# Keep polling and send qualifying news to the existing bot
.\.venv\Scripts\python.exe tools\run_news.py --watch --send
```

The worker reads the existing local `.env` Telegram keys. It requires no Angel login or new paid API key. It polls every 10 minutes independently of the equity/commodity engines, including outside market hours. A local singleton lock prevents a second worker against the same runtime. Stop gracefully by creating `runtime/news/STOP`; an explicit next launch clears the stop request. No scheduled next-boot restart is installed.

Edit `news-config.json` to change sources, queries, aliases, usefulness threshold and delivery limits. Configuration is loaded at startup and captured in `runtime/news/latest.json`; restart after edits. Full company-name aliases are also loaded from the existing market-cap workbook for the scanner's saved NSE universe. The initial explicit aliases cover key companies, metals/energy and Indian macro policy. Short ambiguous tickers are not automatically treated as company mentions.

## What passes

A score of at least 80/100 is necessary, along with all metadata/relevance/noise checks. Components:

| Component | Points |
|---|---:|
| Watched company, commodity or Indian macro entity in headline | 25 |
| Material business, results, corporate-action, regulatory or macro/supply event | 25 |
| Publisher on explicit allowlist | 20 |
| Published within 1 / 3 / 6 hours | 20 / 15 / 10 |
| Number or concrete action word in headline | 10 |

Publication must not be after observation, observation must not be in the future or older than 15 minutes, and the story must be within six hours. Invalid links/timestamps fail. Routine stock tips, price-live blogs, predictions, rumours and analyst opinions are excluded even when their raw score is high. Macro commentary without a reported change/action is excluded. Severe negative news can be useful; positive sentiment is not required.

The score is an explainable **heuristic for attention**, not a trained probability, truth verification, expected return or directional trade recommendation. Publisher labels in RSS are not cryptographic authentication. Headlines can omit decisive context, contain negation or reference older events; lexical rules can still misclassify them. Do not describe this filter as validated news accuracy.

## Delivery and evidence

Maximum three news alerts per cycle and five per rolling hour. Exact URLs, normalized headlines and substantially similar headlines for the same entity are deduplicated. Same-event rewrites with very different wording can still evade similarity checks. Delivery reservations are committed to SQLite before sending. A timeout has unknown delivery outcome and stays reserved instead of automatically resending. This favours avoiding spam over guaranteed delivery; reconciliation of `unknown`/`pending` rows is manual. Deduplication is local to this runtime, not across machines or independent bots.

Every scored input, including rejected ones, is archived with reasons, component scores, publication/observation time and rules version in `runtime/news/news.sqlite3`. Delivery records contain Telegram acknowledgements. `runtime/news/latest.json` records per-cycle counts, heartbeat, effective settings and feed errors. Do not publish the runtime or `.env`.

Google News's three broad searches return at most 50 items each. Matching against the saved universe does **not** mean every company has been searched or covered. Empty feeds and provider failures are recorded; they do not mean there is no important news. Missing feeds send no invented news. A host/process failure cannot report itself; an independent watchdog is still missing.

Use `--input articles.json` for offline triage of an array with `title`, `source`, `url`, `published_at` and `observed_at` fields; timestamps require timezones. It does not backdate a decision or fetch history. Current RSS headlines must never be injected into past candle backtests. Collect this prospective archive before measuring news usefulness against human labels or subsequent market outcomes.

See `RESEARCH_IMPORT_AUDIT.md` for source backtest findings and the failure audit against our notification bot.
