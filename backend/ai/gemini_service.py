"""
VYOM Gemini AI Service – Google Generative AI integration.
Supports both modern google-genai and legacy google-generativeai.
"""
import os
import warnings
from typing import List, Dict, Optional

# Suppress deprecation warnings if legacy is imported
warnings.filterwarnings('ignore', category=FutureWarning, module='google.generativeai')

GENAI_MODERN = False
GENAI_LEGACY = False

try:
    from google import genai
    from google.genai import types
    GENAI_MODERN = True
except ImportError:
    try:
        import google.generativeai as genai_legacy
        GENAI_LEGACY = True
    except ImportError:
        pass

from backend.ai.prompts import SYSTEM_PROMPT


class GeminiService:
    def __init__(self):
        self._api_key, self._model_name = self._load_config()
        self._client = None
        self._legacy_chat = None
        self._initialized = False
        self._init()

    @staticmethod
    def _load_config():
        from backend.database.db_manager import db
        db_key = (db.get_setting('GEMINI_API_KEY') or '').strip()
        env_key = os.getenv('GEMINI_API_KEY', '').strip()
        if db_key and db_key != 'your_gemini_api_key_here':
            api_key = db_key
        else:
            api_key = env_key

        db_model = (db.get_setting('GEMINI_MODEL') or '').strip()
        env_model = os.getenv('GEMINI_MODEL', 'gemini-1.5-flash').strip()
        model_name = db_model or env_model or 'gemini-1.5-flash'
        return api_key, model_name

    def _init(self):
        if not (GENAI_MODERN or GENAI_LEGACY):
            print("[AI] No Gemini SDK available.")
            return
        if not self._api_key or self._api_key == 'your_gemini_api_key_here':
            print("[AI] No valid Gemini API key. AI will operate in fallback mode.")
            return

        try:
            if GENAI_MODERN:
                self._client = genai.Client(api_key=self._api_key)
                self._initialized = True
                print(f"[AI] Gemini modern client initialized. Model: {self._model_name}")
            elif GENAI_LEGACY:
                import google.generativeai as gl
                gl.configure(api_key=self._api_key)
                model = gl.GenerativeModel(
                    model_name=self._model_name,
                    system_instruction=SYSTEM_PROMPT
                )
                self._legacy_chat = model.start_chat(history=[])
                self._initialized = True
                print(f"[AI] Gemini legacy client initialized. Model: {self._model_name}")
        except Exception as e:
            print(f"[AI] Gemini init error: {e}")

    def chat(self, message: str, history: List[Dict] = None) -> str:
        """
        Send a message and return the response text.
        """
        if not self._initialized:
            if not self._api_key or self._api_key == 'your_gemini_api_key_here':
                return (
                    "⚠️ **Gemini API key not configured.**\n\n"
                    "To enable AI conversations:\n"
                    "1. Get a free API key at [aistudio.google.com](https://aistudio.google.com)\n"
                    "2. Open **Settings → AI Configuration**\n"
                    "3. Enter your API key and click Save\n\n"
                    "In the meantime, I can still help with local commands like opening apps, "
                    "creating notes, managing tasks, and checking the time!"
                )
            return "AI service temporarily unavailable. Please try again."

        try:
            if GENAI_MODERN and self._client:
                # Build context
                contents = []
                if history:
                    for h in history[-8:]:
                        role = 'user' if h.get('role') == 'user' else 'model'
                        contents.append(f"{role}: {h.get('content', '')}")
                contents.append(f"user: {message}")
                full_prompt = "\n".join(contents)

                response = self._client.models.generate_content(
                    model=self._model_name,
                    contents=full_prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=SYSTEM_PROMPT,
                        temperature=0.8,
                        max_output_tokens=2048,
                    )
                )
                return response.text or "I received an empty response. Please try phrasing that differently."
            elif GENAI_LEGACY and self._legacy_chat:
                response = self._legacy_chat.send_message(message)
                return response.text or "I received an empty response. Please try phrasing that differently."
            else:
                return "AI engine not ready."
        except Exception as e:
            err = str(e)
            err_lower = err.lower()
            offline_markers = (
                'network', 'connection', 'getaddrinfo', 'nameresolutionerror',
                'connecterror', 'gaierror', 'timed out', 'timeout',
                'failed to establish', 'unreachable', 'dns', 'socket',
            )
            if 'quota' in err_lower or '429' in err:
                return "I've hit the API rate limit. Please wait a moment and try again."
            elif ('invalid' in err_lower and 'key' in err_lower) or 'api_key_invalid' in err_lower:
                return "Invalid API key. Please check your Gemini API key in Settings."
            elif any(m in err_lower for m in offline_markers):
                return (
                    "I'm currently offline and can't reach Gemini AI. "
                    "Please check your internet connection — local commands, notes, tasks, reminders, and calculator still work!"
                )
            else:
                return f"AI error: {err}"

    def reconfigure(self, api_key: str = None, model: str = None):
        """Update API key/model and reinitialize."""
        if api_key is not None:
            self._api_key = api_key.strip()
        if model:
            self._model_name = model.strip()
        self._client = None
        self._legacy_chat = None
        self._initialized = False
        self._init()

    def new_session(self):
        """Start a fresh chat session (clears context)."""
        if GENAI_LEGACY and self._legacy_chat:
            self._init()

    @property
    def is_ready(self) -> bool:
        return self._initialized

    @staticmethod
    def is_sdk_available() -> bool:
        return GENAI_MODERN or GENAI_LEGACY
