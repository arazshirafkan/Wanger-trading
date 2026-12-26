import pytest

from backend.core import cache

pytestmark = pytest.mark.integration


def test_rate_limits_survive_a_redis_outage(monkeypatch):
    from backend.core.config import get_settings

    monkeypatch.setattr(get_settings(), "redis_url", "redis://127.0.0.1:1/0")
    cache.get_redis.cache_clear()
    limiter = cache.RateLimiter()
    assert cache.redis_healthy() is False
    results = [limiter.hit("k", 3, 60) for _ in range(5)]
    assert results == [True, True, True, False, False]
    cache.get_redis.cache_clear()


def test_rate_limits_with_real_redis(monkeypatch):
    import os
    import uuid

    from backend.core.config import get_settings

    monkeypatch.setattr(
        get_settings(), "redis_url", os.environ.get("WANGER_TEST_REDIS_URL", "redis://localhost:6379/15")
    )
    cache.get_redis.cache_clear()
    if not cache.redis_healthy():
        pytest.skip("no Redis server")
    key = uuid.uuid4().hex
    a, b = cache.RateLimiter(), cache.RateLimiter()  # two processes share one window
    assert [a.hit(key, 2, 60), b.hit(key, 2, 60), a.hit(key, 2, 60)] == [True, True, False]
    cache.get_redis.cache_clear()
