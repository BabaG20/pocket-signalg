# PocketSignalG

Signal-only market analysis dashboard.

## Fixed rules
- Chart timeframe: 1 minute
- Expiry reference: 60 seconds
- Signal outputs: CALL / PUT / WAIT
- Minimum confirmation: EMA 9/21 trend + RSI 14 direction must agree
- No trade execution, no martingale, no fabricated prices or performance statistics
- No signal if feed is missing, stale, invalid, or unverified

## Current build status
This is the first local UI and deterministic signal-engine foundation. It is deliberately marked LIVE DATA UNAVAILABLE. It does not contain a connected Pocket Option feed or OTC feed. Provider connection must be implemented and verified server-side before real signals can be enabled.

## Run
Open index.html in a browser. No dependencies are required for this initial shell.

## Next engineering steps
1. Select and verify a legitimate market-data provider for the exact instrument and OTC/regular market.
2. Implement a server-side WebSocket/REST adapter with secret storage, timestamp validation, candle completeness checks and stale-feed cutoff.
3. Compare provider candles against the Pocket Option chart before enabling signal generation.
4. Add signal persistence and result tracking only from verified expiry prices.

Do not enter provider API secrets into the browser UI.
