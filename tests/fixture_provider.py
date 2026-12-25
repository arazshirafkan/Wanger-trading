"""TEST-ONLY deterministic market. Settings refuse to load it unless WANGER_ENV=test.

Prices are a pure function of time, so results are reproducible. ``OVERRIDES`` lets a test set
an exact quote, and ``DOWN`` makes a provider fail.
"""

from __future__ import annotations

import math
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from backend.adapters.base import TIMEFRAMES, ProviderCandle, ProviderError, ProviderInstrument, ProviderQuote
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
