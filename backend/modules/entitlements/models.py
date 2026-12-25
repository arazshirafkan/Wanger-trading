"""Plan assignment and metered usage."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from backend.core.db import Base


class Entitlement(Base):
    """Absent row = free plan. ``overrides`` can raise or lower a single limit."""

    __tablename__ = "entitlements"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    plan: Mapped[str] = mapped_column(String(20), default="free")
    overrides: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    valid_until: Mapped[datetime | None]


class UsageRecord(Base):
    __tablename__ = "usage_records"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    metric: Mapped[str] = mapped_column(String(40), primary_key=True)
    day: Mapped[datetime] = mapped_column(primary_key=True)
    amount: Mapped[int] = mapped_column(default=0)
