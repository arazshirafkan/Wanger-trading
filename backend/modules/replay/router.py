from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Query
from pydantic import Field
from sqlalchemy import func, select

from backend.api.deps import CurrentUser, Db
from backend.core.schemas import In, Page
from backend.modules.decisions.models import TradeThesis
from backend.modules.decisions.router import DecisionOut
from backend.modules.decisions.service import get_thesis
from backend.modules.replay import service

router = APIRouter(prefix="/replay", tags=["decision replay"])


class ReviewIn(In):
    decision_rating: int | None = Field(default=None, ge=1, le=5)
    execution_rating: int | None = Field(default=None, ge=1, le=5)
    lessons: str = Field(default="", max_length=10_000)


@router.get("")
def list_replays(
    user: CurrentUser,
    db: Db,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[DecisionOut]:
    query = select(TradeThesis).where(TradeThesis.user_id == user.id, TradeThesis.snapshot.has())
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(TradeThesis.created_at.desc()).limit(limit).offset(offset))
    return Page(items=[DecisionOut.of(t) for t in rows], total=total)


@router.get("/{thesis_id}")
def replay(thesis_id: uuid.UUID, user: CurrentUser, db: Db) -> dict[str, Any]:
    return service.build(db, get_thesis(db, user.id, thesis_id))


@router.put("/{thesis_id}/review")
def review(thesis_id: uuid.UUID, body: ReviewIn, user: CurrentUser, db: Db) -> dict[str, Any]:
    thesis = get_thesis(db, user.id, thesis_id)
    service.save_review(db, user.id, thesis, body.model_dump())
    return service.build(db, thesis)
