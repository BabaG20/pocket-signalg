"""Notification delivery queue & optional webhook/push hooks for PocketSignalG.

Stores all alerts in SQLite notifications table. External dispatch (Telegram Bot
or Firebase Cloud Messaging webhook) activates only when server env secrets are set.
"""
from __future__ import annotations
import json
import os
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError


def dispatch_telegram(title: str, body: str) -> tuple[bool, str]:
    token = os.getenv("POCKETSIGNALG_TELEGRAM_TOKEN", "").strip()
    chat_id = os.getenv("POCKETSIGNALG_TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        return False, "Telegram not configured"
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = json.dumps({"chat_id": chat_id, "text": f"[{title}]\n{body}"}).encode("utf-8")
    req = Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urlopen(req, timeout=6) as resp:
            return (200 <= resp.status < 300), f"HTTP {resp.status}"
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        return False, str(exc)[:180]


def dispatch_push_webhook(title: str, body: str, metadata: dict | None = None) -> tuple[bool, str]:
    hook = os.getenv("POCKETSIGNALG_PUSH_WEBHOOK_URL", "").strip()
    if not hook:
        return False, "Push webhook not configured"
    payload = json.dumps({"title": title, "body": body, "data": metadata or {}}).encode("utf-8")
    req = Request(hook, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urlopen(req, timeout=6) as resp:
            return (200 <= resp.status < 300), f"HTTP {resp.status}"
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        return False, str(exc)[:180]
