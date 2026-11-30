"""
VYOM Speech Recognition – Google Speech Recognition with graceful fallback.
"""
import io
import threading
import queue

try:
    import speech_recognition as sr
    SR_AVAILABLE = True
except ImportError:
    SR_AVAILABLE = False
    print("[STT] SpeechRecognition not installed.")

try:
    import sounddevice as sd
    import numpy as np
    SD_AVAILABLE = True
except ImportError:
    SD_AVAILABLE = False

try:
    import pyaudio  # noqa: F401
    PYAUDIO_AVAILABLE = True
except ImportError:
    PYAUDIO_AVAILABLE = False


class SpeechRecognitionEngine:
    """Wraps speech_recognition for one-shot and continuous recognition."""

    def __init__(self):
        self._recognizer = sr.Recognizer() if SR_AVAILABLE else None
        if self._recognizer:
            self._recognizer.energy_threshold = 300
            self._recognizer.dynamic_energy_threshold = True
            self._recognizer.pause_threshold = 0.8

    def recognize_once(
        self,
        timeout: float = 5.0,
        phrase_timeout: float = 10.0,
        cancel_event: threading.Event = None,
        device: int = None,
        level_callback=None,
        sensitivity: int = None,
        noise_suppression: bool = None,
        vad_enabled: bool = None,
    ) -> str:
        """
        Listen for one utterance and return transcribed text.
        Uses sounddevice via AudioDeviceManager (built-in, USB, wired, Bluetooth)
        with sample-rate/channel adaptation and noise suppression.
        Returns empty string on speech timeout/unrecognized speech.
        Raises RuntimeError if no microphone is accessible, muted, or permission denied.
        """
        if not SR_AVAILABLE:
            raise RuntimeError("SpeechRecognition package is not installed.")

        try:
            from backend.database.db_manager import db
            if db.get_setting("mic_muted", "false") == "true":
                raise RuntimeError("Microphone is muted. Unmute it to speak.")
            if sensitivity is None:
                sensitivity = int(float(db.get_setting("mic_sensitivity", "60") or 60))
            if noise_suppression is None:
                noise_suppression = db.get_setting("mic_noise_suppression", "true") != "false"
            if vad_enabled is None:
                vad_enabled = db.get_setting("mic_vad_enabled", "true") != "false"
        except RuntimeError:
            raise
        except Exception:
            sensitivity = 60 if sensitivity is None else sensitivity
            noise_suppression = True if noise_suppression is None else noise_suppression
            vad_enabled = True if vad_enabled is None else vad_enabled

        if SD_AVAILABLE:
            from backend.voice.microphone import MicrophoneStream
            pcm_bytes = MicrophoneStream.capture_utterance(
                timeout=timeout,
                phrase_timeout=phrase_timeout,
                pause_threshold=0.8,
                sample_rate=16000,
                cancel_event=cancel_event,
                device=device,
                level_callback=level_callback,
                sensitivity=sensitivity,
                noise_suppression=noise_suppression,
                vad_enabled=vad_enabled,
            )
            if not pcm_bytes:
                return ''
            audio = sr.AudioData(pcm_bytes, 16000, 2)
            return self._recognize_audio(audio)

        if PYAUDIO_AVAILABLE:
            try:
                with sr.Microphone(sample_rate=16000) as source:
                    self._recognizer.adjust_for_ambient_noise(source, duration=0.3)
                    audio = self._recognizer.listen(
                        source,
                        timeout=timeout,
                        phrase_time_limit=phrase_timeout
                    )
                return self._recognize_audio(audio)
            except sr.WaitTimeoutError:
                return ''
            except OSError as e:
                raise RuntimeError(f"Microphone unavailable or permission denied: {e}") from e

        raise RuntimeError("No microphone capture backend available (install sounddevice or PyAudio).")

    def recognize_audio_data(self, audio_bytes: bytes, sample_rate: int = 16000) -> str:
        """Recognize from raw PCM bytes."""
        if not SR_AVAILABLE:
            return ''
        try:
            audio = sr.AudioData(audio_bytes, sample_rate, 2)  # 2 bytes per sample (int16)
            return self._recognize_audio(audio)
        except Exception as e:
            print(f"[STT] Audio data error: {e}")
            return ''

    def _recognize_audio(self, audio) -> str:
        """Try Google STT, fallback to local Vosk if model present, then Sphinx."""
        try:
            return self._recognizer.recognize_google(audio, language='en-IN')
        except sr.UnknownValueError:
            return ''
        except sr.RequestError:
            # Offline fallback: local Vosk if installed
            try:
                from backend.voice.wake_word import VoskWakeWordProvider
                model_path = VoskWakeWordProvider.find_model_path()
                if model_path:
                    import json as _json
                    import vosk
                    vosk.SetLogLevel(-1)
                    model = vosk.Model(str(model_path))
                    rec = vosk.KaldiRecognizer(model, audio.sample_rate)
                    rec.AcceptWaveform(audio.get_raw_data(convert_rate=16000, convert_width=2))
                    res = _json.loads(rec.FinalResult())
                    text = (res.get('text') or '').strip()
                    if text:
                        return text
            except Exception:
                pass
            try:
                return self._recognizer.recognize_sphinx(audio)
            except Exception:
                return ''

    @staticmethod
    def is_available() -> bool:
        return SR_AVAILABLE
