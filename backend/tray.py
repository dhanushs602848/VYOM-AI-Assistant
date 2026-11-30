"""
VYOM System Tray Manager – Windows tray lifecycle and privacy controls.
"""
from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from backend.config import APP_FULL_NAME, resource_path


class VYOMSystemTray(QObject):
    open_dashboard_requested = Signal()
    toggle_floating_requested = Signal()
    activate_voice_requested = Signal()
    stop_listening_requested = Signal()
    toggle_pause_requested = Signal()
    quit_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._tray = None
        self._paused = False
        self._wake_listening = False
        self._notified_background = False

        if not QSystemTrayIcon.isSystemTrayAvailable():
            return

        icon_ico = resource_path("assets/branding/icon.ico")
        icon_png = resource_path("assets/branding/icon.png")
        icon_path = icon_ico if icon_ico.exists() else icon_png
        self._icon = QIcon(str(icon_path)) if icon_path.exists() else QIcon()

        self._tray = QSystemTrayIcon(self._icon, parent)
        self._tray.setToolTip(f"{APP_FULL_NAME} — Background Ready")
        self._build_menu()
        self._tray.activated.connect(self._on_activated)
        self._tray.show()

    def _build_menu(self):
        menu = QMenu()
        menu.setStyleSheet(
            "QMenu { background: #101625; color: #F8FAFC; border: 1px solid #1E293B; padding: 6px; }"
            "QMenu::item { padding: 7px 18px; border-radius: 6px; }"
            "QMenu::item:selected { background: rgba(0, 217, 255, 0.18); color: #00D9FF; }"
            "QMenu::separator { height: 1px; background: rgba(255,255,255,0.08); margin: 4px 8px; }"
        )

        self._act_open = QAction("Open VYOM Dashboard", menu)
        self._act_open.triggered.connect(self.open_dashboard_requested)
        menu.addAction(self._act_open)

        self._act_float = QAction("Show / Hide Floating Assistant", menu)
        self._act_float.triggered.connect(self.toggle_floating_requested)
        menu.addAction(self._act_float)

        self._act_voice = QAction("Activate Voice (Ctrl+Shift+V)", menu)
        self._act_voice.triggered.connect(self.activate_voice_requested)
        menu.addAction(self._act_voice)

        menu.addSeparator()

        self._act_stop_listen = QAction("Stop Listening", menu)
        self._act_stop_listen.triggered.connect(self.stop_listening_requested)
        menu.addAction(self._act_stop_listen)

        self._act_pause = QAction("Pause Assistant", menu)
        self._act_pause.triggered.connect(self.toggle_pause_requested)
        menu.addAction(self._act_pause)

        menu.addSeparator()

        self._act_quit = QAction("Quit VYOM Completely", menu)
        self._act_quit.triggered.connect(self.quit_requested)
        menu.addAction(self._act_quit)

        self._menu = menu
        self._tray.setContextMenu(menu)

    def _on_activated(self, reason):
        if reason in (
            QSystemTrayIcon.ActivationReason.DoubleClick,
            QSystemTrayIcon.ActivationReason.Trigger,
        ):
            self.open_dashboard_requested.emit()

    def update_status(self, state: str, wake_listening: bool, paused: bool):
        self._paused = paused
        self._wake_listening = wake_listening
        if not self._tray:
            return
        if paused:
            status = "Paused (Mic Off)"
        elif state == "listening":
            status = "Listening (Mic Active)"
        elif state == "speaking":
            status = "Speaking"
        elif state == "processing":
            status = "Processing"
        elif wake_listening:
            status = "Background Wake-Word Active"
        else:
            status = "Background Ready (Mic Off)"

        self._tray.setToolTip(f"VYOM — {status}")
        self._act_pause.setText("Resume Assistant" if paused else "Pause Assistant")
        self._act_stop_listen.setEnabled(wake_listening or state == "listening")

    def notify_minimized_to_tray(self):
        if self._tray and not self._notified_background:
            self._notified_background = True
            self._tray.showMessage(
                "VYOM Running in Background",
                "VYOM stays active in the system tray. Use Ctrl+Shift+V or the wake phrase to activate.",
                QSystemTrayIcon.MessageIcon.Information,
                3000,
            )

    def show_message(self, title: str, message: str):
        if self._tray:
            self._tray.showMessage(title, message, QSystemTrayIcon.MessageIcon.Information, 3500)

    def hide(self):
        if self._tray:
            self._tray.hide()
