"""
VYOM Windows Startup Registration (HKCU Run, standard user, zero admin rights).
"""
import sys
from pathlib import Path
from backend.config import is_frozen

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_RUN_NAME = "VYOM_AI_Assistant"


def build_startup_command() -> str:
    """Build exact startup command line launching VYOM in background tray mode."""
    if is_frozen():
        exe = Path(sys.executable).resolve()
        return f'"{exe}" --background'

    # Prefer pythonw.exe in source mode so no console window pops up on login
    py_exe = Path(sys.executable).resolve()
    pythonw = py_exe.with_name("pythonw.exe")
    launcher = pythonw if pythonw.exists() else py_exe
    main_py = Path(__file__).resolve().parent.parent.parent / "main.py"
    return f'"{launcher}" "{main_py}" --background'


def is_startup_enabled() -> bool:
    """Return True if VYOM is registered in HKCU Run."""
    if sys.platform != "win32":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, APP_RUN_NAME)
            return bool(val)
    except FileNotFoundError:
        return False
    except OSError:
        return False


def set_startup_enabled(enabled: bool) -> bool:
    """Enable or disable Windows startup registration cleanly without duplicates."""
    if sys.platform != "win32":
        return False
    import winreg
    if enabled:
        cmd = build_startup_command()
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH) as key:
            winreg.SetValueEx(key, APP_RUN_NAME, 0, winreg.REG_SZ, cmd)
        return True
    else:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, APP_RUN_NAME)
        except FileNotFoundError:
            pass
        return False
