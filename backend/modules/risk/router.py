from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter
from pydantic import Field, model_validator
from sqlalchemy import select

from backend.api.deps import CurrentUser, Db
from backend.core.errors import NotFoundError
from backend.core.money import jsonable
from backend.core.platform_models import audit
from backend.core.schemas import Currency, Dec, DecIn, In, NonNegDec, Ok, Out, PosDec
from backend.modules.instruments.service import domain_spec, get_instrument
from backend.modules.market_data.service import convert
from backend.modules.paper_trading import service as paper
from backend.modules.paper_trading.models import PaperAccount
from backend.modules.portfolio import service as portfolios
from backend.modules.portfolio.models import Portfolio
from backend.modules.risk import domain, service
from backend.modules.risk.models import RiskProfile

router = APIRouter(prefix="/risk", tags=["risk"])
Fraction = Annotated[DecIn, Field(gt=0, le=1)]
CostRate = Annotated[DecIn, Field(ge=0, le=Decimal("0.05"))]


class LimitsIn(In):
    max_risk_per_trade: Fraction = Decimal("0.01")
    max_leverage: Annotated[DecIn, Field(gt=0, le=200)] = Decimal(1)
    max_daily_loss: Fraction = Decimal("0.03")
    max_open_positions: int = Field(default=5, ge=1, le=1000)
    min_reward_risk: Annotated[DecIn, Field(gt=0, le=100)] = Decimal("1.5")


class ProfileIn(In):
    name: str = Field(min_length=1, max_length=80)
    account_equity: PosDec
    currency: Currency = "USD"
    fee_rate: CostRate = Decimal("0.001")
    slippage_rate: CostRate = Decimal("0.0005")
    is_default: bool = False
    limits: LimitsIn = LimitsIn()


class LimitsOut(Out):
    max_risk_per_trade: Dec
    max_leverage: Dec
    max_daily_loss: Dec
    max_open_positions: int
    min_reward_risk: Dec


class ProfileOut(Out):
    id: uuid.UUID
    name: str
    account_equity: Dec
    currency: str
    fee_rate: Dec
    slippage_rate: Dec
    is_default: bool
    limits: LimitsOut
    updated_at: datetime

    @classmethod
    def of(cls, p: RiskProfile) -> ProfileOut:
        return cls(
            id=p.id, name=p.name, account_equity=p.account_equity, currency=p.currency, fee_rate=p.fee_rate,
            slippage_rate=p.slippage_rate, is_default=p.is_default, updated_at=p.updated_at,
            limits=LimitsOut.model_validate(service.limits_of(p)),
        )  # fmt: skip


@router.get("/profiles")
def list_profiles(user: CurrentUser, db: Db) -> list[ProfileOut]:
    rows = db.scalars(
        select(RiskProfile)
        .where(RiskProfile.user_id == user.id)
        .order_by(RiskProfile.is_default.desc(), RiskProfile.created_at)
    )
    return [ProfileOut.of(p) for p in rows]


def _limits(body: ProfileIn) -> dict[str, Decimal]:
    return {k: Decimal(v) for k, v in dict(body.limits).items()}


@router.post("/profiles", status_code=201)
def create_profile(body: ProfileIn, user: CurrentUser, db: Db) -> ProfileOut:
    row = service.save_profile(db, user.id, None, body.model_dump(exclude={"limits"}), _limits(body))
    db.refresh(row)
    return ProfileOut.of(row)


@router.put("/profiles/{profile_id}")
def update_profile(profile_id: uuid.UUID, body: ProfileIn, user: CurrentUser, db: Db) -> ProfileOut:
    row = service.get_profile(db, user.id, profile_id)
    service.save_profile(db, user.id, row, body.model_dump(exclude={"limits"}), _limits(body))
    db.refresh(row)
    return ProfileOut.of(row)


@router.delete("/profiles/{profile_id}")
def delete_profile(profile_id: uuid.UUID, user: CurrentUser, db: Db) -> Ok:
    row = service.get_profile(db, user.id, profile_id)
    other = db.scalar(
        select(RiskProfile)
        .where(RiskProfile.user_id == user.id, RiskProfile.id != row.id)
        .order_by(RiskProfile.created_at)
    )
    was_default = row.is_default
    db.delete(row)
    db.flush()
    if was_default and other:
        other.is_default = True
    audit(db, user.id, "risk_profile.deleted", "risk_profile", profile_id)
    return Ok()


class SizeIn(In):
    instrument_id: uuid.UUID
    direction: Literal["long", "short"]
    entry_price: PosDec
    stop_loss: PosDec
    take_profits: list[PosDec] = Field(default=[], max_length=5)
    equity: PosDec
    currency: Currency
    risk_fraction: Fraction | None = None
    risk_amount: PosDec | None = None
    fee_rate: CostRate = Decimal("0.001")
    slippage_rate: CostRate = Decimal("0.0005")
    fee_per_unit: NonNegDec = Decimal(0)

    @model_validator(mode="after")
    def _one_mode(self) -> SizeIn:
        if (self.risk_fraction is None) == (self.risk_amount is None):
            raise ValueError("give exactly one of risk_fraction or risk_amount")
        return self


@router.post("/position-size")
def position_size(body: SizeIn, user: CurrentUser, db: Db) -> dict[str, Any]:
    instrument = get_instrument(db, user.id, body.instrument_id)
    spec = domain_spec(instrument)
    costs = domain.CostModel(body.fee_rate, body.slippage_rate, body.fee_per_unit)
    fx = convert(db, instrument.quote_currency, body.currency)
    size = domain.position_size(
        direction=body.direction, entry=body.entry_price, stop=body.stop_loss, equity=body.equity, spec=spec,
        risk_fraction=body.risk_fraction, risk_amount=body.risk_amount, costs=costs, fx_rate=fx.rate,
    )  # fmt: skip
    ratios = [
        domain.risk_reward(body.direction, body.entry_price, body.stop_loss, t, spec, costs)
        for t in body.take_profits
    ]
    result = {
        "size": size, "reward_risk": ratios, "currency": body.currency, "quote_currency": instrument.quote_currency,
        "multiplier": spec.multiplier, "quantity_step": spec.quantity_step, "fx": fx,
    }  # fmt: skip
    service.record(db, user.id, "position_size", body, result)
    return dict(jsonable(result))


class RuinIn(In):
    win_rate: float = Field(gt=0, lt=1)
    payoff_ratio: float = Field(gt=0, le=1000)
    risk_fraction: float = Field(gt=0, lt=1)
    ruin_drawdown: float = Field(default=0.5, gt=0, lt=1)


@router.post("/ruin")
def risk_of_ruin(body: RuinIn, _: CurrentUser) -> dict[str, Any]:
    return dict(
        jsonable(
            domain.risk_of_ruin(body.win_rate, body.payoff_ratio, body.risk_fraction, body.ruin_drawdown)
        )
    )


Scope = Literal["paper", "portfolio"]


def _holdings(
    db: Db, user_id: uuid.UUID, scope: Scope, scope_id: uuid.UUID
) -> tuple[str, str, list[domain.Holding], Decimal | None, bool]:
    """(name, currency, holdings, equity, complete)"""
    if scope == "paper":
        account = paper.get_account(db, user_id, scope_id)
        v = paper.value_account(db, account)
        return account.name, account.currency, paper.holdings(v), v.equity, v.complete
    portfolio = portfolios.get_portfolio(db, user_id, scope_id)
    pv = portfolios.value_portfolio(db, portfolio)
    return portfolio.name, portfolio.currency, portfolios.risk_holdings(pv), pv.value, pv.complete


@router.get("/scopes")
def scopes(user: CurrentUser, db: Db) -> list[dict[str, Any]]:
    accounts = db.scalars(
        select(PaperAccount)
        .where(PaperAccount.user_id == user.id, ~PaperAccount.archived)
        .order_by(PaperAccount.created_at)
    )
    folios = db.scalars(select(Portfolio).where(Portfolio.user_id == user.id).order_by(Portfolio.created_at))
    return [
        *({"scope": "paper", "id": a.id, "name": a.name, "currency": a.currency} for a in accounts),
        *({"scope": "portfolio", "id": p.id, "name": p.name, "currency": p.currency} for p in folios),
    ]


@router.get("/exposure/{scope}/{scope_id}")
def get_exposure(scope: Scope, scope_id: uuid.UUID, user: CurrentUser, db: Db) -> dict[str, Any]:
    name, currency, holdings, equity, complete = _holdings(db, user.id, scope, scope_id)
    result = {
        "scope": scope, "id": scope_id, "name": name, "currency": currency, "equity": equity, "complete": complete,
        "exposure": domain.exposure(holdings, equity),
    }  # fmt: skip
    return dict(jsonable(result))


class StressIn(In):
    scope: Scope
    scope_id: uuid.UUID
    shocks: dict[Annotated[str, Field(max_length=40)], Annotated[DecIn, Field(ge=-1, le=10)]] = Field(
        min_length=1, max_length=50
    )


@router.post("/stress")
def stress(body: StressIn, user: CurrentUser, db: Db) -> dict[str, Any]:
    name, currency, holdings, equity, complete = _holdings(db, user.id, body.scope, body.scope_id)
    if not holdings:
        raise NotFoundError("open position")
    total, rows = domain.stress(holdings, dict(body.shocks))
    result = {
        "name": name, "currency": currency, "equity": equity, "complete": complete, "total_pnl": total,
        "equity_after": equity + total if equity is not None else None,
        "fraction": total / equity if equity else None, "rows": rows,
    }  # fmt: skip
    service.record(db, user.id, "stress", body, result)
    return dict(jsonable(result))


@router.get("/status")
def risk_status(user: CurrentUser, db: Db) -> dict[str, Any]:
    """Default profile limits against today's realised result and open trades."""
    from backend.modules.decisions.service import today_facts

    row = db.scalar(select(RiskProfile).where(RiskProfile.user_id == user.id, RiskProfile.is_default))
    if row is None:
        return {"configured": False}
    limits = service.limits_of(row)
    realised, open_count, today = today_facts(db, user, row.currency)
    lost = max(-realised, Decimal(0)) / row.account_equity if realised is not None else None
    state = "unknown" if lost is None else "breached" if lost >= limits.max_daily_loss else "warning" if (
        lost >= limits.max_daily_loss * Decimal("0.7") or open_count >= limits.max_open_positions
    ) else "ok"  # fmt: skip
    return dict(
        jsonable(
            {
                "configured": True, "state": state, "currency": row.currency, "equity": row.account_equity, "realised_today": realised,
                "daily_loss_used": lost, "daily_loss_limit": limits.max_daily_loss, "open_positions": open_count,
                "open_positions_limit": limits.max_open_positions, "trades_today": today,
            }
        )
    )  # fmt: skip
