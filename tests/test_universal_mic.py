"""
VYOM Tests – Universal Microphone Support (enumeration, stable UIDs,
reconnection fallback, hotplug utterance guard, resampling, noise suppression,
sensitivity, TTS echo guard, Windows privacy permissions, and bridge controls).
"""
import json
import os
import sys
import time
import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))


@pytest.fixture(autouse=True)
def temp_db(monkeypatch, tmp_path):
    import backend.database.db_manager as dm
    monkeypatch.setattr(dm, "DB_PATH", tmp_path / "test_mic.db")
    dm.DatabaseManager._instance = None
    dm.db._initialize_schema()
    yield
    dm.DatabaseManager._instance = None


def _mock_hostapis():
    return [
        {"name": "MME", "default_input_device": 1},
        {"name": "Windows DirectSound", "default_input_device": 3},
        {"name": "Windows WASAPI", "default_input_device": 5},
        {"name": "Windows WDM-KS", "default_input_device": 7},
    ]


def _mock_devices(include_usb=True, usb_index=8, include_bt=True):
    devs = [
        {"name": "Microsoft Sound Mapper - Input", "hostapi": 0, "max_input_channels": 2, "default_samplerate": 44100.0},
        {"name": "Microphone (Realtek(R) Audio)", "hostapi": 0, "max_input_channels": 4, "default_samplerate": 44100.0},
        {"name": "Primary Sound Capture Driver", "hostapi": 1, "max_input_channels": 2, "default_samplerate": 44100.0},
        {"name": "Microphone (Realtek(R) Audio)", "hostapi": 1, "max_input_channels": 4, "default_samplerate": 44100.0},
        {"name": "PC Speaker (Realtek HD Audio output with SST)", "hostapi": 3, "max_input_channels": 2, "default_samplerate": 48000.0},
        {"name": "Microphone (Realtek(R) Audio)", "hostapi": 2, "max_input_channels": 2, "default_samplerate": 48000.0},
        {"name": "Stereo Mix (Realtek HD Audio)", "hostapi": 3, "max_input_channels": 2, "default_samplerate": 48000.0},
        {"name": "Wired Headset Microphone (Realtek Aux)", "hostapi": 2, "max_input_channels": 1, "default_samplerate": 44100.0},
    ]
    if include_usb:
        while len(devs) < usb_index:
            devs.append({"name": "Dummy Output", "hostapi": 2, "max_input_channels": 0, "default_samplerate": 48000.0})
        devs.insert(usb_index, {"name": "Blue Yeti USB Microphone", "hostapi": 2, "max_input_channels": 2, "default_samplerate": 48000.0})
    if include_bt:
        devs.append({"name": "WH-1000XM5 Hands-Free HF Audio", "hostapi": 2, "max_input_channels": 1, "default_samplerate": 8000.0})
    return devs


class TestUniversalMicDiscoveryAndResolution:
    def test_enumeration_deduplication_and_classification(self, monkeypatch):
        import backend.voice.microphone as mic_mod
        monkeypatch.setattr(mic_mod, "SOUNDDEVICE_AVAILABLE", True)
        monkeypatch.setattr(mic_mod.sd, "query_hostapis", _mock_hostapis)
        monkeypatch.setattr(mic_mod.sd, "query_devices", lambda: _mock_devices())
        monkeypatch.setattr(mic_mod.sd.default, "device", (1, 0))

        devs = mic_mod.audio_manager.list_devices()
        names = [d["name"] for d in devs]
        types = {d["name"]: d["device_type"] for d in devs}

        # Virtual loopback devices filtered out
        assert not any("Stereo Mix" in n or "PC Speaker" in n or "Sound Mapper" in n for n in names)
        # Physical duplicates collapsed into WASAPI preferred entry
        assert names.count("Microphone (Realtek(R) Audio)") == 1
        realtek = next(d for d in devs if d["name"] == "Microphone (Realtek(R) Audio)")
        assert realtek["host_api"] == "Windows WASAPI"
        assert realtek["is_default"] is True

        assert types["Microphone (Realtek(R) Audio)"] == "builtin"
        assert types["Blue Yeti USB Microphone"] == "usb"
        assert types["Wired Headset Microphone (Realtek Aux)"] == "wired"
        assert types["WH-1000XM5 Hands-Free HF Audio"] == "bluetooth"

    def test_auto_select_and_preferred_disconnect_restore(self, monkeypatch):
        import backend.voice.microphone as mic_mod
        monkeypatch.setattr(mic_mod, "SOUNDDEVICE_AVAILABLE", True)
        monkeypatch.setattr(mic_mod.sd, "query_hostapis", _mock_hostapis)
        monkeypatch.setattr(mic_mod.sd.default, "device", (5, 0))

        # 1. All plugged in: auto selects Windows default (Realtek)
        state = {"usb": True, "usb_idx": 8}
        monkeypatch.setattr(
            mic_mod.sd,
            "query_devices",
            lambda: _mock_devices(include_usb=state["usb"], usb_index=state["usb_idx"]),
        )

        auto_res = mic_mod.audio_manager.resolve_device(selection_mode="auto")
        assert auto_res["available"] is True
        assert auto_res["device"]["name"] == "Microphone (Realtek(R) Audio)"
        assert auto_res["fallback_active"] is False

        # Save preferred Blue Yeti USB uid
        usb_uid = "windows wasapi::blue yeti usb microphone"
        pref_res = mic_mod.audio_manager.resolve_device(selection_mode="preferred", preferred_uid=usb_uid)
        assert pref_res["device"]["name"] == "Blue Yeti USB Microphone"
        assert pref_res["fallback_active"] is False

        # 2. USB unplugged -> graceful fallback without crash
        state["usb"] = False
        fb_res = mic_mod.audio_manager.resolve_device(selection_mode="preferred", preferred_uid=usb_uid)
        assert fb_res["available"] is True
        assert fb_res["fallback_active"] is True
        assert fb_res["device"]["name"] == "Microphone (Realtek(R) Audio)"
        assert "offline" in fb_res["fallback_reason"].lower()

        # 3. USB reconnected at shifted PortAudio index -> automatically restored!
        state["usb"] = True
        state["usb_idx"] = 12
        restored = mic_mod.audio_manager.resolve_device(selection_mode="preferred", preferred_uid=usb_uid)
        assert restored["fallback_active"] is False
        assert restored["device"]["name"] == "Blue Yeti USB Microphone"
        assert restored["device"]["id"] == 12


class TestAudioProcessingAndUtteranceLock:
    def test_resample_and_channel_downmix(self):
        from backend.voice.microphone import process_audio_chunk

        # 48 kHz stereo (100ms = 4800 frames) with DC offset + 440Hz tone -> 16 kHz mono (1600 samples)
        t = np.linspace(0, 0.1, 4800, endpoint=False)
        tone = 4000.0 * np.sin(2 * np.pi * 440.0 * t) + 1500.0
        stereo = np.stack([tone, tone], axis=1).astype(np.int16)
        mono_16k, rms = process_audio_chunk(stereo, orig_sr=48000, orig_ch=2, target_sr=16000, noise_suppression=True)
        assert mono_16k.shape == (1600,)
        assert abs(float(np.mean(mono_16k))) < 50.0  # DC/low band removed
        assert rms > 1000.0

        # 8 kHz Bluetooth HFP mono (100ms = 800 frames) -> 16 kHz mono (1600 samples)
        bt = (3000.0 * np.sin(2 * np.pi * 300.0 * np.linspace(0, 0.1, 800, endpoint=False))).astype(np.int16)
        bt_16k, bt_rms = process_audio_chunk(bt, orig_sr=8000, orig_ch=1, target_sr=16000, noise_suppression=True)
        assert bt_16k.shape == (1600,)
        assert bt_rms > 500.0

    def test_sensitivity_scaling_and_utterance_switch_lock(self):
        from backend.voice.microphone import audio_manager, sensitivity_to_params

        floor_high, mult_high, gain_high = sensitivity_to_params(95)
        floor_low, mult_low, gain_low = sensitivity_to_params(15)
        assert floor_high < floor_low
        assert mult_high < mult_low
        assert gain_high > gain_low

        events = []
        cb = lambda: events.append("rebound")
        audio_manager._hotplug_callbacks.append(cb)
        try:
            audio_manager.begin_utterance()
            # Simulate pending hotplug deferred while utterance active
            audio_manager._pending_hotplug = True
            assert events == []
            audio_manager.end_utterance()
            assert events == ["rebound"]
        finally:
            if cb in audio_manager._hotplug_callbacks:
                audio_manager._hotplug_callbacks.remove(cb)


class TestEchoGuardPermissionsAndBridge:
    def test_tts_speaker_echo_guard(self):
        from backend.voice.wake_word import WakeWordManager
        wm = WakeWordManager()
        wm.set_speaker_active(True)
        assert wm._vosk._speaker_active is True
        assert wm._online._speaker_active is True

        wm.set_speaker_active(False)
        assert wm._vosk._speaker_active is False
        assert wm._vosk._echo_guard_until > time.monotonic() - 0.1
        wm.shutdown()

    def test_windows_mic_permission_error_formatting(self, monkeypatch):
        import backend.voice.microphone as mic_mod
        monkeypatch.setattr(mic_mod, "get_windows_mic_permission", lambda: {"allowed": False, "reason": "Blocked in Settings"})
        msg = mic_mod.format_mic_error(RuntimeError("Access denied"))
        assert "Privacy Settings" in msg
        assert "Blocked in Settings" in msg

    def test_bridge_mute_and_status_controls(self):
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication(sys.argv)
        from backend.core.assistant import VYOMAssistant
        from backend.bridge import VYOMBridge
        from backend.voice.speech_recognition import SpeechRecognitionEngine

        assistant = VYOMAssistant()
        bridge = VYOMBridge(assistant)

        statuses = []
        bridge.microphoneStatusLoaded.connect(lambda s: statuses.append(json.loads(s)))
        bridge.setMicrophoneMuted(True)
        assert len(statuses) >= 1
        assert statuses[-1]["muted"] is True

        # Muted state blocks starting STT capture cleanly
        stt = SpeechRecognitionEngine()
        with pytest.raises(RuntimeError, match="muted"):
            stt.recognize_once()

        bridge.setMicrophoneMuted(False)
        assert statuses[-1]["muted"] is False
        bridge.shutdown()
        assistant.shutdown()

    def test_real_host_built_in_mic_enumeration_non_destructive(self):
        """Verify live Windows host audio device discovery (builtin laptop array check)."""
        from backend.voice.microphone import audio_manager, SOUNDDEVICE_AVAILABLE
        if not SOUNDDEVICE_AVAILABLE:
            pytest.skip("sounddevice unavailable")
        devs = audio_manager.list_devices()
        assert isinstance(devs, list)
        if devs:
            res = audio_manager.resolve_device(selection_mode="auto")
            assert res["available"] is True
            assert res["device"] is not None
            sr, ch = audio_manager.select_stream_format(res["device_id"])
            assert sr >= 8000 and ch >= 1
