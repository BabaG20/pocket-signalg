"""Read-only Pocket Option Playwright bridge.

The user logs in manually. The bridge never reads, stores or logs credentials,
cookies, tokens, SSIDs or raw market frames. It only forwards explicitly
identified, complete 1-minute OHLC candles to the loopback signal server.
"""
from __future__ import annotations
import json, time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

from playwright.sync_api import sync_playwright
from local_config import bridge_key, read_bridge_state, selected_symbol, write_bridge_state
from market_adapter import decode_frame, extract_verified_candles, shape_summary

ROOT = Path(__file__).resolve().parent
PROFILE = ROOT / ".pocketoption-browser-profile"
START_URL = "https://pocketoption.com/en/"
INGEST_URL = "http://127.0.0.1:8765/api/bridge/ingest"

def log(*parts):
    print(*parts, flush=True)

def safe_url(value: str) -> str:
    p = urlsplit(value)
    return f"{p.scheme}://{p.netloc}"

def symbol_key(value: str) -> str:
    return "".join(ch for ch in value.lower() if ch.isalnum())

def post_candles(payload: dict) -> tuple[bool, str]:
    body = json.dumps(payload).encode("utf-8")
    req = Request(INGEST_URL, data=body, headers={
        "Content-Type": "application/json",
        "X-Bridge-Key": bridge_key(),
    }, method="POST")
    try:
        with urlopen(req, timeout=5) as response:
            result = json.loads(response.read().decode("utf-8"))
            return True, f"accepted={result.get('accepted', 0)}"
    except HTTPError as exc:
        try:
            detail = json.loads(exc.read().decode("utf-8")).get("error", "server rejected feed")
        except Exception:
            detail = "server rejected feed"
        return False, str(detail)[:240]
    except (URLError, TimeoutError, OSError):
        return False, "Local signal server is not reachable."

def process_market_message(raw, source: str):
    decoded = decode_frame(raw)
    if decoded is None:
        return
    summary = shape_summary(decoded)
    write_bridge_state(
        state="CONNECTED",
        last_event_at=time.time(),
        last_source=source,
        last_frame_shape=summary,
    )
    candidate = extract_verified_candles(decoded)
    if not candidate:
        return
    selected = selected_symbol()
    if not selected:
        write_bridge_state(last_capture="CANDLE_SCHEMA_FOUND", reason="Choose the same instrument in the dashboard and Pocket Option.")
        return
    if symbol_key(candidate["symbol"]) != symbol_key(selected):
        write_bridge_state(last_capture="SYMBOL_MISMATCH", reason="Broker candle symbol does not match dashboard selection.")
        return
    ok, detail = post_candles(candidate)
    write_bridge_state(
        last_capture="CANDLES_ACCEPTED" if ok else "CANDLES_REJECTED",
        last_symbol=candidate["symbol"] if ok else None,
        candles_received=len(candidate["candles"]) if ok else 0,
        ingest_detail=detail,
    )
    log("[CANDLES]", candidate["symbol"], len(candidate["candles"]), detail if ok else "rejected: " + detail)

def main():
    bridge_key()
    write_bridge_state(state="STARTING", started_at=time.time(), last_capture=None, reason=None)
    log("PocketSignalG Playwright bridge starting.")
    log("Log in to Pocket Option manually; select a chart instrument at 1M.")
    log("No credentials, cookies, tokens, SSIDs or raw frames are collected.")
    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE), channel="msedge", headless=False,
            args=["--disable-features=msEdgeSidebarV2"],
            viewport={"width": 1440, "height": 900},
        )
        seen_ws = set()
        seen_pages = set()

        def attach_page(page):
            if id(page) in seen_pages:
                return
            seen_pages.add(id(page))
            log("[PAGE]", safe_url(page.url) if page.url else "about:blank")

            def on_ws(ws):
                url = safe_url(ws.url)
                host = (urlsplit(ws.url).hostname or "").lower()
                if url in seen_ws:
                    return
                seen_ws.add(url)
                # Diagnostic only: hostname; never log query strings or frame contents.
                log("[WS SEEN]", host or "unknown-host")
                if "pocketoption.com" not in host:
                    return
                log("[WS OPEN]", host)
                ws.on("framereceived", lambda payload: process_market_message(payload, "websocket"))
                ws.on("close", lambda: log("[WS CLOSED]", host))

            def on_response(response):
                try:
                    if response.request.resource_type not in ("xhr", "fetch"):
                        return
                    host = (urlsplit(response.url).hostname or "").lower()
                    ctype = response.headers.get("content-type", "").split(";")[0].lower()
                    # Diagnostic only: hostname, resource type and MIME type; no URL path, query or body.
                    if host:
                        log("[HTTP SEEN]", host, response.request.resource_type, ctype or "unknown-type")
                    if "pocketoption.com" not in host or "json" not in ctype:
                        return
                    process_market_message(response.json(), "http-json")
                except Exception:
                    return
            page.on("response", on_response)
            page.on("framenavigated", lambda frame: log("[NAV]", safe_url(frame.url)) if frame == page.main_frame else None)

        context.on("page", attach_page)
        for existing in context.pages:
            attach_page(existing)
        page = context.pages[0] if context.pages else context.new_page()
        if not page.url or "pocketoption.com" not in page.url:
            page.goto(START_URL, wait_until="domcontentloaded", timeout=60000)
        write_bridge_state(state="WAITING_FOR_MARKET", ready_at=time.time())
        log("[READY]", safe_url(page.url))
        try:
            while any(not item.is_closed() for item in context.pages):
                time.sleep(1)
        except KeyboardInterrupt:
            pass
        finally:
            write_bridge_state(state="STOPPED", stopped_at=time.time())
            context.close()

if __name__ == "__main__":
    main()

