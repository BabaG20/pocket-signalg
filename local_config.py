"""Local-only secrets and runtime state. Never expose values to logs or UI."""
from __future__ import annotations
import json, os, secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENV_FILE = ROOT / ".env"
BRIDGE_KEY_FILE = ROOT / ".bridge-key"
BRIDGE_STATE_FILE = ROOT / "bridge-status.json"
SELECTION_FILE = ROOT / "bridge-selection.json"

def load_local_env() -> None:
    if not ENV_FILE.exists():
        return
    for raw in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key.replace("_", "").isalnum():
            os.environ.setdefault(key, value)

def bridge_key() -> str:
    if BRIDGE_KEY_FILE.exists():
        value = BRIDGE_KEY_FILE.read_text(encoding="utf-8").strip()
        if len(value) >= 40:
            return value
    value = secrets.token_urlsafe(48)
    BRIDGE_KEY_FILE.write_text(value, encoding="utf-8")
    try:
        os.chmod(BRIDGE_KEY_FILE, 0o600)
    except OSError:
        pass
    return value

def write_bridge_state(**updates) -> None:
    state = {}
    if BRIDGE_STATE_FILE.exists():
        try:
            state = json.loads(BRIDGE_STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            state = {}
    state.update(updates)
    BRIDGE_STATE_FILE.write_text(json.dumps(state, separators=(",", ":")), encoding="utf-8")

def read_bridge_state() -> dict:
    try:
        return json.loads(BRIDGE_STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"state": "NOT_STARTED", "last_event_at": None, "candles_received": 0}

def selected_symbol() -> str | None:
    try:
        value = json.loads(SELECTION_FILE.read_text(encoding="utf-8")).get("symbol")
        return value if isinstance(value, str) and value.strip() else None
    except Exception:
        return None

def set_selected_symbol(symbol: str) -> None:
    SELECTION_FILE.write_text(json.dumps({"symbol": symbol}), encoding="utf-8")
