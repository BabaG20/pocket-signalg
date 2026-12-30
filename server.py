"""PocketSignalG HTTP API & background trading worker.

Features:
  - Login-free dashboard access (no auth screens required on desktop/APK).
  - Independent backend security: optional POCKETSIGNALG_API_KEY bearer token
    for remote/cloud deployment, loopback + X-Bridge-Key guard for candle ingest,
    and encrypted credential vault (secrets never exposed to clients or APK).
  - Real-time Server-Sent Events (/api/stream) and full trading/risk/AI REST API.
  - LIVE execution disabled by default (POCKETSIGNALG_ENABLE_LIVE=false).
"""
from __future__ import annotations
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs
import hmac
import json
import mimetypes
import os
import re
import time

from local_config import load_local_env, bridge_key, read_bridge_state, set_selected_symbol, selected_symbol
load_local_env()

import platform_core as core
import execution_engine as exec_eng
from background_worker import TradingWorker
from instruments import ALL_INSTRUMENTS, market_type_for, display_name_for
from timeframe_resampler import CANONICAL_TIMEFRAMES, normalize_timeframe
from backtest_engine import run_walk_forward_backtest
from ai_engine import recommend_parameter_adjustments
from credential_vault import list_secret_names, store_secret, delete_secret
from pocketoption_ws import PocketOptionWSManager

HOST = os.environ.get("POCKETSIGNALG_HOST", "127.0.0.1")
PORT = int(os.environ.get("POCKETSIGNALG_PORT", "8765"))
API_KEY = os.environ.get("POCKETSIGNALG_API_KEY", "").strip()
ROOT = Path(__file__).resolve().parent

core.init_db()
bridge_key()
worker = TradingWorker(interval_seconds=float(os.environ.get("POCKETSIGNALG_WORKER_INTERVAL", "10")))
ws_manager = PocketOptionWSManager()


def valid_symbol(value: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9_./-]{3,24}", value or ""))


def _safe_cors_origin(origin: str) -> str:
    allowed = os.environ.get("POCKETSIGNALG_CORS_ORIGINS", "*").strip()
    if allowed == "*":
        return "*"
    origins = [x.strip() for x in allowed.split(",") if x.strip()]
    return origin if origin in origins else ""


class Handler(BaseHTTPRequestHandler):
    def _add_security_headers(self, content_type: str | None = None, length: int | None = None):
        if content_type:
            self.send_header("Content-Type", content_type)
        if length is not None:
            self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        origin = _safe_cors_origin(self.headers.get("Origin", ""))
        if origin:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-API-Key, X-Bridge-Key, Idempotency-Key")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS")

    def send_json(self, status: int, payload: dict):
        body = json.dumps(payload, default=str).encode("utf-8")
        self.send_response(status)
        self._add_security_headers("application/json; charset=utf-8", len(body))
        self.end_headers()
        self.wfile.write(body)

    def body(self) -> dict:
        length = min(int(self.headers.get("Content-Length", "0") or 0), 2_000_000)
        return json.loads(self.rfile.read(length) or b"{}")

    def _api_authorized(self) -> bool:
        """If POCKETSIGNALG_API_KEY is configured, require matching header for API mutations."""
        if not API_KEY:
            return True
        auth = self.headers.get("Authorization", "")
        supplied = auth[7:].strip() if auth.startswith("Bearer ") else self.headers.get("X-API-Key", "").strip()
        return bool(supplied) and hmac.compare_digest(supplied, API_KEY)

    def _require_api_auth(self) -> bool:
        if not self._api_authorized():
            self.send_json(401, {"error": "Valid API key required (Authorization: Bearer <key> or X-API-Key)."})
            return False
        return True

    def do_OPTIONS(self):
        self.send_response(204)
        self._add_security_headers()
        self.end_headers()

    def static(self, path: str):
        name = "index.html" if path in ("", "/") else path.lstrip("/")
        allowed = {"index.html", "styles.css", "app.js", "manifest.json"}
        if name not in allowed:
            return self.send_json(404, {"error": "Not found"})
        file_path = ROOT / name
        if not file_path.exists():
            return self.send_json(404, {"error": "Not found"})
        data = file_path.read_bytes()
        ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
        if name == "manifest.json":
            ctype = "application/manifest+json; charset=utf-8"
        self.send_response(200)
        self._add_security_headers(ctype, len(data))
        self.end_headers()
        self.wfile.write(data)

    def _sse_stream(self):
        self.send_response(200)
        self._add_security_headers("text/event-stream; charset=utf-8")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        try:
            for _ in range(12):  # 60s window before clean reconnect
                snap = core.dashboard_summary()
                snap["bridge"] = read_bridge_state()
                snap["ws"] = ws_manager.status()
                snap["worker"] = worker.status()
                line = f"event: snapshot\ndata: {json.dumps(snap, default=str)}\n\n".encode("utf-8")
                self.wfile.write(line)
                self.wfile.flush()
                time.sleep(5)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass

    def do_GET(self):
        p = urlparse(self.path)
        q = parse_qs(p.query)

        if p.path == "/api/stream":
            return self._sse_stream()

        if p.path == "/api/health":
            bridge = read_bridge_state()
            ws_st = ws_manager.status()
            state = core.get_trading_state()
            chosen = selected_symbol() or state.get("selected_symbol") or "EURUSD"
            latest = core.get_candles(chosen, 1)
            now = time.time()
            feed_age = max(0.0, now - float(latest[-1]["close_time"])) if latest else None
            live = bool(feed_age is not None and feed_age <= float(core.get_risk_config()["max_feed_age_sec"]))
            self.send_json(200, {
                "app": "PocketSignalG",
                "version": "2.1.0",
                "timeframe": state.get("selected_timeframe", "M1"),
                "supported_timeframes": list(CANONICAL_TIMEFRAMES),
                "expiry_seconds": int(state["expiry_seconds"]),
                "market_scope": "REAL_AND_OTC",
                "primary_connection": "POCKET_OPTION_SSID_WS",
                "execution_mode": state["mode"],
                "live_env_enabled": exec_eng.live_env_enabled(),
                "live_data_available": live,
                "feed_age_seconds": round(feed_age, 1) if feed_age is not None else None,
                "ws_state": ws_st["state"],
                "ssid_configured": ws_st["ssid_configured"],
                "auth_expired": ws_st["auth_expired"],
                "verified_against_chart": ws_st["verified_against_chart"],
                "bridge_state": bridge.get("state", "NOT_STARTED"),
                "bridge_last_event": bridge.get("last_event_at"),
                "bridge_last_capture": bridge.get("last_capture"),
                "emergency_stopped": state["emergency_stopped"],
                "auto_trading": state["auto_trading"],
                "api_key_enabled": bool(API_KEY),
                "worker": worker.status(),
                "message": "Primary feed is encrypted server-side Pocket Option SSID WebSocket. LIVE trading remains locked until feed accuracy is verified against the Pocket Option chart.",
                "modules": {
                    "ssid_websocket": ws_st["state"],
                    "playwright_bridge": bridge.get("state", "NOT_STARTED"),
                    "market_data": "LIVE_VALIDATED_CANDLES" if live else "WAITING_FOR_VERIFIED_CANDLES",
                    "chart_verification": "VERIFIED" if ws_st["verified_against_chart"] else "UNVERIFIED",
                    "multi_strategy": "11_STRATEGIES_ACTIVE",
                    "ai_engine": "ACTIVE_QUANTITATIVE_ENGINE",
                    "risk_manager": "9_CONTROLS_ACTIVE",
                    "execution_engine": "LIVE_READY" if (exec_eng.live_env_enabled() and state["live_authorized"] and ws_st["verified_against_chart"]) else "DEMO_ONLY_LIVE_LOCKED",
                    "backtesting": "WALK_FORWARD_READY",
                    "background_worker": "RUNNING" if worker.status()["running"] else "STOPPED",
                    "credential_vault": "FERNET_ENCRYPTED_READY",
                    "notifications": "QUEUE_ACTIVE",
                    "client_login": "REMOVED_DIRECT_DASHBOARD",
                },
            })
            return

        if p.path == "/api/ws/status":
            return self.send_json(200, ws_manager.status())

        if p.path == "/api/dashboard":
            state = core.get_trading_state()
            symbol = q.get("symbol", [state.get("selected_symbol") or selected_symbol() or "EURUSD"])[0]
            tf = normalize_timeframe(q.get("timeframe", [state.get("selected_timeframe", "M1")])[0])
            core.resolve_expired_signals()
            exec_eng.reconcile_expired_trades()
            summary = core.dashboard_summary()
            chart = core.get_chart_payload(symbol, tf, limit=90)
            analysis = core.analyse_symbol(symbol, tf)
            bridge = read_bridge_state()
            ws_st = ws_manager.status()
            self.send_json(200, {
                "summary": summary,
                "ws": ws_st,
                "bridge": {**bridge, "selected_symbol": selected_symbol() or symbol},
                "chart": chart,
                "analysis": analysis,
                "risk_config": core.get_risk_config(),
                "worker": worker.status(),
                "server_time": time.time(),
            })
            return

        if p.path == "/api/instruments":
            self.send_json(200, {"items": ALL_INSTRUMENTS, "timeframes": list(CANONICAL_TIMEFRAMES)})
            return

        if p.path == "/api/bridge/status":
            self.send_json(200, {**read_bridge_state(), "selected_symbol": selected_symbol()})
            return

        if p.path == "/api/signal":
            symbol = q.get("symbol", [core.get_trading_state().get("selected_symbol") or ""])[0]
            tf = normalize_timeframe(q.get("timeframe", ["M1"])[0])
            result = core.analyse_symbol(symbol, tf)
            if result.get("data_status") != "VALIDATED":
                return self.send_json(503, result)
            if result["signal"] in ("CALL", "PUT"):
                candles = core.get_candles(symbol, 1)
                entry = float(candles[-1]["close"]) if candles else None
                result["signal_id"] = core.record_signal(None, symbol, result, entry)
            return self.send_json(200, result)

        if p.path == "/api/ai/analysis":
            symbol = q.get("symbol", [core.get_trading_state().get("selected_symbol") or "EURUSD"])[0]
            tf = normalize_timeframe(q.get("timeframe", [core.get_trading_state().get("selected_timeframe", "M1")])[0])
            analysis = core.analyse_symbol(symbol, tf)
            with core.db() as con:
                bt_row = con.execute("SELECT total,wins,losses,draws,win_rate,max_drawdown FROM backtests WHERE symbol=? ORDER BY created_at DESC LIMIT 1", (symbol,)).fetchone()
            bt_summary = dict(bt_row) if bt_row else None
            self.send_json(200, {
                "symbol": symbol,
                "timeframe": tf,
                "data_status": analysis.get("data_status"),
                "ai": analysis.get("ai", {}),
                "recommendations": recommend_parameter_adjustments(bt_summary),
                "backtest_reference": bt_summary,
            })
            return

        if p.path == "/api/summary":
            return self.send_json(200, core.dashboard_summary())

        if p.path == "/api/controls":
            return self.send_json(200, core.get_trading_state())

        if p.path == "/api/risk":
            mode = q.get("mode", [core.get_trading_state()["mode"]])[0].upper()
            return self.send_json(200, {"config": core.get_risk_config(), "metrics": core.compute_risk_metrics(mode)})

        if p.path == "/api/candles":
            symbol = q.get("symbol", [core.get_trading_state().get("selected_symbol") or "EURUSD"])[0]
            tf = normalize_timeframe(q.get("timeframe", ["M1"])[0])
            limit = int(q.get("limit", ["120"])[0] or 120)
            return self.send_json(200, core.get_chart_payload(symbol, tf, limit=limit))

        if p.path == "/api/trades":
            exec_eng.reconcile_expired_trades()
            mode = q.get("mode", [""])[0].upper()
            limit = min(max(int(q.get("limit", ["200"])[0] or 200), 1), 500)
            with core.db() as con:
                if mode in ("DEMO", "LIVE"):
                    rows = con.execute("SELECT * FROM trades WHERE mode=? ORDER BY opened_at DESC LIMIT ?", (mode, limit)).fetchall()
                else:
                    rows = con.execute("SELECT * FROM trades ORDER BY opened_at DESC LIMIT ?", (limit,)).fetchall()
            return self.send_json(200, {"items": [dict(r) for r in rows]})

        if p.path == "/api/history":
            core.resolve_expired_signals()
            with core.db() as con:
                rows = con.execute(
                    "SELECT id,symbol,direction,timeframe,expiry_seconds,entry_price,confidence,status,outcome,created_at,resolved_at "
                    "FROM signals ORDER BY created_at DESC LIMIT 200"
                ).fetchall()
            return self.send_json(200, {"items": [dict(r) for r in rows]})

        if p.path == "/api/performance":
            core.resolve_expired_signals()
            exec_eng.reconcile_expired_trades()
            mode = core.get_trading_state()["mode"]
            return self.send_json(200, {
                **core.performance(),
                "trade_metrics": core.compute_risk_metrics(mode),
            })

        if p.path == "/api/scanner":
            now = time.time()
            max_age = float(core.get_risk_config()["max_feed_age_sec"])
            items = []
            for inst in ALL_INSTRUMENTS:
                symbol = inst["symbol"]
                candles = core.get_candles(symbol, 500)
                last_candle = candles[-1]["close_time"] if candles else None
                age = max(0.0, now - float(last_candle)) if last_candle is not None else None
                fresh = bool(age is not None and age <= max_age)
                item = {
                    "symbol": symbol,
                    "display_name": inst["display_name"],
                    "market_type": inst["market_type"],
                    "default_payout": inst["default_payout"],
                    "enabled": True,
                    "candle_count": len(candles),
                    "last_candle": last_candle,
                    "feed_age_seconds": round(age, 1) if age is not None else None,
                    "feed_fresh": fresh,
                    "scan_status": "WAITING_FOR_BROKER_DATA",
                    "signal": "WAIT",
                    "confidence": 0.0,
                    "reason": "No fresh verified Pocket Option candles for this pair.",
                }
                if len(candles) >= 50 and fresh:
                    res = core.analyse_symbol(symbol, "M1", now=now)
                    if res.get("data_status") == "VALIDATED":
                        item.update({
                            "scan_status": "SCANNED_VALIDATED",
                            "signal": res["signal"],
                            "confidence": res.get("confidence", 0.0),
                            "ai_confidence": res.get("ai", {}).get("ai_confidence", 0.0),
                            "regime": res.get("ai", {}).get("regime"),
                            "reason": res["reason"],
                        })
                    else:
                        item.update({"scan_status": "DATA_REJECTED", "reason": res["reason"]})
                elif candles:
                    item.update({
                        "scan_status": "STALE_OR_INSUFFICIENT",
                        "reason": f"Have {len(candles)} candles (fresh={fresh}); need >= 50 fresh completed 1m bars.",
                    })
                items.append(item)
            self.send_json(200, {
                "items": items,
                "selected_symbol": selected_symbol() or core.get_trading_state().get("selected_symbol"),
                "total_pairs": len(items),
                "real_pairs": sum(x["market_type"] == "REAL" for x in items),
                "otc_pairs": sum(x["market_type"] == "OTC" for x in items),
                "validated_pairs": sum(x["scan_status"] == "SCANNED_VALIDATED" for x in items),
                "waiting_pairs": sum(x["scan_status"] != "SCANNED_VALIDATED" for x in items),
            })
            return

        if p.path == "/api/strategies":
            cfgs = core.get_strategy_configs()
            return self.send_json(200, {
                "strategies": [
                    {"id": k, **v} for k, v in cfgs.items()
                ],
                "configs": cfgs,
                "mode": "WEIGHTED_11_STRATEGY_CONSENSUS",
            })

        if p.path == "/api/backtests":
            with core.db() as con:
                rows = con.execute(
                    "SELECT id,symbol,strategy,total,wins,losses,draws,win_rate,max_drawdown,created_at "
                    "FROM backtests ORDER BY created_at DESC LIMIT 50"
                ).fetchall()
            return self.send_json(200, {"items": [dict(r) for r in rows]})

        if p.path == "/api/notifications":
            with core.db() as con:
                rows = con.execute(
                    "SELECT id,channel,title,body,status,created_at FROM notifications ORDER BY created_at DESC LIMIT 100"
                ).fetchall()
            return self.send_json(200, {"items": [dict(r) for r in rows]})

        if p.path == "/api/logs":
            with core.db() as con:
                rows = con.execute(
                    "SELECT id,trade_id,level,event,detail,latency_ms,created_at FROM execution_logs ORDER BY created_at DESC LIMIT 150"
                ).fetchall()
            return self.send_json(200, {"items": [dict(r) for r in rows]})

        if p.path == "/api/audit":
            with core.db() as con:
                rows = con.execute("SELECT id,action,detail,created_at FROM audit_log ORDER BY created_at DESC LIMIT 150").fetchall()
            return self.send_json(200, {"items": [dict(r) for r in rows]})

        if p.path == "/api/vault/status":
            return self.send_json(200, {"secrets": list_secret_names(), "encrypted": True})

        self.static(p.path)

    def do_POST(self):
        p = urlparse(self.path)
        try:
            data = self.body()
        except Exception:
            return self.send_json(400, {"error": "Invalid JSON body"})

        if p.path == "/api/bridge/ingest":
            if self.client_address[0] not in ("127.0.0.1", "::1"):
                return self.send_json(403, {"error": "Local bridge only."})
            expected = bridge_key()
            supplied = self.headers.get("X-Bridge-Key", "")
            if not hmac.compare_digest(supplied, expected):
                return self.send_json(403, {"error": "Bridge authentication failed."})
            symbol = str(data.get("symbol", "")).strip()
            selected = selected_symbol() or core.get_trading_state().get("selected_symbol")
            if not valid_symbol(symbol) or not selected or symbol.lower() != selected.lower():
                return self.send_json(409, {"error": "Broker symbol does not match the selected dashboard instrument."})
            try:
                count = core.save_candles(
                    symbol,
                    {"symbol": symbol, "timeframe": data.get("timeframe"), "candles": data.get("candles")},
                    "Pocket Option Playwright",
                )
                return self.send_json(202, {"accepted": count, "symbol": symbol, "status": "VALIDATED"})
            except Exception as exc:
                return self.send_json(422, {"error": str(exc)})

        if not self._require_api_auth():
            return

        if p.path == "/api/bridge/select":
            symbol = str(data.get("symbol", "")).strip()
            if not valid_symbol(symbol):
                return self.send_json(400, {"error": "Invalid instrument symbol."})
            set_selected_symbol(symbol)
            updates = {"selected_symbol": symbol}
            if data.get("timeframe"):
                updates["selected_timeframe"] = normalize_timeframe(str(data["timeframe"]))
            core.update_trading_state(**updates)
            ws_manager.subscribe(symbol)
            return self.send_json(200, {
                "status": "SELECTED",
                "symbol": symbol,
                "display_name": display_name_for(symbol),
                "market_type": market_type_for(symbol),
                "instruction": "Subscribed on SSID WebSocket (and Playwright bridge fallback). Keep Pocket Option chart at 1M to verify price accuracy.",
            })

        if p.path == "/api/ws/ssid":
            raw_ssid = str(data.get("ssid") or "").strip()
            ws_url = str(data.get("ws_url") or "").strip() or None
            connect_now = bool(data.get("connect", True))
            if not raw_ssid:
                return self.send_json(400, {"error": "SSID value is required."})
            try:
                status = ws_manager.configure_session(raw_ssid, ws_url=ws_url, connect_now=connect_now)
                return self.send_json(200, {"status": "STORED_ENCRYPTED", "ws": status})
            except Exception as exc:
                return self.send_json(400, {"error": str(exc)})

        if p.path == "/api/ws/connect":
            return self.send_json(200, {"ws": ws_manager.start()})

        if p.path == "/api/ws/disconnect":
            return self.send_json(200, {"ws": ws_manager.stop()})

        if p.path == "/api/ws/subscribe":
            symbol = str(data.get("symbol") or "").strip()
            if not valid_symbol(symbol):
                return self.send_json(400, {"error": "Invalid instrument symbol."})
            ws_manager.subscribe(symbol)
            return self.send_json(200, {"status": "SUBSCRIBED", "symbol": symbol, "ws": ws_manager.status()})

        if p.path == "/api/ws/verify-chart":
            symbol = str(data.get("symbol") or core.get_trading_state().get("selected_symbol") or "EURUSD").strip()
            try:
                chart_price = float(data.get("chart_price"))
                tolerance_pct = float(data.get("tolerance_pct", 0.25))
            except (TypeError, ValueError):
                return self.send_json(400, {"error": "Valid numeric chart_price is required."})
            report = ws_manager.verify_against_chart(symbol, chart_price, tolerance_pct=tolerance_pct)
            code = 200 if report.get("ok") else 422
            return self.send_json(code, {**report, "ws": ws_manager.status()})

        if p.path == "/api/controls":
            updates = {}
            try:
                if "mode" in data:
                    req_mode = str(data["mode"]).upper()
                    if req_mode == "LIVE" and not exec_eng.live_env_enabled():
                        return self.send_json(403, {
                            "error": "LIVE trading is locked by default. Set POCKETSIGNALG_ENABLE_LIVE=true on the backend after completing 200+ DEMO trades.",
                            "code": "LIVE_DISABLED",
                        })
                    if req_mode == "LIVE" and not ws_manager.status().get("verified_against_chart"):
                        return self.send_json(403, {
                            "error": "Verify incoming live data against the actual Pocket Option chart price before enabling LIVE mode.",
                            "code": "FEED_UNVERIFIED",
                        })
                    if req_mode == "LIVE" and not data.get("live_confirm"):
                        return self.send_json(403, {
                            "error": "Explicit user authorization confirmation required to enable LIVE mode.",
                            "code": "LIVE_CONFIRM_REQUIRED",
                        })
                    updates["mode"] = req_mode
                    updates["live_authorized"] = 1 if req_mode == "LIVE" else 0
                if "auto_trading" in data:
                    want_auto = bool(data["auto_trading"])
                    if want_auto and core.get_trading_state()["emergency_stopped"]:
                        return self.send_json(423, {"error": "Reset Emergency Stop before enabling Auto Trading."})
                    if want_auto and ws_manager.status().get("auth_expired"):
                        return self.send_json(401, {"error": "Pocket Option SSID session expired. Provide a fresh authorized session first."})
                    updates["auto_trading"] = want_auto
                    if want_auto:
                        updates["halt_reason"] = None
                if "trade_amount" in data:
                    amt = float(data["trade_amount"])
                    if amt < 0.5 or amt > 50_000:
                        return self.send_json(400, {"error": "Trade amount must be between $0.50 and $50,000."})
                    updates["trade_amount"] = round(amt, 2)
                if "expiry_seconds" in data:
                    exp = int(data["expiry_seconds"])
                    if exp < 30 or exp > 3600:
                        return self.send_json(400, {"error": "Expiry must be between 30 and 3600 seconds."})
                    updates["expiry_seconds"] = exp
                if "min_confidence" in data:
                    mc = float(data["min_confidence"])
                    if 50 <= mc <= 99:
                        updates["min_confidence"] = round(mc, 1)
                if "min_confirmations" in data:
                    mconf = int(data["min_confirmations"])
                    if 1 <= mconf <= 11:
                        updates["min_confirmations"] = mconf
                if "selected_timeframe" in data:
                    updates["selected_timeframe"] = normalize_timeframe(str(data["selected_timeframe"]))
                if "selected_symbol" in data and valid_symbol(str(data["selected_symbol"])):
                    sym = str(data["selected_symbol"]).strip()
                    updates["selected_symbol"] = sym
                    set_selected_symbol(sym)
                    ws_manager.subscribe(sym)
                state = core.update_trading_state(**updates)
                core.audit(None, "CONTROLS_UPDATED", json.dumps(updates))
                return self.send_json(200, state)
            except (TypeError, ValueError) as exc:
                return self.send_json(400, {"error": str(exc)})

        if p.path == "/api/trade":
            symbol = str(data.get("symbol") or core.get_trading_state().get("selected_symbol") or "EURUSD").strip()
            direction = str(data.get("direction") or "").strip().upper()
            idem = data.get("idempotency_key") or self.headers.get("Idempotency-Key")
            result = exec_eng.place_trade(
                symbol=symbol,
                direction=direction,
                amount=float(data["amount"]) if data.get("amount") is not None else None,
                expiry_seconds=int(data["expiry_seconds"]) if data.get("expiry_seconds") is not None else None,
                mode=data.get("mode"),
                source=str(data.get("source") or "MANUAL").upper(),
                idempotency_key=str(idem) if idem else None,
                payout_pct=float(data["payout_pct"]) if data.get("payout_pct") is not None else None,
                live_user_confirm=bool(data.get("live_confirm")),
            )
            code = int(result.pop("status_code", 200 if result.get("ok") else 400))
            return self.send_json(code, result)

        if p.path == "/api/emergency-stop":
            reason = str(data.get("reason") or "User activated Emergency Stop.")
            state = exec_eng.trigger_emergency_stop(reason)
            return self.send_json(200, {"status": "STOPPED", "state": state})

        if p.path == "/api/emergency-stop/reset":
            state = exec_eng.reset_emergency_stop()
            return self.send_json(200, {"status": "RESET", "state": state})

        if p.path == "/api/risk":
            updated = core.update_risk_config(data)
            return self.send_json(200, {"config": updated})

        if p.path == "/api/strategies":
            name = str(data.get("id") or data.get("name") or "").strip()
            if not name:
                return self.send_json(400, {"error": "Strategy id/name required."})
            try:
                updated = core.update_strategy_config(name, data)
                return self.send_json(200, {"id": name, **updated})
            except ValueError as exc:
                return self.send_json(400, {"error": str(exc)})

        if p.path == "/api/demo/reset":
            amount = float(data.get("balance", 10000.0))
            if amount < 100.0 or amount > 1_000_000.0:
                return self.send_json(400, {"error": "Demo balance must be between $100 and $1,000,000."})
            state = core.update_trading_state(
                demo_balance=round(amount, 2),
                demo_starting_balance=round(amount, 2),
                demo_peak_balance=round(amount, 2),
                emergency_stopped=0,
                auto_trading=0,
                halt_reason=None,
            )
            core.audit(None, "DEMO_BALANCE_RESET", f"Reset virtual DEMO ledger to ${amount:.2f}")
            return self.send_json(200, state)

        if p.path == "/api/backtest":
            symbol = str(data.get("symbol") or core.get_trading_state().get("selected_symbol") or "EURUSD")
            candles = core.get_candles(symbol, 2000)
            if len(candles) < 52:
                return self.send_json(422, {"error": "At least 52 stored, verified 1-minute candles are required."})
            payout = float(data.get("payout_pct", 82.0))
            state = core.get_trading_state()
            result = run_walk_forward_backtest(
                candles,
                strategy_configs=core.get_strategy_configs(),
                min_confidence=float(data.get("min_confidence", state["min_confidence"])),
                min_confirmations=int(data.get("min_confirmations", state["min_confirmations"])),
                payout_pct=payout,
            )
            with core.db() as con:
                con.execute(
                    "INSERT INTO backtests(user_id,symbol,strategy,total,wins,losses,draws,win_rate,max_drawdown,created_at,details_json) VALUES(NULL,?,?,?,?,?,?,?,?,?,?)",
                    (symbol, "multi_strategy_11", result["total"], result["wins"], result["losses"], result["draws"], result["win_rate"], result["max_drawdown"], time.time(), json.dumps(result["details"])),
                )
            return self.send_json(200, result)

        if p.path == "/api/vault/secret":
            # Server-side encrypted storage only; secret value is never returned
            name = str(data.get("name") or "").strip()
            value = data.get("value")
            if not name or value is None:
                return self.send_json(400, {"error": "name and value required."})
            store_secret(name, value)
            core.audit(None, "VAULT_SECRET_UPDATED", f"Updated encrypted secret slot: {name}")
            return self.send_json(200, {"status": "STORED_ENCRYPTED", "name": name})

        if p.path == "/api/notifications/test":
            try:
                core.enqueue_notification(None, "dashboard", "PocketSignalG alert test", "Notification queue operational.")
                return self.send_json(202, {"status": "QUEUED"})
            except Exception as exc:
                return self.send_json(400, {"error": str(exc)})

        self.send_json(404, {"error": "Unknown endpoint"})

    def do_DELETE(self):
        p = urlparse(self.path)
        if not self._require_api_auth():
            return
        if p.path == "/api/ws/ssid":
            status = ws_manager.clear_session()
            return self.send_json(200, {"status": "CLEARED", "ws": status})
        if p.path.startswith("/api/vault/secret/"):
            name = p.path.split("/api/vault/secret/", 1)[1].strip()
            removed = delete_secret(name)
            return self.send_json(200 if removed else 404, {"deleted": removed, "name": name})
        self.send_json(404, {"error": "Unknown endpoint"})

    def log_message(self, fmt, *args):
        print("[PocketSignalG] " + fmt % args, flush=True)


def run_server(host: str = HOST, port: int = PORT):
    if os.getenv("POCKETSIGNALG_WS_AUTOSTART", "true").strip().lower() in ("1", "true", "yes"):
        if ws_manager.ssid_configured():
            ws_manager.start()
    worker.start()
    print(f"PocketSignalG API & dashboard: http://{host}:{port}", flush=True)
    srv = ThreadingHTTPServer((host, port), Handler)
    try:
        srv.serve_forever()
    finally:
        ws_manager.stop()
        worker.stop()
        srv.server_close()


if __name__ == "__main__":
    run_server()
