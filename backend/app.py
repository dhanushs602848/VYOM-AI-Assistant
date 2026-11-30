"""
VYOM Main App – PySide6 QMainWindow with QWebEngineView.
"""
import sys
import json
import os
from pathlib import Path

from PySide6.QtWidgets import QMainWindow, QApplication, QWidget, QVBoxLayout, QSplashScreen, QLabel
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEngineSettings, QWebEnginePage
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtCore import QUrl, Qt, QTimer, QSize, QThread
from PySide6.QtGui import QPixmap, QColor, QFont

from backend.core.assistant import VYOMAssistant
from backend.bridge import VYOMBridge
from backend.event_manager import events
from backend.modules.reminders import RemindersModule


BASE_DIR = Path(__file__).parent.parent
FRONTEND_DIST = BASE_DIR / 'frontend' / 'dist' / 'index.html'
FRONTEND_DEV = BASE_DIR / 'frontend' / 'index.html'


class VYOMMainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("VYOM – Intelligent AI Voice Assistant")
        self.setMinimumSize(1200, 750)
        self.resize(1400, 900)

        # Remove default title bar for custom frameless experience
        # self.setWindowFlags(Qt.FramelessWindowHint)  # optional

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

    def _setup_webengine(self):
        # Configure web engine settings
        page = self._web_view.page()
        settings = page.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.AllowWindowActivationFromJavaScript, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.Accelerated2dCanvasEnabled, True)

        # Set up QWebChannel
        self._channel = QWebChannel(page)
        self._channel.registerObject('vyomBridge', self._bridge)
        page.setWebChannel(self._channel)

        # Inject qwebchannel.js helper
        self._web_view.loadFinished.connect(self._on_load_finished)

        # Load frontend
        self._load_frontend()

    def _load_frontend(self):
        """Load the production build or development index."""
        if FRONTEND_DIST.exists():
            url = QUrl.fromLocalFile(str(FRONTEND_DIST))
            print(f"[App] Loading production build: {FRONTEND_DIST}")
        elif FRONTEND_DEV.exists():
            url = QUrl.fromLocalFile(str(FRONTEND_DEV))
            print(f"[App] Loading dev frontend: {FRONTEND_DEV}")
        else:
            # Inline fallback HTML
            self._web_view.setHtml(self._fallback_html())
            print("[App] Frontend not built. Showing fallback UI.")
            return
        self._web_view.load(url)

    def _fallback_html(self) -> str:
        return """
<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<style>
* { margin: 0; padding: 0; box-sizing: border-box; }
body {
    background: #080B14; color: #F8FAFC;
    font-family: system-ui, sans-serif;
    display: flex; align-items: center; justify-content: center;
    height: 100vh; flex-direction: column; gap: 24px;
}
h1 { font-size: 3rem; color: #00D9FF; }
p { color: #94A3B8; font-size: 1.1rem; }
.setup { background: #141C2D; border: 1px solid #00D9FF33; border-radius: 12px; padding: 32px; max-width: 500px; }
code { background: #0d1420; padding: 4px 8px; border-radius: 4px; color: #A78BFA; font-size: 0.9em; }
ol { margin: 16px 0 0 20px; line-height: 2; }
</style>
</head>
<body>
<h1>VYOM</h1>
<p>Intelligence Beyond Boundaries</p>
<div class="setup">
<p><strong>Frontend not built yet.</strong></p>
<ol>
<li>Open a terminal in the project folder</li>
<li>Run <code>cd frontend && npm install</code></li>
<li>Run <code>npm run build</code></li>
<li>Restart VYOM</li>
</ol>
<br>
<p>Or for development: <code>npm run dev</code> and set DEV_MODE=true</p>
</div>
</body>
</html>
"""

    def _on_load_finished(self, success: bool):
        if success:
            print("[App] Frontend loaded successfully.")
            from backend.database.db_manager import db
            if db.get_setting('greet_on_start', 'true') != 'false':
                # Trigger initial greeting after a short delay
                QTimer.singleShot(1500, self._bridge.greet)
        else:
            print("[App] Frontend load failed.")

    def _start_services(self):
        """Start background services."""
        from backend.modules.reminders import RemindersModule
        RemindersModule.start_polling(self._on_reminder_fired)

    def _on_reminder_fired(self, title: str, message: str):
        events.reminder_fired.emit(title, message)

    def closeEvent(self, event):
        """Clean shutdown."""
        RemindersModule.stop_polling()
        if hasattr(self, '_bridge') and self._bridge:
            self._bridge.shutdown()
        if hasattr(self._assistant, '_tts') and self._assistant._tts:
            self._assistant._tts.shutdown()
        event.accept()
