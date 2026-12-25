from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from backend.api.deps import CurrentUser, Db
from backend.core.schemas import Dec, Out
from backend.modules.instruments.service import get_instrument
from backend.modules.market_data import calendars, service

router = APIRouter(prefix="/market", tags=["market data"])
Timeframe = Literal["1m", "5m", "15m", "1h", "4h", "1d"]


class QuoteOut(Out):
    bid: Dec | None
    ask: Dec | None
    last: Dec
    volume_24h: Dec | None
    source: str
    provider_ts: datetime
    fetched_at: datetime
    freshness: str
    market_open: bool | None
    tradable: bool
    error: str | None


class CandleOut(Out):
    ts: datetime
    open: Dec
    high: Dec
    low: Dec
    close: Dec
    volume: Dec | None
    is_closed: bool


class CandlesOut(Out):
    source: str
    timeframe: str
    fetched_at: datetime | None
    freshness: str
    expected_bars: int
    missing_bars: int
    price_kind: str
    error: str | None
    candles: list[CandleOut]


class SourceOut(Out):
    id: str
    name: str
    asset_classes: list[str]
    configured: bool
    requires_key: bool
    realtime: bool
    price_kind: str
    delay_note: str
    terms_url: str
    attribution: str
    status: str
    last_success_at: datetime | None
    last_error_at: datetime | None
    last_error: str | None
    latency_ms: int | None


class StatusOut(Out):
    calendar: str
    is_open: bool | None
    next_open: datetime | None
    provider_status: str | None


@router.get("/sources")
def sources(_: CurrentUser, db: Db) -> list[SourceOut]:
    return [SourceOut.model_validate(s) for s in service.source_status(db)]


@router.get("/{instrument_id}/quote")
def quote(instrument_id: uuid.UUID, user: CurrentUser, db: Db) -> QuoteOut:
    return QuoteOut.model_validate(service.get_quote(db, get_instrument(db, user.id, instrument_id)))


@router.get("/{instrument_id}/candles")
def candles(
    instrument_id: uuid.UUID, user: CurrentUser, db: Db, timeframe: Timeframe = "1d",
    limit: Annotated[int, Query(ge=1, le=2000)] = 300, start: datetime | None = None, end: datetime | None = None,
) -> CandlesOut:  # fmt: skip
    series = service.get_candles(
        db, get_instrument(db, user.id, instrument_id), timeframe, start=start, end=end, limit=limit
    )
    return CandlesOut.model_validate(series)


@router.get("/{instrument_id}/status")
def status(instrument_id: uuid.UUID, user: CurrentUser, db: Db) -> StatusOut:
    from backend.core.clock import utcnow

    row, now = get_instrument(db, user.id, instrument_id), utcnow()
    states = {s["id"]: s["status"] for s in service.source_status(db)}
    return StatusOut(
        calendar=row.exchange.calendar,
        is_open=calendars.is_open(row.exchange.calendar, now),
        next_open=calendars.next_open(row.exchange.calendar, now),
        provider_status=states.get(row.source_id or ""),
    )
