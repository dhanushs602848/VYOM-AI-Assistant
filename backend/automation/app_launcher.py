"""
VYOM App Launcher – allowlisted application launcher for Windows.
"""
import subprocess
import os
import sys


ALLOWED_APPS = {
    'notepad': ['notepad.exe'],
    'calculator': ['calc.exe'],
    'browser': None,  # Handled specially
    'file_explorer': ['explorer.exe'],
    'paint': ['mspaint.exe'],
    'camera': ['microsoft.windows.camera:'],  # UWP protocol
    'task_manager': ['taskmgr.exe'],
    'wordpad': ['wordpad.exe'],
}


class AppLauncher:

    @staticmethod
    def _run(cmd: list):
        try:
            subprocess.Popen(cmd, shell=False)
        except FileNotFoundError:
            # Try shell=True as fallback for Windows builtins
            subprocess.Popen(cmd, shell=True)

    @staticmethod
    def open_notepad():
        AppLauncher._run(['notepad.exe'])

    @staticmethod
    def open_calculator():
        AppLauncher._run(['calc.exe'])

    @staticmethod
    def open_browser():
        import webbrowser
        webbrowser.open('about:blank')

    @staticmethod
    def open_file_explorer():
        AppLauncher._run(['explorer.exe'])

    @staticmethod
    def open_paint():
        AppLauncher._run(['mspaint.exe'])

    @staticmethod
    def open_camera():
        try:
            subprocess.Popen(['start', 'microsoft.windows.camera:'], shell=True)
        except Exception as e:
            print(f"[AppLauncher] Camera error: {e}")

    @staticmethod
    def open_app(app_name: str) -> bool:
        """Open a known app by name. Returns True if launched."""
        name = app_name.lower().strip()
        if name in ALLOWED_APPS:
            cmd = ALLOWED_APPS[name]
            if cmd:
                AppLauncher._run(cmd)
                return True
            elif name == 'browser':
                AppLauncher.open_browser()
                return True
        return False
