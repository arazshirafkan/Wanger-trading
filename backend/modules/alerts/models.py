from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.core.db import Base, IdMixin, Money, UpdatedMixin
from backend.modules.instruments.models import Instrument


class Alert(IdMixin, UpdatedMixin, Base):
    __tablename__ = "alerts"
    __table_args__ = (
        CheckConstraint("status IN ('active','paused','done','expired')", name="status"),
        CheckConstraint("match IN ('all','any')", name="match"),
        Index("ix_alerts_status", "status"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    instrument_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("instruments.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(80))
    timeframe: Mapped[str] = mapped_column(String(4))
    conditions: Mapped[list[Any]] = mapped_column(JSONB)
    match: Mapped[str] = mapped_column(String(3), default="all")
    repeat: Mapped[bool] = mapped_column(default=False)
    cooldown_minutes: Mapped[int] = mapped_column(default=60)
    email: Mapped[bool] = mapped_column(default=False)
    status: Mapped[str] = mapped_column(String(8), default="active")
    expires_at: Mapped[datetime | None]
    # Result of the last check. An alert fires when this changes to true, not while it stays true.
    is_met: Mapped[bool] = mapped_column(default=False)
    checked_at: Mapped[datetime | None]
    problem: Mapped[str | None] = mapped_column(String(60))
    triggered_at: Mapped[datetime | None]
    trigger_count: Mapped[int] = mapped_column(default=0)
    instrument: Mapped[Instrument] = relationship(lazy="joined")


class AlertEvent(IdMixin, Base):
    """One firing, with the values that caused it."""

    __tablename__ = "alert_events"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    alert_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("alerts.id", ondelete="SET NULL"), index=True
    )
    instrument_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("instruments.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(80))
    symbol: Mapped[str] = mapped_column(String(40))
    price: Mapped[Money | None]
    readings: Mapped[list[Any]] = mapped_column(JSONB)
    source_id: Mapped[str | None] = mapped_column(String(30))
    emailed_at: Mapped[datetime | None]
