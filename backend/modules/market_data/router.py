from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse

from backend.api.deps import CurrentUser, Db
from backend.core.errors import RateLimitedError
from backend.core.money import jsonable
from backend.core.schemas import Dec, Out
from backend.modules.instruments.service import get_instrument
from backend.modules.market_data import calendars, macro, service, stream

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
    fallback: bool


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
    fallback: bool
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


@router.get("/macro")
def macro_context(_: CurrentUser, db: Db) -> list[dict[str, Any]]:
    """Published economic figures with their date, unit and source."""
    return [dict(jsonable(x)) for x in macro.snapshot(db)]


class StreamPlan:
    """Resolved in a thread with a database session that is closed before the stream begins."""

    def __init__(
        self, user: CurrentUser, db: Db, ids: Annotated[str, Query(min_length=32, max_length=2000)]
    ) -> None:
        self.user_id = user.id
        self.wanted: dict[tuple[str, str], str] = {}
        self.without: list[str] = []
        for text in dict.fromkeys(ids.split(",")[:50]):
            try:
                instrument = get_instrument(db, user.id, uuid.UUID(text))
            except ValueError:
                continue
            if (key := stream.feed_symbol(instrument)) is None:
                self.without.append(text)
            else:
                self.wanted[key] = text


@router.get("/stream", response_class=StreamingResponse)
async def live(request: Request, plan: Annotated[StreamPlan, Depends(scope="function")]) -> StreamingResponse:
    """Server-sent events: ``ticks`` with new prices and ``state`` when a venue's line goes up or down."""
    if stream.hub().users[plan.user_id] >= stream.MAX_PER_USER:
        raise RateLimitedError("too_many_streams", "too many live connections", max=stream.MAX_PER_USER)
    body = stream.events(plan.user_id, plan.wanted, request.is_disconnected)
    # X-Accel-Buffering tells proxies to pass every event on at once.
    return StreamingResponse(body, media_type="text/event-stream", headers={"x-accel-buffering": "no"})


@router.get("/{instrument_id}/quality")
def data_quality(
    instrument_id: uuid.UUID, user: CurrentUser, db: Db, timeframe: Timeframe = "1d"
) -> dict[str, Any]:
    return dict(jsonable(service.quality(db, get_instrument(db, user.id, instrument_id), timeframe)))


@router.get("/{instrument_id}/quote")
def quote(instrument_id: uuid.UUID, user: CurrentUser, db: Db) -> QuoteOut:
    return QuoteOut.model_validate(
        service.get_quote(db, get_instrument(db, user.id, instrument_id), allow_fallback=True)
    )


@router.get("/{instrument_id}/candles")
def candles(
    instrument_id: uuid.UUID, user: CurrentUser, db: Db, timeframe: Timeframe = "1d",
    limit: Annotated[int, Query(ge=1, le=2000)] = 300, start: datetime | None = None, end: datetime | None = None,
) -> CandlesOut:  # fmt: skip
    series = service.get_candles(
        db,
        get_instrument(db, user.id, instrument_id),
        timeframe,
        start=start,
        end=end,
        limit=limit,
        allow_fallback=True,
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
