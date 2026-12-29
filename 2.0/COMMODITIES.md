Run today's experimental commodity scanner:

```powershell
.\.venv\Scripts\python.exe tools\run_commodities.py
```

It selects the nearest unexpired MCX metal/energy future per supported product from Angel's current instrument master, excluding expiry-day contracts and options. It polls authoritative five-minute OHLCV every five minutes, saves the returned current-session candles, and applies the existing v5 scoring settings with each contract's tick size. Missing bars are never filled. Agricultural contracts and NSE equities are not included in this evening process.

The explicit session is 09:00–23:55 IST for the winter period 2 November 2026–12 March 2027. Refresh the configuration before using it outside that period. The process ends at 23:55 or a date change. Starting it on a holiday produces no usable fresh candles, not fabricated signals. This is a REST polling test, not tick collection or a validated commodity model.

Telegram receives startup, 15-minute progress, and qualifying pattern alerts. Captions show observed Drift UP/DOWN, not a prediction. TradingView photos require verified contract identity, five-minute interval and Volume; if capture fails, a text alert is sent. TradingView images can be delayed. The 120-minute per-contract/direction cooldown persists across restarts.

Status and the STOP-file path are in `runtime/commodities/latest.json`. Create that STOP file for a graceful stop. The process shares the equity scanner/history locks, so those jobs cannot run against the same account concurrently. Keep the computer awake and connected. There is no automatic next-day startup.

Instrument-master startup has a 75-second wall-clock deadline. If the public master is unavailable, the process records a waiting status and retries in five minutes until the evening close. This waiting state is not an active candle feed. Authentication failures stop rather than retrying credentials repeatedly.

`--resume PATH_TO_TODAYS_SESSION` reuses today's validated saved contract universe instead of downloading the master again; it remaps Angel names to TradingView expiry-month codes. Settings are saved in each session's `settings.json`. Health messages distinguish recently completed candles from inactive contracts with old data. Telegram text fallback works without TradingView sign-in. MCX TradingView charts require a registered signed-in account; a failed or wrong-symbol chart is never sent as a commodity photo.
