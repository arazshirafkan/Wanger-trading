"""Risk profiles, limits, stored assessments and exposure history."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.core.db import Base, IdMixin, Money, UpdatedMixin


class RiskProfile(IdMixin, UpdatedMixin, Base):
    __tablename__ = "risk_profiles"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    is_default: Mapped[bool] = mapped_column(default=False)
    account_equity: Mapped[Money]
    currency: Mapped[str] = mapped_column(String(10))
    fee_rate: Mapped[Money] = mapped_column(default=Decimal("0.001"))
    slippage_rate: Mapped[Money] = mapped_column(default=Decimal("0.0005"))
    limits: Mapped[list[RiskLimit]] = relationship(lazy="selectin", cascade="all, delete-orphan")
    __table_args__ = (
        Index("uq_risk_profiles_default", "user_id", unique=True, postgresql_where=text("is_default")),
    )


class RiskLimit(IdMixin, Base):
    __tablename__ = "risk_limits"
    __table_args__ = (UniqueConstraint("profile_id", "kind"),)
    profile_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("risk_profiles.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(40))
    value: Mapped[Money]


class RiskAssessment(IdMixin, Base):
    __tablename__ = "risk_assessments"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    inputs: Mapped[dict[str, Any]] = mapped_column(JSONB)
    result: Mapped[dict[str, Any]] = mapped_column(JSONB)


class ExposureSnapshot(IdMixin, Base):
    __tablename__ = "exposures"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    scope: Mapped[str] = mapped_column(String(20))
    scope_id: Mapped[uuid.UUID]
    currency: Mapped[str] = mapped_column(String(10))
    gross: Mapped[Money]
    net: Mapped[Money]
    equity: Mapped[Money | None]
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB)
