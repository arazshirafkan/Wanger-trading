"""Builds the configured providers. A provider that lacks its key is simply not available."""

from __future__ import annotations

from functools import lru_cache

from backend.adapters.base import MarketDataProvider, ProviderInfo
from backend.adapters.market import (
    CoinbaseProvider,
    FrankfurterRates,
    FredProvider,
    KrakenProvider,
    TwelveDataProvider,
)
from backend.core.config import get_settings

KNOWN: tuple[ProviderInfo, ...] = (
    CoinbaseProvider.info,
    KrakenProvider.info,
    FredProvider.info,
    TwelveDataProvider.info,
)


@lru_cache
def providers() -> dict[str, MarketDataProvider]:
    settings = get_settings()
    if settings.market_data_fixture:  # Settings refuses this flag outside WANGER_ENV=test
        from tests.fixture_provider import fixture_providers  # type: ignore[import-not-found,unused-ignore]

        return fixture_providers()
    found: dict[str, MarketDataProvider] = {
        "coinbase": CoinbaseProvider(),
        "kraken": KrakenProvider(),
        "fred": FredProvider(),
    }
    if settings.twelve_data_api_key:
        found["twelve_data"] = TwelveDataProvider(settings.twelve_data_api_key.get_secret_value())
    return {name: p for name, p in found.items() if name not in settings.disabled_sources}


@lru_cache
def fx_source() -> FrankfurterRates:
    if get_settings().market_data_fixture:
        from tests.fixture_provider import fixture_fx  # type: ignore[import-not-found,unused-ignore]

        return fixture_fx()
    return FrankfurterRates()
