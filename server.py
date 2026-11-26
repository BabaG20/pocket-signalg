"""Local read-only dashboard API. Signals stay blocked until a verified browser feed exists."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
import json, mimetypes, os
from signal_engine import unavailable

HOST = "127.0.0.1"
PORT = int(os.environ.get("POCKETSIGNALG_PORT", "8765"))
ROOT = Path(__file__).resolve().parent

class Handler(BaseHTTPRequestHandler):
    def send_json(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def serve_static(self, path):
        name = "index.html" if path in ("", "/") else path.lstrip("/")
        if name not in ("index.html", "styles.css", "app.js"):
            self.send_json(404, {"error": "Not found"})
            return
        file = ROOT / name
        body = file.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/health":
            self.send_json(200, {
                "app": "PocketSignalG",
                "timeframe": "1m",
                "expiry_seconds": 60,
                "provider": "Pocket Option browser bridge",
                "live_data_available": False,
                "bridge_state": "DIAGNOSTIC_ONLY",
                "message": "Browser bridge is diagnostic only. Waiting for a verified 1-minute candle adapter; signals are blocked."
            })
            return
        if parsed.path == "/api/signal":
            result = unavailable("Pocket Option candle feed is not yet parsed and validated. No signal will be generated.")
            payload = result.to_dict()
            payload.update({"provider": "Pocket Option browser bridge", "symbol": "unverified"})
            self.send_json(503, payload)
            return
        self.serve_static(parsed.path)

    def log_message(self, fmt, *args):
        print("[PocketSignalG] " + fmt % args)

if __name__ == "__main__":
    print(f"PocketSignalG dashboard/API at http://{HOST}:{PORT}")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
