"""Strict multi-timeframe OHLC candle resampling (M1 -> M5, M15, M30, H1).

Never fabricates or interpolates missing bars. Only completed buckets aligned to
exact timeframe boundaries are emitted.
"""
from __future__ import annotations
from typing import Any

TIMEFRAME_SECONDS: dict[str, int] = {
    "M1": 60,
    "1m": 60,
    "M5": 300,
    "5m": 300,
    "M15": 900,
    "15m": 900,
    "M30": 1800,
    "30m": 1800,
    "H1": 3600,
    "1h": 3600,
}

CANONICAL_TIMEFRAMES = ("M1", "M5", "M15", "M30", "H1")


def normalize_timeframe(tf: str | None) -> str:
    if not tf:
        return "M1"
    raw = tf.strip().upper()
    aliases = {
        "1M": "M1", "M1": "M1", "1MIN": "M1", "60S": "M1",
        "5M": "M5", "M5": "M5", "5MIN": "M5", "300S": "M5",
        "15M": "M15", "M15": "M15", "15MIN": "M15", "900S": "M15",
        "30M": "M30", "M30": "M30", "30MIN": "M30", "1800S": "M30",
        "1H": "H1", "H1": "H1", "60M": "H1", "3600S": "H1",
    }
    return aliases.get(raw, "M1")


def timeframe_seconds(tf: str | None) -> int:
    return TIMEFRAME_SECONDS[normalize_timeframe(tf)]


def resample_candles(candles_1m: list[dict[str, Any]], target_tf: str) -> list[dict[str, Any]]:
    """Aggregate sorted 1-minute candles into aligned higher-timeframe buckets.

    Only emits buckets that contain all expected 1-minute constituents (or a
    strict full-bucket count) so partial bars never distort indicators.
    """
    tf = normalize_timeframe(target_tf)
    if tf == "M1":
        return list(candles_1m)
    bucket_sec = TIMEFRAME_SECONDS[tf]
    expected_bars = bucket_sec // 60
    buckets: dict[int, list[dict[str, Any]]] = {}
    for c in candles_1m:
        ct = float(c["close_time"])
        if ct > 10_000_000_000:
            ct /= 1000.0
        # Use candle open_time (ct - 60) to assign the bucket cleanly.
        ot = ct - 60.0
        bucket_start = int(ot // bucket_sec) * bucket_sec
        buckets.setdefault(bucket_start, []).append({**c, "close_time": ct})

    result: list[dict[str, Any]] = []
    for bucket_start in sorted(buckets.keys()):
        group = sorted(buckets[bucket_start], key=lambda x: float(x["close_time"]))
        # Require a complete bucket with no missing 1m bars.
        if len(group) < expected_bars:
            continue
        group = group[-expected_bars:]
        vol_vals = [float(x["volume"]) for x in group if x.get("volume") is not None]
        result.append({
            "symbol": group[0].get("symbol"),
            "timeframe": tf,
            "open_time": float(bucket_start),
            "close_time": float(bucket_start + bucket_sec),
            "open": float(group[0]["open"]),
            "high": max(float(x["high"]) for x in group),
            "low": min(float(x["low"]) for x in group),
            "close": float(group[-1]["close"]),
            "volume": sum(vol_vals) if vol_vals else None,
            "provider": group[-1].get("provider", "Pocket Option"),
            "complete": True,
        })
    return result
