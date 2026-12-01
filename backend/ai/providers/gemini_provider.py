"""
VYOM Google Gemini Provider (official google-genai SDK).
"""
import base64
import threading
import warnings
from typing import Callable, Dict, List, Optional

from backend.ai.providers.base import AIProvider, ModelOption, ProviderError
from backend.security.credential_store import CredentialStore

warnings.filterwarnings("ignore", category=FutureWarning, module="google.generativeai")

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


DEFAULT_GEMINI_MODELS = [
    ModelOption("gemini-2.5-flash", "Gemini 2.5 Flash (Recommended)", True, "Balanced Flash model; free tier subject to RPM/RPD limits."),
    ModelOption("gemini-2.5-flash-lite", "Gemini 2.5 Flash-Lite", True, "Lightweight fast Flash model."),
    ModelOption("gemini-2.0-flash", "Gemini 2.0 Flash", True, "Previous-generation Flash model."),
    ModelOption("gemini-2.5-pro", "Gemini 2.5 Pro", True, "Higher-reasoning model with stricter free-tier limits."),
]


class GeminiProvider(AIProvider):
    id = "gemini"
    name = "Google Gemini"
    is_local = False
    default_model = "gemini-2.5-flash"
    docs_url = "https://ai.google.dev/gemini-api/docs"

    def _get_api_key(self) -> str:
        key, _ = CredentialStore.get_secret("GEMINI_API_KEY", env_var="GEMINI_API_KEY")
        return key

    def is_configured(self) -> bool:
        return bool((GENAI_MODERN or GENAI_LEGACY) and self._get_api_key())

    def get_model(self) -> str:
        from backend.database.db_manager import db
        import os
        saved = (db.get_setting("GEMINI_MODEL") or "").strip()
        env_m = os.getenv("GEMINI_MODEL", "").strip()
        return saved or env_m or self.default_model

    def _classify_exception(self, exc: Exception) -> ProviderError:
        err = str(exc)
        low = err.lower()
        cls_low = type(exc).__name__.lower()
        if any(k in low for k in ("api_key_invalid", "api key not valid", "invalid api key", "permission_denied", "401", "403")):
            return ProviderError("Invalid Gemini API key or permission denied.", kind="auth", retryable=False)
        if any(k in low for k in ("quota", "resource_exhausted", "429", "rate limit")):
            return ProviderError("Gemini API quota or rate limit exceeded.", kind="quota", retryable=True)
        if any(k in low for k in ("not found", "404", "not supported for generatecontent")):
            return ProviderError(f"Selected Gemini model is unavailable: {err}", kind="model", retryable=False)
        if isinstance(exc, TimeoutError) or any(k in cls_low for k in ("timeout", "connect")) or any(
            k in low for k in ("getaddrinfo", "nameresolutionerror", "connecterror", "gaierror", "timeout", "timed out", "network", "connection", "unreachable", "socket")
        ):
            return ProviderError("Network error or timeout reaching Google Gemini API.", kind="network", retryable=True)
        return ProviderError(f"Gemini error: {err}", kind="unknown", retryable=False)

    def _build_native_contents(self, message: str, history: Optional[List[Dict]], images: Optional[List[Dict]] = None):
        contents = []
        if history:
            for item in history[-10:]:
                role = "user" if item.get("role") == "user" else "model"
                txt = str(item.get("content") or "").strip()
                if txt:
                    contents.append(types.Content(role=role, parts=[types.Part.from_text(text=txt)]))
        user_parts = []
        for img in (images or []):
            raw_bytes = base64.b64decode(img["base64"])
            user_parts.append(types.Part.from_bytes(data=raw_bytes, mime_type=img.get("mime_type", "image/jpeg")))
        user_parts.append(types.Part.from_text(text=message))
        contents.append(types.Content(role="user", parts=user_parts))
        return contents

    def _build_contents(self, message: str, history: Optional[List[Dict]]) -> List[str]:
        contents: List[str] = []
        if history:
            for item in history[-10:]:
                role = "user" if item.get("role") == "user" else "model"
                contents.append(f"{role}: {item.get('content', '')}")
        contents.append(f"user: {message}")
        return contents

    def supports_vision(self, model: Optional[str] = None) -> bool:
        target = (model or self.get_model()).lower()
        return bool(GENAI_MODERN and "gemini" in target)

    def chat(
        self,
        message: str,
        history: Optional[List[Dict]],
        system_prompt: str,
        model: Optional[str] = None,
        stream_callback: Optional[Callable[[str], None]] = None,
        cancel_event: Optional[threading.Event] = None,
        attachments: Optional[List[Dict]] = None,
    ) -> str:
        api_key = self._get_api_key()
        if not api_key:
            raise ProviderError("Gemini API key is not configured.", kind="auth")
        if not (GENAI_MODERN or GENAI_LEGACY):
            raise ProviderError("Google Gen AI SDK is not installed.", kind="unavailable")

        target_model = model or self.get_model()
        images = [a for a in (attachments or []) if a.get("kind") == "image" and a.get("base64")]

        if images and not GENAI_MODERN:
            raise ProviderError("Image understanding requires the modern google-genai SDK.", kind="model")

        try:
            if GENAI_MODERN:
                client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=30000))
                cfg = types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    temperature=0.75,
                    max_output_tokens=2048,
                )
                contents_payload = self._build_native_contents(message, history, images=images)

                if stream_callback:
                    parts: List[str] = []
                    for chunk in client.models.generate_content_stream(
                        model=target_model,
                        contents=contents_payload,
                        config=cfg,
                    ):
                        if cancel_event and cancel_event.is_set():
                            break
                        txt = getattr(chunk, "text", None) or ""
                        if txt:
                            parts.append(txt)
                            stream_callback(txt)
                    return "".join(parts) or "I received an empty response."
                resp = client.models.generate_content(
                    model=target_model,
                    contents=contents_payload,
                    config=cfg,
                )
                return getattr(resp, "text", None) or "I received an empty response."

            # Legacy fallback
            prompt_text = "\n".join(self._build_contents(message, history))
            genai_legacy.configure(api_key=api_key)
            gm = genai_legacy.GenerativeModel(model_name=target_model, system_instruction=system_prompt)
            resp = gm.generate_content(prompt_text)
            return getattr(resp, "text", None) or "I received an empty response."
        except ProviderError:
            raise
        except Exception as exc:
            raise self._classify_exception(exc) from exc

    def list_models(self) -> List[ModelOption]:
        api_key = self._get_api_key()
        if not api_key or not GENAI_MODERN:
            return list(DEFAULT_GEMINI_MODELS)
        try:
            client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=10000))
            discovered: List[ModelOption] = []
            for m in client.models.list():
                name = getattr(m, "name", "") or ""
                if name.startswith("models/"):
                    name = name[len("models/"):]
                actions = getattr(m, "supported_actions", None) or []
                if "gemini" in name.lower() and (not actions or "generateContent" in actions):
                    disp = getattr(m, "display_name", "") or name
                    discovered.append(ModelOption(name, disp, True, "Discovered from Gemini API"))
            return discovered or list(DEFAULT_GEMINI_MODELS)
        except Exception:
            return list(DEFAULT_GEMINI_MODELS)

    def test_connection(self) -> dict:
        api_key = self._get_api_key()
        if not api_key:
            return {"ok": False, "status": "unconfigured", "message": "Gemini API key not configured."}
        if not (GENAI_MODERN or GENAI_LEGACY):
            return {"ok": False, "status": "unavailable", "message": "No Gemini SDK installed."}
        try:
            if GENAI_MODERN:
                client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=10000))
                models = list(client.models.list())
                return {
                    "ok": True,
                    "status": "connected",
                    "message": f"Connected to Google Gemini ({len(models)} models visible).",
                    "models_count": len(models),
                }
            return {"ok": True, "status": "configured", "message": "Legacy Gemini SDK configured."}
        except Exception as exc:
            pe = self._classify_exception(exc)
            return {"ok": False, "status": pe.kind, "message": str(pe)}

    def get_free_tier_info(self) -> dict:
        return {
            "has_free_tier": True,
            "summary": "Google AI Studio offers a free tier with per-minute and daily rate limits; billing is separate if upgraded.",
            "pricing_url": "https://ai.google.dev/gemini-api/docs/pricing",
        }
