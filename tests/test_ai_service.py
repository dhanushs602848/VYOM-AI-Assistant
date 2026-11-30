"""
VYOM Tests – AI service (mocked)
"""
import pytest
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))


class TestGeminiServiceNoKey:
    def test_no_key_returns_guidance(self):
        """When no API key is configured, service should return helpful message."""
        import importlib, backend.ai.gemini_service as gsvc
        # Reload to clear any cached state
        gsvc.GEMINI_AVAILABLE = False  # simulate SDK not available
        svc = gsvc.GeminiService.__new__(gsvc.GeminiService)
        svc._api_key = ''
        svc._model_name = 'gemini-1.5-flash'
        svc._model = None
        svc._chat_session = None
        svc._initialized = False
        response = svc.chat("Hello")
        assert 'API key' in response or 'unavailable' in response.lower() or 'Gemini' in response

    def test_placeholder_key(self, monkeypatch):
        """Placeholder key should not initialize."""
        monkeypatch.setenv('GEMINI_API_KEY', 'your_gemini_api_key_here')
        from backend.ai.gemini_service import GeminiService
        svc = GeminiService.__new__(GeminiService)
        svc._api_key = 'your_gemini_api_key_here'
        svc._initialized = False
        svc._model = None
        svc._chat_session = None
        svc._model_name = 'gemini-1.5-flash'
        response = svc.chat("test")
        assert 'API key' in response or 'configured' in response.lower() or 'unavailable' in response.lower()

    def test_db_settings_override_placeholder_and_reconfigure(self, monkeypatch, tmp_path):
        """DB-stored GEMINI_API_KEY and GEMINI_MODEL should be honored and reconfigurable."""
        import backend.database.db_manager as dm
        monkeypatch.setattr(dm, 'DB_PATH', tmp_path / 'ai_test.db')
        dm.DatabaseManager._instance = None
        dm.db._initialize_schema()
        monkeypatch.setenv('GEMINI_API_KEY', 'your_gemini_api_key_here')
        dm.db.set_setting('GEMINI_API_KEY', 'AIzaTestSavedKey123456')
        dm.db.set_setting('GEMINI_MODEL', 'gemini-2.0-flash')

        from backend.ai.gemini_service import GeminiService
        svc = GeminiService()
        assert svc.is_ready is True
        assert svc._model_name == 'gemini-2.0-flash'

        svc.reconfigure(api_key='', model='gemini-1.5-pro')
        assert svc.is_ready is False
        assert svc._model_name == 'gemini-1.5-pro'

    def test_offline_getaddrinfo_graceful_message(self, monkeypatch, tmp_path):
        """DNS/network errors like getaddrinfo failed should return a clean offline message."""
        import backend.database.db_manager as dm
        monkeypatch.setattr(dm, 'DB_PATH', tmp_path / 'ai_offline.db')
        dm.DatabaseManager._instance = None
        dm.db._initialize_schema()
        monkeypatch.setenv('GEMINI_API_KEY', 'AIzaFakeKey123456')

        from backend.ai.gemini_service import GeminiService
        svc = GeminiService()
        assert svc.is_ready is True
        if svc._client is not None:
            def raise_dns(*args, **kwargs):
                raise RuntimeError("[Errno 11001] getaddrinfo failed")
            monkeypatch.setattr(svc._client.models, 'generate_content', raise_dns)
            resp = svc.chat("What is gravity?")
            assert 'offline' in resp.lower()


class TestAIPrompts:
    def test_system_prompt_is_string(self):
        from backend.ai.prompts import SYSTEM_PROMPT
        assert isinstance(SYSTEM_PROMPT, str)
        assert len(SYSTEM_PROMPT) > 100

    def test_system_prompt_contains_vyom(self):
        from backend.ai.prompts import SYSTEM_PROMPT
        assert 'VYOM' in SYSTEM_PROMPT

    def test_system_prompt_identifies_as_vyom(self):
        from backend.ai.prompts import SYSTEM_PROMPT
        # Should identify itself as VYOM, not expose as Bard/ChatGPT/etc.
        # The prompt may MENTION Bard/Gemini in context of "do not identify as"
        # What matters is the IDENTITY instruction says VYOM
        assert 'You are VYOM' in SYSTEM_PROMPT
        assert 'Do NOT identify as' in SYSTEM_PROMPT or 'do not identify' in SYSTEM_PROMPT.lower()
