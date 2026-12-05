"""Read-only Pocket Option Playwright bridge.

The user logs in manually or uses credentials saved in Windows Credential Manager.
The bridge never reads, stores or logs cookies, tokens, SSIDs or raw market frames.
"""
from __future__ import annotations
import json, time, re
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

from playwright.sync_api import sync_playwright
from local_config import bridge_key, read_bridge_state, selected_symbol, write_bridge_state
from market_adapter import decode_frame, extract_verified_candles, shape_summary, trusted_market_host
from credential_store import load_credentials

ROOT = Path(__file__).resolve().parent
PROFILE = ROOT / ".pocketoption-browser-profile"
START_URL = "https://pocketoption.com/en/"
INGEST_URL = "http://127.0.0.1:8765/api/bridge/ingest"

def log(*parts):
    print(*parts, flush=True)

def safe_url(value: str) -> str:
    p = urlsplit(value)
    return f"{p.scheme}://{p.netloc}"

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

def attempt_auto_login(page):
    """Fill a detected Pocket Option login form without exposing credentials."""
    credentials = load_credentials()
    if not credentials:
        log("[LOGIN] No saved credentials; manual sign-in is available.")
        return
    try:
        page.wait_for_timeout(1800)
        if "pocketoption.com" not in (urlsplit(page.url).hostname or ""):
            return
        password_fields = page.locator('input[type="password"]')
        if password_fields.count() == 0:
            # Only follow a clearly labelled login/sign-in control.
            controls = page.get_by_text(re.compile(r"^(log in|login|sign in)$", re.I))
            for i in range(min(controls.count(), 5)):
                try:
                    if controls.nth(i).is_visible():
                        controls.nth(i).click(timeout=1800)
                        page.wait_for_timeout(1200)
                        break
                except Exception:
                    continue
            password_fields = page.locator('input[type="password"]')
        if password_fields.count() == 0:
            log("[LOGIN] No login form detected; continue with the current browser session.")
            return

        email_field = page.locator('input[type="email"]')
        if email_field.count() == 0:
            candidates = page.locator('input:not([type="password"]):not([type="hidden"])')
            for i in range(min(candidates.count(), 12)):
                item = candidates.nth(i)
                try:
                    if not item.is_visible() or not item.is_enabled():
                        continue
                    meta = " ".join(filter(None, [
                        item.get_attribute("name"), item.get_attribute("placeholder"),
                        item.get_attribute("autocomplete"), item.get_attribute("type")
                    ])).lower()
                    if any(word in meta for word in ("email", "login", "user")):
                        email_field = item
                        break
                except Exception:
                    continue
        if email_field.count() == 0:
            log("[LOGIN] Password form found, but email field was not safely identified; manual sign-in required.")
            return

        email_field.first.fill(credentials["email"], timeout=5000)
        password_fields.first.fill(credentials["password"], timeout=5000)
        submit = page.locator('button[type="submit"], input[type="submit"]')
        if submit.count() == 0:
            submit = page.get_by_role("button", name=re.compile(r"(log in|login|sign in)", re.I))
        if submit.count() == 0:
            log("[LOGIN] Credentials filled; submit control not identified. Please review the page.")
            return
        submit.first.click(timeout=5000)
        page.wait_for_timeout(3500)
        if page.locator('input[type="password"]').count() > 0:
            log("[LOGIN] Sign-in may require CAPTCHA, 2FA, or a manual check.")
        else:
            log("[LOGIN] Sign-in form submitted; verify the account page is open.")
    except Exception as exc:
        # Do not print exception text; browser errors may include sensitive page details.
        log("[LOGIN] Automatic sign-in could not complete; use manual sign-in in Edge.")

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
    if "".join(ch for ch in candidate["symbol"].lower() if ch.isalnum()) != "".join(ch for ch in selected.lower() if ch.isalnum()):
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
    log("Saved credentials are read from Windows Credential Manager only.")
    log("No credentials, cookies, tokens, SSIDs or raw frames are collected or logged.")
    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE), channel="msedge", headless=False,
            args=["--disable-features=msEdgeSidebarV2"],
            viewport={"width": 1440, "height": 900},
        )
        seen_ws_ids = set()
        seen_pages = set()

        def attach_page(page):
            if id(page) in seen_pages:
                return
            seen_pages.add(id(page))
            log("[PAGE]", safe_url(page.url) if page.url else "about:blank")

            def on_ws(ws):
                host = (urlsplit(ws.url).hostname or "").lower()
                # Use object identity, not origin: one host may expose multiple
                # independent sockets on different paths.
                socket_id = id(ws)
                if socket_id in seen_ws_ids:
                    return
                seen_ws_ids.add(socket_id)
                log("[WS SEEN]", host or "unknown-host")
                if not trusted_market_host(host):
                    log("[WS SKIPPED] Untrusted host; no frames inspected.")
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
                    if host:
                        log("[HTTP SEEN]", host, response.request.resource_type, ctype or "unknown-type")
                    if not trusted_market_host(host) or "json" not in ctype:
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
        # Keep the bridge alive if Pocket Option is temporarily unreachable.
        # The previous unconditional page.goto() raised on timeout and left the
        # API stuck in STARTING. Retry navigation without terminating capture.
        loaded = "pocketoption.com" in (urlsplit(page.url).hostname or "")
        if not loaded:
            try:
                page.goto(START_URL, wait_until="domcontentloaded", timeout=20000)
                loaded = "pocketoption.com" in (urlsplit(page.url).hostname or "")
            except Exception:
                write_bridge_state(
                    state="WAITING_FOR_MARKET",
                    ready_at=time.time(),
                    reason="Pocket Option page is unreachable; bridge will retry automatically.",
                )
                log("[WAIT] Pocket Option did not respond; bridge remains active and will retry.")
        if loaded:
            write_bridge_state(state="WAITING_FOR_MARKET", ready_at=time.time(), reason=None)
            log("[READY]", safe_url(page.url))
            attempt_auto_login(page)
        next_retry = time.time() + 30
        login_attempted = loaded
        try:
            while any(not item.is_closed() for item in context.pages):
                time.sleep(1)
                if page.is_closed():
                    continue
                current_host = (urlsplit(page.url).hostname or "").lower()
                if "pocketoption.com" in current_host and not login_attempted:
                    write_bridge_state(state="WAITING_FOR_MARKET", ready_at=time.time(), reason=None)
                    log("[READY]", safe_url(page.url))
                    attempt_auto_login(page)
                    login_attempted = True
                elif current_host not in ("",) and "pocketoption.com" not in current_host:
                    login_attempted = False
                if current_host in ("",) and time.time() >= next_retry:
                    try:
                        page.goto(START_URL, wait_until="domcontentloaded", timeout=20000)
                        current_host = (urlsplit(page.url).hostname or "").lower()
                        if "pocketoption.com" in current_host:
                            write_bridge_state(state="WAITING_FOR_MARKET", ready_at=time.time(), reason=None)
                            log("[READY]", safe_url(page.url))
                            attempt_auto_login(page)
                            login_attempted = True
                    except Exception:
                        write_bridge_state(
                            state="WAITING_FOR_MARKET",
                            reason="Pocket Option remains unreachable; automatic retry is active.",
                        )
                        log("[WAIT] Pocket Option still unreachable; next retry in 30 seconds.")
                    next_retry = time.time() + 30
        except KeyboardInterrupt:
            pass
        finally:
            write_bridge_state(state="STOPPED", stopped_at=time.time())
            context.close()

if __name__ == "__main__":
    main()

