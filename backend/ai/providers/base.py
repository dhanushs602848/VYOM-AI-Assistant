"""
VYOM AI Provider Base Abstraction & Shared OpenAI-Compatible Transport Helpers.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, asdict
from typing import Callable, Dict, List, Optional
import json
import threading
import requests


class ProviderError(Exception):
    """Classified error raised by AI providers."""

    def __init__(
        self,
        message: str,
        kind: str = "unknown",
        retryable: bool = False,
        retry_after: Optional[float] = None,
    ):
        super().__init__(message)
        self.kind = kind  # auth | quota | network | model | unavailable | unknown
        self.retryable = retryable
        self.retry_after = retry_after


@dataclass
class ModelOption:
    id: str
    label: str
    free_tier: Optional[bool] = None
    notes: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


class AIProvider(ABC):
    """Unified interface for all VYOM AI backends."""

    id: str = ""
    name: str = ""
    is_local: bool = False
    default_model: str = ""
    docs_url: str = ""

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True if credentials or local endpoint are configured."""

    @abstractmethod
    def get_model(self) -> str:
        """Return active model identifier."""

    def supports_vision(self, model: Optional[str] = None) -> bool:
        """Return True only when the selected model genuinely accepts image inputs."""
        return False

    @abstractmethod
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
        """Send a chat completion request and return full response text."""

    @abstractmethod
    def list_models(self) -> List[ModelOption]:
        """Return curated or dynamically discovered models."""

    @abstractmethod
    def test_connection(self) -> dict:
        """Verify provider connectivity/authentication without leaking secrets."""

    @abstractmethod
    def get_free_tier_info(self) -> dict:
        """Return accurate, non-misleading free-tier metadata."""


def classify_http_error(resp: requests.Response, provider_name: str) -> ProviderError:
    """Map an HTTP error response into a typed ProviderError."""
    status = resp.status_code
    retry_after = None
    ra = resp.headers.get("Retry-After")
    if ra:
        try:
            retry_after = float(ra)
        except ValueError:
            pass
    try:
        detail = resp.json().get("error", {})
        msg = detail.get("message") if isinstance(detail, dict) else str(detail)
    except Exception:
        msg = resp.text[:250]

    msg = msg or f"HTTP {status}"
    if status in (401, 403):
        return ProviderError(f"{provider_name} authentication failed: {msg}", kind="auth", retryable=False)
    if status == 429:
        return ProviderError(
            f"{provider_name} rate limit or quota exceeded: {msg}",
            kind="quota",
            retryable=True,
            retry_after=retry_after,
        )
    if status == 404:
        return ProviderError(f"{provider_name} model or endpoint unavailable: {msg}", kind="model", retryable=False)
    if status >= 500:
        return ProviderError(f"{provider_name} server error ({status}): {msg}", kind="network", retryable=True)
    return ProviderError(f"{provider_name} error ({status}): {msg}", kind="unknown", retryable=False)


def build_openai_user_content(text: str, attachments: Optional[List[Dict]] = None):
    """Build plain string or OpenAI-compatible multimodal content array when images are present."""
    images = [a for a in (attachments or []) if a.get("kind") == "image" and a.get("base64")]
    if not images:
        return text
    content = [{"type": "text", "text": text}]
    for img in images:
        mime = img.get("mime_type", "image/jpeg")
        content.append({
            "type": "image_url",
            "image_url": {"url": f"data:{mime};base64,{img['base64']}"},
        })
    return content


def stream_openai_compatible_chat(
    url: str,
    headers: Dict[str, str],
    model: str,
    messages: List[Dict],
    provider_name: str,
    stream_callback: Optional[Callable[[str], None]] = None,
    cancel_event: Optional[threading.Event] = None,
    timeout: float = 30.0,
) -> str:
    """Execute a streaming OpenAI-compatible /chat/completions request."""
    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0.7,
        "max_tokens": 2048,
        "stream": bool(stream_callback),
    }

    try:
        resp = requests.post(
            url,
            headers=headers,
            json=payload,
            stream=bool(stream_callback),
            timeout=timeout,
        )
    except requests.exceptions.Timeout as e:
        raise ProviderError(f"{provider_name} request timed out.", kind="network", retryable=True) from e
    except requests.exceptions.ConnectionError as e:
        raise ProviderError(f"{provider_name} connection failed (offline or unreachable).", kind="network", retryable=True) from e
    except requests.exceptions.RequestException as e:
        raise ProviderError(f"{provider_name} request error: {e}", kind="network", retryable=True) from e

    try:
        if resp.status_code >= 400:
            raise classify_http_error(resp, provider_name)

        if not stream_callback:
            try:
                data = resp.json()
            except ValueError as e:
                raise ProviderError(f"{provider_name} returned invalid JSON response.", kind="network", retryable=True) from e
            if isinstance(data, dict) and data.get("error"):
                err = data["error"]
                msg = err.get("message") if isinstance(err, dict) else str(err)
                raise ProviderError(f"{provider_name} error: {msg}", kind="unknown", retryable=False)
            choices = data.get("choices") or []
            if not choices:
                return "I received an empty response."
            return choices[0].get("message", {}).get("content") or "I received an empty response."

        chunks: List[str] = []
        try:
            for raw_line in resp.iter_lines(decode_unicode=True):
                if cancel_event and cancel_event.is_set():
                    break
                if not raw_line:
                    continue
                line = raw_line.strip()
                if not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if data_str == "[DONE]":
                    break
                try:
                    evt = json.loads(data_str)
                except json.JSONDecodeError:
                    continue
                if isinstance(evt, dict) and evt.get("error"):
                    err = evt["error"]
                    msg = err.get("message") if isinstance(err, dict) else str(err)
                    code = err.get("code") if isinstance(err, dict) else None
                    kind = "quota" if code == 429 or "rate" in str(msg).lower() or "quota" in str(msg).lower() else ("auth" if code in (401, 403) else "network")
                    raise ProviderError(f"{provider_name} stream error: {msg}", kind=kind, retryable=(kind in ("quota", "network")))
                choices = evt.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta", {}).get("content")
                if delta:
                    chunks.append(delta)
                    stream_callback(delta)
        except ProviderError:
            raise
        except requests.exceptions.Timeout as e:
            raise ProviderError(f"{provider_name} stream timed out.", kind="network", retryable=True) from e
        except requests.exceptions.RequestException as e:
            raise ProviderError(f"{provider_name} stream connection interrupted: {e}", kind="network", retryable=True) from e

        return "".join(chunks) or "I received an empty response."
    finally:
        resp.close()
