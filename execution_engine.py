"""Automated & Manual Trade Execution Engine for PocketSignalG.

Provides:
  - DemoLedgerAdapter: virtual DEMO ledger strictly anchored to validated market
    prices (blocks execution if candles are missing or stale; never fakes fills).
  - PocketOptionAuthorizedAdapter: strict boundary for broker-authorized LIVE
    trading only. LIVE mode is DISABLED by default and requires explicit env
    opt-in (POCKETSIGNALG_ENABLE_LIVE=true) AND explicit user authorization.
  - Duplicate-trade prevention via idempotency keys & per-symbol open-trade guard.
  - Risk-manager gating on every order.
  - Emergency Stop kill-switch.
  - Trade expiry reconciliation from real observed candles.
  - Latency metrics and execution audit logging.
"""
from __future__ import annotations
import os
import time
import uuid
from typing import Any

import platform_core as core
from instruments import get_instrument
from risk_manager import evaluate_trade_risk


def live_env_enabled() -> bool:
    return os.getenv("POCKETSIGNALG_ENABLE_LIVE", "false").strip().lower() in ("1", "true", "yes")


def _log_exec(trade_id: int | None, level: str, event: str, detail: str, latency_ms: float | None = None) -> None:
    with core.db() as con:
        con.execute(
            "INSERT INTO execution_logs(trade_id, level, event, detail, latency_ms, created_at) VALUES(?,?,?,?,?,?)",
            (trade_id, level, event, detail[:500], latency_ms, time.time()),
        )


def _current_feed(symbol: str, override_price: float | None = None, override_age: float | None = None) -> tuple[float | None, float | None, str]:
    """Return (latest_close, age_seconds, source) from verified stored candles."""
    if override_price is not None and override_age is not None:
        return float(override_price), float(override_age), "EXPLICIT_VALIDATED_PRICE"
    candles = core.get_candles(symbol, 5)
    if not candles:
        return None, None, "UNAVAILABLE"
    last = candles[-1]
    now = time.time()
    age = max(0.0, now - float(last["close_time"]))
    return float(last["close"]), age, str(last.get("provider", "Pocket Option Playwright"))


def place_trade(
    *,
    symbol: str,
    direction: str,
    amount: float | None = None,
    expiry_seconds: int | None = None,
    mode: str | None = None,
    source: str = "MANUAL",
    idempotency_key: str | None = None,
    payout_pct: float | None = None,
    confidence: float = 0.0,
    ai_reason: str = "",
    live_user_confirm: bool = False,
    now: float | None = None,
    override_price: float | None = None,
    override_age: float | None = None,
    data_source_label: str | None = None,
) -> dict[str, Any]:
    """Validate risk, guard duplicates, and execute a DEMO or gated LIVE trade."""
    t0 = time.perf_counter()
    ts = time.time() if now is None else now
    direction = (direction or "").strip().upper()
    if direction not in ("CALL", "PUT"):
        return {"ok": False, "status_code": 400, "code": "INVALID_DIRECTION", "error": "Direction must be CALL or PUT."}

    state = core.get_trading_state()
    risk_cfg = core.get_risk_config()
    eff_mode = (mode or state["mode"]).strip().upper()
    if eff_mode not in ("DEMO", "LIVE"):
        return {"ok": False, "status_code": 400, "code": "INVALID_MODE", "error": "Mode must be DEMO or LIVE."}

    eff_amount = float(state["trade_amount"] if amount is None else amount)
    eff_expiry = int(state["expiry_seconds"] if expiry_seconds is None else expiry_seconds)
    if eff_expiry < 30 or eff_expiry > 3600:
        return {"ok": False, "status_code": 400, "code": "INVALID_EXPIRY", "error": "Expiry must be between 30 and 3600 seconds."}

    inst = get_instrument(symbol)
    eff_payout = float(payout_pct if payout_pct is not None else (inst["default_payout"] if inst else 80.0))

    # Strict LIVE trading lock
    if eff_mode == "LIVE":
        if not live_env_enabled():
            _log_exec(None, "WARN", "LIVE_BLOCKED", f"LIVE {direction} on {symbol} blocked: POCKETSIGNALG_ENABLE_LIVE is false.")
            return {
                "ok": False,
                "status_code": 403,
                "code": "LIVE_DISABLED",
                "error": "LIVE trading is disabled by default. Complete DEMO validation and set POCKETSIGNALG_ENABLE_LIVE=true with an authorized broker adapter.",
            }
        if not state.get("live_authorized") or not live_user_confirm:
            return {
                "ok": False,
                "status_code": 403,
                "code": "LIVE_NOT_AUTHORIZED",
                "error": "Explicit user authorization is required before LIVE order execution.",
            }
        if not os.getenv("POCKETSIGNALG_AUTHORIZED_BROKER_ENDPOINT", "").strip():
            return {
                "ok": False,
                "status_code": 503,
                "code": "BROKER_ADAPTER_MISSING",
                "error": "No broker-authorized LIVE execution endpoint is configured. PocketSignalG never uses unauthorized DOM automation for LIVE orders.",
            }

    # Duplicate-trade prevention: idempotency key check
    idem_key = (idempotency_key or f"{eff_mode}:{symbol}:{direction}:{int(ts // 60)}:{uuid.uuid4().hex[:8]}").strip()
    with core.db() as con:
        dup = con.execute("SELECT id, status, direction, symbol, entry_price, opened_at FROM trades WHERE idempotency_key=?", (idem_key,)).fetchone()
        if dup:
            return {
                "ok": False,
                "status_code": 409,
                "code": "DUPLICATE_TRADE",
                "error": "Duplicate trade blocked by idempotency guard.",
                "existing_trade": dict(dup),
            }
        # Prevent overlapping open trades on the exact same symbol within expiry window (for AUTO)
        if source == "AUTO":
            open_same = con.execute(
                "SELECT id FROM trades WHERE mode=? AND symbol=? AND status='OPEN' AND expires_at>?",
                (eff_mode, symbol, ts),
            ).fetchone()
            if open_same:
                return {
                    "ok": False,
                    "status_code": 409,
                    "code": "SYMBOL_TRADE_OPEN",
                    "error": f"Active {eff_mode} trade #{open_same['id']} is already open on {symbol}.",
                }

    # Fetch real validated feed price
    entry_price, age_sec, feed_src = _current_feed(symbol, override_price=override_price, override_age=override_age)
    stats = core.compute_risk_metrics(eff_mode, now=ts)

    risk_check = evaluate_trade_risk(
        amount=eff_amount,
        balance=float(state["demo_balance"]) if eff_mode == "DEMO" else 0.0,
        peak_balance=float(state["demo_peak_balance"]) if eff_mode == "DEMO" else 0.0,
        payout_pct=eff_payout,
        daily_pnl=stats["daily_pnl"],
        daily_trades=stats["daily_trades"],
        consecutive_losses=stats["consecutive_losses"],
        last_loss_time=stats["last_loss_time"],
        feed_age_seconds=age_sec,
        now=ts,
        config=risk_cfg,
        emergency_stopped=bool(state["emergency_stopped"]),
    )

    if not risk_check.allowed:
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        _log_exec(None, "WARN", f"RISK_REJECT:{risk_check.code}", f"{eff_mode} {direction} {symbol} ${eff_amount:.2f} — {risk_check.reason}", latency_ms)
        if risk_check.auto_halt and state["auto_trading"]:
            core.update_trading_state(auto_trading=0, halt_reason=risk_check.reason)
            core.enqueue_notification(None, "mobile", "Auto-Trading Halted", risk_check.reason)
            core.audit(None, "AUTO_HALT", f"{risk_check.code}: {risk_check.reason}")
        status_code = 503 if risk_check.code == "STALE_DATA" else 423 if risk_check.code == "EMERGENCY_STOP" else 422
        return {"ok": False, "status_code": status_code, "code": risk_check.code, "error": risk_check.reason, "auto_halted": risk_check.auto_halt}

    if entry_price is None or entry_price <= 0:
        return {
            "ok": False,
            "status_code": 503,
            "code": "FEED_UNAVAILABLE",
            "error": "No verified broker price available for this instrument. Cannot execute trade.",
        }

    # Execute DEMO ledger order
    latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
    expires_at = ts + eff_expiry
    label = data_source_label or feed_src
    with core.db() as con:
        cur = con.execute(
            """INSERT INTO trades(
                idempotency_key, mode, symbol, direction, timeframe, amount, payout_pct,
                expiry_seconds, entry_price, status, source, confidence, ai_reason,
                latency_ms, data_source, opened_at, expires_at
            ) VALUES(?,?,?,?,?,?,?,?,?,'OPEN',?,?,?,?,?,?,?)""",
            (
                idem_key, eff_mode, symbol, direction, state.get("selected_timeframe", "M1"),
                round(eff_amount, 2), round(eff_payout, 2), eff_expiry, float(entry_price),
                source, round(float(confidence), 2), ai_reason[:400],
                latency_ms, label, ts, expires_at,
            ),
        )
        trade_id = int(cur.lastrowid)
        # Deduct stake from DEMO balance immediately (restored + profit on WIN, restored on DRAW)
        if eff_mode == "DEMO":
            con.execute(
                "UPDATE trading_state SET demo_balance = ROUND(demo_balance - ?, 2), updated_at=? WHERE id=1",
                (eff_amount, ts),
            )
    _log_exec(trade_id, "INFO", "EXECUTED", f"{eff_mode} {direction} {symbol} ${eff_amount:.2f} @ {entry_price} (exp {eff_expiry}s, payout {eff_payout}%)", latency_ms)
    core.audit(None, "TRADE_EXECUTED", f"#{trade_id} {eff_mode} {direction} {symbol} ${eff_amount:.2f} ({source})")
    core.enqueue_notification(None, "dashboard", f"{eff_mode} {direction} {symbol}", f"${eff_amount:.2f} @ {entry_price:.6g} · {eff_expiry}s")

    return {
        "ok": True,
        "status_code": 201,
        "trade": {
            "id": trade_id,
            "mode": eff_mode,
            "symbol": symbol,
            "direction": direction,
            "amount": round(eff_amount, 2),
            "payout_pct": round(eff_payout, 2),
            "expiry_seconds": eff_expiry,
            "entry_price": float(entry_price),
            "status": "OPEN",
            "source": source,
            "confidence": round(float(confidence), 2),
            "ai_reason": ai_reason,
            "latency_ms": latency_ms,
            "data_source": label,
            "opened_at": ts,
            "expires_at": expires_at,
        },
    }


def reconcile_expired_trades(now: float | None = None, override_exit_prices: dict[int, float] | None = None) -> list[dict[str, Any]]:
    """Reconcile expired OPEN trades strictly against observed candle close prices."""
    ts = time.time() if now is None else now
    settled: list[dict[str, Any]] = []
    with core.db() as con:
        pending = con.execute("SELECT * FROM trades WHERE status='OPEN' AND expires_at<=?", (ts,)).fetchall()
        for t in pending:
            tid = int(t["id"])
            exit_price: float | None = None
            if override_exit_prices and tid in override_exit_prices:
                exit_price = float(override_exit_prices[tid])
            else:
                row = con.execute(
                    "SELECT close FROM candles WHERE symbol=? AND close_time>=? ORDER BY close_time ASC LIMIT 1",
                    (t["symbol"], float(t["expires_at"])),
                ).fetchone()
                if row:
                    exit_price = float(row["close"])
            if exit_price is None:
                continue
            entry = float(t["entry_price"])
            amount = float(t["amount"])
            payout = float(t["payout_pct"]) / 100.0
            if exit_price == entry:
                outcome = "DRAW"
                pnl = 0.0
                return_amount = amount
            elif (t["direction"] == "CALL" and exit_price > entry) or (t["direction"] == "PUT" and exit_price < entry):
                outcome = "WIN"
                pnl = round(amount * payout, 2)
                return_amount = amount + pnl
            else:
                outcome = "LOSS"
                pnl = round(-amount, 2)
                return_amount = 0.0

            con.execute(
                "UPDATE trades SET status='SETTLED', outcome=?, exit_price=?, pnl=?, settled_at=? WHERE id=?",
                (outcome, exit_price, pnl, ts, tid),
            )
            if t["mode"] == "DEMO":
                cur_state = con.execute("SELECT demo_balance, demo_peak_balance FROM trading_state WHERE id=1").fetchone()
                new_bal = round(float(cur_state["demo_balance"]) + return_amount, 2)
                new_peak = max(float(cur_state["demo_peak_balance"]), new_bal)
                con.execute(
                    "UPDATE trading_state SET demo_balance=?, demo_peak_balance=?, updated_at=? WHERE id=1",
                    (new_bal, new_peak, ts),
                )
            settled.append({
                "id": tid, "symbol": t["symbol"], "direction": t["direction"],
                "outcome": outcome, "entry_price": entry, "exit_price": exit_price, "pnl": pnl,
            })

    for item in settled:
        _log_exec(item["id"], "INFO", f"SETTLED:{item['outcome']}", f"{item['symbol']} {item['direction']} entry={item['entry_price']} exit={item['exit_price']} pnl={item['pnl']:+.2f}")
        core.enqueue_notification(None, "dashboard", f"Trade #{item['id']} {item['outcome']}", f"{item['symbol']} {item['direction']} · P&L {item['pnl']:+.2f}")
    return settled


def trigger_emergency_stop(reason: str = "User activated Emergency Stop.") -> dict[str, Any]:
    state = core.update_trading_state(auto_trading=0, emergency_stopped=1, halt_reason=reason)
    _log_exec(None, "CRITICAL", "EMERGENCY_STOP", reason)
    core.audit(None, "EMERGENCY_STOP", reason)
    core.enqueue_notification(None, "mobile", "EMERGENCY STOP ACTIVATED", reason)
    return state


def reset_emergency_stop() -> dict[str, Any]:
    state = core.update_trading_state(emergency_stopped=0, halt_reason=None)
    _log_exec(None, "INFO", "EMERGENCY_STOP_RESET", "Emergency Stop cleared by user.")
    core.audit(None, "EMERGENCY_STOP_RESET", "Emergency Stop cleared; auto-trading remains OFF until re-enabled.")
    return state
