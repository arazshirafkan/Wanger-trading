"""Results shared between requests: computed once, for a short time, and never kept after a failure."""

import threading
import time

import pytest

from backend.core.cache import SharedResult


def test_people_asking_together_share_one_computation():
    cache, runs, answers = SharedResult[int](seconds=60), [], []

    def compute() -> int:
        runs.append(1)
        time.sleep(0.05)
        return 7

    threads = [threading.Thread(target=lambda: answers.append(cache.get("a", compute))) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert answers == [7] * 8 and len(runs) == 1


def test_results_expire_and_the_oldest_makes_room():
    cache, count = SharedResult[int](seconds=0.05, size=2), iter(range(100))
    assert [cache.get("a", lambda: next(count)) for _ in range(2)] == [0, 0]
    time.sleep(0.06)
    assert cache.get("a", lambda: next(count)) == 1
    for key in "bcd":
        cache.get(key, lambda: next(count))
    assert len(cache._found) == 2


def test_a_failure_is_not_kept():
    cache = SharedResult[int](seconds=60)
    with pytest.raises(ZeroDivisionError):
        cache.get("a", lambda: 1 // 0)
    assert cache.get("a", lambda: 5) == 5
