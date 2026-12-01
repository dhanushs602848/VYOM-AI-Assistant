"""
VYOM Main App – PySide6 QMainWindow with QWebEngineView, background tray lifecycle & branding.
"""
from pathlib import Path
from PySide6.QtWidgets import QMainWindow, QWidget, QVBoxLayout
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtCore import QUrl, QTimer, Signal
from PySide6.QtGui import QIcon
from backend.config import APP_FULL_NAME, build_brand_qicon, resource_path
from backend.core.assistant import VYOMAssistant
from backend.bridge import VYOMBridge
from backend.event_manager import events
from backend.modules.reminders import RemindersModule


FRONTEND_DIST = resource_path("frontend/dist/index.html")
FRONTEND_DEV = resource_path("frontend/index.html")


class VYOMMainWindow(QMainWindow):
    minimized_to_tray = Signal()
    frontend_ready = Signal()

    def __init__(self, start_hidden: bool = False):
        super().__init__()
        self._force_quit = False
        self._start_hidden = start_hidden
        self._frontend_ready = False
        self._frontend_failed = False
        self.setWindowTitle(APP_FULL_NAME)
        self.setMinimumSize(1120, 700)
        self.resize(1400, 900)

        brand_icon = build_brand_qicon()
        if not brand_icon.isNull():
            self.setWindowIcon(brand_icon)

        self._setup_ui()
        self._setup_backend()
        self._setup_webengine()
        self._start_services()

    def _setup_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._web_view = QWebEngineView()
        layout.addWidget(self._web_view)

    def _setup_backend(self):
        self._assistant = VYOMAssistant()
        self._bridge = VYOMBridge(self._assistant)
        self._bridge.hideToTrayRequested.connect(self.hide_to_tray)
        self._bridge.minimizeWindowRequested.connect(self.showMinimized)

    def _setup_webengine(self):
        page = self._web_view.page()
        settings = page.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.AllowWindowActivationFromJavaScript, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.Accelerated2dCanvasEnabled, True)

        self._channel = QWebChannel(page)
        self._channel.registerObject("vyomBridge", self._bridge)
        page.setWebChannel(self._channel)

        self._web_view.loadFinished.connect(self._on_load_finished)
        self._load_frontend()

    def _load_frontend(self):
        dist_index = resource_path("frontend/dist/index.html")
        dev_index = resource_path("frontend/index.html")
        if dist_index.exists():
            url = QUrl.fromLocalFile(str(dist_index))
            print(f"[App] Loading production build: {dist_index}")
        elif dev_index.exists():
            url = QUrl.fromLocalFile(str(dev_index))
            print(f"[App] Loading dev frontend: {dev_index}")
        else:
            self._web_view.setHtml(self._fallback_html())
            print("[App] Frontend not built. Showing fallback UI.")
            return
        self._web_view.load(url)

    def _fallback_html(self) -> str:
        return """
<!DOCTYPE html>
<html>
<head><meta charset="UTF-8"><title>VYOM Setup</title>
<style>
body{background:#080B14;color:#F8FAFC;font-family:system-ui,sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;flex-direction:column;gap:20px}
.box{background:#141C2D;border:1px solid rgba(0,217,255,.3);border-radius:14px;padding:28px;max-width:480px}
code{background:#0d1420;padding:3px 7px;border-radius:4px;color:#A78BFA}
</style></head>
<body>
<h1 style="color:#00D9FF">VYOM</h1>
<div class="box"><p><strong>Frontend bundle not found.</strong></p>
<p>Run <code>cd frontend && npm install && npm run build</code> then restart VYOM.</p></div>
</body></html>
"""

    def _on_load_finished(self, success: bool):
        self._frontend_ready = True
        self._frontend_failed = not bool(success)
        if success:
            print("[App] Frontend loaded successfully.")
            self.frontend_ready.emit()
            from backend.database.db_manager import db
            if not self._start_hidden and db.get_setting("greet_on_start", "true") != "false":
                QTimer.singleShot(1200, self._bridge.greet)
        else:
            print("[App] Frontend load failed.")
            self.frontend_ready.emit()

    @property
    def is_frontend_ready(self) -> bool:
        return self._frontend_ready

    def _start_services(self):
        RemindersModule.start_polling(self._on_reminder_fired)

    def _on_reminder_fired(self, title: str, message: str):
        events.reminder_fired.emit(title, message)

    def show_and_focus(self):
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()

    def hide_to_tray(self):
        self.hide()
        self.minimized_to_tray.emit()

    def shutdown_services(self):
        self._force_quit = True
        RemindersModule.stop_polling()
        if hasattr(self, "_bridge") and self._bridge:
            self._bridge.shutdown()
        if hasattr(self, "_assistant") and self._assistant:
            self._assistant.shutdown()

    def closeEvent(self, event):
        """Hide to background tray when dashboard closes unless full quit requested."""
        if not self._force_quit:
            event.ignore()
            self.hide_to_tray()
            return
        self.shutdown_services()
        event.accept()
