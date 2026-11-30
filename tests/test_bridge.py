"""
VYOM Tests – Bridge and App integration
"""
import pytest
import json
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))


@pytest.fixture(autouse=True)
def temp_db(monkeypatch, tmp_path):
    import backend.database.db_manager as dm
    monkeypatch.setattr(dm, 'DB_PATH', tmp_path / 'test.db')
    dm.DatabaseManager._instance = None
    dm.db._initialize_schema()
    yield
    dm.DatabaseManager._instance = None


class MockAssistant:
    def __init__(self):
        from PySide6.QtCore import QObject, Signal
        class DummyQObject(QObject):
            state_changed = Signal(str)
            response_ready = Signal(str)
            tts_started = Signal()
            tts_finished = Signal()
            error_occurred = Signal(str)
            notification = Signal(str, str)
        self._obj = DummyQObject()
        self.state_changed = self._obj.state_changed
        self.response_ready = self._obj.response_ready
        self.tts_started = self._obj.tts_started
        self.tts_finished = self._obj.tts_finished
        self.error_occurred = self._obj.error_occurred
        self.notification = self._obj.notification
        self.last_processed = None
        self.reconfigured = None
        self.deleted_conv = None

    def process_text_input(self, text):
        self.last_processed = text

    def reconfigure_ai(self, api_key=None, model=None):
        self.reconfigured = (api_key, model)

    def delete_conversation(self, conv_id):
        self.deleted_conv = conv_id

    def stop_speaking(self):
        pass

    def new_conversation(self):
        pass

    def clear_conversation(self):
        pass

    def get_conversations(self):
        return [{'id': 1, 'title': 'Test Conv'}]

    def get_messages(self):
        return [{'id': 1, 'role': 'user', 'content': 'hi'}]

    def load_conversation(self, cid):
        pass

    def greet(self):
        self.response_ready.emit("Namaste! VYOM is ready. How can I help you?")


class TestVYOMBridge:
    @pytest.fixture
    def bridge(self):
        from PySide6.QtWidgets import QApplication
        import sys
        # Ensure QApplication exists for QObject / Signals
        app = QApplication.instance() or QApplication(sys.argv)
        from backend.bridge import VYOMBridge
        assistant = MockAssistant()
        b = VYOMBridge(assistant)
        return b, assistant

    def test_send_text_message(self, bridge):
        b, assistant = bridge
        b.sendTextMessage("Hello VYOM")
        assert assistant.last_processed == "Hello VYOM"

    def test_send_empty_text_message(self, bridge):
        b, assistant = bridge
        b.sendTextMessage("   ")
        assert assistant.last_processed is None

    def test_create_and_load_notes(self, bridge):
        b, _ = bridge
        loaded = []
        b.notesLoaded.connect(lambda data: loaded.append(json.loads(data)))
        b.createNote("Test Title", "Test Content", "General")
        assert len(loaded) > 0
        assert any(n['title'] == "Test Title" for n in loaded[-1])

    def test_create_and_load_tasks(self, bridge):
        b, _ = bridge
        loaded = []
        b.tasksLoaded.connect(lambda data: loaded.append(json.loads(data)))
        b.createTask("Bridge Task", "Description", "high", "2030-01-01")
        assert len(loaded) > 0
        assert any(t['title'] == "Bridge Task" for t in loaded[-1])

    def test_create_and_load_reminders(self, bridge):
        b, _ = bridge
        loaded = []
        b.remindersLoaded.connect(lambda data: loaded.append(json.loads(data)))
        b.createReminder("Bridge Reminder", "Desc", "2030-01-01 10:00:00")
        assert len(loaded) > 0
        assert any(r['title'] == "Bridge Reminder" for r in loaded[-1])

    def test_update_and_load_settings(self, bridge):
        b, _ = bridge
        loaded = []
        b.settingsLoaded.connect(lambda data: loaded.append(json.loads(data)))
        b.updateSettings(json.dumps({'test_setting': 'active'}))
        b.loadSettings()
        assert len(loaded) > 0
        assert loaded[-1].get('test_setting') == 'active'

    def test_assistant_response_signal_forwarding(self, bridge):
        b, assistant = bridge
        received = []
        b.assistantResponse.connect(lambda text: received.append(text))
        assistant.response_ready.emit("Test response from assistant")
        assert "Test response from assistant" in received

    def test_assistant_state_signal_forwarding(self, bridge):
        b, assistant = bridge
        received = []
        b.assistantStateChanged.connect(lambda s: received.append(s))
        assistant.state_changed.emit("listening")
        assert "listening" in received

    def test_update_settings_reconfigures_ai(self, bridge):
        b, assistant = bridge
        b.updateSettings(json.dumps({'GEMINI_API_KEY': 'AIzaBridgeKey999', 'GEMINI_MODEL': 'gemini-2.0-flash'}))
        assert assistant.reconfigured == ('AIzaBridgeKey999', 'gemini-2.0-flash')

    def test_delete_conversation_slot(self, bridge):
        b, assistant = bridge
        loaded = []
        b.conversationsLoaded.connect(lambda data: loaded.append(json.loads(data)))
        b.deleteConversation(7)
        assert assistant.deleted_conv == 7
        assert len(loaded) == 1

    def test_stt_sounddevice_fallback_and_mic_error(self, monkeypatch):
        import backend.voice.speech_recognition as sr_mod
        import backend.voice.microphone as mic_mod
        monkeypatch.setattr(sr_mod, 'PYAUDIO_AVAILABLE', False)
        monkeypatch.setattr(sr_mod, 'SD_AVAILABLE', True)
        monkeypatch.setattr(mic_mod.MicrophoneStream, 'capture_utterance', staticmethod(lambda **kw: b'\x00\x01' * 1600))
        engine = sr_mod.SpeechRecognitionEngine()
        monkeypatch.setattr(engine, '_recognize_audio', lambda audio: 'namaste vyom')
        assert engine.recognize_once() == 'namaste vyom'

        def fail_mic(**kw):
            raise RuntimeError("Microphone unavailable or permission denied")
        monkeypatch.setattr(mic_mod.MicrophoneStream, 'capture_utterance', staticmethod(fail_mic))
        with pytest.raises(RuntimeError, match='Microphone'):
            engine.recognize_once()

    def test_tts_unavailable_still_finishes(self, monkeypatch):
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication(sys.argv)
        from backend.voice.text_to_speech import TTSEngine
        monkeypatch.setattr(TTSEngine, '_init_engine', lambda self: None)
        tts = TTSEngine()
        finished = []
        tts.speech_finished.connect(lambda: finished.append(True))
        assert tts.is_available() is False
        tts.speak("Hello")
        for _ in range(20):
            app.processEvents()
            if finished:
                break
            import time; time.sleep(0.05)
        tts.shutdown()
        assert len(finished) >= 1
