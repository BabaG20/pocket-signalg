import unittest
from platform_core import indicators, strategy_votes, analyse

def test_candles(up=True):
    rows=[]
    for i in range(60):
        close=1.2+(i*0.0001 if up else -i*0.0001)
        rows.append({"open":close-0.00002,"high":close+0.00004,"low":close-0.00004,
                     "close":close,"close_time":1_800_000_000-(59-i)*60,"complete":True})
    return rows

class PlatformCoreTests(unittest.TestCase):
    def test_indicator_bundle_has_full_required_set(self):
        result=indicators(test_candles())
        for key in ("ema9","ema21","ema50","rsi14","macd","macd_signal","stochastic_k","roc","atr14","bollinger_upper","bollinger_lower","support20","resistance20"):
            self.assertIn(key,result)

    def test_multi_strategy_engine_runs_six_strategy_votes(self):
        rows=test_candles()
        result=analyse(rows)
        self.assertEqual(len(result["votes"]),6)
        self.assertEqual(result["data_status"],"VALIDATED")
        self.assertIn(result["signal"],("CALL","PUT","WAIT"))

    def test_insufficient_history_never_emits_trade_signal(self):
        result=analyse(test_candles()[:30])
        self.assertEqual(result["signal"],"WAIT")
        self.assertEqual(result["data_status"],"UNAVAILABLE")

if __name__=="__main__":
    unittest.main()
