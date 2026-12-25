"""Journal trades, executions, revisions, tags, attachments and imports."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.core.db import Base, IdMixin, Money, UpdatedMixin


class Trade(IdMixin, UpdatedMixin, Base):
    __tablename__ = "trades"
    __table_args__ = (
        CheckConstraint("direction IN ('long','short')", name="direction"),
        CheckConstraint("quantity > 0 AND entry_price > 0", name="positive"),
        CheckConstraint("closed_at IS NULL OR closed_at >= opened_at", name="chronology"),
        UniqueConstraint("user_id", "import_key"),
        Index("ix_trades_user_opened", "user_id", "opened_at"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    instrument_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("instruments.id"), index=True)
    source: Mapped[str] = mapped_column(String(10), default="manual")
    direction: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(8))
    quantity: Mapped[Money]
    entry_price: Mapped[Money]
    exit_price: Mapped[Money | None]
    stop_loss: Mapped[Money | None]
    take_profit: Mapped[Money | None]
    fees: Mapped[Money] = mapped_column(default=Decimal(0))
    opened_at: Mapped[datetime]
    closed_at: Mapped[datetime | None]
    multiplier: Mapped[Money]
    gross_pnl: Mapped[Money | None]
    net_pnl: Mapped[Money | None]
    r_multiple: Mapped[Money | None]
    quote_currency: Mapped[str] = mapped_column(String(10))
    base_currency: Mapped[str] = mapped_column(String(10))
    fx_rate: Mapped[Money | None]
    fx_as_of: Mapped[datetime | None]
    timeframe: Mapped[str | None] = mapped_column(String(4))
    setup: Mapped[str | None] = mapped_column(String(80))
    group_name: Mapped[str | None] = mapped_column(String(80))
    strategy_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("strategies.id", ondelete="SET NULL"))
    thesis_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("trade_theses.id", ondelete="SET NULL"))
    paper_account_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("paper_accounts.id", ondelete="SET NULL")
    )
    entry_rationale: Mapped[str] = mapped_column(Text, default="")
    exit_rationale: Mapped[str] = mapped_column(Text, default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    emotion: Mapped[str | None] = mapped_column(String(20))
    rule_compliant: Mapped[bool | None]
    violated_rules: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    mae_r: Mapped[Money | None]
    mfe_r: Mapped[Money | None]
    regime: Mapped[str | None] = mapped_column(String(30))
    import_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("import_batches.id", ondelete="SET NULL"))
    import_key: Mapped[str | None] = mapped_column(String(64))
    instrument: Mapped[Any] = relationship("Instrument", lazy="joined")
    strategy: Mapped[Any] = relationship("Strategy", lazy="joined")
    executions: Mapped[list[Execution]] = relationship(
        lazy="selectin", cascade="all, delete-orphan", order_by="Execution.executed_at"
    )
    tags: Mapped[list[Tag]] = relationship(secondary="trade_tags", lazy="selectin")
    attachments: Mapped[list[Attachment]] = relationship(lazy="selectin", cascade="all, delete-orphan")


class Execution(IdMixin, Base):
    __tablename__ = "executions"
    trade_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trades.id", ondelete="CASCADE"), index=True)
    side: Mapped[str] = mapped_column(String(4))
    quantity: Mapped[Money]
    price: Mapped[Money]
    fee: Mapped[Money] = mapped_column(default=Decimal(0))
    executed_at: Mapped[datetime]


class TradeRevision(IdMixin, Base):
    """Append-only edit history: the values before and after every change."""

    __tablename__ = "trade_revisions"
    trade_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trades.id", ondelete="CASCADE"), index=True)
    changes: Mapped[dict[str, Any]] = mapped_column(JSONB)


class Tag(IdMixin, Base):
    __tablename__ = "tags"
    __table_args__ = (UniqueConstraint("user_id", "name"),)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(40))


class TradeTag(Base):
    __tablename__ = "trade_tags"
    trade_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trades.id", ondelete="CASCADE"), primary_key=True)
    tag_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True)


class Attachment(IdMixin, Base):
    __tablename__ = "attachments"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    trade_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trades.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(60))
    size: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(120), unique=True)


class ImportBatch(IdMixin, Base):
    __tablename__ = "import_batches"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(16))
    content: Mapped[str | None] = mapped_column(Text)
    mapping: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    report: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
