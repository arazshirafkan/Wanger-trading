from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from backend.core.db import Base, IdMixin, UpdatedMixin


class ChartDrawing(IdMixin, UpdatedMixin, Base):
    """A line or note at real times and prices, so it stays in place on every timeframe."""

    __tablename__ = "chart_drawings"
    __table_args__ = (Index("ix_chart_drawings_user_instrument", "user_id", "instrument_id"),)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    instrument_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("instruments.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(20))
    points: Mapped[list[Any]] = mapped_column(JSONB)
    text: Mapped[str] = mapped_column(String(200), default="")
    color: Mapped[str] = mapped_column(String(10), default="accent")


class ChartLayout(IdMixin, UpdatedMixin, Base):
    __tablename__ = "chart_layouts"
    __table_args__ = (UniqueConstraint("user_id", "name"),)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    config: Mapped[dict[str, Any]] = mapped_column(JSONB)
