"""Open Pocket Option in a persistent Edge profile and inspect market-data shapes safely.

This diagnostic never exports cookies, headers, tokens, SSIDs, or raw frames.
It prints only URL host/path, JSON key names, array sizes, and numeric OHLC/time fields.
"""
from __future__ import annotations
import json
import os
import time
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
PROFILE = ROOT / ".pocketoption-browser-profile"
START_URL = "https://pocketoption.com/en/"

SENSITIVE = {"cookie", "set-cookie", "authorization", "token", "ssid", "session", "password", "secret", "auth"}
MARKET_FIELDS = {"open", "high", "low", "close", "o", "h", "l", "c", "time", "timestamp", "at", "from", "to"}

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
            lk = str(k).lower()
            if lk in MARKET_FIELDS and isinstance(v, (int, float)) and not isinstance(v, bool):
                numeric[lk] = v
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
        data = json.loads(raw)
    except Exception:
        # Do not print arbitrary text frames; they may contain credentials.
        return {"text_frame_chars": len(raw)}
    return inspect_shape(data)

def main():
    print("PocketSignalG browser bridge starting.")
    print("A separate Edge profile will open. Log in to Pocket Option manually.")
    print("Keep this window open while viewing an OTC 1-minute chart.")
    print("No cookies, SSIDs, headers, or raw network frames are written to disk.")
    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE),
            channel="msedge",
            headless=False,
            args=["--disable-features=msEdgeSidebarV2"],
            viewport={"width": 1440, "height": 900},
        )
        page = context.pages[0] if context.pages else context.new_page()
        seen = set()

        def on_ws(ws):
            u = safe_url(ws.url)
            if u in seen:
                return
            seen.add(u)
            print(f"[WS OPEN] {u}")
            ws.on("framereceived", lambda payload: print("[WS FRAME]", u, json.dumps(summarize_payload(payload), ensure_ascii=False)[:5000]))
            ws.on("close", lambda: print(f"[WS CLOSED] {u}"))

        def on_response(response):
            try:
                if response.request.resource_type not in ("xhr", "fetch"):
                    return
                ct = response.headers.get("content-type", "")
                if "json" not in ct.lower():
                    return
                u = safe_url(response.url)
                if "pocketoption.com" not in urlsplit(response.url).netloc.lower():
                    return
                body = response.json()
                print("[HTTP JSON]", response.status, u, json.dumps(inspect_shape(body), ensure_ascii=False)[:5000])
            except Exception:
                return

        page.on("websocket", on_ws)
        page.on("response", on_response)
        if not page.url or "pocketoption.com" not in page.url:
            page.goto(START_URL, wait_until="domcontentloaded", timeout=60000)
        print("Browser ready:", safe_url(page.url))
        print("After login, open the OTC instrument and set its chart to 1 minute.")
        try:
            while True:
                if page.is_closed():
                    break
                time.sleep(1)
        except KeyboardInterrupt:
            pass
        finally:
            context.close()

if __name__ == "__main__":
    main()
