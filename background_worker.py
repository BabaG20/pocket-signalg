"""Background trading & reconciliation worker for PocketSignalG.

Runs safely in a daemon thread inside the backend server:
  - Reconciles expired OPEN trades against observed validated candles.
  - Resolves expired signals.
  - When auto_trading is ON (and not emergency-stopped):
      * Evaluates the selected instrument on fresh validated candles only.
      * Checks risk limits (halts automatically on stale data or limit breach).
      * Places a DEMO trade (or gated LIVE trade) only when AI accepts the signal.
  - Dispatches pending notifications if external webhooks are configured.
"""
from __future__ import annotations
import threading
import time
import traceback

import platform_core as core
import execution_engine as exec_eng
from notifications import dispatch_telegram, dispatch_push_webhook


class TradingWorker:
    def __init__(self, interval_seconds: float = 10.0) -> None:
        self.interval_seconds = max(2.0, interval_seconds)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.last_tick_at: float | None = None
        self.last_error: str | None = None
        self.ticks: int = 0

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="pocketsignalg-worker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3.0)

    def status(self) -> dict:
        return {
            "running": bool(self._thread and self._thread.is_alive()),
            "ticks": self.ticks,
            "last_tick_at": self.last_tick_at,
            "last_error": self.last_error,
            "interval_seconds": self.interval_seconds,
        }

    def tick_once(self) -> None:
        self.ticks += 1
        self.last_tick_at = time.time()
        # 1. Reconcile expired signals & trades
        core.resolve_expired_signals()
        exec_eng.reconcile_expired_trades()

        # 2. Check auto-trading state
        state = core.get_trading_state()
        if state["auto_trading"] and not state["emergency_stopped"]:
            symbol = state.get("selected_symbol") or "EURUSD"
            tf = state.get("selected_timeframe") or "M1"
            analysis = core.analyse_symbol(symbol, timeframe=tf)
            ai = analysis.get("ai", {})
            if analysis.get("data_status") != "VALIDATED":
                risk_cfg = core.get_risk_config()
                core.update_trading_state(auto_trading=0, halt_reason=analysis.get("reason") or "Market data became stale or unavailable.")
                core.audit(None, "AUTO_HALT", f"Stale/missing feed on {symbol}: {analysis.get('reason')}")
                core.enqueue_notification(None, "mobile", "Auto-Trading Paused", f"Feed unavailable for {symbol} (limit {risk_cfg.get('max_feed_age_sec')}s).")
            elif ai.get("accepted") and ai.get("recommendation") in ("CALL", "PUT"):
                exec_eng.place_trade(
                    symbol=symbol,
                    direction=ai["recommendation"],
                    amount=float(state["trade_amount"]),
                    expiry_seconds=int(state["expiry_seconds"]),
                    mode=state["mode"],
                    source="AUTO",
                    confidence=float(ai.get("ai_confidence", 0.0)),
                    ai_reason=ai.get("explanation", ""),
                )

        # 3. Best-effort external notification delivery
        with core.db() as con:
            rows = con.execute("SELECT id, channel, title, body FROM notifications WHERE status='PENDING' LIMIT 5").fetchall()
        for row in rows:
            if row["channel"] == "telegram":
                ok, _ = dispatch_telegram(row["title"], row["body"])
                if ok:
                    with core.db() as con:
                        con.execute("UPDATE notifications SET status='SENT', sent_at=? WHERE id=?", (time.time(), row["id"]))
            elif row["channel"] == "mobile":
                ok, _ = dispatch_push_webhook(row["title"], row["body"])
                if ok:
                    with core.db() as con:
                        con.execute("UPDATE notifications SET status='SENT', sent_at=? WHERE id=?", (time.time(), row["id"]))

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick_once()
                self.last_error = None
            except Exception as exc:
                self.last_error = f"{type(exc).__name__}: {exc}"
                print("[Worker Error]", traceback.format_exc(), flush=True)
            self._stop.wait(self.interval_seconds)
