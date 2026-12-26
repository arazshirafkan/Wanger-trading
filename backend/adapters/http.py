"""Shared HTTP client for read-only JSON/CSV providers with bounded retries."""

from __future__ import annotations

import random
import threading
import time
from decimal import Decimal
from typing import Any

import httpx

from backend.adapters.base import ProviderError
from backend.core.config import get_settings

MAX_BYTES = 20_000_000


MAX_WAIT = 8.0  # longest a request waits for its turn or for "Retry-After"


class Pace:
    """Token bucket: at most ``burst`` requests at once and ``per_second`` on average, for this process."""

    def __init__(self, per_second: float, burst: int) -> None:
        self._rate, self._burst = per_second, float(burst)
        self._tokens, self._at = float(burst), time.monotonic()
        self._lock = threading.Lock()

    def take(self) -> None:
        with self._lock:
            now = time.monotonic()
            self._tokens = min(self._burst, self._tokens + (now - self._at) * self._rate)
            self._at = now
            wait = max((1 - self._tokens) / self._rate, 0.0)
            if wait > MAX_WAIT:
                raise ProviderError("local rate limit reached")
            self._tokens -= 1  # reserved even when the wait happens outside the lock
        if wait:
            time.sleep(wait)


def _pause(response: httpx.Response | None, attempt: int) -> float:
    """What the provider asks for, otherwise a doubling wait with jitter so that clients do not return in step."""
    asked = response.headers.get("retry-after", "") if response is not None else ""
    if asked.isdigit():
        return float(asked)
    return 0.4 * 2**attempt * random.uniform(0.7, 1.3)  # noqa: S311 - not a secret


class HttpSource:
    # Below each provider's published limit, see docs/MARKET_DATA_SPEC.md.
    pace: tuple[float, int] = (5.0, 10)

    def __init__(self, base_url: str, *, transport: httpx.BaseTransport | None = None) -> None:
        self._pace = Pace(*self.pace)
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
            response: httpx.Response | None = None
            self._pace.take()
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
                pause = _pause(response, attempt)
                if pause > MAX_WAIT:
                    break  # a person is waiting: report the limit instead of sitting it out
                time.sleep(pause)
        raise ProviderError(last)

    def json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        """Parse numbers as Decimal so prices never pass through binary floats."""
        import json

        try:
            return json.loads(self.get(path, params).text, parse_float=Decimal)
        except ValueError as exc:
            raise ProviderError("invalid JSON") from exc
