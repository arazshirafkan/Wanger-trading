from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Query

from backend.api.deps import CurrentUser, Db
from backend.core.cache import SharedResult
from backend.core.money import jsonable
from backend.modules.analysis import indicators, service
from backend.modules.instruments.service import get_instrument
from backend.modules.market_data.router import Timeframe

router = APIRouter(prefix="/analysis", tags=["analysis"])
# The sheet depends on public prices only and names its time, so everybody may read the same one briefly.
recent: SharedResult[dict[str, Any]] = SharedResult(seconds=10)


@router.get("/indicators")
def catalogue(_: CurrentUser) -> list[dict[str, Any]]:
    """Every indicator with its parameters, their allowed ranges and the data it needs."""
    return indicators.describe()


@router.get("/{instrument_id}")
def analysis(
    instrument_id: uuid.UUID, user: CurrentUser, db: Db, timeframe: Timeframe = "1d"
) -> dict[str, Any]:
    instrument = get_instrument(db, user.id, instrument_id)  # checks access before anything shared is shown

    def compute() -> dict[str, Any]:
        return dict(jsonable(service.analyse(db, instrument, timeframe)))

    return recent.get((instrument.id, timeframe), compute)


@router.get("/{instrument_id}/series")
def series(
    instrument_id: uuid.UUID, user: CurrentUser, db: Db, names: Annotated[str, Query(min_length=2, max_length=400)],
    timeframe: Timeframe = "1d", limit: Annotated[int, Query(ge=10, le=2000)] = 400,
) -> dict[str, Any]:  # fmt: skip
    instrument = get_instrument(db, user.id, instrument_id)
    return dict(jsonable(service.indicator_series(db, instrument, timeframe, names, limit)))


@router.get("/{instrument_id}/volume-profile")
def profile(
    instrument_id: uuid.UUID, user: CurrentUser, db: Db, timeframe: Timeframe = "1d",
    limit: Annotated[int, Query(ge=30, le=1000)] = 250,
) -> dict[str, Any]:  # fmt: skip
    return dict(
        jsonable(service.volume_profile(db, get_instrument(db, user.id, instrument_id), timeframe, limit))
    )
