"""
VYOM Bridge – QWebChannel exposed Python object.
Handles all JS ↔ Python communication with strict input validation.
"""
import json
import os
import threading
from PySide6.QtCore import QObject, Signal, Slot, Qt, QMetaObject, Q_ARG
from backend.event_manager import events


class VYOMBridge(QObject):
    """
    This object is exposed to JavaScript via QWebChannel.
    All methods decorated with @Slot are callable from JS.
    All Signals are receivable in JS.
    """

    # ── Signals → JavaScript ─────────────────────────────────────────────────
    assistantResponse = Signal(str)        # str: response text
    assistantStateChanged = Signal(str)    # str: idle|listening|processing|speaking|error
    speechRecognized = Signal(str)         # str: recognized text
    ttsStarted = Signal()
    ttsFinished = Signal()
    notificationReceived = Signal(str)     # str: JSON {title, message, type}
    conversationsLoaded = Signal(str)      # str: JSON array
    messagesLoaded = Signal(str)           # str: JSON array
    notesLoaded = Signal(str)             # str: JSON array
    tasksLoaded = Signal(str)             # str: JSON array
    remindersLoaded = Signal(str)          # str: JSON array
    settingsLoaded = Signal(str)           # str: JSON dict
    weatherLoaded = Signal(str)            # str: JSON dict
    microphoneDevicesLoaded = Signal(str)  # str: JSON array

    def __init__(self, assistant, parent=None):
        super().__init__(parent)
        self._assistant = assistant
        self._listening = False
        self._stt = None
        self._mic_cancel_event = threading.Event()
        self._wake_word_manager = None
        self._wake_word_enabled = False
        self._setup_connections()
        self._init_wake_word()

    def _setup_connections(self):
        """Wire internal assistant signals to bridge signals."""
        self._assistant.state_changed.connect(self.assistantStateChanged)
        self._assistant.response_ready.connect(self.assistantResponse)
        self._assistant.tts_started.connect(self.ttsStarted)
        self._assistant.tts_finished.connect(self.ttsFinished)
        self._assistant.error_occurred.connect(self._on_assistant_error)
        self._assistant.notification.connect(self._on_assistant_notification)
        events.reminder_fired.connect(self._on_reminder_fired)

    def _init_wake_word(self):
        try:
            from backend.database.db_manager import db
            from backend.voice.wake_word import WakeWordManager
            self._wake_word_manager = WakeWordManager()
            self._wake_word_manager.set_wake_callback(self._on_wake_word_detected)
            if db.get_setting('wake_word_enabled', 'false') == 'true':
                self._wake_word_enabled = self._wake_word_manager.start_keyword_listening()
        except Exception as e:
            print(f"[Bridge] Wake-word init warning: {e}")

    def _on_wake_word_detected(self):
        QMetaObject.invokeMethod(self, "activateMicrophone", Qt.ConnectionType.QueuedConnection)

    @Slot(str)
    def _on_assistant_error(self, msg: str):
        self._emit_notification('Error', msg, 'error')

    @Slot(str, str)
    def _on_assistant_notification(self, title: str, msg: str):
        self._emit_notification(title, msg, 'info')

    @Slot(str, str)
    def _on_reminder_fired(self, title: str, msg: str):
        self._emit_notification(f'Reminder: {title}', msg, 'warning')

    @Slot(str, str, str)
    def _emit_notification_slot(self, title: str, message: str, ntype: str):
        payload = json.dumps({'title': title, 'message': message, 'type': ntype})
        self.notificationReceived.emit(payload)

    def _emit_notification(self, title: str, message: str, ntype: str = 'info'):
        if threading.current_thread() is threading.main_thread():
            payload = json.dumps({'title': title, 'message': message, 'type': ntype})
            self.notificationReceived.emit(payload)
        else:
            QMetaObject.invokeMethod(
                self,
                "_emit_notification_slot",
                Qt.ConnectionType.QueuedConnection,
                Q_ARG(str, title),
                Q_ARG(str, message),
                Q_ARG(str, ntype),
            )

    def _validate_string(self, s, max_len: int = 2000) -> str:
        """Validate and sanitize string input from JS."""
        if not isinstance(s, str):
            return ''
        return s[:max_len].strip()

    # ── Slots (callable from JavaScript) ─────────────────────────────────────

    @Slot(str)
    def sendTextMessage(self, text: str):
        text = self._validate_string(text)
        if text:
            self._assistant.process_text_input(text)

    @Slot()
    def activateMicrophone(self):
        """Start push-to-talk listening."""
        if self._listening:
            return
        self._listening = True
        self._mic_cancel_event.clear()
        if self._wake_word_manager:
            self._wake_word_manager.pause_keyword_listening()
        self.assistantStateChanged.emit('listening')
        threading.Thread(target=self._listen_once, daemon=True).start()

    @Slot()
    def stopMicrophone(self):
        self._listening = False
        self._mic_cancel_event.set()
        self.assistantStateChanged.emit('idle')

    def _listen_once(self):
        """Record one utterance and pass to assistant."""
        try:
            if self._stt is None:
                from backend.voice.speech_recognition import SpeechRecognitionEngine
                self._stt = SpeechRecognitionEngine()
            text = self._stt.recognize_once(
                timeout=5.0,
                phrase_timeout=10.0,
                cancel_event=self._mic_cancel_event,
            )
            was_cancelled = self._mic_cancel_event.is_set()
            self._listening = False
            if was_cancelled:
                self.assistantStateChanged.emit('idle')
            elif text:
                self.speechRecognized.emit(text)
                self._assistant.process_text_input(text)
            else:
                self.assistantStateChanged.emit('idle')
                self._emit_notification('Voice', 'Could not understand. Please try again.', 'info')
        except Exception as e:
            self._listening = False
            self.assistantStateChanged.emit('error')
            self._emit_notification('Microphone Error', str(e), 'error')
        finally:
            if self._wake_word_manager and self._wake_word_enabled:
                self._wake_word_manager.resume_keyword_listening()

    @Slot()
    def stopSpeaking(self):
        self._assistant.stop_speaking()

    @Slot()
    def newConversation(self):
        self._assistant.new_conversation()

    @Slot()
    def clearConversation(self):
        self._assistant.clear_conversation()

    @Slot()
    def loadConversations(self):
        convs = self._assistant.get_conversations()
        self.conversationsLoaded.emit(json.dumps(convs))

    @Slot(int)
    def loadConversation(self, conv_id: int):
        if isinstance(conv_id, int) and conv_id > 0:
            self._assistant.load_conversation(conv_id)
            messages = self._assistant.get_messages()
            self.messagesLoaded.emit(json.dumps(messages))

    @Slot(int)
    def deleteConversation(self, conv_id: int):
        if isinstance(conv_id, int) and conv_id > 0 and hasattr(self._assistant, 'delete_conversation'):
            self._assistant.delete_conversation(conv_id)
            self._emit_notification('History', 'Conversation deleted.', 'info')
            self.loadConversations()

    @Slot()
    def loadMessages(self):
        messages = self._assistant.get_messages()
        self.messagesLoaded.emit(json.dumps(messages))

    # ── Notes ─────────────────────────────────────────────────────────────────

    @Slot(str, str, str)
    def createNote(self, title: str, content: str, category: str = 'General'):
        from backend.modules.notes import NotesModule
        title = self._validate_string(title, 200)
        content = self._validate_string(content, 10000)
        category = self._validate_string(category, 50)
        if title:
            note_id = NotesModule.create(title, content, category)
            self._emit_notification('Note Saved', f'"{title}" saved successfully.', 'success')
            self.loadNotes('')

    @Slot(str)
    def loadNotes(self, search: str):
        from backend.modules.notes import NotesModule
        search = self._validate_string(search, 200)
        notes = NotesModule.get_all(search)
        self.notesLoaded.emit(json.dumps(notes))

    @Slot(int, str, str, str)
    def updateNote(self, note_id: int, title: str, content: str, category: str):
        from backend.modules.notes import NotesModule
        if isinstance(note_id, int) and note_id > 0:
            NotesModule.update(note_id, title[:200], content[:10000], category[:50])
            self.loadNotes('')

    @Slot(int)
    def deleteNote(self, note_id: int):
        from backend.modules.notes import NotesModule
        if isinstance(note_id, int) and note_id > 0:
            NotesModule.delete(note_id)
            self._emit_notification('Note Deleted', 'Note moved to trash.', 'info')
            self.loadNotes('')

    # ── Tasks ─────────────────────────────────────────────────────────────────

    @Slot(str, str, str, str)
    def createTask(self, title: str, description: str = '', priority: str = 'medium', due_date: str = ''):
        from backend.modules.tasks import TasksModule
        title = self._validate_string(title, 200)
        if title:
            TasksModule.create(title, description[:500], priority, due_date or None)
            self._emit_notification('Task Added', f'"{title}" added.', 'success')
            self.loadTasks()

    @Slot()
    def loadTasks(self):
        from backend.modules.tasks import TasksModule
        tasks = TasksModule.get_all()
        self.tasksLoaded.emit(json.dumps(tasks))

    @Slot(int)
    def completeTask(self, task_id: int):
        from backend.modules.tasks import TasksModule
        if isinstance(task_id, int) and task_id > 0:
            TasksModule.complete(task_id)
            self.loadTasks()

    @Slot(int)
    def deleteTask(self, task_id: int):
        from backend.modules.tasks import TasksModule
        if isinstance(task_id, int) and task_id > 0:
            TasksModule.delete(task_id)
            self.loadTasks()

    # ── Reminders ─────────────────────────────────────────────────────────────

    @Slot(str, str, str)
    def createReminder(self, title: str, description: str, remind_at: str):
        from backend.modules.reminders import RemindersModule
        title = self._validate_string(title, 200)
        if title:
            RemindersModule.create(title, description[:500], remind_at)
            self._emit_notification('Reminder Set', f'"{title}" scheduled.', 'success')
            self.loadReminders()

    @Slot()
    def loadReminders(self):
        from backend.modules.reminders import RemindersModule
        reminders = RemindersModule.get_all()
        self.remindersLoaded.emit(json.dumps(reminders))

    @Slot(int)
    def dismissReminder(self, reminder_id: int):
        from backend.modules.reminders import RemindersModule
        if isinstance(reminder_id, int) and reminder_id > 0:
            RemindersModule.dismiss(reminder_id)
            self.loadReminders()

    @Slot(int)
    def deleteReminder(self, reminder_id: int):
        from backend.modules.reminders import RemindersModule
        if isinstance(reminder_id, int) and reminder_id > 0:
            RemindersModule.delete(reminder_id)
            self.loadReminders()

    # ── Settings ─────────────────────────────────────────────────────────────

    @Slot()
    def loadSettings(self):
        from backend.database.db_manager import db
        settings = db.get_all_settings()
        self.settingsLoaded.emit(json.dumps(settings))

    @Slot(str)
    def updateSettings(self, settings_json: str):
        try:
            from backend.database.db_manager import db
            settings = json.loads(settings_json)
            for key, value in settings.items():
                if isinstance(key, str) and len(key) < 100:
                    db.set_setting(key, str(value))

            if ('GEMINI_API_KEY' in settings or 'GEMINI_MODEL' in settings) and hasattr(self._assistant, 'reconfigure_ai'):
                api_key = db.get_setting('GEMINI_API_KEY') or os.getenv('GEMINI_API_KEY', '')
                model = db.get_setting('GEMINI_MODEL') or os.getenv('GEMINI_MODEL', 'gemini-1.5-flash')
                self._assistant.reconfigure_ai(api_key=api_key, model=model)

            if 'OPENWEATHER_API_KEY' in settings:
                os.environ['OPENWEATHER_API_KEY'] = str(settings['OPENWEATHER_API_KEY']).strip()

            if ('speech_rate' in settings or 'speech_volume' in settings) and hasattr(self._assistant, 'apply_tts_settings'):
                rate = None
                vol = None
                try:
                    if 'speech_rate' in settings:
                        rate = int(float(settings['speech_rate']))
                except (ValueError, TypeError):
                    pass
                try:
                    if 'speech_volume' in settings:
                        vol = float(settings['speech_volume']) / 100.0
                except (ValueError, TypeError):
                    pass
                self._assistant.apply_tts_settings(rate=rate, volume=vol)

            if 'wake_word_enabled' in settings and self._wake_word_manager:
                enabled = str(settings['wake_word_enabled']).lower() == 'true'
                if enabled:
                    started = self._wake_word_manager.start_keyword_listening()
                    self._wake_word_enabled = started
                    if not started:
                        self._emit_notification('Wake Word', 'Microphone or SpeechRecognition unavailable. Use Push-to-Talk.', 'warning')
                else:
                    self._wake_word_enabled = False
                    self._wake_word_manager.stop_keyword_listening()

            self._emit_notification('Settings', 'Settings saved successfully.', 'success')
        except Exception as e:
            self._emit_notification('Settings Error', str(e), 'error')

    # ── Weather ───────────────────────────────────────────────────────────────

    @Slot(str)
    def loadWeather(self, city: str):
        from backend.modules.weather import WeatherModule
        import threading
        city = self._validate_string(city, 100)

        def fetch():
            data = WeatherModule.get_weather(city or None)
            self.weatherLoaded.emit(json.dumps(data))

        threading.Thread(target=fetch, daemon=True).start()

    # ── Devices ───────────────────────────────────────────────────────────────

    @Slot()
    def loadMicrophoneDevices(self):
        from backend.voice.microphone import MicrophoneStream
        devices = MicrophoneStream.list_devices()
        self.microphoneDevicesLoaded.emit(json.dumps(devices))

    # ── Utilities ─────────────────────────────────────────────────────────────

    @Slot(str)
    def openApplication(self, app_name: str):
        from backend.automation.app_launcher import AppLauncher
        app_name = self._validate_string(app_name, 50)
        launched = AppLauncher.open_app(app_name)
        if not launched:
            self._emit_notification('App Launcher', f'Unknown app: {app_name}', 'warning')

    @Slot(str)
    def openURL(self, url: str):
        from backend.automation.browser_control import BrowserControl
        url = self._validate_string(url, 500)
        BrowserControl.open_url(url)

    @Slot(str, str)
    def webSearch(self, engine: str, query: str):
        from backend.automation.browser_control import BrowserControl
        query = self._validate_string(query, 300)
        engine = self._validate_string(engine, 20).lower()
        if engine == 'youtube':
            BrowserControl.search_youtube(query)
        elif engine == 'wikipedia':
            BrowserControl.search_wikipedia(query)
        else:
            BrowserControl.search_google(query)

    @Slot()
    def takeScreenshot(self):
        from backend.automation.system_control import SystemControl
        import threading
        def snap():
            path = SystemControl.take_screenshot()
            self._emit_notification('Screenshot', f'Saved: {path}', 'success')
        threading.Thread(target=snap, daemon=True).start()

    @Slot()
    def clearAllData(self):
        from backend.database.db_manager import db
        db.clear_all_data()
        self._emit_notification('Data Cleared', 'All local data has been cleared.', 'info')

    @Slot()
    def greet(self):
        self._assistant.greet()

    def shutdown(self):
        self._listening = False
        self._mic_cancel_event.set()
        if self._wake_word_manager:
            self._wake_word_manager.shutdown()
