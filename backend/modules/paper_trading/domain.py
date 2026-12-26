"""Pure order-matching and position arithmetic for the paper engine.

A fill is only ever derived from a real quote passed in by the caller. The same inputs always
produce the same fill (no randomness).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from typing import Any, Literal

from backend.core.errors import ConflictError
from backend.core.money import ONE, ZERO, floor_to_step, require_positive

Side = Literal["buy", "sell"]
OrderType = Literal["market", "limit", "stop", "stop_limit"]

TRANSITIONS: dict[str, set[str]] = {
    "open": {"partially_filled", "filled", "canceled", "rejected", "expired"},
    "partially_filled": {"partially_filled", "filled", "canceled", "expired"},
    "filled": set(),
    "canceled": set(),
    "rejected": set(),
    "expired": set(),
}
ACTIVE = ("open", "partially_filled")


def transition(current: str, new: str) -> str:
    if new not in TRANSITIONS[current]:
        raise ConflictError(
            "invalid_order_transition", f"order cannot go from {current} to {new}", current=current, new=new
        )
    return new


@dataclass(frozen=True, slots=True)
class ExecutionModel:
    """``participation`` caps a single evaluation at that share of the average minute volume."""

    fee_rate: Decimal = Decimal("0.001")
    slippage_bps: Decimal = Decimal("2")
    participation: Decimal = Decimal("0.1")
    version: str = "quote-v1"


@dataclass(frozen=True, slots=True)
class MarketQuote:
    bid: Decimal | None
    ask: Decimal | None
    last: Decimal
    volume_24h: Decimal | None = None


@dataclass(frozen=True, slots=True)
class OrderState:
    side: Side
    type: OrderType
    remaining: Decimal
    limit_price: Decimal | None = None
    stop_price: Decimal | None = None
    triggered: bool = False


@dataclass(frozen=True, slots=True)
class Fill:
    quantity: Decimal
    price: Decimal
    reference_price: Decimal
    slippage_cost: Decimal
    fee: Decimal
    assumptions: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Evaluation:
    triggered: bool
    fill: Fill | None
    reason: str | None = None


def to_tick(price: Decimal, tick: Decimal, side: Side) -> Decimal:
    """Round to a tradable price against the trader."""
    rounding = ROUND_CEILING if side == "buy" else ROUND_FLOOR
    return (price / tick).to_integral_value(rounding=rounding) * tick


def evaluate_order(
    order: OrderState,
    quote: MarketQuote,
    model: ExecutionModel,
    *,
    tick: Decimal,
    step: Decimal,
    multiplier: Decimal,
) -> Evaluation:
    require_positive("last", quote.last)
    buy = order.side == "buy"
    touch = (quote.ask if buy else quote.bid) or quote.last
    triggered = order.triggered

    if order.type in ("stop", "stop_limit") and not triggered:
        assert order.stop_price is not None
        triggered = quote.last >= order.stop_price if buy else quote.last <= order.stop_price
        if not triggered:
            return Evaluation(False, None, "stop_not_reached")
    has_limit = order.type in ("limit", "stop_limit")  # a triggered stop-limit is a limit order from then on
    if has_limit:
        assert order.limit_price is not None
        if (touch > order.limit_price) if buy else (touch < order.limit_price):
            return Evaluation(triggered, None, "limit_not_reached")

    quantity = order.remaining
    cap: Decimal | None = None
    if quote.volume_24h is not None:
        cap = floor_to_step(quote.volume_24h / 1440 * model.participation, step)
        quantity = min(quantity, cap)
        if quantity <= 0:
            return Evaluation(triggered, None, "no_liquidity")

    if has_limit:
        price = touch  # marketable limit: filled at the touch, never worse than the limit
        slippage_bps = ZERO
    else:
        slippage_bps = model.slippage_bps
        drift = slippage_bps / 10_000
        price = max(to_tick(touch * (ONE + drift if buy else ONE - drift), tick, order.side), tick)
    units = quantity * multiplier
    return Evaluation(
        triggered,
        Fill(
            quantity=quantity,
            price=price,
            reference_price=touch,
            slippage_cost=abs(price - touch) * units,
            fee=price * units * model.fee_rate,
            assumptions={
                "model": model.version,
                "price_basis": ("ask" if buy else "bid") if (quote.ask if buy else quote.bid) else "last",
                "slippage_bps": slippage_bps,
                "fee_rate": model.fee_rate,
                "participation": model.participation,
                "liquidity_cap": cap,
                "liquidity_known": cap is not None,
                "partial": quantity < order.remaining,
            },
        ),
    )


@dataclass(frozen=True, slots=True)
class Position:
    """Net position, average-cost basis. ``quantity`` is signed."""

    quantity: Decimal = ZERO
    average_price: Decimal = ZERO


def apply_fill(
    position: Position, side: Side, quantity: Decimal, price: Decimal, multiplier: Decimal
) -> tuple[Position, Decimal]:
    """Return the new position and the gross realised P&L in quote currency."""
    require_positive("quantity", quantity)
    require_positive("price", price)
    signed = quantity if side == "buy" else -quantity
    held = position.quantity
    if held == 0 or (held > 0) == (signed > 0):
        total = held + signed
        average = (position.average_price * abs(held) + price * quantity) / abs(total)
        return Position(total, average), ZERO
    closing = min(abs(held), quantity)
    realised = (price - position.average_price) * closing * multiplier * (1 if held > 0 else -1)
    total = held + signed
    if total == 0:
        return Position(), realised
    if (total > 0) == (held > 0):
        return Position(total, position.average_price), realised
    return Position(total, price), realised  # flipped through zero


def unrealised(position: Position, mark: Decimal, multiplier: Decimal) -> Decimal:
    return (mark - position.average_price) * position.quantity * multiplier


def growth(points: Sequence[tuple[Decimal, Decimal]]) -> list[Decimal]:
    """Value of one unit invested at the first point, for (equity, net deposits so far).

    Time-weighted: money that is added or taken out between two points does not count as a result. It is assumed to
    move at the end of the interval. The index stops at zero when the account is wiped out.
    """
    out: list[Decimal] = []
    for i, (equity, deposits) in enumerate(points):
        if i == 0:
            out.append(ONE)
            continue
        before, paid_before = points[i - 1]
        out.append(
            max(out[-1] * (equity - (deposits - paid_before)) / before, ZERO) if before > 0 else out[-1]
        )
    return out
