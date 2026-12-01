"""
VYOM Centralized AI Provider Manager.
Coordinates Gemini, Groq, OpenRouter, and Ollama with priority selection,
backoff cooldowns, privacy/cost guards, and availability diagnostics.
"""
import json
import random
import threading
import time
from typing import Callable, Dict, List, Optional, Tuple

from backend.ai.prompts import SYSTEM_PROMPT
from backend.ai.providers.base import AIProvider, ModelOption, ProviderError
from backend.ai.providers.gemini_provider import GeminiProvider
from backend.ai.providers.groq_provider import GroqProvider
from backend.ai.providers.openrouter_provider import OpenRouterProvider
from backend.ai.providers.ollama_provider import OllamaProvider
from backend.security.credential_store import CredentialStore


DEFAULT_PRIORITY = ["gemini", "groq", "openrouter", "ollama"]


class ProviderManager:
    """Single provider coordinator used by VYOMAssistant."""

    def __init__(self):
        self._providers: Dict[str, AIProvider] = {
            "gemini": GeminiProvider(),
            "groq": GroqProvider(),
            "openrouter": OpenRouterProvider(),
            "ollama": OllamaProvider(),
        }
        self._failures: Dict[str, int] = {}
        self._cooldown_until: Dict[str, float] = {}
        self._last_provider: Optional[str] = None
        self._last_model: Optional[str] = None

    def get_provider(self, provider_id: str) -> Optional[AIProvider]:
        return self._providers.get(provider_id)

    def get_priority_order(self) -> List[str]:
        from backend.database.db_manager import db

        raw = db.get_setting("ai_provider_priority")
        if raw:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, list):
                    valid = [p for p in parsed if p in self._providers]
                    for p in DEFAULT_PRIORITY:
                        if p not in valid:
                            valid.append(p)
                    return valid
            except Exception:
                pass
        return list(DEFAULT_PRIORITY)

    def get_preferred_provider(self) -> str:
        from backend.database.db_manager import db

        pref = (db.get_setting("ai_preferred_provider", "auto") or "auto").strip().lower()
        if pref == "auto" or pref in self._providers:
            return pref
        return "auto"

    def _allow_cloud_fallback_from_local(self) -> bool:
        from backend.database.db_manager import db

        return db.get_setting("ai_allow_cloud_fallback", "false") == "true"

    def _allow_paid_models(self) -> bool:
        from backend.database.db_manager import db

        return db.get_setting("ai_allow_paid_models", "false") == "true"

    def _record_success(self, pid: str, model: str):
        self._failures[pid] = 0
        self._cooldown_until.pop(pid, None)
        self._last_provider = pid
        self._last_model = model

    def _record_failure(self, pid: str, err: ProviderError):
        count = self._failures.get(pid, 0) + 1
        self._failures[pid] = count
        if err.retry_after:
            delay = min(120.0, max(1.0, err.retry_after))
        elif err.kind == "auth":
            delay = 30.0
        elif err.retryable:
            base = min(60.0, 2.0 ** min(count, 6))
            delay = base * random.uniform(0.5, 1.0)  # exponential backoff + full jitter
        else:
            delay = 5.0
        self._cooldown_until[pid] = time.monotonic() + delay

    def clear_cooldowns(self, reset_selection: bool = True):
        self._failures.clear()
        self._cooldown_until.clear()
        if reset_selection:
            self._last_provider = None
            self._last_model = None

    def _candidate_order(self) -> List[str]:
        pref = self.get_preferred_provider()
        priority = self.get_priority_order()

        if pref == "ollama":
            if self._allow_cloud_fallback_from_local():
                return ["ollama"] + [p for p in priority if p != "ollama"]
            return ["ollama"]

        if pref != "auto" and pref in self._providers:
            return [pref] + [p for p in priority if p != pref]

        return priority

    def chat(
        self,
        message: str,
        history: Optional[List[Dict]] = None,
        stream_callback: Optional[Callable[[str], None]] = None,
        cancel_event: Optional[threading.Event] = None,
        attachments: Optional[List[Dict]] = None,
        extra_system_context: str = "",
    ) -> Tuple[str, str, str, Optional[str]]:
        """
        Execute chat through configured providers.
        Returns (response_text, provider_id, model_id, notice).
        """
        candidates = self._candidate_order()
        now = time.monotonic()
        errors: List[str] = []
        primary = candidates[0] if candidates else None
        allow_paid = self._allow_paid_models()
        images = [a for a in (attachments or []) if a.get("kind") == "image" and a.get("base64")]
        has_images = len(images) > 0
        sys_prompt = SYSTEM_PROMPT + (f"\n\n{extra_system_context.strip()}" if extra_system_context and extra_system_context.strip() else "")
        skipped_text_only: List[str] = []

        for idx, pid in enumerate(candidates):
            provider = self._providers[pid]
            if not provider.is_configured():
                continue

            if pid == "ollama" and not provider.is_running():
                if self.get_preferred_provider() == "ollama":
                    errors.append("Ollama local server is not running.")
                continue

            cooldown = self._cooldown_until.get(pid, 0.0)
            if cooldown > now and len(candidates) > 1:
                errors.append(f"{provider.name} cooling down briefly after recent error.")
                continue

            model = provider.get_model()
            if pid == "openrouter" and not allow_paid and not OpenRouterProvider.is_model_free(model):
                # Do not silently route through paid OpenRouter models unless user permitted
                if idx > 0:
                    errors.append(f"Skipped {provider.name} paid model '{model}' (paid fallback disabled).")
                    continue

            if has_images and not provider.supports_vision(model):
                skipped_text_only.append(f"{provider.name} ({model})")
                continue

            try:
                text = provider.chat(
                    message=message,
                    history=history,
                    system_prompt=sys_prompt,
                    model=model,
                    stream_callback=stream_callback,
                    cancel_event=cancel_event,
                    attachments=images if has_images else None,
                )
                self._record_success(pid, model)
                notice = None
                if skipped_text_only:
                    notice = f"Selected {provider.name} ({model}) for image vision; skipped text-only {', '.join(skipped_text_only)}."
                elif primary and pid != primary:
                    notice = f"Switched from {self._providers[primary].name} to {provider.name} ({model})."
                return text, pid, model, notice
            except ProviderError as pe:
                self._record_failure(pid, pe)
                errors.append(f"{provider.name}: {pe}")
                if cancel_event and cancel_event.is_set():
                    break

        if has_images and skipped_text_only and not errors:
            return (
                f"**Image analysis is unavailable on the currently configured model(s):** {', '.join(skipped_text_only)} are text-only.\n\n"
                "To analyze images, configure a vision-capable provider/model:\n"
                "- **Google Gemini** (`gemini-2.5-flash` or `gemini-2.0-flash`),\n"
                "- **OpenRouter** vision model (e.g. `google/gemma-3-27b-it:free`), or\n"
                "- **Local Ollama** vision model (e.g. `llava` or `llama3.2-vision`).",
                "none",
                "",
                None,
            )

        has_usable_provider = any(
            (p != "ollama" and self._providers[p].is_configured())
            or (p == "ollama" and self._providers[p].is_running())
            for p in candidates
        )
        if not has_usable_provider and not errors:
            self._last_provider = None
            self._last_model = None
            return (
                "**No AI provider is configured yet.**\n\n"
                "To enable AI conversations:\n"
                "1. Open **Settings → AI Providers**\n"
                "2. Configure **Google Gemini**, **Groq**, **OpenRouter**, or start local **Ollama** (`qwen2.5:1.5b`)\n\n"
                "Local commands (apps, calculator, notes, tasks, reminders, time/date) continue working offline.",
                "none",
                "",
                None,
            )

        self._last_provider = None
        self._last_model = None
        summary = " | ".join(errors[:3]) if errors else "No configured provider could complete the request."
        return (
            f"Unable to reach an AI provider right now ({summary}).\n\n"
            "Local commands, notes, tasks, reminders, and calculator remain available.",
            "none",
            "",
            None,
        )

    def get_provider_summaries(self) -> List[dict]:
        """Return safe, masked status metadata for all providers (zero secrets)."""
        summaries, _ = self.get_provider_summaries_and_label()
        return summaries

    def get_provider_summaries_and_label(self) -> Tuple[List[dict], str]:
        """Compute provider summaries and active label with a single Ollama probe."""
        from backend.database.db_manager import db

        key_map = {
            "gemini": ("GEMINI_API_KEY", "GEMINI_API_KEY"),
            "groq": ("GROQ_API_KEY", "GROQ_API_KEY"),
            "openrouter": ("OPENROUTER_API_KEY", "OPENROUTER_API_KEY"),
            "ollama": (None, None),
        }
        summaries = []
        pref = self.get_preferred_provider()
        priority = self.get_priority_order()
        ollama_state: Optional[Tuple[bool, List[str], str]] = None

        for pid in priority:
            p = self._providers[pid]
            db_key, env_var = key_map[pid]
            if pid == "ollama":
                running = p.is_running()
                installed = p.list_installed_model_names() if running else []
                cred_info = {
                    "configured": running and len(installed) > 0,
                    "source": "local" if running else "none",
                    "masked": p.get_base_url(),
                }
                status_text = (
                    f"Running ({len(installed)} model(s))" if running and installed
                    else ("Running (0 models installed)" if running else "Not running")
                )
                saved_model = (db.get_setting("OLLAMA_MODEL") or "").strip()
                if saved_model:
                    active_model = saved_model
                elif installed:
                    active_model = p.default_model if p.default_model in installed else installed[0]
                else:
                    active_model = p.default_model
                models_payload = (
                    [
                        ModelOption(name, f"{name} (Installed)", True, "Available locally offline").to_dict()
                        for name in installed
                    ]
                    if installed
                    else [m.to_dict() for m in p.recommended_models()]
                )
                ollama_state = (running, installed, active_model)
            else:
                cred_info = CredentialStore.get_masked_status(db_key, env_var=env_var)
                status_text = "Configured" if cred_info["configured"] else "Not configured"
                active_model = p.get_model()
                models_payload = [m.to_dict() for m in p.list_models()]

            summaries.append({
                "id": p.id,
                "name": p.name,
                "is_local": p.is_local,
                "is_preferred": pref == p.id,
                "priority_index": priority.index(pid),
                "configured": cred_info["configured"],
                "source": cred_info["source"],
                "masked_credential": cred_info["masked"],
                "active_model": active_model,
                "supports_vision": p.supports_vision(active_model),
                "models": models_payload,
                "free_tier": p.get_free_tier_info(),
                "docs_url": p.docs_url,
                "status_text": status_text,
            })

        return summaries, self._compute_active_label(ollama_state)

    def describe_transfer_target(self, has_images: bool = False) -> dict:
        """
        Inspect which configured provider would receive the next prompt/attachment BEFORE sending.
        Helps disclose external cloud file transfers clearly.
        """
        allow_paid = self._allow_paid_models()
        for idx, pid in enumerate(self._candidate_order()):
            p = self._providers[pid]
            if not p.is_configured():
                continue
            if pid == "ollama" and not p.is_running():
                continue
            model = p.get_model()
            if pid == "openrouter" and not allow_paid and not OpenRouterProvider.is_model_free(model) and idx > 0:
                continue
            if has_images and not p.supports_vision(model):
                continue
            return {
                "configured": True,
                "provider_id": pid,
                "provider": p.name,
                "model": model,
                "is_local": p.is_local,
                "supports_vision": p.supports_vision(model),
            }
        return {
            "configured": False,
            "provider_id": "none",
            "provider": "None",
            "model": "",
            "is_local": True,
            "supports_vision": False,
        }

    def _compute_active_label(self, ollama_state: Optional[Tuple[bool, List[str], str]] = None) -> str:
        if self._last_provider and self._last_provider in self._providers:
            return f"{self._providers[self._last_provider].name} ({self._last_model})"
        for pid in self._candidate_order():
            p = self._providers[pid]
            if pid == "ollama":
                if ollama_state is not None:
                    running, installed, model_name = ollama_state
                    if running and installed:
                        return f"{p.name} ({model_name})"
                elif p.is_running() and p.list_installed_model_names():
                    return f"{p.name} ({p.get_model()})"
            elif p.is_configured():
                return f"{p.name} ({p.get_model()})"
        return "No AI Provider Configured"

    def test_provider(self, provider_id: str) -> dict:
        p = self._providers.get(provider_id)
        if not p:
            return {"ok": False, "status": "unknown", "message": f"Unknown provider: {provider_id}"}
        res = p.test_connection()
        res["provider_id"] = provider_id
        res["models"] = [m.to_dict() for m in p.list_models()]
        return res

    def check_availability(self) -> List[dict]:
        """Run connection/availability checks across configured providers."""
        results = []
        for pid in self.get_priority_order():
            p = self._providers[pid]
            if pid == "ollama" or p.is_configured():
                results.append(self.test_provider(pid))
            else:
                results.append({
                    "provider_id": pid,
                    "ok": False,
                    "status": "unconfigured",
                    "message": f"{p.name} is not configured.",
                    "models": [m.to_dict() for m in p.list_models()],
                })
        return results

    @property
    def active_label(self) -> str:
        return self._compute_active_label()
