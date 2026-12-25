from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from backend.api.deps import CurrentUser, Db
from backend.core.clock import utcnow
from backend.core.errors import NotFoundError
from backend.core.schemas import In, Ok, Out
from backend.modules.learning import service
from backend.modules.learning.models import LearningInsight, LessonProgress

router = APIRouter(prefix="/learning", tags=["learning"])


class InsightOut(Out):
    id: uuid.UUID
    created_at: datetime
    code: str
    severity: str
    confidence: str
    sample_size: int
    p_value: float | None
    method: str
    params: dict[str, Any]
    evidence: list[str]
    dismissed: bool


class InsightsOut(Out):
    trades: int
    minimum: int
    reason: str | None
    insights: list[InsightOut]


class DismissIn(In):
    dismissed: bool


@router.get("/insights")
def insights(user: CurrentUser, db: Db) -> InsightsOut:
    status = service.refresh(db, user)
    rows = db.scalars(
        select(LearningInsight)
        .where(LearningInsight.user_id == user.id)
        .order_by(LearningInsight.dismissed, LearningInsight.created_at.desc())
    )
    return InsightsOut(**status, insights=[InsightOut.model_validate(r) for r in rows])


@router.patch("/insights/{insight_id}")
def dismiss(insight_id: uuid.UUID, body: DismissIn, user: CurrentUser, db: Db) -> InsightOut:
    row = db.scalar(
        select(LearningInsight).where(LearningInsight.id == insight_id, LearningInsight.user_id == user.id)
    )
    if row is None:
        raise NotFoundError("insight")
    row.dismissed = body.dismissed
    db.flush()
    return InsightOut.model_validate(row)


@router.get("/lessons")
def lessons(user: CurrentUser, db: Db) -> list[dict[str, Any]]:
    done = {
        p.lesson: p.completed_at
        for p in db.scalars(select(LessonProgress).where(LessonProgress.user_id == user.id))
    }
    return [{**item, "completed_at": done.get(item["id"])} for item in service.LESSONS]


@router.post("/lessons/{lesson_id}/complete")
def complete(lesson_id: str, user: CurrentUser, db: Db) -> Ok:
    if lesson_id not in {item["id"] for item in service.LESSONS}:
        raise NotFoundError("lesson")
    db.execute(
        insert(LessonProgress)
        .values(user_id=user.id, lesson=lesson_id, completed_at=utcnow())
        .on_conflict_do_nothing()
    )
    return Ok()
