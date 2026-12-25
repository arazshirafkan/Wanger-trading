"""Asset, venue and instrument registry."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.core.db import Base, IdMixin, Money, UpdatedMixin


class Asset(IdMixin, Base):
    __tablename__ = "assets"
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(20))


class Exchange(IdMixin, Base):
    __tablename__ = "exchanges"
    code: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    calendar: Mapped[str] = mapped_column(String(20))
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")


ASSET_CLASSES = ("crypto", "forex", "stock", "etf", "index", "commodity", "future")


class Instrument(IdMixin, UpdatedMixin, Base):
    """``owner_id`` is null for shared instruments and set for a user's private ones."""

    __tablename__ = "instruments"
    __table_args__ = (
        Index(
            "uq_instruments_shared",
            "symbol",
            "exchange_id",
            unique=True,
            postgresql_where=text("owner_id IS NULL"),
        ),
        Index(
            "uq_instruments_private",
            "owner_id",
            "symbol",
            "exchange_id",
            unique=True,
            postgresql_where=text("owner_id IS NOT NULL"),
        ),
        CheckConstraint(f"asset_class IN {ASSET_CLASSES}", name="asset_class"),
        CheckConstraint("status IN ('trading','halted','delisted')", name="status"),
    )
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    symbol: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(160))
    asset_class: Mapped[str] = mapped_column(String(20), index=True)
    exchange_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("exchanges.id"))
    base_asset_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("assets.id"))
    quote_currency: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(16), default="trading")
    source_id: Mapped[str | None] = mapped_column(ForeignKey("data_sources.id"))
    source_symbol: Mapped[str | None] = mapped_column(String(60))
    exchange: Mapped[Exchange] = relationship(lazy="joined")
    base_asset: Mapped[Asset | None] = relationship(lazy="joined")
    spec: Mapped[InstrumentSpecRow] = relationship(
        lazy="joined", cascade="all, delete-orphan", back_populates="instrument"
    )


class InstrumentSpecRow(Base):
    __tablename__ = "instrument_specs"
    __table_args__ = (
        CheckConstraint(
            "multiplier > 0 AND tick_size > 0 AND quantity_step > 0 AND min_quantity >= 0 AND min_notional >= 0",
            name="positive",
        ),
    )
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True
    )
    multiplier: Mapped[Money] = mapped_column(default=Decimal(1))
    tick_size: Mapped[Money]
    quantity_step: Mapped[Money]
    min_quantity: Mapped[Money] = mapped_column(default=Decimal(0))
    min_notional: Mapped[Money] = mapped_column(default=Decimal(0))
    verified_at: Mapped[datetime | None]
    instrument: Mapped[Instrument] = relationship(back_populates="spec")
