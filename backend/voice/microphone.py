"""
VYOM Microphone & Universal Audio Device Manager.
Supports Windows built-in arrays, USB microphones, wired headsets, Bluetooth
headsets, automatic/preferred selection with stable UIDs, sample-rate/channel
adaptation, noise suppression, VAD sensitivity, hot-plug recovery, and mic testing.
"""
import ctypes
from ctypes import wintypes
import queue
import re
import sys
import threading
import time
from typing import Callable, Dict, List, Optional, Tuple
import numpy as np

try:
    import sounddevice as sd
    SOUNDDEVICE_AVAILABLE = True
except ImportError:
    sd = None
    SOUNDDEVICE_AVAILABLE = False
    print("[Mic] sounddevice not available.")


HOSTAPI_PRIORITY = {
    "windows wasapi": 4,
    "mme": 3,
    "windows directsound": 2,
    "windows wdm-ks": 1,
}

VIRTUAL_SKIP_KEYWORDS = (
    "microsoft sound mapper",
    "primary sound capture driver",
    "stereo mix",
    "what u hear",
    "wave out mix",
    "pc speaker",
    "loopback",
    "vb-audio",
)


def normalize_device_name(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").strip().lower())


def classify_device_type(name: str, host_api: str = "") -> str:
    low = f"{name} {host_api}".lower()
    if any(k in low for k in ("bluetooth", "hands-free", "hf audio", "bth", "airpods", "buds", "freebuds", "jabra", "wh-", "wf-")):
        return "bluetooth"
    if any(k in low for k in ("usb", "yeti", "fifine", "hyperx", "rode", "elgato", "shure", "maono", "samson", "webcam", "c920", "c922", "brio")):
        return "usb"
    if any(k in low for k in ("headset", "line in", "jack", "aux", "earphone", "3.5mm")):
        return "wired"
    if any(k in low for k in ("array", "internal", "realtek", "intel", "conexant", "amd", "built-in", "smart sound", "sst", "high definition audio")):
        return "builtin"
    return "other"


def is_virtual_loopback(name: str) -> bool:
    low = normalize_device_name(name)
    return any(k in low for k in VIRTUAL_SKIP_KEYWORDS)


class ComThreadScope:
    """Initialize Windows COM on worker threads (required by WASAPI audio streams)."""

    def __enter__(self):
        self._should_uninit = False
        if sys.platform == "win32":
            try:
                hr = int(ctypes.windll.ole32.CoInitializeEx(None, 0x0))  # COINIT_MULTITHREADED
                if hr in (0, 1):  # S_OK or S_FALSE
                    self._should_uninit = True
            except Exception:
                pass
        return self

    def __exit__(self, exc_type, exc, tb):
        if self._should_uninit and sys.platform == "win32":
            try:
                ctypes.windll.ole32.CoUninitialize()
            except Exception:
                pass


def get_windows_mic_permission() -> Dict[str, object]:
    """Read Windows CapabilityAccessManager microphone consent status if accessible."""
    if sys.platform != "win32":
        return {"allowed": True, "reason": "Non-Windows platform"}
    try:
        import winreg
        for subkey in (
            r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone\NonPackaged",
            r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone",
        ):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey) as k:
                    val, _ = winreg.QueryValueEx(k, "Value")
                    if str(val).strip().lower() == "deny":
                        return {
                            "allowed": False,
                            "reason": "Blocked in Windows Settings -> Privacy & security -> Microphone.",
                        }
            except FileNotFoundError:
                continue
        return {"allowed": True, "reason": "Allowed by Windows privacy settings"}
    except Exception:
        return {"allowed": True, "reason": "Windows privacy status unavailable"}


def format_mic_error(exc: Exception) -> str:
    msg = str(exc or "").strip()
    low = msg.lower()
    perm = get_windows_mic_permission()
    if not perm.get("allowed", True):
        return f"Microphone permission denied in Windows Privacy Settings. {perm['reason']}"
    if "-9985" in low or "device unavailable" in low or "invalid device" in low:
        return "Selected microphone is unavailable or disconnected. VYOM will use an available fallback."
    if "-9999" in low or "unanticipated host error" in low:
        return "Windows audio host error (another app may hold exclusive microphone control)."
    if "access" in low or "denied" in low or "permission" in low:
        return "Microphone access denied. Check Windows Settings -> Privacy & security -> Microphone."
    return f"Microphone error: {msg}" if msg else "Microphone unavailable."


def sensitivity_to_params(sensitivity: int = 60) -> Tuple[float, float, float]:
    """
    Map UI sensitivity (10..100) to (min_rms_floor, noise_multiplier, input_gain).
    Higher sensitivity lowers the speech threshold and adds mild digital gain for quiet built-in mics.
    """
    sens = max(10, min(100, int(sensitivity)))
    norm = (100 - sens) / 90.0  # 0.0 (most sensitive) .. 1.0 (least sensitive)
    min_floor = 70.0 + norm * 360.0
    mult = 1.25 + norm * 1.40
    gain = 1.0 + max(0.0, (sens - 60) / 40.0) * 0.85
    return min_floor, mult, gain


def process_audio_chunk(
    data: np.ndarray,
    orig_sr: int,
    orig_ch: int = 1,
    target_sr: int = 16000,
    noise_suppression: bool = True,
    gain: float = 1.0,
) -> Tuple[np.ndarray, float]:
    """
    Convert multi-channel/arbitrary-rate PCM frames into 16kHz mono float32 & compute RMS.
    Uses vectorized numpy DC/low-rumble high-pass removal and linear interpolation resampling.
    """
    arr = np.asarray(data)
    if arr.ndim == 2:
        mono = arr.astype(np.float32).mean(axis=1)
    else:
        mono = arr.astype(np.float32).reshape(-1)

    if mono.size == 0:
        return mono, 0.0

    # Remove DC offset
    mono = mono - float(np.mean(mono))

    # Simple vectorized ~80 Hz rumble/hum high-pass suppression
    if noise_suppression and mono.size >= 8:
        win = max(3, min(mono.size // 2, int(orig_sr / 160)))
        if win >= 3:
            kernel = np.ones(win, dtype=np.float32) / float(win)
            low_band = np.convolve(mono, kernel, mode="same")
            mono = mono - low_band * 0.85

    if gain != 1.0:
        mono = np.clip(mono * float(gain), -32768.0, 32767.0)

    rms = float(np.sqrt(np.mean(mono * mono))) if mono.size else 0.0

    if orig_sr != target_sr and mono.size > 1:
        out_len = max(1, int(round(mono.size * float(target_sr) / float(orig_sr))))
        x_old = np.linspace(0.0, 1.0, num=mono.size, endpoint=False)
        x_new = np.linspace(0.0, 1.0, num=out_len, endpoint=False)
        mono = np.interp(x_new, x_old, mono).astype(np.float32)

    return mono, rms


class AudioDeviceManager:
    """
    Centralized Windows microphone discovery, stable UID resolution, hot-plug
    monitoring, active-utterance guard, and single-owner hardware test coordinator.
    """

    _instance = None
    _singleton_lock = threading.Lock()

    def __new__(cls):
        with cls._singleton_lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._init_state()
        return cls._instance

    def _init_state(self):
        self._lock = threading.RLock()
        self._utterance_lock = threading.Lock()
        self._utterance_active = False
        self._pending_hotplug = False
        self._hotplug_thread: Optional[threading.Thread] = None
        self._hotplug_stop = threading.Event()
        self._hotplug_callbacks: List[Callable[[], None]] = []
        self._last_winmm_sig = None

        self._test_thread: Optional[threading.Thread] = None
        self._test_stop = threading.Event()
        self._test_running = False

        self._last_fallback_active = False
        self._last_fallback_reason = ""

    # ── Windows winmm lightweight hot-plug check (does not disturb PortAudio streams) ──

    @staticmethod
    def get_winmm_signature() -> Tuple[int, Tuple[str, ...]]:
        if sys.platform != "win32":
            return (0, ())
        try:
            class _WAVEINCAPSW(ctypes.Structure):
                _fields_ = [
                    ("wMid", wintypes.WORD),
                    ("wPid", wintypes.WORD),
                    ("vDriverVersion", wintypes.UINT),
                    ("szPname", wintypes.WCHAR * 32),
                    ("dwFormats", wintypes.DWORD),
                    ("wChannels", wintypes.WORD),
                    ("wReserved1", wintypes.WORD),
                ]

            winmm = ctypes.windll.winmm
            count = int(winmm.waveInGetNumDevs())
            names = []
            for idx in range(count):
                caps = _WAVEINCAPSW()
                if winmm.waveInGetDevCapsW(idx, ctypes.byref(caps), ctypes.sizeof(caps)) == 0:
                    names.append(str(caps.szPname).strip())
            return (count, tuple(names))
        except Exception:
            return (0, ())

    def refresh_portaudio(self) -> bool:
        """
        Safely reinitialize PortAudio so newly plugged USB/Bluetooth microphones
        appear without restarting VYOM. Never runs while an utterance is active.
        """
        if not SOUNDDEVICE_AVAILABLE or self.is_utterance_active():
            return False
        with self._lock:
            try:
                if hasattr(sd, "_terminate") and hasattr(sd, "_initialize"):
                    sd._terminate()
                    sd._initialize()
                    return True
            except Exception as e:
                print(f"[Mic] PortAudio refresh warning: {e}")
        return False

    def is_utterance_active(self) -> bool:
        with self._utterance_lock:
            return self._utterance_active

    def begin_utterance(self):
        with self._utterance_lock:
            self._utterance_active = True

    def end_utterance(self):
        notify = False
        with self._utterance_lock:
            self._utterance_active = False
            if self._pending_hotplug:
                self._pending_hotplug = False
                notify = True
        if notify:
            self._dispatch_hotplug()

    def register_hotplug_callback(self, cb: Callable[[], None]):
        with self._lock:
            if cb not in self._hotplug_callbacks:
                self._hotplug_callbacks.append(cb)
        self.start_hotplug_monitor()

    def start_hotplug_monitor(self):
        with self._lock:
            if self._hotplug_thread and self._hotplug_thread.is_alive():
                return
            self._last_winmm_sig = self.get_winmm_signature()
            self._hotplug_stop.clear()
            self._hotplug_thread = threading.Thread(
                target=self._hotplug_loop, name="VYOMMicHotplug", daemon=True
            )
            self._hotplug_thread.start()

    def stop_hotplug_monitor(self):
        self._hotplug_stop.set()
        self.stop_mic_test()

    def _hotplug_loop(self):
        while not self._hotplug_stop.wait(2.0):
            sig = self.get_winmm_signature()
            if sig != self._last_winmm_sig:
                self._last_winmm_sig = sig
                if self.is_utterance_active():
                    with self._utterance_lock:
                        self._pending_hotplug = True
                else:
                    self._dispatch_hotplug()

    def _dispatch_hotplug(self):
        callbacks = list(self._hotplug_callbacks)
        for cb in callbacks:
            try:
                cb()
            except Exception as e:
                print(f"[Mic] Hotplug handler warning: {e}")

    # ── Enumeration & Stable UID Resolution ────────────────────────────────────

    def list_devices(self, include_virtual: bool = False) -> List[dict]:
        """
        Enumerate Windows/PortAudio input devices, deduplicating identical physical
        mics across host APIs (preferring WASAPI > MME > DirectSound > WDM-KS) and
        assigning stable persistent UIDs that survive PortAudio index shifts.
        """
        if not SOUNDDEVICE_AVAILABLE:
            return []
        with self._lock:
            try:
                hostapis = list(sd.query_hostapis())
                raw_devices = list(sd.query_devices())
                default_pair = getattr(sd.default, "device", (-1, -1))
                global_def_in = default_pair[0] if isinstance(default_pair, (list, tuple)) and len(default_pair) >= 1 else -1
            except Exception:
                return []

        default_indices = {global_def_in}
        for ha in hostapis:
            di = ha.get("default_input_device", -1)
            if isinstance(di, int) and di >= 0:
                default_indices.add(di)

        candidates = []
        for idx, d in enumerate(raw_devices):
            max_ch = int(d.get("max_input_channels") or 0)
            if max_ch <= 0:
                continue
            name = str(d.get("name") or f"Microphone {idx}").strip()
            virtual = is_virtual_loopback(name)
            if virtual and not include_virtual:
                continue
            ha_idx = int(d.get("hostapi") or 0)
            ha_name = str(hostapis[ha_idx].get("name") if 0 <= ha_idx < len(hostapis) else "Audio")
            ha_score = HOSTAPI_PRIORITY.get(ha_name.lower(), 1)
            name_key = normalize_device_name(name)
            uid = f"{normalize_device_name(ha_name)}::{name_key}"
            dev_type = classify_device_type(name, ha_name)
            is_def = idx in default_indices
            candidates.append({
                "id": idx,
                "uid": uid,
                "name": name,
                "name_key": name_key,
                "host_api": ha_name,
                "host_score": ha_score,
                "device_type": dev_type,
                "max_channels": max_ch,
                "default_samplerate": int(float(d.get("default_samplerate") or 16000)),
                "is_default": is_def,
                "is_virtual": virtual,
            })

        if not candidates and not include_virtual:
            return self.list_devices(include_virtual=True)

        # Prefer user-facing Windows audio APIs (WASAPI/MME/DirectSound) over raw WDM-KS kernel endpoints
        user_mode = [c for c in candidates if c["host_api"].lower() != "windows wdm-ks"]
        if user_mode:
            candidates = user_mode

        # Deduplicate physical hardware across MME (31-char truncated), DirectSound & WASAPI
        # by picking the highest-scoring host API per physical name.
        selected: List[dict] = []
        # Sort so highest host_score & longer (untruncated) names come first
        candidates.sort(key=lambda c: (c["host_score"], 1 if c["is_default"] else 0, len(c["name"])), reverse=True)
        for cand in candidates:
            dup = False
            for existing in selected:
                nk1, nk2 = existing["name_key"], cand["name_key"]
                if nk1 == nk2 or (len(nk2) >= 24 and nk1.startswith(nk2[:24])) or (len(nk1) >= 24 and nk2.startswith(nk1[:24])):
                    if cand["is_default"]:
                        existing["is_default"] = True
                    dup = True
                    break
            if not dup:
                selected.append(cand)

        # Order: Windows default first, then type priority (builtin/usb/wired/bluetooth/other), then name
        type_order = {"builtin": 0, "usb": 1, "wired": 2, "bluetooth": 3, "other": 4}
        selected.sort(key=lambda c: (0 if c["is_default"] else 1, type_order.get(c["device_type"], 5), c["name"].lower()))
        for entry in selected:
            entry.pop("host_score", None)
        return selected

    def resolve_device(
        self,
        selection_mode: str = "auto",
        preferred_uid: str = "",
        legacy_device_id: str = "",
    ) -> dict:
        """
        Resolve which physical microphone to use right now:
        - `auto`: uses Windows default input device (else first available).
        - `preferred`: uses `preferred_uid` (matching uid -> normalized name -> 24-char prefix
          -> legacy numeric id), restoring preferred device whenever it reconnects and
          gracefully falling back without crashing if unplugged.
        """
        devices = self.list_devices()
        perm = get_windows_mic_permission()

        if not devices:
            self._last_fallback_active = False
            self._last_fallback_reason = ""
            return {
                "available": False,
                "device": None,
                "device_id": None,
                "fallback_active": False,
                "fallback_reason": "",
                "selection_mode": selection_mode,
                "devices": [],
                "permission_allowed": perm["allowed"],
                "permission_reason": perm["reason"],
            }

        default_dev = next((d for d in devices if d.get("is_default")), devices[0])
        mode = (selection_mode or "auto").strip().lower()
        pref = (preferred_uid or "").strip()
        leg = (legacy_device_id or "").strip()

        chosen = None
        fallback_active = False
        fallback_reason = ""

        if mode == "preferred" and (pref or leg):
            # 1. Exact stable UID
            if pref:
                chosen = next((d for d in devices if d["uid"] == pref), None)
                # 2. Match by normalized device name (handles host API or index change after reconnect)
                if chosen is None:
                    pref_name = normalize_device_name(pref.split("::", 1)[-1])
                    chosen = next((d for d in devices if d["name_key"] == pref_name), None)
                    if chosen is None and len(pref_name) >= 20:
                        chosen = next((d for d in devices if d["name_key"].startswith(pref_name[:20]) or pref_name.startswith(d["name_key"][:20])), None)
            # 3. Legacy numeric PortAudio index fallback
            if chosen is None and leg.isdigit():
                lid = int(leg)
                chosen = next((d for d in devices if d["id"] == lid), None)

            if chosen is None:
                chosen = default_dev
                fallback_active = True
                saved_label = pref.split("::", 1)[-1] if "::" in pref else (pref or f"Device #{leg}")
                fallback_reason = f"Preferred mic '{saved_label}' offline; using '{chosen['name']}'."
        else:
            mode = "auto"
            chosen = default_dev

        self._last_fallback_active = fallback_active
        self._last_fallback_reason = fallback_reason

        return {
            "available": True,
            "device": chosen,
            "device_id": chosen["id"],
            "fallback_active": fallback_active,
            "fallback_reason": fallback_reason,
            "selection_mode": mode,
            "devices": devices,
            "permission_allowed": perm["allowed"],
            "permission_reason": perm["reason"],
        }

    def resolve_from_db(self) -> dict:
        try:
            from backend.database.db_manager import db
            mode = db.get_setting("microphone_selection_mode", "auto")
            pref_uid = db.get_setting("microphone_device_uid", "")
            legacy_id = db.get_setting("microphone_device_id", "")
            return self.resolve_device(selection_mode=mode, preferred_uid=pref_uid, legacy_device_id=legacy_id)
        except Exception:
            return self.resolve_device()

    def select_stream_format(self, device_id: Optional[int]) -> Tuple[int, int]:
        """
        Probe PortAudio to find a compatible (samplerate, channels) tuple for any
        built-in, USB, wired, or Bluetooth microphone. Prefers 16kHz mono when native.
        """
        if not SOUNDDEVICE_AVAILABLE:
            return (16000, 1)

        default_sr = 16000
        max_ch = 1
        try:
            info = sd.query_devices(device_id, kind="input") if device_id is not None else sd.query_devices(kind="input")
            default_sr = int(float(info.get("default_samplerate") or 16000))
            max_ch = max(1, int(info.get("max_input_channels") or 1))
        except Exception:
            pass

        candidate_rates = []
        for r in (16000, default_sr, 48000, 44100, 32000, 8000, 22050):
            if r and r not in candidate_rates:
                candidate_rates.append(int(r))

        candidate_ch = [1]
        if max_ch >= 2:
            candidate_ch.append(2)
        if max_ch > 2:
            candidate_ch.append(max_ch)

        for sr in candidate_rates:
            for ch in candidate_ch:
                try:
                    sd.check_input_settings(device=device_id, samplerate=sr, channels=ch, dtype="int16")
                    return (sr, ch)
                except Exception:
                    continue

        return (default_sr or 16000, 1)

    # ── Mic Hardware Live Test (single active stream at a time) ────────────────

    @property
    def is_test_running(self) -> bool:
        return self._test_running

    def start_mic_test(
        self,
        level_callback: Callable[[float], None],
        status_callback: Callable[[dict], None],
        duration: float = 8.0,
        sensitivity: Optional[int] = None,
        noise_suppression: Optional[bool] = None,
    ) -> bool:
        if not SOUNDDEVICE_AVAILABLE:
            status_callback({"running": False, "error": "sounddevice is not installed."})
            return False

        self.stop_mic_test()
        self._test_stop.clear()
        self._test_running = True

        def _worker():
            peak = 0.0
            noise_samples = []
            with ComThreadScope():
                try:
                    from backend.database.db_manager import db
                    sens = sensitivity if sensitivity is not None else int(float(db.get_setting("mic_sensitivity", "60") or 60))
                    ns = noise_suppression if noise_suppression is not None else (db.get_setting("mic_noise_suppression", "true") != "false")
                    _, _, gain = sensitivity_to_params(sens)

                    res = self.resolve_from_db()
                    if not res["available"] or res["device_id"] is None:
                        raise RuntimeError("No microphone available on this system.")

                    dev = res["device"]
                    dev_id = dev["id"]
                    sr, ch = self.select_stream_format(dev_id)
                    block = max(256, int(sr * 0.08))
                    audio_q: queue.Queue = queue.Queue(maxsize=32)

                    status_callback({
                        "running": True,
                        "device_name": dev["name"],
                        "device_type": dev["device_type"],
                        "samplerate": sr,
                        "channels": ch,
                        "peak": 0.0,
                        "message": f"Testing '{dev['name']}' ({sr} Hz, {ch}ch)...",
                    })

                    def _cb(indata, frames, time_info, status):
                        try:
                            audio_q.put_nowait(indata.copy())
                        except queue.Full:
                            pass

                    deadline = time.monotonic() + float(duration)
                    last_emit = 0.0
                    with sd.InputStream(
                        samplerate=sr,
                        channels=ch,
                        dtype="int16",
                        blocksize=block,
                        device=dev_id,
                        callback=_cb,
                    ):
                        while not self._test_stop.is_set() and time.monotonic() < deadline:
                            try:
                                blk = audio_q.get(timeout=0.2)
                            except queue.Empty:
                                continue
                            _, rms = process_audio_chunk(blk, sr, ch, target_sr=16000, noise_suppression=ns, gain=gain)
                            noise_samples.append(rms)
                            lvl = min(1.0, max(0.0, rms / 5500.0))
                            if lvl > peak:
                                peak = lvl
                            now = time.monotonic()
                            if now - last_emit >= 0.05:
                                last_emit = now
                                level_callback(lvl)

                    floor = float(np.median(noise_samples)) if noise_samples else 0.0
                    quality = "Signal strong" if peak >= 0.12 else ("Signal quiet — increase sensitivity or check mic boost" if peak > 0.005 else "Stream healthy (silent environment)")
                    status_callback({
                        "running": False,
                        "device_name": dev["name"],
                        "device_type": dev["device_type"],
                        "samplerate": sr,
                        "channels": ch,
                        "peak": round(peak, 3),
                        "noise_floor": round(floor, 1),
                        "message": f"Test passed: {quality} (Peak {int(peak * 100)}%, {sr} Hz).",
                    })
                except Exception as e:
                    status_callback({"running": False, "error": format_mic_error(e), "message": format_mic_error(e)})
                finally:
                    self._test_running = False
                    level_callback(0.0)

        self._test_thread = threading.Thread(target=_worker, name="VYOMMicTest", daemon=True)
        self._test_thread.start()
        return True

    def stop_mic_test(self):
        self._test_stop.set()
        if self._test_thread and self._test_thread.is_alive() and threading.current_thread() is not self._test_thread:
            self._test_thread.join(timeout=1.5)
        self._test_running = False


audio_manager = AudioDeviceManager()


class MicrophoneStream:
    """Captures audio from the configured or fallback microphone into PCM/queues."""

    SAMPLE_RATE = 16000
    CHANNELS = 1
    DTYPE = "int16"
    CHUNK_SIZE = 1024

    def __init__(self):
        self._queue = queue.Queue()
        self._stream = None
        self._running = False
        self._level = 0.0
        self._orig_sr = 16000
        self._orig_ch = 1

    def start(self):
        if not SOUNDDEVICE_AVAILABLE:
            raise RuntimeError("sounddevice is not installed.")
        if self._running:
            return
        res = audio_manager.resolve_from_db()
        if not res["available"] or res["device_id"] is None:
            raise RuntimeError("No audio input device found.")
        dev_id = res["device_id"]
        self._orig_sr, self._orig_ch = audio_manager.select_stream_format(dev_id)
        self._running = True
        self._stream = sd.InputStream(
            samplerate=self._orig_sr,
            channels=self._orig_ch,
            dtype=self.DTYPE,
            blocksize=max(256, int(self._orig_sr * 0.064)),
            device=dev_id,
            callback=self._callback,
        )
        self._stream.start()

    def _callback(self, indata, frames, time_info, status):
        if status:
            print(f"[Mic] Status: {status}")
        mono, rms = process_audio_chunk(indata, self._orig_sr, self._orig_ch, target_sr=self.SAMPLE_RATE)
        pcm = np.clip(mono, -32768.0, 32767.0).astype(np.int16)
        self._queue.put(pcm)
        self._level = float(np.clip(rms / 5500.0, 0.0, 1.0))

    def stop(self):
        self._running = False
        if self._stream:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

    def read_audio(self, duration_seconds: float = 5.0) -> bytes:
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
        return b""

    @property
    def level(self) -> float:
        return self._level

    @staticmethod
    def list_devices(include_virtual: bool = False) -> list:
        return audio_manager.list_devices(include_virtual=include_virtual)

    @staticmethod
    def capture_utterance(
        timeout: float = 5.0,
        phrase_timeout: float = 10.0,
        pause_threshold: float = 0.8,
        sample_rate: int = 16000,
        cancel_event: threading.Event = None,
        device: Optional[int] = None,
        level_callback: Optional[Callable[[float], None]] = None,
        sensitivity: int = 60,
        noise_suppression: bool = True,
        vad_enabled: bool = True,
    ) -> bytes:
        """
        Capture one spoken utterance on any Windows microphone (built-in, USB,
        wired, Bluetooth) with sample-rate/channel adaptation, high-pass noise
        suppression, sensitivity-scaled VAD, and active-utterance switching lock.
        Returns 16kHz mono int16 PCM bytes (b'' on silence/cancel).
        """
        if not SOUNDDEVICE_AVAILABLE:
            raise RuntimeError("sounddevice is not installed.")

        perm = get_windows_mic_permission()
        if not perm.get("allowed", True):
            raise RuntimeError(f"Microphone blocked: {perm['reason']}")

        audio_manager.begin_utterance()
        try:
            with ComThreadScope():
                return MicrophoneStream._capture_utterance_impl(
                    timeout=timeout,
                    phrase_timeout=phrase_timeout,
                    pause_threshold=pause_threshold,
                    sample_rate=sample_rate,
                    cancel_event=cancel_event,
                    device=device,
                    level_callback=level_callback,
                    sensitivity=sensitivity,
                    noise_suppression=noise_suppression,
                    vad_enabled=vad_enabled,
                )
        finally:
            audio_manager.end_utterance()

    @staticmethod
    def _capture_utterance_impl(
        timeout: float,
        phrase_timeout: float,
        pause_threshold: float,
        sample_rate: int,
        cancel_event: threading.Event,
        device: Optional[int],
        level_callback: Optional[Callable[[float], None]],
        sensitivity: int,
        noise_suppression: bool,
        vad_enabled: bool,
    ) -> bytes:
        # Resolve device cleanly when caller leaves device=None
        resolved_id = device
        if resolved_id is None:
            res = audio_manager.resolve_from_db()
            if not res["available"]:
                raise RuntimeError("No audio input device available on Windows.")
            resolved_id = res["device_id"]

        open_list = [resolved_id]
        # Fallback candidates if preferred/resolved device fails immediately at stream open
        for alt in audio_manager.list_devices():
            if alt["id"] not in open_list:
                open_list.append(alt["id"])

        stream_sr, stream_ch = (16000, 1)
        opened_ctx = None
        audio_q: queue.Queue = queue.Queue(maxsize=256)

        def _cb(indata, frames, time_info, status):
            try:
                audio_q.put_nowait(indata.copy())
            except queue.Full:
                pass

        last_open_err = None
        for cand_id in open_list:
            try:
                stream_sr, stream_ch = audio_manager.select_stream_format(cand_id)
                block_size = max(256, int(stream_sr * 0.064))
                ctx = sd.InputStream(
                    samplerate=stream_sr,
                    channels=stream_ch,
                    dtype="int16",
                    blocksize=block_size,
                    device=cand_id,
                    callback=_cb,
                )
                ctx.start()
                opened_ctx = ctx
                break
            except Exception as exc:
                last_open_err = exc
                continue

        if opened_ctx is None:
            raise RuntimeError(format_mic_error(last_open_err or RuntimeError("No usable microphone.")))

        block_dur = max(256, int(stream_sr * 0.064)) / float(stream_sr)
        min_floor, mult, gain = sensitivity_to_params(sensitivity)
        last_level_emit = [0.0]

        try:
            # 1. Calibrate ambient noise floor (~0.25s)
            ambient_rms = []
            calib_blocks = max(1, int(0.25 / block_dur))
            for _ in range(calib_blocks):
                if cancel_event and cancel_event.is_set():
                    return b""
                try:
                    blk = audio_q.get(timeout=0.5)
                    _, rms = process_audio_chunk(blk, stream_sr, stream_ch, target_sr=sample_rate, noise_suppression=noise_suppression, gain=gain)
                    ambient_rms.append(rms)
                except queue.Empty:
                    break
            noise_floor = float(np.median(ambient_rms)) if ambient_rms else 100.0
            threshold = max(min_floor, noise_floor * mult) if vad_enabled else 0.0

            # 2. Capture speech frames (with pre-roll) locked on chosen device for entire utterance
            pre_roll = []
            speech_started = not vad_enabled
            waited = 0.0
            frames_out = []
            silence_dur = 0.0
            speech_dur = 0.0

            while True:
                if cancel_event and cancel_event.is_set():
                    return b""
                try:
                    blk = audio_q.get(timeout=0.2)
                except queue.Empty:
                    waited += 0.2
                    if not speech_started and waited >= timeout:
                        return b""
                    continue

                mono_16k, rms = process_audio_chunk(
                    blk, stream_sr, stream_ch,
                    target_sr=sample_rate,
                    noise_suppression=noise_suppression,
                    gain=gain,
                )
                pcm16 = np.clip(mono_16k, -32768.0, 32767.0).astype(np.int16)

                if level_callback:
                    now = time.monotonic()
                    if now - last_level_emit[0] >= 0.05:
                        last_level_emit[0] = now
                        level = min(1.0, max(0.0, rms / 5500.0))
                        try:
                            level_callback(level)
                        except Exception:
                            pass

                if not speech_started:
                    pre_roll.append(pcm16)
                    if len(pre_roll) > 4:
                        pre_roll.pop(0)
                    if rms >= threshold:
                        speech_started = True
                        frames_out.extend(pre_roll)
                        speech_dur = len(pre_roll) * block_dur
                    else:
                        waited += block_dur
                        if waited >= timeout:
                            return b""
                else:
                    frames_out.append(pcm16)
                    speech_dur += block_dur
                    if vad_enabled:
                        if rms < threshold:
                            silence_dur += block_dur
                        else:
                            silence_dur = 0.0
                        if silence_dur >= pause_threshold or speech_dur >= phrase_timeout:
                            break
                    else:
                        if speech_dur >= phrase_timeout:
                            break

            if not frames_out:
                return b""
            return np.concatenate(frames_out, axis=0).tobytes()
        finally:
            try:
                opened_ctx.stop()
                opened_ctx.close()
            except Exception:
                pass
            if level_callback:
                try:
                    level_callback(0.0)
                except Exception:
                    pass

    @staticmethod
    def is_available() -> bool:
        return SOUNDDEVICE_AVAILABLE
