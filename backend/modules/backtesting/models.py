"""Backtest runs and their stored output."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.core.db import Base, IdMixin


class BacktestRun(IdMixin, Base):
    __tablename__ = "backtest_runs"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("strategy_versions.id", ondelete="CASCADE"), index=True
    )
    instrument_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("instruments.id"))
    timeframe: Mapped[str] = mapped_column(String(4))
    range_start: Mapped[datetime]
    range_end: Mapped[datetime]
    config: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(12), default="queued")
    error: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    data_info: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    finished_at: Mapped[datetime | None]
    instrument: Mapped[Any] = relationship("Instrument", lazy="joined")
    version: Mapped[Any] = relationship("StrategyVersion", lazy="joined")
    metrics: Mapped[list[BacktestMetric]] = relationship(lazy="selectin", cascade="all, delete-orphan")


class BacktestMetric(Base):
    __tablename__ = "backtest_metrics"
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("backtest_runs.id", ondelete="CASCADE"), primary_key=True
    )
    segment: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[float | None]


class BacktestResult(Base):
    __tablename__ = "backtest_results"
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("backtest_runs.id", ondelete="CASCADE"), primary_key=True
    )
    equity: Mapped[list[Any]] = mapped_column(JSONB)
    trades: Mapped[list[Any]] = mapped_column(JSONB)
    diagnostics: Mapped[dict[str, Any]] = mapped_column(JSONB)
