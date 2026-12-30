"""Primary Pocket Option WebSocket market-data client (SSID session auth).

Security & honesty guarantees:
  - SSID is stored exclusively server-side inside credential_vault (Fernet encrypted)
    or read from POCKETSIGNALG_SSID env var.
  - Raw SSID values are NEVER logged, printed, returned over HTTP, stored in SQLite,
    or embedded in the web frontend or Android APK.
  - Never fabricates or uses fixture data as live market data.
  - Automatically detects authentication expiration, halts auto-trading immediately,
    and waits for a fresh authorized session.
  - Automatically detects disconnections and reconnects with exponential backoff.
  - Requires explicit comparison against the actual Pocket Option chart price
    (verify_against_chart) before reporting the connection as STREAMING_VERIFIED.
"""
from __future__ import annotations
import json
import math
import os
import random
import threading
import time
from typing import Any
from urllib.parse import urlsplit

import websocket  # websocket-client

import credential_vault
import platform_core as core
from instruments import ALL_INSTRUMENTS, market_type_for
from market_adapter import (
    CandleAggregator,
    decode_frame,
    extract_socket_event,
    extract_stream_ticks,
    extract_verified_candles,
    is_auth_error_event,
    is_auth_success_event,
    redact_secrets,
    shape_summary,
)

VAULT_SSID_KEY = "pocketoption_ssid"
VAULT_WS_URL_KEY = "pocketoption_ws_url"
DEFAULT_WS_URL = "wss://api-eu.po.market/socket.io/?EIO=4&transport=websocket"


def _normalize_auth_packet(raw_ssid: str) -> str:
    """Format an authorized Pocket Option session input into a Socket.IO auth frame.

    Accepts:
      - Full Socket.IO auth frame: 42["auth",{...}]
      - Raw JSON object: {"session":"...","isDemo":1,...}
      - Bare session token string
    Returns the wire packet without ever logging it.
    """
    text = (raw_ssid or "").strip()
    if not text:
        raise ValueError("SSID cannot be empty.")
    if text.startswith('42["auth"'):
        return text
    if text.startswith("{") and text.endswith("}"):
        parsed = json.loads(text)
        if not isinstance(parsed, dict):
            raise ValueError("Auth JSON payload must be an object.")
        return '42["auth",' + json.dumps(parsed, separators=(",", ":")) + "]"
    # Bare session string -> wrap in standard Pocket Option auth envelope (DEMO flag by default)
    is_demo = 0 if os.getenv("POCKETSIGNALG_SSID_IS_DEMO", "1").strip() == "0" else 1
    envelope = {"session": text, "isDemo": is_demo, "uid": 0, "platform": 2}
    return '42["auth",' + json.dumps(envelope, separators=(",", ":")) + "]"


def _safe_endpoint_host(url: str) -> str:
    try:
        parsed = urlsplit(url)
        return f"{parsed.scheme}://{parsed.netloc}" if parsed.netloc else "unconfigured"
    except Exception:
        return "unconfigured"


def _freshness_label(age_seconds: float | None, max_age: float = 100.0) -> str:
    if age_seconds is None:
        return "NO_DATA"
    if age_seconds <= max_age * 0.65:
        return "FRESH"
    if age_seconds <= max_age:
        return "AGING"
    return "STALE"


def compute_backoff(attempt: int, base: float = 2.0, cap: float = 60.0, jitter: bool = True) -> float:
    exp = min(cap, base * (2 ** max(0, min(attempt, 6))))
    if not jitter:
        return exp
    return round(exp * (0.85 + random.random() * 0.30), 2)


class PocketOptionWSManager:
    """Thread-safe lifecycle manager for the authenticated Pocket Option WebSocket."""

    def __init__(self, ws_url: str | None = None, auto_ping_seconds: float = 20.0) -> None:
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._ping_thread: threading.Thread | None = None
        self._ws: websocket.WebSocketApp | None = None

        self._ws_url_override = (ws_url or "").strip() or None
        self.auto_ping_seconds = max(5.0, float(auto_ping_seconds))
        self.aggregator = CandleAggregator(interval_seconds=60)

        # Runtime state (strictly secret-free)
        self.state: str = "SSID_NOT_CONFIGURED"
        self.authenticated: bool = False
        self.auth_expired: bool = False
        self.verified_against_chart: bool = False
        self.chart_verification: dict[str, Any] | None = None

        self.last_connected_at: float | None = None
        self.last_disconnected_at: float | None = None
        self.last_message_at: float | None = None
        self.last_candle_at: float | None = None
        self.last_candle_symbol: str | None = None
        self.last_candle_close: float | None = None
        self.last_tick_at: float | None = None
        self.last_tick_symbol: str | None = None
        self.last_tick_price: float | None = None
        self.last_frame_shape: dict[str, Any] | None = None
        self.last_error: str | None = None

        self.reconnect_count: int = 0
        self.reconnect_attempt: int = 0
        self.candles_ingested: int = 0
        self.ticks_received: int = 0
        self.subscribed_symbols: list[str] = ["EURUSD", "EURUSD_otc"]
        self._latest_prices: dict[str, tuple[float, float]] = {}  # symbol -> (price, ts)

    # ------------------------------------------------------------------
    # Encrypted server-side SSID management
    # ------------------------------------------------------------------

    def get_ws_url(self) -> str:
        if self._ws_url_override:
            return self._ws_url_override
        env_url = os.getenv("POCKETSIGNALG_WS_URL", "").strip()
        if env_url:
            return env_url
        try:
            saved = credential_vault.load_secret(VAULT_WS_URL_KEY)
            if isinstance(saved, str) and saved.startswith(("wss://", "ws://")):
                return saved.strip()
        except Exception:
            pass
        return DEFAULT_WS_URL

    def _load_ssid(self) -> str | None:
        env_ssid = os.getenv("POCKETSIGNALG_SSID", "").strip()
        if env_ssid:
            return env_ssid
        try:
            val = credential_vault.load_secret(VAULT_SSID_KEY)
            if isinstance(val, str) and val.strip():
                return val.strip()
        except Exception as exc:
            with self._lock:
                self.last_error = redact_secrets(f"Vault load error: {exc}")
        return None

    def ssid_configured(self) -> bool:
        return bool(self._load_ssid())

    def configure_session(self, raw_ssid: str, ws_url: str | None = None, connect_now: bool = True) -> dict[str, Any]:
        """Validate, encrypt, and persist SSID server-side. Never returns or logs raw SSID."""
        # Validate formatting without leaking input
        _normalize_auth_packet(raw_ssid)
        credential_vault.store_secret(VAULT_SSID_KEY, raw_ssid.strip())
        if ws_url is not None and ws_url.strip():
            clean_url = ws_url.strip()
            if not clean_url.startswith(("wss://", "ws://")):
                raise ValueError("WebSocket URL must start with wss:// or ws://.")
            credential_vault.store_secret(VAULT_WS_URL_KEY, clean_url)
            self._ws_url_override = clean_url

        with self._lock:
            self.auth_expired = False
            self.verified_against_chart = False
            self.chart_verification = None
            self.last_error = None
            self.reconnect_attempt = 0
            self.state = "DISCONNECTED"

        core.audit(None, "SSID_CONFIGURED", "Encrypted Pocket Option SSID updated in server-side vault.")
        # Clear auth-expired halt reason if present, while keeping auto_trading OFF until verified
        cur = core.get_trading_state()
        if cur.get("halt_reason") and "ssid" in str(cur.get("halt_reason", "")).lower():
            core.update_trading_state(halt_reason=None)

        if connect_now:
            self.start()
        return self.status()

    def clear_session(self) -> dict[str, Any]:
        """Disconnect and erase stored SSID from encrypted vault."""
        self.stop()
        credential_vault.delete_secret(VAULT_SSID_KEY)
        with self._lock:
            self.authenticated = False
            self.auth_expired = False
            self.verified_against_chart = False
            self.chart_verification = None
            self.state = "SSID_NOT_CONFIGURED"
            self.last_error = None
        core.update_trading_state(auto_trading=0)
        core.audit(None, "SSID_CLEARED", "Encrypted Pocket Option SSID removed from server-side vault.")
        return self.status()

    # ------------------------------------------------------------------
    # Connection lifecycle & automatic recovery
    # ------------------------------------------------------------------

    def start(self) -> dict[str, Any]:
        if not self.ssid_configured():
            with self._lock:
                self.state = "SSID_NOT_CONFIGURED"
                self.authenticated = False
            return self.status()
        with self._lock:
            if self._thread and self._thread.is_alive():
                return self.status()
            self._stop_event.clear()
            self.auth_expired = False
            self.state = "CONNECTING"
            self._thread = threading.Thread(target=self._run_loop, name="po-ssid-ws", daemon=True)
            self._thread.start()
        return self.status()

    def stop(self) -> dict[str, Any]:
        self._stop_event.set()
        ws = self._ws
        if ws is not None:
            try:
                ws.close()
            except Exception:
                pass
        if self._thread and self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout=3.0)
        with self._lock:
            self.authenticated = False
            if self.ssid_configured() and not self.auth_expired:
                self.state = "DISCONNECTED"
        return self.status()

    def subscribe(self, symbol: str) -> None:
        clean = (symbol or "").strip()
        if not clean:
            return
        with self._lock:
            if clean not in self.subscribed_symbols:
                self.subscribed_symbols.append(clean)
        self._send_subscribe(clean)

    def _send_raw(self, payload: str) -> bool:
        ws = self._ws
        if ws is None:
            return False
        try:
            ws.send(payload)
            return True
        except Exception:
            return False

    def _send_subscribe(self, symbol: str) -> None:
        if not self.authenticated:
            return
        # Request live symbol subscription & recent 1m history
        self._send_raw('42["changeSymbol",' + json.dumps({"asset": symbol, "period": 60}) + "]")
        self._send_raw('42["loadHistoryPeriod",' + json.dumps({"asset": symbol, "time": int(time.time()), "offset": 3600, "period": 60}) + "]")

    def _handle_auth_expired(self, reason: str) -> None:
        safe_reason = redact_secrets(reason) or "Pocket Option SSID authentication expired. Provide a fresh authorized session."
        with self._lock:
            self.auth_expired = True
            self.authenticated = False
            self.verified_against_chart = False
            self.state = "AUTH_EXPIRED"
            self.last_error = safe_reason
        self._stop_event.set()
        if self._ws is not None:
            try:
                self._ws.close()
            except Exception:
                pass
        # Stop trading immediately on auth expiration
        core.update_trading_state(auto_trading=0, halt_reason=safe_reason)
        core.audit(None, "SSID_AUTH_EXPIRED", safe_reason)
        core.enqueue_notification(None, "mobile", "Pocket Option Session Expired", safe_reason)

    def _persist_candle(self, symbol: str, candle: dict[str, Any]) -> None:
        """Persist a single completed OHLC candle into SQLite when valid."""
        try:
            with core.db() as con:
                con.execute(
                    """INSERT OR IGNORE INTO candles(symbol,timeframe,open_time,close_time,open,high,low,close,volume,provider)
                    VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (
                        symbol,
                        "1m",
                        float(candle["close_time"]) - 60.0,
                        float(candle["close_time"]),
                        float(candle["open"]),
                        float(candle["high"]),
                        float(candle["low"]),
                        float(candle["close"]),
                        candle.get("volume"),
                        "Pocket Option SSID WS",
                    ),
                )
                con.execute(
                    "INSERT INTO symbols(symbol,display_name,market_type) VALUES(?,?,?) "
                    "ON CONFLICT(symbol) DO UPDATE SET market_type=excluded.market_type,enabled=1",
                    (symbol, symbol, market_type_for(symbol)),
                )
            with self._lock:
                self.candles_ingested += 1
                self.last_candle_at = float(candle["close_time"])
                self.last_candle_symbol = symbol
                self.last_candle_close = float(candle["close"])
        except Exception as exc:
            with self._lock:
                self.last_error = redact_secrets(f"Candle persist error: {exc}")

    def handle_incoming_message(self, message: str | bytes) -> None:
        """Process one incoming WebSocket frame (unit-testable without live network)."""
        now = time.time()
        raw_text = message.decode("utf-8", errors="ignore") if isinstance(message, bytes) else str(message)
        with self._lock:
            self.last_message_at = now

        # Engine.IO ping -> respond with pong immediately
        if raw_text == "2":
            self._send_raw("3")
            return
        if raw_text.startswith("0{"):
            # Engine.IO open -> send Socket.IO connect
            self._send_raw("40")
            return
        if raw_text == "40" or raw_text.startswith("40{"):
            raw_ssid = self._load_ssid()
            if not raw_ssid:
                self._handle_auth_expired("No SSID configured in encrypted server vault.")
                return
            try:
                self._send_raw(_normalize_auth_packet(raw_ssid))
            except Exception as exc:
                self._handle_auth_expired(f"Invalid SSID format: {exc}")
            return

        decoded = decode_frame(raw_text)
        if decoded is None:
            if is_auth_error_event(None, raw_text):
                self._handle_auth_expired("Pocket Option rejected the SSID session (authentication expired or invalid).")
            return

        with self._lock:
            self.last_frame_shape = shape_summary(decoded)

        if is_auth_error_event(decoded, raw_text):
            self._handle_auth_expired("Pocket Option session expired or unauthorized. Please supply a fresh authorized SSID.")
            return

        if is_auth_success_event(decoded, raw_text):
            with self._lock:
                self.authenticated = True
                self.auth_expired = False
                self.reconnect_attempt = 0
                self.last_error = None
                self.state = "STREAMING_VERIFIED" if self.verified_against_chart else "AUTHENTICATED"
                subs = list(self.subscribed_symbols)
            core.audit(None, "SSID_AUTHENTICATED", "Pocket Option WebSocket session authenticated.")
            for sym in subs:
                self._send_subscribe(sym)
            return

        # 1. Explicit complete 1m OHLC candle arrays
        bundle = extract_verified_candles(decoded)
        if bundle:
            sym = bundle["symbol"]
            try:
                accepted = core.save_candles(sym, bundle, provider="Pocket Option SSID WS")
                last_c = bundle["candles"][-1]
                with self._lock:
                    self.candles_ingested += max(accepted, 0)
                    self.last_candle_at = float(last_c["close_time"])
                    self.last_candle_symbol = sym
                    self.last_candle_close = float(last_c["close"])
                    self._latest_prices[sym.lower()] = (float(last_c["close"]), float(last_c["close_time"]))
            except Exception as exc:
                with self._lock:
                    self.last_error = redact_secrets(f"Candle validation rejected: {exc}")
            return

        # 2. Explicit live price ticks -> aggregate into strict completed 1m candles
        ticks = extract_stream_ticks(raw_text)
        for tick in ticks:
            sym = tick["symbol"]
            ts = float(tick["timestamp"])
            price = float(tick["price"])
            with self._lock:
                self.ticks_received += 1
                self.last_tick_at = ts
                self.last_tick_symbol = sym
                self.last_tick_price = price
                self._latest_prices[sym.lower()] = (price, ts)
            completed = self.aggregator.ingest_tick(sym, ts, price)
            if completed is not None:
                self._persist_candle(sym, completed)

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            raw_ssid = self._load_ssid()
            if not raw_ssid:
                with self._lock:
                    self.state = "SSID_NOT_CONFIGURED"
                    self.authenticated = False
                return

            url = self.get_ws_url()
            with self._lock:
                self.state = "RECONNECTING" if self.reconnect_attempt > 0 else "CONNECTING"

            def on_open(_ws):
                with self._lock:
                    self.last_connected_at = time.time()
                    self.state = "CONNECTED"
                    self.last_error = None

            def on_message(_ws, msg):
                self.handle_incoming_message(msg)

            def on_error(_ws, err):
                safe_err = redact_secrets(str(err))
                with self._lock:
                    self.last_error = safe_err
                if "401" in safe_err or "403" in safe_err or "unauthor" in safe_err.lower():
                    self._handle_auth_expired(f"WebSocket auth rejected: {safe_err}")

            def on_close(_ws, code, reason):
                with self._lock:
                    self.last_disconnected_at = time.time()
                    self.authenticated = False
                    if self.auth_expired:
                        self.state = "AUTH_EXPIRED"
                    elif not self._stop_event.is_set():
                        self.state = "RECONNECTING"
                    else:
                        self.state = "DISCONNECTED"
                    if reason:
                        self.last_error = redact_secrets(f"Closed ({code}): {reason}")

            ws_app = websocket.WebSocketApp(
                url,
                on_open=on_open,
                on_message=on_message,
                on_error=on_error,
                on_close=on_close,
            )
            self._ws = ws_app
            try:
                ws_app.run_forever(ping_interval=self.auto_ping_seconds, ping_timeout=10)
            except Exception as exc:
                with self._lock:
                    self.last_error = redact_secrets(f"WS loop error: {exc}")
            finally:
                self._ws = None

            if self._stop_event.is_set() or self.auth_expired:
                break

            delay = compute_backoff(self.reconnect_attempt)
            with self._lock:
                self.reconnect_attempt += 1
                self.reconnect_count += 1
                self.state = "RECONNECTING"
            self._stop_event.wait(delay)

    # ------------------------------------------------------------------
    # Chart verification & public secret-free status
    # ------------------------------------------------------------------

    def verify_against_chart(self, symbol: str, chart_price: float, tolerance_pct: float = 0.25, now: float | None = None) -> dict[str, Any]:
        """Verify actual incoming live price against the user-observed Pocket Option chart.

        Only marks verified_against_chart=True if real incoming data exists, is fresh,
        and agrees within tolerance_pct. Never fabricates verification.
        """
        ts = time.time() if now is None else now
        sym = (symbol or "").strip()
        if not sym or not math.isfinite(chart_price) or chart_price <= 0:
            return {"ok": False, "reason": "Valid symbol and positive chart_price are required."}

        tol = max(0.01, min(5.0, float(tolerance_pct)))
        latest_price: float | None = None
        latest_ts: float | None = None

        with self._lock:
            hit = self._latest_prices.get(sym.lower())
            if hit:
                latest_price, latest_ts = hit

        if latest_price is None:
            # Fallback check against stored verified candles in SQLite
            rows = core.get_candles(sym, 1)
            if rows:
                latest_price = float(rows[-1]["close"])
                latest_ts = float(rows[-1]["close_time"])

        if latest_price is None or latest_ts is None:
            return {
                "ok": False,
                "verified": False,
                "symbol": sym,
                "reason": "No incoming live data received yet for this symbol. Cannot verify against chart.",
            }

        max_age = float(core.get_risk_config().get("max_feed_age_sec", 100.0))
        age = max(0.0, ts - latest_ts)
        if age > max_age:
            return {
                "ok": False,
                "verified": False,
                "symbol": sym,
                "feed_age_seconds": round(age, 1),
                "reason": f"Incoming data is stale ({age:.0f}s old, limit {max_age:.0f}s). Cannot verify.",
            }

        diff_abs = abs(latest_price - chart_price)
        diff_pct = (diff_abs / chart_price) * 100.0
        matched = diff_pct <= tol
        report = {
            "symbol": sym,
            "chart_price": chart_price,
            "incoming_price": latest_price,
            "diff_abs": round(diff_abs, 8),
            "diff_pct": round(diff_pct, 4),
            "tolerance_pct": tol,
            "feed_age_seconds": round(age, 1),
            "matched": matched,
            "verified_at": ts,
        }
        with self._lock:
            self.chart_verification = report
            self.verified_against_chart = matched
            if matched and self.authenticated:
                self.state = "STREAMING_VERIFIED"
        core.audit(None, "CHART_VERIFICATION", f"{sym} matched={matched} diff={diff_pct:.4f}% (incoming={latest_price} chart={chart_price})")
        return {"ok": matched, "verified": matched, **report, "reason": "Incoming feed matches Pocket Option chart." if matched else f"Price mismatch {diff_pct:.4f}% exceeds tolerance {tol:.2f}%."}

    def status(self, now: float | None = None) -> dict[str, Any]:
        """Return strictly secret-free connection telemetry for API, UI, and Android APK."""
        ts = time.time() if now is None else now
        max_age = float(core.get_risk_config().get("max_feed_age_sec", 100.0))
        with self._lock:
            last_data_ts = max(
                [x for x in (self.last_candle_at, self.last_tick_at) if x is not None],
                default=None,
            )
            age = round(max(0.0, ts - last_data_ts), 1) if last_data_ts is not None else None
            candle_age = round(max(0.0, ts - self.last_candle_at), 1) if self.last_candle_at is not None else None
            return {
                "state": self.state,
                "ssid_configured": self.ssid_configured(),
                "authenticated": self.authenticated,
                "auth_expired": self.auth_expired,
                "verified_against_chart": self.verified_against_chart,
                "chart_verification": self.chart_verification,
                "endpoint_host": _safe_endpoint_host(self.get_ws_url()),
                "last_connected_at": self.last_connected_at,
                "last_disconnected_at": self.last_disconnected_at,
                "last_message_at": self.last_message_at,
                "last_candle_at": self.last_candle_at,
                "last_candle_symbol": self.last_candle_symbol,
                "last_candle_close": self.last_candle_close,
                "last_tick_at": self.last_tick_at,
                "last_tick_symbol": self.last_tick_symbol,
                "last_tick_price": self.last_tick_price,
                "feed_age_seconds": age,
                "candle_age_seconds": candle_age,
                "data_freshness": _freshness_label(age, max_age),
                "reconnect_count": self.reconnect_count,
                "candles_ingested": self.candles_ingested,
                "ticks_received": self.ticks_received,
                "subscribed_symbols": list(self.subscribed_symbols),
                "last_error": self.last_error,
                "primary_source": "POCKET_OPTION_SSID_WS",
            }
