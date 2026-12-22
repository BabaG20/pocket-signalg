"""Out-of-sample backtesting and walk-forward validation engine for PocketSignalG.

Never fabricates prices. Evaluates strictly forward (no look-ahead):
signal computed from candles[:i+1], outcome resolved against candles[i+1].
"""
from __future__ import annotations
import math
from typing import Any

from strategies import consensus_decision, merge_configs


def _metrics_from_trades(trades: list[dict[str, Any]], payout_pct: float = 82.0) -> dict[str, Any]:
    wins = sum(1 for t in trades if t["outcome"] == "WIN")
    losses = sum(1 for t in trades if t["outcome"] == "LOSS")
    draws = sum(1 for t in trades if t["outcome"] == "DRAW")
    total = len(trades)
    win_payout = payout_pct / 100.0
    equity = 0.0
    peak = 0.0
    max_dd = 0.0
    gross_profit = 0.0
    gross_loss = 0.0
    returns: list[float] = []
    curve: list[dict[str, Any]] = []
    for t in trades:
        if t["outcome"] == "WIN":
            pnl = win_payout
            gross_profit += pnl
        elif t["outcome"] == "LOSS":
            pnl = -1.0
            gross_loss += 1.0
        else:
            pnl = 0.0
        equity += pnl
        peak = max(peak, equity)
        max_dd = max(max_dd, peak - equity)
        returns.append(pnl)
        curve.append({"time": t["time"], "equity": round(equity, 4)})
    wr = round(wins / total * 100.0, 2) if total else None
    expectancy = round(equity / total, 4) if total else 0.0
    profit_factor = round(gross_profit / gross_loss, 3) if gross_loss > 0 else (None if gross_profit == 0 else 999.0)
    if total >= 2:
        mean_r = sum(returns) / total
        var_r = sum((r - mean_r) ** 2 for r in returns) / (total - 1)
        sd_r = math.sqrt(var_r)
        sharpe = round(mean_r / sd_r, 3) if sd_r > 0 else 0.0
    else:
        sharpe = 0.0
    return {
        "total": total,
        "wins": wins,
        "losses": losses,
        "draws": draws,
        "win_rate": wr,
        "expectancy": expectancy,
        "profit_factor": profit_factor,
        "net_units": round(equity, 4),
        "gross_profit_units": round(gross_profit, 4),
        "gross_loss_units": round(gross_loss, 4),
        "max_drawdown": round(max_dd, 4),
        "sharpe_per_trade": sharpe,
        "payout_pct": payout_pct,
        "equity_curve": curve[-120:],
    }


def run_walk_forward_backtest(
    candles: list[dict[str, Any]],
    *,
    strategy_configs: dict[str, dict[str, Any]] | None = None,
    min_confidence: float = 65.0,
    min_confirmations: int = 3,
    payout_pct: float = 82.0,
    train_ratio: float = 0.6,
    data_source: str = "VERIFIED_HISTORY",
) -> dict[str, Any]:
    """Run chronological out-of-sample split + full walk-forward validation."""
    if len(candles) < 52:
        raise ValueError("At least 52 candles are required for walk-forward backtesting.")
    cfgs = merge_configs(strategy_configs)
    all_trades: list[dict[str, Any]] = []
    start_idx = 50
    for i in range(start_idx, len(candles) - 1):
        sample = candles[: i + 1]
        decision = consensus_decision(
            sample,
            configs=cfgs,
            candles_1m=sample,
            min_confidence=min_confidence,
            min_confirmations=min_confirmations,
        )
        if decision["signal"] not in ("CALL", "PUT"):
            continue
        entry = float(candles[i]["close"])
        exit_p = float(candles[i + 1]["close"])
        if exit_p == entry:
            outcome = "DRAW"
        elif (decision["signal"] == "CALL" and exit_p > entry) or (decision["signal"] == "PUT" and exit_p < entry):
            outcome = "WIN"
        else:
            outcome = "LOSS"
        all_trades.append({
            "index": i,
            "time": float(candles[i]["close_time"]),
            "signal": decision["signal"],
            "confidence": decision["confidence"],
            "entry": entry,
            "exit": exit_p,
            "outcome": outcome,
        })

    split_bar = int(len(candles) * train_ratio)
    in_sample_trades = [t for t in all_trades if t["index"] < split_bar]
    out_sample_trades = [t for t in all_trades if t["index"] >= split_bar]

    full_metrics = _metrics_from_trades(all_trades, payout_pct=payout_pct)
    in_metrics = _metrics_from_trades(in_sample_trades, payout_pct=payout_pct)
    out_metrics = _metrics_from_trades(out_sample_trades, payout_pct=payout_pct)

    return {
        **full_metrics,
        "data_source": data_source,
        "candles_tested": len(candles),
        "in_sample": in_metrics,
        "out_of_sample": out_metrics,
        "details": all_trades[-200:],
    }
