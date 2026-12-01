"""
VYOM Tests – Multi-Provider AI Manager & DPAPI Credential Store (Mocked).
"""
import json
import sys
import os
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))


@pytest.fixture(autouse=True)
def temp_db(monkeypatch, tmp_path):
    import backend.database.db_manager as dm
    monkeypatch.setattr(dm, "DB_PATH", tmp_path / "test_providers.db")
    dm.DatabaseManager._instance = None
    dm.db._initialize_schema()
    for env_k in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY", "OPENWEATHER_API_KEY"):
        monkeypatch.delenv(env_k, raising=False)
    yield
    dm.DatabaseManager._instance = None


class TestCredentialStore:
    def test_dpapi_encrypt_mask_and_clear(self):
        from backend.database.db_manager import db
        from backend.security.credential_store import CredentialStore, mask_secret

        CredentialStore.set_secret("GEMINI_API_KEY", "AIzaSyTestSecretKey987654")
        raw_stored = db.get_setting("GEMINI_API_KEY")
        assert raw_stored is not None
        assert "AIzaSyTestSecretKey987654" not in raw_stored
        assert raw_stored.startswith(("dpapi:", "b64:"))

        val, source = CredentialStore.get_secret("GEMINI_API_KEY")
        assert val == "AIzaSyTestSecretKey987654"
        assert source == "saved"
        assert mask_secret(val) == "AIza••••7654"

        CredentialStore.clear_secret("GEMINI_API_KEY")
        val2, source2 = CredentialStore.get_secret("GEMINI_API_KEY")
        assert val2 == ""
        assert source2 == "none"

    def test_placeholder_never_saved(self):
        from backend.security.credential_store import CredentialStore
        CredentialStore.set_secret("GROQ_API_KEY", "your_groq_api_key_here")
        val, source = CredentialStore.get_secret("GROQ_API_KEY")
        assert val == ""
        assert source == "none"


class TestProviderManagerMocked:
    def test_no_provider_configured_graceful_message(self):
        from backend.ai.providers.provider_manager import ProviderManager
        pm = ProviderManager()
        resp, pid, model, notice = pm.chat("Hello")
        assert pid == "none"
        assert "No AI provider is configured" in resp

    def test_priority_fallback_gemini_quota_to_groq(self, monkeypatch):
        from backend.ai.providers.provider_manager import ProviderManager
        from backend.ai.providers.base import ProviderError
        from backend.security.credential_store import CredentialStore

        CredentialStore.set_secret("GEMINI_API_KEY", "AIzaFakeGemini123456")
        CredentialStore.set_secret("GROQ_API_KEY", "gsk_FakeGroq12345678")

        pm = ProviderManager()
        monkeypatch.setattr(
            pm.get_provider("gemini"),
            "chat",
            lambda **kw: (_ for _ in ()).throw(ProviderError("Quota exceeded", kind="quota", retryable=True)),
        )
        monkeypatch.setattr(
            pm.get_provider("groq"),
            "chat",
            lambda **kw: "Response from Groq fallback.",
        )

        resp, pid, model, notice = pm.chat("Explain gravity")
        assert pid == "groq"
        assert resp == "Response from Groq fallback."
        assert notice is not None and "Groq" in notice

    def test_ollama_privacy_guard_blocks_silent_cloud_fallback(self, monkeypatch):
        from backend.database.db_manager import db
        from backend.ai.providers.provider_manager import ProviderManager
        from backend.security.credential_store import CredentialStore

        db.set_setting("ai_preferred_provider", "ollama")
        db.set_setting("ai_allow_cloud_fallback", "false")
        CredentialStore.set_secret("GEMINI_API_KEY", "AIzaFakeCloudKey9999")

        pm = ProviderManager()
        ollama = pm.get_provider("ollama")
        monkeypatch.setattr(ollama, "is_running", lambda: False)

        called_gemini = []
        monkeypatch.setattr(pm.get_provider("gemini"), "chat", lambda **kw: called_gemini.append(True) or "cloud")

        resp, pid, _, _ = pm.chat("Private question")
        assert pid == "none"
        assert called_gemini == []
        assert "Ollama" in resp

    def test_ollama_local_chat_mocked(self, monkeypatch):
        from backend.database.db_manager import db
        from backend.ai.providers.provider_manager import ProviderManager

        db.set_setting("ai_preferred_provider", "ollama")
        pm = ProviderManager()
        ollama = pm.get_provider("ollama")
        monkeypatch.setattr(ollama, "is_running", lambda: True)
        monkeypatch.setattr(ollama, "list_installed_model_names", lambda: ["qwen2.5:1.5b"])

        class FakeResp:
            status_code = 200
            def json(self):
                return {"message": {"content": "Offline Ollama reply"}}
            def close(self):
                pass

        monkeypatch.setattr("requests.post", lambda *a, **kw: FakeResp())
        resp, pid, model, _ = pm.chat("Hi offline")
        assert pid == "ollama"
        assert model == "qwen2.5:1.5b"
        assert resp == "Offline Ollama reply"

    def test_openrouter_free_model_detection(self):
        from backend.ai.providers.openrouter_provider import OpenRouterProvider
        assert OpenRouterProvider.is_model_free("meta-llama/llama-3.3-70b-instruct:free") is True
        assert OpenRouterProvider.is_model_free("vendor/model", {"prompt": "0", "completion": "0"}) is True
        assert OpenRouterProvider.is_model_free("openai/gpt-4o", {"prompt": "0.005", "completion": "0.015"}) is False

    def test_summaries_never_leak_plaintext_keys(self):
        from backend.ai.providers.provider_manager import ProviderManager
        from backend.security.credential_store import CredentialStore

        secret = "AIzaSyVerySecretPlaintext12345"
        CredentialStore.set_secret("GEMINI_API_KEY", secret)
        pm = ProviderManager()
        summaries_raw = json.dumps(pm.get_provider_summaries(), ensure_ascii=False)
        assert secret not in summaries_raw
        assert "AIza••••2345" in summaries_raw

    def test_timeouts_invalid_keys_and_midstream_sse_error_fallback(self, monkeypatch):
        import requests as req
        from backend.database.db_manager import db
        from backend.ai.providers.provider_manager import ProviderManager
        from backend.ai.providers.base import ProviderError
        from backend.security.credential_store import CredentialStore

        CredentialStore.set_secret("OPENROUTER_API_KEY", "sk-or-v1-test1234567890")
        CredentialStore.set_secret("GROQ_API_KEY", "gsk_testvalid9876543210")
        db.set_setting("ai_preferred_provider", "openrouter")

        pm = ProviderManager()
        monkeypatch.setattr(pm.get_provider("ollama"), "is_running", lambda: False)

        # 1. Timeout handling in OpenRouter & Gemini
        def fake_post_timeout(*a, **kw):
            raise req.exceptions.Timeout("Read timed out")

        monkeypatch.setattr("requests.post", fake_post_timeout)
        with pytest.raises(ProviderError) as exc_info:
            pm.get_provider("openrouter").chat("Hi", [], "sys")
        assert exc_info.value.kind == "network"
        assert exc_info.value.retryable is True

        # Gemini bare TimeoutError
        gemini = pm.get_provider("gemini")
        pe = gemini._classify_exception(TimeoutError())
        assert pe.kind == "network"
        assert pe.retryable is True

        # 2. Invalid key (401) in Groq raises auth ProviderError
        class Fake401:
            status_code = 401
            headers = {}
            text = "Invalid API key"
            def json(self): return {"error": {"message": "Invalid API Key"}}
            def close(self): pass

        monkeypatch.setattr("requests.post", lambda *a, **kw: Fake401())
        with pytest.raises(ProviderError) as auth_exc:
            pm.get_provider("groq").chat("Hi", [], "sys")
        assert auth_exc.value.kind == "auth"
        assert auth_exc.value.retryable is False

        # 3. Mid-stream SSE 429 error on OpenRouter falls back cleanly to Groq
        class FakeSSEStreamErr:
            status_code = 200
            headers = {}
            def iter_lines(self, decode_unicode=True):
                yield 'data: {"error": {"message": "Rate limit exceeded", "code": 429}}'
            def close(self): pass

        class FakeGroqOK:
            status_code = 200
            headers = {}
            def iter_lines(self, decode_unicode=True):
                yield 'data: {"choices":[{"delta":{"content":"Groq fallback ok"}}]}'
                yield 'data: [DONE]'
            def close(self): pass

        def route_post(url, *a, **kw):
            if "openrouter.ai" in url:
                return FakeSSEStreamErr()
            return FakeGroqOK()

        monkeypatch.setattr("requests.post", route_post)
        chunks = []
        resp, pid, _, notice = pm.chat("Test fallback", stream_callback=chunks.append)
        assert pid == "groq"
        assert resp == "Groq fallback ok"
        assert chunks == ["Groq fallback ok"]
        assert "Groq" in (notice or "")

    def test_live_provider_and_model_switching_without_restart(self, monkeypatch):
        from PySide6.QtCore import Qt
        from backend.core.assistant import VYOMAssistant
        from backend.bridge import VYOMBridge
        from backend.security.credential_store import CredentialStore

        CredentialStore.set_secret("GEMINI_API_KEY", "AIzaFakeSwitchGemini12345")
        CredentialStore.set_secret("GROQ_API_KEY", "gsk_FakeSwitchGroq123456")

        asst = VYOMAssistant()
        bridge = VYOMBridge(asst)
        asst._lazy_init()
        pm = asst.get_provider_manager()
        monkeypatch.setattr(pm.get_provider("ollama"), "is_running", lambda: False)

        seen_calls = []
        monkeypatch.setattr(pm.get_provider("gemini"), "chat", lambda **kw: seen_calls.append(("gemini", kw.get("model"))) or "Reply from Gemini")
        monkeypatch.setattr(pm.get_provider("groq"), "chat", lambda **kw: seen_calls.append(("groq", kw.get("model"))) or "Reply from Groq")

        provider_labels = []
        responses = []
        asst.provider_changed.connect(lambda l: provider_labels.append(l), Qt.ConnectionType.DirectConnection)
        bridge.assistantResponse.connect(lambda r: responses.append(r), Qt.ConnectionType.DirectConnection)

        # Turn 1 on Gemini
        resp1, pid1, _, _ = pm.chat("Hello 1")
        assert pid1 == "gemini"
        assert "Google Gemini" in pm.active_label

        # Live switch via bridge to Groq + custom model WITHOUT restart
        bridge.saveProviderConfig(json.dumps({
            "provider_id": "groq",
            "model": "llama-3.1-8b-instant",
            "set_preferred": True,
        }))
        assert "Groq" in pm.active_label
        assert "llama-3.1-8b-instant" in pm.active_label
        assert any("Groq (llama-3.1-8b-instant)" in l for l in provider_labels)

        # Turn 2 through full Assistant/Bridge chat path uses newly switched provider & model cleanly
        with asst._lock:
            out2 = asst._call_ai("Hello 2")
        assert out2 == "Reply from Groq"
        assert seen_calls[-1] == ("groq", "llama-3.1-8b-instant")

        # Clearing Groq key switches cleanly to remaining configured provider without stale cache
        bridge.clearProviderSecret("groq")
        assert "Google Gemini" in pm.active_label

        bridge.shutdown()
        asst.shutdown()

    def test_openrouter_test_connection_validates_auth_key(self, monkeypatch):
        from backend.ai.providers.openrouter_provider import OpenRouterProvider
        from backend.security.credential_store import CredentialStore

        CredentialStore.set_secret("OPENROUTER_API_KEY", "sk-or-v1-invalidkeyprobe123")
        orp = OpenRouterProvider()

        class FakeAuth401:
            status_code = 401
            headers = {}
            text = '{"error":{"message":"User not found.","code":401}}'
            def json(self): return {"error": {"message": "User not found.", "code": 401}}
            def close(self): pass

        class FakeModelsPublic200:
            status_code = 200
            headers = {}
            def json(self): return {"data": [{"id": "meta-llama/llama-3.3-70b-instruct:free"}]}
            def close(self): pass

        def fake_get(url, *a, **kw):
            if "/auth/key" in url:
                return FakeAuth401()
            return FakeModelsPublic200()

        monkeypatch.setattr("requests.get", fake_get)
        res = orp.test_connection()
        assert res["ok"] is False
        assert res["status"] == "auth"
        assert "authentication failed" in res["message"].lower()
