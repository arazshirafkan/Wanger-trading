"""Liveness, readiness and an authenticated operations view."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Response
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.api.deps import CurrentUser, Db
from backend.core.cache import redis_healthy
from backend.core.clock import utcnow
from backend.core.config import get_settings
from backend.core.db import session_factory
from backend.core.platform_models import Job, WorkerHeartbeat
from backend.modules.market_data.service import latest_ingestions, source_status

log = logging.getLogger(__name__)
router = APIRouter(tags=["health"])
WORKER_STALE = timedelta(minutes=2)


@router.get("/health")
def health() -> dict[str, str]:
    """Process is up. Says nothing about dependencies."""
    return {"status": "ok"}


def _worker_ok(db: Session) -> bool:
    beat = db.scalar(select(func.max(WorkerHeartbeat.beat_at)))
    return beat is not None and utcnow() - beat < WORKER_STALE


@router.get("/ready")
def ready(response: Response) -> dict[str, str]:
    """Public, so it reports states only: no versions, addresses or error text. PostgreSQL decides readiness."""
    checks = {"database": "down", "redis": "unknown", "worker": "unknown"}
    try:
        with session_factory()() as db:
            db.execute(text("SELECT 1"))
            checks["database"] = "ok"
            checks["worker"] = "ok" if _worker_ok(db) else "down"
    except SQLAlchemyError:
        log.exception("readiness check failed")
    cache = redis_healthy()
    checks["redis"] = "not_configured" if cache is None else "ok" if cache else "down"
    if checks["database"] != "ok":
        response.status_code = 503
        return {"status": "down", **checks}
    return {
        "status": "ok" if checks["worker"] == "ok" and checks["redis"] != "down" else "degraded",
        **checks,
    }


ops_router = APIRouter(prefix="/system", tags=["health"])


@ops_router.get("/status")
def system_status(_: CurrentUser, db: Db) -> dict[str, Any]:
    """Shared, non-personal service state for signed-in users."""
    queue = {s: n for s, n in db.execute(select(Job.status, func.count()).group_by(Job.status))}
    oldest = db.scalar(select(func.min(Job.run_at)).where(Job.status == "queued", Job.run_at <= utcnow()))
    cache = redis_healthy()
    return {
        "version": get_settings().version,
        "worker": "ok" if _worker_ok(db) else "down",
        "redis": "not_configured" if cache is None else "ok" if cache else "down",
        "queue": {"queued": queue.get("queued", 0), "running": queue.get("running", 0), "failed": queue.get("failed", 0),
                  "oldest_wait_seconds": int((utcnow() - oldest).total_seconds()) if oldest else 0},
        "sources": source_status(db),
        "ingestions": [
            {"at": j.created_at, "source": j.source_id, "timeframe": j.timeframe, "status": j.status, "rows": j.rows, "rejected": j.rejected_rows}
            for j in latest_ingestions(db)
        ],
    }  # fmt: skip
