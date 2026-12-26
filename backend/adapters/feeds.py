"""Live price feeds over WebSocket. Each class only knows its venue's messages; ``stream.Hub`` runs the connection."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class Tick:
    symbol: str
    last: Decimal
    bid: Decimal | None
    ask: Decimal | None
    ts: datetime


class Feed(Protocol):
    id: str
    url: str

    def subscribe(self, symbols: Iterable[str]) -> str: ...
    def unsubscribe(self, symbols: Iterable[str]) -> str: ...
    def parse(self, raw: str | bytes) -> list[Tick]: ...


def _price(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() and number > 0 else None


def _time(value: str) -> datetime:
    """RFC 3339 with up to nine decimals, of which Python keeps six."""
    return datetime.fromisoformat(re.sub(r"(\.\d{6})\d+", r"\1", value).replace("Z", "+00:00"))


def _tick(symbol: Any, last: Any, bid: Any, ask: Any, ts: Any) -> Tick | None:
    price = _price(last)
    if not isinstance(symbol, str) or price is None or not isinstance(ts, str):
        return None
    try:
        return Tick(symbol, price, _price(bid), _price(ask), _time(ts))
    except ValueError:
        return None


class CoinbaseFeed:
    id, url = "coinbase", "wss://ws-feed.exchange.coinbase.com"

    def _message(self, kind: str, symbols: Iterable[str]) -> str:
        # "ticker_batch" sends at most one update per product every five seconds; "ticker" sends every trade.
        return json.dumps({"type": kind, "product_ids": sorted(symbols), "channels": ["ticker", "heartbeat"]})

    def subscribe(self, symbols: Iterable[str]) -> str:
        return self._message("subscribe", symbols)

    def unsubscribe(self, symbols: Iterable[str]) -> str:
        return self._message("unsubscribe", symbols)

    def parse(self, raw: str | bytes) -> list[Tick]:
        m = json.loads(raw)
        if not isinstance(m, dict) or m.get("type") != "ticker":
            return []
        tick = _tick(m.get("product_id"), m.get("price"), m.get("best_bid"), m.get("best_ask"), m.get("time"))
        return [tick] if tick else []


class KrakenFeed:
    """Version 2 of the API, whose symbols are written with a slash: ``EUR/USD``."""

    id, url = "kraken", "wss://ws.kraken.com/v2"

    def _message(self, method: str, symbols: Iterable[str]) -> str:
        return json.dumps(
            {
                "method": method,
                "params": {"channel": "ticker", "symbol": sorted(symbols), "event_trigger": "bbo"},
            }
        )

    def subscribe(self, symbols: Iterable[str]) -> str:
        return self._message("subscribe", symbols)

    def unsubscribe(self, symbols: Iterable[str]) -> str:
        return self._message("unsubscribe", symbols)

    def parse(self, raw: str | bytes) -> list[Tick]:
        m = json.loads(raw, parse_float=Decimal)
        if not isinstance(m, dict) or m.get("channel") != "ticker" or not isinstance(m.get("data"), list):
            return []
        found = [
            _tick(d.get("symbol"), d.get("last"), d.get("bid"), d.get("ask"), d.get("timestamp"))
            for d in m["data"]
            if isinstance(d, dict)
        ]
        return [t for t in found if t]
