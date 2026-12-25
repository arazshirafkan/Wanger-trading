"""Shared HTTP client for read-only JSON/CSV providers with bounded retries."""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Any

import httpx

from backend.adapters.base import ProviderError
from backend.core.config import get_settings

MAX_BYTES = 20_000_000


class HttpSource:
    def __init__(self, base_url: str, *, transport: httpx.BaseTransport | None = None) -> None:
        self._client = httpx.Client(
            base_url=base_url,
            timeout=get_settings().provider_timeout_seconds,
            # The library's own User-Agent is kept: it is truthful and says nothing about this deployment.
            headers={"Accept": "application/json, text/csv"},
            transport=transport,
        )

    def get(self, path: str, params: dict[str, Any] | None = None, *, attempts: int = 3) -> httpx.Response:
        last = "no response"
        for attempt in range(attempts):
            try:
                response = self._client.get(path, params=params)
            except httpx.TimeoutException as exc:
                raise ProviderError(
                    type(exc).__name__
                ) from exc  # a user is waiting: do not multiply timeouts
            except httpx.HTTPError as exc:
                last = type(exc).__name__  # never the URL: it can contain an API key
            else:
                if response.status_code == 200:
                    if len(response.content) > MAX_BYTES:
                        raise ProviderError("response too large")
                    return response
                last = f"HTTP {response.status_code}"
                if response.status_code not in (429, 500, 502, 503, 504):
                    break
            if attempt < attempts - 1:
                time.sleep(0.4 * 2**attempt)
        raise ProviderError(last)

    def json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        """Parse numbers as Decimal so prices never pass through binary floats."""
        import json

        try:
            return json.loads(self.get(path, params).text, parse_float=Decimal)
        except ValueError as exc:
            raise ProviderError("invalid JSON") from exc
