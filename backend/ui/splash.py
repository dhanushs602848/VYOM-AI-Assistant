"""
VYOM Native Translucent Splash Screen.
Displays VYOM's official high-resolution transparent logo lockup, tagline,
and startup progress cleanly before the main desktop window finishes loading.
"""
from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QLabel, QProgressBar, QVBoxLayout, QWidget

from backend.config import APP_VERSION, build_brand_qicon, resource_path


class VYOMSplashScreen(QWidget):
    """Frameless dark-glass startup splash showing the official VYOM lockup."""

    WIDTH = 480
    HEIGHT = 440

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("VYOM")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.SplashScreen
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(self.WIDTH, self.HEIGHT)

        try:
            self.setWindowIcon(build_brand_qicon())
        except Exception:
            pass

        self._build_ui()
        self._center_on_screen()

        self._fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_anim.setDuration(220)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade_anim.finished.connect(self._finalize_close)
        self._dismissed = False
        self._finalized = False

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(36, 30, 36, 28)
        root.setSpacing(10)
        root.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._logo_lbl = QLabel(self)
        self._logo_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._logo_lbl.setStyleSheet("background: transparent;")
        logo_file = resource_path("assets/branding/vyom-logo.png")
        if not logo_file.exists():
            logo_file = resource_path("assets/branding/icon.png")
        if logo_file.exists():
            pm = QPixmap(str(logo_file))
            scaled = pm.scaled(
                206,
                206,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self._logo_lbl.setPixmap(scaled)
        root.addWidget(self._logo_lbl, alignment=Qt.AlignmentFlag.AlignCenter)

        title = QLabel("VYOM", self)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tf = QFont("Inter", 24, QFont.Weight.Bold)
        tf.setFamilies(["Inter", "Segoe UI", "Arial"])
        tf.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 7.0)
        title.setFont(tf)
        title.setStyleSheet("color: #F8FAFC; background: transparent; margin-top: 4px;")
        root.addWidget(title, alignment=Qt.AlignmentFlag.AlignCenter)

        tagline = QLabel("INTELLIGENCE BEYOND BOUNDARIES.", self)
        tagline.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sf = QFont("Inter", 8, QFont.Weight.DemiBold)
        sf.setFamilies(["Inter", "Segoe UI", "Arial"])
        sf.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2.4)
        tagline.setFont(sf)
        tagline.setStyleSheet("color: #A78BFA; background: transparent; margin-bottom: 10px;")
        root.addWidget(tagline, alignment=Qt.AlignmentFlag.AlignCenter)

        self._progress = QProgressBar(self)
        self._progress.setRange(0, 100)
        self._progress.setValue(20)
        self._progress.setTextVisible(False)
        self._progress.setFixedHeight(5)
        self._progress.setFixedWidth(260)
        self._progress.setStyleSheet(
            "QProgressBar { background: rgba(255,255,255,0.08); border-radius: 2px; border: none; }"
            "QProgressBar::chunk { border-radius: 2px; "
            "background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #8B5CF6, stop:0.55 #A78BFA, stop:1 #00D9FF); }"
        )
        root.addWidget(self._progress, alignment=Qt.AlignmentFlag.AlignCenter)

        self._status = QLabel(f"Initializing VYOM v{APP_VERSION}...", self)
        self._status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        f = QFont("Inter", 9)
        f.setFamilies(["Inter", "Segoe UI", "Arial"])
        self._status.setFont(f)
        self._status.setStyleSheet("color: #94A3B8; background: transparent;")
        root.addWidget(self._status, alignment=Qt.AlignmentFlag.AlignCenter)

    def _center_on_screen(self):
        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            x = geo.left() + (geo.width() - self.width()) // 2
            y = geo.top() + (geo.height() - self.height()) // 2
            self.move(x, y)

    def set_progress(self, value: int, message: str = ""):
        if self._finalized:
            return
        self._progress.setValue(max(0, min(100, int(value))))
        if message:
            self._status.setText(message)
        self.repaint()

    def finish_smooth(self):
        """Fade out and permanently dismiss the splash screen exactly once."""
        if self._dismissed:
            return
        self._dismissed = True
        self._progress.setValue(100)
        self._status.setText("Ready")
        self.repaint()
        self._fade_anim.stop()
        self._fade_anim.setStartValue(self.windowOpacity())
        self._fade_anim.setEndValue(0.0)
        QTimer.singleShot(90, self._fade_anim.start)
        # Hard guarantee dismissal even if OS compositor skips animation end signal
        QTimer.singleShot(520, self._finalize_close)

    def _finalize_close(self):
        if self._finalized:
            return
        self._finalized = True
        self._fade_anim.stop()
        self.hide()
        self.close()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self.rect().adjusted(2, 2, -2, -2)
        path = QPainterPath()
        path.addRoundedRect(rect, 22, 22)

        grad = QLinearGradient(0, 0, self.width(), self.height())
        grad.setColorAt(0.0, QColor(11, 14, 28, 248))
        grad.setColorAt(1.0, QColor(18, 20, 44, 248))
        p.fillPath(path, grad)

        border = QLinearGradient(0, 0, self.width(), self.height())
        border.setColorAt(0.0, QColor(139, 92, 246, 130))
        border.setColorAt(0.5, QColor(244, 182, 164, 95))
        border.setColorAt(1.0, QColor(56, 189, 248, 120))
        p.setPen(QPen(border, 1.4))
        p.drawPath(path)
