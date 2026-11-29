import unittest
from market_adapter import decode_frame, extract_verified_candles, shape_summary

def payload():
    candles=[]
    base=1_800_000_000
    for i in range(55):
        close=1.1+i*0.0001
        candles.append({"open":close-0.00002,"high":close+0.00004,"low":close-0.00004,
                        "close":close,"close_time":base-(54-i)*60,"complete":True})
    return {"event":"candles","symbol":"EURUSD_otc","timeframe":"1m","candles":candles}

class MarketAdapterTests(unittest.TestCase):
    def test_extracts_only_explicit_complete_one_minute_candles(self):
        result=extract_verified_candles(payload())
        self.assertIsNotNone(result)
        self.assertEqual(result["symbol"],"EURUSD_otc")
        self.assertEqual(result["timeframe"],"1m")
        self.assertEqual(len(result["candles"]),55)

    def test_rejects_missing_timeframe(self):
        data=payload()
        del data["timeframe"]
        self.assertIsNone(extract_verified_candles(data))

    def test_rejects_missing_symbol(self):
        data=payload()
        del data["symbol"]
        self.assertIsNone(extract_verified_candles(data))

    def test_rejects_incomplete_candle(self):
        data=payload()
        data["candles"][-1]["complete"]=False
        self.assertIsNone(extract_verified_candles(data))

    def test_decodes_socket_io_prefixed_json(self):
        decoded=decode_frame('42["candles",{"symbol":"EURUSD"}]')
        self.assertIsInstance(decoded,list)
        self.assertEqual(decoded[0],"candles")

    def test_shape_summary_does_not_expose_sensitive_fields(self):
        summary=shape_summary({"symbol":"EURUSD","token":"do-not-show","candles":[{"close":1.1}]})
        self.assertNotIn("token",summary["keys"])

if __name__=="__main__":
    unittest.main()
