"""
VYOM Groq Cloud Provider (OpenAI-compatible REST API).
"""
import os
import threading
from typing import Callable, Dict, List, Optional
import requests

from backend.ai.providers.base import (
    AIProvider,
    ModelOption,
    ProviderError,
    build_openai_user_content,
    classify_http_error,
    stream_openai_compatible_chat,
)
from backend.security.credential_store import CredentialStore


DEFAULT_GROQ_MODELS = [
    ModelOption("llama-3.3-70b-versatile", "Llama 3.3 70B Versatile", True, "Strong general model on Groq free tier (rate-limited)."),
    ModelOption("llama-3.1-8b-instant", "Llama 3.1 8B Instant", True, "Ultra-fast low-latency model."),
    ModelOption("gemma2-9b-it", "Gemma 2 9B IT", True, "Compact reasoning model."),
]


class GroqProvider(AIProvider):
    id = "groq"
    name = "Groq"
    is_local = False
    default_model = "llama-3.3-70b-versatile"
    docs_url = "https://console.groq.com/docs"
    BASE_URL = "https://api.groq.com/openai/v1"

    def _get_api_key(self) -> str:
        key, _ = CredentialStore.get_secret("GROQ_API_KEY", env_var="GROQ_API_KEY")
        return key

    def is_configured(self) -> bool:
        return bool(self._get_api_key())

    def get_model(self) -> str:
        from backend.database.db_manager import db
        saved = (db.get_setting("GROQ_MODEL") or "").strip()
        env_m = os.getenv("GROQ_MODEL", "").strip()
        return saved or env_m or self.default_model

    def supports_vision(self, model: Optional[str] = None) -> bool:
        low = (model or self.get_model()).lower()
        return any(k in low for k in ("vision", "llama-4-scout", "llama-4-maverick"))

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
            raise ProviderError("Groq API key is not configured.", kind="auth")

        target_model = model or self.get_model()
        images = [a for a in (attachments or []) if a.get("kind") == "image" and a.get("base64")]
        if images and not self.supports_vision(target_model):
            raise ProviderError(
                f"Groq model '{target_model}' is text-only and does not support image analysis.",
                kind="model",
                retryable=False,
            )

        msgs: List[Dict] = [{"role": "system", "content": system_prompt}]
        if history:
            for item in history[-10:]:
                role = "user" if item.get("role") == "user" else "assistant"
                msgs.append({"role": role, "content": item.get("content", "")})
        msgs.append({"role": "user", "content": build_openai_user_content(message, attachments)})

        return stream_openai_compatible_chat(
            url=f"{self.BASE_URL}/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            model=target_model,
            messages=msgs,
            provider_name=self.name,
            stream_callback=stream_callback,
            cancel_event=cancel_event,
        )

    def list_models(self) -> List[ModelOption]:
        api_key = self._get_api_key()
        if not api_key:
            return list(DEFAULT_GROQ_MODELS)
        try:
            resp = requests.get(
                f"{self.BASE_URL}/models",
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=8,
            )
            if resp.status_code >= 400:
                return list(DEFAULT_GROQ_MODELS)
            items = resp.json().get("data") or []
            out: List[ModelOption] = []
            for item in items:
                mid = item.get("id", "")
                if mid and "whisper" not in mid.lower() and "tts" not in mid.lower():
                    out.append(ModelOption(mid, mid, True, "Discovered from Groq /models"))
            return out or list(DEFAULT_GROQ_MODELS)
        except Exception:
            return list(DEFAULT_GROQ_MODELS)

    def test_connection(self) -> dict:
        api_key = self._get_api_key()
        if not api_key:
            return {"ok": False, "status": "unconfigured", "message": "Groq API key not configured."}
        try:
            resp = requests.get(
                f"{self.BASE_URL}/models",
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=8,
            )
            if resp.status_code >= 400:
                pe = classify_http_error(resp, self.name)
                return {"ok": False, "status": pe.kind, "message": str(pe)}
            count = len(resp.json().get("data") or [])
            return {"ok": True, "status": "connected", "message": f"Connected to Groq ({count} models available).", "models_count": count}
        except requests.exceptions.RequestException as e:
            return {"ok": False, "status": "network", "message": f"Network error reaching Groq: {e}"}

    def get_free_tier_info(self) -> dict:
        return {
            "has_free_tier": True,
            "summary": "Groq provides a free tier with strict tokens-per-minute and requests-per-day limits.",
            "pricing_url": "https://console.groq.com/docs/rate-limits",
        }
