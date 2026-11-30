"""
VYOM – Intelligent AI Voice Assistant
Main entry point.
"""
import sys
import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables first
env_path = Path(__file__).parent / '.env'
if env_path.exists():
    load_dotenv(env_path)
else:
    example = Path(__file__).parent / '.env.example'
    if example.exists():
        load_dotenv(example)
        print("[VYOM] Warning: .env not found. Using .env.example. Please create a .env file with your credentials.")

# Qt environment setup (must be before PySide6 imports)
os.environ.setdefault('QTWEBENGINE_CHROMIUM_FLAGS', '--disable-logging')
os.environ.setdefault('QT_LOGGING_RULES', '*.debug=false;qt.webenginecontext.info=false')

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon

def main():
    # High DPI support
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setApplicationName("VYOM")
    app.setApplicationVersion("1.0.0")
    app.setOrganizationName("VYOM AI")

    # Set app icon if available
    icon_path = Path(__file__).parent / 'assets' / 'branding' / 'icon.png'
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))

    # Import here to avoid circular imports
    from backend.app import VYOMMainWindow

    window = VYOMMainWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == '__main__':
    main()
