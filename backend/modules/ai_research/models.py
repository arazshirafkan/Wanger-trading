"""Research conversations, citations, reports and usage accounting."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.core.db import Base, IdMixin, Money, UpdatedMixin


class ResearchSession(IdMixin, UpdatedMixin, Base):
    __tablename__ = "research_sessions"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(160))
    workflow: Mapped[str] = mapped_column(String(30))
    messages: Mapped[list[ResearchMessage]] = relationship(
        lazy="selectin", cascade="all, delete-orphan", order_by="ResearchMessage.created_at"
    )


class ResearchMessage(IdMixin, Base):
    __tablename__ = "research_messages"
    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("research_sessions.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(10))
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)
    engine: Mapped[str] = mapped_column(String(80))
    prompt_version: Mapped[str | None] = mapped_column(String(40))
    citations: Mapped[list[Citation]] = relationship(
        lazy="selectin", cascade="all, delete-orphan", order_by="Citation.position"
    )


class Citation(IdMixin, Base):
    __tablename__ = "citations"
    message_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("research_messages.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int]
    key: Mapped[str] = mapped_column(String(12))
    category: Mapped[str] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(120))
    as_of: Mapped[datetime | None]
    fact: Mapped[dict[str, Any]] = mapped_column(JSONB)


class Report(IdMixin, Base):
    __tablename__ = "reports"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(160))
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)


class AiUsage(IdMixin, Base):
    __tablename__ = "ai_usage"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    engine: Mapped[str] = mapped_column(String(80))
    workflow: Mapped[str] = mapped_column(String(30))
    prompt_version: Mapped[str] = mapped_column(String(40))
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    cost_usd: Mapped[Money] = mapped_column(default=Decimal(0))
    status: Mapped[str] = mapped_column(String(20))
