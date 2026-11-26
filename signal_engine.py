"""Deterministic PocketSignalG engine. It never creates market prices or candles."""
from __future__ import annotations
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from typing import Any

TIMEFRAME_SECONDS = 60
EXPIRY_SECONDS = 60
MIN_CANDLES = 30
MAX_FEED_AGE_SECONDS = 100
MAX_FUTURE_SKEW_SECONDS = 10

@dataclass
class SignalResult:
    signal: str
    reason: str
    ema_trend: str = "Unavailable"
    rsi_value: float | None = None
    timeframe: str = "1m"
    expiry_seconds: int = EXPIRY_SECONDS
    data_status: str = "UNAVAILABLE"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

def _ema(values: list[float], period: int) -> float:
    if len(values) < period:
        raise ValueError("Insufficient values for EMA")
    value = sum(values[:period]) / period
    alpha = 2.0 / (period + 1.0)
    for price in values[period:]:
        value = price * alpha + value * (1.0 - alpha)
    return value

def _rsi(values: list[float], period: int = 14) -> float:
    if len(values) < period + 1:
        raise ValueError("Insufficient values for RSI")
    gains, losses = 0.0, 0.0
    for index in range(len(values) - period, len(values)):
        change = values[index] - values[index - 1]
        if change > 0:
            gains += change
        elif change < 0:
            losses -= change
    if losses == 0:
        return 100.0 if gains > 0 else 50.0
    if gains == 0:
        return 0.0
    relative_strength = (gains / period) / (losses / period)
    return 100.0 - (100.0 / (1.0 + relative_strength))

def unavailable(reason: str) -> SignalResult:
    return SignalResult("WAIT", reason, data_status="UNAVAILABLE")

def evaluate_candles(candles: list[dict[str, Any]], now: float | None = None) -> SignalResult:
    """Accept only completed, sequential 1m candles with fresh close timestamps."""
    if not isinstance(candles, list) or len(candles) < MIN_CANDLES:
        return unavailable(f"Need at least {MIN_CANDLES} completed 1-minute candles.")
    try:
        rows = candles[-MIN_CANDLES:]
        closes: list[float] = []
        times: list[float] = []
        for candle in rows:
            if candle.get("complete") is not True:
                return unavailable("Latest candle set contains an incomplete candle.")
            close = float(candle["close"])
            timestamp = float(candle["close_time"])
            if close <= 0:
                return unavailable("Candle close price must be positive.")
            closes.append(close)
            times.append(timestamp / 1000.0 if timestamp > 10_000_000_000 else timestamp)
    except (KeyError, TypeError, ValueError):
        return unavailable("Candle schema is invalid; expected close, close_time and complete.")
    current = datetime.now(timezone.utc).timestamp() if now is None else now
    age = current - times[-1]
    if age < -MAX_FUTURE_SKEW_SECONDS:
        return unavailable("Feed timestamp is ahead of the server clock.")
    if age > MAX_FEED_AGE_SECONDS:
        return unavailable("Market feed is stale; signal generation is blocked.")
    for previous, latest in zip(times, times[1:]):
        if not 45 <= latest - previous <= 75:
            return unavailable("Candle sequence is missing or irregular; expected 1-minute spacing.")
    fast, slow = _ema(closes, 9), _ema(closes, 21)
    momentum = _rsi(closes, 14)
    if fast > slow and momentum > 50:
        return SignalResult("CALL", "EMA 9 is above EMA 21 and RSI 14 is above 50.", "Bullish", round(momentum, 2), data_status="VALIDATED")
    if fast < slow and momentum < 50:
        return SignalResult("PUT", "EMA 9 is below EMA 21 and RSI 14 is below 50.", "Bearish", round(momentum, 2), data_status="VALIDATED")
    return SignalResult("WAIT", "EMA and RSI do not confirm the same direction.", "Neutral", round(momentum, 2), data_status="VALIDATED")
