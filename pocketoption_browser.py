"""Read-only Pocket Option browser diagnostics. Never prints or stores auth material."""
from __future__ import annotations
import json
import time
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
PROFILE = ROOT / ".pocketoption-browser-profile"
START_URL = "https://pocketoption.com/en/"
SENSITIVE = {"cookie", "set-cookie", "authorization", "token", "ssid", "session", "password", "secret", "auth"}
MARKET_FIELDS = {"open", "high", "low", "close", "o", "h", "l", "c", "time", "timestamp", "at", "from", "to"}

def log(*parts):
    print(*parts, flush=True)

def safe_url(value: str) -> str:
    p = urlsplit(value)
    return f"{p.scheme}://{p.netloc}{p.path}"

def inspect_shape(value, depth=0):
    if depth > 5:
        return {"type": type(value).__name__}
    if isinstance(value, dict):
        keys = [str(k) for k in value.keys() if str(k).lower() not in SENSITIVE]
        numeric = {}
        for k, v in value.items():
            if str(k).lower() in MARKET_FIELDS and isinstance(v, (int, float)) and not isinstance(v, bool):
                numeric[str(k).lower()] = v
        result = {"type": "object", "keys": keys[:60]}
        if numeric:
            result["market_numbers"] = numeric
        for k, v in list(value.items())[:30]:
            if isinstance(v, (list, dict)) and str(k).lower() not in SENSITIVE:
                result[str(k)] = inspect_shape(v, depth + 1)
        return result
    if isinstance(value, list):
        result = {"type": "array", "length": len(value)}
        if value:
            result["first"] = inspect_shape(value[0], depth + 1)
            if len(value) > 1:
                result["last"] = inspect_shape(value[-1], depth + 1)
        return result
    return {"type": type(value).__name__}

def summarize_payload(raw):
    if isinstance(raw, bytes):
        try:
            raw = raw.decode("utf-8")
        except UnicodeDecodeError:
            return {"binary_bytes": len(raw)}
    if not isinstance(raw, str):
        return inspect_shape(raw)
    try:
        return inspect_shape(json.loads(raw))
    except Exception:
        return {"text_frame_chars": len(raw)}

def main():
    log("PocketSignalG browser bridge starting.")
    log("Manual login only. No credentials, cookies, tokens, SSIDs or raw frames are logged.")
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
            page.on("framenavigated", lambda frame: log("[NAV]", safe_url(frame.url)) if frame == page.main_frame else None)

            def on_ws(ws):
                u = safe_url(ws.url)
                if u in seen_ws:
                    return
                seen_ws.add(u)
                log("[WS OPEN]", u)
                ws.on("framereceived", lambda payload: log("[WS FRAME]", u, json.dumps(summarize_payload(payload), ensure_ascii=False)[:5000]))
                ws.on("close", lambda: log("[WS CLOSED]", u))
            page.on("websocket", on_ws)

            def on_response(response):
                try:
                    if response.request.resource_type not in ("xhr", "fetch"):
                        return
                    ct = response.headers.get("content-type", "")
                    if "json" not in ct.lower():
                        return
                    parts = urlsplit(response.url)
                    if "pocketoption.com" not in (parts.netloc or "").lower():
                        return
                    log("[HTTP JSON]", response.status, safe_url(response.url),
                        json.dumps(inspect_shape(response.json()), ensure_ascii=False)[:5000])
                except Exception:
                    return
            page.on("response", on_response)

        context.on("page", attach_page)
        for existing in context.pages:
            attach_page(existing)
        page = context.pages[0] if context.pages else context.new_page()
        if not page.url or "pocketoption.com" not in page.url:
            page.goto(START_URL, wait_until="domcontentloaded", timeout=60000)
        log("[READY]", safe_url(page.url))
        log("Open a REAL (non-OTC) market instrument and keep the chart at 1-minute timeframe. OTC instruments are excluded.")
        try:
            while any(not p.is_closed() for p in context.pages):
                time.sleep(1)
        except KeyboardInterrupt:
            pass
        finally:
            context.close()

if __name__ == "__main__":
    main()