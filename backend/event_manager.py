"""
VYOM Event Manager – Qt signal/slot event bus.
"""
from PySide6.QtCore import QObject, Signal


class EventManager(QObject):
    """Central event bus for internal communication between modules."""

    # Assistant state
    assistant_state_changed = Signal(str)
    assistant_response = Signal(str)
    assistant_response_chunk = Signal(str)

    # Voice
    microphone_activated = Signal()
    microphone_deactivated = Signal()
    speech_recognized = Signal(str)
    tts_started = Signal()
    tts_finished = Signal()
    wake_word_detected = Signal()

    # UI events
    notification_requested = Signal(str, str, str)  # title, message, type (info/success/warning/error)
    page_changed = Signal(str)

    # Data events
    note_created = Signal(dict)
    task_created = Signal(dict)
    reminder_fired = Signal(str, str)  # title, description

    # Settings
    settings_updated = Signal(dict)
    theme_changed = Signal(str)

    _instance = None

    @classmethod
    def instance(cls) -> 'EventManager':
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance


events = EventManager.instance()
