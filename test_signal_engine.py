import unittest
from signal_engine import evaluate_candles

NOW = 1_800_000_000.0

def candles_from(closes, complete=True, age=10):
    start = NOW - age - (len(closes) - 1) * 60
    return [{"close": value, "close_time": (start + i * 60) * 1000, "complete": complete}
            for i, value in enumerate(closes)]

class SignalEngineTests(unittest.TestCase):
    def test_missing_data_waits(self):
        self.assertEqual(evaluate_candles([], now=NOW).signal, "WAIT")

    def test_stale_data_is_blocked(self):
        rows = candles_from([1 + i * 0.001 for i in range(30)], age=180)
        result = evaluate_candles(rows, now=NOW)
        self.assertEqual(result.data_status, "UNAVAILABLE")
        self.assertEqual(result.signal, "WAIT")

    def test_incomplete_candle_is_blocked(self):
        rows = candles_from([1 + i * 0.001 for i in range(30)])
        rows[-1]["complete"] = False
        self.assertEqual(evaluate_candles(rows, now=NOW).data_status, "UNAVAILABLE")

    def test_two_confirmations_can_return_call(self):
        rows = candles_from([1 + i * 0.001 for i in range(30)])
        result = evaluate_candles(rows, now=NOW)
        self.assertEqual(result.signal, "CALL")
        self.assertEqual(result.data_status, "VALIDATED")

    def test_two_confirmations_can_return_put(self):
        rows = candles_from([1.03 - i * 0.001 for i in range(30)])
        result = evaluate_candles(rows, now=NOW)
        self.assertEqual(result.signal, "PUT")
        self.assertEqual(result.data_status, "VALIDATED")

if __name__ == "__main__":
    unittest.main()
