"""Cross-cutting tables: audit log, durable jobs, worker heartbeats."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Index, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column

from backend.core.db import Base, IdMixin
from backend.core.logging import request_id_var
from backend.core.money import jsonable


class AuditLog(IdMixin, Base):
    """Append-only (enforced by a database trigger)."""

    __tablename__ = "audit_logs"
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    action: Mapped[str] = mapped_column(String(80))
    entity: Mapped[str | None] = mapped_column(String(60))
    entity_id: Mapped[str | None] = mapped_column(String(64))
    request_id: Mapped[str | None] = mapped_column(String(64))
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


class Job(IdMixin, Base):
    """Durable queue consumed with ``FOR UPDATE SKIP LOCKED``."""

    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_status_run_at", "status", "run_at"),)
    kind: Mapped[str] = mapped_column(String(60))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="queued")
    attempts: Mapped[int] = mapped_column(default=0)
    max_attempts: Mapped[int] = mapped_column(default=3)
    run_at: Mapped[datetime] = mapped_column(server_default=func.now())
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    error: Mapped[str | None] = mapped_column(Text)


class WorkerHeartbeat(Base):
    __tablename__ = "worker_heartbeats"
    name: Mapped[str] = mapped_column(String(80), primary_key=True)
    beat_at: Mapped[datetime]
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


def audit(
    db: Session,
    user_id: uuid.UUID | None,
    action: str,
    entity: str | None = None,
    entity_id: Any = None,
    **detail: Any,
) -> None:
    db.add(
        AuditLog(
            user_id=user_id,
            action=action,
            entity=entity,
            entity_id=str(entity_id) if entity_id is not None else None,
            request_id=request_id_var.get(),
            detail=jsonable(detail),
        )
    )


def enqueue(db: Session, kind: str, **payload: Any) -> Job:
    job = Job(kind=kind, payload=jsonable(payload))
    db.add(job)
    db.flush()
    return job


def allow_purge(db: Session) -> None:
    """Permit deletes from append-only tables for the rest of this transaction only."""
    db.execute(text("SET LOCAL wanger.allow_purge = 'on'"))
