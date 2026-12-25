from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter

from backend.api.deps import CurrentUser, Db
from backend.core.money import jsonable
from backend.modules.instruments.service import get_instrument
from backend.modules.market_data.router import Timeframe
from backend.modules.market_regime import service

router = APIRouter(prefix="/regime", tags=["market regime"])


@router.get("/{instrument_id}")
def regime(
    instrument_id: uuid.UUID,
    user: CurrentUser,
    db: Db,
    timeframe: Timeframe = "1d",
    benchmark_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    benchmark = get_instrument(db, user.id, benchmark_id) if benchmark_id else None
    return dict(
        jsonable(service.analyse(db, get_instrument(db, user.id, instrument_id), timeframe, benchmark))
    )
