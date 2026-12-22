"""Modular 11-strategy quantitative trading engine for PocketSignalG.

Implements O(N) indicator series and independently configurable strategy modules:
  1. EMA 9 / 21 / 50 trend alignment
  2. RSI 14 momentum (Wilder's smoothing)
  3. MACD (12 / 26 / 9)
  4. Bollinger Bands (20, 2σ)
  5. Support & Resistance (pivot/swing zones)
  6. Bill Williams 5-bar Fractals
  7. Candlestick Price Action
  8. Breakout & Retest
  9. Trend Detection (ADX/DI + linear regression slope + swing structure)
 10. Volatility Analysis (ATR 14 + percentile + spike detection)
 11. Multi-Timeframe Confirmation (M1 / M5 / M15 / M30 / H1 resampled)

Never invents prices or candles. Missing/insufficient data yields WAIT/NONE.
"""
from __future__ import annotations
import copy
import math
from typing import Any

from timeframe_resampler import normalize_timeframe, resample_candles

DEFAULT_STRATEGY_CONFIGS: dict[str, dict[str, Any]] = {
    "ema_trend": {
        "name": "EMA 9/21/50 Trend",
        "enabled": True,
        "weight": 1.4,
        "params": {"fast": 9, "mid": 21, "slow": 50},
    },
    "rsi_momentum": {
        "name": "RSI 14 Momentum",
        "enabled": True,
        "weight": 1.1,
        "params": {"period": 14, "bull_level": 53.0, "bear_level": 47.0, "overbought": 75.0, "oversold": 25.0},
    },
    "macd_momentum": {
        "name": "MACD Momentum",
        "enabled": True,
        "weight": 1.2,
        "params": {"fast": 12, "slow": 26, "signal": 9},
    },
    "bollinger_bands": {
        "name": "Bollinger Bands",
        "enabled": True,
        "weight": 1.0,
        "params": {"period": 20, "stddev": 2.0, "band_touch_pct": 0.12},
    },
    "support_resistance": {
        "name": "Support & Resistance",
        "enabled": True,
        "weight": 1.1,
        "params": {"lookback": 30, "zone_atr_mult": 0.45},
    },
    "fractal_analysis": {
        "name": "Fractal Analysis",
        "enabled": True,
        "weight": 0.9,
        "params": {"window": 2},
    },
    "price_action": {
        "name": "Price Action",
        "enabled": True,
        "weight": 1.0,
        "params": {"wick_ratio": 1.8, "body_min_frac": 0.2},
    },
    "breakout_retest": {
        "name": "Breakout & Retest",
        "enabled": True,
        "weight": 1.3,
        "params": {"lookback": 20, "retest_tolerance_atr": 0.35},
    },
    "trend_detection": {
        "name": "Trend Detection (ADX/Slope)",
        "enabled": True,
        "weight": 1.3,
        "params": {"adx_period": 14, "adx_min": 18.0, "slope_lookback": 15},
    },
    "volatility_analysis": {
        "name": "Volatility Regime (ATR)",
        "enabled": True,
        "weight": 0.8,
        "params": {"atr_period": 14, "min_impulse_atr": 0.12, "spike_mult": 2.8},
    },
    "multi_timeframe": {
        "name": "Multi-Timeframe Confirmation",
        "enabled": True,
        "weight": 1.5,
        "params": {"fast": 9, "slow": 21, "timeframes": ["M5", "M15"]},
    },
}


def default_configs() -> dict[str, dict[str, Any]]:
    return copy.deepcopy(DEFAULT_STRATEGY_CONFIGS)


def merge_configs(overrides: dict[str, dict[str, Any]] | None) -> dict[str, dict[str, Any]]:
    merged = default_configs()
    if not overrides:
        return merged
    for key, cfg in overrides.items():
        if key not in merged or not isinstance(cfg, dict):
            continue
        if "enabled" in cfg:
            merged[key]["enabled"] = bool(cfg["enabled"])
        if "weight" in cfg:
            try:
                w = float(cfg["weight"])
                if math.isfinite(w) and 0.0 <= w <= 5.0:
                    merged[key]["weight"] = round(w, 3)
            except (TypeError, ValueError):
                pass
        if isinstance(cfg.get("params"), dict):
            for pk, pv in cfg["params"].items():
                if pk in merged[key]["params"]:
                    merged[key]["params"][pk] = pv
    return merged


# ---------------------------------------------------------------------------
# O(N) Indicator Series
# ---------------------------------------------------------------------------

def ema_series(values: list[float], period: int) -> list[float | None]:
    n = len(values)
    if period <= 0 or n < period:
        return [None] * n
    out: list[float | None] = [None] * (period - 1)
    v = sum(values[:period]) / period
    out.append(v)
    alpha = 2.0 / (period + 1.0)
    for price in values[period:]:
        v = price * alpha + v * (1.0 - alpha)
        out.append(v)
    return out


def ema_last(values: list[float], period: int) -> float:
    series = ema_series(values, period)
    return float(series[-1]) if series and series[-1] is not None else float("nan")


def rsi_series(values: list[float], period: int = 14) -> list[float | None]:
    """Wilder-smoothed RSI series."""
    n = len(values)
    if period <= 0 or n <= period:
        return [None] * n
    out: list[float | None] = [None] * period
    gains = 0.0
    losses = 0.0
    for i in range(1, period + 1):
        delta = values[i] - values[i - 1]
        if delta > 0:
            gains += delta
        else:
            losses -= delta
    avg_gain = gains / period
    avg_loss = losses / period

    def _calc(ag: float, al: float) -> float:
        if al == 0.0:
            return 100.0 if ag > 0.0 else 50.0
        if ag == 0.0:
            return 0.0
        rs = ag / al
        return 100.0 - (100.0 / (1.0 + rs))

    out.append(_calc(avg_gain, avg_loss))
    for i in range(period + 1, n):
        delta = values[i] - values[i - 1]
        g = delta if delta > 0 else 0.0
        l = -delta if delta < 0 else 0.0
        avg_gain = (avg_gain * (period - 1) + g) / period
        avg_loss = (avg_loss * (period - 1) + l) / period
        out.append(_calc(avg_gain, avg_loss))
    return out


def macd_series(values: list[float], fast: int = 12, slow: int = 26, signal: int = 9) -> tuple[list[float | None], list[float | None], list[float | None]]:
    """O(N) MACD line, signal line, and histogram."""
    n = len(values)
    ef = ema_series(values, fast)
    es = ema_series(values, slow)
    line: list[float | None] = [
        (a - b) if (a is not None and b is not None) else None
        for a, b in zip(ef, es)
    ]
    valid_vals = [x for x in line if x is not None]
    sig_compact = ema_series(valid_vals, signal)
    sig_line: list[float | None] = [None] * n
    hist: list[float | None] = [None] * n
    idx = 0
    for i in range(n):
        if line[i] is not None:
            sv = sig_compact[idx]
            sig_line[i] = sv
            if sv is not None:
                hist[i] = line[i] - sv
            idx += 1
    return line, sig_line, hist


def bollinger_last(values: list[float], period: int = 20, stddev: float = 2.0) -> tuple[float, float, float, float]:
    """Returns (middle, upper, lower, bandwidth_pct)."""
    if len(values) < period:
        return (float("nan"), float("nan"), float("nan"), float("nan"))
    window = values[-period:]
    mean = sum(window) / period
    var = sum((x - mean) ** 2 for x in window) / period
    sd = math.sqrt(var)
    upper = mean + stddev * sd
    lower = mean - stddev * sd
    bw = ((upper - lower) / mean * 100.0) if mean else 0.0
    return mean, upper, lower, bw


def atr_series(candles: list[dict[str, Any]], period: int = 14) -> list[float | None]:
    n = len(candles)
    if n < period + 1:
        return [None] * n
    trs: list[float] = [0.0]
    for i in range(1, n):
        hi = float(candles[i]["high"])
        lo = float(candles[i]["low"])
        pc = float(candles[i - 1]["close"])
        trs.append(max(hi - lo, abs(hi - pc), abs(lo - pc)))
    out: list[float | None] = [None] * period
    atr = sum(trs[1:period + 1]) / period
    out.append(atr)
    for i in range(period + 1, n):
        atr = (atr * (period - 1) + trs[i]) / period
        out.append(atr)
    return out


def adx_di_last(candles: list[dict[str, Any]], period: int = 14) -> tuple[float, float, float]:
    """Compute Wilder ADX, +DI, and -DI."""
    n = len(candles)
    if n < period * 2 + 1:
        # Fallback with shorter available smoothing while avoiding crash
        if n < period + 2:
            return (0.0, 0.0, 0.0)
    trs: list[float] = []
    plus_dms: list[float] = []
    minus_dms: list[float] = []
    for i in range(1, n):
        hi = float(candles[i]["high"])
        lo = float(candles[i]["low"])
        phi = float(candles[i - 1]["high"])
        plo = float(candles[i - 1]["low"])
        pc = float(candles[i - 1]["close"])
        up_move = hi - phi
        down_move = plo - lo
        plus_dms.append(up_move if (up_move > down_move and up_move > 0) else 0.0)
        minus_dms.append(down_move if (down_move > up_move and down_move > 0) else 0.0)
        trs.append(max(hi - lo, abs(hi - pc), abs(lo - pc)))

    def _wilder(seq: list[float], p: int) -> list[float]:
        if len(seq) < p:
            return []
        cur = sum(seq[:p])
        res = [cur]
        for x in seq[p:]:
            cur = cur - (cur / p) + x
            res.append(cur)
        return res

    str_ = _wilder(trs, period)
    spdm = _wilder(plus_dms, period)
    smdm = _wilder(minus_dms, period)
    if not str_:
        return (0.0, 0.0, 0.0)

    dxs: list[float] = []
    last_pdi = last_mdi = 0.0
    for tr_v, pdm_v, mdm_v in zip(str_, spdm, smdm):
        if tr_v <= 0:
            dxs.append(0.0)
            continue
        pdi = 100.0 * pdm_v / tr_v
        mdi = 100.0 * mdm_v / tr_v
        last_pdi, last_mdi = pdi, mdi
        denom = pdi + mdi
        dxs.append(100.0 * abs(pdi - mdi) / denom if denom > 0 else 0.0)

    if len(dxs) >= period:
        adx = sum(dxs[:period]) / period
        for d in dxs[period:]:
            adx = (adx * (period - 1) + d) / period
    else:
        adx = sum(dxs) / len(dxs) if dxs else 0.0
    return (adx, last_pdi, last_mdi)


def linear_regression_slope(values: list[float]) -> float:
    n = len(values)
    if n < 2:
        return 0.0
    mean_x = (n - 1) / 2.0
    mean_y = sum(values) / n
    num = sum((i - mean_x) * (y - mean_y) for i, y in enumerate(values))
    den = sum((i - mean_x) ** 2 for i in range(n))
    return num / den if den > 0 else 0.0


def find_fractals(candles: list[dict[str, Any]], window: int = 2) -> tuple[list[tuple[int, float]], list[tuple[int, float]]]:
    """Bill Williams fractals: returns (bullish_support_lows, bearish_resistance_highs)."""
    n = len(candles)
    lows_f: list[tuple[int, float]] = []
    highs_f: list[tuple[int, float]] = []
    if n < window * 2 + 1:
        return lows_f, highs_f
    for i in range(window, n - window):
        lo = float(candles[i]["low"])
        hi = float(candles[i]["high"])
        if all(lo < float(candles[j]["low"]) for j in range(i - window, i + window + 1) if j != i):
            lows_f.append((i, lo))
        if all(hi > float(candles[j]["high"]) for j in range(i - window, i + window + 1) if j != i):
            highs_f.append((i, hi))
    return lows_f, highs_f


def compute_indicators(candles: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute complete institutional indicator snapshot from OHLC candles."""
    if len(candles) < 50:
        raise ValueError("At least 50 validated candles required for full indicator set.")
    closes = [float(c["close"]) for c in candles]
    highs = [float(c["high"]) for c in candles]
    lows = [float(c["low"]) for c in candles]

    e9 = ema_series(closes, 9)
    e21 = ema_series(closes, 21)
    e50 = ema_series(closes, 50)
    rsi_s = rsi_series(closes, 14)
    macd_l, macd_sig, macd_h = macd_series(closes, 12, 26, 9)
    bb_mid, bb_up, bb_lo, bb_bw = bollinger_last(closes, 20, 2.0)
    atr_s = atr_series(candles, 14)
    adx, plus_di, minus_di = adx_di_last(candles, 14)
    slope = linear_regression_slope(closes[-15:])
    valid_atrs = [x for x in atr_s if x is not None]
    atr_now = valid_atrs[-1] if valid_atrs else 0.0
    atr_avg = sum(valid_atrs[-30:]) / len(valid_atrs[-30:]) if valid_atrs else 0.0
    atr_ratio = (atr_now / atr_avg) if atr_avg > 0 else 1.0

    stoch_low = min(lows[-14:])
    stoch_high = max(highs[-14:])
    stoch_k = ((closes[-1] - stoch_low) / (stoch_high - stoch_low) * 100.0) if stoch_high > stoch_low else 50.0
    roc = ((closes[-1] / closes[-10] - 1.0) * 100.0) if closes[-10] else 0.0

    bull_f, bear_f = find_fractals(candles, 2)
    support20 = min(lows[-20:])
    resistance20 = max(highs[-20:])
    momentum_pct = ((closes[-1] - closes[-6]) / closes[-6] * 100.0) if closes[-6] else 0.0

    return {
        "ema9": float(e9[-1]),
        "ema21": float(e21[-1]),
        "ema50": float(e50[-1]),
        "sma20": bb_mid,
        "rsi14": float(rsi_s[-1]) if rsi_s[-1] is not None else 50.0,
        "macd": float(macd_l[-1]) if macd_l[-1] is not None else 0.0,
        "macd_signal": float(macd_sig[-1]) if macd_sig[-1] is not None else 0.0,
        "macd_histogram": float(macd_h[-1]) if macd_h[-1] is not None else 0.0,
        "bollinger_middle": bb_mid,
        "bollinger_upper": bb_up,
        "bollinger_lower": bb_lo,
        "bollinger_bandwidth_pct": bb_bw,
        "atr14": atr_now,
        "atr_ratio": atr_ratio,
        "adx14": adx,
        "plus_di": plus_di,
        "minus_di": minus_di,
        "slope15": slope,
        "momentum_pct": momentum_pct,
        "stochastic_k": stoch_k,
        "roc": roc,
        "support20": support20,
        "resistance20": resistance20,
        "candle_range": highs[-1] - lows[-1],
        "last_fractal_support": bull_f[-1][1] if bull_f else support20,
        "last_fractal_resistance": bear_f[-1][1] if bear_f else resistance20,
        "series": {
            "ema9": e9,
            "ema21": e21,
            "ema50": e50,
            "rsi14": rsi_s,
            "macd": macd_l,
            "macd_signal": macd_sig,
        },
    }


def _vote(key: str, name: str, side: str | None, reason: str, weight: float, enabled: bool = True, strength: float = 1.0) -> dict[str, Any]:
    return {
        "id": key,
        "strategy": name,
        "side": side if (enabled and side in ("CALL", "PUT")) else "NONE",
        "reason": reason if enabled else "Disabled by configuration.",
        "weight": weight if enabled else 0.0,
        "enabled": enabled,
        "strength": round(max(0.0, min(1.0, strength)), 3) if enabled and side in ("CALL", "PUT") else 0.0,
    }


def evaluate_all_strategies(
    candles: list[dict[str, Any]],
    ind: dict[str, Any] | None = None,
    configs: dict[str, dict[str, Any]] | None = None,
    candles_1m: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Run all 11 modular strategies and return (indicators, votes)."""
    if ind is None:
        ind = compute_indicators(candles)
    cfgs = merge_configs(configs)
    closes = [float(c["close"]) for c in candles]
    opens = [float(c["open"]) for c in candles]
    highs = [float(c["high"]) for c in candles]
    lows = [float(c["low"]) for c in candles]
    last = closes[-1]
    prev = closes[-2]
    atr = ind["atr14"] if ind["atr14"] > 0 else max(highs[-1] - lows[-1], 1e-6)
    votes: list[dict[str, Any]] = []

    # 1. EMA 9/21/50 Trend
    c = cfgs["ema_trend"]
    ef = ema_last(closes, int(c["params"]["fast"]))
    em = ema_last(closes, int(c["params"]["mid"]))
    es = ema_last(closes, int(c["params"]["slow"]))
    ema_side = "CALL" if ef > em > es else "PUT" if ef < em < es else None
    ema_reason = f"EMA {c['params']['fast']}/{c['params']['mid']}/{c['params']['slow']} " + (
        "bullish stack" if ema_side == "CALL" else "bearish stack" if ema_side == "PUT" else "mixed/crossing"
    )
    votes.append(_vote("ema_trend", c["name"], ema_side, ema_reason, c["weight"], c["enabled"]))

    # 2. RSI 14 Momentum
    c = cfgs["rsi_momentum"]
    rsi_val = float(rsi_series(closes, int(c["params"]["period"]))[-1] or 50.0)
    bull_lvl = float(c["params"]["bull_level"])
    bear_lvl = float(c["params"]["bear_level"])
    ob = float(c["params"]["overbought"])
    os_lvl = float(c["params"]["oversold"])
    if rsi_val >= ob:
        r_side, r_reason = "PUT", f"RSI={rsi_val:.1f} overbought exhaustion (≥{ob:.0f})"
    elif rsi_val <= os_lvl:
        r_side, r_reason = "CALL", f"RSI={rsi_val:.1f} oversold rebound (≤{os_lvl:.0f})"
    elif rsi_val > bull_lvl:
        r_side, r_reason = "CALL", f"RSI={rsi_val:.1f} bullish momentum (>{bull_lvl:.0f})"
    elif rsi_val < bear_lvl:
        r_side, r_reason = "PUT", f"RSI={rsi_val:.1f} bearish momentum (<{bear_lvl:.0f})"
    else:
        r_side, r_reason = None, f"RSI={rsi_val:.1f} neutral zone ({bear_lvl:.0f}–{bull_lvl:.0f})"
    votes.append(_vote("rsi_momentum", c["name"], r_side, r_reason, c["weight"], c["enabled"]))

    # 3. MACD Momentum
    c = cfgs["macd_momentum"]
    ml, ms, mh = macd_series(closes, int(c["params"]["fast"]), int(c["params"]["slow"]), int(c["params"]["signal"]))
    m_now, ms_now, mh_now = ml[-1], ms[-1], mh[-1]
    mh_prev = mh[-2] if len(mh) >= 2 else None
    if m_now is not None and ms_now is not None and mh_now is not None:
        if m_now > ms_now and (mh_prev is None or mh_now >= mh_prev):
            m_side, m_reason = "CALL", f"MACD above signal, expanding histogram ({mh_now:.6g})"
        elif m_now < ms_now and (mh_prev is None or mh_now <= mh_prev):
            m_side, m_reason = "PUT", f"MACD below signal, falling histogram ({mh_now:.6g})"
        elif m_now > ms_now:
            m_side, m_reason = "CALL", "MACD line above signal line"
        elif m_now < ms_now:
            m_side, m_reason = "PUT", "MACD line below signal line"
        else:
            m_side, m_reason = None, "MACD flat on signal line"
    else:
        m_side, m_reason = None, "Insufficient bars for MACD"
    votes.append(_vote("macd_momentum", c["name"], m_side, m_reason, c["weight"], c["enabled"]))

    # 4. Bollinger Bands
    c = cfgs["bollinger_bands"]
    bb_mid, bb_up, bb_lo, bb_bw = bollinger_last(closes, int(c["params"]["period"]), float(c["params"]["stddev"]))
    touch_pct = float(c["params"]["band_touch_pct"])
    span = max(bb_up - bb_lo, 1e-9)
    pos = (last - bb_lo) / span
    if pos <= touch_pct:
        b_side, b_reason = "CALL", f"Price near lower Bollinger Band ({pos*100:.0f}% position)"
    elif pos >= 1.0 - touch_pct:
        b_side, b_reason = "PUT", f"Price near upper Bollinger Band ({pos*100:.0f}% position)"
    elif last > bb_mid and prev <= bb_mid:
        b_side, b_reason = "CALL", "Crossed above Bollinger midline"
    elif last < bb_mid and prev >= bb_mid:
        b_side, b_reason = "PUT", "Crossed below Bollinger midline"
    else:
        b_side, b_reason = None, f"Inside Bollinger Bands (pos {pos*100:.0f}%, BW {bb_bw:.2f}%)"
    votes.append(_vote("bollinger_bands", c["name"], b_side, b_reason, c["weight"], c["enabled"]))

    # 5. Support & Resistance
    c = cfgs["support_resistance"]
    lb = min(int(c["params"]["lookback"]), len(candles) - 1)
    zone = float(c["params"]["zone_atr_mult"]) * atr
    sup = min(lows[-lb - 1:-1])
    res = max(highs[-lb - 1:-1])
    if abs(lows[-1] - sup) <= zone and closes[-1] > opens[-1]:
        sr_side, sr_reason = "CALL", f"Bullish rejection off support ({sup:.6g})"
    elif abs(highs[-1] - res) <= zone and closes[-1] < opens[-1]:
        sr_side, sr_reason = "PUT", f"Bearish rejection off resistance ({res:.6g})"
    elif last > res:
        sr_side, sr_reason = "CALL", f"Cleared resistance zone ({res:.6g})"
    elif last < sup:
        sr_side, sr_reason = "PUT", f"Broke below support zone ({sup:.6g})"
    else:
        sr_side, sr_reason = None, f"Between S/R ({sup:.6g} – {res:.6g})"
    votes.append(_vote("support_resistance", c["name"], sr_side, sr_reason, c["weight"], c["enabled"]))

    # 6. Bill Williams Fractal Analysis
    c = cfgs["fractal_analysis"]
    fw = int(c["params"]["window"])
    bull_f, bear_f = find_fractals(candles, fw)
    last_sup_f = bull_f[-1][1] if bull_f else None
    last_res_f = bear_f[-1][1] if bear_f else None
    if last_res_f is not None and last > last_res_f:
        f_side, f_reason = "CALL", f"Bullish break above fractal high ({last_res_f:.6g})"
    elif last_sup_f is not None and last < last_sup_f:
        f_side, f_reason = "PUT", f"Bearish break below fractal low ({last_sup_f:.6g})"
    elif len(bull_f) >= 2 and bull_f[-1][1] > bull_f[-2][1] and last > bull_f[-1][1]:
        f_side, f_reason = "CALL", "Higher fractal lows (bullish structure)"
    elif len(bear_f) >= 2 and bear_f[-1][1] < bear_f[-2][1] and last < bear_f[-1][1]:
        f_side, f_reason = "PUT", "Lower fractal highs (bearish structure)"
    else:
        f_side, f_reason = None, "No confirmed fractal breakout"
    votes.append(_vote("fractal_analysis", c["name"], f_side, f_reason, c["weight"], c["enabled"]))

    # 7. Price Action (Engulfing, Pin Bar, Directional Momentum)
    c = cfgs["price_action"]
    wick_ratio = float(c["params"]["wick_ratio"])
    body = last - opens[-1]
    prev_body = prev - opens[-2]
    abs_body = abs(body)
    c_range = max(highs[-1] - lows[-1], 1e-9)
    upper_wick = highs[-1] - max(last, opens[-1])
    lower_wick = min(last, opens[-1]) - lows[-1]
    bull_engulf = prev_body < 0 and body > 0 and last >= opens[-2] and opens[-1] <= prev
    bear_engulf = prev_body > 0 and body < 0 and last <= opens[-2] and opens[-1] >= prev
    hammer = lower_wick >= max(abs_body, c_range * 0.1) * wick_ratio and upper_wick <= c_range * 0.25
    shooting_star = upper_wick >= max(abs_body, c_range * 0.1) * wick_ratio and lower_wick <= c_range * 0.25
    if bull_engulf:
        pa_side, pa_reason = "CALL", "Bullish engulfing candle pattern"
    elif bear_engulf:
        pa_side, pa_reason = "PUT", "Bearish engulfing candle pattern"
    elif hammer:
        pa_side, pa_reason = "CALL", "Bullish pin bar / hammer rejection"
    elif shooting_star:
        pa_side, pa_reason = "PUT", "Bearish pin bar / shooting star rejection"
    elif body > 0 and abs_body / c_range >= float(c["params"]["body_min_frac"]) and last > ind["ema9"]:
        pa_side, pa_reason = "CALL", "Bullish candle closing above EMA 9"
    elif body < 0 and abs_body / c_range >= float(c["params"]["body_min_frac"]) and last < ind["ema9"]:
        pa_side, pa_reason = "PUT", "Bearish candle closing below EMA 9"
    else:
        pa_side, pa_reason = None, "Indecision / doji price action"
    votes.append(_vote("price_action", c["name"], pa_side, pa_reason, c["weight"], c["enabled"]))

    # 8. Breakout & Retest
    c = cfgs["breakout_retest"]
    lb = min(int(c["params"]["lookback"]), len(candles) - 3)
    tol = float(c["params"]["retest_tolerance_atr"]) * atr
    level_hi = max(highs[-lb - 2:-2])
    level_lo = min(lows[-lb - 2:-2])
    if prev > level_hi and abs(lows[-1] - level_hi) <= tol and last >= level_hi:
        br_side, br_reason = "CALL", f"Bullish breakout & retest held at {level_hi:.6g}"
    elif prev < level_lo and abs(highs[-1] - level_lo) <= tol and last <= level_lo:
        br_side, br_reason = "PUT", f"Bearish breakdown & retest rejected at {level_lo:.6g}"
    elif last > level_hi and prev <= level_hi:
        br_side, br_reason = "CALL", f"Fresh {lb}-bar high breakout ({level_hi:.6g})"
    elif last < level_lo and prev >= level_lo:
        br_side, br_reason = "PUT", f"Fresh {lb}-bar low breakdown ({level_lo:.6g})"
    else:
        br_side, br_reason = None, f"No breakout/retest ({level_lo:.6g}–{level_hi:.6g})"
    votes.append(_vote("breakout_retest", c["name"], br_side, br_reason, c["weight"], c["enabled"]))

    # 9. Trend Detection (ADX + DI + Slope)
    c = cfgs["trend_detection"]
    adx_val, pdi, mdi = adx_di_last(candles, int(c["params"]["adx_period"]))
    adx_min = float(c["params"]["adx_min"])
    slope_lb = min(int(c["params"]["slope_lookback"]), len(closes))
    slope = linear_regression_slope(closes[-slope_lb:])
    if adx_val >= adx_min and pdi > mdi and slope > 0:
        t_side, t_reason = "CALL", f"Strong uptrend (ADX={adx_val:.1f}, +DI>{mdi:.1f}, positive slope)"
    elif adx_val >= adx_min and mdi > pdi and slope < 0:
        t_side, t_reason = "PUT", f"Strong downtrend (ADX={adx_val:.1f}, -DI>{pdi:.1f}, negative slope)"
    else:
        t_side, t_reason = None, f"Weak/ranging trend (ADX={adx_val:.1f}, threshold {adx_min:.0f})"
    votes.append(_vote("trend_detection", c["name"], t_side, t_reason, c["weight"], c["enabled"]))

    # 10. Volatility Analysis (ATR)
    c = cfgs["volatility_analysis"]
    impulse = float(c["params"]["min_impulse_atr"]) * atr
    spike_mult = float(c["params"]["spike_mult"])
    atr_ratio = ind["atr_ratio"]
    if atr_ratio > spike_mult:
        v_side, v_reason = None, f"Abnormal volatility spike ({atr_ratio:.2f}x avg ATR) — stay cautious"
    elif atr > 0 and body > impulse:
        v_side, v_reason = "CALL", f"Controlled bullish ATR impulse ({atr_ratio:.2f}x avg)"
    elif atr > 0 and body < -impulse:
        v_side, v_reason = "PUT", f"Controlled bearish ATR impulse ({atr_ratio:.2f}x avg)"
    else:
        v_side, v_reason = None, f"Low ATR impulse ({atr_ratio:.2f}x avg)"
    votes.append(_vote("volatility_analysis", c["name"], v_side, v_reason, c["weight"], c["enabled"]))

    # 11. Multi-Timeframe Confirmation
    c = cfgs["multi_timeframe"]
    source_1m = candles_1m if candles_1m is not None else candles
    tfs = [normalize_timeframe(t) for t in c["params"].get("timeframes", ["M5", "M15"])]
    fast_p = int(c["params"]["fast"])
    slow_p = int(c["params"]["slow"])
    tf_votes: list[str] = []
    tf_notes: list[str] = []
    for tf in tfs:
        res = resample_candles(source_1m, tf)
        if len(res) < slow_p:
            tf_notes.append(f"{tf}:N/A({len(res)}/{slow_p})")
            continue
        r_closes = [float(x["close"]) for x in res]
        fe = ema_last(r_closes, fast_p)
        se = ema_last(r_closes, slow_p)
        if fe > se:
            tf_votes.append("CALL")
            tf_notes.append(f"{tf}:BULL")
        elif fe < se:
            tf_votes.append("PUT")
            tf_notes.append(f"{tf}:BEAR")
        else:
            tf_notes.append(f"{tf}:FLAT")
    if tf_votes and all(v == "CALL" for v in tf_votes):
        mtf_side = "CALL"
    elif tf_votes and all(v == "PUT" for v in tf_votes):
        mtf_side = "PUT"
    else:
        mtf_side = None
    mtf_reason = "MTF: " + ", ".join(tf_notes) if tf_notes else "MTF: insufficient history"
    votes.append(_vote("multi_timeframe", c["name"], mtf_side, mtf_reason, c["weight"], c["enabled"]))

    return ind, votes


def consensus_decision(
    candles: list[dict[str, Any]],
    configs: dict[str, dict[str, Any]] | None = None,
    candles_1m: list[dict[str, Any]] | None = None,
    news_blocked: bool = False,
    min_confidence: float = 65.0,
    min_confirmations: int = 3,
    timeframe: str = "M1",
    expiry_seconds: int = 60,
) -> dict[str, Any]:
    """Produce a weighted multi-strategy consensus CALL / PUT / WAIT decision."""
    if len(candles) < 50:
        return {
            "signal": "WAIT",
            "reason": f"Need at least 50 completed {normalize_timeframe(timeframe)} candles (have {len(candles)}).",
            "data_status": "UNAVAILABLE",
            "confidence": 0.0,
            "indicators": {},
            "votes": [],
            "timeframe": normalize_timeframe(timeframe),
            "expiry_seconds": expiry_seconds,
            "call_weight": 0.0,
            "put_weight": 0.0,
            "confirmations": 0,
        }
    ind, votes = evaluate_all_strategies(candles, configs=configs, candles_1m=candles_1m)
    # Strip large chart series array for callers that only need scalar snapshot
    scalar_ind = {k: (round(v, 8) if isinstance(v, float) and math.isfinite(v) else v) for k, v in ind.items() if k != "series"}

    active_votes = [v for v in votes if v["enabled"] and v["side"] in ("CALL", "PUT")]
    call_w = sum(v["weight"] for v in active_votes if v["side"] == "CALL")
    put_w = sum(v["weight"] for v in active_votes if v["side"] == "PUT")
    total_w = call_w + put_w

    side = "CALL" if call_w > put_w else "PUT" if put_w > call_w else "WAIT"
    confidence = (max(call_w, put_w) / total_w * 100.0) if total_w > 0 else 0.0
    confirmations = sum(1 for v in active_votes if v["side"] == side) if side in ("CALL", "PUT") else 0

    if news_blocked:
        side = "WAIT"
        reason = "High-impact news blackout is active."
    elif side == "WAIT":
        reason = "Strategy votes are tied or neutral."
    elif confirmations < min_confirmations:
        side = "WAIT"
        reason = f"Only {confirmations} strategy confirmations (minimum {min_confirmations} required)."
    elif confidence < min_confidence:
        side = "WAIT"
        reason = f"Weighted confidence {confidence:.1f}% is below threshold {min_confidence:.1f}%."
    else:
        reason = f"{confirmations}/{len(active_votes)} active voting strategies confirm {side} ({confidence:.1f}%)."

    return {
        "signal": side,
        "reason": reason,
        "data_status": "VALIDATED",
        "confidence": round(confidence, 2),
        "indicators": scalar_ind,
        "votes": votes,
        "timeframe": normalize_timeframe(timeframe),
        "expiry_seconds": expiry_seconds,
        "call_weight": round(call_w, 3),
        "put_weight": round(put_w, 3),
        "confirmations": confirmations,
        "total_strategies": len(votes),
        "active_strategies": sum(1 for v in votes if v["enabled"]),
    }
