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
    def set_volume(level: int) -> bool:
        """Set system master volume (0-100) on Windows via CoreAudio COM."""
        level = max(0, min(100, int(level)))
        try:
            import sys
            if sys.platform != 'win32':
                return False
            ps_script = f"""
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
[Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioEndpointVolume {{
    int f(); int g(); int h(); int i();
    int SetMasterVolumeLevelScalar(float fLevel, Guid pguidEventContext);
    int j(); int GetMasterVolumeLevelScalar(out float pfLevel);
    int k(); int l(); int m(); int n();
    int SetMute([MarshalAs(UnmanagedType.Bool)] bool bMute, Guid pguidEventContext);
}}
[Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDevice {{ int Activate(ref Guid iid, int dwClsCtx, IntPtr pActivationParams, out IAudioEndpointVolume ppInterface); }}
[Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDeviceEnumerator {{ int GetDefaultAudioEndpoint(int dataFlow, int role, out IMMDevice ppEndpoint); }}
[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class MMDeviceEnumerator {{}}
public class VyomAudio {{
    public static void SetVol(float v) {{
        var en = (IMMDeviceEnumerator)(new MMDeviceEnumerator());
        IMMDevice dev; en.GetDefaultAudioEndpoint(0, 1, out dev);
        var iid = typeof(IAudioEndpointVolume).GUID;
        IAudioEndpointVolume ep; dev.Activate(ref iid, 23, IntPtr.Zero, out ep);
        ep.SetMasterVolumeLevelScalar(v, Guid.Empty);
    }}
}}
"@
[VyomAudio]::SetVol({level / 100.0:.2f}f)
"""
            res = subprocess.run(
                ['powershell', '-NoProfile', '-Command', ps_script],
                capture_output=True,
                timeout=8,
            )
            return res.returncode == 0
        except Exception as e:
            print(f"[SystemControl] Volume error: {e}")
            return False

    @staticmethod
    def get_username() -> str:
        return os.environ.get('USERNAME', os.environ.get('USER', 'User'))
