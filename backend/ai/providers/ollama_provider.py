"""
VYOM Local Ollama Provider (local offline AI, zero automatic model downloads).
"""
import json
import os
import threading
from typing import Callable, Dict, List, Optional
import requests

from backend.ai.providers.base import AIProvider, ModelOption, ProviderError, classify_http_error
from backend.config import get_total_ram_gb


class OllamaProvider(AIProvider):
    id = "ollama"
    name = "Ollama (Local Offline)"
    is_local = True
    default_model = "qwen2.5:1.5b"
    docs_url = "https://docs.ollama.com/"

    def get_base_url(self) -> str:
        from backend.database.db_manager import db
        saved = (db.get_setting("OLLAMA_BASE_URL") or "").strip()
        env_u = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").strip()
        return (saved or env_u or "http://localhost:11434").rstrip("/")

    def is_configured(self) -> bool:
        return bool(self.get_base_url())

    def get_model(self) -> str:
        from backend.database.db_manager import db
        saved = (db.get_setting("OLLAMA_MODEL") or "").strip()
        if saved:
            return saved
        installed = self.list_installed_model_names()
        if installed:
            if self.default_model in installed:
                return self.default_model
            return installed[0]
        return self.default_model

    def recommended_models(self) -> List[ModelOption]:
        ram_gb = get_total_ram_gb()
        recs = [
            ModelOption("qwen2.5:1.5b", "Qwen 2.5 1.5B (Recommended)", True, f"Lightweight (~1 GB); tuned for {ram_gb} GB RAM / integrated GPU."),
            ModelOption("llama3.2:1b", "Llama 3.2 1B", True, "Very fast ultra-light local model."),
        ]
        if ram_gb >= 12.0:
            recs.append(ModelOption("qwen2.5:3b", "Qwen 2.5 3B", True, "Higher quality local model (~2 GB)."))
            recs.append(ModelOption("llama3.2:3b", "Llama 3.2 3B", True, "Balanced local general assistant."))
        return recs

    def list_installed_model_names(self) -> List[str]:
        base = self.get_base_url()
        try:
            resp = requests.get(f"{base}/api/tags", timeout=0.8)
            if resp.status_code >= 400:
                return []
            models = resp.json().get("models") or []
            return [m.get("name", "") for m in models if m.get("name")]
        except requests.exceptions.RequestException:
            return []

    def is_running(self) -> bool:
        base = self.get_base_url()
        try:
            resp = requests.get(f"{base}/api/version", timeout=0.5)
            return resp.status_code == 200
        except requests.exceptions.RequestException:
            return False

    @staticmethod
    def supports_vision_model(model_name: str) -> bool:
        low = (model_name or "").lower()
        return any(k in low for k in ("llava", "bakllava", "moondream", "minicpm-v", "vision", "gemma3", "qwen2.5vl", "qwen3-vl"))

    def supports_vision(self, model: Optional[str] = None) -> bool:
        return self.supports_vision_model(model or self.get_model())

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
        base = self.get_base_url()
        if not self.is_running():
            raise ProviderError(
                f"Ollama is not running at {base}. Start Ollama to use local offline AI.",
                kind="unavailable",
                retryable=True,
            )

        installed = self.list_installed_model_names()
        target_model = model or self.get_model()
        if installed and target_model not in installed:
            # Also match without :latest suffix
            if f"{target_model}:latest" in installed:
                target_model = f"{target_model}:latest"
            else:
                raise ProviderError(
                    f"Ollama model '{target_model}' is not installed locally. "
                    f"Run 'ollama pull {target_model}' manually if you wish to install it.",
                    kind="model",
                    retryable=False,
                )
        elif not installed:
            raise ProviderError(
                f"No local Ollama models installed. Run 'ollama pull {target_model}' manually to use offline AI.",
                kind="model",
                retryable=False,
            )

        images = [a for a in (attachments or []) if a.get("kind") == "image" and a.get("base64")]
        if images and not self.supports_vision_model(target_model):
            raise ProviderError(
                f"Local Ollama model '{target_model}' is text-only and does not support image analysis.",
                kind="model",
                retryable=False,
            )

        msgs: List[Dict] = [{"role": "system", "content": system_prompt}]
        if history:
            for item in history[-10:]:
                role = "user" if item.get("role") == "user" else "assistant"
                msgs.append({"role": role, "content": item.get("content", "")})
        user_msg: Dict = {"role": "user", "content": message}
        if images:
            user_msg["images"] = [img["base64"] for img in images]
        msgs.append(user_msg)

        payload = {
            "model": target_model,
            "messages": msgs,
            "stream": bool(stream_callback),
        }

        try:
            resp = requests.post(
                f"{base}/api/chat",
                json=payload,
                stream=bool(stream_callback),
                timeout=60,
            )
        except requests.exceptions.Timeout as e:
            raise ProviderError(f"Ollama timed out waiting for '{target_model}'.", kind="network", retryable=True) from e
        except requests.exceptions.RequestException as e:
            raise ProviderError(f"Ollama connection failed: {e}", kind="network", retryable=True) from e

        try:
            if resp.status_code >= 400:
                raise classify_http_error(resp, self.name)

            if not stream_callback:
                try:
                    data = resp.json()
                except ValueError as e:
                    raise ProviderError("Ollama returned invalid JSON response.", kind="network", retryable=True) from e
                if isinstance(data, dict) and data.get("error"):
                    raise ProviderError(f"Ollama error: {data['error']}", kind="model", retryable=False)
                return data.get("message", {}).get("content") or "I received an empty response."

            parts: List[str] = []
            try:
                for raw_line in resp.iter_lines(decode_unicode=True):
                    if cancel_event and cancel_event.is_set():
                        break
                    if not raw_line:
                        continue
                    try:
                        evt = json.loads(raw_line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(evt, dict) and evt.get("error"):
                        raise ProviderError(f"Ollama error: {evt['error']}", kind="model", retryable=False)
                    txt = evt.get("message", {}).get("content") or ""
                    if txt:
                        parts.append(txt)
                        stream_callback(txt)
                    if evt.get("done"):
                        break
            except ProviderError:
                raise
            except requests.exceptions.Timeout as e:
                raise ProviderError("Ollama stream timed out.", kind="network", retryable=True) from e
            except requests.exceptions.RequestException as e:
                raise ProviderError(f"Ollama stream interrupted: {e}", kind="network", retryable=True) from e

            return "".join(parts) or "I received an empty response."
        finally:
            resp.close()

    def list_models(self) -> List[ModelOption]:
        installed = self.list_installed_model_names()
        if installed:
            return [ModelOption(name, f"{name} (Installed)", True, "Available locally offline") for name in installed]
        return self.recommended_models()

    def test_connection(self) -> dict:
        base = self.get_base_url()
        try:
            resp = requests.get(f"{base}/api/version", timeout=2.5)
            if resp.status_code >= 400:
                return {"ok": False, "status": "unavailable", "message": f"Ollama returned HTTP {resp.status_code}."}
            ver = resp.json().get("version", "unknown")
            installed = self.list_installed_model_names()
            if not installed:
                return {
                    "ok": True,
                    "status": "no_models",
                    "version": ver,
                    "message": f"Ollama v{ver} running, but 0 models installed (suggested: {self.default_model}).",
                    "models_count": 0,
                }
            return {
                "ok": True,
                "status": "connected",
                "version": ver,
                "message": f"Ollama v{ver} running locally ({len(installed)} installed model(s)).",
                "models_count": len(installed),
            }
        except requests.exceptions.RequestException:
            return {
                "ok": False,
                "status": "offline",
                "message": f"Ollama server not detected at {base}.",
            }

    def get_free_tier_info(self) -> dict:
        return {
            "has_free_tier": True,
            "summary": f"100% local & offline (no API fees). Recommended starter model for your hardware: {self.default_model}.",
            "pricing_url": "https://ollama.com/",
        }
