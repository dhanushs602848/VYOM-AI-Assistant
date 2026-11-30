"""
VYOM Global Hotkey Listener (Windows RegisterHotKey: Ctrl+Shift+V).
Works system-wide while VYOM runs in the background without admin privileges.
"""
import ctypes
import sys
from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Signal

WM_HOTKEY = 0x0312
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
VK_V = 0x56
HOTKEY_ID = 1001


class _WinHotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, on_trigger):
        super().__init__()
        self._on_trigger = on_trigger

    def nativeEventFilter(self, eventType, message):
        if sys.platform == "win32" and eventType == b"windows_generic_MSG":
            class MSG(ctypes.Structure):
                _fields_ = [
                    ("hwnd", ctypes.c_void_p),
                    ("message", ctypes.c_uint),
                    ("wParam", ctypes.c_uintptr),
                    ("lParam", ctypes.c_ssize_t),
                    ("time", ctypes.c_uint),
                    ("pt_x", ctypes.c_long),
                    ("pt_y", ctypes.c_long),
                ]
            msg = MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                self._on_trigger()
        return False, 0


class GlobalHotkeyManager(QObject):
    triggered = Signal()

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self._app = app
        self._registered = False
        self._filter = None

    def register(self) -> bool:
        if sys.platform != "win32" or self._registered:
            return False
        try:
            ok = ctypes.windll.user32.RegisterHotKey(
                None,
                HOTKEY_ID,
                MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT,
                VK_V,
            )
            if ok:
                self._filter = _WinHotkeyFilter(self.triggered.emit)
                self._app.installNativeEventFilter(self._filter)
                self._registered = True
                return True
        except Exception as e:
            print(f"[Hotkey] RegisterHotKey warning: {e}")
        return False

    def unregister(self):
        if sys.platform == "win32" and self._registered:
            try:
                ctypes.windll.user32.UnregisterHotKey(None, HOTKEY_ID)
            except Exception:
                pass
            if self._filter:
                try:
                    self._app.removeNativeEventFilter(self._filter)
                except Exception:
                    pass
            self._registered = False
