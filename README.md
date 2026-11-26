# PocketSignalG

Signal-only market analysis project for 1-minute candles and 60-second expiry.

## Confirmed signal rule
- CALL when EMA 9 > EMA 21 and RSI 14 > 50.
- PUT when EMA 9 < EMA 21 and RSI 14 < 50.
- WAIT when the two indicators disagree.
- Only completed 1-minute candles are accepted.
- At least 30 candles are required for the initial indicator history.
- Feed timestamps must be fresh and sequential.
- No signal when data is stale, missing, incomplete, irregular, or invalid.

## Safety and data integrity
- No order execution or account login.
- No generated/random market prices or simulated signal output.
- Live provider is NOT CONNECTED by default.
- The ingestion endpoint is disabled unless a trusted server-side adapter is configured.
- OTC price parity with Pocket Option must be tested before enabling any provider.

## Run local API
```powershell
python server.py
```
Then open http://127.0.0.1:8765/api/health. This starter API intentionally reports LIVE DATA UNAVAILABLE until a verified provider is integrated.

## Run tests
```powershell
python -m unittest -v
```

## Current scope
The dashboard is a first local UI shell. The Python signal engine and API boundary are the next foundation. Provider-specific WebSocket/API integration, authentication, persistent history, chart rendering, and deployment remain pending.
