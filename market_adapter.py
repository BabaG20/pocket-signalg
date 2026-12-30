"""Conservative Pocket Option frame adapter.

Only explicitly named OHLC objects with an explicit candle-close timestamp,
1-minute interval and completion flag can become normalized candles.
Also provides:
  - Secret redaction so SSIDs, tokens, cookies, and auth payloads never leak to logs.
  - Authentication event detection (success vs expiration/rejection).
  - Explicit live price tick parsing (including Socket.IO updateStream events).
  - Strict 1-minute CandleAggregator that marks a candle complete ONLY after the
    minute boundary rolls over on real incoming ticks.
Unknown broker schemas are reported as diagnostics, never guessed.
"""
from __future__ import annotations
import json
import math
import re
from typing import Any

SENSITIVE = {
    "cookie", "set-cookie", "authorization", "token", "ssid", "session",
    "password", "secret", "auth", "user_id", "account_id", "uid",
}
ALIASES = {
    "open": ("open", "o"),
    "high": ("high", "h"),
    "low": ("low", "l"),
    "close": ("close", "c"),
    "close_time": ("close_time", "closetime", "end_time", "endtime", "to"),
    "symbol": ("symbol", "asset", "instrument", "pair", "ticker"),
    "timeframe": ("timeframe", "period", "interval", "tf"),
    "complete": ("complete", "closed", "is_closed", "isclosed", "finished"),
}

_REDACT_PATTERNS = [
    re.compile(r'("?(?:ssid|session|token|authorization|cookie|password|secret|uid)"?\s*[:=]\s*)"?[^"\s,}\]]+"?', re.I),
    re.compile(r'(42\["auth"\s*,\s*)\{.*?\}', re.I | re.S),
]

AUTH_ERROR_KEYWORDS = (
    "auth_error", "autherror", "auth_fail", "authfailed", "unauthorized",
    "not_authorized", "notauthorized", "session_expired", "sessionexpired",
    "invalid_ssid", "invalid_session", "invalid_token", "token_expired",
    "forbidden", "wrong_session", "auth_required", "not authenticated",
)
AUTH_SUCCESS_EVENTS = (
    "successauth", "auth_ok", "auth_success", "authenticated",
    "successlogin", "successupdatebalance",
)
TICK_EVENT_NAMES = {"updatestream", "price", "tick", "quote", "updateprice", "liveprice"}


def redact_secrets(text: str) -> str:
    """Scrub SSIDs, session tokens, cookies, and auth payloads from diagnostic strings."""
    if not text:
        return ""
    out = str(text)
    for pat in _REDACT_PATTERNS:
        out = pat.sub(r'\1"[REDACTED]"', out)
    return out[:400]


def _keymap(obj: dict) -> dict:
    blocked = ("cookie", "token", "authorization", "ssid", "session", "password", "secret", "auth", "account", "user_id")
    return {str(k).lower().replace("-", "_"): v for k, v in obj.items()
            if not any(part in str(k).lower() for part in blocked)}


def _first(obj: dict, names: tuple[str, ...]):
    for name in names:
        if name in obj:
            return obj[name]
    return None


def decode_frame(raw: Any) -> Any | None:
    if isinstance(raw, bytes):
        try:
            raw = raw.decode("utf-8")
        except UnicodeDecodeError:
            return None
    if not isinstance(raw, str):
        return raw if isinstance(raw, (dict, list)) else None
    text = raw.strip()
    candidates = [text]
    # Socket.IO event packets commonly prefix JSON with a numeric packet type.
    for marker in ("[", "{"):
        pos = text.find(marker)
        if pos > 0:
            candidates.append(text[pos:])
    for candidate in candidates:
        try:
            return json.loads(candidate)
        except Exception:
            continue
    return None


def extract_socket_event(raw: Any) -> tuple[str | None, Any | None]:
    """Parse Socket.IO packet like 42["eventName", payload] into (event_name, payload)."""
    decoded = decode_frame(raw)
    if isinstance(decoded, list) and len(decoded) >= 1 and isinstance(decoded[0], str):
        payload = decoded[1] if len(decoded) >= 2 else None
        return decoded[0], payload
    if isinstance(decoded, dict):
        ev = decoded.get("event") or decoded.get("type") or decoded.get("action")
        if isinstance(ev, str):
            return ev, decoded.get("data", decoded)
    return None, decoded


def is_auth_error_event(decoded: Any, raw_text: str = "") -> bool:
    """Detect Pocket Option session expiration or invalid SSID rejection."""
    ev_name = ""
    if isinstance(decoded, list) and decoded and isinstance(decoded[0], str):
        ev_name = decoded[0].lower()
    elif isinstance(decoded, dict):
        ev_name = str(decoded.get("event") or decoded.get("error") or decoded.get("type") or "").lower()
        msg = str(decoded.get("message") or decoded.get("reason") or decoded.get("error") or "").lower()
        if any(k in msg for k in AUTH_ERROR_KEYWORDS):
            return True
    if any(k in ev_name for k in AUTH_ERROR_KEYWORDS):
        return True
    if raw_text:
        low = raw_text.lower()
        # Socket.IO packet 41 = disconnect, 44 = connect_error
        if low.startswith(("44", "41")) and any(k in low for k in ("auth", "session", "ssid", "token", "expired", "unauthor")):
            return True
        if any(k in low for k in AUTH_ERROR_KEYWORDS):
            return True
    return False


def is_auth_success_event(decoded: Any, raw_text: str = "") -> bool:
    """Detect Pocket Option authenticated session confirmation."""
    if isinstance(decoded, list) and decoded and isinstance(decoded[0], str):
        ev = decoded[0].lower().replace("_", "").replace("-", "")
        return any(ev == target.replace("_", "") for target in AUTH_SUCCESS_EVENTS)
    if isinstance(decoded, dict):
        ev = str(decoded.get("event") or decoded.get("type") or "").lower().replace("_", "")
        if any(ev == target.replace("_", "") for target in AUTH_SUCCESS_EVENTS):
            return True
        if decoded.get("authenticated") is True:
            return True
    if raw_text:
        low = raw_text.lower()
        if any(ev in low for ev in AUTH_SUCCESS_EVENTS):
            return True
    return False


def shape_summary(value: Any, depth: int = 0) -> dict:
    if depth > 4:
        return {"type": type(value).__name__}
    if isinstance(value, dict):
        safe = _keymap(value)
        result = {"type": "object", "keys": list(safe.keys())[:80]}
        for key, child in list(safe.items())[:24]:
            if isinstance(child, (dict, list)):
                result[key] = shape_summary(child, depth + 1)
        return result
    if isinstance(value, list):
        out = {"type": "array", "length": len(value)}
        if value:
            out["first"] = shape_summary(value[0], depth + 1)
        return out
    return {"type": type(value).__name__}


def _walk(value: Any, depth: int = 0):
    if depth > 8:
        return
    if isinstance(value, dict):
        yield value
        for child in value.values():
            if isinstance(child, (dict, list)):
                yield from _walk(child, depth + 1)
    elif isinstance(value, list):
        for child in value[:1000]:
            if isinstance(child, (dict, list)):
                yield from _walk(child, depth + 1)


def _timeframe_is_1m(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"1m", "1min", "1minute", "60s", "60sec"}
    try:
        return float(value) == 60
    except (TypeError, ValueError):
        return False


def _to_seconds(value: Any) -> float:
    ts = float(value)
    if not math.isfinite(ts) or ts <= 0:
        raise ValueError("Invalid timestamp")
    return ts / 1000.0 if ts > 10_000_000_000 else ts


def extract_verified_candles(decoded: Any) -> dict[str, Any] | None:
    """Return normalized data only when schema itself explicitly proves all fields."""
    for obj in _walk(decoded):
        mapped = _keymap(obj)
        rows = _first(mapped, ("candles", "history", "bars", "ohlc", "data"))
        symbol = _first(mapped, ALIASES["symbol"])
        tf = _first(mapped, ALIASES["timeframe"])
        if not isinstance(rows, list) or not isinstance(symbol, str) or not symbol.strip():
            continue
        if not _timeframe_is_1m(tf):
            continue
        normalized = []
        for row in rows[-500:]:
            if not isinstance(row, dict):
                normalized = []
                break
            r = _keymap(row)
            vals = {k: _first(r, ALIASES[k]) for k in ("open", "high", "low", "close", "close_time", "complete")}
            if vals["complete"] is not True:
                normalized = []
                break
            if any(vals[k] is None for k in ("open", "high", "low", "close", "close_time")):
                normalized = []
                break
            try:
                entry = {
                    "open": float(vals["open"]), "high": float(vals["high"]),
                    "low": float(vals["low"]), "close": float(vals["close"]),
                    "close_time": float(vals["close_time"]), "complete": True
                }
                vol = _first(r, ("volume", "vol", "v"))
                if vol is not None:
                    entry["volume"] = float(vol)
                normalized.append(entry)
            except (TypeError, ValueError, OverflowError):
                normalized = []
                break
        if len(normalized) >= 30:
            return {"symbol": symbol.strip(), "timeframe": "1m", "candles": normalized}
    return None


def extract_stream_ticks(raw_or_decoded: Any) -> list[dict[str, Any]]:
    """Extract explicit, validated live price ticks from Pocket Option WS messages.

    Supports:
      1. Explicit named Socket.IO events: ["updateStream", [["EURUSD_otc", ts, price], ...]]
      2. Explicit tick objects: {"symbol": ..., "price": ..., "timestamp": ...}
    Returns empty list for unknown or malformed payloads (never guesses).
    """
    ev_name, payload = extract_socket_event(raw_or_decoded)
    ticks: list[dict[str, Any]] = []

    if ev_name and ev_name.lower() in TICK_EVENT_NAMES and isinstance(payload, list):
        items = payload
        # Handle single flat tick ["EURUSD", ts, price]
        if len(items) == 3 and isinstance(items[0], str):
            items = [items]
        for row in items:
            if not isinstance(row, (list, tuple)) or len(row) < 3:
                continue
            sym, raw_ts, raw_price = row[0], row[1], row[2]
            if not isinstance(sym, str) or not sym.strip():
                continue
            try:
                ts = _to_seconds(raw_ts)
                price = float(raw_price)
                if not math.isfinite(price) or price <= 0:
                    continue
                ticks.append({"symbol": sym.strip(), "timestamp": ts, "price": price})
            except (TypeError, ValueError, OverflowError):
                continue
        if ticks:
            return ticks

    decoded = payload if payload is not None else decode_frame(raw_or_decoded)
    for obj in _walk(decoded):
        mapped = _keymap(obj)
        sym = _first(mapped, ALIASES["symbol"])
        raw_price = _first(mapped, ("price", "rate", "quote", "close", "last"))
        raw_ts = _first(mapped, ("timestamp", "time", "ts", "epoch", "close_time"))
        if not isinstance(sym, str) or not sym.strip() or raw_price is None or raw_ts is None:
            continue
        # Skip OHLC candle dicts (handled by extract_verified_candles)
        if "open" in mapped and "high" in mapped and "low" in mapped:
            continue
        try:
            ts = _to_seconds(raw_ts)
            price = float(raw_price)
            if not math.isfinite(price) or price <= 0:
                continue
            ticks.append({"symbol": sym.strip(), "timestamp": ts, "price": price})
        except (TypeError, ValueError, OverflowError):
            continue
    return ticks


class CandleAggregator:
    """Builds strict 1-minute OHLC candles from validated live stream ticks.

    A candle is emitted as completed ONLY after a tick arrives in a strictly
    newer minute bucket. It never fabricates missing minutes or closes an
    in-progress bar prematurely.
    """

    def __init__(self, interval_seconds: int = 60) -> None:
        self.interval = int(interval_seconds)
        self._active: dict[str, dict[str, Any]] = {}

    def ingest_tick(self, symbol: str, timestamp: float, price: float) -> dict[str, Any] | None:
        """Process one validated tick. Returns a completed candle dict when a bar closes."""
        sym = symbol.strip()
        if not sym or not math.isfinite(price) or price <= 0 or not math.isfinite(timestamp) or timestamp <= 0:
            return None
        ts = timestamp / 1000.0 if timestamp > 10_000_000_000 else timestamp
        bucket_open = float(int(ts // self.interval) * self.interval)
        bucket_close = bucket_open + self.interval

        cur = self._active.get(sym)
        if cur is None:
            self._active[sym] = {
                "symbol": sym,
                "open_time": bucket_open,
                "close_time": bucket_close,
                "open": price,
                "high": price,
                "low": price,
                "close": price,
                "ticks": 1,
            }
            return None

        if bucket_open < cur["open_time"]:
            # Out-of-order stale tick; ignore safely
            return None

        if bucket_open == cur["open_time"]:
            cur["high"] = max(cur["high"], price)
            cur["low"] = min(cur["low"], price)
            cur["close"] = price
            cur["ticks"] += 1
            return None

        # Minute boundary crossed -> finalize previous candle
        completed = {
            "symbol": sym,
            "timeframe": "1m",
            "open_time": cur["open_time"],
            "close_time": cur["close_time"],
            "open": cur["open"],
            "high": cur["high"],
            "low": cur["low"],
            "close": cur["close"],
            "volume": float(cur["ticks"]),
            "complete": True,
        }
        self._active[sym] = {
            "symbol": sym,
            "open_time": bucket_open,
            "close_time": bucket_close,
            "open": price,
            "high": price,
            "low": price,
            "close": price,
            "ticks": 1,
        }
        return completed

    def active_candle(self, symbol: str) -> dict[str, Any] | None:
        cur = self._active.get(symbol.strip())
        return dict(cur) if cur else None
