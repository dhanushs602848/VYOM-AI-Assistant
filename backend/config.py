"""
VYOM Configuration & Resource Path Helpers.
Single source of truth for identity, paths, and packaged resource resolution.
"""
import os
import sys
from pathlib import Path

APP_NAME = "VYOM"
APP_FULL_NAME = "VYOM – Intelligent AI Voice Assistant"
APP_TAGLINE = "Intelligence Beyond Boundaries."
APP_VERSION = "1.0.0"
APP_ORG = "VYOM AI"
APP_USER_MODEL_ID = "VYOM.AI.Assistant.1.0"
SINGLE_INSTANCE_KEY = "VYOM_AI_ASSISTANT_SINGLE_INSTANCE_V1"


def is_frozen() -> bool:
    """Return True when running from a PyInstaller bundle."""
    return bool(getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"))


def get_bundle_root() -> Path:
    """Return root directory containing bundled read-only resources."""
    if is_frozen():
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


def resource_path(relative_path: str) -> Path:
    """Resolve a bundled resource path in both source and packaged modes."""
    return get_bundle_root() / relative_path


def build_brand_qicon(prefer_tray: bool = False):
    """Build a multi-resolution QIcon from VYOM's bundled branding assets."""
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QIcon

    icon = QIcon()
    candidates = [
        ("assets/branding/icon-tray.png", 32),
        ("assets/branding/icon-small.png", 64),
        ("assets/branding/vyom-logo.png", 713),
    ]
    if not prefer_tray:
        candidates = [
            ("assets/branding/icon-small.png", 64),
            ("assets/branding/vyom-logo.png", 713),
            ("assets/branding/icon-tray.png", 32),
        ]
    for rel, size in candidates:
        p = resource_path(rel)
        if p.exists():
            icon.addFile(str(p), QSize(size, size))

    ico = resource_path("assets/branding/icon.ico")
    if ico.exists():
        icon.addFile(str(ico))
    return icon


def get_data_dir() -> Path:
    """
    Return writable directory for user data (SQLite DB, logs, downloaded models).
    Uses VYOM_DATA_DIR if set, %LOCALAPPDATA%/VYOM when packaged, or repo ./data in dev.
    """
    override = os.getenv("VYOM_DATA_DIR", "").strip()
    if override:
        p = Path(override)
    elif is_frozen():
        local_app = os.getenv("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        p = Path(local_app) / "VYOM"
    else:
        p = Path(__file__).resolve().parent.parent / "data"
    p.mkdir(parents=True, exist_ok=True)
    return p


def get_models_dir() -> Path:
    """Return writable directory for optional local speech/wake-word models."""
    p = get_data_dir() / "models"
    p.mkdir(parents=True, exist_ok=True)
    return p


def get_total_ram_gb() -> float:
    """Best-effort detection of total system RAM in GB (no WMI dependency)."""
    try:
        if sys.platform == "win32":
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                return round(stat.ullTotalPhys / (1024 ** 3), 1)
    except Exception:
        pass
    return 16.0
