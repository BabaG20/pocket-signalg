"""Server-side encrypted credential vault for PocketSignalG.

Uses authenticated encryption (Fernet: AES-128-CBC + HMAC-SHA256) with a key
loaded from POCKETSIGNALG_VAULT_KEY or a mode-0600 local ignored keyfile.
Secrets are NEVER logged, returned to clients, or bundled into the Android APK.
"""
from __future__ import annotations
import json
import os
import time
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

ROOT = Path(__file__).resolve().parent
DEFAULT_KEY_FILE = ROOT / ".vault-key"
DEFAULT_VAULT_FILE = ROOT / ".vault.enc"


def _key_path() -> Path:
    return Path(os.getenv("POCKETSIGNALG_VAULT_KEY_FILE", str(DEFAULT_KEY_FILE)))


def _vault_path() -> Path:
    return Path(os.getenv("POCKETSIGNALG_VAULT_FILE", str(DEFAULT_VAULT_FILE)))


def _get_or_create_key() -> bytes:
    env_key = os.getenv("POCKETSIGNALG_VAULT_KEY", "").strip()
    if env_key:
        raw = env_key.encode("utf-8")
        # Validate Fernet key format early
        Fernet(raw)
        return raw
    kp = _key_path()
    if kp.exists():
        raw = kp.read_bytes().strip()
        Fernet(raw)
        return raw
    key = Fernet.generate_key()
    kp.parent.mkdir(parents=True, exist_ok=True)
    kp.write_bytes(key)
    try:
        os.chmod(kp, 0o600)
    except OSError:
        pass
    return key


def _fernet() -> Fernet:
    return Fernet(_get_or_create_key())


def _read_all() -> dict[str, Any]:
    vp = _vault_path()
    if not vp.exists():
        return {}
    blob = vp.read_bytes()
    if not blob:
        return {}
    try:
        plaintext = _fernet().decrypt(blob)
    except InvalidToken as exc:
        raise RuntimeError("Credential vault decryption failed: invalid vault key or corrupted file.") from exc
    data = json.loads(plaintext.decode("utf-8"))
    return data if isinstance(data, dict) else {}


def _write_all(entries: dict[str, Any]) -> None:
    vp = _vault_path()
    vp.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(entries, separators=(",", ":")).encode("utf-8")
    encrypted = _fernet().encrypt(payload)
    tmp = vp.with_suffix(".tmp")
    tmp.write_bytes(encrypted)
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    tmp.replace(vp)


def store_secret(name: str, value: Any) -> None:
    key = (name or "").strip()
    if not key:
        raise ValueError("Secret name must be non-empty.")
    entries = _read_all()
    entries[key] = {"value": value, "updated_at": time.time()}
    _write_all(entries)


def load_secret(name: str) -> Any | None:
    key = (name or "").strip()
    if not key:
        return None
    entries = _read_all()
    item = entries.get(key)
    return item.get("value") if isinstance(item, dict) else None


def delete_secret(name: str) -> bool:
    key = (name or "").strip()
    entries = _read_all()
    if key not in entries:
        return False
    del entries[key]
    _write_all(entries)
    return True


def list_secret_names() -> list[dict[str, Any]]:
    """Return metadata only (never secret values)."""
    entries = _read_all()
    return [
        {"name": k, "updated_at": v.get("updated_at") if isinstance(v, dict) else None}
        for k, v in sorted(entries.items())
    ]
