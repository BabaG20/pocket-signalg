"""Unit tests for Pocket Option SSID WebSocket manager and market_adapter extensions."""
from __future__ import annotations
import json
import os
import tempfile
import time
import unittest
from pathlib import Path

import credential_vault
import platform_core as core
from market_adapter import (
    CandleAggregator,
    extract_stream_ticks,
    is_auth_error_event,
    is_auth_success_event,
    redact_secrets,
)
from pocketoption_ws import (
    PocketOptionWSManager,
    _normalize_auth_packet,
    compute_backoff,
)


class MarketAdapterStreamTests(unittest.TestCase):
    def test_redact_secrets_scrubs_ssid_and_tokens(self):
        raw = '42["auth",{"session":"SUPER_SECRET_SSID_123","isDemo":1,"uid":999}]'
        redacted = redact_secrets(raw)
        self.assertNotIn("SUPER_SECRET_SSID_123", redacted)
        self.assertNotIn("999", redacted)

    def test_detects_auth_error_and_success_events(self):
        self.assertTrue(is_auth_error_event(["auth_error", {"message": "invalid ssid"}]))
        self.assertTrue(is_auth_error_event(None, '44{"message":"unauthorized session expired"}'))
        self.assertFalse(is_auth_error_event(["updateStream", [["EURUSD", 1800000000, 1.1]]]))
        self.assertTrue(is_auth_success_event(["successauth", {"id": 1}]))
        self.assertTrue(is_auth_success_event({"authenticated": True}))

    def test_extract_stream_ticks_real_and_otc(self):
        frame = '42["updateStream",[["EURUSD_otc",1800000010.5,1.04235],["GBPUSD",1800000011000,1.26110]]]'
        ticks = extract_stream_ticks(frame)
        self.assertEqual(len(ticks), 2)
        self.assertEqual(ticks[0]["symbol"], "EURUSD_otc")
        self.assertAlmostEqual(ticks[0]["price"], 1.04235)
        self.assertAlmostEqual(ticks[0]["timestamp"], 1800000010.5)
        self.assertEqual(ticks[1]["symbol"], "GBPUSD")
        self.assertAlmostEqual(ticks[1]["timestamp"], 1800000011.0)

    def test_extract_stream_ticks_rejects_bad_prices(self):
        frame = '42["updateStream",[["EURUSD",1800000010,-1.5],["EURUSD",1800000010,"NaN"]]]'
        self.assertEqual(extract_stream_ticks(frame), [])

    def test_candle_aggregator_completes_only_on_minute_rollover(self):
        agg = CandleAggregator(interval_seconds=60)
        base = 1_800_000_000.0  # exact 60s boundary
        self.assertIsNone(agg.ingest_tick("EURUSD_otc", base + 5, 1.1000))
        self.assertIsNone(agg.ingest_tick("EURUSD_otc", base + 20, 1.1008))
        self.assertIsNone(agg.ingest_tick("EURUSD_otc", base + 40, 1.0996))
        self.assertIsNone(agg.ingest_tick("EURUSD_otc", base + 55, 1.1004))
        # Open candle must not be emitted until next minute tick arrives
        closed = agg.ingest_tick("EURUSD_otc", base + 61, 1.1006)
        self.assertIsNotNone(closed)
        self.assertTrue(closed["complete"])
        self.assertEqual(closed["open"], 1.1000)
        self.assertEqual(closed["high"], 1.1008)
        self.assertEqual(closed["low"], 1.0996)
        self.assertEqual(closed["close"], 1.1004)
        self.assertEqual(closed["close_time"], base + 60.0)


class PocketOptionWSManagerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._orig_db = core.DB_PATH
        core.DB_PATH = Path(self.tmp.name) / "ws_test.sqlite3"
        os.environ["POCKETSIGNALG_VAULT_KEY_FILE"] = str(Path(self.tmp.name) / "vault.key")
        os.environ["POCKETSIGNALG_VAULT_FILE"] = str(Path(self.tmp.name) / "vault.enc")
        os.environ.pop("POCKETSIGNALG_VAULT_KEY", None)
        os.environ.pop("POCKETSIGNALG_SSID", None)
        core.init_db()
        self.mgr = PocketOptionWSManager()

    def tearDown(self):
        self.mgr.stop()
        core.DB_PATH = self._orig_db
        os.environ.pop("POCKETSIGNALG_VAULT_KEY_FILE", None)
        os.environ.pop("POCKETSIGNALG_VAULT_FILE", None)
        os.environ.pop("POCKETSIGNALG_SSID", None)
        self.tmp.cleanup()

    def test_normalize_auth_packet_variants(self):
        self.assertTrue(_normalize_auth_packet('42["auth",{"session":"abc"}]').startswith('42["auth"'))
        self.assertTrue(_normalize_auth_packet('{"session":"abc","isDemo":1}').startswith('42["auth"'))
        self.assertIn('"session":"abc"', _normalize_auth_packet("abc"))

    def test_ssid_stored_encrypted_and_never_leaked_in_status(self):
        secret = "TOP_SECRET_PO_SSID_XYZ_987"
        st = self.mgr.configure_session(secret, connect_now=False)
        self.assertTrue(st["ssid_configured"])
        self.assertNotIn(secret, json.dumps(st))
        raw_vault = Path(self.tmp.name, "vault.enc").read_bytes()
        self.assertNotIn(secret.encode(), raw_vault)
        cleared = self.mgr.clear_session()
        self.assertFalse(cleared["ssid_configured"])
        self.assertEqual(cleared["state"], "SSID_NOT_CONFIGURED")

    def test_auth_expired_halts_auto_trading_immediately(self):
        self.mgr.configure_session("TEST_SESSION_TOKEN", connect_now=False)
        core.update_trading_state(auto_trading=1)
        self.mgr.handle_incoming_message('42["auth_error",{"message":"session expired TEST_SESSION_TOKEN"}]')
        st = self.mgr.status()
        self.assertEqual(st["state"], "AUTH_EXPIRED")
        self.assertTrue(st["auth_expired"])
        self.assertNotIn("TEST_SESSION_TOKEN", json.dumps(st))
        self.assertFalse(core.get_trading_state()["auto_trading"])

    def test_tick_ingestion_persists_completed_candle_and_verifies_chart(self):
        self.mgr.configure_session("TEST_SESSION_TOKEN", connect_now=False)
        self.mgr.handle_incoming_message('42["successauth",{}]')
        self.assertTrue(self.mgr.status()["authenticated"])

        now = time.time()
        m0 = float(int((now - 120) // 60) * 60)
        self.mgr.handle_incoming_message(f'42["updateStream",[["EURUSD_otc",{m0 + 10},1.0500]]]')
        self.mgr.handle_incoming_message(f'42["updateStream",[["EURUSD_otc",{m0 + 30},1.0510]]]')
        self.mgr.handle_incoming_message(f'42["updateStream",[["EURUSD_otc",{m0 + 65},1.0505]]]')

        rows = core.get_candles("EURUSD_otc", 10)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["provider"], "Pocket Option SSID WS")
        self.assertAlmostEqual(rows[0]["high"], 1.0510)

        # Chart verification: match within tolerance succeeds
        ok = self.mgr.verify_against_chart("EURUSD_otc", 1.0506, tolerance_pct=0.25, now=m0 + 70)
        self.assertTrue(ok["verified"])
        self.assertEqual(self.mgr.status()["state"], "STREAMING_VERIFIED")

        # Mismatch fails verification
        bad = self.mgr.verify_against_chart("EURUSD_otc", 1.2500, tolerance_pct=0.25, now=m0 + 70)
        self.assertFalse(bad["verified"])
        self.assertFalse(self.mgr.status()["verified_against_chart"])

    def test_backoff_grows_and_caps(self):
        self.assertEqual(compute_backoff(0, base=2.0, cap=60.0, jitter=False), 2.0)
        self.assertEqual(compute_backoff(1, base=2.0, cap=60.0, jitter=False), 4.0)
        self.assertEqual(compute_backoff(10, base=2.0, cap=60.0, jitter=False), 60.0)


if __name__ == "__main__":
    unittest.main()
