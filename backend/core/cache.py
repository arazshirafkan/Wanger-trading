"""Optional Redis. Every caller must work (degraded) when Redis is absent."""

from __future__ import annotations

import logging
import time
from functools import lru_cache
from threading import Lock

import redis

from backend.core.config import get_settings

log = logging.getLogger(__name__)


@lru_cache
def get_redis() -> redis.Redis | None:
    url = get_settings().redis_url
    if not url:
        return None
    return redis.Redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5, decode_responses=True)


def redis_healthy() -> bool | None:
    """None when Redis is not configured."""
    client = get_redis()
    if client is None:
        return None
    try:
        return bool(client.ping())
    except redis.RedisError:
        return False


class RateLimiter:
    """Fixed-window limiter. Uses Redis when reachable, otherwise a per-process window."""

    def __init__(self) -> None:
        self._local: dict[str, int] = {}
        self._window = 0
        self._lock = Lock()

    def hit(self, key: str, limit: int, window_seconds: int) -> bool:
        """Count one hit; True while the caller is within the limit."""
        bucket = int(time.time()) // window_seconds
        full = f"rl:{key}:{window_seconds}:{bucket}"
        client = get_redis()
        if client is not None:
            try:
                with client.pipeline() as pipe:
                    pipe.incr(full)
                    pipe.expire(full, window_seconds + 1)
                    return int(pipe.execute()[0]) <= limit
            except redis.RedisError:
                log.warning("redis unavailable, using in-process rate limits")
        with self._lock:
            if len(self._local) > 50_000:
                self._local.clear()
            self._local[full] = self._local.get(full, 0) + 1
            return self._local[full] <= limit


rate_limiter = RateLimiter()
