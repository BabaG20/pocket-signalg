"""Conservative Pocket Option frame adapter.

Only explicitly named OHLC objects with an explicit candle-close timestamp,
1-minute interval and completion flag can become normalized candles.
Unknown broker schemas are reported as diagnostics, never guessed.
"""
from __future__ import annotations
import json
import os
from typing import Any

SENSITIVE = {"cookie", "set-cookie", "authorization", "token", "ssid", "session", "password", "secret", "auth", "user_id", "account_id"}

def trusted_market_host(host: str, configured: str | None = None) -> bool:
    """Allow only Pocket Option first-party hosts or explicitly trusted additions.

    Additional hostnames must be configured locally in
    POCKETSIGNALG_TRUSTED_MARKET_HOSTS as comma/semicolon-separated bare
    hostnames. URLs, paths, ports and wildcard entries are rejected.
    """
    host = (host or "").strip().lower().rstrip(".")
    if (not host or not host.isascii()
            or any(not (ch.isalnum() or ch in ".-") for ch in host)
            or host.startswith(".") or ".." in host):
        return False
    raw = configured
    if raw is None:
        raw = os.environ.get("POCKETSIGNALG_TRUSTED_MARKET_HOSTS", "")
    allowed = {"pocketoption.com"}
    for item in raw.replace(";", ",").split(","):
        domain = item.strip().lower().rstrip(".")
        if (not domain or not domain.isascii()
                or any(not (ch.isalnum() or ch in ".-") for ch in domain)
                or domain.startswith(".") or ".." in domain):
            continue
        if "." in domain:
            allowed.add(domain)
    return any(host == domain or host.endswith("." + domain) for domain in allowed)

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

def extract_verified_candles(decoded: Any) -> dict | None:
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
                normalized.append({
                    "open": float(vals["open"]), "high": float(vals["high"]),
                    "low": float(vals["low"]), "close": float(vals["close"]),
                    "close_time": float(vals["close_time"]), "complete": True
                })
            except (TypeError, ValueError, OverflowError):
                normalized = []
                break
        if len(normalized) >= 50:
            return {"symbol": symbol.strip(), "timeframe": "1m", "candles": normalized}
    return None
