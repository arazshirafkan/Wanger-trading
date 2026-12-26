"""Live prices for the browser: one upstream connection per venue, shared by everyone, sent on as server-sent events.

Slow readers cannot build up a queue: for each instrument only the newest price waits for them.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import random
import uuid
from collections import Counter
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC
from typing import Any

import websockets

from backend.adapters.feeds import CoinbaseFeed, Feed, KrakenFeed, Tick
from backend.core.config import get_settings
from backend.core.money import plain
from backend.modules.instruments.models import Instrument

log = logging.getLogger("wanger.stream")
SILENCE = 30.0  # venues send a heartbeat every second; this long without a message means the line is dead
LONGEST_PAUSE = 60.0
SEND_EVERY = 0.5
KEEP_ALIVE = 15.0
LIFETIME = 600.0  # then the browser reconnects by itself, which checks its session again
MAX_PER_USER = 6

Connect = Callable[[str], Any]


class Client:
    """What one browser still has to be told."""

    def __init__(self, wanted: dict[tuple[str, str], str]) -> None:
        self.wanted = wanted  # (feed, symbol) -> instrument id
        self.ticks: dict[str, tuple[str, Tick]] = {}
        self.states: dict[str, str] = {}
        self.news = asyncio.Event()

    def tick(self, feed: str, tick: Tick) -> None:
        if instrument := self.wanted.get((feed, tick.symbol)):
            self.ticks[instrument] = (feed, tick)
            self.news.set()

    def state(self, feed: str, state: str) -> None:
        self.states[feed] = state
        self.news.set()


class Line:
    """Keeps one venue connected while anybody listens."""

    def __init__(self, feed: Feed, connect: Connect) -> None:
        self.feed, self._connect = feed, connect
        self.clients: set[Client] = set()
        self.state = "connecting"
        self._task: asyncio.Task[None] | None = None
        self._socket: Any = None
        self._subscribed: set[str] = set()
        self._change = asyncio.Lock()

    def symbols(self) -> set[str]:
        return {s for c in self.clients for f, s in c.wanted if f == self.feed.id}

    async def join(self, client: Client) -> None:
        self.clients.add(client)
        client.state(self.feed.id, self.state)
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run(), name=f"feed-{self.feed.id}")
        else:
            await self._sync()

    async def leave(self, client: Client) -> None:
        self.clients.discard(client)
        if self.clients:
            await self._sync()
        elif self._task is not None:
            self._task.cancel()
            self._task = None

    async def _sync(self) -> None:
        """Bring the venue's subscriptions in line with what is wanted now."""
        async with self._change:
            socket, wanted = self._socket, self.symbols()
            if socket is None:
                return  # the next connection subscribes to everything wanted
            with contextlib.suppress(websockets.ConnectionClosed):
                if new := wanted - self._subscribed:
                    await socket.send(self.feed.subscribe(new))
                if old := self._subscribed - wanted:
                    await socket.send(self.feed.unsubscribe(old))
                self._subscribed = wanted

    def _tell(self, state: str) -> None:
        if state != self.state:
            self.state = state
            for c in self.clients:
                c.state(self.feed.id, state)

    async def _run(self) -> None:
        failures = 0
        while True:
            try:
                async with self._connect(self.feed.url) as socket:
                    self._subscribed = set()
                    self._socket = socket
                    await self._sync()
                    while True:
                        raw = await asyncio.wait_for(socket.recv(), SILENCE)
                        try:
                            ticks = self.feed.parse(raw)
                        except ValueError:
                            log.warning("unreadable feed message", extra={"source": self.feed.id})
                            continue
                        if ticks:
                            failures = 0
                            self._tell("live")
                        for t in ticks:
                            for c in self.clients:
                                c.tick(self.feed.id, t)
            except (OSError, TimeoutError, websockets.WebSocketException) as exc:
                failures += 1
                log.warning(
                    "feed lost",
                    extra={"source": self.feed.id, "reason": type(exc).__name__, "attempt": failures},
                )
            finally:
                self._socket = None
            self._tell("reconnecting")
            # Full jitter, so that many servers do not come back in the same instant.
            await asyncio.sleep(random.uniform(0.5, min(2.0**failures, LONGEST_PAUSE)))  # noqa: S311


def _open(url: str) -> Any:
    return websockets.connect(url, open_timeout=10, ping_interval=20, ping_timeout=20, max_size=1_000_000)


class Hub:
    def __init__(self, feeds: list[Feed], connect: Connect = _open) -> None:
        self.lines = {f.id: Line(f, connect) for f in feeds}
        self.users: Counter[uuid.UUID] = Counter()

    async def join(self, client: Client) -> None:
        for feed in {f for f, _ in client.wanted}:
            await self.lines[feed].join(client)

    async def leave(self, client: Client) -> None:
        for feed in {f for f, _ in client.wanted}:
            await self.lines[feed].leave(client)


_hubs: dict[int, Hub] = {}


def hub() -> Hub:
    """One hub per event loop."""
    key = id(asyncio.get_running_loop())
    if key not in _hubs:
        if get_settings().market_data_fixture:
            from tests.fixture_provider import fixture_feeds  # type: ignore[import-not-found,unused-ignore]

            _hubs[key] = Hub(*fixture_feeds())
        else:
            _hubs[key] = Hub([CoinbaseFeed(), KrakenFeed()])
    return _hubs[key]


def feed_symbol(i: Instrument) -> tuple[str, str] | None:
    """How the venue's feed names this instrument, or None when it has no live feed."""
    if i.source_id in get_settings().disabled_sources:
        return None
    if i.source_id == "coinbase" and i.source_symbol:
        return "coinbase", i.source_symbol
    if i.source_id == "kraken" and i.base_asset:
        return "kraken", f"{i.base_asset.code}/{i.quote_currency}"
    return None


def _event(name: str, data: Any) -> str:
    return f"event: {name}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n"


async def events(
    user_id: uuid.UUID, wanted: dict[tuple[str, str], str], gone: Callable[[], Awaitable[bool]], source: Hub | None = None
) -> AsyncIterator[str]:  # fmt: skip
    """Server-sent events until the browser leaves or the lifetime ends."""
    h, client, loop = source or hub(), Client(wanted), asyncio.get_running_loop()
    end = loop.time() + LIFETIME
    h.users[user_id] += 1
    try:
        await h.join(client)
        yield "retry: 3000\n\n"
        while loop.time() < end and not await gone():
            try:
                await asyncio.wait_for(client.news.wait(), KEEP_ALIVE)
            except TimeoutError:
                yield ": still here\n\n"
                continue
            client.news.clear()
            states, client.states = client.states, {}
            ticks, client.ticks = client.ticks, {}
            for feed, state in states.items():
                yield _event("state", {"source": feed, "state": state})
            if ticks:
                yield _event("ticks", [
                    {
                        "id": instrument, "last": plain(t.last), "bid": plain(t.bid) if t.bid else None,
                        "ask": plain(t.ask) if t.ask else None, "ts": t.ts.astimezone(UTC).isoformat(), "source": feed,
                    }
                    for instrument, (feed, t) in ticks.items()
                ])  # fmt: skip
            await asyncio.sleep(SEND_EVERY)  # newer prices replace waiting ones meanwhile
    finally:
        h.users[user_id] -= 1
        if h.users[user_id] <= 0:
            del h.users[user_id]
        await asyncio.shield(h.leave(client))
