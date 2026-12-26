"""Provider ports. Business code depends on these types, never on a concrete vendor."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Protocol

TIMEFRAMES: dict[str, int] = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}


class ProviderError(Exception):
    """The provider could not answer. Callers must surface this, never fill in data."""


@dataclass(frozen=True, slots=True)
class ProviderCandle:
    ts: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal | None


@dataclass(frozen=True, slots=True)
class ProviderQuote:
    last: Decimal
    ts: datetime
    bid: Decimal | None = None
    ask: Decimal | None = None
    volume_24h: Decimal | None = None


@dataclass(frozen=True, slots=True)
class ProviderInstrument:
    symbol: str
    name: str
    asset_class: str
    base: str | None
    quote: str
    tick_size: Decimal
    quantity_step: Decimal
    min_quantity: Decimal
    min_notional: Decimal
    status: str


@dataclass(frozen=True, slots=True)
class ProviderInfo:
    """Static, documented facts shown next to the data (see docs/MARKET_DATA_SPEC.md)."""

    id: str
    name: str
    asset_classes: tuple[str, ...]
    timeframes: tuple[str, ...]
    requires_key: bool
    realtime: bool
    # "ohlc" is traded prices; "reference" is a single daily fixing with no intraday range.
    price_kind: str
    delay_note: str
    terms_url: str
    attribution: str


class MarketDataProvider(Protocol):
    info: ProviderInfo

    def get_instrument(self, symbol: str) -> ProviderInstrument: ...
    def get_quote(self, symbol: str) -> ProviderQuote: ...
    def get_historical_candles(
        self, symbol: str, timeframe: str, start: datetime, end: datetime
    ) -> list[ProviderCandle]: ...
    def get_market_status(self, symbol: str) -> str: ...
    def get_provider_status(self) -> bool: ...
