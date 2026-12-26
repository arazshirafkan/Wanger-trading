from decimal import Decimal as D

import pytest

from backend.core.errors import ConflictError
from backend.modules.paper_trading.domain import (
    ExecutionModel,
    MarketQuote,
    OrderState,
    Position,
    apply_fill,
    evaluate_order,
    transition,
    unrealised,
)

FREE = ExecutionModel(D(0), D(0), D("0.1"))
QUOTE = MarketQuote(D("99.90"), D("100.10"), D(100), None)
GRID = {"tick": D("0.01"), "step": D("0.001"), "multiplier": D(1)}


def ev(order, quote=QUOTE, model=FREE, **kw):
    return evaluate_order(order, quote, model, **{**GRID, **kw})


def test_market_buys_the_ask_and_sells_the_bid():
    assert ev(OrderState("buy", "market", D(1))).fill.price == D("100.10")
    assert ev(OrderState("sell", "market", D(1))).fill.price == D("99.90")


def test_slippage_fee_and_adverse_rounding():
    m = ExecutionModel(D("0.001"), D(5), D(1))
    f = ev(OrderState("buy", "market", D(2)), model=m).fill
    assert f.price == D("100.16")  # 100.10 x 1.0005 = 100.15005, rounded up
    assert f.fee == D("0.20032")
    assert f.slippage_cost == D("0.12")
    assert ev(OrderState("sell", "market", D(2)), model=m).fill.price == D("99.85")  # 99.85005 rounded down


def test_limit():
    assert ev(OrderState("buy", "limit", D(1), limit_price=D(100))).reason == "limit_not_reached"
    f = ev(OrderState("buy", "limit", D(1), limit_price=D(101))).fill
    assert f.price == D("100.10")  # better than the limit
    assert ev(OrderState("sell", "limit", D(1), limit_price=D("99.90"))).fill.price == D("99.90")


def test_stop_triggers_once_and_stays_triggered():
    order = OrderState("sell", "stop", D(1), stop_price=D(95))
    assert ev(order).reason == "stop_not_reached"
    down = MarketQuote(D("94.9"), D("95.1"), D("94.95"), None)
    r = ev(order, down)
    assert r.triggered and r.fill.price == D("94.9")
    again = OrderState("sell", "stop", D(1), stop_price=D(95), triggered=True)
    assert ev(again).fill is not None  # price recovered, the order is still live


def test_partial_fill_from_liquidity_cap():
    # 14400/day = 10 per minute; 10% participation = 1 unit per evaluation
    q = MarketQuote(D("99.9"), D("100.1"), D(100), D(14400))
    f = ev(OrderState("buy", "market", D(3)), q).fill
    assert f.quantity == D(1)
    assert f.assumptions["partial"] is True
    assert ev(OrderState("buy", "market", D(3)), MarketQuote(D(1), D(1), D(1), D(0))).reason == "no_liquidity"


def test_position_life_cycle():
    p, r = apply_fill(Position(), "buy", D(10), D(100), D(1))
    p, r = apply_fill(p, "buy", D(10), D(110), D(1))
    assert (p.quantity, p.average_price, r) == (D(20), D(105), 0)
    p, r = apply_fill(p, "sell", D(5), D(120), D(1))
    assert (p.quantity, p.average_price, r) == (D(15), D(105), D(75))
    p, r = apply_fill(p, "sell", D(20), D(100), D(1))  # closes 15 (-75) and flips to short 5
    assert (p.quantity, p.average_price, r) == (D(-5), D(100), D(-75))
    assert unrealised(p, D(90), D(1)) == D(50)
    p, r = apply_fill(p, "buy", D(5), D(90), D(1))
    assert (p, r) == (Position(), D(50))


def test_multiplier():
    _, r = apply_fill(Position(D(2), D(5000)), "sell", D(2), D("5010.25"), D(50))
    assert r == D(1025)


def test_order_transitions():
    assert transition("open", "partially_filled") == "partially_filled"
    assert transition("partially_filled", "filled") == "filled"
    for final in ("filled", "canceled", "rejected", "expired"):
        with pytest.raises(ConflictError):
            transition(final, "open" if final != "filled" else "canceled")


def test_deterministic():
    order = OrderState("buy", "market", D(3))
    assert ev(order) == ev(order)
