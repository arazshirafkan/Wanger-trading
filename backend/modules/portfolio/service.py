from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from backend.core.clock import utcnow
from backend.core.errors import AppError, NotFoundError, UnavailableError, ValidationError
from backend.core.money import ZERO, floor_to_step, store
from backend.modules.instruments.models import Instrument
from backend.modules.market_data.service import convert, get_candles, get_quote
from backend.modules.portfolio.models import Portfolio, PortfolioPosition, PortfolioValuation
from backend.modules.risk import analytics
from backend.modules.risk import holdings as book
from backend.modules.risk.domain import Correlation, Holding, correlation_matrix


@dataclass(slots=True)
class ValuedHolding:
    row: PortfolioPosition
    price: Decimal | None
    price_source: str | None  # provider id, "manual", or None
    price_at: datetime | None
    freshness: str
    market_value: Decimal | None
    cost: Decimal | None
    unrealised_pnl: Decimal | None


@dataclass(slots=True)
class PortfolioValue:
    value: Decimal | None
    cost: Decimal | None
    unrealised_pnl: Decimal | None
    complete: bool
    holdings: list[ValuedHolding]


def get_portfolio(db: Session, user_id: uuid.UUID, portfolio_id: uuid.UUID) -> Portfolio:
    row = db.scalar(select(Portfolio).where(Portfolio.id == portfolio_id, Portfolio.user_id == user_id))
    if row is None:
        raise NotFoundError("portfolio")
    return row


def _price(db: Session, p: PortfolioPosition) -> tuple[Decimal | None, str | None, datetime | None, str]:
    if p.instrument.source_id:
        try:
            q = get_quote(db, p.instrument, max_age=timedelta(seconds=30))
            return q.last, q.source, q.provider_ts, q.freshness
        except UnavailableError:
            pass
    if p.manual_price is not None:
        return p.manual_price, "manual", p.manual_price_at, "manual"
    return None, None, None, "unavailable"


def value_portfolio(db: Session, portfolio: Portfolio) -> PortfolioValue:
    """Totals are None when any holding lacks a price or exchange rate."""
    items: list[ValuedHolding] = []
    for p in portfolio.positions:
        price, source, at, freshness = _price(db, p)
        try:
            rate = convert(db, p.instrument.quote_currency, portfolio.currency).rate
        except UnavailableError:
            items.append(ValuedHolding(p, price, source, at, "fx_unavailable", None, None, None))
            continue
        units = p.quantity * p.instrument.spec.multiplier * rate
        cost = units * p.average_price
        value = units * price if price is not None else None
        items.append(
            ValuedHolding(
                p, price, source, at, freshness, value, cost, value - cost if value is not None else None
            )
        )
    complete = all(i.market_value is not None for i in items)
    if not complete:
        return PortfolioValue(None, None, None, False, items)
    value = sum((i.market_value or ZERO for i in items), ZERO)
    cost = sum((i.cost or ZERO for i in items), ZERO)
    return PortfolioValue(value + portfolio.cash, cost + portfolio.cash, value - cost, True, items)


def risk_holdings(v: PortfolioValue) -> list[Holding]:
    return [
        Holding(
            i.row.instrument.symbol,
            i.row.instrument.asset_class,
            i.row.instrument.quote_currency,
            i.market_value,
        )
        for i in v.holdings
        if i.market_value is not None
    ]


def record_valuation(db: Session, portfolio: Portfolio, v: PortfolioValue) -> None:
    """Store today's value. Incomplete valuations are never stored, so history has gaps, not guesses."""
    if not v.complete or v.value is None or v.cost is None:
        return
    now = utcnow()
    values = {"value": store(v.value), "cost": store(v.cost), "complete": True}
    db.execute(
        insert(PortfolioValuation)
        .values(portfolio_id=portfolio.id, day=datetime.combine(now.date(), time(), now.tzinfo), **values)
        .on_conflict_do_update(index_elements=["portfolio_id", "day"], set_=values)
    )


def valuations(db: Session, portfolio_id: uuid.UUID) -> list[PortfolioValuation]:
    return list(
        db.scalars(
            select(PortfolioValuation)
            .where(PortfolioValuation.portfolio_id == portfolio_id)
            .order_by(PortfolioValuation.day)
        )
    )


def correlations(db: Session, instruments: list[Instrument], days: int = 180) -> dict[str, Any]:
    prices: dict[str, dict[int, float]] = {}
    unavailable: list[str] = []
    for i in instruments:
        try:
            series = get_candles(db, i, "1d", limit=days, closed_only=True)
        except AppError:
            unavailable.append(i.symbol)
            continue
        prices[i.symbol] = {int(c.ts.timestamp()): float(c.close) for c in series.candles}
    result = correlation_matrix(prices) if prices else Correlation([], [], [])
    return {
        "keys": result.keys,
        "matrix": result.matrix,
        "samples": result.samples,
        "unavailable": unavailable,
        "window_days": days,
    }


def buy_and_hold_history(db: Session, portfolio: Portfolio, days: int = 180) -> dict[str, Any]:
    """Hypothetical value of TODAY'S holdings over past prices. Not the portfolio's real history."""
    series: list[tuple[Decimal, dict[datetime, Decimal]]] = []
    for p in portfolio.positions:
        try:
            candles = get_candles(db, p.instrument, "1d", limit=days, closed_only=True).candles
            rate = convert(db, p.instrument.quote_currency, portfolio.currency).rate
        except AppError:
            return {"available": False, "reason": p.instrument.symbol, "points": []}
        series.append((p.quantity * p.instrument.spec.multiplier * rate, {c.ts: c.close for c in candles}))
    if not series:
        return {"available": False, "reason": None, "points": []}
    shared = sorted(set.intersection(*(set(s) for _, s in series)))
    points = [
        {"ts": t, "value": portfolio.cash + sum((units * s[t] for units, s in series), ZERO)} for t in shared
    ]
    return {"available": bool(points), "reason": None, "points": points}


def rebalance(
    db: Session,
    portfolio: Portfolio,
    method: str,
    targets: dict[uuid.UUID, Decimal],
    cash_weight: Decimal,
    fee_rate: Decimal,
    days: int = 180,
) -> dict[str, Any]:
    """The trades that would reach the wanted weights. A calculation only: nothing is ordered or changed."""
    v = value_portfolio(db, portfolio)
    if not v.complete or v.value is None:
        raise UnavailableError("market_data_unavailable", "positions cannot be valued right now")
    if v.value <= 0 or not v.holdings:
        raise ValidationError("nothing_to_rebalance", "there is nothing to rebalance")
    if any(h.row.quantity < 0 for h in v.holdings):
        raise ValidationError(
            "short_holdings", "a portfolio with short holdings cannot be rebalanced to weights"
        )
    instruments = [h.row.instrument for h in v.holdings]
    closes, missing, _ = book.daily_closes(db, instruments, days)
    returns = closes[1:] / closes[:-1] - 1 if len(closes) > analytics.MIN_RETURNS else None
    if method == "custom":
        if set(targets) != {i.id for i in instruments}:
            raise ValidationError("weights_incomplete", "give a weight for every holding", field="targets")
        if abs(sum(targets.values()) + cash_weight - 1) > Decimal("0.0001"):
            raise ValidationError("weights_sum", "the weights and cash must add up to 100%", field="targets")
        wanted = [targets[i.id] for i in instruments]
    else:
        if method == "inverse_volatility" and returns is None:
            raise UnavailableError(
                "not_enough_data", "there is too little shared price history", missing=missing
            )
        spread = (
            [float(x) for x in returns.std(axis=0, ddof=1)]
            if returns is not None
            else [1.0] * len(instruments)
        )
        wanted = [Decimal(repr(w)) for w in analytics.target_weights(method, spread, float(1 - cash_weight))]
    whole = v.value

    def trades(invested: Decimal) -> tuple[list[dict[str, Any]], Decimal, Decimal]:
        rows, turnover = [], ZERO
        for h, weight in zip(v.holdings, wanted, strict=True):
            assert h.market_value is not None and h.price is not None
            unit = h.market_value / h.row.quantity  # value of one unit in portfolio currency
            goal = invested * weight
            change = floor_to_step(abs(goal - h.market_value) / unit, h.row.instrument.spec.quantity_step)
            change = change if goal >= h.market_value else -change
            turnover += abs(change) * unit
            rows.append({
                "instrument_id": h.row.instrument_id, "symbol": h.row.instrument.symbol, "current_weight": h.market_value / whole,
                "target_weight": weight, "quantity_change": change, "value_change": change * unit, "price": h.price,
                "price_source": h.price_source, "freshness": h.freshness, "weight_after": (h.market_value + change * unit) / whole,
            })  # fmt: skip
        left = portfolio.cash - sum((r["value_change"] for r in rows), ZERO) - turnover * fee_rate
        return rows, turnover, left

    rows, turnover, cash_after = trades(whole)
    reserve = ZERO
    for attempt in range(20):
        if cash_after >= 0 or portfolio.cash < 0:
            break
        # The fees must be paid from somewhere, so slightly less is invested. Growing steps get past rounded quantities.
        reserve -= cash_after * 2**attempt
        rows, turnover, cash_after = trades(whole - reserve)

    def statistics(key: str) -> dict[str, Any] | None:
        found = (
            analytics.portfolio_statistics([float(r[key]) for r in rows], closes)
            if returns is not None
            else None
        )
        return found and {"annual_volatility": found["annual_volatility"], "var_95": found["tail"][0].historical_var, "max_drawdown": found["max_drawdown"]}  # fmt: skip

    return {
        "method": method, "currency": portfolio.currency, "value": v.value, "rows": rows, "turnover": turnover,
        "turnover_fraction": turnover / v.value, "estimated_fees": turnover * fee_rate, "fee_rate": fee_rate,
        "cash_before": portfolio.cash, "cash_after": cash_after,
        "before": statistics("current_weight"), "after": statistics("weight_after"), "missing": missing,
    }  # fmt: skip
