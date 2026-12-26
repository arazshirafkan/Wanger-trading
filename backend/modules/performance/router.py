from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Query

from backend.api.deps import CurrentUser, Db
from backend.core.money import jsonable
from backend.core.schemas import PosDec
from backend.modules.journal.router import Filters
from backend.modules.performance import service
from backend.modules.strategies.service import get_strategy

router = APIRouter(prefix="/performance", tags=["performance"])


class PerformanceQuery(Filters):
    starting_equity: PosDec | None = None


@router.get("")
def performance(user: CurrentUser, db: Db, q: Annotated[PerformanceQuery, Query()]) -> dict[str, Any]:
    return dict(
        jsonable(service.report(db, user, q.model_dump(exclude={"starting_equity"}), q.starting_equity))
    )


@router.get("/compare")
def compare(
    user: CurrentUser, db: Db, strategy_id: Annotated[list[uuid.UUID], Query(min_length=1, max_length=10)]
) -> list[dict[str, Any]]:
    for i in strategy_id:
        get_strategy(db, user.id, i)
    return [dict(jsonable(r)) for r in service.compare_strategies(db, user, strategy_id)]
