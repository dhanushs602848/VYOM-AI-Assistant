"""
VYOM TTS Engine – pyttsx3-based text-to-speech with background threading.
"""
import threading
import queue
import time
import pyttsx3
from PySide6.QtCore import QObject, Signal


class TTSEngine(QObject):
    speech_started = Signal()
    speech_finished = Signal()
    speech_level = Signal(float)

    def __init__(self):
        super().__init__()
        self._queue = queue.Queue()
        self._stop_event = threading.Event()
        self._shutdown_event = threading.Event()
        self._init_done = threading.Event()
        self._engine = None
        self._voices_cache = []
        self._rate = 175
        self._volume = 1.0
        self._voice_id = None
        self._props_dirty = False
        self._last_word_pulse = 0.0
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()

    def _init_engine(self):
        try:
            engine = pyttsx3.init()
            engine.setProperty('rate', self._rate)
            engine.setProperty('volume', self._volume)
            voices = engine.getProperty('voices') or []
            self._voices_cache = [{'id': v.id, 'name': v.name} for v in voices]
            # Prefer a female voice if available
            for v in voices:
                if 'female' in v.name.lower() or 'zira' in v.name.lower() or 'helena' in v.name.lower():
                    engine.setProperty('voice', v.id)
                    break
            engine.connect('started-word', self._on_word_event)
            return engine
        except Exception as e:
            print(f"[TTS] Engine init error: {e}")
            return None

    def _on_word_event(self, name=None, location=None, length=None):
        self._last_word_pulse = time.monotonic()
        # Drive visual speech energy from actual SAPI5 word cadence
        amp = min(0.95, 0.45 + min(10, int(length or 4)) * 0.05)
        self.speech_level.emit(amp)

    def _apply_pending_props(self):
        if not self._engine or not self._props_dirty:
            return
        self._props_dirty = False
        try:
            self._engine.setProperty('rate', self._rate)
            self._engine.setProperty('volume', self._volume)
            if self._voice_id:
                self._engine.setProperty('voice', self._voice_id)
        except Exception as e:
            print(f"[TTS] Property update warning: {e}")

    def _worker(self):
        com_initialized = False
        try:
            import pythoncom
            pythoncom.CoInitialize()
            com_initialized = True
        except Exception:
            pass

        try:
            self._engine = self._init_engine()
            self._init_done.set()

            while not self._shutdown_event.is_set():
                try:
                    item = self._queue.get(timeout=0.3)
                except queue.Empty:
                    self._apply_pending_props()
                    continue

                if item is None:
                    self._queue.task_done()
                    break

                if not self._engine or self._stop_event.is_set():
                    self._queue.task_done()
                    self.speech_finished.emit()
                    continue

                self._apply_pending_props()
                self.speech_started.emit()
                loop_started = False
                try:
                    self._engine.say(item)
                    self._engine.startLoop(False)
                    loop_started = True
                    while self._engine.isBusy():
                        if self._stop_event.is_set() or self._shutdown_event.is_set():
                            self._engine.stop()
                            break
                        self._engine.iterate()
                        if time.monotonic() - self._last_word_pulse > 0.18:
                            self.speech_level.emit(0.18)
                        time.sleep(0.05)
                except Exception as e:
                    print(f"[TTS] Speech error: {e}")
                finally:
                    if loop_started:
                        try:
                            self._engine.endLoop()
                        except Exception:
                            pass
                    try:
                        self.speech_level.emit(0.0)
                    except RuntimeError:
                        pass
                    self._queue.task_done()
                    try:
                        self.speech_finished.emit()
                    except RuntimeError:
                        pass
        finally:
            self._init_done.set()
            if com_initialized:
                try:
                    import pythoncom
                    pythoncom.CoUninitialize()
                except Exception:
                    pass

    def is_available(self) -> bool:
        self._init_done.wait(timeout=2.0)
        return self._engine is not None

    def speak(self, text: str):
        """Queue text for speech. Clears pending queue first to avoid backlog."""
        self._stop_event.set()
        with self._queue.mutex:
            self._queue.queue.clear()
        self._stop_event.clear()
        self._queue.put(text)

    def stop(self):
        self._stop_event.set()
        with self._queue.mutex:
            self._queue.queue.clear()

    def set_rate(self, rate: int):
        self._rate = max(100, min(300, int(rate)))
        self._props_dirty = True

    def set_volume(self, volume: float):
        self._volume = max(0.0, min(1.0, float(volume)))
        self._props_dirty = True

    def set_voice(self, voice_id: str):
        self._voice_id = voice_id
        self._props_dirty = True

    def get_voices(self) -> list:
        self._init_done.wait(timeout=2.0)
        return list(self._voices_cache)

    def shutdown(self):
        self._stop_event.set()
        self._shutdown_event.set()
        self._queue.put(None)
        self._thread.join(timeout=3)
