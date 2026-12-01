"""
VYOM Startup, Splash Screen, Hotkey Event Filter & Edge-Case Recovery Tests.
"""
import ctypes
import json
import os
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch, tmp_path):
    import backend.database.db_manager as dm
    import backend.system.single_instance as si_mod
    import backend.ai.providers.ollama_provider as op

    monkeypatch.setattr(dm, "DB_PATH", tmp_path / "startup_test.db")
    dm.DatabaseManager._instance = None
    dm.db._initialize_schema()
    dm.db.set_setting("greet_on_start", "false")
    unique_key = f"VYOM_TEST_{uuid.uuid4().hex[:10]}"
    monkeypatch.setattr(si_mod.SingleInstanceManager.__init__, "__defaults__", (unique_key, None))
    monkeypatch.setattr(op.OllamaProvider, "is_running", lambda self: False)
    for k in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    yield
    deadline = time.time() + 1.5
    while any(t.name != "MainThread" and "_fetch" in str(getattr(t, "_target", "")) for t in threading.enumerate()) and time.time() < deadline:
        time.sleep(0.05)
    dm.DatabaseManager._instance = None


class TestHotkeyFilterAndSplashIdempotency:
    def test_win_hotkey_filter_handles_show_and_hotkey_events(self):
        from backend.system.hotkey import HOTKEY_ID, WM_HOTKEY, _WIN_MSG, _WinHotkeyFilter

        triggers = []
        flt = _WinHotkeyFilter(lambda: triggers.append(True))

        msg = _WIN_MSG()
        msg.message = 0x0018  # WM_SHOWWINDOW
        msg.wParam = 1
        res = flt.nativeEventFilter(b"windows_generic_MSG", ctypes.addressof(msg))
        assert res == (False, 0)
        assert triggers == []

        msg.message = WM_HOTKEY
        msg.wParam = HOTKEY_ID
        res2 = flt.nativeEventFilter(b"windows_generic_MSG", ctypes.addressof(msg))
        assert res2 == (False, 0)
        assert triggers == [True]

    def test_splash_dismisses_exactly_once_and_ignores_extra_calls(self):
        from backend.ui.splash import VYOMSplashScreen

        app = QApplication.instance() or QApplication(sys.argv)
        splash = VYOMSplashScreen()
        splash.show()
        assert splash.isVisible() is True

        splash.set_progress(65, "Loading workspace & assistant interface...")
        assert splash._progress.value() == 65

        splash.finish_smooth()
        assert splash._dismissed is True
        splash.finish_smooth()
        splash._finalize_close()
        assert splash._finalized is True
        assert splash.isVisible() is False

        splash.set_progress(100, "Settings")
        assert splash.isVisible() is False
        splash.close()
        splash.deleteLater()
        app.processEvents()


class TestStartupRecoveryAndRealProcess:
    def _run_main_in_test_loop(self, monkeypatch, argv, timeout_ms=7000):
        import main as vyom_main

        app = QApplication.instance() or QApplication(sys.argv)
        before_ids = {id(w) for w in QApplication.topLevelWidgets()}
        snapshots = {}
        orig_exec = app.exec

        def timed_exec():
            started_at = time.monotonic()
            poll_timer = QTimer()
            poll_timer.setInterval(100)
            finishing = [False]

            def _poll():
                if finishing[0]:
                    return
                new_widgets = [w for w in QApplication.topLevelWidgets() if id(w) not in before_ids]
                wins = [w for w in new_widgets if type(w).__name__ == "VYOMMainWindow"]
                splashes = [w for w in new_widgets if type(w).__name__ == "VYOMSplashScreen"]
                elapsed_ms = (time.monotonic() - started_at) * 1000.0
                win_vis = any(w.isVisible() for w in wins)
                splash_vis = any(s.isVisible() for s in splashes)

                if (win_vis and not splash_vis) or (elapsed_ms >= timeout_ms):
                    finishing[0] = True
                    poll_timer.stop()
                    snapshots["main_visible"] = win_vis
                    snapshots["splash_visible"] = splash_vis
                    snapshots["splash_count"] = len(splashes)
                    for w in wins:
                        w.shutdown_services()
                        w.hide()
                        w.deleteLater()
                    for s in splashes:
                        s.close()
                        s.deleteLater()
                    app.quit()

            poll_timer.timeout.connect(_poll)
            poll_timer.start()
            return orig_exec()

        monkeypatch.setattr(QApplication, "exec", staticmethod(timed_exec))
        monkeypatch.setattr(sys, "argv", argv)
        with pytest.raises(SystemExit) as exc:
            vyom_main.main()
        snapshots["exit_code"] = exc.value.code
        app.processEvents()
        try:
            app.aboutToQuit.disconnect()
        except Exception:
            pass
        return snapshots

    def test_startup_exceptions_no_mic_and_slow_offline_provider(self, monkeypatch):
        os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
        import main as vyom_main
        import backend.system.hotkey as hk_mod
        import backend.voice.microphone as mic_mod
        import backend.ai.providers.ollama_provider as op

        monkeypatch.setattr(vyom_main, "VYOMSystemTray", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("Tray crash")))
        monkeypatch.setattr(hk_mod.GlobalHotkeyManager, "register", lambda self: (_ for _ in ()).throw(RuntimeError("Hotkey busy")))
        monkeypatch.setattr(mic_mod.audio_manager, "list_devices", lambda force=False: [])
        monkeypatch.setattr(op.OllamaProvider, "is_running", lambda self: (time.sleep(0.25), False)[1])

        snap = self._run_main_in_test_loop(monkeypatch, ["main.py"])
        assert snap["exit_code"] == 0
        assert snap["main_visible"] is True
        assert snap["splash_visible"] is False

    def test_frontend_load_failure_reveals_dashboard_and_closes_splash(self, monkeypatch):
        import backend.app as app_mod

        def broken_frontend(self):
            QTimer.singleShot(80, lambda: self._on_load_finished(False))

        monkeypatch.setattr(app_mod.VYOMMainWindow, "_load_frontend", broken_frontend)
        snap = self._run_main_in_test_loop(monkeypatch, ["main.py"])
        assert snap["exit_code"] == 0
        assert snap["main_visible"] is True
        assert snap["splash_visible"] is False

    def _run_real_subprocess_check(self, data_dir: Path, instance_key: str, mode: str = "normal"):
        """Launch real main.py in an isolated OS process so QApplication & WebEngine are 100% genuine."""
        driver = f"""
import json, os, sys
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
import backend.config as cfg
import backend.system.single_instance as si_mod
cfg.SINGLE_INSTANCE_KEY = {instance_key!r}
si_mod.SingleInstanceManager.__init__.__defaults__ = ({instance_key!r}, None)
import backend.database.db_manager as dm
dm.db.set_setting("greet_on_start", "false")
import main as vyom_main

orig_exec = QApplication.exec
out = {{}}
def traced_exec():
    def _inspect():
        wins = [w for w in QApplication.topLevelWidgets() if type(w).__name__ == "VYOMMainWindow"]
        splashes = [w for w in QApplication.topLevelWidgets() if type(w).__name__ == "VYOMSplashScreen"]
        out["main_visible"] = any(w.isVisible() for w in wins)
        out["splash_visible"] = any(s.isVisible() for s in splashes)
        out["splash_count"] = len(splashes)
        if {mode!r} == "background":
            print("SUBPROC_RESULT:" + json.dumps(out), flush=True)
            QApplication.quit()
            return
        if not out["main_visible"] or out["splash_visible"]:
            return
        poll.stop()
        # Switch tabs & settings in live UI and confirm splash stays permanently gone
        page = wins[0]._web_view.page()
        page.runJavaScript(
            "try {{ window.navigateTo('settings'); window.openSettingsTab('providers'); window.openMySpaces('memory'); window.navigateTo('home'); 'ok'; }} catch(e) {{ 'ERR:' + e.message; }}",
            lambda r: (
                out.update({{"tab_switch": r, "splash_after_tabs": any(s.isVisible() for s in splashes)}}),
                print("SUBPROC_RESULT:" + json.dumps(out), flush=True),
                QApplication.quit(),
            ),
        )
    poll = QTimer()
    poll.setInterval(150)
    poll.timeout.connect(_inspect)
    if {mode!r} == "background":
        QTimer.singleShot(800, _inspect)
    else:
        poll.start()
        QTimer.singleShot(12000, lambda: (print("SUBPROC_RESULT:" + json.dumps(out), flush=True), QApplication.quit()))
    return orig_exec()

QApplication.exec = staticmethod(traced_exec)
sys.argv = ["main.py", "--background"] if {mode!r} == "background" else ["main.py"]
try:
    vyom_main.main()
except SystemExit as e:
    out["exit_code"] = e.code
    print("SUBPROC_EXIT:" + str(e.code), flush=True)
"""
        env = os.environ.copy()
        env["VYOM_DATA_DIR"] = str(data_dir)
        env["QTWEBENGINE_DISABLE_SANDBOX"] = "1"
        proc = subprocess.run(
            [sys.executable, "-c", driver],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert proc.returncode == 0, f"stderr: {proc.stderr}\nstdout: {proc.stdout}"
        line = next(l for l in proc.stdout.splitlines() if l.startswith("SUBPROC_RESULT:"))
        return json.loads(line.split("SUBPROC_RESULT:", 1)[1])

    def test_real_cold_and_normal_startup_and_tab_switches(self, tmp_path):
        data_dir = tmp_path / "cold_data"
        data_dir.mkdir()
        key = f"VYOM_PROC_{uuid.uuid4().hex[:10]}"

        cold = self._run_real_subprocess_check(data_dir, key, mode="normal")
        assert cold["main_visible"] is True
        assert cold["splash_visible"] is False
        assert cold["tab_switch"] == "ok"
        assert cold["splash_after_tabs"] is False

        normal = self._run_real_subprocess_check(data_dir, key, mode="normal")
        assert normal["main_visible"] is True
        assert normal["splash_visible"] is False
        assert normal["tab_switch"] == "ok"
        assert normal["splash_after_tabs"] is False

    def test_real_background_and_single_instance_relaunch(self, tmp_path):
        data_dir = tmp_path / "bg_data"
        data_dir.mkdir()
        key = f"VYOM_BG_{uuid.uuid4().hex[:10]}"

        bg = self._run_real_subprocess_check(data_dir, key, mode="background")
        assert bg["main_visible"] is False
        assert bg["splash_count"] == 0
        assert bg["splash_visible"] is False

        # Live two-process single-instance check: primary runs, secondary exits 0 cleanly
        primary_script = f"""
import sys, time
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
import backend.config as cfg, backend.system.single_instance as si_mod
cfg.SINGLE_INSTANCE_KEY = {key!r}
si_mod.SingleInstanceManager.__init__.__defaults__ = ({key!r}, None)
import backend.database.db_manager as dm
dm.db.set_setting("greet_on_start", "false")
import main as vyom_main
orig = QApplication.exec
def traced():
    def _done():
        wins = [w for w in QApplication.topLevelWidgets() if type(w).__name__ == "VYOMMainWindow"]
        splashes = [w for w in QApplication.topLevelWidgets() if type(w).__name__ == "VYOMSplashScreen"]
        print("PRIMARY_STATE:", any(w.isVisible() for w in wins), any(s.isVisible() for s in splashes), flush=True)
        QApplication.quit()
    QTimer.singleShot(5000, _done)
    print("PRIMARY_READY", flush=True)
    return orig()
QApplication.exec = staticmethod(traced)
sys.argv = ["main.py"]
vyom_main.main()
"""
        env = os.environ.copy()
        env["VYOM_DATA_DIR"] = str(data_dir)
        env["QTWEBENGINE_DISABLE_SANDBOX"] = "1"
        p1 = subprocess.Popen(
            [sys.executable, "-c", primary_script],
            cwd=str(ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            # Wait for primary single-instance server to come up
            deadline = time.time() + 12.0
            ready = False
            while time.time() < deadline:
                line = p1.stdout.readline()
                if "PRIMARY_READY" in line:
                    ready = True
                    break
            assert ready is True

            # Launch second instance -> must detect primary, notify SHOW, and exit 0 fast
            sec_script = f"""
import sys
import backend.config as cfg, backend.system.single_instance as si_mod
cfg.SINGLE_INSTANCE_KEY = {key!r}
si_mod.SingleInstanceManager.__init__.__defaults__ = ({key!r}, None)
import main as vyom_main
sys.argv = ["main.py"]
vyom_main.main()
"""
            p2 = subprocess.run([sys.executable, "-c", sec_script], cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=10)
            assert p2.returncode == 0
            assert "Existing instance detected" in p2.stdout

            out1, err1 = p1.communicate(timeout=15)
            assert p1.returncode == 0, f"stderr: {err1}"
            assert "PRIMARY_STATE: True False" in out1
        finally:
            if p1.poll() is None:
                p1.kill()
