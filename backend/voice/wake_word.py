"""
VYOM Wake Word – modular wake-word provider architecture.
Push-to-Talk is always available as a reliable fallback.
Keyword spotting (online) attempts to detect "Namaste Vyom" / "Hey Vyom".
"""
import threading
import queue
import os
from abc import ABC, abstractmethod
from typing import Callable, Optional


class WakeWordProvider(ABC):
    """Abstract wake-word provider interface."""

    @abstractmethod
    def start(self, callback: Callable[[], None]):
        """Start listening. Call callback() when wake phrase is detected."""

    @abstractmethod
    def stop(self):
        """Stop listening."""

    @abstractmethod
    def is_available(self) -> bool:
        pass


class KeywordSpottingProvider(WakeWordProvider):
    """
    Online keyword spotting using Google Speech Recognition.
    Continuously listens in a background thread.
    Not true offline wake-word – requires internet.
    """

    def __init__(self):
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._paused = False
        self._stop_event = threading.Event()
        self._callback: Optional[Callable] = None
        self._wake_phrases = [
            os.getenv('WAKE_PHRASE_PRIMARY', 'namaste vyom').lower(),
            os.getenv('WAKE_PHRASE_SECONDARY', 'hey vyom').lower(),
        ]

    def start(self, callback: Callable[[], None]):
        if self._running:
            return
        self._callback = callback
        self._running = True
        self._paused = False
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._listen_loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        self._stop_event.set()

    def pause(self):
        self._paused = True

    def resume(self):
        self._paused = False

    def is_available(self) -> bool:
        try:
            import speech_recognition as sr  # noqa: F401
            try:
                import pyaudio  # noqa: F401
                return True
            except ImportError:
                from backend.voice.microphone import MicrophoneStream
                return MicrophoneStream.is_available() and len(MicrophoneStream.list_devices()) > 0
        except ImportError:
            return False

    def _capture_audio(self, recognizer):
        import speech_recognition as sr
        try:
            import pyaudio  # noqa: F401
            with sr.Microphone(sample_rate=16000) as source:
                recognizer.adjust_for_ambient_noise(source, duration=0.2)
                return recognizer.listen(source, timeout=2, phrase_time_limit=4)
        except ImportError:
            from backend.voice.microphone import MicrophoneStream
            pcm = MicrophoneStream.capture_utterance(
                timeout=2.0,
                phrase_timeout=4.0,
                pause_threshold=0.5,
                sample_rate=16000,
                cancel_event=self._stop_event,
            )
            if not pcm:
                return None
            return sr.AudioData(pcm, 16000, 2)

    def _listen_loop(self):
        try:
            import speech_recognition as sr
            recognizer = sr.Recognizer()
            recognizer.energy_threshold = 400
            recognizer.dynamic_energy_threshold = True
            recognizer.pause_threshold = 0.5

            print("[WakeWord] Keyword spotting started. Listening for:", self._wake_phrases)

            while self._running:
                if self._paused:
                    self._stop_event.wait(0.25)
                    continue
                try:
                    try:
                        audio = self._capture_audio(recognizer)
                    except sr.WaitTimeoutError:
                        continue
                    if audio is None or not self._running or self._paused:
                        continue
                    try:
                        text = recognizer.recognize_google(audio, language='en-IN').lower()
                        print(f"[WakeWord] Heard: {text}")
                        for phrase in self._wake_phrases:
                            if phrase in text or self._fuzzy_match(text, phrase):
                                print(f"[WakeWord] Wake phrase detected: {phrase}")
                                if self._callback and self._running:
                                    self._callback()
                                break
                    except sr.UnknownValueError:
                        pass
                    except sr.RequestError:
                        # Offline – back off briefly instead of hammering network
                        self._stop_event.wait(5)
                except Exception as e:
                    if self._running:
                        print(f"[WakeWord] Error: {e}")
                    self._stop_event.wait(2)
        except Exception as e:
            print(f"[WakeWord] Fatal error: {e}")

    def _fuzzy_match(self, text: str, phrase: str) -> bool:
        """Simple phonetic approximation for 'namaste vyom'."""
        aliases = {
            'namaste vyom': ['namaste vom', 'namaste viyom', 'nameste vyom', 'nomaste vyom'],
            'hey vyom': ['hey viyom', 'hey vom', 'a vyom', 'hey byom'],
        }
        return text in aliases.get(phrase, [])


class PushToTalkProvider(WakeWordProvider):
    """
    Always-available PTT provider.
    Activated programmatically when the user clicks the mic button.
    """

    def __init__(self):
        self._callback = None

    def start(self, callback: Callable[[], None]):
        self._callback = callback

    def stop(self):
        pass

    def trigger(self):
        """Call this when the user presses the mic button."""
        if self._callback:
            self._callback()

    def is_available(self) -> bool:
        return True


class WakeWordManager:
    """
    Manages wake-word detection.
    Uses KeywordSpotting when enabled, always provides PTT trigger.
    """

    def __init__(self):
        self._ptt = PushToTalkProvider()
        self._keyword = KeywordSpottingProvider()
        self._active_provider: Optional[WakeWordProvider] = None
        self._wake_callback: Optional[Callable] = None

    def set_wake_callback(self, callback: Callable[[], None]):
        self._wake_callback = callback
        self._ptt.start(callback)

    def start_keyword_listening(self) -> bool:
        if self._wake_callback and self._keyword.is_available():
            self._keyword.start(self._wake_callback)
            print("[WakeWord] Keyword listening started.")
            return True
        print("[WakeWord] Keyword provider not available. Use PTT.")
        return False

    def stop_keyword_listening(self):
        self._keyword.stop()

    def pause_keyword_listening(self):
        self._keyword.pause()

    def resume_keyword_listening(self):
        self._keyword.resume()

    def trigger_ptt(self):
        """Called when user clicks mic button."""
        self._ptt.trigger()

    def shutdown(self):
        self._keyword.stop()
