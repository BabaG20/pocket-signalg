# PocketSignalG

G One Global signal-intelligence platform for Pocket Option. REAL and OTC markets, 1-minute timeframe, 60-second expiry reference, read-only signal generation. Automated order execution is excluded.

## Implemented in this build
- SQLite persistence for accounts, user settings, REAL and OTC symbols, validated candles, signals, events, notification queue, strategy configs, backtests and audit records.
- Multi-strategy consensus engine: EMA 9/21/50 trend, RSI 14 momentum, MACD, breakout/retest levels, price action and ATR volatility impulse.
- Technical calculations: EMA, SMA, RSI, MACD, stochastic, ROC, ATR, Bollinger bands, rolling support/resistance.
- Signal API with WAIT/no-trade gates, confidence threshold, high-impact news blackout hook, 1m/60s metadata.
- Candle storage and strict validation for REAL and OTC symbols.
- Signal history, expiry outcome reconciliation when a real expiry candle is available, aggregate analytics.
- Walk-forward backtesting against stored historical candles; no look-ahead.
- Dashboard notification queue; delivery adapters require provider configuration.
- Basic account registration/login primitives; authentication stays disabled until a strong token secret is configured.
- Responsive dashboard sections for overview, scanner, signal, analysis, strategies, history, analytics, notifications and health.

## Important integrations not yet verified/configured
1. Pocket Option live feed: pocketoption_browser.py is diagnostic-only. It does not yet decode the broker's observed WebSocket messages into normalized OHLC candles. Do not infer a feed schema or enable live signals until it is verified against the visible broker chart.
2. Fundamental data: economic calendar/news provider is not connected. High-impact event filtering reads verified events from the database once an authorized provider ingestion is implemented.
3. AI service: no model/provider credentials are configured. AI status remains disabled; no invented AI analysis.
4. Notifications: queue is implemented, but Telegram/browser/mobile delivery needs channel credentials and delivery workers.
5. Cloud deployment: this local app is not cloud deployed. A secure hosted database, HTTPS, secrets, authentication enforcement, worker process, backups and verified broker feed access are prerequisites.
6. Scanner discovery: symbols are listed only after provider-verified real instruments are ingested; dropdown entries are user-selectable symbol names, not proof of broker availability.

## Run on Windows
Install dependencies with: python -m pip install -r requirements.txt
Start the local browser bridge with: python pocketoption_browser.py
Log in yourself and select a REAL or OTC instrument at 1M. Never share credentials, OTP, cookies, authorization headers, SSID or browser profile data.
Start the API/dashboard in a second terminal with: python server.py
Open http://127.0.0.1:8765.

## Optional secure configuration
Generate long random values locally and set them as environment variables; never commit them:
- POCKETSIGNALG_TOKEN_SECRET enables signed login tokens.
- POCKETSIGNALG_INGEST_KEY is required for normalized candle ingestion.
- POCKETSIGNALG_DB sets an optional database file path.
- POCKETSIGNALG_PORT sets an optional server port.

POST /api/market/ingest requires the ingest key and a normalized payload containing symbol, timeframe 1m and at least 30 completed sequential OHLC candles with close timestamps. The adapter must supply real verified data; the endpoint does not manufacture or repair candles.

## API
GET /api/health, /api/summary, /api/scanner, /api/candles?symbol=EURUSD, /api/signal?symbol=EURUSD, /api/history, /api/performance, /api/strategies, /api/backtests and /api/notifications.
POST /api/auth/register, /api/auth/login, /api/backtest, /api/notifications/test, /api/otc/sync and /api/market/ingest (requires configured ingest key).

## Tests
Run: python -m py_compile platform_core.py server.py signal_engine.py candle_feed.py
Run: python -m unittest discover -s tests -v
Run: python -m unittest -v test_signal_engine

No fake prices, no demo market feed, no order execution, no martingale, and no guaranteed-return claims. Binary options are high risk; test signals in a non-funded environment before considering any use.

## OTC provider setup
Set OTCHARTS_API_KEY locally as an environment variable, restart the server, choose an OTC pair in the dashboard and press Sync selected OTC pair. OTCharts must return at least 50 complete 1-minute OHLC candles with timestamps and no gaps. If its timestamp clock is offset, set OTCHARTS_TIME_OFFSET_SECONDS after confirming the provider's documented timestamp basis. Do not put API keys in GitHub.
