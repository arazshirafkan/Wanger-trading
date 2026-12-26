"""Language-model port with one adapter for any OpenAI-compatible chat endpoint."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Protocol

import httpx

from backend.core.config import get_settings


class AiError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Completion:
    text: str
    input_tokens: int
    output_tokens: int


class LanguageModel(Protocol):
    name: str
    is_local: bool

    def complete(self, system: str, user: str, schema: dict[str, Any]) -> Completion: ...


class OpenAiCompatible:
    """Works with Ollama, llama.cpp, vLLM, LM Studio, Groq, OpenRouter and similar servers."""

    def __init__(self, base_url: str, model: str, api_key: str | None, *, is_local: bool) -> None:
        s = get_settings()
        self.name, self.is_local = model, is_local
        self._structured = True
        self._max_tokens = s.ai_max_output_tokens
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"), headers=headers, timeout=s.ai_timeout_seconds
        )

    def complete(self, system: str, user: str, schema: dict[str, Any]) -> Completion:
        """Ask for JSON of the given shape. Servers that do not know structured output are asked without it."""
        body: dict[str, Any] = {
            "model": self.name,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": 0.2,
            "max_tokens": self._max_tokens,
        }
        shape = {"type": "json_schema", "json_schema": {"name": "answer", "strict": True, "schema": schema}}
        try:
            if self._structured:
                response = self._client.post("/chat/completions", json={**body, "response_format": shape})
                if response.status_code in (400, 422):
                    retry = self._client.post("/chat/completions", json=body)
                    # Only when leaving it out helps was the format the reason for the refusal.
                    self._structured = not retry.is_success
                    response = retry
            else:
                response = self._client.post("/chat/completions", json=body)
            response.raise_for_status()
            data = response.json()
            usage = data.get("usage") or {}
            return Completion(
                str(data["choices"][0]["message"]["content"]),
                int(usage.get("prompt_tokens") or 0),
                int(usage.get("completion_tokens") or 0),
            )
        except httpx.HTTPStatusError as exc:
            raise AiError(f"HTTP {exc.response.status_code}") from exc
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
            raise AiError(type(exc).__name__) from exc


@lru_cache
def language_model() -> LanguageModel | None:
    s = get_settings()
    if not s.ai_base_url or not s.ai_model:
        return None
    key = s.ai_api_key.get_secret_value() if s.ai_api_key else None
    return OpenAiCompatible(s.ai_base_url, s.ai_model, key, is_local=s.ai_is_local)
