"""Automated 200-trade DEMO execution & validation harness.

IMPORTANT HONESTY NOTICE:
  - Uses deterministic synthetic TEST-FIXTURE OHLC candles inside a temporary
    isolated SQLite DB (never modifies the user's live DB).
  - Purpose: verify execution lifecycle, duplicate guards, reconciliation,
    drawdown/expectancy calculations, latency, and risk controls across >= 200
    trades. Results are NOT live Pocket Option profitability claims.
"""
from __future__ import annotations
import json
import math
import tempfile
import time
from pathlib import Path

import platform_core as core
import execution_engine as exec_eng
from strategies import consensus_decision
from backtest_engine import run_walk_forward_backtest


def generate_fixture_stream(n: int = 360) -> list[dict]:
    rows = []
    p = 1.0850
    base_t = 1_800_000_000.0
    for i in range(n):
        wave = 0.00022 * math.sin(i * 0.28) + 0.00010 * math.cos(i * 0.71)
        drift = 0.00004 if (i % 120) < 70 else -0.00003
        op = p
        cl = round(max(0.5, op + wave + drift), 6)
        hi = round(max(op, cl) + 0.00009, 6)
        lo = round(min(op, cl) - 0.00008, 6)
        ct = base_t + i * 60.0
        rows.append({
            "symbol": "EURUSD", "timeframe": "1m", "open_time": ct - 60.0,
            "close_time": ct, "open": op, "high": hi, "low": lo, "close": cl,
            "volume": 120.0 + (i % 20), "complete": True,
        })
        p = cl
    return rows


def run_validation(target_trades: int = 200) -> dict:
    orig_db = core.DB_PATH
    with tempfile.TemporaryDirectory() as td:
        core.DB_PATH = Path(td) / "demo_validation_200.sqlite3"
        core.init_db()
        # Relax daily/consecutive limits inside isolated test DB only to complete full 200-trade stress validation
        core.update_risk_config({
            "max_trades_per_day": 500,
            "max_consecutive_losses": 50,
            "max_daily_loss": 5000.0,
            "max_drawdown_pct": 50.0,
            "cooldown_after_loss_sec": 0,
            "max_risk_pct": 5.0,
        })

        candles = generate_fixture_stream(target_trades + 80)
        latencies = []
        executed = 0
        settled_total = 0

        for idx in range(55, len(candles) - 1):
            if executed >= target_trades:
                break
            sample = candles[: idx + 1]
            decision = consensus_decision(sample, candles_1m=sample, min_confidence=52.0, min_confirmations=1)
            direction = decision["signal"] if decision["signal"] in ("CALL", "PUT") else ("CALL" if sample[-1]["close"] >= sample[-1]["open"] else "PUT")
            now_t = float(candles[idx]["close_time"])
            res = exec_eng.place_trade(
                symbol="EURUSD",
                direction=direction,
                amount=10.0,
                expiry_seconds=60,
                mode="DEMO",
                source="VALIDATION_HARNESS",
                idempotency_key=f"val-{idx}",
                payout_pct=82.0,
                confidence=decision["confidence"],
                ai_reason="Isolated 200-trade DEMO stress validation (test-fixture data).",
                override_price=float(candles[idx]["close"]),
                override_age=2.0,
                now=now_t,
                data_source_label="TEST_FIXTURE_ONLY",
            )
            if res["ok"]:
                executed += 1
                latencies.append(res["trade"]["latency_ms"])
                tid = res["trade"]["id"]
                exit_price = float(candles[idx + 1]["close"])
                settled = exec_eng.reconcile_expired_trades(now=now_t + 61.0, override_exit_prices={tid: exit_price})
                settled_total += len(settled)

        metrics = core.compute_risk_metrics("DEMO", now=float(candles[-1]["close_time"]))
        state = core.get_trading_state()
        wf = run_walk_forward_backtest(candles, min_confidence=60.0, min_confirmations=2, payout_pct=82.0, data_source="TEST_FIXTURE_ONLY")
        core.DB_PATH = orig_db

        latencies.sort()
        p50 = latencies[len(latencies) // 2] if latencies else 0.0
        p95 = latencies[int(len(latencies) * 0.95)] if latencies else 0.0

        return {
            "data_source": "TEST_FIXTURE_ONLY (NOT LIVE BROKER DATA)",
            "executed_demo_trades": executed,
            "reconciled_demo_trades": settled_total,
            "ending_demo_balance": state["demo_balance"],
            "starting_demo_balance": state["demo_starting_balance"],
            "win_rate_pct": metrics["win_rate"],
            "wins": metrics["wins"],
            "losses": metrics["losses"],
            "draws": metrics["draws"],
            "expectancy_usd": metrics["expectancy"],
            "total_profit_usd": metrics["total_profit"],
            "total_loss_usd": metrics["total_loss"],
            "net_result_usd": metrics["net_result"],
            "max_drawdown_pct": metrics["drawdown_pct"],
            "latency_ms_avg": round(sum(latencies) / len(latencies), 3) if latencies else 0.0,
            "latency_ms_p50": round(p50, 3),
            "latency_ms_p95": round(p95, 3),
            "walk_forward_summary": {
                "total": wf["total"],
                "win_rate": wf["win_rate"],
                "expectancy": wf["expectancy"],
                "profit_factor": wf["profit_factor"],
                "max_drawdown": wf["max_drawdown"],
                "in_sample_wr": wf["in_sample"]["win_rate"],
                "out_of_sample_wr": wf["out_of_sample"]["win_rate"],
            },
        }


if __name__ == "__main__":
    report = run_validation(200)
    print(json.dumps(report, indent=2))
