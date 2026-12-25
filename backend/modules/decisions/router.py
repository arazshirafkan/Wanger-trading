from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from pydantic import Field, model_validator
from sqlalchemy import func, select

from backend.api.deps import CurrentUser, Db
from backend.core.errors import NotFoundError, ValidationError
from backend.core.money import jsonable, plain
from backend.core.platform_models import allow_purge, audit
from backend.core.schemas import Dec, In, Ok, Out, Page, PosDec
from backend.modules.decisions import domain, service
from backend.modules.decisions.models import DecisionEvent, GuardianSettings, TradeThesis, UserRuleRow
from backend.modules.entitlements.service import check_count
from backend.modules.instruments.service import get_instrument
from backend.modules.journal.router import Emotion, Text
from backend.modules.market_data.router import Timeframe
from backend.modules.risk.service import get_profile
from backend.modules.strategies.models import Strategy, StrategyVersion

router = APIRouter(prefix="/decisions", tags=["decisions"])


class DecisionFields(In):
    direction: Literal["long", "short"]
    timeframe: Timeframe
    order_type: Literal["market", "limit", "stop"] = "market"
    entry_price: PosDec
    stop_loss: PosDec | None = None
    take_profits: list[PosDec] = Field(default=[], max_length=5)
    quantity: PosDec | None = None
    thesis: Text = ""
    entry_rationale: Text = ""
    invalidation: Text = ""
    holding_hours: Annotated[PosDec, Field(le=100_000)] | None = None
    evidence: list[Annotated[str, Field(min_length=1, max_length=500)]] = Field(default=[], max_length=20)
    emotional_state: Emotion | None = None
    risk_profile_id: uuid.UUID | None = None
    strategy_version_id: uuid.UUID | None = None


class DecisionIn(DecisionFields):
    instrument_id: uuid.UUID


class SnapshotOut(Out):
    id: uuid.UUID
    decided_at: datetime
    content_hash: str
    score: Dec


class DecisionOut(Out):
    id: uuid.UUID
    created_at: datetime
    updated_at: datetime
    status: str
    instrument_id: uuid.UUID
    symbol: str
    asset_class: str
    quote_currency: str
    direction: str
    timeframe: str
    order_type: str
    entry_price: Dec
    stop_loss: Dec | None
    take_profits: list[str]
    quantity: Dec | None
    thesis: str
    entry_rationale: str
    invalidation: str
    holding_hours: Dec | None
    evidence: list[str]
    emotional_state: str | None
    risk_profile_id: uuid.UUID | None
    strategy_version_id: uuid.UUID | None
    snapshot: SnapshotOut | None

    @classmethod
    def of(cls, t: TradeThesis) -> DecisionOut:
        extra = {"symbol", "asset_class", "quote_currency", "snapshot"}
        return cls(
            **{n: getattr(t, n) for n in cls.model_fields if n not in extra},
            symbol=t.instrument.symbol, asset_class=t.instrument.asset_class, quote_currency=t.instrument.quote_currency,
            snapshot=SnapshotOut.model_validate(t.snapshot) if t.snapshot else None,
        )  # fmt: skip


class CommitIn(In):
    acknowledge_blockers: bool = False


class NoteIn(In):
    kind: Literal["note", "plan_change"]
    text: str = Field(min_length=1, max_length=5000)


class ReasonIn(In):
    reason: str = Field(default="", max_length=1000)


def _payload(body: DecisionFields, user_id: uuid.UUID, db: Db) -> dict[str, Any]:
    data = body.model_dump()
    data["take_profits"] = [plain(x) for x in data["take_profits"]]
    if body.risk_profile_id:
        get_profile(db, user_id, body.risk_profile_id)
    if body.strategy_version_id and not db.scalar(
        select(StrategyVersion.id).join(Strategy, Strategy.id == StrategyVersion.strategy_id)
        .where(StrategyVersion.id == body.strategy_version_id, Strategy.user_id == user_id)
    ):  # fmt: skip
        raise NotFoundError("strategy version")
    return data


@router.get("")
def list_decisions(
    user: CurrentUser, db: Db, status: Literal["draft", "committed", "closed", "abandoned"] | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50, offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[DecisionOut]:  # fmt: skip
    query = select(TradeThesis).where(TradeThesis.user_id == user.id)
    if status:
        query = query.where(TradeThesis.status == status)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(TradeThesis.created_at.desc()).limit(limit).offset(offset))
    return Page(items=[DecisionOut.of(t) for t in rows], total=total)


@router.post("", status_code=201)
def create_decision(body: DecisionIn, user: CurrentUser, db: Db) -> DecisionOut:
    instrument = get_instrument(db, user.id, body.instrument_id)
    data = _payload(body, user.id, db)
    data.pop("instrument_id")
    thesis = TradeThesis(
        user_id=user.id, instrument_id=instrument.id, instrument=instrument, status="draft", **data
    )
    db.add(thesis)
    db.flush()
    service.add_event(db, thesis, "draft_created")
    db.refresh(thesis)
    return DecisionOut.of(thesis)


# --- rules and scoring weights (declared before /{id} so the paths are not shadowed) --------


class RuleIn(In):
    name: str = Field(min_length=1, max_length=120)
    kind: Literal[
        "max_risk_pct", "min_reward_risk", "allowed_sessions", "allowed_directions", "allowed_timeframes", "blocked_symbols",
        "min_evidence", "max_trades_per_day", "require_strategy", "min_thesis_length",
    ]  # fmt: skip
    params: dict[str, Any] = {}
    is_active: bool = True

    @model_validator(mode="after")
    def _params(self) -> RuleIn:
        choices = {
            "allowed_sessions": {"asia", "london", "new_york", "london_new_york", "off_hours"},
            "allowed_directions": {"long", "short"},
            "allowed_timeframes": set(domain.TIMEFRAME_HOURS),
        }
        if self.kind == "require_strategy":
            self.params = {}
        elif self.kind in choices or self.kind == "blocked_symbols":
            values = self.params.get("values")
            if (
                not isinstance(values, list)
                or not values
                or not all(isinstance(v, str) and len(v) <= 40 for v in values)
            ):
                raise ValueError("params.values must be a non-empty list of text")
            if self.kind in choices and not set(values) <= choices[self.kind]:
                raise ValueError("params.values contains an unknown choice")
            self.params = {
                "values": [v.upper() for v in values] if self.kind == "blocked_symbols" else values
            }
        else:
            try:
                value = Decimal(str(self.params.get("value")))
            except ArithmeticError as exc:
                raise ValueError("params.value must be a number") from exc
            if not value.is_finite() or not 0 < value <= 100_000:
                raise ValueError("params.value is out of range")
            if self.kind in ("min_evidence", "max_trades_per_day", "min_thesis_length") and value % 1:
                raise ValueError("params.value must be a whole number")
            self.params = {"value": plain(value)}
        return self


class RuleOut(Out):
    id: uuid.UUID
    name: str
    kind: str
    params: dict[str, Any]
    is_active: bool


@router.get("/rules")
def list_rules(user: CurrentUser, db: Db) -> list[RuleOut]:
    rows = db.scalars(
        select(UserRuleRow).where(UserRuleRow.user_id == user.id).order_by(UserRuleRow.created_at)
    )
    return [RuleOut.model_validate(r) for r in rows]


@router.post("/rules", status_code=201)
def create_rule(body: RuleIn, user: CurrentUser, db: Db) -> RuleOut:
    count = (
        db.scalar(select(func.count()).select_from(UserRuleRow).where(UserRuleRow.user_id == user.id)) or 0
    )
    check_count(db, user.id, "user_rules", count)
    row = UserRuleRow(user_id=user.id, **body.model_dump())
    db.add(row)
    db.flush()
    audit(db, user.id, "rule.created", "rule", row.id, name=row.name)
    return RuleOut.model_validate(row)


def _rule(db: Db, user_id: uuid.UUID, rule_id: uuid.UUID) -> UserRuleRow:
    row = db.scalar(select(UserRuleRow).where(UserRuleRow.id == rule_id, UserRuleRow.user_id == user_id))
    if row is None:
        raise NotFoundError("rule")
    return row


@router.put("/rules/{rule_id}")
def update_rule(rule_id: uuid.UUID, body: RuleIn, user: CurrentUser, db: Db) -> RuleOut:
    row = _rule(db, user.id, rule_id)
    for key, value in body.model_dump().items():
        setattr(row, key, value)
    audit(db, user.id, "rule.updated", "rule", row.id, name=row.name)
    db.flush()
    return RuleOut.model_validate(row)


@router.delete("/rules/{rule_id}")
def delete_rule(rule_id: uuid.UUID, user: CurrentUser, db: Db) -> Ok:
    row = _rule(db, user.id, rule_id)
    audit(db, user.id, "rule.deleted", "rule", row.id, name=row.name)
    db.delete(row)
    return Ok()


class WeightsIn(In):
    weights: dict[str, Annotated[int, Field(ge=0, le=100)]]


@router.get("/scoring")
def get_scoring(user: CurrentUser, db: Db) -> dict[str, Any]:
    return {
        "ruleset_version": domain.RULESET_VERSION,
        "weights": service.weights(db, user.id),
        "defaults": domain.DEFAULT_WEIGHTS,
    }


@router.put("/scoring")
def set_scoring(body: WeightsIn, user: CurrentUser, db: Db) -> dict[str, Any]:
    if unknown := body.weights.keys() - domain.DEFAULT_WEIGHTS.keys():
        raise ValidationError("unknown_check", "unknown check", field="weights", checks=sorted(unknown))
    if not any({**domain.DEFAULT_WEIGHTS, **body.weights}.values()):
        raise ValidationError("weights_zero", "at least one weight must be positive", field="weights")
    row = db.get(GuardianSettings, user.id)
    if row is None:
        db.add(GuardianSettings(user_id=user.id, weights=body.weights))
    else:
        row.weights = body.weights
    audit(db, user.id, "scoring.updated", "guardian_settings", user.id, weights=body.weights)
    db.flush()
    return get_scoring(user, db)


# --- single decision -----------------------------------------------------------------------


@router.get("/{thesis_id}")
def get_decision(thesis_id: uuid.UUID, user: CurrentUser, db: Db) -> DecisionOut:
    return DecisionOut.of(service.get_thesis(db, user.id, thesis_id))


@router.put("/{thesis_id}")
def update_decision(thesis_id: uuid.UUID, body: DecisionFields, user: CurrentUser, db: Db) -> DecisionOut:
    thesis = service.get_thesis(db, user.id, thesis_id, lock=True)
    service.update_draft(db, thesis, _payload(body, user.id, db))
    return DecisionOut.of(thesis)


@router.post("/{thesis_id}/assess")
def assess(thesis_id: uuid.UUID, user: CurrentUser, db: Db) -> dict[str, Any]:
    thesis = service.get_thesis(db, user.id, thesis_id)
    if thesis.snapshot:
        stored: dict[str, Any] = thesis.snapshot.content
        return {
            **stored["assessment"],
            "currency": stored["risk_profile"]["currency"],
            "limitations": stored["limitations"],
            "frozen": True,
        }
    result, profile, _, limitations = service.assess(db, user, thesis)
    return {**jsonable(result), "currency": profile.currency, "limitations": limitations, "frozen": False}


@router.post("/{thesis_id}/commit")
def commit(thesis_id: uuid.UUID, body: CommitIn, user: CurrentUser, db: Db) -> DecisionOut:
    thesis = service.get_thesis(db, user.id, thesis_id, lock=True)
    service.commit(db, user, thesis, body.acknowledge_blockers)
    return DecisionOut.of(thesis)


@router.post("/{thesis_id}/abandon")
def abandon(thesis_id: uuid.UUID, body: ReasonIn, user: CurrentUser, db: Db) -> DecisionOut:
    thesis = service.get_thesis(db, user.id, thesis_id, lock=True)
    service.abandon(db, user, thesis, body.reason)
    return DecisionOut.of(thesis)


@router.post("/{thesis_id}/events", status_code=201)
def add_note(thesis_id: uuid.UUID, body: NoteIn, user: CurrentUser, db: Db) -> Ok:
    thesis = service.get_thesis(db, user.id, thesis_id)
    service.add_event(db, thesis, body.kind, text=body.text)
    return Ok()


@router.get("/{thesis_id}/events")
def list_events(thesis_id: uuid.UUID, user: CurrentUser, db: Db) -> list[dict[str, Any]]:
    service.get_thesis(db, user.id, thesis_id)
    rows = db.scalars(
        select(DecisionEvent).where(DecisionEvent.thesis_id == thesis_id).order_by(DecisionEvent.created_at)
    )
    return [{"id": e.id, "at": e.created_at, "kind": e.kind, "detail": e.detail} for e in rows]


@router.delete("/{thesis_id}")
def delete_draft(thesis_id: uuid.UUID, user: CurrentUser, db: Db) -> Ok:
    thesis = service.get_thesis(db, user.id, thesis_id, lock=True)
    if thesis.status != "draft":
        raise ValidationError("decision_locked", "only a draft can be deleted")
    allow_purge(db)  # the draft's own event trail goes with it
    db.delete(thesis)
    return Ok()
