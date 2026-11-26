"""Strict normalization and validation for an observed Pocket Option 1m adapter.

This module deliberately does not parse undocumented broker frames. The adapter must
map an observed, verified broker message into the normalized shape below.
"""
from __future__ import annotations
from dataclasses import dataclass
from math import isfinite
from typing import Any

TIMEFRAME = "1m"
INTERVAL_SECONDS = 60
MIN_CANDLES = 30
MAX_AGE_SECONDS = 100
FUTURE_SKEW_SECONDS = 10

@dataclass(frozen=True)
class FeedValidation:
    ok: bool
    reason: str
    symbol: str | None = None
    candles: tuple[dict[str, Any], ...] = ()

def _seconds(value: Any) -> float:
    number = float(value)
    if not isfinite(number):
        raise ValueError("timestamp is not finite")
    return number / 1000 if number > 10_000_000_000 else number

def validate_normalized_feed(payload: Any, now: float) -> FeedValidation:
    """Validate adapter output; never infer candles or repair malformed values."""
    if not isinstance(payload, dict):
        return FeedValidation(False, "Feed payload must be an object.")
    if payload.get("timeframe") != TIMEFRAME:
        return FeedValidation(False, "Only a 1-minute feed is accepted.")
    symbol = payload.get("symbol")
    if not isinstance(symbol, str) or not symbol.strip():
        return FeedValidation(False, "A verified instrument symbol is required.")
    raw = payload.get("candles")
    if not isinstance(raw, list) or len(raw) < MIN_CANDLES:
        return FeedValidation(False, f"At least {MIN_CANDLES} completed 1-minute candles are required.")
    rows: list[dict[str, Any]] = []
    try:
        for item in raw[-MIN_CANDLES:]:
            if not isinstance(item, dict) or item.get("complete") is not True:
                return FeedValidation(False, "Incomplete candle detected; feed rejected.", symbol)
            values = {key: float(item[key]) for key in ("open", "high", "low", "close")}
            if not all(isfinite(v) and v > 0 for v in values.values()):
                return FeedValidation(False, "OHLC values must be finite and positive.", symbol)
            if values["high"] < max(values["open"], values["close"], values["low"]):
                return FeedValidation(False, "Candle high is inconsistent with OHLC values.", symbol)
            if values["low"] > min(values["open"], values["close"], values["high"]):
                return FeedValidation(False, "Candle low is inconsistent with OHLC values.", symbol)
            close_time = _seconds(item["close_time"])
            rows.append({**values, "close_time": close_time, "complete": True})
    except (KeyError, TypeError, ValueError, OverflowError):
        return FeedValidation(False, "Invalid candle schema; expected OHLC, close_time and complete.", symbol)
    times = [row["close_time"] for row in rows]
    for previous, current in zip(times, times[1:]):
        if current <= previous:
            return FeedValidation(False, "Candle timestamps must be strictly increasing.", symbol)
        if abs((current - previous) - INTERVAL_SECONDS) > 3:
            return FeedValidation(False, "Candle sequence has a gap or irregular 1-minute spacing.", symbol)
    age = now - times[-1]
    if age > MAX_AGE_SECONDS:
        return FeedValidation(False, "Market feed is stale; signal generation is blocked.", symbol)
    if age < -FUTURE_SKEW_SECONDS:
        return FeedValidation(False, "Feed timestamp is ahead of the local clock.", symbol)
    return FeedValidation(True, "Normalized 1-minute candle set passed structural checks.", symbol, tuple(rows))
