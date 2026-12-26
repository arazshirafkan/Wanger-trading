"""The only place where plan limits exist. Everything else asks ``check_count`` or ``consume``."""

from __future__ import annotations

import uuid
from datetime import datetime, time
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from backend.core.clock import utcnow
from backend.core.errors import LimitError
from backend.modules.entitlements.models import Entitlement, UsageRecord

# None = unlimited. Counted limits cap stored objects; *_per_day limits are metered.
PLANS: dict[str, dict[str, int | None]] = {
    "free": {
        "portfolios": 5,
        "paper_accounts": 5,
        "strategies": 25,
        "custom_instruments": 50,
        "journal_trades": None,
        "user_rules": 30,
        "attachments_mb": 200,
        "watchlists": 10,
        "alerts": 50,
        "chart_drawings": 500,
        "chart_layouts": 20,
        "backtests_per_day": 40,
        "ai_requests_per_day": 20,
        "imports_per_day": 20,
    },
    "student": {
        "portfolios": 10,
        "paper_accounts": 10,
        "strategies": 60,
        "custom_instruments": 100,
        "journal_trades": None,
        "user_rules": 50,
        "attachments_mb": 500,
        "watchlists": 20,
        "alerts": 100,
        "chart_drawings": 1000,
        "chart_layouts": 40,
        "backtests_per_day": 100,
        "ai_requests_per_day": 50,
        "imports_per_day": 50,
    },
    "professional": {
        "portfolios": 50,
        "paper_accounts": 50,
        "strategies": 500,
        "custom_instruments": 1000,
        "journal_trades": None,
        "user_rules": 200,
        "attachments_mb": 5000,
        "watchlists": 100,
        "alerts": 500,
        "chart_drawings": 5000,
        "chart_layouts": 200,
        "backtests_per_day": 500,
        "ai_requests_per_day": 300,
        "imports_per_day": 200,
    },
    "enterprise": dict.fromkeys(
        (
            "portfolios",
            "paper_accounts",
            "strategies",
            "custom_instruments",
            "journal_trades",
            "user_rules",
            "attachments_mb",
            "watchlists",
            "alerts",
            "chart_drawings",
            "chart_layouts",
            "backtests_per_day",
            "ai_requests_per_day",
            "imports_per_day",
        )
    ),
}


def plan_of(db: Session, user_id: uuid.UUID) -> tuple[str, dict[str, int | None]]:
    row = db.get(Entitlement, user_id)
    if row is None or (row.valid_until and row.valid_until < utcnow()):
        return "free", PLANS["free"]
    limits = dict(PLANS[row.plan])
    limits.update({k: v for k, v in row.overrides.items() if k in limits})
    return row.plan, limits


def check_count(db: Session, user_id: uuid.UUID, key: str, current: int) -> None:
    """Raise when creating one more object would exceed the plan."""
    plan, limits = plan_of(db, user_id)
    limit = limits[key]
    if limit is not None and current >= limit:
        raise LimitError("plan_limit", "plan limit reached", limit_key=key, limit=limit, plan=plan)


def _today() -> datetime:
    return datetime.combine(utcnow().date(), time(), utcnow().tzinfo)


def consume(db: Session, user_id: uuid.UUID, metric: str, amount: int = 1) -> None:
    """Atomically meter daily usage; raises (and the request rolls back) when over the limit."""
    statement = insert(UsageRecord).values(user_id=user_id, metric=metric, day=_today(), amount=amount)
    used = db.scalar(
        statement.on_conflict_do_update(
            index_elements=["user_id", "metric", "day"], set_={"amount": UsageRecord.amount + amount}
        ).returning(UsageRecord.amount)
    )
    plan, limits = plan_of(db, user_id)
    limit = limits.get(metric)
    if limit is not None and used is not None and used > limit:
        raise LimitError("plan_limit", "daily limit reached", limit_key=metric, limit=limit, plan=plan)


def overview(db: Session, user_id: uuid.UUID) -> dict[str, Any]:
    plan, limits = plan_of(db, user_id)
    rows = db.execute(
        select(UsageRecord.metric, UsageRecord.amount).where(
            UsageRecord.user_id == user_id, UsageRecord.day == _today()
        )
    )
    return {"plan": plan, "limits": limits, "used_today": {metric: amount for metric, amount in rows}}
