"""Limits how many requests are worked on at once; the others wait their turn without holding anything.

Without this the server can lock up under load: requests that hold a database connection need a free thread to go
on, while every thread is blocked waiting for a connection. ``core.db`` sizes the pool for two connections per
admitted request, so an admitted request never waits for one.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from weakref import WeakKeyDictionary

from backend.core.db import NORMAL_REQUESTS, SLOW_REQUESTS

WAIT_SECONDS = 15.0


class BusyError(Exception):
    pass


class Admission:
    def __init__(self) -> None:
        self._lanes: WeakKeyDictionary[
            asyncio.AbstractEventLoop, tuple[asyncio.Semaphore, asyncio.Semaphore]
        ] = WeakKeyDictionary()

    @asynccontextmanager
    async def enter(self, slow: bool) -> AsyncIterator[None]:
        """Requests that may wait a minute for a language model have a lane of their own."""
        loop = asyncio.get_running_loop()
        if loop not in self._lanes:
            self._lanes[loop] = (asyncio.Semaphore(NORMAL_REQUESTS), asyncio.Semaphore(SLOW_REQUESTS))
        lane = self._lanes[loop][slow]
        try:
            async with asyncio.timeout(WAIT_SECONDS):
                await lane.acquire()
        except TimeoutError as exc:
            raise BusyError from exc
        try:
            yield
        finally:
            lane.release()
