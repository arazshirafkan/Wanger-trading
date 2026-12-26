from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from pydantic import Field
from sqlalchemy import func, select

from backend.api.deps import CurrentUser, Db
from backend.core.clock import utcnow
from backend.core.config import get_settings
from backend.core.errors import NotFoundError, ValidationError
from backend.core.schemas import Dec, In, Ok, Out, Page, UtcDatetime
from backend.modules.alerts.models import Alert, AlertEvent
from backend.modules.alerts.service import Condition
from backend.modules.entitlements.service import check_count
from backend.modules.identity.models import User
from backend.modules.instruments.service import get_instrument
from backend.modules.market_data.router import Timeframe
from backend.modules.market_data.service import provider_for

router = APIRouter(prefix="/alerts", tags=["alerts"])


class AlertIn(In):
    instrument_id: uuid.UUID
    name: Annotated[str, Field(min_length=1, max_length=80)]
    timeframe: Timeframe = "1h"
    conditions: Annotated[list[Condition], Field(min_length=1, max_length=5)]
    match: Literal["all", "any"] = "all"
    repeat: bool = False
    cooldown_minutes: Annotated[int, Field(ge=1, le=10080)] = 60
    email: bool = False
    expires_at: UtcDatetime | None = None


class AlertOut(Out):
    id: uuid.UUID
    created_at: datetime
    instrument_id: uuid.UUID
    symbol: str
    name: str
    timeframe: str
    conditions: list[Any]
    match: str
    repeat: bool
    cooldown_minutes: int
    email: bool
    status: str
    expires_at: datetime | None
    is_met: bool
    checked_at: datetime | None
    problem: str | None
    triggered_at: datetime | None
    trigger_count: int

    @classmethod
    def of(cls, a: Alert) -> AlertOut:
        return cls.model_validate(
            {k: getattr(a, k, None) for k in cls.model_fields} | {"symbol": a.instrument.symbol}
        )


class StatusIn(In):
    status: Literal["active", "paused"]


class EventOut(Out):
    id: uuid.UUID
    created_at: datetime
    alert_id: uuid.UUID | None
    instrument_id: uuid.UUID
    name: str
    symbol: str
    price: Dec | None
    readings: list[Any]
    source_id: str | None
    emailed_at: datetime | None


def _own(db: Db, user: User, alert_id: uuid.UUID) -> Alert:
    row = db.scalar(select(Alert).where(Alert.id == alert_id, Alert.user_id == user.id))
    if row is None:
        raise NotFoundError("alert")
    return row


def _values(db: Db, user: User, body: AlertIn) -> dict[str, Any]:
    instrument = get_instrument(db, user.id, body.instrument_id)
    offered = provider_for(instrument).info.timeframes  # raises when the instrument has no data
    if body.timeframe not in offered:
        raise ValidationError(
            "timeframe_unsupported",
            "the data source does not offer this timeframe",
            field="timeframe",
            allowed=list(offered),
        )
    if body.expires_at and body.expires_at <= utcnow():
        raise ValidationError("must_be_future", "the end must be in the future", field="expires_at")
    if body.email:
        if not get_settings().email_enabled:
            raise ValidationError("email_disabled", "this server does not send email", field="email")
        if user.email_verified_at is None:
            raise ValidationError("email_unverified", "confirm your email address first", field="email")
    return body.model_dump(exclude={"conditions"}) | {
        "conditions": [c.model_dump(exclude_none=True) for c in body.conditions]
    }


@router.get("")
def list_alerts(user: CurrentUser, db: Db, instrument_id: uuid.UUID | None = None) -> list[AlertOut]:
    query = select(Alert).where(Alert.user_id == user.id)
    if instrument_id:
        query = query.where(Alert.instrument_id == instrument_id)
    return [AlertOut.of(a) for a in db.scalars(query.order_by(Alert.created_at.desc()))]


@router.post("", status_code=201)
def create(body: AlertIn, user: CurrentUser, db: Db) -> AlertOut:
    values = _values(db, user, body)
    count = db.scalar(select(func.count()).select_from(Alert).where(Alert.user_id == user.id)) or 0
    check_count(db, user.id, "alerts", count)
    row = Alert(user_id=user.id, **values)
    db.add(row)
    db.flush()
    db.refresh(row)
    return AlertOut.of(row)


@router.put("/{alert_id}")
def change(alert_id: uuid.UUID, body: AlertIn, user: CurrentUser, db: Db) -> AlertOut:
    """A changed alert starts fresh: it may fire at its next check."""
    row = _own(db, user, alert_id)
    for key, value in _values(db, user, body).items():
        setattr(row, key, value)
    row.status, row.is_met, row.problem, row.triggered_at = "active", False, None, None
    db.flush()
    db.refresh(row)
    return AlertOut.of(row)


@router.patch("/{alert_id}")
def set_status(alert_id: uuid.UUID, body: StatusIn, user: CurrentUser, db: Db) -> AlertOut:
    row = _own(db, user, alert_id)
    if body.status == "active" and row.expires_at and row.expires_at <= utcnow():
        raise ValidationError("must_be_future", "the end must be in the future", field="expires_at")
    row.status, row.is_met = body.status, False
    return AlertOut.of(row)


@router.delete("/{alert_id}")
def remove(alert_id: uuid.UUID, user: CurrentUser, db: Db) -> Ok:
    db.delete(_own(db, user, alert_id))
    return Ok()


@router.get("/events")
def events(
    user: CurrentUser, db: Db, limit: Annotated[int, Query(ge=1, le=200)] = 50, offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[EventOut]:  # fmt: skip
    mine = AlertEvent.user_id == user.id
    rows = db.scalars(
        select(AlertEvent).where(mine).order_by(AlertEvent.created_at.desc()).limit(limit).offset(offset)
    )
    total = db.scalar(select(func.count()).select_from(AlertEvent).where(mine)) or 0
    return Page[EventOut](items=[EventOut.model_validate(r) for r in rows], total=total)
