"""Watchlists and the per-instrument readings that the scanner filters."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, Float, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.core.db import Base, IdMixin, Money, UpdatedMixin
from backend.modules.instruments.models import Instrument


class Watchlist(IdMixin, UpdatedMixin, Base):
    __tablename__ = "watchlists"
    __table_args__ = (
        UniqueConstraint("user_id", "name"),
        Index("uq_watchlists_favourites", "user_id", unique=True, postgresql_where=text("is_favourites")),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    is_favourites: Mapped[bool] = mapped_column(Boolean, default=False)
    items: Mapped[list[WatchlistItem]] = relationship(
        cascade="all, delete-orphan", order_by="WatchlistItem.position", passive_deletes=True
    )


class WatchlistItem(Base):
    __tablename__ = "watchlist_items"
    watchlist_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("watchlists.id", ondelete="CASCADE"), primary_key=True
    )
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    position: Mapped[int]
    instrument: Mapped[Instrument] = relationship(lazy="joined")


class MarketSnapshot(Base):
    """Latest measured state of one instrument. Rebuilt by the worker, so nothing here is history."""

    __tablename__ = "market_snapshots"
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True
    )
    timeframe: Mapped[str] = mapped_column(String(4), primary_key=True)
    price: Mapped[Money]
    change: Mapped[float] = mapped_column(Float)
    change_5: Mapped[float] = mapped_column(Float)
    change_20: Mapped[float] = mapped_column(Float)
    volume_ratio: Mapped[float | None] = mapped_column(Float)
    volatility: Mapped[float] = mapped_column(Float)
    atr_fraction: Mapped[float] = mapped_column(Float)
    rsi: Mapped[float | None] = mapped_column(Float)
    adx: Mapped[float | None] = mapped_column(Float)
    score: Mapped[float] = mapped_column(Float)
    bias: Mapped[str] = mapped_column(String(10))
    structure: Mapped[str] = mapped_column(String(30))
    breakout: Mapped[str] = mapped_column(String(20))
    unusual: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    spark: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    source_id: Mapped[str] = mapped_column(ForeignKey("data_sources.id"))
    freshness: Mapped[str] = mapped_column(String(12))
    as_of: Mapped[datetime]
    computed_at: Mapped[datetime]
