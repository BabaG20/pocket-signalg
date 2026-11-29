"""Windows Credential Manager storage for PocketSignalG broker login.

Credentials are stored as a Windows Generic Credential, never in .env or source.
"""
from __future__ import annotations
import ctypes
from ctypes import wintypes
import json

TARGET = "PocketSignalG/PocketOption"
CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2

class CREDENTIALW(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD), ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR), ("Comment", wintypes.LPWSTR),
        ("LastWritten", wintypes.FILETIME), ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_byte)),
        ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD),
        ("Attributes", ctypes.c_void_p), ("TargetAlias", wintypes.LPWSTR),
        ("UserName", wintypes.LPWSTR),
    ]

_advapi = ctypes.WinDLL("Advapi32.dll", use_last_error=True)
_cred_write = _advapi.CredWriteW
_cred_write.argtypes = [ctypes.POINTER(CREDENTIALW), wintypes.DWORD]
_cred_write.restype = wintypes.BOOL
_cred_read = _advapi.CredReadW
_cred_read.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(CREDENTIALW))]
_cred_read.restype = wintypes.BOOL
_cred_free = _advapi.CredFree
_cred_free.argtypes = [ctypes.c_void_p]
_cred_delete = _advapi.CredDeleteW
_cred_delete.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
_cred_delete.restype = wintypes.BOOL

def save_credentials(email: str, password: str) -> None:
    if not email.strip() or not password:
        raise ValueError("Email and password are required.")
    blob = json.dumps({"email": email.strip(), "password": password}, ensure_ascii=False).encode("utf-16-le")
    buffer = (ctypes.c_byte * len(blob)).from_buffer_copy(blob)
    item = CREDENTIALW()
    item.Type = CRED_TYPE_GENERIC
    item.TargetName = TARGET
    item.Comment = "PocketSignalG local broker sign-in; stored in Windows Credential Manager"
    item.CredentialBlobSize = len(blob)
    item.CredentialBlob = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte))
    item.Persist = CRED_PERSIST_LOCAL_MACHINE
    item.UserName = email.strip()
    if not _cred_write(ctypes.byref(item), 0):
        raise ctypes.WinError(ctypes.get_last_error())

def load_credentials() -> dict | None:
    ptr = ctypes.POINTER(CREDENTIALW)()
    if not _cred_read(TARGET, CRED_TYPE_GENERIC, 0, ctypes.byref(ptr)):
        error = ctypes.get_last_error()
        if error == 1168:
            return None
        raise ctypes.WinError(error)
    try:
        item = ptr.contents
        raw = ctypes.string_at(item.CredentialBlob, item.CredentialBlobSize)
        data = json.loads(raw.decode("utf-16-le"))
        if not isinstance(data, dict) or not data.get("email") or not data.get("password"):
            return None
        return {"email": str(data["email"]), "password": str(data["password"])}
    finally:
        _cred_free(ptr)

def delete_credentials() -> bool:
    if _cred_delete(TARGET, CRED_TYPE_GENERIC, 0):
        return True
    error = ctypes.get_last_error()
    if error == 1168:
        return False
    raise ctypes.WinError(error)
