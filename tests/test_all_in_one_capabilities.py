"""
Comprehensive verification for VYOM's four core AI capabilities:
1. Personal AI Companion & Persistent Memory
2. Secure AI Desktop Agent Tools, Confirmations, File Organizer & Audit Logs
3. Multimodal Pipeline (Images, PDF/DOCX/TXT Documents, Honest Provider Vision Routing & Cloud Consent)
4. Continuous Voice Conversation, Barge-In Speech Interruption & Error Recovery
"""
import os
import sys
import time
import zipfile
from pathlib import Path
from PIL import Image
from PySide6.QtCore import Qt
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))


@pytest.fixture(autouse=True)
def temp_db(monkeypatch, tmp_path):
    import backend.database.db_manager as dm

    monkeypatch.setattr(dm, "DB_PATH", tmp_path / "test_all_in_one.db")
    dm.DatabaseManager._instance = None
    dm.db._initialize_schema()
    for env_k in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY", "OPENWEATHER_API_KEY"):
        monkeypatch.delenv(env_k, raising=False)
    yield
    dm.DatabaseManager._instance = None


def _write_minimal_pdf(path: Path, text: str):
    safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({safe}) Tj ET".encode("latin-1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /Resources << /Font << /F1 4 0 R >> >> /MediaBox [0 0 612 792] /Contents 5 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        f"5 0 obj << /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"\nendstream\nendobj\n",
    ]
    body = b"%PDF-1.4\n"
    offs = []
    for o in objs:
        offs.append(len(body))
        body += o
    xref_pos = len(body)
    body += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii")
    for off in offs:
        body += f"{off:010d} 00000 n \n".encode("ascii")
    body += f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    path.write_bytes(body)


class TestCompanionMemory:
    def test_memory_crud_persistence_and_verification(self):
        from backend.memory.memory_manager import memory_manager
        from backend.database.db_manager import db

        ok, msg, item = memory_manager.save_memory("I prefer concise Python examples.", source="user_approved")
        assert ok is True
        assert item is not None
        assert item["category"] == "preference"
        assert len(db.get_memories()) == 1

        # Duplicate save should not create redundant entries
        ok2, _, item2 = memory_manager.save_memory("I prefer concise Python examples.")
        assert ok2 is True
        assert item2["id"] == item["id"]
        assert len(db.get_memories()) == 1

        # Update + Pin
        ok_u, _, updated = memory_manager.update_memory(item["id"], "I prefer typed Python 3.13 dataclasses.", "preference", True)
        assert ok_u is True
        assert updated["is_pinned"] == 1
        assert "dataclasses" in updated["content"]

        # Retrieve across a fresh conversation
        ctx = memory_manager.build_companion_context("Show me a Python helper")
        assert "User-Approved Persistent Memory" in ctx
        assert "dataclasses" in ctx

        # Verified delete
        ok_d, _ = memory_manager.delete_memory(item["id"])
        assert ok_d is True
        assert db.get_memories() == []

    def test_memory_refuses_sensitive_credentials_and_stays_isolated(self):
        from backend.memory.memory_manager import memory_manager
        from backend.database.db_manager import db
        from backend.core.conversation_manager import ConversationManager

        for bad in (
            "My Gemini key is AIzaSyRealLookingSecretKey1234567890",
            "My Groq token is gsk_abcdefghijklmnop1234567890",
            "My password is SuperSecretPassword99",
        ):
            ok, msg, item = memory_manager.save_memory(bad)
            assert ok is False
            assert item is None
            assert "Refused" in msg
        assert db.get_memories() == []

        # Temporary conversation deletion must not erase saved personal memory
        memory_manager.save_memory("Working on VYOM v1.0 desktop release", category="project")
        db.create_note("Design Note", "Three-column workspace", "Work")
        cm = ConversationManager()
        cid = cm.new_conversation("Ephemeral Thread")
        cm.add_user_message("Temporary chat detail")
        cm.delete_conversation(cid)
        assert len(db.get_memories()) == 1

        # Clearing memory leaves notes untouched
        ok_c, count = memory_manager.clear_all_memories()
        assert ok_c is True
        assert count == 1
        assert len(db.get_notes()) == 1


class TestSecureDesktopAgent:
    def test_question_vs_action_and_shell_blocking(self):
        from backend.agent.tools import desktop_agent
        from backend.database.db_manager import db

        # Questions about actions should never execute tools
        for q in (
            "How do I organize files in my Downloads folder?",
            "Explain what Notepad does on Windows",
            "Should I lock my computer when away?",
        ):
            assert desktop_agent.plan_deterministic(q) is None

        # Arbitrary dangerous shell execution must be blocked & logged
        blocked = desktop_agent.plan_deterministic("Run cmd.exe && del /f /q C:\\important.txt")
        assert blocked is not None
        assert blocked.blocked_reason is not None
        logs = db.get_action_logs()
        assert any(l["status"] == "blocked" for l in logs)

        # Unlisted AI tool proposal must be rejected
        assert desktop_agent.validate_tool_proposal("run_shell", {"cmd": "whoami"}) is None

    def test_file_organizer_dry_run_and_non_overwriting_execution(self, tmp_path):
        from backend.automation.file_organizer import FileOrganizer
        from backend.agent.tools import desktop_agent
        from backend.database.db_manager import db

        # Protected paths must be rejected
        for bad_path in ("C:\\Windows", str(Path.home()), str(Path(__file__).resolve().parents[1])):
            res = FileOrganizer.preview_plan(bad_path)
            assert res["ok"] is False

        work_dir = tmp_path / "MyDownloadsTest"
        work_dir.mkdir()
        (work_dir / "notes.txt").write_text("hello", encoding="utf-8")
        (work_dir / "photo.png").write_bytes(b"png")
        (work_dir / "sub").mkdir()
        (work_dir / "sub" / "nested.txt").write_text("stay untouched", encoding="utf-8")

        # Duplicate target pre-existing in Documents subfolder should not be overwritten
        docs_dir = work_dir / "Documents"
        docs_dir.mkdir()
        (docs_dir / "notes.txt").write_text("existing file content", encoding="utf-8")

        prop = desktop_agent.plan_deterministic(f"organize folder {work_dir}")
        assert prop is not None
        assert prop.requires_confirmation is True
        assert "2 file(s)" in prop.confirm_message

        out = desktop_agent.execute_proposal(prop)
        assert "Organized 2 file(s)" in out
        assert (docs_dir / "notes.txt").read_text(encoding="utf-8") == "existing file content"
        assert (docs_dir / "notes (1).txt").read_text(encoding="utf-8") == "hello"
        assert (work_dir / "Images" / "photo.png").exists()
        assert (work_dir / "sub" / "nested.txt").exists()
        assert any(l["tool_name"] == "organize_folder" and l["status"] == "executed" for l in db.get_action_logs())

    def test_task_completion_confirmation_and_external_url_policy(self, monkeypatch):
        from backend.agent.tools import desktop_agent
        from backend.database.db_manager import db
        import backend.automation.browser_control as bc

        tid = db.create_task("Write release notes", "", "high", "")
        p_done = desktop_agent.plan_deterministic("complete task Write release notes")
        assert p_done is not None and not p_done.requires_confirmation
        res = desktop_agent.execute_proposal(p_done)
        assert "completed" in res.lower()
        assert db.get_tasks(completed=True)[0]["id"] == tid

        # Deleting task requires confirmation
        p_del = desktop_agent.plan_deterministic(f"delete task #{tid}")
        assert p_del is not None and p_del.requires_confirmation is True

        # Non-allowlisted external domain requires confirmation
        p_ext = desktop_agent.plan_deterministic("open website https://example.org/docs")
        assert p_ext is not None and p_ext.requires_confirmation is True
        opened = []
        monkeypatch.setattr(bc.webbrowser, "open", lambda u: opened.append(u) or True)
        desktop_agent.execute_proposal(p_ext)
        assert opened == ["https://example.org/docs"]

        # Localhost/file scheme blocked cleanly
        p_local = desktop_agent.plan_deterministic("open website http://127.0.0.1:8080/admin")
        assert p_local.direct_response and "Blocked" in p_local.direct_response


class TestMultimodalPipeline:
    def test_image_resize_docx_txt_and_pdf_extraction(self, tmp_path):
        from backend.multimodal.processor import multimodal_processor

        # 1. Image inspection & downscaling
        img_path = tmp_path / "large.png"
        Image.new("RGB", (2400, 1200), color=(40, 120, 220)).save(img_path, format="PNG")
        img_res = multimodal_processor.inspect_file(str(img_path))
        assert img_res["ok"] is True
        assert img_res["kind"] == "image"
        assert img_res["preview_data_url"].startswith("data:image/jpeg;base64,")
        assert len(img_res["base64"]) > 100

        # 2. TXT extraction & factual grounding prompt
        txt_path = tmp_path / "spec.txt"
        txt_path.write_text("VYOM Milestone 4 uses DPAPI encryption.", encoding="utf-8")
        prompt, imgs, errs = multimodal_processor.prepare_for_prompt(
            [{"path": str(txt_path)}, {"path": str(img_path)}],
            "Summarize key security facts and inspect the image.",
        )
        assert errs == []
        assert len(imgs) == 1
        assert "VYOM Milestone 4 uses DPAPI encryption." in prompt
        assert "explicitly separate facts found in the document" in prompt

        # 3. DOCX XML extraction
        docx_path = tmp_path / "notes.docx"
        xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:body><w:p><w:r><w:t>Hello from DOCX report</w:t></w:r></w:p></w:body></w:document>"
        )
        with zipfile.ZipFile(docx_path, "w") as zf:
            zf.writestr("word/document.xml", xml)
        docx_res = multimodal_processor.inspect_file(str(docx_path))
        assert docx_res["ok"] is True
        assert "Hello from DOCX report" in docx_res["extracted_text"]

        # 4. Native PySide6 QPdfDocument extraction (headless-safe ASCII PDF)
        pdf_path = tmp_path / "vyom_test.pdf"
        _write_minimal_pdf(pdf_path, "Quarterly Budget Total: 42000")
        pdf_res = multimodal_processor.inspect_file(str(pdf_path))
        assert pdf_res["ok"] is True
        assert "[Page 1]" in pdf_res["extracted_text"]
        assert "42000" in pdf_res["extracted_text"]

        # 5. Unsupported format error
        bad_path = tmp_path / "archive.bin"
        bad_path.write_bytes(b"\x00\x01\x02")
        bad_res = multimodal_processor.inspect_file(str(bad_path))
        assert bad_res["ok"] is False
        assert "Unsupported" in bad_res["error"]

    def test_honest_vision_routing_and_text_only_disclosure(self, tmp_path, monkeypatch):
        from backend.ai.providers.provider_manager import ProviderManager
        from backend.ai.providers.groq_provider import GroqProvider
        from backend.ai.providers.ollama_provider import OllamaProvider
        from backend.security.credential_store import CredentialStore
        from backend.multimodal.processor import multimodal_processor
        from backend.database.db_manager import db

        assert GroqProvider().supports_vision("llama-3.3-70b-versatile") is False
        assert OllamaProvider.supports_vision_model("qwen2.5:1.5b") is False
        assert OllamaProvider.supports_vision_model("llama3.2-vision") is True

        img_path = tmp_path / "sample.png"
        Image.new("RGB", (64, 64), color=(10, 20, 30)).save(img_path, format="PNG")
        img_meta = multimodal_processor.inspect_file(str(img_path))

        # When only text-only Groq is configured, refuse honestly without pretending vision works
        CredentialStore.set_secret("GROQ_API_KEY", "gsk_fake_groq_only_123456")
        pm = ProviderManager()
        monkeypatch.setattr(pm.get_provider("ollama"), "is_running", lambda: False)
        resp, pid, _, _ = pm.chat("What is in this photo?", attachments=[img_meta])
        assert pid == "none"
        assert "text-only" in resp.lower()

        # When Gemini is also configured, skip text-only Groq primary and route image to Gemini
        CredentialStore.set_secret("GEMINI_API_KEY", "AIzaFakeGeminiVision123456")
        pm2 = ProviderManager()
        gemini = pm2.get_provider("gemini")
        seen = {}
        def fake_gemini_chat(**kw):
            seen["atts"] = kw.get("attachments")
            return "Blue square image."
        monkeypatch.setattr(gemini, "chat", fake_gemini_chat)
        monkeypatch.setattr(pm2.get_provider("ollama"), "is_running", lambda: False)
        db.set_setting("ai_preferred_provider", "groq")

        resp2, pid2, _, notice2 = pm2.chat("Describe this image", attachments=[img_meta])
        assert pid2 == "gemini"
        assert len(seen["atts"]) == 1
        assert "Blue square image." in resp2
        assert "text-only" in (notice2 or "")

    def test_cloud_file_upload_confirmation_gate(self, tmp_path, monkeypatch):
        from backend.core.assistant import VYOMAssistant
        from backend.security.credential_store import CredentialStore
        from backend.database.db_manager import db

        CredentialStore.set_secret("GEMINI_API_KEY", "AIzaFakeCloudConsentKey12345")
        db.set_setting("confirm_cloud_file_upload", "true")
        doc = tmp_path / "readme.txt"
        doc.write_text("Project Alpha milestone.", encoding="utf-8")

        asst = VYOMAssistant()
        prompts = []
        responses = []
        asst.confirmation_requested.connect(
            lambda aid, title, msg: prompts.append((aid, title, msg)),
            Qt.ConnectionType.DirectConnection,
        )
        asst.response_ready.connect(
            lambda r: responses.append(r),
            Qt.ConnectionType.DirectConnection,
        )
        asst._lazy_init()
        monkeypatch.setattr(asst._provider_manager.get_provider("ollama"), "is_running", lambda: False)
        monkeypatch.setattr(asst._provider_manager, "chat", lambda **kw: ("Summary done.", "gemini", "gemini-2.5-flash", None))

        asst.process_multimodal_input("Summarize this", [{"path": str(doc), "name": "readme.txt", "kind": "document"}], cloud_confirmed=False)
        deadline = time.time() + 4.0
        while not prompts and time.time() < deadline:
            time.sleep(0.02)

        assert len(prompts) == 1
        assert "Confirm External File Upload" in prompts[0][1]
        assert "readme.txt" in prompts[0][2]

        # Approve upload -> AI proceeds cleanly
        asst.resolve_confirmation(prompts[0][0], True)
        deadline = time.time() + 4.0
        while not responses and time.time() < deadline:
            time.sleep(0.02)
        assert any("Summary done." in r for r in responses)
        asst.shutdown()


class TestVoiceBargeInAndRecovery:
    def test_barge_in_and_continuous_voice_followup_toggle(self, monkeypatch):
        from backend.core.assistant import VYOMAssistant, AssistantState
        from backend.bridge import VYOMBridge
        from backend.database.db_manager import db

        asst = VYOMAssistant()
        bridge = VYOMBridge(asst)

        stopped_speech = []
        monkeypatch.setattr(asst, "stop_speaking", lambda: (stopped_speech.append(True), asst.set_state(AssistantState.IDLE)))
        monkeypatch.setattr(bridge, "_listen_once", lambda: None)

        asst.set_state(AssistantState.SPEAKING)
        bridge.activateMicrophone()
        assert stopped_speech == [True]
        bridge._listening = False

        # Continuous voice mode follow-up fires only when enabled and not stopped
        followups = []
        asst.followup_listen_requested.connect(lambda: followups.append(True), Qt.ConnectionType.DirectConnection)
        db.set_setting("continuous_voice_mode", "true")
        asst._allow_followup_after_tts = True
        asst._state = AssistantState.SPEAKING
        asst._on_tts_finished()
        assert len(followups) == 1

        # Turning setting off suppresses follow-up
        db.set_setting("continuous_voice_mode", "false")
        asst._allow_followup_after_tts = True
        asst._state = AssistantState.SPEAKING
        asst._on_tts_finished()
        assert len(followups) == 1

        bridge.shutdown()
        asst.shutdown()
