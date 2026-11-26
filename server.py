"""Local API shell. No market provider is connected by default."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from signal_engine import evaluate_candles, unavailable

HOST = "127.0.0.1"
PORT = int(os.environ.get("POCKETSIGNALG_PORT", "8765"))
INGEST_ENABLED = os.environ.get("POCKETSIGNALG_INGEST_ENABLED", "false").lower() == "true"
latest_payload = None

class Handler(BaseHTTPRequestHandler):
    def _send(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/health":
            self._send(200, {"app": "PocketSignalG", "timeframe": "1m", "expiry_seconds": 60,
                "live_data_available": False, "provider": None,
                "message": "LIVE DATA UNAVAILABLE: no verified provider adapter is configured."})
        elif self.path == "/api/signal":
            result = unavailable("No verified live provider is connected.")
            if INGEST_ENABLED and latest_payload is not None:
                result = evaluate_candles(latest_payload.get("candles", []))
            self._send(200, result.to_dict())
        else:
            self._send(404, {"error": "Not found"})

    def do_POST(self):
        global latest_payload
        if self.path != "/api/ingest":
            self._send(404, {"error": "Not found"})
            return
        if not INGEST_ENABLED:
            self._send(403, {"error": "Ingestion disabled until a trusted server-side provider adapter is configured."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 1_000_000:
                raise ValueError("Invalid request size.")
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict) or not isinstance(payload.get("candles"), list):
                raise ValueError("Expected a candles array.")
            result = evaluate_candles(payload["candles"])
            if result.data_status != "VALIDATED":
                self._send(422, result.to_dict())
                return
            latest_payload = payload
            self._send(200, result.to_dict())
        except (ValueError, json.JSONDecodeError) as error:
            self._send(400, {"error": str(error)})

    def log_message(self, fmt, *args):
        print("[PocketSignalG] " + fmt % args)

if __name__ == "__main__":
    print(f"PocketSignalG API listening at http://{HOST}:{PORT}")
    print("Live provider: NOT CONNECTED (signals remain WAIT)")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
