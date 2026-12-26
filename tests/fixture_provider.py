"""TEST-ONLY deterministic market. Settings refuse to load it unless WANGER_ENV=test.

Prices are a pure function of time, so results are reproducible. ``OVERRIDES`` lets a test set
an exact quote, and ``DOWN`` makes a provider fail.
"""

from __future__ import annotations

import asyncio
import json
import math
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from backend.adapters.base import TIMEFRAMES, ProviderCandle, ProviderError, ProviderInstrument, ProviderQuote
from backend.adapters.feeds import CoinbaseFeed, KrakenFeed
from backend.adapters.market import CoinbaseProvider, FredProvider, KrakenProvider, TwelveDataProvider
from backend.core.clock import utcnow

OVERRIDES: dict[str, ProviderQuote] = {}
DOWN: set[str] = set()
BASE = {
    "BTC-USD": 50_000.0,
    "ETH-USD": 2_500.0,
    "BTC-EUR": 46_000.0,
    "EURUSD": 1.08,
    "USDJPY": 150.0,
    "SP500": 7000.0,
}
FX = {"USD": 1.0, "EUR": 1.10, "GBP": 1.30, "JPY": 0.0065, "CHF": 1.15, "CAD": 0.72, "AUD": 0.66}


def price(symbol: str, ts: float) -> float:
    phase = sum(map(ord, symbol))
    day = ts / 86400
    return BASE.get(symbol, 100.0) * math.exp(
        0.10 * math.sin(day / 9 + phase) + 0.03 * math.sin(day * 2.1 + phase) + 0.004 * math.sin(day * 37)
    )


def _dec(x: float) -> Decimal:
    return Decimal(repr(round(x, 5)))


class FixtureProvider:
    def __init__(self, info) -> None:
        self.info = replace(info, requires_key=False)

    def observations(self, series: str, start: date) -> list[tuple[date, Decimal]]:
        self._check()
        today = utcnow().date()
        first = date(start.year, start.month, 1) if start.day > 1 else start
        days = (first + timedelta(days=i) for i in range((today - first).days))
        monthly = series in ("CPIAUCSL", "UNRATE")
        # Fixture values: they rise by one hundredth a day from 100, or from 4 for rates.
        base = 100 if series in ("CPIAUCSL", "DTWEXBGS") else 4
        return [
            (d, Decimal(base) + Decimal((d - date(2020, 1, 1)).days) / 100)
            for d in days
            if not monthly or d.day == 1
        ]

    def _check(self) -> None:
        if self.info.id in DOWN:
            raise ProviderError("fixture provider is down")

    def get_instrument(self, symbol: str) -> ProviderInstrument:
        self._check()
        if symbol == "NOPE":
            raise ProviderError("HTTP 404")
        return ProviderInstrument(
            symbol,
            symbol,
            "crypto",
            symbol.split("-")[0],
            "USD",
            Decimal("0.01"),
            Decimal("0.001"),
            Decimal("0.001"),
            Decimal(1),
            "trading",
        )

    def get_quote(self, symbol: str) -> ProviderQuote:
        self._check()
        if symbol in OVERRIDES:
            q = OVERRIDES[symbol]
            return replace(q, ts=utcnow()) if q.ts == datetime.min.replace(tzinfo=UTC) else q
        last = price(symbol, utcnow().timestamp())
        when = utcnow() if self.info.realtime else utcnow() - timedelta(days=2)
        return ProviderQuote(_dec(last), when, _dec(last * 0.9999), _dec(last * 1.0001), Decimal(1_000_000))

    def get_historical_candles(
        self, symbol: str, timeframe: str, start: datetime, end: datetime
    ) -> list[ProviderCandle]:
        self._check()
        span = TIMEFRAMES[timeframe]
        out, t = [], math.ceil(start.timestamp() / span) * span
        while t <= end.timestamp():
            a, b = price(symbol, t), price(symbol, t + span)
            if self.info.price_kind == "reference":  # one price a day and no volume, like the real source
                out.append(ProviderCandle(datetime.fromtimestamp(t, UTC), *(_dec(b),) * 4, None))
                t += span
                continue
            out.append(
                ProviderCandle(
                    datetime.fromtimestamp(t, UTC),
                    _dec(a),
                    _dec(max(a, b) * 1.002),
                    _dec(min(a, b) * 0.998),
                    _dec(b),
                    _dec(1000 + 200 * math.sin(t / span)),
                )
            )
            t += span
        return out

    def get_market_status(self, symbol: str) -> str:
        return "open"

    def get_provider_status(self) -> bool:
        self._check()
        return True


class FixtureFx:
    id = "ecb"

    def get_rate(self, base: str, quote: str, on: date) -> tuple[date, Decimal]:
        if "ecb" in DOWN or base not in FX or quote not in FX:
            raise ProviderError("fixture has no rate")
        return on, Decimal(repr(FX[base])) / Decimal(repr(FX[quote]))


def fixture_providers():
    return {
        p.info.id: FixtureProvider(p.info)
        for p in (CoinbaseProvider, KrakenProvider, FredProvider, TwelveDataProvider)
    }


def fixture_fx():
    return FixtureFx()


class FixtureSocket:
    """A venue that sends the fixture price of every subscribed symbol a few times a second."""

    def __init__(self, url: str) -> None:
        self.kraken = "kraken" in url
        self.symbols: set[str] = set()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_) -> None:
        return None

    async def send(self, raw: str) -> None:
        m = json.loads(raw)
        names = m["params"]["symbol"] if self.kraken else m["product_ids"]
        kind = m["method"] if self.kraken else m["type"]
        self.symbols = self.symbols | set(names) if kind == "subscribe" else self.symbols - set(names)

    async def recv(self) -> str:
        await asyncio.sleep(0.1)
        if not self.symbols:
            return json.dumps({"type": "heartbeat", "channel": "heartbeat"})
        name = sorted(self.symbols)[int(utcnow().timestamp() * 10) % len(self.symbols)]
        now = utcnow()
        last = price(name.replace("/", ""), now.timestamp()) * (1 + 0.0002 * math.sin(now.timestamp()))
        bid, ask, ts = str(_dec(last * 0.9999)), str(_dec(last * 1.0001)), now.isoformat()
        if self.kraken:
            row = {"symbol": name, "last": str(_dec(last)), "bid": bid, "ask": ask, "timestamp": ts}
            return json.dumps({"channel": "ticker", "type": "update", "data": [row]})
        return json.dumps(
            {
                "type": "ticker",
                "product_id": name,
                "price": str(_dec(last)),
                "best_bid": bid,
                "best_ask": ask,
                "time": ts,
            }
        )


def fixture_feeds():
    return [CoinbaseFeed(), KrakenFeed()], FixtureSocket


def set_quote(
    symbol: str,
    bid: str,
    ask: str,
    last: str | None = None,
    volume: str | None = "1000000",
    ts: datetime | None = None,
) -> None:
    """Exact quote; without ``ts`` it is always stamped with the current time."""
    OVERRIDES[symbol] = ProviderQuote(
        Decimal(last or bid),
        ts or datetime.min.replace(tzinfo=UTC),
        Decimal(bid),
        Decimal(ask),
        Decimal(volume) if volume else None,
    )
    # Forget the cached quote, so the next read asks the provider.
    from sqlalchemy import delete

    from backend.core.db import session_factory
    from backend.modules.market_data.models import Quote

    with session_factory().begin() as db:
        db.execute(delete(Quote))
