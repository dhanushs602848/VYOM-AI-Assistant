"""
VYOM Secure Credential Store.
Encrypts API keys at rest on Windows using DPAPI (CryptProtectData)
and never exposes plaintext secrets to the web frontend or logs.
"""
import base64
import ctypes
import ctypes.wintypes
import os
import sys
from typing import Iterable, Optional, Tuple


PLACEHOLDER_VALUES = {
    "",
    "your_gemini_api_key_here",
    "your_actual_gemini_api_key_here",
    "your_openweathermap_api_key_here",
    "your_groq_api_key_here",
    "your_openrouter_api_key_here",
}


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", ctypes.wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_byte)),
    ]


def _dpapi_protect(plaintext: str) -> str:
    """Encrypt string using Windows DPAPI for the current user."""
    raw = plaintext.encode("utf-8")
    if sys.platform != "win32":
        return "b64:" + base64.b64encode(raw).decode("ascii")

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(raw)
    in_blob = _DATA_BLOB(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_byte)))
    out_blob = _DATA_BLOB()

    if not crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        "VYOM Credential",
        None,
        None,
        None,
        0,
        ctypes.byref(out_blob),
    ):
        raise OSError("CryptProtectData failed")
    try:
        encrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        return "dpapi:" + base64.b64encode(encrypted).decode("ascii")
    finally:
        kernel32.LocalFree(out_blob.pbData)


def _dpapi_unprotect(stored: str) -> str:
    """Decrypt a DPAPI-protected string."""
    if not stored:
        return ""
    if stored.startswith("b64:"):
        return base64.b64decode(stored[4:]).decode("utf-8", errors="ignore")
    if not stored.startswith("dpapi:"):
        # Legacy plaintext value stored prior to DPAPI upgrade
        return stored
    if sys.platform != "win32":
        return ""

    raw = base64.b64decode(stored[6:])
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(raw)
    in_blob = _DATA_BLOB(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_byte)))
    out_blob = _DATA_BLOB()

    if not crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        0,
        ctypes.byref(out_blob),
    ):
        return ""
    try:
        decrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        return decrypted.decode("utf-8", errors="ignore")
    finally:
        kernel32.LocalFree(out_blob.pbData)


def mask_secret(value: str) -> str:
    """Return a masked representation suitable for UI display (never full key)."""
    val = (value or "").strip()
    if not val or val in PLACEHOLDER_VALUES:
        return ""
    if len(val) <= 8:
        return "•" * len(val)
    return f"{val[:4]}••••{val[-4:]}"


def is_placeholder(value: str, extra: Iterable[str] = ()) -> bool:
    val = (value or "").strip()
    return not val or val in PLACEHOLDER_VALUES or val in set(extra)


class CredentialStore:
    """Encrypted credential manager backed by SQLite user_settings + DPAPI."""

    @staticmethod
    def set_secret(key_name: str, plaintext: str) -> None:
        from backend.database.db_manager import db

        cleaned = (plaintext or "").strip()
        if is_placeholder(cleaned):
            db.delete_setting(key_name)
            return
        protected = _dpapi_protect(cleaned)
        db.set_setting(key_name, protected)

    @staticmethod
    def clear_secret(key_name: str) -> None:
        from backend.database.db_manager import db

        db.delete_setting(key_name)

    @staticmethod
    def get_secret(key_name: str, env_var: Optional[str] = None) -> Tuple[str, str]:
        """
        Return (plaintext_secret, source) where source is 'saved', 'env', or 'none'.
        """
        from backend.database.db_manager import db

        stored = db.get_setting(key_name)
        if stored:
            val = _dpapi_unprotect(stored).strip()
            if not is_placeholder(val):
                return val, "saved"

        if env_var:
            env_val = os.getenv(env_var, "").strip()
            if not is_placeholder(env_val):
                return env_val, "env"

        return "", "none"

    @staticmethod
    def get_masked_status(key_name: str, env_var: Optional[str] = None) -> dict:
        secret, source = CredentialStore.get_secret(key_name, env_var=env_var)
        return {
            "configured": bool(secret),
            "source": source,
            "masked": mask_secret(secret),
        }
