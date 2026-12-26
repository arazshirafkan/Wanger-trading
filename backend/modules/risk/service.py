from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from backend.core.errors import NotFoundError, ValidationError
from backend.core.money import jsonable
from backend.core.platform_models import audit
from backend.modules.decisions.domain import Limits
from backend.modules.risk.domain import CostModel
from backend.modules.risk.models import RiskAssessment, RiskLimit, RiskProfile

LIMIT_KINDS = (
    "max_risk_per_trade",
    "max_leverage",
    "max_daily_loss",
    "max_weekly_loss",
    "max_open_positions",
    "min_reward_risk",
)


def get_profile(db: Session, user_id: uuid.UUID, profile_id: uuid.UUID | None = None) -> RiskProfile:
    """The given profile, or the user's default one."""
    query = select(RiskProfile).where(RiskProfile.user_id == user_id)
    query = query.where(RiskProfile.id == profile_id) if profile_id else query.where(RiskProfile.is_default)
    row = db.scalar(query)
    if row is None:
        if profile_id is None:
            raise ValidationError(
                "risk_profile_required", "create a risk profile first", field="risk_profile_id"
            )
        raise NotFoundError("risk profile")
    return row


def limits_of(profile: RiskProfile) -> Limits:
    values = {r.kind: r.value for r in profile.limits}
    base = Limits()
    return Limits(
        max_risk_per_trade=values.get("max_risk_per_trade", base.max_risk_per_trade),
        max_leverage=values.get("max_leverage", base.max_leverage),
        max_daily_loss=values.get("max_daily_loss", base.max_daily_loss),
        max_weekly_loss=values.get("max_weekly_loss", base.max_weekly_loss),
        max_open_positions=int(values.get("max_open_positions", base.max_open_positions)),
        min_reward_risk=values.get("min_reward_risk", base.min_reward_risk),
    )


def costs_of(profile: RiskProfile) -> CostModel:
    return CostModel(fee_rate=profile.fee_rate, slippage_rate=profile.slippage_rate)


def save_profile(
    db: Session, user_id: uuid.UUID, row: RiskProfile | None, data: dict[str, Any], limits: dict[str, Decimal]
) -> RiskProfile:
    first = db.scalar(select(RiskProfile.id).where(RiskProfile.user_id == user_id)) is None
    make_default = bool(data.pop("is_default", False)) or first
    if row is None:
        row = RiskProfile(user_id=user_id, is_default=False, limits=[], **data)
        db.add(row)
    else:
        for key, value in data.items():
            setattr(row, key, value)
    existing = {r.kind: r for r in row.limits}
    for kind, value in limits.items():
        if kind in existing:
            existing[kind].value = value
        else:
            row.limits.append(RiskLimit(kind=kind, value=value))
    db.flush()
    if make_default and not row.is_default:
        db.execute(
            update(RiskProfile)
            .where(RiskProfile.user_id == user_id, RiskProfile.is_default)
            .values(is_default=False)
        )
        row.is_default = True
    db.flush()
    audit(db, user_id, "risk_profile.saved", "risk_profile", row.id, limits=limits, equity=row.account_equity)
    return row


def record(db: Session, user_id: uuid.UUID, kind: str, inputs: Any, result: Any) -> None:
    db.add(RiskAssessment(user_id=user_id, kind=kind, inputs=jsonable(inputs), result=jsonable(result)))
