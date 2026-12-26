"""REAL provider tests. They need the internet and are never part of the required checks.

Run with: pytest -m external
"""

import os
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from pydantic import SecretStr

from backend.adapters.market import (
    CoinbaseProvider,
    FrankfurterRates,
    FredProvider,
    KrakenProvider,
    TwelveDataProvider,
)

pytestmark = pytest.mark.external


@pytest.mark.parametrize(
    ("provider", "symbol", "timeframe", "days"),
    [
        (CoinbaseProvider, "BTC-USD", "1h", 3),
        (KrakenProvider, "EURUSD", "1h", 7),
        (FredProvider, "SP500", "1d", 30),
    ],
)
def test_candles_and_quote(provider, symbol, timeframe, days):
    p = provider()
    now = datetime.now(UTC)
    candles = p.get_historical_candles(symbol, timeframe, now - timedelta(days=days), now)
    assert len(candles) > 5
    assert all(c.low <= min(c.open, c.close) <= max(c.open, c.close) <= c.high for c in candles)
    assert [c.ts for c in candles] == sorted({c.ts for c in candles})
    assert p.get_quote(symbol).last > 0


def test_reference_rate():
    on, rate = FrankfurterRates().get_rate("EUR", "USD", datetime.now(UTC).date())
    assert 0.5 < rate < 2 and (datetime.now(UTC).date() - on).days < 8


def test_twelve_data():
    """With the operator's key if there is one, else with the public "demo" key, which serves a few symbols only."""
    p = TwelveDataProvider(os.environ.get("WANGER_TWELVE_DATA_API_KEY") or "demo")
    now = datetime.now(UTC)
    quote, candles = (
        p.get_quote("AAPL"),
        p.get_historical_candles("AAPL", "1d", now - timedelta(days=30), now),
    )
    assert quote.last > 0 and timedelta(0) <= now - quote.ts < timedelta(days=6)
    assert len(candles) > 10
    assert all(0 < c.low <= min(c.open, c.close) <= max(c.open, c.close) <= c.high for c in candles)


def test_google_refuses_an_unknown_client(monkeypatch):
    """Google's real discovery document, keys and token endpoint. A real sign-in needs the operator's client."""
    from backend import check_services
    from backend.core.config import get_settings
    from backend.modules.identity import oidc

    s = get_settings()
    monkeypatch.setattr(s, "google_client_id", "unknown.apps.googleusercontent.com")
    monkeypatch.setattr(s, "google_client_secret", SecretStr("wrong"))
    provider = oidc.get_provider("google")
    url, _ = oidc.begin(provider, None)
    assert url.startswith("https://accounts.google.com/")
    with httpx.Client(timeout=10) as client:
        assert client.get(oidc.metadata(client, provider)["jwks_uri"]).json()["keys"]
    with pytest.raises(RuntimeError, match="invalid_client"):
        check_services.google()
