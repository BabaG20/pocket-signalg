"""Local read-only API and static dashboard. Provider key stays on this PC."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs
import json, os, mimetypes
from signal_engine import evaluate_candles, unavailable
from otcharts_provider import fetch_candles, ProviderError

HOST="127.0.0.1"
PORT=int(os.environ.get("POCKETSIGNALG_PORT","8765"))
ROOT=Path(__file__).resolve().parent

def load_local_env():
    path=ROOT/".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line=line.strip()
            if not line or line.startswith("#") or "=" not in line: continue
            name,value=line.split("=",1)
            if name.strip() and name.strip() not in os.environ:
                os.environ[name.strip()]=value.strip().strip('"').strip("'")
load_local_env()

class Handler(BaseHTTPRequestHandler):
    def send_json(self,status,payload):
        body=json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.end_headers()
        self.wfile.write(body)

    def serve_static(self,path):
        name="index.html" if path in ("","/") else path.lstrip("/")
        if name not in ("index.html","styles.css","app.js"):
            self.send_json(404,{"error":"Not found"})
            return
        file=ROOT/name
        body=file.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type",mimetypes.guess_type(name)[0] or "application/octet-stream")
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed=urlparse(self.path)
        if parsed.path=="/api/health":
            configured=bool(os.environ.get("OTCHARTS_API_KEY"))
            self.send_json(200,{"app":"PocketSignalG","timeframe":"1m","expiry_seconds":60,
                "provider":"OTCharts" if configured else None,"live_data_available":False,
                "message":"Key configured; request a symbol to validate feed." if configured
                else "LIVE DATA UNAVAILABLE: OTCHARTS_API_KEY is not configured."})
            return
        if parsed.path=="/api/signal":
            symbol=parse_qs(parsed.query).get("symbol",["EURUSD_otc"])[0]
            try:
                market=fetch_candles(symbol)
                result=evaluate_candles(market["candles"]).to_dict()
                result.update({"symbol":symbol,"provider":market["provider"],"received_at":market["received_at"]})
                self.send_json(200 if result["data_status"]=="VALIDATED" else 503,result)
            except ProviderError as exc:
                result=unavailable(str(exc)).to_dict()
                result.update({"symbol":symbol,"provider":"OTCharts"})
                self.send_json(503,result)
            return
        self.serve_static(parsed.path)

    def log_message(self,fmt,*args):
        print("[PocketSignalG] "+fmt%args)

if __name__=="__main__":
    print("PocketSignalG dashboard/API at http://127.0.0.1:"+str(PORT))
    print("OTCharts key configured:",bool(os.environ.get("OTCHARTS_API_KEY")))
    ThreadingHTTPServer((HOST,PORT),Handler).serve_forever()
