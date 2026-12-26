"""Market-data adapters. All were verified against the live services (docs/MARKET_DATA_SPEC.md)."""

from __future__ import annotations

import csv
import io
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from backend.adapters.base import (
    TIMEFRAMES,
    ProviderCandle,
    ProviderError,
    ProviderInfo,
    ProviderInstrument,
    ProviderQuote,
)
from backend.adapters.http import HttpSource
from backend.core.clock import utcnow


def _dec(value: Any) -> Decimal:
    try:
        number = Decimal(str(value))
    except InvalidOperation as exc:
        raise ProviderError("invalid number") from exc
    if not number.is_finite():
        raise ProviderError("invalid number")
    return number


def _guard[T](parse: Callable[[], T]) -> T:
    """A provider changing its response shape is a provider failure, not a crash."""
    try:
        return parse()
    except (KeyError, IndexError, TypeError, ValueError, AttributeError) as exc:
        raise ProviderError(f"unexpected response: {type(exc).__name__}") from exc


def aggregate(candles: list[ProviderCandle], seconds: int) -> list[ProviderCandle]:
    """Combine finer candles into UTC-aligned buckets."""
    buckets: dict[int, list[ProviderCandle]] = {}
    for c in sorted(candles, key=lambda x: x.ts):
        buckets.setdefault(int(c.ts.timestamp()) // seconds * seconds, []).append(c)
    out = []
    for start, items in sorted(buckets.items()):
        volumes = [c.volume for c in items]
        out.append(
            ProviderCandle(
                datetime.fromtimestamp(start, UTC),
                items[0].open,
                max(c.high for c in items),
                min(c.low for c in items),
                items[-1].close,
                None
                if any(v is None for v in volumes)
                else sum((v for v in volumes if v is not None), Decimal(0)),
            )
        )
    return out


class CoinbaseProvider(HttpSource):
    """Coinbase Exchange public REST API. No key required."""

    pace = (5.0, 10)
    info = ProviderInfo(
        id="coinbase",
        name="Coinbase Exchange",
        asset_classes=("crypto",),
        timeframes=("1m", "5m", "15m", "1h", "4h", "1d"),
        requires_key=False,
        realtime=True,
        price_kind="ohlc",
        delay_note="real-time snapshot, polled",
        terms_url="https://www.coinbase.com/legal/market_data",
        attribution="Coinbase",
    )

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        super().__init__("https://api.exchange.coinbase.com", transport=transport)

    def get_instrument(self, symbol: str) -> ProviderInstrument:
        p = self.json(f"/products/{symbol}")

        def parse() -> ProviderInstrument:
            return ProviderInstrument(
                symbol=p["id"],
                name=f"{p['base_currency']} / {p['quote_currency']}",
                asset_class="crypto",
                base=p["base_currency"],
                quote=p["quote_currency"],
                tick_size=_dec(p["quote_increment"]),
                quantity_step=_dec(p["base_increment"]),
                min_quantity=_dec(p["base_increment"]),
                min_notional=_dec(p["min_market_funds"]),
                status="trading" if p["status"] == "online" and not p["trading_disabled"] else "halted",
            )

        return _guard(parse)

    def get_quote(self, symbol: str) -> ProviderQuote:
        t = self.json(f"/products/{symbol}/ticker")
        return _guard(
            lambda: ProviderQuote(
                last=_dec(t["price"]),
                ts=datetime.fromisoformat(t["time"][:26].rstrip("Z") + "+00:00"),
                bid=_dec(t["bid"]),
                ask=_dec(t["ask"]),
                volume_24h=_dec(t["volume"]),
            )
        )

    def get_historical_candles(
        self, symbol: str, timeframe: str, start: datetime, end: datetime
    ) -> list[ProviderCandle]:
        native = "1h" if timeframe == "4h" else timeframe
        seconds = TIMEFRAMES[native]
        out: dict[datetime, ProviderCandle] = {}
        cursor = start
        while cursor < end:
            stop = min(cursor + timedelta(seconds=seconds * 299), end)
            rows = self.json(
                f"/products/{symbol}/candles",
                {"granularity": seconds, "start": cursor.isoformat(), "end": stop.isoformat()},
            )

            def parse(rows: Any = rows) -> None:
                for ts, low, high, open_, close, volume in rows:
                    when = datetime.fromtimestamp(int(ts), UTC)
                    out[when] = ProviderCandle(
                        when, _dec(open_), _dec(high), _dec(low), _dec(close), _dec(volume)
                    )

            _guard(parse)
            cursor = stop
        candles = [out[k] for k in sorted(out)]
        return aggregate(candles, TIMEFRAMES["4h"]) if timeframe == "4h" else candles

    def get_market_status(self, symbol: str) -> str:
        return "open" if self.get_instrument(symbol).status == "trading" else "halted"

    def get_provider_status(self) -> bool:
        self.json("/time")
        return True


class KrakenProvider(HttpSource):
    """Kraken public REST API, used for fiat pairs with real bid/ask. No key required."""

    pace = (1.0, 8)
    info = ProviderInfo(
        id="kraken",
        name="Kraken",
        asset_classes=("forex", "crypto"),
        timeframes=("1m", "5m", "15m", "1h", "4h", "1d"),
        requires_key=False,
        realtime=True,
        price_kind="ohlc",
        delay_note="real-time snapshot, polled; history limited to the last 720 bars",
        terms_url="https://www.kraken.com/legal",
        attribution="Kraken",
    )

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        super().__init__("https://api.kraken.com", transport=transport)

    def _call(self, method: str, params: dict[str, Any] | None = None) -> Any:
        data = self.json(f"/0/public/{method}", params)
        if data.get("error"):
            raise ProviderError(str(data["error"][0])[:120])
        return _guard(lambda: data["result"])

    def _only(self, result: dict[str, Any]) -> Any:
        return _guard(lambda: next(v for k, v in result.items() if k != "last"))

    def get_instrument(self, symbol: str) -> ProviderInstrument:
        p = self._only(self._call("AssetPairs", {"pair": symbol}))

        def parse() -> ProviderInstrument:
            base, quote = p["wsname"].split("/")
            step = Decimal(1).scaleb(-int(p["lot_decimals"]))
            fiat = {"USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD"}
            return ProviderInstrument(
                symbol=p["altname"],
                name=f"{base} / {quote}",
                asset_class="forex" if {base, quote} <= fiat else "crypto",
                base=base,
                quote=quote,
                tick_size=_dec(p["tick_size"]),
                quantity_step=step,
                min_quantity=_dec(p["ordermin"]),
                min_notional=_dec(p.get("costmin", 0)),
                status="trading" if p["status"] == "online" else "halted",
            )

        return _guard(parse)

    def get_quote(self, symbol: str) -> ProviderQuote:
        t = self._only(self._call("Ticker", {"pair": symbol}))
        return _guard(
            lambda: ProviderQuote(
                last=_dec(t["c"][0]),
                ts=utcnow(),  # the endpoint returns current state without a timestamp
                bid=_dec(t["b"][0]),
                ask=_dec(t["a"][0]),
                volume_24h=_dec(t["v"][1]),
            )
        )

    def get_historical_candles(
        self, symbol: str, timeframe: str, start: datetime, end: datetime
    ) -> list[ProviderCandle]:
        rows = self._only(self._call("OHLC", {"pair": symbol, "interval": TIMEFRAMES[timeframe] // 60}))

        def parse() -> list[ProviderCandle]:
            out = []
            for ts, open_, high, low, close, _vwap, volume, _count in rows:
                when = datetime.fromtimestamp(int(ts), UTC)
                if start <= when <= end:
                    out.append(
                        ProviderCandle(when, _dec(open_), _dec(high), _dec(low), _dec(close), _dec(volume))
                    )
            return out

        return _guard(parse)

    def get_market_status(self, symbol: str) -> str:
        return "open" if self.get_instrument(symbol).status == "trading" else "halted"

    def get_provider_status(self) -> bool:
        return bool(self._call("SystemStatus")["status"] == "online")


class FredProvider(HttpSource):
    """FRED public CSV download: daily closes of indices and commodities, one value per day."""

    pace = (2.0, 8)
    info = ProviderInfo(
        id="fred",
        name="FRED, Federal Reserve Bank of St. Louis",
        asset_classes=("index", "commodity"),
        timeframes=("1d",),
        requires_key=False,
        realtime=False,
        price_kind="reference",
        delay_note="end of day, published one or more business days later",
        terms_url="https://fred.stlouisfed.org/legal/",
        attribution="Source: FRED, Federal Reserve Bank of St. Louis",
    )

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        super().__init__("https://fred.stlouisfed.org", transport=transport)

    def _series(self, symbol: str, start: date, end: date) -> list[tuple[date, Decimal]]:
        response = self.get(
            "/graph/fredgraph.csv", {"id": symbol, "cosd": start.isoformat(), "coed": end.isoformat()}
        )

        def parse() -> list[tuple[date, Decimal]]:
            reader = csv.reader(io.StringIO(response.text))
            header = next(reader)
            if len(header) != 2 or header[1] != symbol:
                raise ValueError("unexpected header")
            return [(date.fromisoformat(d), _dec(v)) for d, v in reader if v not in ("", ".")]

        return _guard(parse)

    def observations(self, series: str, start: date) -> list[tuple[date, Decimal]]:
        """Raw values of an economic series; unlike prices they may be zero or negative."""
        return self._series(series, start, utcnow().date())

    def get_instrument(self, symbol: str) -> ProviderInstrument:
        raise ProviderError("FRED series carry no trading metadata")

    def get_quote(self, symbol: str) -> ProviderQuote:
        today = utcnow().date()
        rows = self._series(symbol, today - timedelta(days=21), today)
        if not rows:
            raise ProviderError("no recent observation")
        day, value = rows[-1]
        return ProviderQuote(last=value, ts=datetime.combine(day, time(21), UTC))

    def get_historical_candles(
        self, symbol: str, timeframe: str, start: datetime, end: datetime
    ) -> list[ProviderCandle]:
        if timeframe != "1d":
            raise ProviderError("only daily data is available")
        rows = self._series(symbol, start.date(), end.date())
        # One observation per day: O=H=L=C, flagged to the UI through price_kind="reference".
        return [ProviderCandle(datetime.combine(d, time(), UTC), v, v, v, v, None) for d, v in rows if v > 0]

    def get_market_status(self, symbol: str) -> str:
        return "unknown"

    def get_provider_status(self) -> bool:
        self.get_quote("DCOILWTICO")
        return True


class TwelveDataProvider(HttpSource):
    """Twelve Data: stocks and ETFs. Needs a free API key supplied by the operator."""

    pace = (8 / 60, 8)
    info = ProviderInfo(
        id="twelve_data",
        name="Twelve Data",
        asset_classes=("stock", "etf"),
        timeframes=("1m", "5m", "15m", "1h", "4h", "1d"),
        requires_key=True,
        realtime=False,
        price_kind="ohlc",
        delay_note="free plan; may be delayed; 8 requests per minute",
        terms_url="https://twelvedata.com/terms",
        attribution="Data by Twelve Data",
    )
    _INTERVAL = {"1m": "1min", "5m": "5min", "15m": "15min", "1h": "1h", "4h": "4h", "1d": "1day"}

    def __init__(self, api_key: str, transport: httpx.BaseTransport | None = None) -> None:
        super().__init__("https://api.twelvedata.com", transport=transport)
        # In a header and not in the address, which proxies and error messages record.
        self._client.headers["Authorization"] = f"apikey {api_key}"

    def _call(self, path: str, **params: Any) -> Any:
        data = self.json(path, params)
        if isinstance(data, dict) and data.get("status") == "error":
            raise ProviderError(f"provider error {data.get('code')}")
        return data

    def get_instrument(self, symbol: str) -> ProviderInstrument:
        q = self._call("/quote", symbol=symbol)
        return _guard(
            lambda: ProviderInstrument(
                symbol=q["symbol"],
                name=q["name"],
                asset_class="stock",
                base=None,
                quote=q["currency"],
                tick_size=Decimal("0.01"),
                quantity_step=Decimal(1),
                min_quantity=Decimal(1),
                min_notional=Decimal(0),
                status="trading",
            )
        )

    def get_quote(self, symbol: str) -> ProviderQuote:
        q = self._call("/quote", symbol=symbol)
        return _guard(
            lambda: ProviderQuote(
                last=_dec(q["close"]),
                ts=datetime.fromtimestamp(int(q.get("last_quote_at") or q["timestamp"]), UTC),
                volume_24h=_dec(q["volume"]) if q.get("volume") else None,
            )
        )

    def get_historical_candles(
        self, symbol: str, timeframe: str, start: datetime, end: datetime
    ) -> list[ProviderCandle]:
        data = self._call(
            "/time_series",
            symbol=symbol,
            interval=self._INTERVAL[timeframe],
            start_date=start.strftime("%Y-%m-%d %H:%M:%S"),
            end_date=end.strftime("%Y-%m-%d %H:%M:%S"),
            timezone="UTC",
            outputsize=5000,
        )

        def parse() -> list[ProviderCandle]:
            out = []
            for v in reversed(data["values"]):
                when = datetime.fromisoformat(v["datetime"]).replace(tzinfo=UTC)
                volume = _dec(v["volume"]) if v.get("volume") else None
                out.append(
                    ProviderCandle(
                        when, _dec(v["open"]), _dec(v["high"]), _dec(v["low"]), _dec(v["close"]), volume
                    )
                )
            return out

        return _guard(parse)

    def get_market_status(self, symbol: str) -> str:
        return "open" if self._call("/quote", symbol=symbol).get("is_market_open") else "closed"

    def get_provider_status(self) -> bool:
        self._call("/api_usage")
        return True


class FrankfurterRates(HttpSource):
    """ECB daily reference rates, used only for currency conversion."""

    id = "ecb"
    name = "European Central Bank reference rates (via Frankfurter)"

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        super().__init__("https://api.frankfurter.dev", transport=transport)

    def get_rate(self, base: str, quote: str, on: date) -> tuple[date, Decimal]:
        path = "/v1/latest" if on >= utcnow().date() else f"/v1/{on.isoformat()}"
        data = self.json(path, {"base": base, "symbols": quote})
        return _guard(lambda: (date.fromisoformat(data["date"]), _dec(data["rates"][quote])))
