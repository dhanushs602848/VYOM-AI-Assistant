"""
VYOM OpenRouter Provider (OpenAI-compatible API + honest free model discovery).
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


DEFAULT_OPENROUTER_MODELS = [
    ModelOption("meta-llama/llama-3.3-70b-instruct:free", "Llama 3.3 70B Instruct (Free)", True, "Free-tier endpoint; subject to provider availability & limits."),
    ModelOption("google/gemma-3-27b-it:free", "Gemma 3 27B IT (Free)", True, "Free-tier endpoint; subject to provider availability & limits."),
    ModelOption("qwen/qwen-2.5-7b-instruct:free", "Qwen 2.5 7B Instruct (Free)", True, "Free-tier endpoint; subject to provider availability & limits."),
]


class OpenRouterProvider(AIProvider):
    id = "openrouter"
    name = "OpenRouter"
    is_local = False
    default_model = "meta-llama/llama-3.3-70b-instruct:free"
    docs_url = "https://openrouter.ai/"
    BASE_URL = "https://openrouter.ai/api/v1"

    def _get_api_key(self) -> str:
        key, _ = CredentialStore.get_secret("OPENROUTER_API_KEY", env_var="OPENROUTER_API_KEY")
        return key

    def is_configured(self) -> bool:
        return bool(self._get_api_key())

    def get_model(self) -> str:
        from backend.database.db_manager import db
        saved = (db.get_setting("OPENROUTER_MODEL") or "").strip()
        env_m = os.getenv("OPENROUTER_MODEL", "").strip()
        return saved or env_m or self.default_model

    @staticmethod
    def is_model_free(model_id: str, pricing: Optional[dict] = None) -> bool:
        if model_id.endswith(":free"):
            return True
        if pricing:
            try:
                p_in = float(pricing.get("prompt", "1") or "1")
                p_out = float(pricing.get("completion", "1") or "1")
                return p_in == 0.0 and p_out == 0.0
            except (TypeError, ValueError):
                return False
        return False

    def supports_vision(self, model: Optional[str] = None) -> bool:
        low = (model or self.get_model()).lower()
        return any(
            k in low
            for k in (
                "vision", "gemini", "gemma-3", "gpt-4o", "gpt-4.1",
                "claude-3", "claude-sonnet-4", "claude-3.7",
                "qwen2.5-vl", "qwen-2.5-vl", "pixtral", "llama-4",
            )
        )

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
            raise ProviderError("OpenRouter API key is not configured.", kind="auth")

        target_model = model or self.get_model()
        images = [a for a in (attachments or []) if a.get("kind") == "image" and a.get("base64")]
        if images and not self.supports_vision(target_model):
            raise ProviderError(
                f"Selected OpenRouter model '{target_model}' does not support image inputs. Choose a vision model (e.g. Gemma 3 27B) or Gemini.",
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
                "HTTP-Referer": "https://github.com/dhanushs602848/VYOM-AI-Assistant",
                "X-Title": "VYOM AI Assistant",
            },
            model=target_model,
            messages=msgs,
            provider_name=self.name,
            stream_callback=stream_callback,
            cancel_event=cancel_event,
        )

    def list_models(self, only_free: bool = False) -> List[ModelOption]:
        api_key = self._get_api_key()
        if not api_key:
            return list(DEFAULT_OPENROUTER_MODELS)
        try:
            resp = requests.get(
                f"{self.BASE_URL}/models",
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=10,
            )
            if resp.status_code >= 400:
                return list(DEFAULT_OPENROUTER_MODELS)
            items = resp.json().get("data") or []
            out: List[ModelOption] = []
            for item in items:
                mid = item.get("id", "")
                if not mid:
                    continue
                is_free = self.is_model_free(mid, item.get("pricing"))
                if only_free and not is_free:
                    continue
                if is_free or len(out) < 40:
                    name = item.get("name") or mid
                    note = "Zero-cost metadata (rate limits apply; may change)." if is_free else "Paid per-token model."
                    out.append(ModelOption(mid, name, is_free, note))
            # Put free models first
            out.sort(key=lambda m: (0 if m.free_tier else 1, m.id))
            return out[:50] or list(DEFAULT_OPENROUTER_MODELS)
        except Exception:
            return list(DEFAULT_OPENROUTER_MODELS)

    def test_connection(self) -> dict:
        api_key = self._get_api_key()
        if not api_key:
            return {"ok": False, "status": "unconfigured", "message": "OpenRouter API key not configured."}
        headers = {"Authorization": f"Bearer {api_key}"}
        try:
            auth_resp = requests.get(f"{self.BASE_URL}/auth/key", headers=headers, timeout=10)
            try:
                if auth_resp.status_code >= 400:
                    pe = classify_http_error(auth_resp, self.name)
                    return {"ok": False, "status": pe.kind, "message": str(pe)}
            finally:
                auth_resp.close()

            resp = requests.get(f"{self.BASE_URL}/models", headers=headers, timeout=10)
            try:
                if resp.status_code >= 400:
                    pe = classify_http_error(resp, self.name)
                    return {"ok": False, "status": pe.kind, "message": str(pe)}
                items = resp.json().get("data") or []
            finally:
                resp.close()

            free_count = sum(1 for i in items if self.is_model_free(i.get("id", ""), i.get("pricing")))
            return {
                "ok": True,
                "status": "connected",
                "message": f"Connected to OpenRouter ({free_count} zero-cost models, {len(items)} total).",
                "models_count": len(items),
                "free_models_count": free_count,
            }
        except requests.exceptions.RequestException as e:
            return {"ok": False, "status": "network", "message": f"Network error reaching OpenRouter: {e}"}

    def get_free_tier_info(self) -> dict:
        return {
            "has_free_tier": True,
            "summary": "OpenRouter lists select ':free' models with rate limits. Availability and pricing are set per model and can change.",
            "pricing_url": "https://openrouter.ai/models",
        }
