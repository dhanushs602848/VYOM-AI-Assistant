"""
VYOM Core Assistant – orchestrates all features.
"""
import asyncio
import threading
from typing import Optional, Callable
from PySide6.QtCore import QObject, Signal, Slot

from backend.core.command_processor import CommandProcessor, CommandResult
from backend.core.conversation_manager import ConversationManager
from backend.database.db_manager import db


class AssistantState:
    IDLE = 'idle'
    LISTENING = 'listening'
    PROCESSING = 'processing'
    SPEAKING = 'speaking'
    ERROR = 'error'


class VYOMAssistant(QObject):
    # Signals emitted to the bridge/UI
    state_changed = Signal(str)           # AssistantState value
    response_ready = Signal(str)          # Full response text
    response_chunk = Signal(str)          # Streaming chunk
    tts_started = Signal()
    tts_finished = Signal()
    error_occurred = Signal(str)
    command_executed = Signal(str, dict)  # command_name, params
    notification = Signal(str, str)       # title, message

    def __init__(self):
        super().__init__()
        self._state = AssistantState.IDLE
        self._command_processor = CommandProcessor()
        self._conversation = ConversationManager()
        self._tts = None
        self._ai_service = None
        self._lock = threading.Lock()
        self._init_lock = threading.Lock()

    def _lazy_init(self):
        """Lazy-load heavy modules to speed up startup."""
        with self._init_lock:
            if self._tts is None:
                try:
                    from backend.voice.text_to_speech import TTSEngine
                    self._tts = TTSEngine()
                    self._tts.speech_started.connect(self._on_tts_started)
                    self._tts.speech_finished.connect(self._on_tts_finished)
                    self._apply_saved_tts_settings()
                except Exception as e:
                    print(f"[VYOM] TTS init warning: {e}")

            if self._ai_service is None:
                try:
                    from backend.ai.gemini_service import GeminiService
                    self._ai_service = GeminiService()
                except Exception as e:
                    print(f"[VYOM] AI service init warning: {e}")

    def _apply_saved_tts_settings(self):
        if not self._tts:
            return
        rate_str = db.get_setting('speech_rate')
        vol_str = db.get_setting('speech_volume')
        try:
            if rate_str is not None:
                self._tts.set_rate(int(float(rate_str)))
        except (ValueError, TypeError):
            pass
        try:
            if vol_str is not None:
                self._tts.set_volume(float(vol_str) / 100.0)
        except (ValueError, TypeError):
            pass

    def reconfigure_ai(self, api_key: str = None, model: str = None):
        """Reconfigure Gemini AI service with updated credentials or model."""
        if self._ai_service is None:
            self._lazy_init()
        if self._ai_service is not None:
            self._ai_service.reconfigure(api_key=api_key, model=model)

    def apply_tts_settings(self, rate: Optional[int] = None, volume: Optional[float] = None):
        """Apply live TTS rate and volume settings."""
        if self._tts is None:
            return
        if rate is not None:
            self._tts.set_rate(rate)
        if volume is not None:
            self._tts.set_volume(volume)

    def set_state(self, state: str):
        self._state = state
        self.state_changed.emit(state)

    @property
    def state(self):
        return self._state

    @Slot(str)
    def process_text_input(self, text: str):
        """Entry point for text or recognized-speech input."""
        if not text.strip():
            return
        threading.Thread(target=self._process_async, args=(text,), daemon=True).start()

    def _process_async(self, text: str):
        with self._lock:
            self._lazy_init()
            self.set_state(AssistantState.PROCESSING)

            # Save user message
            self._conversation.add_user_message(text)

            # Try local command first
            result: Optional[CommandResult] = self._command_processor.classify(text)

            if result is not None:
                response = self._execute_command(result)
            else:
                response = self._call_ai(text)

            if response:
                self._conversation.add_assistant_message(response)
                self.response_ready.emit(response)
                self._speak(response)
            else:
                self.set_state(AssistantState.IDLE)

    def _execute_command(self, result: CommandResult) -> str:
        """Execute a local command and return response text."""
        from backend.automation.app_launcher import AppLauncher
        from backend.automation.browser_control import BrowserControl
        from backend.automation.system_control import SystemControl
        from backend.modules.notes import NotesModule
        from backend.modules.tasks import TasksModule
        from backend.modules.reminders import RemindersModule
        from backend.modules.calculator import CalculatorModule

        cmd = result.command
        params = result.params
        self.command_executed.emit(cmd, params)

        # Commands that have a pre-built text response
        if result.text_response:
            return result.text_response

        try:
            if cmd == 'open_notepad':
                AppLauncher.open_notepad()
                return "Opening Notepad for you!"
            elif cmd == 'open_calculator':
                AppLauncher.open_calculator()
                return "Opening Calculator!"
            elif cmd == 'open_browser':
                AppLauncher.open_browser()
                return "Opening your browser!"
            elif cmd == 'open_file_explorer':
                AppLauncher.open_file_explorer()
                return "Opening File Explorer!"
            elif cmd == 'open_paint':
                AppLauncher.open_paint()
                return "Opening Paint!"
            elif cmd == 'open_camera':
                AppLauncher.open_camera()
                return "Opening Camera!"
            elif cmd == 'open_google':
                BrowserControl.open_url('https://www.google.com')
                return "Opening Google!"
            elif cmd == 'open_youtube':
                BrowserControl.open_url('https://www.youtube.com')
                return "Opening YouTube!"
            elif cmd == 'open_gmail':
                BrowserControl.open_url('https://mail.google.com')
                return "Opening Gmail!"
            elif cmd == 'open_wikipedia':
                BrowserControl.open_url('https://www.wikipedia.org')
                return "Opening Wikipedia!"
            elif cmd == 'open_github':
                BrowserControl.open_url('https://www.github.com')
                return "Opening GitHub!"
            elif cmd == 'search_google':
                q = params.get('query', '')
                BrowserControl.search_google(q)
                return f"Searching Google for: {q}"
            elif cmd == 'search_youtube':
                q = params.get('query', '')
                BrowserControl.search_youtube(q)
                return f"Searching YouTube for: {q}"
            elif cmd == 'search_wikipedia':
                q = params.get('query', '')
                BrowserControl.search_wikipedia(q)
                return f"Searching Wikipedia for: {q}"
            elif cmd == 'create_note':
                content = params.get('content', '')
                note_id = NotesModule.quick_create(content)
                return f"Note saved! I've created a note titled: \"{content[:40]}\"."
            elif cmd == 'show_notes':
                notes = db.get_notes()
                if not notes:
                    return "You don't have any notes yet. Try saying 'Create a note saying...' to add one!"
                titles = [n['title'] for n in notes[:5]]
                return f"You have {len(notes)} notes. Latest: " + ", ".join(titles)
            elif cmd == 'create_task':
                title = params.get('title', '')
                TasksModule.quick_create(title)
                return f"Task added: \"{title}\". I'll keep track of it for you!"
            elif cmd == 'show_tasks':
                tasks = db.get_tasks(completed=False)
                if not tasks:
                    return "You have no pending tasks. Great job!"
                titles = [t['title'] for t in tasks[:5]]
                return f"You have {len(tasks)} pending tasks: " + ", ".join(titles)
            elif cmd == 'create_reminder':
                content = params.get('content', '')
                RemindersModule.quick_create(content)
                return f"Reminder set! I'll remind you to: {content}"
            elif cmd == 'calculate':
                expr = params.get('expr', '')
                result_val = CalculatorModule.evaluate(expr)
                return f"The result of {expr} is **{result_val}**."
            elif cmd == 'screenshot':
                path = SystemControl.take_screenshot()
                return f"Screenshot saved to: {path}"
            elif cmd == 'lock_computer':
                SystemControl.lock_screen()
                return "Locking your computer now. Stay safe!"
            else:
                return "I recognized that command but couldn't execute it. Please try again."
        except Exception as e:
            self.error_occurred.emit(str(e))
            return f"I encountered an error: {str(e)}"

    def _call_ai(self, text: str) -> str:
        """Call the Gemini AI service with conversation context."""
        if self._ai_service is None:
            return (
                "I'm having trouble connecting to the AI service. "
                "Please check your Gemini API key in Settings, or ensure you have an internet connection."
            )
        try:
            context = self._conversation.get_context_messages()
            response = self._ai_service.chat(text, context[:-1])  # exclude the message we just added
            return response
        except Exception as e:
            self.error_occurred.emit(str(e))
            return f"AI service error: {str(e)}"

    def _speak(self, text: str):
        if self._tts and self._tts.is_available():
            self.set_state(AssistantState.SPEAKING)
            # Strip markdown for TTS
            clean = self._strip_markdown(text)
            self._tts.speak(clean)
        else:
            self.set_state(AssistantState.IDLE)

    def _strip_markdown(self, text: str) -> str:
        import re
        text = re.sub(r'\*\*(.+?)\*\*', r'\1', text)
        text = re.sub(r'\*(.+?)\*', r'\1', text)
        text = re.sub(r'`(.+?)`', r'\1', text)
        text = re.sub(r'#+\s*', '', text)
        text = re.sub(r'\[(.+?)\]\(.+?\)', r'\1', text)
        return text.strip()

    def _on_tts_started(self):
        self.tts_started.emit()

    def _on_tts_finished(self):
        self.tts_finished.emit()
        self.set_state(AssistantState.IDLE)

    def stop_speaking(self):
        if self._tts:
            self._tts.stop()
        self.set_state(AssistantState.IDLE)

    def greet(self):
        """Play welcome greeting."""
        self._lazy_init()
        greeting = "Namaste! VYOM is ready. How can I help you?"
        self.response_ready.emit(greeting)
        self._speak(greeting)

    def new_conversation(self):
        self._conversation.new_conversation()

    def clear_conversation(self):
        self._conversation.clear_current()

    def get_conversations(self) -> list:
        return self._conversation.get_all_conversations()

    def get_messages(self) -> list:
        return self._conversation.get_messages_for_display()

    def load_conversation(self, conv_id: int):
        self._conversation.load_conversation(conv_id)

    def delete_conversation(self, conv_id: int):
        self._conversation.delete_conversation(conv_id)
