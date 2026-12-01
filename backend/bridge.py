"""
VYOM Bridge – QWebChannel exposed Python object.
Handles all JS ↔ Python communication with strict validation and secret masking.
"""
import json
import os
import threading
from PySide6.QtCore import QObject, Signal, Slot, Qt, QMetaObject, Q_ARG
from backend.event_manager import events
from backend.security.credential_store import CredentialStore, is_placeholder


SENSITIVE_SETTING_KEYS = {
    "GEMINI_API_KEY",
    "GROQ_API_KEY",
    "OPENROUTER_API_KEY",
    "OPENWEATHER_API_KEY",
}


class VYOMBridge(QObject):
    """Exposed to JS via QWebChannel as `vyomBridge`."""

    # ── Signals → JavaScript ─────────────────────────────────────────────────
    assistantResponse = Signal(str)
    assistantResponseChunk = Signal(str)
    assistantStateChanged = Signal(str)
    speechRecognized = Signal(str)
    ttsStarted = Signal()
    ttsFinished = Signal()
    audioLevelChanged = Signal(float)
    confirmationRequested = Signal(str)      # JSON {id, title, message}
    providerChanged = Signal(str)            # Active provider/model display label
    notificationReceived = Signal(str)       # JSON {title, message, type}
    conversationsLoaded = Signal(str)
    messagesLoaded = Signal(str)
    notesLoaded = Signal(str)
    tasksLoaded = Signal(str)
    remindersLoaded = Signal(str)
    settingsLoaded = Signal(str)             # Sanitized JSON dict (no plaintext secrets!)
    providersLoaded = Signal(str)            # JSON array of provider summaries
    providerTestResult = Signal(str)         # JSON test result
    wakeWordStatusLoaded = Signal(str)       # JSON wake-word status
    voskDownloadProgress = Signal(int)       # 0-100, -1 on error
    startupStatusLoaded = Signal(str)        # JSON {enabled, supported}
    weatherLoaded = Signal(str)
    microphoneDevicesLoaded = Signal(str)
    microphoneStatusLoaded = Signal(str)
    micTestLevelChanged = Signal(float)
    micTestStateChanged = Signal(str)
    voicesLoaded = Signal(str)
    appPausedChanged = Signal(bool)
    agentProgress = Signal(str)              # JSON {tool, status}
    memoriesLoaded = Signal(str)             # JSON list of persistent memories
    actionLogsLoaded = Signal(str)           # JSON list of agent audit logs
    attachmentInspected = Signal(str)        # JSON metadata + thumbnail preview
    folderPicked = Signal(str)               # Selected folder path

    # ── Internal Desktop Lifecycle Signals ──────────────────────────────────
    wakeWordTriggered = Signal(str)
    hideToTrayRequested = Signal()
    minimizeWindowRequested = Signal()
    showFloatingRequested = Signal()
    quitApplicationRequested = Signal()

    def __init__(self, assistant, parent=None):
        super().__init__(parent)
        self._assistant = assistant
        self._listening = False
        self._stt = None
        self._mic_cancel_event = threading.Event()
        self._wake_word_manager = None
        self._setup_connections()
        self._init_wake_word()

    def _setup_connections(self):
        self._assistant.state_changed.connect(self.assistantStateChanged)
        self._assistant.response_ready.connect(self.assistantResponse)
        if hasattr(self._assistant, "response_chunk"):
            self._assistant.response_chunk.connect(self.assistantResponseChunk)
        self._assistant.tts_started.connect(self.ttsStarted)
        self._assistant.tts_finished.connect(self.ttsFinished)
        self._assistant.tts_started.connect(lambda: self._wake_word_manager and self._wake_word_manager.set_speaker_active(True))
        self._assistant.tts_finished.connect(lambda: self._wake_word_manager and self._wake_word_manager.set_speaker_active(False))
        if hasattr(self._assistant, "audio_level"):
            self._assistant.audio_level.connect(self.audioLevelChanged)
        if hasattr(self._assistant, "provider_changed"):
            self._assistant.provider_changed.connect(self.providerChanged)
        if hasattr(self._assistant, "confirmation_requested"):
            self._assistant.confirmation_requested.connect(self._on_confirmation_requested)
        if hasattr(self._assistant, "agent_progress"):
            self._assistant.agent_progress.connect(self._on_agent_progress)
        if hasattr(self._assistant, "action_logged"):
            self._assistant.action_logged.connect(self._on_action_logged)
        if hasattr(self._assistant, "followup_listen_requested"):
            self._assistant.followup_listen_requested.connect(self._on_followup_listen_requested)
        self._assistant.error_occurred.connect(self._on_assistant_error)
        self._assistant.notification.connect(self._on_assistant_notification)
        events.reminder_fired.connect(self._on_reminder_fired)

    @Slot(str, str)
    def _on_agent_progress(self, tool: str, status: str):
        self.agentProgress.emit(json.dumps({"tool": tool, "status": status}))

    @Slot()
    def _on_action_logged(self):
        QMetaObject.invokeMethod(self, "_refresh_agent_views_slot", Qt.ConnectionType.QueuedConnection)

    @Slot()
    def _refresh_agent_views_slot(self):
        self.loadActionLogs()
        self.loadMemories("")
        self.loadTasks()
        self.loadNotes("")

    @Slot()
    def _on_followup_listen_requested(self):
        QMetaObject.invokeMethod(self, "_start_followup_listen_slot", Qt.ConnectionType.QueuedConnection)

    @Slot()
    def _start_followup_listen_slot(self):
        from PySide6.QtCore import QTimer
        QTimer.singleShot(260, self.activateMicrophone)

    def _init_wake_word(self):
        try:
            from backend.database.db_manager import db
            from backend.voice.wake_word import WakeWordManager
            self._wake_word_manager = WakeWordManager()
            self._wake_word_manager.set_wake_callback(self._on_wake_word_detected)
            self._wake_word_manager.set_status_callback(self._on_wake_hardware_changed)
            if db.get_setting("wake_word_enabled", "false") == "true":
                self._wake_word_manager.start_keyword_listening()
        except Exception as e:
            print(f"[Bridge] Wake-word init warning: {e}")

    def _on_wake_hardware_changed(self, status: dict):
        QMetaObject.invokeMethod(
            self,
            "_handle_hardware_refresh_slot",
            Qt.ConnectionType.QueuedConnection,
        )

    @Slot()
    def _handle_hardware_refresh_slot(self):
        self.loadMicrophoneDevices()
        self.loadWakeWordStatus()

    def _on_wake_word_detected(self, phrase: str = ""):
        QMetaObject.invokeMethod(
            self,
            "_handle_wake_phrase_slot",
            Qt.ConnectionType.QueuedConnection,
            Q_ARG(str, phrase),
        )

    @Slot(str)
    def _handle_wake_phrase_slot(self, phrase: str):
        if getattr(self._assistant, "is_paused", False):
            return
        self.wakeWordTriggered.emit(phrase)
        self.activateMicrophone()

    @Slot(str, str, str)
    def _on_confirmation_requested(self, action_id: str, title: str, message: str):
        self.confirmationRequested.emit(json.dumps({
            "id": action_id,
            "title": title,
            "message": message,
        }))

    @Slot(str)
    def _on_assistant_error(self, msg: str):
        self._emit_notification("Error", msg, "error")

    @Slot(str, str)
    def _on_assistant_notification(self, title: str, msg: str):
        self._emit_notification(title, msg, "info")

    @Slot(str, str)
    def _on_reminder_fired(self, title: str, msg: str):
        self._emit_notification(f"Reminder: {title}", msg, "warning")

    @Slot(str, str, str)
    def _emit_notification_slot(self, title: str, message: str, ntype: str):
        payload = json.dumps({"title": title, "message": message, "type": ntype})
        self.notificationReceived.emit(payload)

    def _emit_notification(self, title: str, message: str, ntype: str = "info"):
        if threading.current_thread() is threading.main_thread():
            self._emit_notification_slot(title, message, ntype)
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
        if not isinstance(s, str):
            return ""
        return s[:max_len].strip()

    # ── Text, Voice & Confirmation ───────────────────────────────────────────

    @Slot(str)
    def sendTextMessage(self, text: str):
        text = self._validate_string(text)
        if text:
            self._assistant.process_text_input(text)

    @Slot()
    def stopGeneration(self):
        if hasattr(self._assistant, "stop_generation"):
            self._assistant.stop_generation()

    @Slot(str, bool)
    def confirmAction(self, action_id: str, accepted: bool):
        if hasattr(self._assistant, "resolve_confirmation"):
            self._assistant.resolve_confirmation(self._validate_string(action_id, 64), bool(accepted))

    @Slot()
    def requestLockConfirmation(self):
        if hasattr(self._assistant, "request_confirmation_for_action"):
            self._assistant.request_confirmation_for_action(
                "lock_computer",
                "Confirm Screen Lock",
                "Are you sure you want to lock your Windows computer?",
            )

    @Slot()
    def activateMicrophone(self):
        if self._listening or getattr(self._assistant, "is_paused", False):
            return
        try:
            # Barge-in speech interruption: stop TTS playback immediately before listening
            if getattr(self._assistant, "state", "") == "speaking":
                self._assistant.stop_speaking()
                if self._wake_word_manager:
                    self._wake_word_manager.set_speaker_active(False)
            from backend.database.db_manager import db
            if db.get_setting("mic_muted", "false") == "true":
                self._emit_notification("Microphone Muted", "Unmute microphone to start voice capture.", "warning")
                return
            from backend.voice.microphone import audio_manager
            audio_manager.stop_mic_test()
        except Exception:
            pass
        self._listening = True
        self._mic_cancel_event.clear()
        if self._wake_word_manager:
            self._wake_word_manager.pause_keyword_listening()
        self.assistantStateChanged.emit("listening")
        threading.Thread(target=self._listen_once, daemon=True).start()

    @Slot()
    def stopMicrophone(self):
        self._listening = False
        self._mic_cancel_event.set()
        self.audioLevelChanged.emit(0.0)
        self.assistantStateChanged.emit("idle")

    @Slot()
    def stopListening(self):
        """Stop active voice capture, mic test, and disable background wake-word monitoring."""
        try:
            from backend.voice.microphone import audio_manager
            audio_manager.stop_mic_test()
        except Exception:
            pass
        self.stopMicrophone()
        from backend.database.db_manager import db
        db.set_setting("wake_word_enabled", "false")
        if self._wake_word_manager:
            self._wake_word_manager.configure(enabled=False)
            self.loadWakeWordStatus()
        self.loadMicrophoneStatus()
        self._emit_notification("Microphone Off", "Background listening stopped.", "info")

    def _listen_once(self):
        try:
            from backend.database.db_manager import db
            if self._stt is None:
                from backend.voice.speech_recognition import SpeechRecognitionEngine
                self._stt = SpeechRecognitionEngine()
            # Prefer passing explicit None so SpeechRecognitionEngine -> AudioDeviceManager
            # resolves auto vs preferred UID + sensitivity + noise suppression safely.
            text = self._stt.recognize_once(
                timeout=5.0,
                phrase_timeout=10.0,
                cancel_event=self._mic_cancel_event,
                device=None,
                level_callback=lambda lvl: self.audioLevelChanged.emit(float(lvl)),
            )
            was_cancelled = self._mic_cancel_event.is_set()
            self._listening = False
            self.audioLevelChanged.emit(0.0)
            if was_cancelled:
                self.assistantStateChanged.emit("idle")
            elif text:
                self.speechRecognized.emit(text)
                self._assistant.process_text_input(text, from_voice=True)
            else:
                self.assistantStateChanged.emit("idle")
                self._emit_notification("Voice", "Could not understand. Please try again.", "info")
        except Exception as e:
            self._listening = False
            self.audioLevelChanged.emit(0.0)
            self.assistantStateChanged.emit("error")
            self._emit_notification("Microphone Error", str(e), "error")
        finally:
            if self._wake_word_manager:
                self._wake_word_manager.resume_keyword_listening()
            self.loadMicrophoneStatus()

    @Slot()
    def stopSpeaking(self):
        self._assistant.stop_speaking()

    # ── Conversations ────────────────────────────────────────────────────────

    @Slot()
    def newConversation(self):
        self._assistant.new_conversation()
        self.loadConversations()

    @Slot()
    def clearConversation(self):
        self._assistant.clear_conversation()
        self.loadConversations()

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
        if isinstance(conv_id, int) and conv_id > 0 and hasattr(self._assistant, "delete_conversation"):
            self._assistant.delete_conversation(conv_id)
            self._emit_notification("History", "Conversation deleted.", "info")
            self.loadConversations()

    @Slot()
    def loadMessages(self):
        messages = self._assistant.get_messages()
        self.messagesLoaded.emit(json.dumps(messages))

    # ── Notes ─────────────────────────────────────────────────────────────────

    @Slot(str, str, str)
    def createNote(self, title: str, content: str, category: str = "General"):
        from backend.modules.notes import NotesModule
        title = self._validate_string(title, 200)
        content = self._validate_string(content, 10000)
        category = self._validate_string(category, 50) or "General"
        if title:
            NotesModule.create(title, content, category)
            self._emit_notification("Note Saved", f'"{title}" saved successfully.', "success")
            self.loadNotes("")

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
            self._emit_notification("Note Updated", f'"{title[:40]}" updated.', "success")
            self.loadNotes("")

    @Slot(int)
    def deleteNote(self, note_id: int):
        from backend.modules.notes import NotesModule
        if isinstance(note_id, int) and note_id > 0:
            NotesModule.delete(note_id)
            self._emit_notification("Note Deleted", "Note deleted.", "info")
            self.loadNotes("")

    # ── Tasks ─────────────────────────────────────────────────────────────────

    @Slot(str, str, str, str)
    def createTask(self, title: str, description: str = "", priority: str = "medium", due_date: str = ""):
        from backend.modules.tasks import TasksModule
        title = self._validate_string(title, 200)
        if priority not in ("low", "medium", "high"):
            priority = "medium"
        if title:
            TasksModule.create(title, description[:500], priority, due_date or None)
            self._emit_notification("Task Added", f'"{title}" added.', "success")
            self.loadTasks()

    @Slot(int, str, str, str, str)
    def updateTask(self, task_id: int, title: str, description: str, priority: str, due_date: str):
        from backend.modules.tasks import TasksModule
        title = self._validate_string(title, 200)
        if priority not in ("low", "medium", "high"):
            priority = "medium"
        if isinstance(task_id, int) and task_id > 0 and title:
            TasksModule.update(task_id, title, description[:500], priority, due_date or None)
            self._emit_notification("Task Updated", f'"{title}" updated.', "success")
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
    def toggleTask(self, task_id: int):
        from backend.modules.tasks import TasksModule
        if isinstance(task_id, int) and task_id > 0:
            TasksModule.toggle(task_id)
            self.loadTasks()

    @Slot(int)
    def deleteTask(self, task_id: int):
        from backend.modules.tasks import TasksModule
        if isinstance(task_id, int) and task_id > 0:
            TasksModule.delete(task_id)
            self._emit_notification("Task Deleted", "Task removed.", "info")
            self.loadTasks()

    # ── Reminders ─────────────────────────────────────────────────────────────

    @Slot(str, str, str)
    def createReminder(self, title: str, description: str, remind_at: str):
        from backend.modules.reminders import RemindersModule
        title = self._validate_string(title, 200)
        if title:
            RemindersModule.create(title, description[:500], remind_at)
            self._emit_notification("Reminder Set", f'"{title}" scheduled.', "success")
            self.loadReminders()

    @Slot(int, str, str, str)
    def updateReminder(self, reminder_id: int, title: str, description: str, remind_at: str):
        from backend.modules.reminders import RemindersModule
        title = self._validate_string(title, 200)
        if isinstance(reminder_id, int) and reminder_id > 0 and title:
            RemindersModule.update(reminder_id, title, description[:500], remind_at)
            self._emit_notification("Reminder Updated", f'"{title}" rescheduled.', "success")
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

    # ── Settings & Secure AI Provider Management ──────────────────────────────

    @Slot()
    def loadSettings(self):
        from backend.database.db_manager import db
        raw = db.get_all_settings()
        sanitized = {}
        for k, v in raw.items():
            if k in SENSITIVE_SETTING_KEYS or (isinstance(v, str) and v.startswith("dpapi:")):
                continue
            sanitized[k] = v
        ow = CredentialStore.get_masked_status("OPENWEATHER_API_KEY", env_var="OPENWEATHER_API_KEY")
        sanitized["OPENWEATHER_API_KEY_STATUS"] = ow
        self.settingsLoaded.emit(json.dumps(sanitized))

    @Slot(str)
    def updateSettings(self, settings_json: str):
        try:
            from backend.database.db_manager import db
            settings = json.loads(settings_json)
            for key, value in settings.items():
                if not isinstance(key, str) or len(key) >= 100:
                    continue
                if key in SENSITIVE_SETTING_KEYS:
                    val_str = str(value).strip()
                    if val_str and "•" not in val_str and not is_placeholder(val_str):
                        CredentialStore.set_secret(key, val_str)
                else:
                    db.set_setting(key, str(value))

            if any(k in settings for k in ("GEMINI_API_KEY", "GEMINI_MODEL", "GROQ_API_KEY", "GROQ_MODEL", "OPENROUTER_API_KEY", "OPENROUTER_MODEL", "OLLAMA_BASE_URL", "OLLAMA_MODEL", "ai_preferred_provider", "ai_provider_priority", "ai_allow_cloud_fallback", "ai_allow_paid_models")):
                if hasattr(self._assistant, "reconfigure_ai"):
                    self._assistant.reconfigure_ai(
                        api_key=settings.get("GEMINI_API_KEY"),
                        model=settings.get("GEMINI_MODEL"),
                    )
                self.loadProviders()

            if any(k in settings for k in ("speech_rate", "speech_volume", "speech_voice_id")) and hasattr(self._assistant, "apply_tts_settings"):
                rate = None
                vol = None
                try:
                    if "speech_rate" in settings:
                        rate = int(float(settings["speech_rate"]))
                except (ValueError, TypeError):
                    pass
                try:
                    if "speech_volume" in settings:
                        vol = float(settings["speech_volume"]) / 100.0
                except (ValueError, TypeError):
                    pass
                self._assistant.apply_tts_settings(rate=rate, volume=vol, voice_id=settings.get("speech_voice_id"))

            if any(k in settings for k in (
                "wake_word_enabled", "wake_word_cloud_consent", "microphone_device_id",
                "microphone_selection_mode", "microphone_device_uid",
                "mic_sensitivity", "mic_noise_suppression", "mic_vad_enabled", "mic_muted",
            )):
                if self._wake_word_manager:
                    enabled = db.get_setting("wake_word_enabled", "false") == "true"
                    consent = db.get_setting("wake_word_cloud_consent", "false") == "true"
                    muted = db.get_setting("mic_muted", "false") == "true"
                    status = self._wake_word_manager.configure(enabled=enabled, cloud_consent=consent, device=None, muted=muted)
                    self.wakeWordStatusLoaded.emit(json.dumps(status))
                self.loadMicrophoneStatus()

            self._emit_notification("Settings", "Settings saved successfully.", "success")
        except Exception as e:
            self._emit_notification("Settings Error", str(e), "error")

    @Slot()
    def loadProviders(self):
        def _fetch():
            if hasattr(self._assistant, "get_provider_manager"):
                pm = self._assistant.get_provider_manager()
                if pm:
                    summaries, active = pm.get_provider_summaries_and_label()
                    self.providersLoaded.emit(json.dumps({
                        "providers": summaries,
                        "preferred": pm.get_preferred_provider(),
                        "priority": pm.get_priority_order(),
                        "active_label": active,
                    }))
                    return
            self.providersLoaded.emit(json.dumps({"providers": [], "preferred": "auto", "priority": [], "active_label": "Unavailable"}))
        threading.Thread(target=_fetch, daemon=True).start()

    @Slot(str)
    def saveProviderConfig(self, payload_json: str):
        try:
            from backend.database.db_manager import db
            data = json.loads(payload_json)
            pid = self._validate_string(data.get("provider_id", ""), 32).lower()
            key_map = {
                "gemini": ("GEMINI_API_KEY", "GEMINI_MODEL"),
                "groq": ("GROQ_API_KEY", "GROQ_MODEL"),
                "openrouter": ("OPENROUTER_API_KEY", "OPENROUTER_MODEL"),
            }
            if pid in key_map:
                secret_key, model_key = key_map[pid]
                raw_key = str(data.get("api_key", "")).strip()
                if raw_key and "•" not in raw_key and not is_placeholder(raw_key):
                    CredentialStore.set_secret(secret_key, raw_key)
                if data.get("model"):
                    db.set_setting(model_key, self._validate_string(data["model"], 160))
            elif pid == "ollama":
                if data.get("base_url"):
                    db.set_setting("OLLAMA_BASE_URL", self._validate_string(data["base_url"], 300))
                if data.get("model"):
                    db.set_setting("OLLAMA_MODEL", self._validate_string(data["model"], 160))

            if data.get("set_preferred"):
                db.set_setting("ai_preferred_provider", pid)
            elif "preferred" in data:
                db.set_setting("ai_preferred_provider", self._validate_string(data["preferred"], 32))

            if hasattr(self._assistant, "reconfigure_ai"):
                self._assistant.reconfigure_ai()
            self.loadProviders()
            self._emit_notification("AI Providers", "Provider configuration saved securely.", "success")
        except Exception as e:
            self._emit_notification("Provider Config Error", str(e), "error")

    @Slot(str)
    def clearProviderSecret(self, provider_id: str):
        key_map = {
            "gemini": "GEMINI_API_KEY",
            "groq": "GROQ_API_KEY",
            "openrouter": "OPENROUTER_API_KEY",
            "weather": "OPENWEATHER_API_KEY",
        }
        pid = self._validate_string(provider_id, 32).lower()
        if pid in key_map:
            CredentialStore.clear_secret(key_map[pid])
            if hasattr(self._assistant, "reconfigure_ai"):
                self._assistant.reconfigure_ai()
            self.loadProviders()
            self.loadSettings()
            self._emit_notification("Credential Removed", f"Cleared stored credential for {pid}.", "info")

    @Slot(str)
    def testProvider(self, provider_id: str):
        pid = self._validate_string(provider_id, 32).lower()
        def _run():
            pm = self._assistant.get_provider_manager() if hasattr(self._assistant, "get_provider_manager") else None
            res = pm.test_provider(pid) if pm else {"ok": False, "provider_id": pid, "message": "Manager unavailable."}
            self.providerTestResult.emit(json.dumps(res))
            self.loadProviders()
        threading.Thread(target=_run, daemon=True).start()

    @Slot()
    def checkAllProviders(self):
        def _run():
            pm = self._assistant.get_provider_manager() if hasattr(self._assistant, "get_provider_manager") else None
            results = pm.check_availability() if pm else []
            self.providerTestResult.emit(json.dumps({"batch": True, "results": results}))
            self.loadProviders()
        threading.Thread(target=_run, daemon=True).start()

    # ── Wake Word, Devices, Startup & Background Lifecycle ───────────────────

    @Slot()
    def loadWakeWordStatus(self):
        if self._wake_word_manager:
            self.wakeWordStatusLoaded.emit(json.dumps(self._wake_word_manager.get_status()))

    @Slot()
    def downloadVoskModel(self):
        def _dl():
            try:
                from backend.voice.wake_word import VoskWakeWordProvider
                self.voskDownloadProgress.emit(5)
                path = VoskWakeWordProvider.download_model(progress_cb=lambda pct: self.voskDownloadProgress.emit(int(pct)))
                self._emit_notification("Wake-Word Ready", f"Offline model installed ({path.name}).", "success")
                if self._wake_word_manager:
                    from backend.database.db_manager import db
                    if db.get_setting("wake_word_enabled", "false") == "true":
                        self._wake_word_manager.start_keyword_listening()
                    self.loadWakeWordStatus()
            except Exception as e:
                self.voskDownloadProgress.emit(-1)
                self._emit_notification("Model Download Failed", str(e), "error")
        threading.Thread(target=_dl, daemon=True).start()

    @Slot()
    def loadStartupStatus(self):
        from backend.system.startup import is_startup_enabled
        import sys
        self.startupStatusLoaded.emit(json.dumps({
            "enabled": is_startup_enabled(),
            "supported": sys.platform == "win32",
        }))

    @Slot(bool)
    def setStartupEnabled(self, enabled: bool):
        from backend.system.startup import set_startup_enabled, is_startup_enabled
        try:
            set_startup_enabled(bool(enabled))
            actual = is_startup_enabled()
            self.startupStatusLoaded.emit(json.dumps({"enabled": actual, "supported": True}))
            self._emit_notification(
                "Windows Startup",
                "VYOM will launch in background when Windows starts." if actual else "Windows startup launch disabled.",
                "success",
            )
        except Exception as e:
            self._emit_notification("Startup Error", str(e), "error")

    @Slot(bool)
    def setAppPaused(self, paused: bool):
        paused = bool(paused)
        if hasattr(self._assistant, "set_paused"):
            self._assistant.set_paused(paused)
        if self._wake_word_manager:
            self._wake_word_manager.set_user_paused(paused)
            self.loadWakeWordStatus()
        self.appPausedChanged.emit(paused)

    @Slot()
    def hideToTray(self):
        self.hideToTrayRequested.emit()

    @Slot()
    def minimizeWindow(self):
        self.minimizeWindowRequested.emit()

    @Slot()
    def showFloatingAssistant(self):
        self.showFloatingRequested.emit()

    @Slot()
    def quitApplication(self):
        self.quitApplicationRequested.emit()

    # ── Weather & Audio Devices ──────────────────────────────────────────────

    @Slot(str)
    def loadWeather(self, city: str):
        from backend.modules.weather import WeatherModule
        city = self._validate_string(city, 100)
        def fetch():
            data = WeatherModule.get_weather(city or None)
            self.weatherLoaded.emit(json.dumps(data))
        threading.Thread(target=fetch, daemon=True).start()

    @Slot()
    def loadMicrophoneDevices(self):
        from backend.voice.microphone import audio_manager
        devices = audio_manager.list_devices()
        self.microphoneDevicesLoaded.emit(json.dumps(devices))
        self.loadMicrophoneStatus()

    @Slot()
    def refreshMicrophoneDevices(self):
        from backend.voice.microphone import audio_manager
        if self._listening or audio_manager.is_utterance_active():
            self._emit_notification("Microphone Busy", "Finish the active spoken command before refreshing devices.", "info")
            return
        if self._wake_word_manager:
            self._wake_word_manager.pause_keyword_listening()
        audio_manager.refresh_portaudio()
        devices = audio_manager.list_devices()
        if self._wake_word_manager:
            self._wake_word_manager.resume_keyword_listening()
        self.microphoneDevicesLoaded.emit(json.dumps(devices))
        self.loadMicrophoneStatus()
        self.loadWakeWordStatus()
        self._emit_notification("Audio Devices", f"Detected {len(devices)} compatible input device(s).", "success" if devices else "warning")

    @Slot()
    def loadMicrophoneStatus(self):
        from backend.voice.microphone import audio_manager
        if self._wake_word_manager:
            st = self._wake_word_manager.get_status()
            st["testing"] = audio_manager.is_test_running
            self.microphoneStatusLoaded.emit(json.dumps(st))
            return
        res = audio_manager.resolve_from_db()
        dev = res.get("device") or {}
        from backend.database.db_manager import db
        self.microphoneStatusLoaded.emit(json.dumps({
            "enabled": False,
            "listening": False,
            "paused": False,
            "muted": db.get_setting("mic_muted", "false") == "true",
            "mode": "ptt",
            "testing": audio_manager.is_test_running,
            "active_device_name": dev.get("name", "Unavailable"),
            "active_device_uid": dev.get("uid", ""),
            "active_device_type": dev.get("device_type", "other"),
            "active_device_host": dev.get("host_api", ""),
            "active_samplerate": dev.get("default_samplerate", 16000),
            "selection_mode": res.get("selection_mode", "auto"),
            "fallback_active": res.get("fallback_active", False),
            "fallback_reason": res.get("fallback_reason", ""),
            "permission_allowed": res.get("permission_allowed", True),
            "permission_reason": res.get("permission_reason", ""),
            "sensitivity": int(float(db.get_setting("mic_sensitivity", "60") or 60)),
            "noise_suppression": db.get_setting("mic_noise_suppression", "true") != "false",
            "vad_enabled": db.get_setting("mic_vad_enabled", "true") != "false",
        }))

    @Slot(bool)
    def setMicrophoneMuted(self, muted: bool):
        from backend.database.db_manager import db
        from backend.voice.microphone import audio_manager
        muted = bool(muted)
        db.set_setting("mic_muted", "true" if muted else "false")
        if muted:
            audio_manager.stop_mic_test()
            self.stopMicrophone()
        if self._wake_word_manager:
            self._wake_word_manager.set_muted(muted)
            self.loadWakeWordStatus()
        self.loadMicrophoneStatus()
        self._emit_notification(
            "Microphone Muted" if muted else "Microphone Unmuted",
            "All microphone capture paused immediately." if muted else "Microphone ready.",
            "info",
        )

    @Slot()
    def startMicrophoneTest(self):
        from backend.voice.microphone import audio_manager
        if self._listening:
            self.stopMicrophone()
        if self._wake_word_manager:
            self._wake_word_manager.pause_keyword_listening()

        def _on_status(st: dict):
            self.micTestStateChanged.emit(json.dumps(st))
            if not st.get("running", False):
                if self._wake_word_manager:
                    self._wake_word_manager.resume_keyword_listening()
                self.loadMicrophoneStatus()

        audio_manager.start_mic_test(
            level_callback=lambda lvl: self.micTestLevelChanged.emit(float(lvl)),
            status_callback=_on_status,
            duration=8.0,
        )
        self.loadMicrophoneStatus()

    @Slot()
    def stopMicrophoneTest(self):
        from backend.voice.microphone import audio_manager
        audio_manager.stop_mic_test()
        if self._wake_word_manager:
            self._wake_word_manager.resume_keyword_listening()
        self.micTestLevelChanged.emit(0.0)
        self.micTestStateChanged.emit(json.dumps({"running": False, "message": "Microphone test stopped."}))
        self.loadMicrophoneStatus()

    @Slot()
    def loadVoices(self):
        def _fetch():
            self._assistant._lazy_init()
            voices = self._assistant._tts.get_voices() if self._assistant._tts else []
            self.voicesLoaded.emit(json.dumps(voices))
        threading.Thread(target=_fetch, daemon=True).start()

    # ── Utilities ─────────────────────────────────────────────────────────────

    @Slot(str)
    def openApplication(self, app_name: str):
        from backend.automation.app_launcher import AppLauncher
        app_name = self._validate_string(app_name, 50)
        launched = AppLauncher.open_app(app_name)
        if not launched:
            self._emit_notification("App Launcher", f"Unknown app: {app_name}", "warning")

    @Slot(str)
    def openURL(self, url: str):
        from backend.automation.browser_control import BrowserControl
        url = self._validate_string(url, 500)
        if not BrowserControl.open_validated_url(url):
            self._emit_notification("Blocked URL", "Only approved safe domains can be opened directly.", "warning")

    @Slot(str, str)
    def webSearch(self, engine: str, query: str):
        from backend.automation.browser_control import BrowserControl
        query = self._validate_string(query, 300)
        engine = self._validate_string(engine, 20).lower()
        if engine == "youtube":
            BrowserControl.search_youtube(query)
        elif engine == "wikipedia":
            BrowserControl.search_wikipedia(query)
        else:
            BrowserControl.search_google(query)

    @Slot()
    def takeScreenshot(self):
        from backend.automation.system_control import SystemControl
        def snap():
            path = SystemControl.take_screenshot()
            self._emit_notification("Screenshot", f"Saved: {path}", "success")
        threading.Thread(target=snap, daemon=True).start()

    # ── Persistent Memory Controls ───────────────────────────────────────────

    @Slot(str)
    def loadMemories(self, search: str = ""):
        from backend.memory.memory_manager import memory_manager
        q = self._validate_string(search, 200)
        self.memoriesLoaded.emit(json.dumps(memory_manager.list_memories(search=q)))

    @Slot(str, str)
    def saveMemory(self, category: str, content: str):
        from backend.memory.memory_manager import memory_manager
        cat = self._validate_string(category, 24) or "fact"
        text = self._validate_string(content, 500)
        ok, msg, _ = memory_manager.save_memory(text, category=cat, source="ui_manual")
        self.loadMemories("")
        self._emit_notification("Memory", msg, "success" if ok else "warning")

    @Slot(int, str, str, bool)
    def updateMemory(self, memory_id: int, category: str, content: str, is_pinned: bool):
        from backend.memory.memory_manager import memory_manager
        ok, msg, _ = memory_manager.update_memory(
            int(memory_id),
            self._validate_string(content, 500),
            category=self._validate_string(category, 24) or "fact",
            is_pinned=bool(is_pinned),
        )
        self.loadMemories("")
        self._emit_notification("Memory", msg, "success" if ok else "warning")

    @Slot(int)
    def deleteMemory(self, memory_id: int):
        from backend.memory.memory_manager import memory_manager
        ok, msg = memory_manager.delete_memory(int(memory_id))
        self.loadMemories("")
        self._emit_notification("Memory", msg, "info" if ok else "warning")

    @Slot()
    def clearMemories(self):
        from backend.memory.memory_manager import memory_manager
        ok, cnt = memory_manager.clear_all_memories()
        self.loadMemories("")
        self._emit_notification(
            "Memory Cleared",
            f"Deleted and verified removal of {cnt} saved memory item(s)." if ok else "Some memories could not be removed.",
            "info",
        )

    # ── Agent Action Audit Logs & Safe Folder Organizer ──────────────────────

    @Slot()
    def loadActionLogs(self):
        from backend.database.db_manager import db
        self.actionLogsLoaded.emit(json.dumps(db.get_action_logs(limit=100)))

    @Slot()
    def clearActionLogs(self):
        from backend.database.db_manager import db
        db.clear_action_logs()
        self.loadActionLogs()
        self._emit_notification("Action Log", "Agent execution log cleared.", "info")

    @Slot()
    def pickFolderForOrganize(self):
        from PySide6.QtWidgets import QApplication, QFileDialog
        parent = QApplication.activeWindow()
        folder = QFileDialog.getExistingDirectory(parent, "Select User Folder to Organize Safely")
        if folder:
            self.folderPicked.emit(folder)
            self._assistant.process_text_input(f"organize folder {folder}")

    # ── Multimodal Attachments (Images & Documents) ──────────────────────────

    @Slot()
    def pickAttachment(self):
        from PySide6.QtWidgets import QApplication, QFileDialog
        parent = QApplication.activeWindow()
        flt = (
            "Supported Files (*.png *.jpg *.jpeg *.webp *.bmp *.gif *.pdf *.docx *.txt *.md *.csv *.json *.log *.py *.js);;"
            "Images (*.png *.jpg *.jpeg *.webp *.bmp *.gif);;"
            "Documents (*.pdf *.docx *.txt *.md *.csv *.json *.log)"
        )
        file_path, _ = QFileDialog.getOpenFileName(parent, "Attach Image or Document to VYOM", "", flt)
        if file_path:
            self.inspectAttachment(file_path)

    @Slot(str)
    def inspectAttachment(self, file_path: str):
        from backend.multimodal.processor import multimodal_processor
        res = multimodal_processor.inspect_file(file_path)
        if not res.get("ok"):
            self._emit_notification("Attachment Error", res.get("error", "Unsupported file."), "warning")
            self.attachmentInspected.emit(json.dumps(res))
            return
        pm = self._assistant.get_provider_manager() if hasattr(self._assistant, "get_provider_manager") else None
        transfer = pm.describe_transfer_target(has_images=(res["kind"] == "image")) if pm else {"configured": False, "is_local": True}
        safe_meta = {
            "ok": True,
            "kind": res["kind"],
            "name": res["name"],
            "path": res["path"],
            "ext": res["ext"],
            "summary": res["summary"],
            "warning": res.get("warning", ""),
            "preview_data_url": res.get("preview_data_url", ""),
            "transfer_target": transfer,
        }
        self.attachmentInspected.emit(json.dumps(safe_meta))

    @Slot(str, str, bool)
    def sendMultimodalMessage(self, text: str, attachments_json: str, cloud_confirmed: bool = False):
        text = self._validate_string(text, 4000)
        try:
            attachments = json.loads(attachments_json) if attachments_json else []
            if not isinstance(attachments, list):
                attachments = []
        except Exception:
            attachments = []
        self._assistant.process_multimodal_input(text, attachments, bool(cloud_confirmed))

    @Slot()
    def clearAllData(self):
        from backend.database.db_manager import db
        db.clear_all_data()
        self.loadNotes("")
        self.loadTasks()
        self.loadReminders()
        self.loadConversations()
        self.loadMemories("")
        self.loadActionLogs()
        self._emit_notification("Data Cleared", "All local conversations, notes, tasks, reminders, and memories cleared.", "info")

    @Slot()
    def greet(self):
        self._assistant.greet()

    def shutdown(self):
        self._listening = False
        self._mic_cancel_event.set()
        if self._wake_word_manager:
            self._wake_word_manager.shutdown()
