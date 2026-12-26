from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from pydantic import Field, model_validator
from sqlalchemy import select

from backend.adapters.base import TIMEFRAMES
from backend.api.deps import CurrentUser, Db
from backend.core.errors import ConflictError, UnavailableError
from backend.core.money import floor_to_step, jsonable
from backend.core.platform_models import audit
from backend.core.schemas import Currency, Dec, DecIn, In, NonNegDec, Ok, Out, PosDec
from backend.modules.analysis.indicators import atr
from backend.modules.analysis.service import closed_bars
from backend.modules.instruments.models import Instrument
from backend.modules.instruments.service import domain_spec, get_instrument
from backend.modules.market_data import calendars
from backend.modules.market_data.router import Timeframe
from backend.modules.market_data.service import convert, get_candles
from backend.modules.paper_trading import service as paper
from backend.modules.paper_trading.models import PaperAccount
from backend.modules.portfolio import service as portfolios
from backend.modules.portfolio.models import Portfolio
from backend.modules.risk import analytics, domain, service
from backend.modules.risk import holdings as book
from backend.modules.risk.models import RiskProfile

router = APIRouter(prefix="/risk", tags=["risk"])
Fraction = Annotated[DecIn, Field(gt=0, le=1)]
CostRate = Annotated[DecIn, Field(ge=0, le=Decimal("0.05"))]


class LimitsIn(In):
    max_risk_per_trade: Fraction = Decimal("0.01")
    max_leverage: Annotated[DecIn, Field(gt=0, le=200)] = Decimal(1)
    max_daily_loss: Fraction = Decimal("0.03")
    max_weekly_loss: Fraction = Decimal("0.06")
    max_open_positions: int = Field(default=5, ge=1, le=1000)
    min_reward_risk: Annotated[DecIn, Field(gt=0, le=100)] = Decimal("1.5")

    @model_validator(mode="after")
    def _week_covers_day(self) -> LimitsIn:
        if self.max_weekly_loss < self.max_daily_loss:
            raise ValueError("the weekly loss limit cannot be below the daily one")
        return self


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
    max_weekly_loss: Dec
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


def _held(
    db: Db, user_id: uuid.UUID, scope: Scope, scope_id: uuid.UUID
) -> tuple[str, str, list[tuple[Instrument, Decimal]], Decimal | None, bool]:
    """Like ``_holdings``, with the instruments themselves."""
    if scope == "paper":
        account = paper.get_account(db, user_id, scope_id)
        v = paper.value_account(db, account)
        held = [(p.row.instrument, p.market_value) for p in v.positions if p.market_value is not None]
        return account.name, account.currency, held, v.equity, v.complete
    portfolio = portfolios.get_portfolio(db, user_id, scope_id)
    pv = portfolios.value_portfolio(db, portfolio)
    held = [(p.row.instrument, p.market_value) for p in pv.holdings if p.market_value is not None]
    return portfolio.name, portfolio.currency, held, pv.value, pv.complete


@router.get("/analytics/{scope}/{scope_id}")
def risk_analytics(
    scope: Scope, scope_id: uuid.UUID, user: CurrentUser, db: Db, days: Annotated[int, Query(ge=60, le=1000)] = 365,
    benchmark_id: uuid.UUID | None = None,
) -> dict[str, Any]:  # fmt: skip
    """VaR, CVaR, volatility, drawdown, risk contribution and benchmark comparison of today's holdings."""
    name, currency, held, equity, complete = _held(db, user.id, scope, scope_id)
    if benchmark_id:
        benchmark: Instrument | None = get_instrument(db, user.id, benchmark_id)
    else:
        symbol = book.benchmark_symbol([i for i, _ in held], [v for _, v in held])
        benchmark = db.scalar(
            select(Instrument).where(Instrument.owner_id.is_(None), Instrument.symbol == symbol)
        )
    result = book.analyse(db, held, equity, currency, complete, days, benchmark)
    return dict(jsonable({"scope": scope, "id": scope_id, "name": name, **result}))


class MarginIn(In):
    direction: Literal["long", "short"]
    entry_price: PosDec
    notional: PosDec
    leverage: Annotated[DecIn, Field(ge=1, le=200)]
    maintenance_rate: Annotated[DecIn, Field(ge=0, lt=1)] = Decimal("0.005")
    stop_loss: PosDec | None = None
    currency: Currency


@router.post("/margin")
def margin(body: MarginIn, _: CurrentUser) -> dict[str, Any]:
    """Margin and an estimated liquidation price. For learning: nothing here trades with borrowed money."""
    result = analytics.margin(
        body.direction, body.entry_price, body.notional, body.leverage, body.maintenance_rate, body.stop_loss
    )
    return dict(
        jsonable(
            {
                "currency": body.currency,
                "margin": result,
                "assumptions": ["isolated", "no_funding", "no_fees", "no_tiers"],
            }
        )
    )


class VolatilityIn(In):
    instrument_id: uuid.UUID
    timeframe: Timeframe = "1d"
    direction: Literal["long", "short"]
    entry_price: PosDec
    multiple: Annotated[DecIn, Field(gt=0, le=20)]
    period: Annotated[int, Field(ge=2, le=100)] = 14
    equity: PosDec | None = None
    currency: Currency | None = None
    target_volatility: Annotated[DecIn, Field(gt=0, le=5)] | None = None

    @model_validator(mode="after")
    def _together(self) -> VolatilityIn:
        given = [x is not None for x in (self.equity, self.currency, self.target_volatility)]
        if any(given) and not all(given):
            raise ValueError("equity, currency and target_volatility belong together")
        return self


@router.post("/volatility")
def volatility(body: VolatilityIn, user: CurrentUser, db: Db) -> dict[str, Any]:
    """A stop at a chosen multiple of the measured ATR and, if wanted, a size for a chosen volatility."""
    instrument = get_instrument(db, user.id, body.instrument_id)
    series = get_candles(db, instrument, body.timeframe, limit=300)
    bars, has_range, _ = closed_bars(series)
    measured = atr(bars.high, bars.low, bars.close, body.period)
    if len(bars) < body.period * 3 or not measured[-1] > 0:
        raise UnavailableError("not_enough_data", "there are too few bars for this period", bars=len(bars))
    value = Decimal(repr(float(measured[-1])))
    spec = instrument.spec
    result: dict[str, Any] = {
        "atr": value, "atr_fraction": value / body.entry_price, "quote_currency": instrument.quote_currency,
        "stop_loss": analytics.atr_stop(body.direction, body.entry_price, value, body.multiple, spec.tick_size),
        "timeframe": body.timeframe, "period": body.period, "last_bar": [c.ts for c in series.candles if c.is_closed][-1], "source": series.source,
        "freshness": series.freshness, "single_daily_price": not has_range, "target": None,
    }  # fmt: skip
    if body.equity and body.currency and body.target_volatility:
        per_year = calendars.bars_per_year(instrument.exchange.calendar, TIMEFRAMES[body.timeframe])
        yearly = domain.annualised_volatility([float(x) for x in bars.close[-91:]], per_year)
        if not yearly:
            raise UnavailableError("not_enough_data", "the volatility cannot be measured", bars=len(bars))
        notional = analytics.volatility_target_notional(
            body.equity, body.target_volatility, Decimal(repr(yearly))
        )
        fx = convert(db, instrument.quote_currency, body.currency)
        quantity = floor_to_step(
            notional / (body.entry_price * spec.multiplier * fx.rate), spec.quantity_step
        )
        result["target"] = {
            "annual_volatility": yearly, "notional": quantity * body.entry_price * spec.multiplier * fx.rate, "quantity": quantity,
            "leverage": quantity * body.entry_price * spec.multiplier * fx.rate / body.equity, "currency": body.currency, "fx": fx,
            "below_minimum": quantity < spec.min_quantity or quantity <= 0,
        }  # fmt: skip
    return dict(jsonable(result))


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
        raise ConflictError("nothing_held", "there is no open position to test")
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
    facts = today_facts(db, user, row.currency)

    def share(realised: Decimal | None) -> Decimal | None:
        return max(-realised, Decimal(0)) / row.account_equity if realised is not None else None

    day, week = share(facts.realised), share(facts.realised_week)
    if day is None or week is None:
        state = "unknown"
    elif day >= limits.max_daily_loss or week >= limits.max_weekly_loss:
        state = "breached"
    else:
        near = day >= limits.max_daily_loss * Decimal("0.7") or week >= limits.max_weekly_loss * Decimal(
            "0.7"
        )
        state = "warning" if near or facts.open_trades >= limits.max_open_positions else "ok"
    return dict(
        jsonable(
            {
                "configured": True, "state": state, "currency": row.currency, "equity": row.account_equity,
                "realised_today": facts.realised, "realised_week": facts.realised_week, "daily_loss_used": day,
                "daily_loss_limit": limits.max_daily_loss, "weekly_loss_used": week, "weekly_loss_limit": limits.max_weekly_loss,
                "open_positions": facts.open_trades, "open_positions_limit": limits.max_open_positions, "trades_today": facts.opened_today,
            }
        )
    )  # fmt: skip
