"""PocketSignalG local HTTP API. Signal-only; no broker order execution."""
from __future__ import annotations
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs
import json, mimetypes, os, re, time

from local_config import load_local_env, bridge_key, read_bridge_state, set_selected_symbol, selected_symbol
load_local_env()
import platform_core as core
from signal_engine import unavailable

HOST = "127.0.0.1"
PORT = int(os.environ.get("POCKETSIGNALG_PORT", "8765"))
ROOT = Path(__file__).resolve().parent
core.init_db()
bridge_key()

def valid_symbol(value: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9_./-]{3,24}", value or ""))

class Handler(BaseHTTPRequestHandler):
    def send_json(self, status, payload):
        body = json.dumps(payload, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        length = min(int(self.headers.get("Content-Length", "0")), 1_000_000)
        return json.loads(self.rfile.read(length) or b"{}")

    def user_id(self):
        auth = self.headers.get("Authorization", "")
        return core.verify_token(auth[7:]) if auth.startswith("Bearer ") else None

    def static(self, path):
        name = "index.html" if path in ("", "/") else path.lstrip("/")
        if name not in ("index.html", "styles.css", "app.js"):
            return self.send_json(404, {"error": "Not found"})
        data = (ROOT / name).read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        p = urlparse(self.path)
        q = parse_qs(p.query)
        uid = self.user_id()
        if p.path == "/api/health":
            bridge = read_bridge_state()
            chosen = selected_symbol()
            latest = core.get_candles(chosen, 1) if chosen else []
            live = bool(latest and time.time() - float(latest[-1]["close_time"]) <= 100)
            self.send_json(200, {
                "app": "PocketSignalG", "timeframe": "1m", "expiry_seconds": 60,
                "market_scope": "REAL_AND_OTC", "execution_mode": "SIGNAL_ONLY",
                "live_data_available": live,
                "bridge_state": bridge.get("state", "NOT_STARTED"),
                "bridge_last_event": bridge.get("last_event_at"),
                "bridge_last_capture": bridge.get("last_capture"),
                "message": "Playwright is read-only. Live signals activate only after broker candles pass schema, symbol, timeframe and freshness checks.",
                "modules": {
                    "playwright_bridge": bridge.get("state", "NOT_STARTED"),
                    "market_data": "LIVE_VALIDATED_CANDLES" if live else "WAITING_FOR_VERIFIED_POCKET_OPTION_CANDLES",
                    "multi_strategy": "READY_FOR_VALIDATED_CANDLES",
                    "backtesting": "READY", "history": "READY", "analytics": "READY",
                    "fundamental": "NOT_CONNECTED", "ai": "NOT_CONNECTED",
                    "notifications": "DASHBOARD_QUEUE_READY",
                    "authentication": "OPTIONAL_LOCAL_LOGIN",
                    "cloud": "NOT_DEPLOYED"
                }
            })
            return
        if p.path == "/api/bridge/status":
            self.send_json(200, {**read_bridge_state(), "selected_symbol": selected_symbol()})
            return
        if p.path == "/api/signal":
            symbol = q.get("symbol", [""])[0]
            candles = core.get_candles(symbol, 500) if symbol else []
            if len(candles) < 50:
                result = unavailable("No 50-candle verified Pocket Option feed for this instrument. Keep WAIT.")
                self.send_json(503, {**result.to_dict(), "symbol": symbol or "unselected", "provider": "Pocket Option Playwright"})
                return
            from candle_feed import validate_normalized_feed
            normalized = {"symbol": symbol, "timeframe": "1m", "candles": [
                {k: c[k] for k in ("open", "high", "low", "close", "close_time")} | {"complete": True}
                for c in candles[-50:]
            ]}
            check = validate_normalized_feed(normalized, time.time())
            if not check.ok:
                self.send_json(503, {"signal": "WAIT", "reason": check.reason, "data_status": "UNAVAILABLE", "confidence": 0, "symbol": symbol})
                return
            blocked, events = core.news_blackout([symbol[:3], symbol[3:6]])
            result = core.analyse(list(check.candles), news_blocked=blocked)
            result.update({"symbol": symbol, "provider": "Pocket Option Playwright", "news_events": events})
            if result["signal"] in ("CALL", "PUT"):
                result["signal_id"] = core.record_signal(uid, symbol, result, float(check.candles[-1]["close"]))
            self.send_json(200, result)
            return
        if p.path == "/api/summary":
            self.send_json(200, core.dashboard_summary(uid))
            return
        if p.path == "/api/history":
            core.resolve_expired_signals()
            with core.db() as con:
                rows = con.execute("SELECT id,symbol,direction,timeframe,expiry_seconds,entry_price,confidence,status,outcome,created_at,resolved_at FROM signals WHERE user_id IS ? ORDER BY created_at DESC LIMIT 200", (uid,)).fetchall()
            self.send_json(200, {"items": [dict(r) for r in rows]})
            return
        if p.path == "/api/performance":
            core.resolve_expired_signals()
            self.send_json(200, core.performance(uid))
            return
        if p.path == "/api/candles":
            symbol = q.get("symbol", [""])[0]
            rows = core.get_candles(symbol, 500) if symbol else []
            self.send_json(200, {"symbol": symbol, "timeframe": "1m", "items": rows})
            return
        if p.path == "/api/scanner":
            # Universe is taken from the app's REAL/OTC instrument selector.
            # Every listed pair is returned, but only validated broker candles
            # can produce a CALL/PUT; missing or stale feeds remain WAIT.
            html = (ROOT / "index.html").read_text(encoding="utf-8")
            universe = list(dict.fromkeys(re.findall(r'<option\s+value="([A-Za-z0-9_./-]+)"', html)))
            now = time.time()
            items = []
            from candle_feed import validate_normalized_feed
            for symbol in universe:
                candles = core.get_candles(symbol, 500)
                last_candle = candles[-1]["close_time"] if candles else None
                fresh = bool(last_candle and now - float(last_candle) <= 100)
                item = {
                    "symbol": symbol,
                    "market_type": core.market_type_for(symbol),
                    "enabled": True,
                    "candle_count": len(candles),
                    "last_candle": last_candle,
                    "feed_fresh": fresh,
                    "scan_status": "WAITING_FOR_BROKER_DATA",
                    "signal": "WAIT",
                    "reason": "No fresh verified Pocket Option candles for this pair."
                }
                if len(candles) >= 50 and fresh:
                    payload = {"symbol": symbol, "timeframe": "1m", "candles": [
                        {k: c[k] for k in ("open", "high", "low", "close", "close_time")} | {"complete": True}
                        for c in candles[-500:]
                    ]}
                    checked = validate_normalized_feed(payload, now)
                    if checked.ok:
                        result = core.analyse(list(checked.candles))
                        item.update({
                            "scan_status": "SCANNED_VALIDATED",
                            "signal": result["signal"],
                            "reason": result["reason"],
                            "confidence": result.get("confidence", 0)
                        })
                    else:
                        item.update({"scan_status": "DATA_REJECTED", "reason": checked.reason})
                elif candles:
                    item.update({"scan_status": "STALE_OR_INSUFFICIENT", "reason": "Need at least 50 fresh, completed 1-minute candles."})
                items.append(item)
            self.send_json(200, {
                "items": items,
                "selected_symbol": selected_symbol(),
                "total_pairs": len(items),
                "validated_pairs": sum(x["scan_status"] == "SCANNED_VALIDATED" for x in items),
                "waiting_pairs": sum(x["scan_status"] != "SCANNED_VALIDATED" for x in items)
            })
            return
        if p.path == "/api/notifications":
            with core.db() as con:
                rows = con.execute("SELECT id,channel,title,body,status,created_at FROM notifications WHERE user_id IS ? ORDER BY created_at DESC LIMIT 100", (uid,)).fetchall()
            self.send_json(200, {"items": [dict(r) for r in rows]})
            return
        if p.path == "/api/strategies":
            self.send_json(200, {"strategies": ["EMA 9/21/50 trend", "RSI 14 momentum", "MACD momentum", "Breakout and retest", "Candlestick price action", "ATR volatility regime"], "mode": "WEIGHTED_MULTI_STRATEGY"})
            return
        if p.path == "/api/backtests":
            with core.db() as con:
                rows = con.execute("SELECT id,symbol,strategy,total,wins,losses,draws,win_rate,max_drawdown,created_at FROM backtests WHERE user_id IS ? ORDER BY created_at DESC LIMIT 50", (uid,)).fetchall()
            self.send_json(200, {"items": [dict(r) for r in rows]})
            return
        self.static(p.path)

    def do_POST(self):
        p = urlparse(self.path)
        try:
            data = self.body()
        except Exception:
            return self.send_json(400, {"error": "Invalid JSON body"})
        uid = self.user_id()
        if p.path == "/api/bridge/select":
            symbol = str(data.get("symbol", "")).strip()
            if not valid_symbol(symbol):
                return self.send_json(400, {"error": "Invalid instrument symbol."})
            set_selected_symbol(symbol)
            return self.send_json(200, {"status": "SELECTED", "symbol": symbol, "instruction": "Select this exact instrument in Pocket Option and keep chart timeframe at 1M."})
        if p.path == "/api/bridge/ingest":
            if self.client_address[0] not in ("127.0.0.1", "::1"):
                return self.send_json(403, {"error": "Local bridge only."})
            expected = bridge_key()
            supplied = self.headers.get("X-Bridge-Key", "")
            import hmac
            if not hmac.compare_digest(supplied, expected):
                return self.send_json(403, {"error": "Bridge authentication failed."})
            symbol = str(data.get("symbol", "")).strip()
            selected = selected_symbol()
            if not valid_symbol(symbol) or not selected or symbol.lower() != selected.lower():
                return self.send_json(409, {"error": "Broker symbol does not match the selected dashboard instrument."})
            try:
                count = core.save_candles(symbol, {"symbol": symbol, "timeframe": data.get("timeframe"), "candles": data.get("candles")}, "Pocket Option Playwright")
                self.send_json(202, {"accepted": count, "symbol": symbol, "status": "VALIDATED"})
            except Exception as exc:
                self.send_json(422, {"error": str(exc)})
            return
        if p.path == "/api/auth/register":
            try:
                user = core.create_user(str(data.get("email", "")), str(data.get("password", "")))
                self.send_json(201, {"user_id": user, "message": "Account created."})
            except Exception as exc:
                self.send_json(400, {"error": str(exc)})
            return
        if p.path == "/api/auth/login":
            if not os.getenv("POCKETSIGNALG_TOKEN_SECRET"):
                return self.send_json(503, {"error": "Authentication is disabled until POCKETSIGNALG_TOKEN_SECRET is configured."})
            user = core.verify_user(str(data.get("email", "")), str(data.get("password", "")))
            if not user:
                return self.send_json(401, {"error": "Invalid credentials"})
            return self.send_json(200, {"token": core.issue_token(user), "user_id": user})
        if p.path == "/api/backtest":
            symbol = str(data.get("symbol", ""))
            candles = core.get_candles(symbol, 2000)
            if len(candles) < 52:
                return self.send_json(422, {"error": "At least 52 stored, verified 1-minute candles are required."})
            return self.send_json(200, core.run_backtest(candles, uid, symbol))
        if p.path == "/api/notifications/test":
            try:
                core.enqueue_notification(uid, "dashboard", "PocketSignalG test", "Notification queue test")
                return self.send_json(202, {"status": "QUEUED"})
            except Exception as exc:
                return self.send_json(400, {"error": str(exc)})
        self.send_json(404, {"error": "Unknown endpoint"})

    def log_message(self, fmt, *args):
        print("[PocketSignalG] " + fmt % args, flush=True)

if __name__ == "__main__":
    print(f"PocketSignalG local dashboard: http://{HOST}:{PORT}", flush=True)
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
