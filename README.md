# PocketSignalG

Signal-only Pocket Option market-analysis project.

## Fixed configuration
- Timeframe: 1 minute
- Signal expiry reference: 60 seconds
- CALL: EMA 9 > EMA 21 and RSI 14 > 50
- PUT: EMA 9 < EMA 21 and RSI 14 < 50
- WAIT: indicators disagree or market data is unavailable/invalid
- At least 30 completed sequential 1-minute candles are required.
- Stale, incomplete, irregular, future-dated, or gapped data must be rejected.

## Browser data bridge
The project uses a local Playwright Edge profile for manual Pocket Option login and read-only diagnostics. The browser profile is local and ignored by Git. No password, OTP, cookie, authorization header, SSID, or raw frame is copied to the project or transmitted.

Current implementation status: the browser bridge diagnoses WebSocket and JSON response shapes only. It does not yet normalize candles into the signal engine. The dashboard therefore deliberately reports LIVE DATA UNAVAILABLE and WAIT until the actual feed format is identified and validated. Do not bypass this safety gate or invent candle data.

Only real (non-OTC) market instruments are in scope. OTC instruments are excluded. The data feed must be compared with the visible Pocket Option chart before signals can be trusted.

## Run locally
```powershell
python -m pip install -r requirements.txt
python pocketoption_browser.py
```
Log in manually in the opened Edge window and open a real (non-OTC) market chart at 1M. Keep the bridge running.

In a second terminal:
```powershell
python server.py
```
Open http://127.0.0.1:8765.

## Tests
```powershell
python -m unittest -v
```

Read-only signals only. No order execution, martingale, guaranteed returns, fake prices, or fabricated results.