"""
VYOM Wake Word – Offline-first modular wake-word subsystem.

Supported modes:
1. Offline Vosk grammar keyword spotting (zero cloud calls; requires local Vosk model).
2. Consent-gated cloud keyword spotting (only if user explicitly consents).
3. Push-to-Talk + global hotkey fallback (always available).
"""
import json
import os
import queue
import shutil
import threading
import time
import zipfile
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Callable, List, Optional

import requests

from backend.config import get_models_dir, resource_path

try:
    import vosk
    VOSK_AVAILABLE = True
except ImportError:
    VOSK_AVAILABLE = False


DEFAULT_VOSK_MODEL_NAME = "vosk-model-small-en-in-0.4"
DEFAULT_VOSK_MODEL_URL = "https://alphacephei.com/vosk/models/vosk-model-small-en-in-0.4.zip"

PHONETIC_ALIASES = {
    "namaste vyom": ["namaste vyom", "namaste vom", "namaste viyom", "namaste ohm", "nameste vyom", "nomaste vyom", "namaste"],
    "hey vyom": ["hey vyom", "hey viyom", "hey vom", "hey byom", "hey home"],
}


def get_configured_phrases() -> List[str]:
    primary = os.getenv("WAKE_PHRASE_PRIMARY", "namaste vyom").strip().lower()
    secondary = os.getenv("WAKE_PHRASE_SECONDARY", "hey vyom").strip().lower()
    phrases = [p for p in (primary, secondary) if p]
    return phrases or ["namaste vyom", "hey vyom"]


def match_wake_phrase(transcript: str, phrases: Optional[List[str]] = None) -> Optional[str]:
    """Return matched canonical wake phrase if transcript contains a configured phrase or alias."""
    text = (transcript or "").strip().lower()
    if not text:
        return None
    targets = phrases or get_configured_phrases()
    for phrase in targets:
        if phrase in text:
            return phrase
        for alias in PHONETIC_ALIASES.get(phrase, []):
            if alias in text and ("vyom" in text or "vom" in text or "viyom" in text or alias == phrase):
                return phrase
    return None


class WakeWordProvider(ABC):
    """Abstract wake-word provider interface."""

    @abstractmethod
    def start(self, callback: Callable[[str], None]):
        """Start listening. Call callback(phrase) when wake phrase is detected."""

    @abstractmethod
    def stop(self):
        """Stop listening and release microphone resources."""

    @abstractmethod
    def is_available(self) -> bool:
        pass


class VoskWakeWordProvider(WakeWordProvider):
    """
    100% local offline wake-word spotter using Vosk grammar recognition + sounddevice.
    Sends zero audio to any cloud API.
    """

    SAMPLE_RATE = 16000
    BLOCK_DUR = 0.20  # 200ms frames for responsive low-CPU wake monitoring

    def __init__(self, device: Optional[int] = None):
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._paused = False
        self._speaker_active = False
        self._echo_guard_until = 0.0
        self._stream_released = threading.Event()
        self._stream_released.set()
        self._stop_event = threading.Event()
        self._rebind_event = threading.Event()
        self._callback: Optional[Callable[[str], None]] = None
        self._device = device
        self._cpu_percent: float = 0.0
        self._last_error: str = ""
        self._cooldown_until: float = 0.0
        self._sensitivity: int = 60
        self._noise_suppression: bool = True
        self._vad_enabled: bool = True

    @staticmethod
    def find_model_path() -> Optional[Path]:
        """Locate an installed Vosk acoustic model directory if present."""
        candidates: List[Path] = []
        env_dir = os.getenv("VYOM_VOSK_MODEL_DIR", "").strip()
        if env_dir:
            candidates.append(Path(env_dir))

        models_dir = get_models_dir()
        bundled_models = resource_path("assets/models")
        for root in (models_dir, bundled_models):
            if not root.exists():
                continue
            for p in sorted(root.iterdir()):
                if p.is_dir() and (p / "conf").exists():
                    candidates.append(p)
            if (root / "conf").exists():
                candidates.append(root)

        for c in candidates:
            if c.exists() and (c / "conf").exists():
                return c
        return None

    @staticmethod
    def download_model(progress_cb: Optional[Callable[[int], None]] = None) -> Path:
        """
        Explicitly user-triggered download of the small Vosk English-India model (~36 MB).
        Extracts safely inside get_models_dir().
        """
        models_dir = get_models_dir()
        target_dir = models_dir / DEFAULT_VOSK_MODEL_NAME
        if target_dir.exists() and (target_dir / "conf").exists():
            if progress_cb:
                progress_cb(100)
            return target_dir

        zip_path = models_dir / f"{DEFAULT_VOSK_MODEL_NAME}.zip"
        try:
            with requests.get(DEFAULT_VOSK_MODEL_URL, stream=True, timeout=30) as resp:
                resp.raise_for_status()
                total = int(resp.headers.get("Content-Length") or 0)
                downloaded = 0
                with open(zip_path, "wb") as f:
                    for chunk in resp.iter_content(chunk_size=65536):
                        if not chunk:
                            continue
                        f.write(chunk)
                        downloaded += len(chunk)
                        if progress_cb and total > 0:
                            progress_cb(min(95, int(downloaded * 95 / total)))

            with zipfile.ZipFile(zip_path, "r") as zf:
                root_resolved = models_dir.resolve()
                for member in zf.infolist():
                    dest = (models_dir / member.filename).resolve()
                    if not str(dest).startswith(str(root_resolved)):
                        raise ValueError("Unsafe zip archive path detected")
                zf.extractall(models_dir)
            if progress_cb:
                progress_cb(100)
            return target_dir
        finally:
            if zip_path.exists():
                try:
                    zip_path.unlink()
                except OSError:
                    pass

    def is_available(self) -> bool:
        if not VOSK_AVAILABLE:
            return False
        if not self.find_model_path():
            return False
        try:
            from backend.voice.microphone import MicrophoneStream
            return MicrophoneStream.is_available() and len(MicrophoneStream.list_devices()) > 0
        except Exception:
            return False

    def set_device(self, device: Optional[int]):
        if self._device != device:
            self._device = device
            self._rebind_event.set()

    def set_audio_options(self, sensitivity: int = 60, noise_suppression: bool = True, vad_enabled: bool = True):
        self._sensitivity = max(10, min(100, int(sensitivity)))
        self._noise_suppression = bool(noise_suppression)
        self._vad_enabled = bool(vad_enabled)

    def set_speaker_active(self, active: bool):
        was_active = self._speaker_active
        self._speaker_active = bool(active)
        if was_active and not self._speaker_active:
            self._echo_guard_until = time.monotonic() + 0.45

    def request_rebind(self):
        self._rebind_event.set()

    def start(self, callback: Callable[[str], None]):
        if self._running:
            return
        self._callback = callback
        self._running = True
        self._paused = False
        self._last_error = ""
        self._stop_event.clear()
        self._rebind_event.clear()
        self._thread = threading.Thread(target=self._listen_loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        self._stop_event.set()
        self._rebind_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def pause(self):
        self._paused = True
        self._stream_released.wait(timeout=1.5)

    def resume(self):
        self._paused = False

    def _build_grammar_json(self, phrases: List[str]) -> str:
        vocab = set(phrases)
        for p in phrases:
            for alias in PHONETIC_ALIASES.get(p, []):
                vocab.add(alias)
        vocab.add("[unk]")
        return json.dumps(sorted(vocab))

    def _listen_loop(self):
        model_path = self.find_model_path()
        if not VOSK_AVAILABLE or not model_path:
            self._last_error = "Offline Vosk wake-word model not installed."
            self._running = False
            return

        try:
            import numpy as np
            import sounddevice as sd
            from backend.voice.microphone import (
                ComThreadScope,
                audio_manager,
                format_mic_error,
                process_audio_chunk,
                sensitivity_to_params,
            )
        except ImportError:
            self._last_error = "sounddevice not installed."
            self._running = False
            return

        with ComThreadScope():
            self._listen_loop_with_com(np, sd, audio_manager, format_mic_error, process_audio_chunk, sensitivity_to_params, model_path)

    def _listen_loop_with_com(self, np, sd, audio_manager, format_mic_error, process_audio_chunk, sensitivity_to_params, model_path):

        try:
            vosk.SetLogLevel(-1)
            model = vosk.Model(str(model_path))
            phrases = get_configured_phrases()
            grammar = self._build_grammar_json(phrases)
            rec = vosk.KaldiRecognizer(model, self.SAMPLE_RATE, grammar)
        except Exception as e:
            self._last_error = f"Vosk initialization error: {e}"
            self._running = False
            return

        print(f"[WakeWord:Vosk] Offline keyword spotting active ({model_path.name}): {phrases}")

        while self._running:
            if self._paused:
                self._stream_released.set()
                self._stop_event.wait(0.2)
                continue

            self._rebind_event.clear()
            dev_id = self._device
            if dev_id is None:
                res = audio_manager.resolve_from_db()
                if not res["available"]:
                    self._last_error = res["permission_reason"] if not res["permission_allowed"] else "No microphone detected."
                    self._stop_event.wait(2.0)
                    continue
                dev_id = res["device_id"]

            stream_sr, stream_ch = audio_manager.select_stream_format(dev_id)
            block_size = max(512, int(stream_sr * self.BLOCK_DUR))
            audio_q: queue.Queue = queue.Queue(maxsize=32)

            def _cb(indata, frames, time_info, status):
                try:
                    audio_q.put_nowait(indata.copy())
                except queue.Full:
                    pass

            try:
                self._stream_released.clear()
                with sd.InputStream(
                    samplerate=stream_sr,
                    blocksize=block_size,
                    dtype="int16",
                    channels=stream_ch,
                    device=dev_id,
                    callback=_cb,
                ):
                    self._last_error = ""
                    cpu_t0 = time.process_time()
                    wall_t0 = time.monotonic()
                    pre_roll = []
                    hangover_until = 0.0

                    while self._running and not self._paused and not self._rebind_event.is_set():
                        try:
                            blk = audio_q.get(timeout=0.35)
                        except queue.Empty:
                            continue

                        # Speaker echo guard: never let TTS playback self-trigger wake word
                        now = time.monotonic()
                        if self._speaker_active or now < self._echo_guard_until:
                            rec.Reset()
                            pre_roll.clear()
                            continue

                        _, _, gain = sensitivity_to_params(self._sensitivity)
                        mono_16k, rms = process_audio_chunk(
                            blk,
                            stream_sr,
                            stream_ch,
                            target_sr=self.SAMPLE_RATE,
                            noise_suppression=self._noise_suppression,
                            gain=gain,
                        )
                        pcm_bytes = np.clip(mono_16k, -32768.0, 32767.0).astype(np.int16).tobytes()

                        min_floor, _, _ = sensitivity_to_params(self._sensitivity)
                        if self._vad_enabled:
                            if rms >= min_floor * 0.65:
                                hangover_until = now + 1.1
                                for prev_pcm in pre_roll:
                                    rec.AcceptWaveform(prev_pcm)
                                pre_roll.clear()
                            elif now > hangover_until:
                                pre_roll.append(pcm_bytes)
                                if len(pre_roll) > 2:
                                    pre_roll.pop(0)
                                continue

                        if rec.AcceptWaveform(pcm_bytes):
                            res = json.loads(rec.Result())
                            text = res.get("text", "")
                        else:
                            partial = json.loads(rec.PartialResult())
                            text = partial.get("partial", "")

                        matched = match_wake_phrase(text, phrases)
                        if matched and now >= self._cooldown_until:
                            self._cooldown_until = now + 2.5
                            rec.Reset()
                            print(f"[WakeWord:Vosk] Detected '{matched}'")
                            if self._callback and self._running and not self._speaker_active:
                                self._callback(matched)
                            break

                        wall_dt = now - wall_t0
                        if wall_dt >= 2.0:
                            cpu_dt = time.process_time() - cpu_t0
                            self._cpu_percent = round(min(100.0, max(0.0, (cpu_dt / wall_dt) * 100.0)), 1)
                            cpu_t0 = time.process_time()
                            wall_t0 = now
            except Exception as e:
                self._last_error = format_mic_error(e)
                if self._running:
                    print(f"[WakeWord:Vosk] {self._last_error}")
                audio_manager.refresh_portaudio()
                self._stop_event.wait(2.0)
            finally:
                self._stream_released.set()

    @property
    def cpu_percent(self) -> float:
        return self._cpu_percent

    @property
    def last_error(self) -> str:
        return self._last_error


class KeywordSpottingProvider(WakeWordProvider):
    """
    Consent-gated online keyword spotting via Google Speech Recognition.
    Disabled unless user explicitly grants consent (wake_word_cloud_consent == 'true').
    """

    def __init__(self, device: Optional[int] = None):
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._paused = False
        self._speaker_active = False
        self._echo_guard_until = 0.0
        self._stop_event = threading.Event()
        self._callback: Optional[Callable[[str], None]] = None
        self._device = device
        self._last_error = ""
        self._sensitivity = 60
        self._noise_suppression = True
        self._vad_enabled = True

    def set_speaker_active(self, active: bool):
        was_active = self._speaker_active
        self._speaker_active = bool(active)
        if was_active and not self._speaker_active:
            self._echo_guard_until = time.monotonic() + 0.45

    def set_audio_options(self, sensitivity: int = 60, noise_suppression: bool = True, vad_enabled: bool = True):
        self._sensitivity = max(10, min(100, int(sensitivity)))
        self._noise_suppression = bool(noise_suppression)
        self._vad_enabled = bool(vad_enabled)

    def start(self, callback: Callable[[str], None]):
        if self._running:
            return
        self._callback = callback
        self._running = True
        self._paused = False
        self._last_error = ""
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._listen_loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def pause(self):
        self._paused = True

    def resume(self):
        self._paused = False

    def is_available(self) -> bool:
        try:
            import speech_recognition as sr  # noqa: F401
            from backend.voice.microphone import MicrophoneStream
            return MicrophoneStream.is_available() and len(MicrophoneStream.list_devices()) > 0
        except ImportError:
            return False

    def _listen_loop(self):
        try:
            import speech_recognition as sr
            from backend.voice.microphone import MicrophoneStream, format_mic_error

            recognizer = sr.Recognizer()
            phrases = get_configured_phrases()
            print("[WakeWord:Online] Consent-gated keyword spotting started:", phrases)

            while self._running:
                if self._paused or self._speaker_active or time.monotonic() < self._echo_guard_until:
                    self._stop_event.wait(0.25)
                    continue
                try:
                    pcm = MicrophoneStream.capture_utterance(
                        timeout=2.0,
                        phrase_timeout=3.5,
                        pause_threshold=0.5,
                        sample_rate=16000,
                        cancel_event=self._stop_event,
                        device=self._device,
                        sensitivity=self._sensitivity,
                        noise_suppression=self._noise_suppression,
                        vad_enabled=self._vad_enabled,
                    )
                    if not pcm or not self._running or self._paused or self._speaker_active:
                        continue
                    audio = sr.AudioData(pcm, 16000, 2)
                    try:
                        text = recognizer.recognize_google(audio, language="en-IN").lower()
                        matched = match_wake_phrase(text, phrases)
                        if matched and self._callback and self._running and not self._speaker_active:
                            self._callback(matched)
                    except sr.UnknownValueError:
                        pass
                    except sr.RequestError:
                        self._last_error = "Offline (cloud keyword verification unavailable)"
                        self._stop_event.wait(5.0)
                except Exception as e:
                    self._last_error = format_mic_error(e)
                    self._stop_event.wait(2.0)
        except Exception as e:
            self._last_error = str(e)

    @property
    def last_error(self) -> str:
        return self._last_error


class PushToTalkProvider(WakeWordProvider):
    """Always-available PTT provider."""

    def __init__(self):
        self._callback: Optional[Callable[[str], None]] = None

    def start(self, callback: Callable[[str], None]):
        self._callback = callback

    def stop(self):
        pass

    def trigger(self):
        if self._callback:
            self._callback("push_to_talk")

    def is_available(self) -> bool:
        return True


class WakeWordManager:
    """
    Coordinates wake-word monitoring with strict single microphone ownership,
    universal Windows mic hot-plug recovery, TTS echo gating, and privacy controls.
    """

    def __init__(self):
        self._ptt = PushToTalkProvider()
        self._vosk = VoskWakeWordProvider()
        self._online = KeywordSpottingProvider()
        self._active_provider: Optional[WakeWordProvider] = None
        self._mode: str = "ptt"  # offline_vosk | online_consent | ptt
        self._wake_callback: Optional[Callable[[str], None]] = None
        self._status_callback: Optional[Callable[[dict], None]] = None
        self._user_paused: bool = False
        self._muted: bool = False
        self._enabled: bool = False
        self._cloud_consent: bool = False
        self._speaker_active: bool = False
        self._explicit_device: Optional[int] = None
        self._rebind_lock = threading.Lock()
        try:
            from backend.voice.microphone import audio_manager
            audio_manager.register_hotplug_callback(self.handle_device_change)
        except Exception:
            pass

    def set_wake_callback(self, callback: Callable[[str], None]):
        self._wake_callback = callback
        self._ptt.start(callback)

    def set_status_callback(self, callback: Callable[[dict], None]):
        self._status_callback = callback

    def set_speaker_active(self, active: bool):
        """Suppress wake triggers while TTS speaks and during short post-speech echo tail."""
        self._speaker_active = bool(active)
        self._vosk.set_speaker_active(self._speaker_active)
        self._online.set_speaker_active(self._speaker_active)

    def _load_audio_settings(self) -> tuple:
        try:
            from backend.database.db_manager import db
            sens = int(float(db.get_setting("mic_sensitivity", "60") or 60))
            ns = db.get_setting("mic_noise_suppression", "true") != "false"
            vad = db.get_setting("mic_vad_enabled", "true") != "false"
            muted = db.get_setting("mic_muted", "false") == "true"
            return sens, ns, vad, muted
        except Exception:
            return 60, True, True, False

    def configure(
        self,
        enabled: bool,
        cloud_consent: bool = False,
        device: Optional[int] = None,
        muted: Optional[bool] = None,
    ) -> dict:
        with self._rebind_lock:
            self._enabled = enabled
            self._cloud_consent = cloud_consent
            self._explicit_device = device

            sens, ns, vad, db_muted = self._load_audio_settings()
            if muted is None:
                muted = db_muted
            self._muted = bool(muted)

            self._vosk.set_audio_options(sens, ns, vad)
            self._online.set_audio_options(sens, ns, vad)

            # None triggers dynamic resolution via audio_manager.resolve_from_db() inside _listen_loop
            self._vosk.set_device(device)
            self._online._device = device

            self.stop_keyword_listening()
            if not enabled or self._user_paused or self._muted:
                self._mode = "ptt"
                return self.get_status()

            if self._wake_callback and self._vosk.is_available():
                self._vosk.start(self._wake_callback)
                self._active_provider = self._vosk
                self._mode = "offline_vosk"
            elif cloud_consent and self._wake_callback and self._online.is_available():
                self._online.start(self._wake_callback)
                self._active_provider = self._online
                self._mode = "online_consent"
            else:
                self._active_provider = None
                self._mode = "ptt"
            return self.get_status()

    def handle_device_change(self):
        """
        Called by AudioDeviceManager when a Windows audio input device plugs/unplugs
        (only runs when no utterance is actively capturing). Rebinds gracefully.
        """
        from backend.voice.microphone import audio_manager
        if audio_manager.is_utterance_active():
            return
        with self._rebind_lock:
            was_active = self._active_provider is not None and not self._user_paused and not self._muted
            if was_active:
                self.pause_keyword_listening()
            audio_manager.refresh_portaudio()
            if self._enabled and not self._user_paused and not self._muted:
                consent = self._cloud_consent
                self._configure_unlocked(enabled=True, cloud_consent=consent, device=self._explicit_device, muted=self._muted)
        if self._status_callback:
            try:
                self._status_callback(self.get_status())
            except Exception:
                pass

    def _configure_unlocked(self, enabled: bool, cloud_consent: bool, device: Optional[int], muted: bool):
        sens, ns, vad, _ = self._load_audio_settings()
        self._vosk.set_audio_options(sens, ns, vad)
        self._online.set_audio_options(sens, ns, vad)
        self._vosk.set_device(device)
        self._online._device = device
        self.stop_keyword_listening()
        if not enabled or self._user_paused or muted:
            self._mode = "ptt"
            return
        if self._wake_callback and self._vosk.is_available():
            self._vosk.start(self._wake_callback)
            self._active_provider = self._vosk
            self._mode = "offline_vosk"
        elif cloud_consent and self._wake_callback and self._online.is_available():
            self._online.start(self._wake_callback)
            self._active_provider = self._online
            self._mode = "online_consent"
        else:
            self._active_provider = None
            self._mode = "ptt"

    def start_keyword_listening(self) -> bool:
        from backend.database.db_manager import db
        consent = db.get_setting("wake_word_cloud_consent", "false") == "true"
        muted = db.get_setting("mic_muted", "false") == "true"
        status = self.configure(enabled=True, cloud_consent=consent, device=None, muted=muted)
        return status["listening"]

    def stop_keyword_listening(self):
        self._vosk.stop()
        self._online.stop()
        self._active_provider = None
        self._mode = "ptt"

    def pause_keyword_listening(self):
        """Temporarily release microphone for active PTT command capture or hardware test."""
        if self._active_provider is self._vosk:
            self._vosk.pause()
        elif self._active_provider is self._online:
            self._online.pause()

    def resume_keyword_listening(self):
        if self._user_paused or not self._enabled or self._muted:
            return
        if self._active_provider is self._vosk:
            self._vosk.resume()
        elif self._active_provider is self._online:
            self._online.resume()

    def set_muted(self, muted: bool):
        self._muted = bool(muted)
        if self._muted:
            self.pause_keyword_listening()
        else:
            if self._enabled and self._active_provider is None and not self._user_paused:
                self.start_keyword_listening()
            else:
                self.resume_keyword_listening()

    def set_user_paused(self, paused: bool):
        self._user_paused = paused
        if paused:
            self.pause_keyword_listening()
        else:
            if self._enabled and self._active_provider is None and not self._muted:
                self.start_keyword_listening()
            else:
                self.resume_keyword_listening()

    def trigger_ptt(self):
        self._ptt.trigger()

    def get_status(self) -> dict:
        from backend.voice.microphone import audio_manager
        model_path = VoskWakeWordProvider.find_model_path()
        listening = bool(
            self._active_provider is not None
            and self._enabled
            and not self._user_paused
            and not self._muted
        )
        mic_err = ""
        if self._active_provider is self._vosk:
            mic_err = self._vosk.last_error
        elif self._active_provider is self._online:
            mic_err = self._online.last_error

        resolved = audio_manager.resolve_from_db()
        active_dev = resolved.get("device") or {}
        sens, ns, vad, db_muted = self._load_audio_settings()

        return {
            "enabled": self._enabled,
            "listening": listening,
            "paused": self._user_paused,
            "muted": self._muted or db_muted,
            "speaker_echo_guard": self._speaker_active,
            "mode": self._mode,
            "model_installed": model_path is not None,
            "model_name": model_path.name if model_path else "",
            "vosk_package_installed": VOSK_AVAILABLE,
            "cloud_consent": self._cloud_consent,
            "cpu_percent": self._vosk.cpu_percent if self._active_provider is self._vosk else 0.0,
            "mic_error": mic_err or ("" if resolved.get("available", False) else "No audio input device available."),
            "phrases": get_configured_phrases(),
            "active_device_name": active_dev.get("name", "Unavailable"),
            "active_device_uid": active_dev.get("uid", ""),
            "active_device_type": active_dev.get("device_type", "other"),
            "active_device_host": active_dev.get("host_api", ""),
            "active_samplerate": active_dev.get("default_samplerate", 16000),
            "selection_mode": resolved.get("selection_mode", "auto"),
            "fallback_active": resolved.get("fallback_active", False),
            "fallback_reason": resolved.get("fallback_reason", ""),
            "permission_allowed": resolved.get("permission_allowed", True),
            "permission_reason": resolved.get("permission_reason", ""),
            "sensitivity": sens,
            "noise_suppression": ns,
            "vad_enabled": vad,
        }

    def shutdown(self):
        try:
            from backend.voice.microphone import audio_manager
            audio_manager.stop_hotplug_monitor()
        except Exception:
            pass
        self.stop_keyword_listening()
