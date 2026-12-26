from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from pydantic import AfterValidator, Field
from sqlalchemy import func, select

from backend.api.deps import CurrentUser, Db
from backend.core.clock import utcnow
from backend.core.errors import ConflictError, NotFoundError
from backend.core.money import jsonable
from backend.core.platform_models import audit
from backend.core.schemas import Currency, Dec, DecIn, In, NonNegDec, Ok, Out, PosDec
from backend.modules.entitlements.service import check_count
from backend.modules.instruments.service import get_instrument
from backend.modules.portfolio import service
from backend.modules.portfolio.models import Portfolio, PortfolioPosition
from backend.modules.risk.domain import exposure

router = APIRouter(prefix="/portfolios", tags=["portfolio"])


def _non_zero(v: Decimal) -> Decimal:
    if v == 0:
        raise ValueError("quantity cannot be zero")
    return v


class PortfolioIn(In):
    name: str = Field(min_length=1, max_length=80)
    currency: Currency = "USD"
    cash: NonNegDec = Decimal(0)


class PortfolioPatch(In):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    cash: NonNegDec | None = None


class PositionIn(In):
    instrument_id: uuid.UUID
    quantity: Annotated[DecIn, AfterValidator(_non_zero)]
    average_price: PosDec
    manual_price: PosDec | None = None


class HoldingOut(Out):
    id: uuid.UUID
    instrument_id: uuid.UUID
    symbol: str
    name: str
    asset_class: str
    quote_currency: str
    quantity: Dec
    average_price: Dec
    manual_price: Dec | None
    price: Dec | None
    price_source: str | None
    price_at: datetime | None
    freshness: str
    market_value: Dec | None
    cost: Dec | None
    unrealised_pnl: Dec | None


class PortfolioOut(Out):
    id: uuid.UUID
    name: str
    currency: str
    cash: Dec
    created_at: datetime
    value: Dec | None
    cost: Dec | None
    unrealised_pnl: Dec | None
    complete: bool
    holdings: list[HoldingOut]


def _out(db: Db, p: Portfolio) -> PortfolioOut:
    v = service.value_portfolio(db, p)
    service.record_valuation(db, p, v)
    return PortfolioOut(
        id=p.id, name=p.name, currency=p.currency, cash=p.cash, created_at=p.created_at, value=v.value, cost=v.cost,
        unrealised_pnl=v.unrealised_pnl, complete=v.complete,
        holdings=[
            HoldingOut(
                id=h.row.id, instrument_id=h.row.instrument_id, symbol=h.row.instrument.symbol, name=h.row.instrument.name,
                asset_class=h.row.instrument.asset_class, quote_currency=h.row.instrument.quote_currency, quantity=h.row.quantity,
                average_price=h.row.average_price, manual_price=h.row.manual_price, price=h.price, price_source=h.price_source,
                price_at=h.price_at, freshness=h.freshness, market_value=h.market_value, cost=h.cost, unrealised_pnl=h.unrealised_pnl,
            )
            for h in v.holdings
        ],
    )  # fmt: skip


@router.get("")
def list_portfolios(user: CurrentUser, db: Db) -> list[PortfolioOut]:
    return [
        _out(db, p)
        for p in db.scalars(
            select(Portfolio).where(Portfolio.user_id == user.id).order_by(Portfolio.created_at)
        )
    ]


@router.post("", status_code=201)
def create_portfolio(body: PortfolioIn, user: CurrentUser, db: Db) -> PortfolioOut:
    count = db.scalar(select(func.count()).select_from(Portfolio).where(Portfolio.user_id == user.id)) or 0
    check_count(db, user.id, "portfolios", count)
    if db.scalar(select(Portfolio.id).where(Portfolio.user_id == user.id, Portfolio.name == body.name)):
        raise ConflictError("name_taken", "this name is already used", field="name")
    row = Portfolio(user_id=user.id, positions=[], **body.model_dump())
    db.add(row)
    db.flush()
    db.refresh(row)
    audit(db, user.id, "portfolio.created", "portfolio", row.id)
    return _out(db, row)


@router.get("/{portfolio_id}")
def get_portfolio(portfolio_id: uuid.UUID, user: CurrentUser, db: Db) -> PortfolioOut:
    return _out(db, service.get_portfolio(db, user.id, portfolio_id))


@router.patch("/{portfolio_id}")
def update_portfolio(
    portfolio_id: uuid.UUID, body: PortfolioPatch, user: CurrentUser, db: Db
) -> PortfolioOut:
    row = service.get_portfolio(db, user.id, portfolio_id)
    if body.name and db.scalar(
        select(Portfolio.id).where(
            Portfolio.user_id == user.id, Portfolio.name == body.name, Portfolio.id != row.id
        )
    ):
        raise ConflictError("name_taken", "this name is already used", field="name")
    for key, value in body.model_dump(exclude_none=True).items():
        setattr(row, key, value)
    db.flush()
    return _out(db, row)


@router.delete("/{portfolio_id}")
def delete_portfolio(portfolio_id: uuid.UUID, user: CurrentUser, db: Db) -> Ok:
    row = service.get_portfolio(db, user.id, portfolio_id)
    audit(db, user.id, "portfolio.deleted", "portfolio", row.id, name=row.name)
    db.delete(row)
    return Ok()


@router.put("/{portfolio_id}/positions")
def put_position(portfolio_id: uuid.UUID, body: PositionIn, user: CurrentUser, db: Db) -> PortfolioOut:
    """Create or replace the holding of one instrument."""
    portfolio = service.get_portfolio(db, user.id, portfolio_id)
    instrument = get_instrument(db, user.id, body.instrument_id)
    row = next((p for p in portfolio.positions if p.instrument_id == instrument.id), None)
    if row is None:
        row = PortfolioPosition(instrument_id=instrument.id, instrument=instrument)
        portfolio.positions.append(row)
    row.quantity, row.average_price = body.quantity, body.average_price
    row.manual_price, row.manual_price_at = body.manual_price, utcnow() if body.manual_price else None
    db.flush()
    return _out(db, portfolio)


@router.delete("/{portfolio_id}/positions/{position_id}")
def delete_position(
    portfolio_id: uuid.UUID, position_id: uuid.UUID, user: CurrentUser, db: Db
) -> PortfolioOut:
    portfolio = service.get_portfolio(db, user.id, portfolio_id)
    row = next((p for p in portfolio.positions if p.id == position_id), None)
    if row is None:
        raise NotFoundError("position")
    portfolio.positions.remove(row)
    db.flush()
    return _out(db, portfolio)


@router.get("/{portfolio_id}/analysis")
def analysis(
    portfolio_id: uuid.UUID, user: CurrentUser, db: Db, days: Annotated[int, Query(ge=30, le=720)] = 180
) -> dict[str, Any]:
    portfolio = service.get_portfolio(db, user.id, portfolio_id)
    value = service.value_portfolio(db, portfolio)
    result = {
        "currency": portfolio.currency,
        "complete": value.complete,
        "exposure": exposure(service.risk_holdings(value), value.value),
        "correlation": service.correlations(db, [p.instrument for p in portfolio.positions], days),
        "valuations": [{"ts": v.day, "value": v.value} for v in service.valuations(db, portfolio.id)],
        "hypothetical": service.buy_and_hold_history(db, portfolio, days),
    }
    return dict(jsonable(result))


class RebalanceIn(In):
    method: Literal["custom", "equal", "inverse_volatility"]
    targets: dict[uuid.UUID, Annotated[DecIn, Field(ge=0, le=1)]] = Field(default={}, max_length=200)
    cash_weight: Annotated[DecIn, Field(ge=0, lt=1)] = Decimal(0)
    fee_rate: Annotated[DecIn, Field(ge=0, le=Decimal("0.05"))] = Decimal("0.001")


@router.post("/{portfolio_id}/rebalance")
def rebalance(portfolio_id: uuid.UUID, body: RebalanceIn, user: CurrentUser, db: Db) -> dict[str, Any]:
    """What it would take to reach the wanted weights. Nothing is ordered or changed."""
    portfolio = service.get_portfolio(db, user.id, portfolio_id)
    result = service.rebalance(
        db, portfolio, body.method, dict(body.targets), body.cash_weight, body.fee_rate
    )
    return dict(jsonable(result))
