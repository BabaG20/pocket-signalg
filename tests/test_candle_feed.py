import unittest
from candle_feed import validate_normalized_feed

NOW = 1_800_000_000.0

def sample():
    rows = []
    for i in range(30):
        close = 100.0 + i * 0.1
        rows.append({
            "open": close - 0.05, "high": close + 0.05,
            "low": close - 0.10, "close": close,
            "close_time": NOW - (29 - i) * 60, "complete": True,
        })
    return {"symbol": "EUR/USD", "timeframe": "1m", "candles": rows}

class CandleFeedTests(unittest.TestCase):
    def test_accepts_well_formed_recent_feed(self):
        result = validate_normalized_feed(sample(), NOW)
        self.assertTrue(result.ok)
        self.assertEqual(result.symbol, "EUR/USD")
        self.assertEqual(len(result.candles), 30)

    def test_accepts_otc_symbol_with_valid_candles(self):
        data = sample(); data["symbol"] = "EURUSD_otc"
        result = validate_normalized_feed(data, NOW)
        self.assertTrue(result.ok)
        self.assertEqual(result.symbol, "EURUSD_otc")

    def test_rejects_wrong_timeframe(self):
        data = sample(); data["timeframe"] = "5m"
        self.assertFalse(validate_normalized_feed(data, NOW).ok)

    def test_rejects_incomplete_candle(self):
        data = sample(); data["candles"][-1]["complete"] = False
        self.assertFalse(validate_normalized_feed(data, NOW).ok)

    def test_rejects_bad_ohlc(self):
        data = sample(); data["candles"][-1]["high"] = 1
        self.assertFalse(validate_normalized_feed(data, NOW).ok)

    def test_rejects_gap(self):
        data = sample(); data["candles"][-1]["close_time"] += 20
        self.assertFalse(validate_normalized_feed(data, NOW).ok)

    def test_rejects_stale_feed(self):
        data = sample(); data["candles"][-1]["close_time"] = NOW - 200
        self.assertFalse(validate_normalized_feed(data, NOW).ok)

    def test_rejects_duplicate_timestamp(self):
        data = sample(); data["candles"][-1]["close_time"] = data["candles"][-2]["close_time"]
        self.assertFalse(validate_normalized_feed(data, NOW).ok)

if __name__ == "__main__":
    unittest.main()
