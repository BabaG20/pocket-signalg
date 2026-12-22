# PocketSignalG v2.0 — Test & Trading Validation Report

> [!IMPORTANT]
> **Honesty & Data Provenance Notice:** No live authenticated Pocket Option broker session was attached inside this sandbox. Every trade execution and walk-forward metric below comes strictly from **isolated deterministic test-fixture OHLC data** (`TEST_FIXTURE_ONLY`) to verify engineering correctness, risk limits, reconciliation, and execution latency. **These figures are NOT claims of live broker profitability.**

## 1. Automated Unit & Integration Test Results

Command:
```bash
python3 -m py_compile *.py tests/*.py
node --check app.js
python3 -m unittest discover -s tests -v
python3 -m unittest test_signal_engine.py -v
```

- **Result:** `36 / 36 PASS` (`31` tests in `tests/`, `5` tests in `test_signal_engine.py`).
- **Syntax checks:** All Python modules and `app.js` passed cleanly.
- **Coverage highlights:**
  - `candle_feed.py` (8 tests): valid REAL/OTC acceptance, bad OHLC, duplicate timestamp, gap, stale feed, incomplete candle, wrong timeframe rejection.
  - `market_adapter.py` (6 tests): complete 1m extraction, missing symbol/timeframe/incomplete rejection, Socket.IO prefix decode, sensitive key masking.
  - `platform_core.py` (3 tests): indicator bundle, multi-strategy voting, insufficient history block.
  - `signal_engine.py` (5 tests): missing, stale, incomplete blocks, CALL/PUT deterministic checks.
  - `test_trading_platform.py` (14 tests):
    - Cross-platform `credential_store.py` import on Linux.
    - Fernet `credential_vault.py` encryption, raw-ciphertext non-leakage, masking, delete.
    - `instruments.py` REAL/OTC currency parsing (`EURUSD`, `EUR/USD`, `GBPJPY_otc`).
    - `timeframe_resampler.py` strict aligned M1 → M5/M15 OHLC aggregation.
    - All **11 modular strategies** + indicator series (`ema_series`, Wilder `rsi_series`, O(N) `macd_series`, `bollinger_last`, Bill Williams `find_fractals`).
    - Per-strategy disable/override configuration.
    - AI engine: unavailable rejection, stale feed block, regime classifier, advisory recommendations.
    - **All 9 risk safeguards:** `EMERGENCY_STOP`, `STALE_DATA`, `MAX_RISK_PCT`, `MIN_PAYOUT`, `MAX_DAILY_LOSS`, `MAX_CONSECUTIVE_LOSSES`, `MAX_TRADES_PER_DAY`, `MAX_DRAWDOWN`, `LOSS_COOLDOWN`.
    - Execution lifecycle: `LIVE_DISABLED` lock, no-feed `STALE_DATA` block, idempotency duplicate guard, expiry reconciliation (`WIN` balance update), Emergency Stop & Reset.
    - Walk-forward backtest engine with in-sample / out-of-sample split.

## 2. Live API Smoke Test Results

Verified against running `python3 server.py` on `http://127.0.0.1:8765`:

| Endpoint | Result | Notes |
|----------|--------|-------|
| `GET /api/health` | `200 OK` | `11_STRATEGIES_ACTIVE`, `DEMO_ONLY_LIVE_LOCKED`, `client_login: REMOVED_DIRECT_DASHBOARD` |
| `GET /api/instruments` | `200 OK` | Canonical REAL + OTC registry + M1/M5/M15/M30/H1 |
| `GET /api/strategies` | `200 OK` | 11 configurable strategies |
| `GET /api/risk` | `200 OK` | 9 active risk limits |
| `GET /api/scanner` | `200 OK` | All 35 instruments honestly showing `WAITING_FOR_BROKER_DATA` |
| `GET /api/dashboard` | `200 OK` | Unified dashboard state, chart, AI analysis, worker status |
| `POST /api/controls {"mode":"LIVE","live_confirm":true}` | `403 LIVE_DISABLED` | LIVE mode remains locked by default |
| `POST /api/trade {"symbol":"EURUSD","direction":"CALL"}` | `503 STALE_DATA` | Blocks execution when no verified live feed is present |
| `POST /api/emergency-stop` | `200 STOPPED` | Kill-switch activates immediately |
| `POST /api/emergency-stop/reset` | `200 RESET` | Resets stop; auto-trading stays OFF |

## 3. Isolated 200-Trade DEMO Stress Validation (`validate_demo_200.py`)

**Data Source:** `TEST_FIXTURE_ONLY (NOT LIVE BROKER DATA)`

| Metric | Measured Value |
|--------|----------------|
| Executed DEMO trades | `200` |
| Reconciled DEMO trades | `200` |
| Starting balance | `$10,000.00` |
| Ending balance | `$9,947.40` |
| Wins / Losses / Draws | `107 / 93 / 0` |
| Win rate (low 52% threshold stress run) | `53.5%` |
| Expectancy per trade | `-$0.263` |
| Gross profit / loss | `$877.40` / `$930.00` |
| Net result | `-$52.60` |
| Max drawdown | `0.53%` |
| Execution latency (avg / p50 / p95) | `7.203 ms` / `5.786 ms` / `15.152 ms` |

**Walk-Forward Validation (`min_confidence=60%`, `min_confirmations=2`, `82%` payout, `TEST_FIXTURE_ONLY`):**
- Total trades: `192`
- Overall win rate: `55.73%` (In-sample: `54.37%`, Out-of-sample: `57.30%`)
- Expectancy: `+0.0143` units/trade
- Profit factor: `1.032`
- Max drawdown: `14.5` units

## 4. Native Android APK Build

- **Command:** `gradle assembleDebug --no-daemon --stacktrace` (Gradle 8.8, AGP 8.5.2, Kotlin 1.9.24, compileSdk 34, minSdk 26, targetSdk 34)
- **Result:** `BUILD SUCCESSFUL in 2m 58s` (`35 actionable tasks: 35 executed`)
- **Output:** `android/app/build/outputs/apk/debug/app-debug.apk`
- **Security:** Direct launch to `MainActivity` Dashboard (no login screen). Zero broker credentials, passwords, or SSIDs embedded in the APK.

## 5. Required Steps Before Enabling LIVE Trading

1. Attach a live authenticated desktop Pocket Option Playwright bridge (`python3 pocketoption_browser.py`) and confirm live WebSocket candle schema compatibility.
2. Execute **at least 200 live-feed DEMO trades** on real observed Pocket Option market data.
3. Verify observed live out-of-sample expectancy > `0` after actual broker payouts (note: at `80%` payout, mathematical breakeven win rate is `55.56%`; at `82%`, `54.95%`).
4. Connect a broker-authorized LIVE execution endpoint via `POCKETSIGNALG_AUTHORIZED_BROKER_ENDPOINT` and only then explicitly enable `POCKETSIGNALG_ENABLE_LIVE=true`.
