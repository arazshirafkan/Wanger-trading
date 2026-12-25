"""User reviews of replayed decisions."""

from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.core.db import Base, IdMixin, UpdatedMixin


class ReplaySession(IdMixin, UpdatedMixin, Base):
    """The user's own judgement, kept separate from computed facts (ADR-0008)."""

    __tablename__ = "replay_sessions"
    thesis_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("trade_theses.id", ondelete="CASCADE"), unique=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    decision_rating: Mapped[int | None]
    execution_rating: Mapped[int | None]
    lessons: Mapped[str] = mapped_column(Text, default="")
