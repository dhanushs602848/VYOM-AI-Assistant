"""
VYOM Bottom-Left Floating Assistant Widget.
Lightweight, hardware-friendly native PySide6 translucent floating interface
that appears automatically on wake-word activation and supports all 8 states.
"""
from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPropertyAnimation,
    QRect,
    QRectF,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from backend.config import resource_path


STATE_META = {
    "idle":         ("IDLE",         "#00D9FF"),
    "activating":   ("ACTIVATING",   "#00D9FF"),
    "listening":    ("LISTENING",    "#00D9FF"),
    "processing":   ("PROCESSING",   "#8B5CF6"),
    "speaking":     ("SPEAKING",     "#A78BFA"),
    "confirmation": ("CONFIRM",      "#F59E0B"),
    "error":        ("ERROR",        "#EF4444"),
    "success":      ("DONE",         "#10B981"),
}


class _OrbBadge(QWidget):
    """Paints the exact official VYOM logo surrounded by an audio-reactive state ring."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(48, 48)
        self._state = "idle"
        self._level = 0.0
        self._pulse_phase = 0.0
        logo_file = resource_path("assets/branding/vyom-logo.png")
        if not logo_file.exists():
            logo_file = resource_path("assets/branding/icon.png")
        self._pixmap = QPixmap(str(logo_file)) if logo_file.exists() else None
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(45)
        self._anim_timer.timeout.connect(self._tick)

    def set_state(self, state: str):
        self._state = state
        if state in ("activating", "listening", "processing", "speaking"):
            if not self._anim_timer.isActive():
                self._anim_timer.start()
        else:
            self._anim_timer.stop()
            self._pulse_phase = 0.0
        self.update()

    def set_level(self, level: float):
        self._level = max(0.0, min(1.0, float(level)))
        self.update()

    def _tick(self):
        self._pulse_phase = (self._pulse_phase + 0.16) % 6.283
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        _, hex_col = STATE_META.get(self._state, ("IDLE", "#00D9FF"))
        col = QColor(hex_col)

        cx, cy = self.width() / 2.0, self.height() / 2.0
        ring_r = 21.0 + (self._level * 2.5 if self._state in ("listening", "speaking") else 0.0)
        glow_col = QColor(col)
        glow_col.setAlpha(85 + int(self._level * 120))
        p.setPen(QPen(glow_col, 2.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QRectF(cx - ring_r, cy - ring_r, ring_r * 2, ring_r * 2))

        if self._pixmap and not self._pixmap.isNull():
            # Preserve exact aspect ratio and full uncropped artwork inside ring
            box = 28
            scaled = self._pixmap.scaled(
                box, box,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = int(cx - scaled.width() / 2)
            y = int(cy - scaled.height() / 2)
            p.drawPixmap(x, y, scaled)
        else:
            p.setBrush(col)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QRectF(cx - 14, cy - 14, 28, 28))


class FloatingAssistantWidget(QWidget):
    """Branded bottom-left floating assistant panel."""

    mic_toggled = Signal()
    stop_speaking_requested = Signal()
    text_submitted = Signal(str)
    open_dashboard_requested = Signal()
    dismiss_requested = Signal()
    confirm_action_requested = Signal(bool)

    COMPACT_WIDTH = 360
    COMPACT_HEIGHT = 128
    EXPANDED_WIDTH = 410
    EXPANDED_HEIGHT = 310

    def __init__(self, parent=None):
        super().__init__(parent)
        self._state = "idle"
        self._expanded = False
        self._drag_pos = None
        self._custom_offset = None  # QPoint offset from bottom-left if user drags it
        self._monitor_index = -1  # -1 = primary/cursor screen
        self._pending_confirm_id = None

        self.setWindowTitle("VYOM Assistant")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._auto_hide_timer = QTimer(self)
        self._auto_hide_timer.setSingleShot(True)
        self._auto_hide_timer.timeout.connect(self._on_auto_hide)

        self._opacity_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._opacity_anim.setDuration(180)
        self._opacity_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._build_ui()
        self.setFixedSize(self.COMPACT_WIDTH, self.COMPACT_HEIGHT)

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # Top row: logo badge + title/state + actions
        top = QHBoxLayout()
        top.setSpacing(10)

        self._orb = _OrbBadge(self)
        top.addWidget(self._orb)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)

        header_line = QHBoxLayout()
        header_line.setSpacing(8)
        self._lbl_brand = QLabel("VYOM")
        f_brand = QFont()
        f_brand.setFamilies(["Space Grotesk", "Segoe UI", "Arial"])
        f_brand.setPointSize(11)
        f_brand.setWeight(QFont.Weight.Bold)
        self._lbl_brand.setFont(f_brand)
        self._lbl_brand.setStyleSheet("color: #F8FAFC; background: transparent;")
        header_line.addWidget(self._lbl_brand)

        self._lbl_state = QLabel("IDLE")
        f_state = QFont()
        f_state.setFamilies(["Inter", "Segoe UI", "Arial"])
        f_state.setPointSize(8)
        f_state.setWeight(QFont.Weight.Bold)
        self._lbl_state.setFont(f_state)
        self._lbl_state.setStyleSheet(
            "color: #00D9FF; background: rgba(0,217,255,0.14); "
            "border: 1px solid rgba(0,217,255,0.35); border-radius: 8px; padding: 1px 7px;"
        )
        header_line.addWidget(self._lbl_state)
        header_line.addStretch()
        title_col.addLayout(header_line)

        self._lbl_mic_privacy = QLabel("Mic inactive")
        f_small = QFont()
        f_small.setFamilies(["Inter", "Segoe UI", "Arial"])
        f_small.setPointSize(8)
        self._lbl_mic_privacy.setFont(f_small)
        self._lbl_mic_privacy.setStyleSheet("color: #94A3B8; background: transparent;")
        title_col.addWidget(self._lbl_mic_privacy)

        top.addLayout(title_col, 1)

        btn_style = (
            "QPushButton { background: rgba(255,255,255,0.06); color: #CBD5E1; "
            "border: 1px solid rgba(255,255,255,0.10); border-radius: 7px; font-size: 11px; padding: 4px 8px; }"
            "QPushButton:hover { background: rgba(0,217,255,0.18); color: #00D9FF; border-color: rgba(0,217,255,0.45); }"
        )

        self._btn_expand = QPushButton("Expand")
        self._btn_expand.setToolTip("Toggle compact / expanded view")
        self._btn_expand.setStyleSheet(btn_style)
        self._btn_expand.clicked.connect(self.toggle_expanded)
        top.addWidget(self._btn_expand)

        self._btn_open = QPushButton("Open")
        self._btn_open.setToolTip("Open full VYOM dashboard")
        self._btn_open.setStyleSheet(btn_style)
        self._btn_open.clicked.connect(self.open_dashboard_requested)
        top.addWidget(self._btn_open)

        self._btn_close = QPushButton("X")
        self._btn_close.setFixedWidth(28)
        self._btn_close.setToolTip("Dismiss floating assistant")
        self._btn_close.setStyleSheet(btn_style)
        self._btn_close.clicked.connect(self.dismiss)
        top.addWidget(self._btn_close)

        root.addLayout(top)

        # Command / transcript / status message
        self._lbl_message = QLabel("Say 'Namaste Vyom' or click Speak.")
        self._lbl_message.setWordWrap(True)
        f_msg = QFont()
        f_msg.setFamilies(["Inter", "Segoe UI", "Arial"])
        f_msg.setPointSize(9)
        self._lbl_message.setFont(f_msg)
        self._lbl_message.setStyleSheet("color: #E2E8F0; background: transparent;")
        self._lbl_message.setMaximumHeight(96)
        root.addWidget(self._lbl_message)

        # Confirmation buttons (only visible in CONFIRMATION state)
        self._confirm_row = QHBoxLayout()
        self._confirm_row.setSpacing(8)
        self._btn_confirm_yes = QPushButton("Confirm Action")
        self._btn_confirm_yes.setStyleSheet(
            "QPushButton { background: #F59E0B; color: #080B14; font-weight: 700; "
            "border-radius: 8px; padding: 6px 14px; font-size: 11px; }"
            "QPushButton:hover { background: #FBBF24; }"
        )
        self._btn_confirm_yes.clicked.connect(lambda: self._handle_confirm(True))
        self._btn_confirm_no = QPushButton("Cancel")
        self._btn_confirm_no.setStyleSheet(btn_style)
        self._btn_confirm_no.clicked.connect(lambda: self._handle_confirm(False))
        self._confirm_row.addWidget(self._btn_confirm_yes)
        self._confirm_row.addWidget(self._btn_confirm_no)
        self._confirm_row.addStretch()
        self._confirm_container = QWidget(self)
        self._confirm_container.setLayout(self._confirm_row)
        self._confirm_container.setVisible(False)
        root.addWidget(self._confirm_container)

        # Expanded input row
        self._input_container = QWidget(self)
        inp_layout = QHBoxLayout(self._input_container)
        inp_layout.setContentsMargins(0, 0, 0, 0)
        inp_layout.setSpacing(8)
        self._input = QLineEdit(self)
        self._input.setPlaceholderText("Ask VYOM anything...")
        self._input.setStyleSheet(
            "QLineEdit { background: #141C2D; color: #F8FAFC; border: 1px solid rgba(255,255,255,0.12); "
            "border-radius: 10px; padding: 7px 12px; font-size: 12px; }"
            "QLineEdit:focus { border-color: #00D9FF; }"
        )
        self._input.returnPressed.connect(self._submit_text)
        inp_layout.addWidget(self._input, 1)

        self._btn_send = QPushButton("Send")
        self._btn_send.setStyleSheet(
            "QPushButton { background: #00D9FF; color: #080B14; font-weight: 700; "
            "border-radius: 10px; padding: 7px 12px; font-size: 11px; }"
            "QPushButton:hover { background: #38BDF8; }"
        )
        self._btn_send.clicked.connect(self._submit_text)
        inp_layout.addWidget(self._btn_send)
        self._input_container.setVisible(False)
        root.addWidget(self._input_container)

        # Bottom controls row (Mic + Stop Speaking)
        controls = QHBoxLayout()
        controls.setSpacing(8)
        self._btn_mic = QPushButton("Speak")
        self._btn_mic.setStyleSheet(
            "QPushButton { background: rgba(0,217,255,0.16); color: #00D9FF; font-weight: 600; "
            "border: 1px solid rgba(0,217,255,0.35); border-radius: 8px; padding: 5px 12px; font-size: 11px; }"
            "QPushButton:hover { background: rgba(0,217,255,0.28); }"
        )
        self._btn_mic.clicked.connect(self.mic_toggled)
        controls.addWidget(self._btn_mic)

        self._btn_stop_tts = QPushButton("Stop Speaking")
        self._btn_stop_tts.setStyleSheet(btn_style)
        self._btn_stop_tts.setVisible(False)
        self._btn_stop_tts.clicked.connect(self.stop_speaking_requested)
        controls.addWidget(self._btn_stop_tts)

        controls.addStretch()
        root.addLayout(controls)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        path = QPainterPath()
        path.addRoundedRect(rect, 18, 18)

        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        grad.setColorAt(0.0, QColor(14, 20, 36, 242))
        grad.setColorAt(1.0, QColor(8, 11, 20, 245))
        p.fillPath(path, grad)

        _, hex_col = STATE_META.get(self._state, ("IDLE", "#00D9FF"))
        border_col = QColor(hex_col)
        border_col.setAlpha(130)
        p.setPen(QPen(border_col, 1.5))
        p.drawPath(path)

    def compute_bottom_left_pos(self, screen_geom: QRect = None) -> QPoint:
        """Compute bottom-left coordinate strictly inside screen availableGeometry (above taskbar)."""
        if screen_geom is None:
            screens = QApplication.screens()
            if 0 <= self._monitor_index < len(screens):
                screen = screens[self._monitor_index]
            else:
                screen = QApplication.primaryScreen()
            screen_geom = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1040)

        margin = 18
        if self._custom_offset is not None:
            x = screen_geom.left() + self._custom_offset.x()
            y = screen_geom.bottom() - self.height() - self._custom_offset.y()
        else:
            x = screen_geom.left() + margin
            y = screen_geom.bottom() - self.height() - margin

        # Clamp within screen bounds
        x = max(screen_geom.left() + 8, min(x, screen_geom.right() - self.width() - 8))
        y = max(screen_geom.top() + 8, min(y, screen_geom.bottom() - self.height() - 8))
        return QPoint(x, y)

    def position_bottom_left(self):
        self.move(self.compute_bottom_left_pos())

    def set_monitor_index(self, idx: int):
        self._monitor_index = idx
        self._custom_offset = None
        if self.isVisible():
            self.position_bottom_left()

    def set_expanded(self, expanded: bool):
        self._expanded = bool(expanded)
        self._input_container.setVisible(self._expanded)
        self._btn_expand.setText("Compact" if self._expanded else "Expand")
        target_w = self.EXPANDED_WIDTH if self._expanded else self.COMPACT_WIDTH
        target_h = self.EXPANDED_HEIGHT if self._expanded else self.COMPACT_HEIGHT
        if self._confirm_container.isVisible() and not self._expanded:
            target_h += 42
        self.setFixedSize(target_w, target_h)
        self.position_bottom_left()

    def toggle_expanded(self):
        self.set_expanded(not self._expanded)

    def set_state(self, state: str, message: str = None):
        if state not in STATE_META:
            state = "idle"
        self._state = state
        label, hex_col = STATE_META[state]
        self._orb.set_state(state)
        self._lbl_state.setText(label)
        self._lbl_state.setStyleSheet(
            f"color: {hex_col}; background: rgba(255,255,255,0.06); "
            f"border: 1px solid {hex_col}; border-radius: 8px; padding: 1px 7px;"
        )
        self._btn_stop_tts.setVisible(state == "speaking")
        self._btn_mic.setText("Stop Mic" if state == "listening" else "Speak")
        self._confirm_container.setVisible(state == "confirmation")
        if state == "listening":
            self._lbl_mic_privacy.setText("Microphone actively listening")
            self._lbl_mic_privacy.setStyleSheet("color: #00D9FF; background: transparent;")
        elif state == "speaking":
            self._lbl_mic_privacy.setText("Speaking response")
            self._lbl_mic_privacy.setStyleSheet("color: #A78BFA; background: transparent;")
        elif state == "processing":
            self._lbl_mic_privacy.setText("Thinking...")
            self._lbl_mic_privacy.setStyleSheet("color: #8B5CF6; background: transparent;")
        else:
            self._lbl_mic_privacy.setText("Mic inactive")
            self._lbl_mic_privacy.setStyleSheet("color: #94A3B8; background: transparent;")

        if message:
            self.set_message(message)

        if state in ("activating", "listening", "processing", "speaking", "confirmation"):
            self._auto_hide_timer.stop()
        elif state in ("success", "error") and not self._expanded and self.isVisible():
            self._auto_hide_timer.start(4500)
        elif state == "idle" and not self._expanded and self.isVisible():
            self._auto_hide_timer.start(6000)

        self.set_expanded(self._expanded)
        self.update()

    def set_message(self, text: str):
        snippet = (text or "").strip()
        if len(snippet) > 220 and not self._expanded:
            snippet = snippet[:217] + "..."
        self._lbl_message.setText(snippet)

    def set_audio_level(self, level: float):
        self._orb.set_level(level)

    def show_for_activation(self, phrase: str = ""):
        msg = f"Wake phrase detected ({phrase}). Listening..." if phrase else "Listening..."
        self.set_state("activating", msg)
        self.show_smooth()

    def show_confirmation(self, prompt_text: str):
        self.set_state("confirmation", prompt_text)
        self.show_smooth()

    def show_smooth(self):
        self.position_bottom_left()
        if not self.isVisible():
            self.setWindowOpacity(0.0)
            self.show()
            self._opacity_anim.stop()
            self._opacity_anim.setStartValue(0.0)
            self._opacity_anim.setEndValue(1.0)
            self._opacity_anim.start()
        self.raise_()

    def dismiss(self):
        self._auto_hide_timer.stop()
        self.hide()
        self.dismiss_requested.emit()

    def _on_auto_hide(self):
        if self._state == "idle" and not self._expanded:
            self.hide()

    def _submit_text(self):
        text = self._input.text().strip()
        if not text:
            return
        self._input.clear()
        self.set_message(f"You: {text}")
        self.text_submitted.emit(text)

    def _handle_confirm(self, accepted: bool):
        self._confirm_container.setVisible(False)
        self.confirm_action_requested.emit(accepted)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            new_pos = event.globalPosition().toPoint() - self._drag_pos
            self.move(new_pos)
            screen = QApplication.screenAt(new_pos) or QApplication.primaryScreen()
            if screen:
                sg = screen.availableGeometry()
                self._custom_offset = QPoint(
                    new_pos.x() - sg.left(),
                    sg.bottom() - (new_pos.y() + self.height()),
                )
            event.accept()

    def mouseReleaseEvent(self, event):
        self._drag_pos = None
