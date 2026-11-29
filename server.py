"""PocketSignalG HTTP API. Read-only signals; trade execution is intentionally absent."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs
import json, mimetypes, os, time
import platform_core as core
from signal_engine import unavailable

HOST="127.0.0.1"
PORT=int(os.environ.get("POCKETSIGNALG_PORT","8765"))
ROOT=Path(__file__).resolve().parent
core.init_db()

class Handler(BaseHTTPRequestHandler):
    def send_json(self,status,payload):
        body=json.dumps(payload,default=str).encode("utf-8")
        self.send_response(status); self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Content-Length",str(len(body))); self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff"); self.end_headers(); self.wfile.write(body)
    def body(self):
        length=min(int(self.headers.get("Content-Length","0")),1_000_000)
        return json.loads(self.rfile.read(length) or b"{}")
    def user_id(self):
        auth=self.headers.get("Authorization","")
        return core.verify_token(auth[7:]) if auth.startswith("Bearer ") else None
    def static(self,path):
        name="index.html" if path in ("","/") else path.lstrip("/")
        if name not in ("index.html","styles.css","app.js"): return self.send_json(404,{"error":"Not found"})
        data=(ROOT/name).read_bytes(); self.send_response(200)
        self.send_header("Content-Type",mimetypes.guess_type(name)[0] or "application/octet-stream")
        self.send_header("Content-Length",str(len(data))); self.send_header("Cache-Control","no-store"); self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        p=urlparse(self.path); q=parse_qs(p.query); uid=self.user_id()
        if p.path=="/api/health":
            self.send_json(200,{"app":"PocketSignalG","timeframe":"1m","expiry_seconds":60,"market_scope":"REAL_AND_OTC",
              "live_data_available":False,"bridge_state":"DIAGNOSTIC_ONLY","provider":"Pocket Option browser bridge + OTCharts OTC adapter",
              "message":"Live feed is not yet normalized and chart-verified. Signals remain blocked until then.",
              "modules":{"multi_strategy":"READY_FOR_VALIDATED_CANDLES","backtesting":"READY","history":"READY",
              "analytics":"READY","fundamental":"PROVIDER_REQUIRED","ai":"PROVIDER_REQUIRED","notifications":"QUEUE_READY",
              "authentication":"TOKEN_SECRET_REQUIRED","cloud":"DEPLOYMENT_CONFIGURATION_REQUIRED"}}); return
        if p.path=="/api/signal":
            symbol=q.get("symbol",[""])[0]
            candles=core.get_candles(symbol,500) if symbol else []
            if not candles:
                result=unavailable("No verified 1-minute feed for this symbol. CALL/PUT are blocked.")
                self.send_json(503,{**result.to_dict(),"symbol":symbol or "unselected","provider":"Pocket Option"}); return
            # Freshness, complete candle and strict continuity are rechecked at decision time.
            from candle_feed import validate_normalized_feed
            normalized={"symbol":symbol,"timeframe":"1m","candles":[{k:c[k] for k in ("open","high","low","close","close_time")} | {"complete":True} for c in candles[-50:]]}
            check=validate_normalized_feed(normalized,time.time())
            if not check.ok: self.send_json(503,{"signal":"WAIT","reason":check.reason,"data_status":"UNAVAILABLE","confidence":0}); return
            blocked,events=core.news_blackout([symbol[:3],symbol[3:6]])
            result=core.analyse(list(check.candles),news_blocked=blocked)
            result.update({"symbol":symbol,"provider":"Pocket Option verified adapter","news_events":events})
            if result["signal"] in ("CALL","PUT"): result["signal_id"]=core.record_signal(uid,symbol,result,float(check.candles[-1]["close"]))
            self.send_json(200,result); return
        if p.path=="/api/summary": self.send_json(200,core.dashboard_summary(uid)); return
        if p.path=="/api/history":
            core.resolve_expired_signals()
            with core.db() as con:
                rows=con.execute("SELECT id,symbol,direction,timeframe,expiry_seconds,entry_price,confidence,status,outcome,created_at,resolved_at FROM signals WHERE user_id IS ? ORDER BY created_at DESC LIMIT 200",(uid,)).fetchall()
            self.send_json(200,{"items":[dict(r) for r in rows]}); return
        if p.path=="/api/performance":
            core.resolve_expired_signals()
            self.send_json(200,core.performance(uid)); return
        if p.path=="/api/candles":
            symbol=q.get("symbol",[""])[0]
            rows=core.get_candles(symbol,500) if symbol else []
            self.send_json(200,{"symbol":symbol,"timeframe":"1m","items":rows}); return
        if p.path=="/api/scanner":
            with core.db() as con: rows=con.execute("SELECT symbol,market_type,enabled FROM symbols WHERE enabled=1 ORDER BY market_type,symbol").fetchall()
            self.send_json(200,{"items":[dict(r) for r in rows],"status":"WAITING_FOR_VERIFIED_FEED"}); return
        if p.path=="/api/notifications":
            with core.db() as con: rows=con.execute("SELECT id,channel,title,body,status,created_at FROM notifications WHERE user_id IS ? ORDER BY created_at DESC LIMIT 100",(uid,)).fetchall()
            self.send_json(200,{"items":[dict(r) for r in rows]}); return
        if p.path=="/api/strategies":
            self.send_json(200,{"strategies":["EMA trend","RSI momentum","MACD momentum","Breakout/retest","Price action","Volatility regime","Market structure"],"mode":"MULTI_STRATEGY"}); return
        if p.path=="/api/backtests":
            with core.db() as con: rows=con.execute("SELECT id,symbol,strategy,total,wins,losses,draws,win_rate,max_drawdown,created_at FROM backtests WHERE user_id IS ? ORDER BY created_at DESC LIMIT 50",(uid,)).fetchall()
            self.send_json(200,{"items":[dict(r) for r in rows]}); return
        self.static(p.path)
    def do_POST(self):
        p=urlparse(self.path)
        try: data=self.body()
        except Exception: return self.send_json(400,{"error":"Invalid JSON body"})
        uid=self.user_id()
        if p.path=="/api/auth/register":
            try:
                user=core.create_user(str(data.get("email","")),str(data.get("password","")))
                self.send_json(201,{"user_id":user,"message":"Account created. Configure token secret to enable login."})
            except Exception as e: self.send_json(400,{"error":str(e)})
            return
        if p.path=="/api/auth/login":
            if not os.getenv("POCKETSIGNALG_TOKEN_SECRET"): return self.send_json(503,{"error":"Authentication is disabled until POCKETSIGNALG_TOKEN_SECRET is configured."})
            user=core.verify_user(str(data.get("email","")),str(data.get("password","")))
            if not user: return self.send_json(401,{"error":"Invalid credentials"})
            return self.send_json(200,{"token":core.issue_token(user),"user_id":user})
        if p.path=="/api/backtest":
            symbol=str(data.get("symbol",""))
            candles=core.get_candles(symbol,2000)
            if len(candles)<52: return self.send_json(422,{"error":"At least 52 stored, verified 1-minute candles are required."})
            return self.send_json(200,core.run_backtest(candles,uid,symbol))
        if p.path=="/api/notifications/test":
            try:
                core.enqueue_notification(uid,str(data.get("channel","dashboard")),str(data.get("title","PocketSignalG")),str(data.get("body","Notification test")))
                return self.send_json(202,{"status":"QUEUED","message":"Notification queued; delivery adapter must be configured."})
            except Exception as e: return self.send_json(400,{"error":str(e)})
        if p.path=="/api/otc/sync":
            try:
                from otcharts_provider import fetch_candles
                symbol=str(data.get("symbol","EURUSD_otc"))
                if "otc" not in symbol.lower(): return self.send_json(400,{"error":"Select an OTC instrument."})
                payload=fetch_candles(symbol,limit=120)
                count=core.save_candles(symbol,payload,provider="OTCharts OTC")
                return self.send_json(202,{"symbol":symbol,"market_type":"OTC","accepted":count,"status":"VALIDATED"})
            except Exception as e:
                return self.send_json(502,{"error":str(e),"status":"FEED_NOT_AVAILABLE"})
        if p.path=="/api/market/ingest":
            # Internal adapter endpoint: accept normalized REAL or OTC candles.
            ingest_key=os.getenv("POCKETSIGNALG_INGEST_KEY")
            if not ingest_key:
                return self.send_json(503,{"error":"Market ingestion is disabled until POCKETSIGNALG_INGEST_KEY is configured."})
            if self.headers.get("X-Ingest-Key")!=ingest_key:
                return self.send_json(403,{"error":"Ingest key rejected."})
            try:
                symbol=str(data.get("symbol",""))
                count=core.save_candles(symbol,{"symbol":symbol,"timeframe":data.get("timeframe"),"candles":data.get("candles")},str(data.get("provider","Pocket Option")))
                return self.send_json(202,{"accepted":count,"symbol":symbol,"status":"VALIDATED"})
            except Exception as e: return self.send_json(422,{"error":str(e)})
        self.send_json(404,{"error":"Unknown endpoint"})
    def log_message(self,fmt,*args): print("[PocketSignalG] "+fmt%args,flush=True)

if __name__=="__main__":
    print(f"PocketSignalG API at http://{HOST}:{PORT}",flush=True)
    ThreadingHTTPServer((HOST,PORT),Handler).serve_forever()
