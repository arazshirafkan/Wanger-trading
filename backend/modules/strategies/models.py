"""Strategies, immutable versions and their parameters."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.core.db import Base, IdMixin, UpdatedMixin


class Strategy(IdMixin, UpdatedMixin, Base):
    __tablename__ = "strategies"
    __table_args__ = (UniqueConstraint("user_id", "name"),)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    archived: Mapped[bool] = mapped_column(default=False)
    versions: Mapped[list[StrategyVersion]] = relationship(
        lazy="selectin", cascade="all, delete-orphan", order_by="StrategyVersion.number"
    )


class StrategyVersion(IdMixin, Base):
    """Append-only (database trigger)."""

    __tablename__ = "strategy_versions"
    __table_args__ = (
        UniqueConstraint("strategy_id", "number"),
        CheckConstraint("kind IN ('rules','python')", name="kind"),
    )
    strategy_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("strategies.id", ondelete="CASCADE"))
    number: Mapped[int]
    kind: Mapped[str] = mapped_column(String(10))
    definition: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    code: Mapped[str | None] = mapped_column(Text)
    changelog: Mapped[str] = mapped_column(String(300), default="")
    parameters: Mapped[list[StrategyParameter]] = relationship(
        lazy="selectin", cascade="all, delete-orphan", order_by="StrategyParameter.name"
    )


class StrategyParameter(IdMixin, Base):
    __tablename__ = "strategy_parameters"
    __table_args__ = (UniqueConstraint("version_id", "name"),)
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("strategy_versions.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(32))
    default: Mapped[float]
    min: Mapped[float]
    max: Mapped[float]
    step: Mapped[float]
    integer: Mapped[bool] = mapped_column(default=True)
