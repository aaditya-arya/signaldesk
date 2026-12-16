# Data access verification — 8 December 2026, IST

**Follow-up:** the current [continuous engine](ENGINE.md) now reads the official NSE RSS subscription, downloads linked official PDFs, collects actual SmartAPI data using this workspace's `.env`, and has passed read-only Telegram bot/chat checks. The initial RSS requests timed out; the explicit SignalDesk feed-reader client subsequently succeeded. No undocumented website ingestion API is used. Financial verification, action-adjusted outcomes and forecasting validation are still separate gates. The rest of this report preserves the earlier first-path verification record.

The original eight-event demo was built and started successfully. Its simulator returned 50% materiality, 70.284629% Wilson lower bound, and a suppressed alert for the handoff scenario.

## Observed account access

An existing integration was found at `C:\Users\AADITYA\Documents\python-ml\2.0\driftwatch\market.py`. Its private `.env` supplies Angel credentials and Telegram configuration. SignalDesk reads the four Angel variables only when an explicit `--env-file` is provided. No credentials were copied into this repository. No Telegram calls, trading calls, or streams were started.

Actual authenticated checks succeeded for these exact current instrument-master mappings:

| Instrument | NSE token | 7 Dec 2026 five-minute rows | 8 Dec 2025 five-minute rows |
| --- | --- | --- | --- |
| RVNL-EQ | 9552 | 75 | 75 |
| Nifty 50 | 99926000 | 75 | 75 |
| Nifty Infra | 99926019 | 75 | 75 |

All sampled OHLCV passed finite-price, positive-price, OHLC-bound and nonnegative-volume validation. Each five-minute sample starts at 09:15 IST and ends at 15:25 IST. Both date windows also returned daily candles for all three instruments when requested from midnight to the following midnight. That endpoint included the following day's candle: two rows per request. An initial request starting at 09:15 produced empty daily responses for two instruments; use day boundaries and filter daily results explicitly. The measurement pipeline uses five-minute bars only.

The successful samples establish availability on those dates for those instruments, **not continuous history, full exchange coverage, adjustment correctness, or an earliest archive date**. BSE candles and the other six documented intervals were not tested. Nifty Infrastructure is the selected broad sector proxy for this first infrastructure path; it is not a bespoke railway peer benchmark. Benchmark selection remains a reviewed input.

Sanitized observations are retained in [the recent-date report](verification/smartapi-2026-12-07.json) and [the older-date report](verification/smartapi-2025-12-08.json). These contain instrument identifiers, never account/session identifiers.

## Documented capabilities versus tested capabilities

The [official SmartAPI historical documentation](https://smartapi.angelone.in/docs/ResponseStructure) describes stocks and indices on NSE/BSE and these per-request windows:

| Interval | Maximum calendar days per request |
| --- | --- |
| ONE_MINUTE | 30 |
| THREE_MINUTE | 60 |
| FIVE_MINUTE | 100 |
| TEN_MINUTE | 100 |
| FIFTEEN_MINUTE | 200 |
| THIRTY_MINUTE | 200 |
| ONE_HOUR | 400 |
| ONE_DAY | 2000 |

These are request limits, not retention guarantees. The [official indexed rate table](https://smartapi.angelone.in/docs/MarketData) lists historical limits of 2 requests/second, 40/minute and 2000/hour, shared by client code. Direct documentation-page loads returned an authorization notice during research; the official search-indexed content supplied these tables. SignalDesk spaces calls by at least two seconds and caps its process at 1800/hour, without load-testing the account limits. Other programs using this account share the upstream budget. The older local integration's comments use a larger hourly budget; SignalDesk does not change that separate project.

**Corporate-action handling is not verified.** The candle response has no adjustment attestation. SignalDesk must receive a reviewed action source covering each measurement window, declaring either split/bonus-adjusted prices or no relevant actions. Unknown or incomplete adjustment coverage leaves the horizon pending. Dividend total returns are not implemented.

## Official filing routes and missing permissions

- [NSE website terms, clause 9](https://www.nseindia.in/static/nse-terms-of-use) prohibit systematic/automated collection from the website. Public document visibility is not treated as an automated-ingestion entitlement.
- [NSE corporate-data products](https://www.nseindia.com/static/market-data/corporate-data-subscription) describe a dedicated-line corporate feed and an EOD corporate-announcement product through SFTP, available after 20:00 IST. An EOD feed's availability time must be retained separately from the exchange publication time.
- [BSE's official data service](https://marketdata.bseindia.com/) lists corporate-data APIs covering disclosures, financials, announcements and actions. Its access process includes registration/KYC, selecting plans, agreements and payment. [BSE's information-product sheet](https://www.bseindia.com/downloads1/Information_Products_Pricing_Sheet.pdf) also lists corporate and historical data products.

No NSE/BSE subscription credentials, executed data agreement, or written automated-source permission were established in this workspace. No exchange announcement crawler was enabled. The first adapter accepts **locally saved, permitted official filing text plus human-reviewed evidence** through the API. Its URL allowlist is an origin check; it does not authenticate a document by fetching it or prove a licence.

Exchange-feed archive depth, actual account entitlement, publication/submission/dissemination timestamp semantics, correction/version records, and complete holiday/special-session calendars remain unverified. Do not infer exchange publication time from a PDF filename, signature time, media timestamp, or local file modification time.

## What is ready and what blocks the real demonstration

The same authenticated paper API now retains raw saved text and SHA-256 fingerprints; validates order and annual-revenue amounts against exact excerpts; stores provenance and availability times; persists seven horizon jobs; and calculates benchmark-adjusted outcomes from three aligned price series. A SmartAPI collector resolves exact instrument mappings, downloads actual bars, and submits them to this API. It never promotes an unknown adjustment status to verified.

The visible completed path uses a **fully fictional fixture in its own database**, because an entitled official filing plus its exchange publication record, point-in-time annual revenue, reviewed trading calendar, and action/adjustment evidence were not available together. SmartAPI price access itself is working. To run a real event, supply that evidence bundle from a permitted source, review it, import it into the real paper workspace, and run the collector as described in [PAPER_PIPELINE.md](PAPER_PIPELINE.md). Telegram stays disconnected.
