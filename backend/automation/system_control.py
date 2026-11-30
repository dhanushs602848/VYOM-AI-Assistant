"""
VYOM System Control – safe system operations with confirmation for destructive actions.
"""
import os
import datetime
import subprocess
from pathlib import Path

try:
    import pyautogui
    PYAUTOGUI_AVAILABLE = True
except ImportError:
    PYAUTOGUI_AVAILABLE = False


class SystemControl:

    @staticmethod
    def get_time() -> str:
        return datetime.datetime.now().strftime('%I:%M %p')

    @staticmethod
    def get_date() -> str:
        return datetime.datetime.now().strftime('%A, %B %d, %Y')

    @staticmethod
    def take_screenshot(save_dir: str = None) -> str:
        """Take a screenshot and return the saved path."""
        if not PYAUTOGUI_AVAILABLE:
            return "Screenshot not available (pyautogui not installed)."
        try:
            screenshots_dir = Path(save_dir) if save_dir else Path.home() / 'Pictures' / 'VYOM'
            screenshots_dir.mkdir(parents=True, exist_ok=True)
            timestamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
            path = screenshots_dir / f'vyom_screenshot_{timestamp}.png'
            img = pyautogui.screenshot()
            img.save(str(path))
            return str(path)
        except Exception as e:
            return f"Screenshot failed: {e}"

    @staticmethod
    def lock_screen():
        """Lock the Windows screen."""
        try:
            subprocess.run(['rundll32.exe', 'user32.dll,LockWorkStation'], check=True)
        except Exception as e:
            print(f"[SystemControl] Lock error: {e}")

    @staticmethod
    def set_volume(level: int):
        """Set system volume (0-100). Windows only."""
        level = max(0, min(100, level))
        try:
            # Use nircmd if available, otherwise PowerShell
            script = f"""
$obj = New-Object -ComObject WScript.Shell
$obj.SendKeys([char]173) # Mute
Add-Type -TypeDefinition @"
using System.Runtime.InteropServices;
public class Audio {{
    [DllImport("winmm.dll")] public static extern int waveOutSetVolume(IntPtr h, uint v);
}}
"@
[Audio]::waveOutSetVolume([IntPtr]::Zero, {int(level / 100 * 0xFFFF) | (int(level / 100 * 0xFFFF) << 16)})
"""
            subprocess.run(
                ['powershell', '-Command', f'[Audio]::waveOutSetVolume(0, {level})'],
                capture_output=True
            )
        except Exception as e:
            print(f"[SystemControl] Volume error: {e}")

    @staticmethod
    def get_username() -> str:
        return os.environ.get('USERNAME', os.environ.get('USER', 'User'))
