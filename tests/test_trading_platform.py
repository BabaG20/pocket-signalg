"""Comprehensive unit & integration tests for PocketSignalG v2 trading platform.

Covers:
  - All 11 modular strategies + consensus engine
  - Multi-timeframe resampling (M1 -> M5, M15, M30, H1)
  - AI regime classification, scoring, stale/incomplete guards, recommendations
  - All 9 risk management limits & auto-halt behavior
  - Execution engine (DEMO fills, duplicate guard, Emergency Stop, LIVE lock, reconciliation)
  - Encrypted credential vault (Fernet round-trip & metadata-only listing)
  - Walk-forward backtest engine (in-sample vs out-of-sample metrics)
  - Cross-platform credential_store import safety
"""
from __future__ import annotations
import math
import os
import tempfile
import time
import unittest
from pathlib import Path

import credential_store
import credential_vault
import instruments
from timeframe_resampler import resample_candles, normalize_timeframe
from strategies import (
    DEFAULT_STRATEGY_CONFIGS,
    compute_indicators,
    evaluate_all_strategies,
    consensus_decision,
    ema_series,
    rsi_series,
    macd_series,
    bollinger_last,
    find_fractals,
)
from ai_engine import evaluate_ai_analysis, classify_regime, recommend_parameter_adjustments
from risk_manager import evaluate_trade_risk
from backtest_engine import run_walk_forward_backtest
import platform_core as core
import execution_engine as exec_eng


def make_fixture_candles(count: int = 120, start_time: float = 1_800_000_000.0, drift: float = 0.00015, wave: float = 0.00012) -> list[dict]:
    """Deterministic OHLC test-fixture candles (strictly for unit tests, never live prices)."""
    rows = []
    price = 1.1000
    for i in range(count):
        close_t = start_time + i * 60.0
        delta = drift + math.sin(i * 0.45) * wave
        op = price
        cl = round(price + delta, 6)
        hi = round(max(op, cl) + 0.00008, 6)
        lo = round(min(op, cl) - 0.00007, 6)
        rows.append({
            "symbol": "EURUSD",
            "timeframe": "1m",
            "open_time": close_t - 60.0,
            "close_time": close_t,
            "open": op,
            "high": hi,
            "low": lo,
            "close": cl,
            "volume": 100.0 + (i % 15),
            "complete": True,
        })
        price = cl
    return rows


class CorePipelineTests(unittest.TestCase):
    def test_credential_store_imports_on_linux(self):
        self.assertTrue(callable(credential_store.load_credentials))

    def test_credential_vault_encrypts_and_masks(self):
        with tempfile.TemporaryDirectory() as td:
            os.environ["POCKETSIGNALG_VAULT_KEY_FILE"] = str(Path(td) / "k.key")
            os.environ["POCKETSIGNALG_VAULT_FILE"] = str(Path(td) / "v.enc")
            os.environ.pop("POCKETSIGNALG_VAULT_KEY", None)
            try:
                credential_vault.store_secret("broker_token", {"ssid": "super-secret-value"})
                raw_bytes = Path(td, "v.enc").read_bytes()
                self.assertNotIn(b"super-secret-value", raw_bytes)
                loaded = credential_vault.load_secret("broker_token")
                self.assertEqual(loaded["ssid"], "super-secret-value")
                meta = credential_vault.list_secret_names()
                self.assertEqual(meta[0]["name"], "broker_token")
                self.assertNotIn("super-secret-value", str(meta))
                self.assertTrue(credential_vault.delete_secret("broker_token"))
                self.assertIsNone(credential_vault.load_secret("broker_token"))
            finally:
                os.environ.pop("POCKETSIGNALG_VAULT_KEY_FILE", None)
                os.environ.pop("POCKETSIGNALG_VAULT_FILE", None)

    def test_instruments_currency_parsing(self):
        self.assertEqual(instruments.currencies_for("EURUSD"), ["EUR", "USD"])
        self.assertEqual(instruments.currencies_for("EUR/USD"), ["EUR", "USD"])
        self.assertEqual(instruments.currencies_for("GBPJPY_otc"), ["GBP", "JPY"])
        self.assertEqual(instruments.market_type_for("EURUSD_otc"), "OTC")
        self.assertEqual(instruments.market_type_for("EURUSD"), "REAL")

    def test_timeframe_resampler_strict_buckets(self):
        # Aligned start on 15m boundary
        start = 1_800_000_200.0 - (1_800_000_200.0 % 900.0) + 60.0
        rows = make_fixture_candles(60, start_time=start)
        m5 = resample_candles(rows, "M5")
        m15 = resample_candles(rows, "M15")
        self.assertEqual(len(m5), 12)
        self.assertEqual(len(m15), 4)
        self.assertEqual(normalize_timeframe("5m"), "M5")
        # OHLC invariants preserved
        for bar in m5:
            self.assertGreaterEqual(bar["high"], max(bar["open"], bar["close"]))
            self.assertLessEqual(bar["low"], min(bar["open"], bar["close"]))


class StrategyEngineTests(unittest.TestCase):
    def test_all_11_strategies_evaluate_cleanly(self):
        candles = make_fixture_candles(140)
        ind, votes = evaluate_all_strategies(candles, candles_1m=candles)
        self.assertEqual(len(votes), 11)
        expected_ids = set(DEFAULT_STRATEGY_CONFIGS.keys())
        self.assertEqual({v["id"] for v in votes}, expected_ids)
        for v in votes:
            self.assertIn(v["side"], ("CALL", "PUT", "NONE"))
        self.assertIn("ema9", ind)
        self.assertIn("adx14", ind)
        self.assertIn("bollinger_upper", ind)

    def test_series_indicators_lengths_and_values(self):
        closes = [1.1 + i * 0.0002 for i in range(60)]
        self.assertEqual(len(ema_series(closes, 9)), 60)
        rsi = rsi_series(closes, 14)
        self.assertEqual(len(rsi), 60)
        self.assertGreater(rsi[-1], 90.0)
        ml, ms, mh = macd_series(closes)
        self.assertEqual(len(ml), 60)
        self.assertIsNotNone(mh[-1])
        mid, up, lo, bw = bollinger_last(closes, 20, 2.0)
        self.assertGreater(up, mid)
        self.assertLess(lo, mid)
        bull_f, bear_f = find_fractals(make_fixture_candles(80), 2)
        self.assertIsInstance(bull_f, list)
        self.assertIsInstance(bear_f, list)

    def test_strategy_disable_override_respected(self):
        candles = make_fixture_candles(80)
        dec = consensus_decision(
            candles,
            configs={"ema_trend": {"enabled": False, "weight": 0.0}},
            min_confidence=55.0,
            min_confirmations=1,
        )
        ema_vote = next(v for v in dec["votes"] if v["id"] == "ema_trend")
        self.assertFalse(ema_vote["enabled"])
        self.assertEqual(ema_vote["side"], "NONE")


class AIEngineTests(unittest.TestCase):
    def test_ai_rejects_unavailable_data(self):
        ai = evaluate_ai_analysis({"data_status": "UNAVAILABLE", "signal": "WAIT", "reason": "No candles"})
        self.assertFalse(ai["accepted"])
        self.assertEqual(ai["recommendation"], "WAIT")
        self.assertEqual(ai["ai_confidence"], 0.0)

    def test_ai_blocks_stale_data(self):
        candles = make_fixture_candles(100)
        dec = consensus_decision(candles, candles_1m=candles)
        ai = evaluate_ai_analysis(dec, feed_age_seconds=250.0, max_feed_age=100.0)
        self.assertFalse(ai["accepted"])
        self.assertEqual(ai["regime"], "STALE_DATA")

    def test_ai_regime_classifier_and_recommendations(self):
        reg, _ = classify_regime({"adx14": 28, "atr_ratio": 1.0, "plus_di": 30, "minus_di": 12, "ema9": 1.2, "ema21": 1.15, "ema50": 1.1})
        self.assertEqual(reg, "TRENDING_BULLISH")
        recs = recommend_parameter_adjustments({"total": 50, "win_rate": 48.0, "max_drawdown": 8.0, "expectancy": -0.15})
        self.assertTrue(any(r["priority"] == "HIGH" for r in recs))


class RiskManagerTests(unittest.TestCase):
    def _base(self, **kw):
        args = dict(
            amount=10.0, balance=1000.0, peak_balance=1000.0, payout_pct=82.0,
            daily_pnl=0.0, daily_trades=0, consecutive_losses=0, last_loss_time=None,
            feed_age_seconds=5.0, now=1_800_000_000.0, emergency_stopped=False,
        )
        args.update(kw)
        return evaluate_trade_risk(**args)

    def test_allows_safe_trade(self):
        self.assertTrue(self._base().allowed)

    def test_blocks_all_nine_safeguards(self):
        self.assertEqual(self._base(emergency_stopped=True).code, "EMERGENCY_STOP")
        self.assertEqual(self._base(feed_age_seconds=200.0).code, "STALE_DATA")
        self.assertEqual(self._base(amount=50.0).code, "MAX_RISK_PCT")  # > 2% of 1000
        self.assertEqual(self._base(payout_pct=60.0).code, "MIN_PAYOUT")
        self.assertEqual(self._base(daily_pnl=-200.0).code, "MAX_DAILY_LOSS")
        self.assertEqual(self._base(consecutive_losses=3).code, "MAX_CONSECUTIVE_LOSSES")
        self.assertEqual(self._base(daily_trades=30).code, "MAX_TRADES_PER_DAY")
        self.assertEqual(self._base(balance=890.0, peak_balance=1000.0).code, "MAX_DRAWDOWN")
        self.assertEqual(self._base(last_loss_time=1_799_999_950.0).code, "LOSS_COOLDOWN")


class ExecutionAndBacktestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        core.DB_PATH = Path(self.tmp.name) / "test.sqlite3"
        core.init_db()

    def tearDown(self):
        self.tmp.cleanup()

    def test_demo_trade_lifecycle_duplicate_guard_and_reconciliation(self):
        now = 1_800_000_000.0
        # Live mode must remain locked by default
        live_res = exec_eng.place_trade(symbol="EURUSD", direction="CALL", mode="LIVE", override_price=1.1000, override_age=2.0, now=now)
        self.assertFalse(live_res["ok"])
        self.assertEqual(live_res["code"], "LIVE_DISABLED")

        # Missing feed must block DEMO trade
        no_feed = exec_eng.place_trade(symbol="EURUSD", direction="CALL", now=now)
        self.assertFalse(no_feed["ok"])
        self.assertEqual(no_feed["code"], "STALE_DATA")

        # Execute valid DEMO trade with explicit validated price
        res = exec_eng.place_trade(
            symbol="EURUSD", direction="CALL", amount=10.0, expiry_seconds=60,
            idempotency_key="dup-key-1", override_price=1.1000, override_age=3.0, now=now,
        )
        self.assertTrue(res["ok"])
        tid = res["trade"]["id"]

        # Duplicate idempotency key blocked
        dup = exec_eng.place_trade(
            symbol="EURUSD", direction="CALL", amount=10.0, expiry_seconds=60,
            idempotency_key="dup-key-1", override_price=1.1000, override_age=3.0, now=now,
        )
        self.assertFalse(dup["ok"])
        self.assertEqual(dup["code"], "DUPLICATE_TRADE")

        # Reconcile WIN at expiry
        settled = exec_eng.reconcile_expired_trades(now=now + 65.0, override_exit_prices={tid: 1.1010})
        self.assertEqual(len(settled), 1)
        self.assertEqual(settled[0]["outcome"], "WIN")
        self.assertAlmostEqual(core.get_trading_state()["demo_balance"], 10008.20, places=2)

        # Emergency stop halts further trades until reset
        exec_eng.trigger_emergency_stop("Unit test halt")
        halted = exec_eng.place_trade(symbol="EURUSD", direction="PUT", override_price=1.1010, override_age=2.0, now=now + 70.0)
        self.assertFalse(halted["ok"])
        self.assertEqual(halted["code"], "EMERGENCY_STOP")
        exec_eng.reset_emergency_stop()
        after_reset = exec_eng.place_trade(symbol="EURUSD", direction="PUT", override_price=1.1010, override_age=2.0, now=now + 75.0)
        self.assertTrue(after_reset["ok"])

    def test_walk_forward_backtest_produces_oos_metrics(self):
        candles = make_fixture_candles(180)
        bt = run_walk_forward_backtest(candles, min_confidence=60.0, min_confirmations=2, payout_pct=82.0, data_source="TEST_FIXTURE")
        self.assertEqual(bt["data_source"], "TEST_FIXTURE")
        self.assertIn("in_sample", bt)
        self.assertIn("out_of_sample", bt)
        self.assertIn("expectancy", bt)
        self.assertIn("max_drawdown", bt)


if __name__ == "__main__":
    unittest.main()
