"""Manual portfolios and their valuation history."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.core.db import Base, IdMixin, Money, UpdatedMixin


class Portfolio(IdMixin, Base):
    __tablename__ = "portfolios"
    __table_args__ = (UniqueConstraint("user_id", "name"),)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    currency: Mapped[str] = mapped_column(String(10))
    cash: Mapped[Money] = mapped_column(default=Decimal(0))
    positions: Mapped[list[PortfolioPosition]] = relationship(
        lazy="selectin", cascade="all, delete-orphan", order_by="PortfolioPosition.created_at"
    )


class PortfolioPosition(IdMixin, UpdatedMixin, Base):
    __tablename__ = "portfolio_positions"
    __table_args__ = (
        UniqueConstraint("portfolio_id", "instrument_id"),
        CheckConstraint("quantity <> 0 AND average_price > 0", name="values"),
    )
    portfolio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("portfolios.id", ondelete="CASCADE"))
    instrument_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("instruments.id"))
    quantity: Mapped[Money]
    average_price: Mapped[Money]
    manual_price: Mapped[Money | None]
    manual_price_at: Mapped[datetime | None]
    instrument: Mapped[Any] = relationship("Instrument", lazy="joined")


class PortfolioValuation(Base):
    """One valuation per portfolio per UTC day (latest wins)."""

    __tablename__ = "portfolio_valuations"
    portfolio_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("portfolios.id", ondelete="CASCADE"), primary_key=True
    )
    day: Mapped[datetime] = mapped_column(primary_key=True)
    value: Mapped[Money]
    cost: Mapped[Money]
    complete: Mapped[bool]
