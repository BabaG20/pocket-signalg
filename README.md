# PocketSignalG

Signal-only market analysis for Pocket Option OTC: 1-minute candles, 60-second expiry.

## Signal rule
- CALL: EMA 9 > EMA 21 and RSI 14 > 50.
- PUT: EMA 9 < EMA 21 and RSI 14 < 50.
- WAIT: indicators disagree or market data is unavailable/invalid.
- Requires at least 30 completed, sequential 1-minute candles.
- Rejects stale, incomplete, irregular, or gapped data.

## Market data provider
The read-only adapter uses OTCharts' documented Pocket Option OTC candle endpoint. Pocket Option does not publish a public developer API. OTCharts is independent, not affiliated with Pocket Option. It requires an OTCharts-issued key and does not use a Pocket Option SSID or login.

OTCharts documents a UTC+2 clock for Pocket Option candles and provides gap metadata. The adapter adjusts timestamps and blocks data when gaps are reported. Actual chart parity must still be checked against the Pocket Option chart before relying on signals.

## Configure the key locally
1. Create an OTCharts account and API key at https://otcharts.com.
2. Copy .env.example to .env.
3. Put your key in .env as OTCHARTS_API_KEY=YOUR_KEY.
4. Restart python server.py.
5. Test http://127.0.0.1:8765/api/signal?symbol=EURUSD_otc.

The free tier is limited: the provider documents 200 initial-month requests and no live stream. Never put the key in frontend JavaScript, GitHub, or chat. .env is ignored by Git.

## Run
    python server.py
    python -m unittest -v

Read-only data and signals only. No Pocket Option login, SSID, trade execution, martingale, fake prices, or fabricated outcomes.
