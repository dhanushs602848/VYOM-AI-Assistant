"""
VYOM Tests – Wake Word, Floating Widget, Single Instance, Confirmation Safety & Desktop Controls.
"""
import json
import os
import sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))


@pytest.fixture(autouse=True)
def temp_db(monkeypatch, tmp_path):
    import backend.database.db_manager as dm
    monkeypatch.setattr(dm, "DB_PATH", tmp_path / "test_desktop.db")
    dm.DatabaseManager._instance = None
    dm.db._initialize_schema()
    yield
    dm.DatabaseManager._instance = None


class TestWakeWordLogic:
    def test_phrase_matching(self):
        from backend.voice.wake_word import match_wake_phrase
        assert match_wake_phrase("namaste vyom") == "namaste vyom"
        assert match_wake_phrase("hello namaste vyom what is the time") == "namaste vyom"
        assert match_wake_phrase("hey vyom open notepad") == "hey vyom"
        assert match_wake_phrase("explain python decorators") is None

    def test_manager_pause_resume_and_status(self, monkeypatch):
        from backend.voice.wake_word import WakeWordManager
        wm = WakeWordManager()
        monkeypatch.setattr(wm._vosk, "is_available", lambda: False)
        monkeypatch.setattr(wm._online, "is_available", lambda: False)

        st = wm.configure(enabled=True, cloud_consent=False)
        assert st["mode"] == "ptt"
        assert st["listening"] is False

        wm.set_user_paused(True)
        assert wm.get_status()["paused"] is True
        wm.set_user_paused(False)
        assert wm.get_status()["paused"] is False
        wm.shutdown()


class TestFloatingWidgetOffscreen:
    def test_bottom_left_positioning_and_states(self):
        from PySide6.QtCore import QRect
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication(sys.argv)

        from backend.ui.floating_widget import FloatingAssistantWidget, STATE_META
        fw = FloatingAssistantWidget()

        geom = QRect(0, 0, 1920, 1032)  # 1080p minus 48px taskbar
        pos = fw.compute_bottom_left_pos(geom)
        assert pos.x() >= geom.left()
        assert pos.x() + fw.width() <= geom.right()
        assert pos.y() + fw.height() <= geom.bottom()
        assert pos.y() > geom.height() // 2  # bottom half

        for st in STATE_META:
            fw.set_state(st, f"State: {st}")
            assert fw._state == st

        fw.set_expanded(True)
        assert fw.width() == fw.EXPANDED_WIDTH
        fw.set_expanded(False)
        assert fw.width() == fw.COMPACT_WIDTH
        fw.set_audio_level(0.75)
        fw.dismiss()
        assert fw.isVisible() is False


class TestSingleInstanceAndConfirmation:
    def test_single_instance_socket_roundtrip(self):
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication(sys.argv)
        from backend.system.single_instance import SingleInstanceManager

        key = "VYOM_TEST_SINGLE_INSTANCE_KEY"
        primary = SingleInstanceManager(key=key)
        received = []
        primary.activate_requested.connect(lambda m: received.append(m))
        assert primary.start_listening() is True

        secondary = SingleInstanceManager(key=key)
        assert secondary.try_notify_existing("SHOW") is True
        for _ in range(20):
            app.processEvents()
            if received:
                break
        primary.close()
        assert received == ["SHOW"]

    def test_lock_computer_requires_confirmation(self, monkeypatch):
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication(sys.argv)
        from backend.core.assistant import VYOMAssistant
        from backend.automation.system_control import SystemControl

        locked = []
        monkeypatch.setattr(SystemControl, "lock_screen", staticmethod(lambda: locked.append(True)))

        assistant = VYOMAssistant()
        confirmations = []
        assistant.confirmation_requested.connect(lambda aid, t, m: confirmations.append((aid, t, m)))

        assistant._process_async("lock my computer")
        assert locked == []  # must NOT lock without confirmation!
        assert len(confirmations) == 1

        action_id = confirmations[0][0]
        assistant.resolve_confirmation(action_id, False)
        assert locked == []  # cancelled

        assistant._process_async("lock my computer")
        action_id2 = confirmations[1][0]
        assistant.resolve_confirmation(action_id2, True)
        # Wait briefly for worker thread
        import time
        for _ in range(30):
            app.processEvents()
            if locked:
                break
            time.sleep(0.05)
        assistant.shutdown()
        assert locked == [True]


class TestProductivityAndBridgeSecurity:
    def test_bridge_settings_and_task_reminder_edits(self):
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication(sys.argv)
        from backend.core.assistant import VYOMAssistant
        from backend.bridge import VYOMBridge

        assistant = VYOMAssistant()
        bridge = VYOMBridge(assistant)

        # Save secret via saveProviderConfig and ensure loadSettings never echoes it
        secret = "AIzaSyBridgeSecretNeverLeak9999"
        bridge.saveProviderConfig(json.dumps({"provider_id": "gemini", "api_key": secret, "model": "gemini-2.5-flash"}))

        loaded_settings = []
        bridge.settingsLoaded.connect(lambda s: loaded_settings.append(s))
        bridge.loadSettings()
        assert len(loaded_settings) == 1
        assert secret not in loaded_settings[0]

        # Task create, update, toggle
        tasks_list = []
        bridge.tasksLoaded.connect(lambda s: tasks_list.append(json.loads(s)))
        bridge.createTask("Initial Task", "d1", "low", "")
        tid = tasks_list[-1][0]["id"]
        bridge.updateTask(tid, "Edited Task", "d2", "high", "2030-05-01")
        assert tasks_list[-1][0]["title"] == "Edited Task"
        assert tasks_list[-1][0]["priority"] == "high"
        bridge.toggleTask(tid)
        assert tasks_list[-1][0]["is_completed"] == 1

        # Reminder create & update
        rems_list = []
        bridge.remindersLoaded.connect(lambda s: rems_list.append(json.loads(s)))
        bridge.createReminder("Old Rem", "desc", "2030-01-01 09:00:00")
        rid = rems_list[-1][0]["id"]
        bridge.updateReminder(rid, "New Rem", "desc2", "2030-02-02 10:30")
        assert rems_list[-1][0]["title"] == "New Rem"

        bridge.shutdown()
        assistant.shutdown()

    def test_startup_command_format(self):
        from backend.system.startup import build_startup_command
        cmd = build_startup_command()
        assert "--background" in cmd

    def test_official_branding_assets_and_splash(self):
        from PySide6.QtWidgets import QApplication
        from backend.config import build_brand_qicon, resource_path
        from backend.ui.splash import VYOMSplashScreen
        from backend.ui.floating_widget import FloatingAssistantWidget

        app = QApplication.instance() or QApplication(sys.argv)
        for rel in (
            "assets/branding/vyom-logo.png",
            "assets/branding/icon.png",
            "assets/branding/icon-small.png",
            "assets/branding/icon-tray.png",
            "assets/branding/splash-logo.png",
            "assets/branding/icon.ico",
            "frontend/dist/assets/branding/vyom-logo.png",
        ):
            p = resource_path(rel)
            assert p.exists() and p.stat().st_size > 0, f"Missing branding asset: {rel}"

        icon = build_brand_qicon(prefer_tray=True)
        assert not icon.isNull()

        fw = FloatingAssistantWidget()
        assert fw._orb._pixmap is not None and not fw._orb._pixmap.isNull()

        splash = VYOMSplashScreen()
        splash.set_progress(60, "Testing splash screen...")
        assert splash._logo_lbl.pixmap() is not None and not splash._logo_lbl.pixmap().isNull()
        splash.close()
