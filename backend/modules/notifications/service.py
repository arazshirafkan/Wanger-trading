"""In-app notifications. ``kind`` and ``params`` are translated by the client."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from backend.core.money import jsonable
from backend.modules.notifications.models import Notification


def notify(
    db: Session,
    user_id: uuid.UUID,
    kind: str,
    *,
    severity: str = "info",
    dedupe: str | None = None,
    **params: Any,
) -> None:
    """At most one notification exists per ``dedupe`` key."""
    db.execute(
        insert(Notification)
        .values(
            id=uuid.uuid4(),
            user_id=user_id,
            kind=kind,
            severity=severity,
            params=jsonable(params),
            dedupe_key=dedupe,
        )
        .on_conflict_do_nothing(index_elements=["user_id", "dedupe_key"])
    )
