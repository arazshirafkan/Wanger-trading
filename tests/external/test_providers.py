"""REAL provider tests. They need the internet and are never part of the required checks.

Run with: pytest -m external
"""

from datetime import UTC, datetime, timedelta

import pytest

from backend.adapters.market import CoinbaseProvider, FrankfurterRates, FredProvider, KrakenProvider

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
