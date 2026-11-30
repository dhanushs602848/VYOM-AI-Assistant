"""
VYOM Microphone – sounddevice-based audio capture.
"""
import threading
import time
import queue
from typing import Callable, Optional
import numpy as np

try:
    import sounddevice as sd
    SOUNDDEVICE_AVAILABLE = True
except ImportError:
    SOUNDDEVICE_AVAILABLE = False
    print("[Mic] sounddevice not available.")


class MicrophoneStream:
    """Captures audio from the default microphone into a queue."""

    SAMPLE_RATE = 16000
    CHANNELS = 1
    DTYPE = 'int16'
    CHUNK_SIZE = 1024

    def __init__(self):
        self._queue = queue.Queue()
        self._stream = None
        self._running = False
        self._level = 0.0  # 0-1 amplitude level

    def start(self):
        if not SOUNDDEVICE_AVAILABLE:
            raise RuntimeError("sounddevice is not installed.")
        if self._running:
            return
        self._running = True
        self._stream = sd.InputStream(
            samplerate=self.SAMPLE_RATE,
            channels=self.CHANNELS,
            dtype=self.DTYPE,
            blocksize=self.CHUNK_SIZE,
            callback=self._callback,
        )
        self._stream.start()

    def _callback(self, indata, frames, time, status):
        if status:
            print(f"[Mic] Status: {status}")
        self._queue.put(indata.copy())
        # Compute amplitude level
        level = np.abs(indata).mean() / 32768.0
        self._level = float(np.clip(level * 10, 0, 1))

    def stop(self):
        self._running = False
        if self._stream:
            self._stream.stop()
            self._stream.close()
            self._stream = None

    def read_audio(self, duration_seconds: float = 5.0) -> bytes:
        """
        Reads audio for a fixed duration and returns raw PCM bytes.
        """
        samples_needed = int(self.SAMPLE_RATE * duration_seconds)
        chunks = []
        collected = 0
        while collected < samples_needed:
            try:
                chunk = self._queue.get(timeout=0.5)
                chunks.append(chunk)
                collected += len(chunk)
            except queue.Empty:
                break
        if chunks:
            return np.concatenate(chunks, axis=0).tobytes()
        return b''

    @property
    def level(self) -> float:
        return self._level

    @staticmethod
    def list_devices() -> list:
        if not SOUNDDEVICE_AVAILABLE:
            return []
        try:
            devices = sd.query_devices()
        except Exception:
            return []
        mics = []
        for i, d in enumerate(devices):
            if d['max_input_channels'] > 0:
                mics.append({'id': i, 'name': d['name']})
        return mics

    @staticmethod
    def capture_utterance(
        timeout: float = 5.0,
        phrase_timeout: float = 10.0,
        pause_threshold: float = 0.8,
        sample_rate: int = 16000,
        cancel_event: threading.Event = None,
        device: Optional[int] = None,
        level_callback: Optional[Callable[[float], None]] = None,
    ) -> bytes:
        """
        Capture one spoken utterance using sounddevice and return raw int16 PCM bytes.
        Returns b'' if no speech was detected before timeout or if cancelled.
        Raises RuntimeError if no microphone is accessible or permission is denied.
        """
        if not SOUNDDEVICE_AVAILABLE:
            raise RuntimeError("sounddevice is not installed.")

        block_size = 1024
        block_dur = block_size / float(sample_rate)
        audio_q: queue.Queue = queue.Queue(maxsize=256)
        last_level_emit = [0.0]

        def _cb(indata, frames, time_info, status):
            try:
                audio_q.put_nowait(indata.copy())
            except queue.Full:
                pass

        try:
            with sd.InputStream(
                samplerate=sample_rate,
                channels=1,
                dtype='int16',
                blocksize=block_size,
                device=device,
                callback=_cb,
            ):
                # 1. Calibrate ambient noise floor (~0.25s)
                ambient_rms = []
                calib_blocks = max(1, int(0.25 / block_dur))
                for _ in range(calib_blocks):
                    if cancel_event and cancel_event.is_set():
                        return b''
                    try:
                        blk = audio_q.get(timeout=0.5)
                        rms = float(np.sqrt(np.mean(blk.astype(np.float32) ** 2)))
                        ambient_rms.append(rms)
                    except queue.Empty:
                        break
                noise_floor = float(np.median(ambient_rms)) if ambient_rms else 100.0
                threshold = max(220.0, noise_floor * 1.8)

                # 2. Wait for speech onset up to `timeout`
                pre_roll = []
                speech_started = False
                waited = 0.0
                frames = []
                silence_dur = 0.0
                speech_dur = 0.0

                while True:
                    if cancel_event and cancel_event.is_set():
                        return b''
                    try:
                        blk = audio_q.get(timeout=0.2)
                    except queue.Empty:
                        waited += 0.2
                        if not speech_started and waited >= timeout:
                            return b''
                        continue

                    rms = float(np.sqrt(np.mean(blk.astype(np.float32) ** 2)))
                    if level_callback:
                        now = time.monotonic()
                        if now - last_level_emit[0] >= 0.05:
                            last_level_emit[0] = now
                            level = min(1.0, max(0.0, rms / 6000.0))
                            try:
                                level_callback(level)
                            except Exception:
                                pass

                    if not speech_started:
                        pre_roll.append(blk)
                        if len(pre_roll) > 4:
                            pre_roll.pop(0)
                        if rms >= threshold:
                            speech_started = True
                            frames.extend(pre_roll)
                            speech_dur = len(pre_roll) * block_dur
                        else:
                            waited += block_dur
                            if waited >= timeout:
                                return b''
                    else:
                        frames.append(blk)
                        speech_dur += block_dur
                        if rms < threshold:
                            silence_dur += block_dur
                        else:
                            silence_dur = 0.0
                        if silence_dur >= pause_threshold or speech_dur >= phrase_timeout:
                            break

                if not frames:
                    return b''
                return np.concatenate(frames, axis=0).tobytes()
        except sd.PortAudioError as e:
            raise RuntimeError(f"Microphone unavailable or permission denied: {e}") from e
        finally:
            if level_callback:
                try:
                    level_callback(0.0)
                except Exception:
                    pass

    @staticmethod
    def is_available() -> bool:
        return SOUNDDEVICE_AVAILABLE
