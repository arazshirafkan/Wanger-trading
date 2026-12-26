from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.core.errors import ConflictError, NotFoundError, ValidationError
from backend.core.platform_models import audit
from backend.modules.backtesting.sandbox import validate_code
from backend.modules.entitlements.service import check_count
from backend.modules.strategies.models import Strategy, StrategyParameter, StrategyVersion
from backend.modules.strategies.rules import ParameterDef, RuleDefinition, check_params


def get_strategy(db: Session, user_id: uuid.UUID, strategy_id: uuid.UUID, *, lock: bool = False) -> Strategy:
    query = select(Strategy).where(Strategy.id == strategy_id, Strategy.user_id == user_id)
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise NotFoundError("strategy")
    return row


def get_version(db: Session, user_id: uuid.UUID, version_id: uuid.UUID) -> StrategyVersion:
    row = db.scalar(
        select(StrategyVersion).join(Strategy, Strategy.id == StrategyVersion.strategy_id)
        .where(StrategyVersion.id == version_id, Strategy.user_id == user_id)
    )  # fmt: skip
    if row is None:
        raise NotFoundError("strategy version")
    return row


def _name_free(db: Session, user_id: uuid.UUID, name: str, strategy_id: uuid.UUID | None = None) -> None:
    query = select(Strategy.id).where(Strategy.user_id == user_id, Strategy.name == name)
    if strategy_id:
        query = query.where(Strategy.id != strategy_id)
    if db.scalar(query):
        raise ConflictError("name_taken", "this name is already used", field="name")


def validate_version(
    kind: str, definition: RuleDefinition | None, code: str | None, parameters: list[ParameterDef]
) -> None:
    if len({p.name for p in parameters}) != len(parameters):
        raise ValidationError("duplicate_parameter", "parameter names must be unique", field="parameters")
    if kind == "rules":
        if definition is None or code is not None:
            raise ValidationError(
                "strategy_shape", "a rule strategy needs a definition and no code", field="definition"
            )
        check_params(definition, parameters)
    else:
        if not code or definition is not None:
            raise ValidationError(
                "strategy_shape", "a Python strategy needs code and no definition", field="code"
            )
        validate_code(code)


def add_version(
    db: Session, user_id: uuid.UUID, strategy: Strategy, *, kind: str, definition: RuleDefinition | None, code: str | None,
    parameters: list[ParameterDef], changelog: str,
) -> StrategyVersion:  # fmt: skip
    validate_version(kind, definition, code, parameters)
    number = (
        db.scalar(select(func.max(StrategyVersion.number)).where(StrategyVersion.strategy_id == strategy.id))
        or 0
    ) + 1
    row = StrategyVersion(
        strategy_id=strategy.id, number=number, kind=kind, definition=definition.model_dump(exclude_none=True) if definition else None,
        code=code, changelog=changelog, parameters=[StrategyParameter(**p.model_dump()) for p in parameters],
    )  # fmt: skip
    db.add(row)
    audit(db, user_id, "strategy.version_created", "strategy", strategy.id, number=number)
    db.flush()
    return row


def create(db: Session, user_id: uuid.UUID, name: str, description: str, version: dict[str, Any]) -> Strategy:
    count = db.scalar(select(func.count()).select_from(Strategy).where(Strategy.user_id == user_id)) or 0
    check_count(db, user_id, "strategies", count)
    _name_free(db, user_id, name)
    row = Strategy(user_id=user_id, name=name, description=description, versions=[])
    db.add(row)
    db.flush()
    add_version(db, user_id, row, **version)
    db.refresh(row)
    return row


def rename(db: Session, row: Strategy, changes: dict[str, Any]) -> None:
    if "name" in changes:
        _name_free(db, row.user_id, changes["name"], row.id)
    for key, value in changes.items():
        setattr(row, key, value)
    db.flush()
    db.refresh(row)
