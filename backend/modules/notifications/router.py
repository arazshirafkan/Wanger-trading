from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter
from sqlalchemy import func, select, update

from backend.api.deps import CurrentUser, Db
from backend.core.clock import utcnow
from backend.core.schemas import In, Ok, Out
from backend.modules.notifications.models import Notification

router = APIRouter(prefix="/notifications", tags=["notifications"])


class NotificationOut(Out):
    id: uuid.UUID
    created_at: datetime
    kind: str
    severity: str
    params: dict[str, Any]
    read_at: datetime | None


class ListOut(Out):
    unread: int
    items: list[NotificationOut]


class ReadIn(In):
    ids: list[uuid.UUID] | None = None


@router.get("")
def list_notifications(user: CurrentUser, db: Db) -> ListOut:
    mine = Notification.user_id == user.id
    unread = (
        db.scalar(select(func.count()).select_from(Notification).where(mine, Notification.read_at.is_(None)))
        or 0
    )
    rows = db.scalars(select(Notification).where(mine).order_by(Notification.created_at.desc()).limit(50))
    return ListOut(unread=unread, items=[NotificationOut.model_validate(r) for r in rows])


@router.post("/read")
def mark_read(body: ReadIn, user: CurrentUser, db: Db) -> Ok:
    """Mark the given notifications, or all when ``ids`` is omitted."""
    query = update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))
    if body.ids is not None:
        query = query.where(Notification.id.in_(body.ids))
    db.execute(query.values(read_at=utcnow()))
    return Ok()
