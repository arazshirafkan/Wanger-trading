from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import select

from backend.api.deps import CurrentUser, Db
from backend.core.platform_models import allow_purge, audit
from backend.core.schemas import In, Ok, Out
from backend.modules.strategies import service
from backend.modules.strategies.models import Strategy, StrategyVersion
from backend.modules.strategies.rules import ParameterDef, RuleDefinition

router = APIRouter(prefix="/strategies", tags=["strategies"])


class VersionIn(In):
    kind: Literal["rules", "python"]
    definition: RuleDefinition | None = None
    code: str | None = Field(default=None, max_length=20_000)
    parameters: list[ParameterDef] = Field(default=[], max_length=4)
    changelog: str = Field(default="", max_length=300)


class StrategyIn(In):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=5000)
    version: VersionIn


class StrategyPatch(In):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=5000)
    archived: bool | None = None


class ParameterOut(Out):
    name: str
    default: float
    min: float
    max: float
    step: float
    integer: bool


class VersionOut(Out):
    id: uuid.UUID
    number: int
    kind: str
    definition: dict[str, Any] | None
    code: str | None
    changelog: str
    created_at: datetime
    parameters: list[ParameterOut]


class StrategyOut(Out):
    id: uuid.UUID
    name: str
    description: str
    archived: bool
    created_at: datetime
    updated_at: datetime
    versions: list[VersionOut]


def _version_args(v: VersionIn) -> dict[str, Any]:
    return {
        "kind": v.kind,
        "definition": v.definition,
        "code": v.code,
        "parameters": v.parameters,
        "changelog": v.changelog,
    }


@router.get("")
def list_strategies(user: CurrentUser, db: Db) -> list[StrategyOut]:
    rows = db.scalars(
        select(Strategy).where(Strategy.user_id == user.id).order_by(Strategy.archived, Strategy.name)
    )
    return [StrategyOut.model_validate(s) for s in rows]


@router.post("", status_code=201)
def create_strategy(body: StrategyIn, user: CurrentUser, db: Db) -> StrategyOut:
    return StrategyOut.model_validate(
        service.create(db, user.id, body.name, body.description, _version_args(body.version))
    )


@router.post("/validate")
def validate_strategy(body: VersionIn, _: CurrentUser) -> Ok:
    service.validate_version(body.kind, body.definition, body.code, body.parameters)
    return Ok()


@router.get("/{strategy_id}")
def get_strategy(strategy_id: uuid.UUID, user: CurrentUser, db: Db) -> StrategyOut:
    return StrategyOut.model_validate(service.get_strategy(db, user.id, strategy_id))


@router.patch("/{strategy_id}")
def update_strategy(strategy_id: uuid.UUID, body: StrategyPatch, user: CurrentUser, db: Db) -> StrategyOut:
    row = service.get_strategy(db, user.id, strategy_id)
    service.rename(db, row, body.model_dump(exclude_none=True))
    return StrategyOut.model_validate(row)


@router.post("/{strategy_id}/versions", status_code=201)
def create_version(strategy_id: uuid.UUID, body: VersionIn, user: CurrentUser, db: Db) -> VersionOut:
    row = service.get_strategy(db, user.id, strategy_id, lock=True)
    version: StrategyVersion = service.add_version(db, user.id, row, **_version_args(body))
    db.refresh(version)
    return VersionOut.model_validate(version)


@router.delete("/{strategy_id}")
def delete_strategy(strategy_id: uuid.UUID, user: CurrentUser, db: Db) -> Ok:
    """Deletes its versions and backtests. Committed decisions keep their own full copy."""
    row = service.get_strategy(db, user.id, strategy_id)
    audit(db, user.id, "strategy.deleted", "strategy", row.id, name=row.name)
    db.flush()
    allow_purge(db)
    db.delete(row)
    return Ok()
