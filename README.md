# PocketSignalG — AI Autonomous Trader (v2.1)

Institutional trading terminal, encrypted SSID Pocket Option WebSocket feed, modular 11-strategy engine, quantitative AI intelligence layer, risk-managed execution backend, and native Android APK built inside the existing `BabaG20/pocket-signalg` repository.

## Key Features

- **Primary SSID WebSocket Feed (`pocketoption_ws.py`):** Uses an authorized Pocket Option session (`SSID`) encrypted server-side in `credential_vault.py` (Fernet) — never exposed in the APK, frontend, logs, or GitHub. Captures REAL & OTC ticks/candles, aggregates strict completed 1m bars, auto-reconnects with exponential backoff, halts trading immediately on `AUTH_EXPIRED`, and requires explicit verification against the Pocket Option chart (`verify_against_chart`) before reporting `STREAMING_VERIFIED`.
- **Zero-Login Client:** Dashboard and Android APK open directly into the trading terminal (no login screen, registration, password fields, or auth onboarding).
- **Institutional Dark Trading Terminal (A–H):**
  - **Header:** Vector logo, live/offline connection pill, 4-bar signal strength meter, Settings modal.
  - **Account Stats:** Virtual DEMO balance, Today's profit, Win rate, Total trades.
  - **Live Chart:** Candlestick chart with EMA 9 (cyan), EMA 21 (amber), EMA 50 (purple), RSI 14 sub-chart, REAL & OTC pair selector, M1/M5/M15/M30/H1 timeframes.
  - **AI Analysis Panel:** Confidence score, CALL/PUT/WAIT badge, regime classifier, Trend, Momentum, RSI, MACD, Volatility, decision explanation.
  - **Controls & Execution:** DEMO/LIVE selector (LIVE locked by default), Auto Trading toggle, Trade Amount, Expiry Time, CALL/HIGHER, PUT/LOWER, Emergency Stop.
  - **Performance Overview:** Total profit, Total loss, Drawdown, Net result, Execution latency.
  - **Bottom Navigation (6 Tabs):** Dashboard, Signals (+ REAL/OTC Scanner), Trade History, Analytics (+ Walk-Forward Backtest & AI Recommendations), Risk Manager (9 rules), More (11-Strategy Manager, System Health, Execution Logs).
- **Modular 11-Strategy Engine (`strategies.py`):** EMA 9/21/50, RSI 14 (Wilder), MACD (O(N)), Bollinger Bands, Support & Resistance, Bill Williams Fractals, Price Action, Breakout & Retest, Trend Detection (ADX + DI + slope), Volatility (ATR), and Multi-Timeframe Confirmation.
- **Quantitative AI Engine (`ai_engine.py`):** Regime detection, strategy agreement scoring, opportunity scoring, accept/reject explanations, advisory parameter recommendations, and strict stale/incomplete data gating.
- **9-Rule Risk Manager (`risk_manager.py`):** Max risk/trade, max daily loss, max consecutive losses, max trades/day, min payout %, max drawdown %, post-loss cooldown, automatic stop on stale market data, and martingale disabled by default.
- **Safe Automated Execution (`execution_engine.py`):** Virtual DEMO ledger strictly anchored to validated candle prices (never fakes fills), duplicate-trade prevention (idempotency keys), trade expiry reconciliation, Emergency Stop kill-switch, and broker-authorized LIVE boundary (`POCKETSIGNALG_ENABLE_LIVE=false` by default).
- **Server-Side Security (`credential_vault.py`):** Fernet authenticated encryption for broker credentials on Linux/cloud hosts (with Windows Credential Manager preserved on Windows). Never exposes secrets in the APK or API responses.
- **Native Android APK (`android/`):** Kotlin + Gradle + native Canvas `CandlestickChartView` (`minSdk 26`, `targetSdk 34`).

## Project Structure

| File | Purpose |
|------|---------|
| `server.py` | HTTP REST API, SSE stream, static dashboard host, background worker startup |
| `platform_core.py` | SQLite WAL persistence, trading state, risk/strategy configs, metrics, chart series |
| `strategies.py` | O(N) indicator series + 11 modular strategies + weighted consensus engine |
| `ai_engine.py` | Regime classifier, scoring, explanations, advisory recommendations |
| `risk_manager.py` | 9 hard risk limits + auto-halt engine |
| `execution_engine.py` | DEMO execution ledger, gated LIVE boundary, reconciliation, Emergency Stop |
| `backtest_engine.py` | Chronological out-of-sample & walk-forward validation harness |
| `background_worker.py` | Auto-trading ticks, stale-feed halt, expiry reconciliation, notification dispatch |
| `instruments.py` | Canonical REAL & OTC instrument registry |
| `timeframe_resampler.py` | Strict M1 → M5/M15/M30/H1 OHLC aggregator |
| `credential_vault.py` | Fernet encrypted server-side credential vault |
| `credential_store.py` | Cross-platform credential helper (Windows Credential Manager / Linux vault) |
| `pocketoption_browser.py` | Read-only Playwright market bridge (WebSocket listener bug fixed) |
| `candle_feed.py` / `market_adapter.py` | Strict OHLC feed validator & conservative frame adapter |
| `index.html`, `styles.css`, `app.js` | Login-free institutional trading web dashboard |
| `android/` | Native Kotlin Android APK source (`app-debug.apk`) |
| `Dockerfile`, `docker-compose.yml`, `schema_postgres.sql` | Cloud deployment & PostgreSQL migration target |
| `validate_demo_200.py` | Isolated 200-trade DEMO stress validation harness (test-fixture data) |

## Quick Start

```bash
pip install -r requirements.txt
python3 server.py
```
Open `http://127.0.0.1:8765`. See [DEPLOYMENT.md](DEPLOYMENT.md) for Docker/cloud deployment and Android APK installation instructions.

## Tests

```bash
python3 -m py_compile *.py tests/*.py
node --check app.js
python3 -m unittest discover -s tests -v
python3 -m unittest test_signal_engine.py -v
python3 validate_demo_200.py
```

## Important Risk & Data Honesty Notice

- PocketSignalG never fabricates live market prices, balances, win rates, or trading signals.
- When no verified Pocket Option feed is attached, the dashboard displays `WAITING` / `—` and blocks execution.
- Binary options carry substantial risk. Do not enable LIVE trading without extensive verified live DEMO testing and a broker-authorized API integration.
