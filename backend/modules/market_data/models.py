"""Candles, quotes, provider health and ingestion bookkeeping."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from backend.core.db import Base, IdMixin, Money


class DataSource(Base):
    __tablename__ = "data_sources"
    id: Mapped[str] = mapped_column(String(30), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    last_success_at: Mapped[datetime | None]
    last_error_at: Mapped[datetime | None]
    last_error: Mapped[str | None] = mapped_column(String(300))
    consecutive_failures: Mapped[int] = mapped_column(default=0)
    latency_ms: Mapped[int | None]


class Candle(Base):
    __tablename__ = "candles"
    __table_args__ = (CheckConstraint("low <= high AND low > 0", name="range"),)
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True
    )
    timeframe: Mapped[str] = mapped_column(String(4), primary_key=True)
    ts: Mapped[datetime] = mapped_column(primary_key=True)
    open: Mapped[Money]
    high: Mapped[Money]
    low: Mapped[Money]
    close: Mapped[Money]
    volume: Mapped[Money | None]
    is_closed: Mapped[bool]
    source_id: Mapped[str] = mapped_column(ForeignKey("data_sources.id"))
    ingested_at: Mapped[datetime]


class CandleCoverage(Base):
    """Range already requested from the provider, so gaps are facts rather than missing fetches."""

    __tablename__ = "candle_coverage"
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True
    )
    timeframe: Mapped[str] = mapped_column(String(4), primary_key=True)
    start_ts: Mapped[datetime]
    fetched_at: Mapped[datetime]


class Quote(Base):
    """Latest known quote per instrument."""

    __tablename__ = "quotes"
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True
    )
    source_id: Mapped[str] = mapped_column(ForeignKey("data_sources.id"))
    bid: Mapped[Money | None]
    ask: Mapped[Money | None]
    last: Mapped[Money]
    volume_24h: Mapped[Money | None]
    provider_ts: Mapped[datetime]
    fetched_at: Mapped[datetime]


class IngestionJob(IdMixin, Base):
    """One provider fetch of historical candles."""

    __tablename__ = "ingestion_jobs"
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), index=True
    )
    timeframe: Mapped[str] = mapped_column(String(4))
    source_id: Mapped[str] = mapped_column(ForeignKey("data_sources.id"))
    range_start: Mapped[datetime]
    range_end: Mapped[datetime]
    status: Mapped[str] = mapped_column(String(16))
    rows: Mapped[int] = mapped_column(default=0)
    rejected_rows: Mapped[int] = mapped_column(default=0)
    duplicate_rows: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None] = mapped_column(String(300))


class FxRate(Base):
    """Units of ``quote`` per one unit of ``base`` on a date."""

    __tablename__ = "fx_rates"
    base: Mapped[str] = mapped_column(String(10), primary_key=True)
    quote: Mapped[str] = mapped_column(String(10), primary_key=True)
    as_of: Mapped[datetime] = mapped_column(primary_key=True)
    rate: Mapped[Money]
    source_id: Mapped[str] = mapped_column(ForeignKey("data_sources.id"))
    fetched_at: Mapped[datetime]
