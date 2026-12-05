# PocketSignalG

G One Global's local Pocket Option chart-intelligence platform. It reads the visible broker session on the user's PC through Playwright. Scope: REAL + OTC, 1-minute timeframe, 60-second expiry reference, signal-only. It never places orders.

## Current architecture

1. **Pocket Option browser** — Playwright opens Microsoft Edge with a persistent local browser profile. The user logs in manually and chooses the market and 1M chart.
2. **Read-only market bridge** — WebSocket frames and same-origin JSON responses are inspected in memory. Credentials, cookies, authorization headers, SSIDs, session tokens and raw frames are never written to logs.
3. **Strict market adapter** — only explicitly named OHLC objects containing a broker symbol, explicit 1-minute timeframe, complete-candle flag and close timestamp can be normalized. Unknown or binary broker schemas are rejected rather than guessed.
4. **Local authenticated ingestion** — the bridge sends normalized candles to the loopback API using a random key stored in ignored local file `.bridge-key`. WebSocket listeners are attached only to Pocket Option first-party hosts by default; additional broker-owned hosts must be explicitly allowlisted locally.
5. **Signal engine** — EMA 9/21/50, RSI 14, MACD, breakout/retest, price action and ATR volatility consensus. Signals require a validated, fresh, sequential candle history.
6. **Dashboard** — live candle chart, pair selector, REAL/OTC scanner, CALL/PUT/WAIT, indicator panel, strategy votes, history, walk-forward backtest and performance statistics.

## Run on Windows

Install dependencies:

```powershell
python -m pip install -r requirements.txt
```

Start the dashboard/API in one PowerShell window:

```powershell
cd C:\Users\DELL\Documents\PocketSignalG
python server.py
```

Start the Playwright browser bridge in another PowerShell window:

```powershell
cd C:\Users\DELL\Documents\PocketSignalG
python pocketoption_browser.py
```

Open http://127.0.0.1:8765. In the Playwright Edge window, log in to Pocket Option yourself. Choose the same pair in the dashboard and in Pocket Option, and set the broker chart to 1M.

## Important data-verification boundary

Pocket Option's live WebSocket/JSON payload schema must be confirmed against the current logged-in chart. The adapter intentionally accepts only explicit, self-describing candle data. It does not guess array column order, infer close timestamps, fabricate candles, scrape credentials, or bypass broker controls. If the broker uses a binary/undocumented schema or does not expose complete OHLC candles, the bridge will show diagnostics and the signal stays WAIT until the schema is verified.

### WebSocket host allowlist

The bridge logs hostnames only for discovery; it does not inspect frames from unknown hosts. If diagnostics show that the logged-in chart uses an additional verified Pocket Option-owned market-data hostname, add only that bare hostname locally before restarting the bridge:

```powershell
$env:POCKETSIGNALG_TRUSTED_MARKET_HOSTS = "market-host.example;api.pocketoption.com"
python pocketoption_browser.py
```

Do not add a hostname unless you have verified that it belongs to Pocket Option. The setting is local and must not be committed with credentials or session data.

REAL and OTC are both supported by the local data pipeline; actual availability depends on what Pocket Option exposes for the selected instrument and session. The dashboard's candidate pair list is not proof that every pair is available at every time.

## APIs

- `GET /api/health`
- `GET /api/bridge/status`
- `POST /api/bridge/select`
- `POST /api/bridge/ingest` (loopback only, requires local bridge key)
- `GET /api/scanner`
- `GET /api/candles?symbol=EURUSD`
- `GET /api/signal?symbol=EURUSD`
- `GET /api/history`
- `GET /api/performance`
- `POST /api/backtest`

## Safety and limitations

- Signal-only. No order placement, account control, martingale or automated trading.
- No OTCharts or external market-data API dependency.
- No fake/demo prices, synthetic candles or guaranteed-return claims.
- News/fundamental calendar and external AI providers are not connected.
- Cloud hosting is not enabled; this build is local to the PC.
- Binary options are high risk. A signal is not a guarantee of outcome.

## Tests

```powershell
python -m py_compile local_config.py market_adapter.py platform_core.py server.py candle_feed.py signal_engine.py pocketoption_browser.py
python -m unittest discover -s tests -v
node --check app.js
```
