"""Decision drafts, immutable snapshots, checks, events and user rules."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.core.db import Base, IdMixin, Money, UpdatedMixin


class TradeThesis(IdMixin, UpdatedMixin, Base):
    """The editable plan. Once committed it is frozen in ``decision_snapshots``."""

    __tablename__ = "trade_theses"
    __table_args__ = (
        CheckConstraint("direction IN ('long','short')", name="direction"),
        CheckConstraint("status IN ('draft','committed','closed','abandoned')", name="status"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    instrument_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("instruments.id"))
    risk_profile_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("risk_profiles.id", ondelete="SET NULL")
    )
    strategy_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("strategy_versions.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(String(16), default="draft")
    direction: Mapped[str] = mapped_column(String(8))
    timeframe: Mapped[str] = mapped_column(String(4))
    order_type: Mapped[str] = mapped_column(String(10), default="market")
    entry_price: Mapped[Money]
    stop_loss: Mapped[Money | None]
    take_profits: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    quantity: Mapped[Money | None]
    thesis: Mapped[str] = mapped_column(Text, default="")
    entry_rationale: Mapped[str] = mapped_column(Text, default="")
    invalidation: Mapped[str] = mapped_column(Text, default="")
    holding_hours: Mapped[Money | None]
    evidence: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    emotional_state: Mapped[str | None] = mapped_column(String(20))
    instrument: Mapped[Any] = relationship("Instrument", lazy="joined")
    snapshot: Mapped[DecisionSnapshot | None] = relationship(lazy="selectin", back_populates="thesis")


class DecisionSnapshot(IdMixin, Base):
    """Append-only (database trigger). ``content_hash`` is SHA-256 of the canonical JSON."""

    __tablename__ = "decision_snapshots"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    thesis_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("trade_theses.id", ondelete="CASCADE"), unique=True
    )
    decided_at: Mapped[datetime]
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)
    content_hash: Mapped[str] = mapped_column(String(64))
    score: Mapped[Money]
    thesis: Mapped[TradeThesis] = relationship(back_populates="snapshot")
    checks: Mapped[list[DecisionCheck]] = relationship(lazy="selectin")


class DecisionCheck(IdMixin, Base):
    __tablename__ = "decision_checks"
    snapshot_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("decision_snapshots.id", ondelete="CASCADE"), index=True
    )
    code: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(10))
    severity: Mapped[str] = mapped_column(String(10))
    weight: Mapped[int]
    params: Mapped[dict[str, Any]] = mapped_column(JSONB)


class DecisionEvent(IdMixin, Base):
    """Append-only timeline: edits, commit, orders, fills, close, notes."""

    __tablename__ = "decision_events"
    thesis_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("trade_theses.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(30))
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


class UserRuleRow(IdMixin, Base):
    __tablename__ = "user_rules"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(40))
    params: Mapped[dict[str, Any]] = mapped_column(JSONB)
    is_active: Mapped[bool] = mapped_column(default=True)


class GuardianSettings(Base):
    __tablename__ = "guardian_settings"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    weights: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
