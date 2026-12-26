"""Virtual accounts, orders, fills, positions and the append-only ledger."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.core.db import Base, IdMixin, Money, UpdatedMixin


class PaperAccount(IdMixin, Base):
    __tablename__ = "paper_accounts"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    currency: Mapped[str] = mapped_column(String(10))
    fee_rate: Mapped[Money]
    slippage_bps: Mapped[Money]
    participation: Mapped[Money]
    max_leverage: Mapped[Money]
    archived: Mapped[bool] = mapped_column(default=False)


class PaperOrder(IdMixin, UpdatedMixin, Base):
    __tablename__ = "paper_orders"
    __table_args__ = (
        CheckConstraint(
            "side IN ('buy','sell') AND type IN ('market','limit','stop','stop_limit')", name="kind"
        ),
        CheckConstraint(
            "quantity > 0 AND filled_quantity >= 0 AND filled_quantity <= quantity", name="quantity"
        ),
        UniqueConstraint("account_id", "client_key"),
        Index(
            "ix_paper_orders_active",
            "account_id",
            postgresql_where=text("status IN ('open','partially_filled')"),
        ),
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("paper_accounts.id", ondelete="CASCADE"), index=True
    )
    instrument_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("instruments.id"))
    thesis_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("trade_theses.id", ondelete="SET NULL"), index=True
    )
    client_key: Mapped[str | None] = mapped_column(String(64))
    side: Mapped[str] = mapped_column(String(4))
    type: Mapped[str] = mapped_column(String(10))
    quantity: Mapped[Money]
    filled_quantity: Mapped[Money] = mapped_column(default=Decimal(0))
    limit_price: Mapped[Money | None]
    stop_price: Mapped[Money | None]
    stop_loss: Mapped[Money | None]
    take_profit: Mapped[Money | None]
    reduce_only: Mapped[bool] = mapped_column(default=False)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("paper_orders.id", ondelete="CASCADE"))
    triggered: Mapped[bool] = mapped_column(default=False)
    status: Mapped[str] = mapped_column(String(16), default="open")
    status_reason: Mapped[str | None] = mapped_column(String(40))
    instrument: Mapped[Any] = relationship("Instrument", lazy="joined")


class PaperExecution(IdMixin, Base):
    """Append-only (database trigger)."""

    __tablename__ = "paper_executions"
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("paper_accounts.id", ondelete="CASCADE"), index=True
    )
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("paper_orders.id", ondelete="CASCADE"), index=True)
    instrument_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("instruments.id"))
    side: Mapped[str] = mapped_column(String(4))
    quantity: Mapped[Money]
    price: Mapped[Money]
    fee: Mapped[Money]
    realised_pnl: Mapped[Money]
    slippage_cost: Mapped[Money]
    fx_rate: Mapped[Money]
    executed_at: Mapped[datetime]
    assumptions: Mapped[dict[str, Any]] = mapped_column(JSONB)
    instrument: Mapped[Any] = relationship("Instrument", lazy="joined")


class PaperPosition(IdMixin, UpdatedMixin, Base):
    """One row per position episode; ``closed_at`` is set when quantity returns to zero."""

    __tablename__ = "paper_positions"
    __table_args__ = (
        Index(
            "uq_paper_positions_open",
            "account_id",
            "instrument_id",
            unique=True,
            postgresql_where=text("closed_at IS NULL"),
        ),
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("paper_accounts.id", ondelete="CASCADE"), index=True
    )
    instrument_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("instruments.id"))
    thesis_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("trade_theses.id", ondelete="SET NULL"))
    trade_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("trades.id", ondelete="SET NULL"))
    quantity: Mapped[Money]
    average_price: Mapped[Money]
    realised_pnl: Mapped[Money] = mapped_column(default=Decimal(0))
    fees: Mapped[Money] = mapped_column(default=Decimal(0))
    opened_at: Mapped[datetime]
    closed_at: Mapped[datetime | None]
    instrument: Mapped[Any] = relationship("Instrument", lazy="joined")


class PaperEquityPoint(Base):
    """Value of an account at a moment. ``deposits`` lets later deposits be told apart from profit."""

    __tablename__ = "paper_equity"
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("paper_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    ts: Mapped[datetime] = mapped_column(primary_key=True)
    equity: Mapped[Money]
    balance: Mapped[Money]
    deposits: Mapped[Money]


class LedgerEntry(IdMixin, Base):
    """Append-only (database trigger). Account balance is always SUM(amount)."""

    __tablename__ = "ledger_entries"
    __table_args__ = (
        CheckConstraint("kind IN ('deposit','withdrawal','realised_pnl','fee')", name="kind"),
        CheckConstraint(
            "(kind = 'deposit' AND amount > 0) OR (kind IN ('withdrawal','fee') AND amount <= 0) OR kind = 'realised_pnl'",
            name="sign",
        ),
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("paper_accounts.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(16))
    amount: Mapped[Money]
    execution_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("paper_executions.id", ondelete="CASCADE")
    )
    memo: Mapped[str] = mapped_column(String(200), default="")
