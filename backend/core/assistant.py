"""
VYOM Core Assistant – orchestrates commands, multi-provider AI, TTS, and confirmation flow.
"""
from dataclasses import dataclass, field
import re
import threading
import uuid
from typing import Dict, List, Optional
from PySide6.QtCore import QObject, Signal, Slot

from backend.core.command_processor import CommandProcessor, CommandResult
from backend.core.conversation_manager import ConversationManager
from backend.database.db_manager import db
from backend.agent.tools import AgentProposal, desktop_agent
from backend.memory.memory_manager import memory_manager
from backend.multimodal.processor import multimodal_processor


@dataclass
class PendingCloudPrompt:
    text: str
    attachments: List[dict]
    provider_name: str
    file_names: List[str] = field(default_factory=list)


class AssistantState:
    IDLE = "idle"
    ACTIVATING = "activating"
    LISTENING = "listening"
    PROCESSING = "processing"
    SPEAKING = "speaking"
    CONFIRMATION = "confirmation"
    ERROR = "error"
    SUCCESS = "success"


class VYOMAssistant(QObject):
    state_changed = Signal(str)
    response_ready = Signal(str)
    response_chunk = Signal(str)
    tts_started = Signal()
    tts_finished = Signal()
    audio_level = Signal(float)
    error_occurred = Signal(str)
    command_executed = Signal(str, dict)
    notification = Signal(str, str)
    confirmation_requested = Signal(str, str, str)  # action_id, title, message
    provider_changed = Signal(str)                  # human-readable provider/model label
    agent_progress = Signal(str, str)               # tool_or_stage, human status
    action_logged = Signal()                        # triggers UI audit log / memory refresh
    followup_listen_requested = Signal()            # continuous voice conversation follow-up

    def __init__(self):
        super().__init__()
        self._state = AssistantState.IDLE
        self._command_processor = CommandProcessor()
        self._conversation = ConversationManager()
        self._tts = None
        self._provider_manager = None
        self._ai_service = None  # backward-compat alias if referenced
        self._lock = threading.Lock()
        self._init_lock = threading.Lock()
        self._gen_cancel_event = threading.Event()
        self._paused = False
        self._pending_confirmations: Dict[str, object] = {}
        self._last_turn_was_voice = False
        self._voice_followup_count = 0
        self._allow_followup_after_tts = False

    def _lazy_init(self):
        """Lazy-load TTS and AI ProviderManager."""
        with self._init_lock:
            if self._tts is None:
                try:
                    from backend.voice.text_to_speech import TTSEngine
                    self._tts = TTSEngine()
                    self._tts.speech_started.connect(self._on_tts_started)
                    self._tts.speech_finished.connect(self._on_tts_finished)
                    self._tts.speech_level.connect(self.audio_level)
                    self._apply_saved_tts_settings()
                except Exception as e:
                    print(f"[VYOM] TTS init warning: {e}")

            if self._provider_manager is None:
                try:
                    from backend.ai.providers.provider_manager import ProviderManager
                    self._provider_manager = ProviderManager()
                    self._ai_service = self._provider_manager.get_provider("gemini")
                    self.provider_changed.emit(self._provider_manager.active_label)
                except Exception as e:
                    print(f"[VYOM] ProviderManager init warning: {e}")

    def _apply_saved_tts_settings(self):
        if not self._tts:
            return
        rate_str = db.get_setting("speech_rate")
        vol_str = db.get_setting("speech_volume")
        voice_id = db.get_setting("speech_voice_id")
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
        if voice_id:
            self._tts.set_voice(voice_id)

    def get_provider_manager(self):
        self._lazy_init()
        return self._provider_manager

    def reconfigure_ai(self, api_key: str = None, model: str = None):
        """Refresh AI providers after settings/credential updates."""
        self._lazy_init()
        if self._provider_manager:
            self._provider_manager.clear_cooldowns()
            self.provider_changed.emit(self._provider_manager.active_label)

    def apply_tts_settings(self, rate: Optional[int] = None, volume: Optional[float] = None, voice_id: Optional[str] = None):
        if self._tts is None:
            return
        if rate is not None:
            self._tts.set_rate(rate)
        if volume is not None:
            self._tts.set_volume(volume)
        if voice_id:
            self._tts.set_voice(voice_id)

    def set_state(self, state: str):
        self._state = state
        self.state_changed.emit(state)

    @property
    def state(self):
        return self._state

    def set_paused(self, paused: bool):
        self._paused = bool(paused)
        if self._paused:
            self.stop_speaking()
            self.stop_generation()

    @property
    def is_paused(self) -> bool:
        return self._paused

    @Slot(str)
    def process_text_input(self, text: str, from_voice: bool = False):
        """Entry point for text or recognized-speech input."""
        if not text or not text.strip():
            return
        if self._paused:
            self.notification.emit("VYOM Paused", "Resume VYOM from the tray or dashboard to process commands.")
            return
        threading.Thread(
            target=self._process_async,
            args=(text, None, False, bool(from_voice)),
            daemon=True,
        ).start()

    def process_multimodal_input(self, text: str, attachments: Optional[List[dict]] = None, cloud_confirmed: bool = False):
        """Entry point for multimodal messages with image/document attachments."""
        if not (text or "").strip() and not attachments:
            return
        if self._paused:
            self.notification.emit("VYOM Paused", "Resume VYOM from the tray or dashboard to process commands.")
            return
        threading.Thread(
            target=self._process_async,
            args=(text or "", attachments or [], bool(cloud_confirmed), False),
            daemon=True,
        ).start()

    def stop_generation(self):
        self._gen_cancel_event.set()
        self._allow_followup_after_tts = False

    def request_confirmation_for_action(self, command: str, title: str, message: str, params: dict = None):
        action_id = uuid.uuid4().hex[:10]
        self._pending_confirmations[action_id] = CommandResult(command, params or {}, requires_confirmation=True)
        db.log_action(command, title, status="proposed", outcome=message[:300], requires_confirmation=True)
        self.action_logged.emit()
        self.set_state(AssistantState.CONFIRMATION)
        self.confirmation_requested.emit(action_id, title, message)
        return action_id

    def resolve_confirmation(self, action_id: str, accepted: bool):
        item = self._pending_confirmations.pop(action_id, None)
        if not item:
            self.set_state(AssistantState.IDLE)
            return
        if not accepted:
            name = getattr(item, "command", None) or getattr(item, "tool", "external_upload")
            db.log_action(str(name), "User cancelled confirmation", status="cancelled", outcome="Cancelled by user", requires_confirmation=True)
            self.action_logged.emit()
            msg = "Action cancelled."
            self._conversation.add_assistant_message(msg)
            self.response_ready.emit(msg)
            self._speak(msg)
            return

        # Execute confirmed item (CommandResult, AgentProposal, or PendingCloudPrompt)
        if isinstance(item, PendingCloudPrompt):
            threading.Thread(
                target=self._process_async,
                args=(item.text, item.attachments, True, False, True),
                daemon=True,
            ).start()
            return

        if isinstance(item, CommandResult):
            item.requires_confirmation = False
        elif isinstance(item, AgentProposal):
            item.requires_confirmation = False
        threading.Thread(target=self._run_confirmed_result, args=(item,), daemon=True).start()

    def _run_confirmed_result(self, item):
        with self._lock:
            self._lazy_init()
            self.set_state(AssistantState.PROCESSING)
            if isinstance(item, AgentProposal):
                response = desktop_agent.execute_proposal(
                    item,
                    step_cb=lambda t, s: self.agent_progress.emit(t, s),
                )
                self.command_executed.emit(item.tool, item.params)
                self.action_logged.emit()
            else:
                response = self._execute_command(item)
                db.log_action(item.command, f"Executed {item.command}", status="executed", outcome=(response or "")[:300], requires_confirmation=True)
                self.action_logged.emit()
            if response:
                self._conversation.add_assistant_message(response)
                self.response_ready.emit(response)
                self._speak(response)
            else:
                self.set_state(AssistantState.IDLE)

    def _process_async(
        self,
        text: str,
        attachments: Optional[List[dict]] = None,
        cloud_confirmed: bool = False,
        from_voice: bool = False,
        skip_user_log: bool = False,
    ):
        with self._lock:
            self._lazy_init()
            self._gen_cancel_event.clear()
            self.set_state(AssistantState.PROCESSING)

            self._last_turn_was_voice = bool(from_voice)
            low_clean = (text or "").strip().lower()
            if from_voice:
                if any(p in low_clean for p in ("stop conversation", "that's all", "thats all", "stop talking", "goodbye", "bye vyom")):
                    self._voice_followup_count = 0
                    self._allow_followup_after_tts = False
                else:
                    self._allow_followup_after_tts = True
            else:
                self._voice_followup_count = 0
                self._allow_followup_after_tts = False

            att_list = list(attachments or [])
            if not skip_user_log:
                display_msg = (text or "").strip()
                if att_list:
                    names = ", ".join(a.get("name", "attachment") for a in att_list)
                    display_msg = f"{display_msg}\n\n[Attached: {names}]" if display_msg else f"[Attached: {names}]"
                if display_msg:
                    self._conversation.add_user_message(display_msg)

            # ── Multimodal branch ────────────────────────────────────────────
            if att_list:
                self.agent_progress.emit("multimodal", "Inspecting attached file(s)...")
                aug_prompt, image_payloads, errors = multimodal_processor.prepare_for_prompt(att_list, text)
                if errors and not image_payloads and aug_prompt == text:
                    err_msg = "Could not process attachment(s):\n- " + "\n- ".join(errors)
                    self._conversation.add_assistant_message(err_msg)
                    self.response_ready.emit(err_msg)
                    self._speak(err_msg)
                    return

                target = (
                    self._provider_manager.describe_transfer_target(has_images=bool(image_payloads))
                    if self._provider_manager
                    else {"configured": False, "is_local": True}
                )
                require_upload_confirm = db.get_setting("confirm_cloud_file_upload", "true") != "false"
                if target.get("configured") and not target.get("is_local") and not cloud_confirmed and require_upload_confirm:
                    action_id = uuid.uuid4().hex[:10]
                    names = [a.get("name", "file") for a in att_list]
                    self._pending_confirmations[action_id] = PendingCloudPrompt(
                        text=text,
                        attachments=att_list,
                        provider_name=target.get("provider", "Cloud AI"),
                        file_names=names,
                    )
                    msg = (
                        f"Send {', '.join(names)} to external cloud provider "
                        f"{target.get('provider')} ({target.get('model')}) for analysis?"
                    )
                    db.log_action("external_upload", msg, status="proposed", outcome="Awaiting upload consent", requires_confirmation=True)
                    self.action_logged.emit()
                    self.set_state(AssistantState.CONFIRMATION)
                    self.confirmation_requested.emit(action_id, "Confirm External File Upload", msg)
                    return

                self.agent_progress.emit("multimodal", f"Analyzing with {target.get('provider', 'AI')}...")
                response = self._call_ai(aug_prompt, attachments=image_payloads, raw_query=text)
                if errors:
                    response = f"*Attachment warning: {'; '.join(errors)}*\n\n" + response
                if response:
                    db.log_action("multimodal_analysis", f"Analyzed {len(att_list)} attachment(s)", status="executed", outcome="Completed")
                    self.action_logged.emit()
                    self._conversation.add_assistant_message(response)
                    self.response_ready.emit(response)
                    self._speak(response)
                else:
                    self.set_state(AssistantState.IDLE)
                return

            # ── Standard Voice/Text & Agent Action routing ───────────────────
            result: Optional[CommandResult] = self._command_processor.classify(text)
            if result is not None:
                if result.requires_confirmation:
                    action_id = uuid.uuid4().hex[:10]
                    self._pending_confirmations[action_id] = result
                    self.set_state(AssistantState.CONFIRMATION)
                    prompt_msg = "Please confirm locking your computer screen." if result.command == "lock_computer" else f"Confirm action: {result.command}"
                    db.log_action(result.command, prompt_msg, status="proposed", outcome="Awaiting confirmation", requires_confirmation=True)
                    self.action_logged.emit()
                    self.confirmation_requested.emit(action_id, "Confirm Action", prompt_msg)
                    return
                self.agent_progress.emit(result.command, f"Running {result.command.replace('_', ' ')}...")
                response = self._execute_command(result)
                if result.command not in ("hello", "help", "goodbye"):
                    db.log_action(result.command, f"Ran {result.command}", status="executed", outcome=(response or "")[:240])
                    self.action_logged.emit()
            else:
                proposal = desktop_agent.plan_deterministic(text)
                if proposal is None and db.get_setting("ai_agent_tools_enabled", "true") != "false":
                    proposal = desktop_agent.maybe_plan_with_ai(text, self._provider_manager)

                if proposal is not None:
                    if proposal.requires_confirmation:
                        action_id = uuid.uuid4().hex[:10]
                        self._pending_confirmations[action_id] = proposal
                        db.log_action(proposal.tool, proposal.confirm_message, status="proposed", outcome="Awaiting confirmation", requires_confirmation=True)
                        self.action_logged.emit()
                        self.set_state(AssistantState.CONFIRMATION)
                        self.confirmation_requested.emit(action_id, proposal.confirm_title, proposal.confirm_message)
                        return
                    response = desktop_agent.execute_proposal(
                        proposal,
                        step_cb=lambda t, s: self.agent_progress.emit(t, s),
                    )
                    self.command_executed.emit(proposal.tool, proposal.params)
                    self.action_logged.emit()
                else:
                    if from_voice and any(p in low_clean for p in ("stop conversation", "that's all", "thats all", "stop talking")):
                        self._allow_followup_after_tts = False
                        response = "Understood. Standing by."
                    else:
                        response = self._call_ai(text)

            if response:
                self._conversation.add_assistant_message(response)
                self.response_ready.emit(response)
                self._speak(response)
            else:
                self.set_state(AssistantState.IDLE)

    def _execute_command(self, result: CommandResult) -> str:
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

        if result.text_response:
            return result.text_response

        try:
            if cmd == "open_notepad":
                AppLauncher.open_notepad()
                return "Opening Notepad."
            elif cmd == "open_calculator":
                AppLauncher.open_calculator()
                return "Opening Calculator."
            elif cmd == "open_browser":
                AppLauncher.open_browser()
                return "Opening your default browser."
            elif cmd == "open_file_explorer":
                AppLauncher.open_file_explorer()
                return "Opening File Explorer."
            elif cmd == "open_paint":
                AppLauncher.open_paint()
                return "Opening Paint."
            elif cmd == "open_camera":
                AppLauncher.open_camera()
                return "Opening Camera."
            elif cmd == "open_google":
                BrowserControl.open_url("https://www.google.com")
                return "Opening Google."
            elif cmd == "open_youtube":
                BrowserControl.open_url("https://www.youtube.com")
                return "Opening YouTube."
            elif cmd == "open_gmail":
                BrowserControl.open_url("https://mail.google.com")
                return "Opening Gmail."
            elif cmd == "open_wikipedia":
                BrowserControl.open_url("https://www.wikipedia.org")
                return "Opening Wikipedia."
            elif cmd == "open_github":
                BrowserControl.open_url("https://www.github.com")
                return "Opening GitHub."
            elif cmd == "search_google":
                q = params.get("query", "")
                BrowserControl.search_google(q)
                return f"Searching Google for: {q}"
            elif cmd == "search_youtube":
                q = params.get("query", "")
                BrowserControl.search_youtube(q)
                return f"Searching YouTube for: {q}"
            elif cmd == "search_wikipedia":
                q = params.get("query", "")
                BrowserControl.search_wikipedia(q)
                return f"Searching Wikipedia for: {q}"
            elif cmd == "create_note":
                content = params.get("content", "")
                NotesModule.quick_create(content)
                return f'Note saved: "{content[:40]}".'
            elif cmd == "show_notes":
                notes = db.get_notes()
                if not notes:
                    return "You don't have any notes yet. Try saying 'Create a note saying...' to add one."
                titles = [n["title"] for n in notes[:5]]
                return f"You have {len(notes)} notes. Latest: " + ", ".join(titles)
            elif cmd == "create_task":
                title = params.get("title", "")
                TasksModule.quick_create(title)
                return f'Task added: "{title}".'
            elif cmd == "show_tasks":
                tasks = db.get_tasks(completed=False)
                if not tasks:
                    return "You have no pending tasks."
                titles = [t["title"] for t in tasks[:5]]
                return f"You have {len(tasks)} pending tasks: " + ", ".join(titles)
            elif cmd == "create_reminder":
                content = params.get("content", "")
                RemindersModule.quick_create(content)
                return f"Reminder scheduled for 5 minutes from now: {content}"
            elif cmd == "calculate":
                expr = params.get("expr", "")
                result_val = CalculatorModule.evaluate(expr)
                return f"The result of {expr} is **{result_val}**."
            elif cmd == "screenshot":
                path = SystemControl.take_screenshot()
                if path.startswith("Screenshot failed") or path.startswith("Screenshot not available"):
                    return path
                return f"Screenshot saved to: {path}"
            elif cmd == "set_volume":
                lvl = max(0, min(100, int(params.get("level", 50))))
                ok = SystemControl.set_volume(lvl)
                return f"System volume set to {lvl}%." if ok else "Could not adjust system volume on this device."
            elif cmd == "lock_computer":
                SystemControl.lock_screen()
                return "Locking your computer now."
            else:
                return "I recognized that command, but no handler is available for it."
        except Exception as e:
            self.error_occurred.emit(str(e))
            return f"Action failed: {str(e)}"

    def _call_ai(
        self,
        text: str,
        attachments: Optional[List[dict]] = None,
        raw_query: Optional[str] = None,
    ) -> str:
        """Call the centralized multi-provider AI manager with memory & conversation context."""
        if self._provider_manager is None:
            return (
                "AI provider manager failed to initialize. "
                "Check your provider settings or use local commands."
            )
        try:
            context = self._conversation.get_context_messages()
            history = context[:-1]  # exclude current user message just saved
            companion_ctx = memory_manager.build_companion_context(raw_query or text)

            def _on_chunk(chunk: str):
                self.response_chunk.emit(chunk)

            response, pid, model, notice = self._provider_manager.chat(
                message=text,
                history=history,
                stream_callback=_on_chunk,
                cancel_event=self._gen_cancel_event,
                attachments=attachments,
                extra_system_context=companion_ctx,
            )
            if pid != "none":
                self.provider_changed.emit(self._provider_manager.active_label)
            if notice:
                self.notification.emit("AI Provider Switched", notice)
            return response
        except Exception as e:
            self.error_occurred.emit(str(e))
            return f"AI service error: {str(e)}"

    def _speak(self, text: str):
        if self._tts and self._tts.is_available() and not self._paused:
            self.set_state(AssistantState.SPEAKING)
            clean = self._strip_markdown(text)
            self._tts.speak(clean)
        else:
            self._allow_followup_after_tts = False
            self.set_state(AssistantState.IDLE)

    def _strip_markdown(self, text: str) -> str:
        text = re.sub(r"```[\s\S]*?```", " code snippet omitted. ", text)
        text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
        text = re.sub(r"\*(.+?)\*", r"\1", text)
        text = re.sub(r"`(.+?)`", r"\1", text)
        text = re.sub(r"#+\s*", "", text)
        text = re.sub(r"\[(.+?)\]\(.+?\)", r"\1", text)
        return text.strip()

    def _on_tts_started(self):
        self.tts_started.emit()

    def _on_tts_finished(self):
        self.tts_finished.emit()
        if self._state == AssistantState.SPEAKING:
            self.set_state(AssistantState.IDLE)
        if (
            self._allow_followup_after_tts
            and not self._paused
            and self._voice_followup_count < 4
            and db.get_setting("continuous_voice_mode", "false") == "true"
            and db.get_setting("mic_muted", "false") != "true"
        ):
            self._allow_followup_after_tts = False
            self._voice_followup_count += 1
            self.followup_listen_requested.emit()
        else:
            self._allow_followup_after_tts = False

    def stop_speaking(self):
        self._allow_followup_after_tts = False
        self._voice_followup_count = 0
        if self._tts:
            self._tts.stop()
        if self._state == AssistantState.SPEAKING:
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

    def shutdown(self):
        self.stop_generation()
        if self._tts:
            self._tts.shutdown()
