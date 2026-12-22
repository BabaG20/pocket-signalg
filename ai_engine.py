"""AI Trading Intelligence layer for PocketSignalG.

Performs quantitative market regime detection, strategy agreement scoring,
opportunity ranking, accept/reject explanations, historical evaluation, and
advisory parameter recommendations.

STRICT HONESTY: Never invents prices, candles, win rates, or performance data.
If market data is incomplete or stale, refuses to trade with score 0.
"""
from __future__ import annotations
from typing import Any


def classify_regime(indicators: dict[str, Any]) -> tuple[str, str]:
    """Classify market condition into deterministic regimes."""
    if not indicators:
        return "INSUFFICIENT_DATA", "Insufficient validated candle data to determine regime."
    adx = float(indicators.get("adx14") or 0.0)
    atr_ratio = float(indicators.get("atr_ratio") or 1.0)
    pdi = float(indicators.get("plus_di") or 0.0)
    mdi = float(indicators.get("minus_di") or 0.0)
    ema9 = float(indicators.get("ema9") or 0.0)
    ema21 = float(indicators.get("ema21") or 0.0)
    ema50 = float(indicators.get("ema50") or 0.0)

    if atr_ratio >= 2.6:
        return "ABNORMAL_VOLATILITY", f"Abnormal volatility spike detected ({atr_ratio:.2f}x average ATR)."
    if atr_ratio >= 1.65:
        return "HIGH_VOLATILITY", f"Elevated volatility ({atr_ratio:.2f}x average ATR); tighten risk."
    if adx >= 22.0 and ema9 > ema21 > ema50 and pdi >= mdi:
        return "TRENDING_BULLISH", f"Clean bullish trend (ADX {adx:.1f}, EMAs aligned up)."
    if adx >= 22.0 and ema9 < ema21 < ema50 and mdi >= pdi:
        return "TRENDING_BEARISH", f"Clean bearish trend (ADX {adx:.1f}, EMAs aligned down)."
    if adx >= 18.0:
        direction = "bullish" if pdi >= mdi else "bearish"
        return f"DEVELOPING_{direction.upper()}", f"Developing {direction} move (ADX {adx:.1f})."
    return "RANGING", f"Sideways/ranging market (ADX {adx:.1f}); breakout confirmation weaker."


def evaluate_ai_analysis(
    consensus: dict[str, Any],
    historical_perf: dict[str, Any] | None = None,
    feed_age_seconds: float | None = None,
    max_feed_age: float = 100.0,
) -> dict[str, Any]:
    """Produce a structured AI decision score and human-readable explanation."""
    if consensus.get("data_status") != "VALIDATED" or not consensus.get("indicators"):
        return {
            "recommendation": "WAIT",
            "ai_confidence": 0.0,
            "opportunity_score": 0.0,
            "regime": "INSUFFICIENT_DATA",
            "regime_detail": "No complete, validated candle history available.",
            "trend": "Unavailable",
            "momentum": "Unavailable",
            "rsi": None,
            "macd": None,
            "volatility": "Unavailable",
            "agreement_pct": 0.0,
            "accepted": False,
            "explanation": consensus.get("reason", "Data incomplete or unavailable. Trading paused."),
            "factors": ["Feed unavailable or < 50 validated candles."],
            "provider": "PocketSignalG Quantitative AI",
        }

    if feed_age_seconds is not None and feed_age_seconds > max_feed_age:
        return {
            "recommendation": "WAIT",
            "ai_confidence": 0.0,
            "opportunity_score": 0.0,
            "regime": "STALE_DATA",
            "regime_detail": f"Latest candle is {feed_age_seconds:.0f}s old (limit {max_feed_age:.0f}s).",
            "trend": "Blocked (Stale)",
            "momentum": "Blocked (Stale)",
            "rsi": round(float(consensus["indicators"].get("rsi14", 0.0)), 2),
            "macd": round(float(consensus["indicators"].get("macd", 0.0)), 6),
            "volatility": "Blocked (Stale)",
            "agreement_pct": 0.0,
            "accepted": False,
            "explanation": f"Market data is stale ({feed_age_seconds:.0f}s old). AI blocks all entries until fresh candles arrive.",
            "factors": ["Stale feed safety gate triggered."],
            "provider": "PocketSignalG Quantitative AI",
        }

    ind = consensus["indicators"]
    votes = consensus.get("votes", [])
    regime, regime_detail = classify_regime(ind)
    raw_side = consensus.get("signal", "WAIT")
    raw_conf = float(consensus.get("confidence", 0.0))

    active_voting = [v for v in votes if v.get("enabled") and v.get("side") in ("CALL", "PUT")]
    call_cnt = sum(1 for v in active_voting if v["side"] == "CALL")
    put_cnt = sum(1 for v in active_voting if v["side"] == "PUT")
    total_voting = len(active_voting)
    agreement_pct = (max(call_cnt, put_cnt) / total_voting * 100.0) if total_voting else 0.0

    # Score adjustments based on regime alignment & data quality
    score = raw_conf
    factors: list[str] = [regime_detail]

    if regime == "ABNORMAL_VOLATILITY":
        score *= 0.45
        factors.append("Heavy confidence penalty applied due to abnormal volatility spike.")
    elif regime == "HIGH_VOLATILITY":
        score *= 0.85
        factors.append("Moderate confidence haircut for elevated volatility.")
    elif regime == "RANGING":
        score *= 0.88
        factors.append("Ranging market detected — trend strategies penalized.")

    if raw_side == "CALL" and regime == "TRENDING_BULLISH":
        score = min(100.0, score * 1.08)
        factors.append("Signal aligns with bullish trend regime (+8% conviction).")
    elif raw_side == "PUT" and regime == "TRENDING_BEARISH":
        score = min(100.0, score * 1.08)
        factors.append("Signal aligns with bearish trend regime (+8% conviction).")
    elif raw_side == "CALL" and regime == "TRENDING_BEARISH":
        score *= 0.72
        factors.append("Counter-trend CALL against bearish regime (-28% conviction).")
    elif raw_side == "PUT" and regime == "TRENDING_BULLISH":
        score *= 0.72
        factors.append("Counter-trend PUT against bullish regime (-28% conviction).")

    if call_cnt > 0 and put_cnt > 0:
        conflict_ratio = min(call_cnt, put_cnt) / max(call_cnt, put_cnt)
        if conflict_ratio >= 0.6:
            factors.append(f"Notable strategy conflict: {call_cnt} CALL vs {put_cnt} PUT.")

    # Optional historical win-rate context (only when real recorded trades exist)
    if historical_perf and int(historical_perf.get("total", 0)) >= 20:
        wr = historical_perf.get("win_rate")
        if wr is not None:
            factors.append(f"Observed historical win rate: {wr:.1f}% across {historical_perf['total']} completed records.")

    score = round(max(0.0, min(100.0, score)), 2)

    accepted = False
    recommendation = "WAIT"
    if regime == "ABNORMAL_VOLATILITY":
        explanation = f"REJECTED: {regime_detail} Waiting for volatility normalization."
    elif raw_side not in ("CALL", "PUT"):
        explanation = f"WAIT: {consensus.get('reason', 'Insufficient consensus.')}"
    elif score < 60.0:
        explanation = f"REJECTED ({raw_side}): AI score {score:.1f}% below minimum 60.0% safety bar. {regime_detail}"
    else:
        accepted = True
        recommendation = raw_side
        explanation = f"ACCEPTED {raw_side}: {score:.1f}% AI confidence ({max(call_cnt, put_cnt)}/{total_voting} voting strategies aligned). {regime_detail}"

    # Compact UI summary labels
    ema9, ema21, ema50 = float(ind["ema9"]), float(ind["ema21"]), float(ind["ema50"])
    if ema9 > ema21 > ema50:
        trend_label = "Strong Bullish"
    elif ema9 < ema21 < ema50:
        trend_label = "Strong Bearish"
    elif ema9 > ema21:
        trend_label = "Bullish Bias"
    elif ema9 < ema21:
        trend_label = "Bearish Bias"
    else:
        trend_label = "Neutral"

    mom_pct = float(ind.get("momentum_pct", 0.0))
    rsi_val = float(ind.get("rsi14", 50.0))
    if mom_pct > 0.03 and rsi_val > 52:
        mom_label = f"Bullish ({mom_pct:+.3f}%)"
    elif mom_pct < -0.03 and rsi_val < 48:
        mom_label = f"Bearish ({mom_pct:+.3f}%)"
    else:
        mom_label = f"Flat ({mom_pct:+.3f}%)"

    atr_ratio = float(ind.get("atr_ratio", 1.0))
    if atr_ratio >= 2.6:
        vol_label = f"Extreme ({atr_ratio:.2f}x)"
    elif atr_ratio >= 1.5:
        vol_label = f"High ({atr_ratio:.2f}x)"
    elif atr_ratio <= 0.7:
        vol_label = f"Low ({atr_ratio:.2f}x)"
    else:
        vol_label = f"Normal ({atr_ratio:.2f}x)"

    macd_val = float(ind.get("macd", 0.0))
    macd_sig = float(ind.get("macd_signal", 0.0))
    macd_label = f"{'Bullish' if macd_val > macd_sig else 'Bearish' if macd_val < macd_sig else 'Flat'} ({macd_val - macd_sig:+.5f})"

    return {
        "recommendation": recommendation,
        "ai_confidence": score,
        "opportunity_score": score,
        "regime": regime,
        "regime_detail": regime_detail,
        "trend": trend_label,
        "momentum": mom_label,
        "rsi": round(rsi_val, 2),
        "macd": round(macd_val, 6),
        "macd_label": macd_label,
        "volatility": vol_label,
        "agreement_pct": round(agreement_pct, 1),
        "call_votes": call_cnt,
        "put_votes": put_cnt,
        "accepted": accepted,
        "explanation": explanation,
        "factors": factors,
        "provider": "PocketSignalG Quantitative AI",
    }


def recommend_parameter_adjustments(backtest_summary: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Generate advisory-only strategy adjustment suggestions from measured backtest stats."""
    recs: list[dict[str, Any]] = []
    if not backtest_summary or int(backtest_summary.get("total", 0)) < 20:
        return [{
            "priority": "INFO",
            "parameter": "sample_size",
            "suggestion": "Collect at least 20–200 completed validated trades or backtest samples before adjusting parameters.",
            "evidence": f"Current sample size: {int((backtest_summary or {}).get('total', 0))}.",
        }]
    wr = float(backtest_summary.get("win_rate") or 0.0)
    dd = float(backtest_summary.get("max_drawdown") or 0.0)
    exp = float(backtest_summary.get("expectancy") or 0.0)
    total = int(backtest_summary.get("total", 0))
    if wr < 54.0:
        recs.append({
            "priority": "HIGH",
            "parameter": "min_confidence",
            "suggestion": "Raise consensus min_confidence threshold from 65% to 72%–75% and require >= 4 confirmations.",
            "evidence": f"Measured win rate {wr:.2f}% over {total} trades is below typical 80%-payout breakeven (~55.6%).",
        })
    if exp < 0.0:
        recs.append({
            "priority": "HIGH",
            "parameter": "multi_timeframe",
            "suggestion": "Increase multi_timeframe weight and skip entries during RANGING or HIGH_VOLATILITY regimes.",
            "evidence": f"Measured expectancy is negative ({exp:+.4f} per unit staked).",
        })
    if dd >= 6.0:
        recs.append({
            "priority": "MEDIUM",
            "parameter": "risk_per_trade",
            "suggestion": "Lower max_risk_pct to 1.0% and enforce a 120s cooldown after any loss.",
            "evidence": f"Observed max drawdown reached {dd:.2f} units.",
        })
    if not recs:
        recs.append({
            "priority": "OK",
            "parameter": "current_config",
            "suggestion": "Maintain current parameters and continue out-of-sample DEMO validation (target >= 200 trades).",
            "evidence": f"Win rate {wr:.2f}%, expectancy {exp:+.4f} over {total} trades.",
        })
    return recs
