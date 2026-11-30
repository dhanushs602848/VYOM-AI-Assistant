"""
Hari Om 

VYOM – Intelligent AI Voice Assistant
Main Windows desktop entry point with single-instance protection,
system tray lifecycle, global hotkey, and floating bottom-left assistant.
"""
import argparse
import ctypes
import os
import sys
from pathlib import Path
from dotenv import load_dotenv

from backend.config import (
    APP_NAME,
    APP_ORG,
    APP_USER_MODEL_ID,
    APP_VERSION,
    build_brand_qicon,
    resource_path,
)

# Load environment variables (never bundles .env into frozen package)
env_path = Path(__file__).resolve().parent / ".env"
if env_path.exists():
    load_dotenv(env_path)
else:
    example = resource_path(".env.example")
    if example.exists():
        load_dotenv(example)

# Windows taskbar identity (must happen before QApplication)
if sys.platform == "win32":
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception:
        pass

os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-logging")
os.environ.setdefault("QT_LOGGING_RULES", "*.debug=false;qt.webenginecontext.info=false")

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from backend.app import VYOMMainWindow
from backend.system.hotkey import GlobalHotkeyManager
from backend.system.single_instance import SingleInstanceManager
from backend.tray import VYOMSystemTray
from backend.ui.floating_widget import FloatingAssistantWidget
from backend.ui.splash import VYOMSplashScreen


def _parse_args(argv):
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--background", action="store_true")
    parser.add_argument("--minimized", action="store_true")
    args, _ = parser.parse_known_args(argv)
    return args


def main():
    args = _parse_args(sys.argv[1:])
    start_hidden = bool(args.background or args.minimized)

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName(APP_ORG)
    app.setQuitOnLastWindowClosed(False)

    brand_icon = build_brand_qicon()
    if not brand_icon.isNull():
        app.setWindowIcon(brand_icon)

    # Single-instance guard
    single_instance = SingleInstanceManager()
    if single_instance.try_notify_existing("SHOW"):
        print("[VYOM] Existing instance detected; focusing active window.")
        sys.exit(0)
    single_instance.start_listening()

    splash = None
    if not start_hidden:
        splash = VYOMSplashScreen()
        splash.show()
        splash.set_progress(25, "Initializing VYOM services & voice pipeline...")

    window = VYOMMainWindow(start_hidden=start_hidden)
    if splash:
        splash.set_progress(65, "Loading workspace & assistant interface...")
    tray = VYOMSystemTray(parent=app)
    floating = FloatingAssistantWidget()
    hotkey = GlobalHotkeyManager(app)
    hotkey.register()

    pending_confirm_id = [None]
    is_paused = [False]

    def _sync_tray_status(state: str = None):
        st = state or window._assistant.state
        wake_listening = False
        if window._bridge._wake_word_manager:
            wake_listening = window._bridge._wake_word_manager.get_status().get("listening", False)
        tray.update_status(st, wake_listening, is_paused[0])

    def _activate_floating_and_mic(phrase: str = ""):
        if is_paused[0]:
            tray.show_message("VYOM Paused", "Resume VYOM before activating voice.")
            return
        floating.show_for_activation(phrase)
        window._bridge.activateMicrophone()

    def _toggle_floating():
        if floating.isVisible():
            floating.hide()
        else:
            floating.set_state(window._assistant.state, "VYOM Ready. Speak or type below.")
            floating.set_expanded(True)
            floating.show_smooth()

    def _toggle_pause():
        paused = not is_paused[0]
        is_paused[0] = paused
        window._bridge.setAppPaused(paused)
        floating.set_state("idle", "Assistant paused." if paused else "Assistant resumed.")
        _sync_tray_status()

    def _quit_completely():
        hotkey.unregister()
        single_instance.close()
        floating.hide()
        tray.hide()
        window.shutdown_services()
        app.quit()

    # Wire window <-> tray <-> floating <-> bridge
    single_instance.activate_requested.connect(lambda _msg: window.show_and_focus())
    tray.open_dashboard_requested.connect(window.show_and_focus)
    tray.toggle_floating_requested.connect(_toggle_floating)
    tray.activate_voice_requested.connect(lambda: _activate_floating_and_mic(""))
    tray.stop_listening_requested.connect(window._bridge.stopListening)
    tray.toggle_pause_requested.connect(_toggle_pause)
    tray.quit_requested.connect(_quit_completely)

    hotkey.triggered.connect(lambda: _activate_floating_and_mic("Hotkey"))
    window.minimized_to_tray.connect(tray.notify_minimized_to_tray)

    bridge = window._bridge
    bridge.wakeWordTriggered.connect(lambda phrase: floating.show_for_activation(phrase))
    bridge.showFloatingRequested.connect(_toggle_floating)
    bridge.quitApplicationRequested.connect(_quit_completely)
    bridge.assistantStateChanged.connect(lambda s: (floating.set_state(s), _sync_tray_status(s)))
    bridge.speechRecognized.connect(lambda txt: floating.set_message(f"Heard: {txt}"))
    bridge.assistantResponse.connect(lambda txt: floating.set_message(txt))
    bridge.audioLevelChanged.connect(floating.set_audio_level)
    bridge.wakeWordStatusLoaded.connect(lambda _j: _sync_tray_status())
    bridge.appPausedChanged.connect(lambda p: (is_paused.__setitem__(0, p), _sync_tray_status()))

    def _on_confirmation(action_id: str, title: str, msg: str):
        pending_confirm_id[0] = action_id
        floating.show_confirmation(f"{title}: {msg}")

    window._assistant.confirmation_requested.connect(_on_confirmation)

    floating.mic_toggled.connect(
        lambda: bridge.stopMicrophone() if window._assistant.state == "listening" else bridge.activateMicrophone()
    )
    floating.stop_speaking_requested.connect(bridge.stopSpeaking)
    floating.text_submitted.connect(bridge.sendTextMessage)
    floating.open_dashboard_requested.connect(window.show_and_focus)
    floating.confirm_action_requested.connect(
        lambda accepted: pending_confirm_id[0] and bridge.confirmAction(pending_confirm_id[0], accepted)
    )

    _sync_tray_status("idle")
    if start_hidden:
        tray.notify_minimized_to_tray()
    else:
        shown = [False]
        def _reveal_main():
            if shown[0]:
                return
            shown[0] = True
            window.show()
            if splash:
                splash.finish_smooth()
        window.frontend_ready.connect(_reveal_main)
        QTimer.singleShot(4500, _reveal_main)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
