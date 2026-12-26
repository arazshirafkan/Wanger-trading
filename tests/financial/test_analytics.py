"""Portfolio risk, margin and sizing against independent formulas, simulation and by-hand cases."""

from decimal import Decimal as D
from statistics import NormalDist

import numpy as np
import pytest

from backend.core.errors import ValidationError
from backend.modules.paper_trading.domain import (
    ExecutionModel,
    MarketQuote,
    OrderState,
    evaluate_order,
    growth,
)
from backend.modules.risk import analytics as a

RNG = np.random.default_rng(11)


def test_var_by_hand():
    """100 days with losses of 1..100 basis points: five days are worse than or equal to 96 bp."""
    r = -np.arange(1, 101) / 10_000
    t = a.tail_risk(RNG.permutation(r), 0.95)
    assert t.tail_observations == 5
    assert t.historical_var == pytest.approx(0.0096) and t.historical_cvar == pytest.approx(0.0098)
    ten = a.tail_risk(r, 0.95, 10)
    assert ten.historical_var == pytest.approx(0.0096 * 10**0.5)


def test_parametric_tail_matches_simulation():
    r = RNG.normal(0, 0.02, 400_000)
    t = a.tail_risk(r, 0.99)
    worst = np.sort(r)[: int(len(r) * 0.01)]
    assert t.parametric_var == pytest.approx(0.02 * NormalDist().inv_cdf(0.99), rel=0.01)
    assert t.parametric_cvar == pytest.approx(-worst.mean(), rel=0.02)
    assert t.historical_cvar == pytest.approx(-worst.mean(), rel=1e-6)


def test_too_few_tail_days_are_not_reported():
    t = a.tail_risk(RNG.normal(0, 0.01, 99), 0.95)
    assert t.tail_observations == 4 and t.historical_var is None and t.parametric_var > 0


@pytest.mark.parametrize("bad", [{"confidence": 1}, {"confidence": 0.4}, {"confidence": 0.95, "horizon": 0}])
def test_tail_rejects(bad):
    with pytest.raises(ValidationError):
        a.tail_risk(RNG.normal(0, 1, 100), **bad)


def prices(returns):
    return 100 * np.cumprod(np.vstack([np.ones(returns.shape[1]), 1 + returns]), axis=0)


def test_two_asset_variance_formula():
    raw = RNG.multivariate_normal([0, 0], [[4e-4, 1e-4], [1e-4, 1e-4]], 3000)
    s = a.portfolio_statistics([0.6, 0.4], prices(raw))
    s1, s2 = raw.std(axis=0, ddof=1)
    rho = np.corrcoef(raw.T)[0, 1]
    variance = (0.6 * s1) ** 2 + (0.4 * s2) ** 2 + 2 * 0.24 * s1 * s2 * rho
    assert s["daily_volatility"] == pytest.approx(variance**0.5)
    assert s["risk_share"][0] == pytest.approx((0.36 * s1**2 + 0.24 * s1 * s2 * rho) / variance)
    assert sum(s["risk_share"]) == pytest.approx(1)
    assert s["average_correlation"] == pytest.approx(rho)
    assert s["diversification_ratio"] == pytest.approx((0.6 * s1 + 0.4 * s2) / variance**0.5)


def test_a_hedge_has_negative_risk_share_and_no_risk_left():
    r = RNG.normal(0, 0.02, (200, 1))
    s = a.portfolio_statistics([1.0, -0.5], prices(np.hstack([r, r])))
    assert s["risk_share"] == pytest.approx([2, -1])
    flat = a.portfolio_statistics([1.0, -1.0], prices(np.hstack([r, r])))
    assert flat["daily_volatility"] == pytest.approx(0, abs=1e-9) and flat["diversification_ratio"] is None


def test_drawdown_and_benchmark():
    r = np.array([[0.1], [-0.5], [0.2]] * 30)
    s = a.portfolio_statistics([1.0], prices(r), prices(r / 2)[:, 0])
    values, peak, worst = [1.0], 1.0, 0.0
    for x in r[:, 0]:
        values.append(values[-1] * (1 + x))
        peak = max(peak, values[-1])
        worst = max(worst, 1 - values[-1] / peak)
    assert s["max_drawdown"] == pytest.approx(worst)
    assert s["benchmark"]["beta"] == pytest.approx(2) and s["benchmark"]["correlation"] == pytest.approx(1)
    assert a.portfolio_statistics([1.0], prices(r)[: a.MIN_RETURNS]) is None


def test_margin():
    """At the liquidation price, margin plus P&L equals the maintenance margin at that price."""
    for direction, s in (("long", 1), ("short", -1)):
        for leverage in (D(2), D(10), D("33.3")):
            m = a.margin(direction, D(100), D(1000), leverage, D("0.005"))
            p, units = m.liquidation_price, D(10)
            assert m.initial_margin + s * (p - 100) * units == pytest.approx(D("0.005") * p * units)
            assert (p < 100) == (s > 0)
    assert a.margin("long", D(100), D(1000), D(1), D("0.005")).liquidation_price is None
    assert a.margin("short", D(100), D(1000), D(1), D(0)).liquidation_price == 200
    near = a.margin("long", D(100), D(1000), D(10), D("0.005"), stop=D(85))
    assert near.stop_before_liquidation is False
    for bad in (
        {"leverage": D("0.5")},
        {"leverage": D(300)},
        {"leverage": D("NaN")},
        {"maintenance_rate": D(1)},
    ):
        with pytest.raises(ValidationError):
            a.margin("long", D(100), D(1000), **{"leverage": D(2), "maintenance_rate": D("0.005")} | bad)
    for entry, notional in ((D(0), D(1)), (D(-1), D(1)), (D(1), D(0)), (D("Infinity"), D(1))):
        with pytest.raises(ValidationError):
            a.margin("long", entry, notional, D(2), D(0))


def test_atr_stop_rounds_away_from_the_entry():
    assert a.atr_stop("long", D(100), D("1.234"), D(2), D("0.1")) == D("97.5")
    assert a.atr_stop("short", D(100), D("1.234"), D(2), D("0.1")) == D("102.5")
    assert a.atr_stop("short", D(100), D(1), D(2), D("0.1")) == D(102)
    with pytest.raises(ValidationError):
        a.atr_stop("long", D(10), D(6), D(2), D("0.1"))


def test_target_weights():
    assert a.target_weights("equal", [1, 2], 0.9) == [0.45, 0.45]
    w = a.target_weights("inverse_volatility", [0.1, 0.3], 1.0)
    assert w == pytest.approx([0.75, 0.25])
    with pytest.raises(ValidationError):
        a.target_weights("inverse_volatility", [0.1, 0.0], 1.0)
    assert a.volatility_target_notional(D(1000), D("0.1"), D("0.5")) == 200


# --- paper engine ----------------------------------------------------------------------------


def evaluate(order, bid, ask, last=None):
    return evaluate_order(
        order,
        MarketQuote(D(bid), D(ask), D(last or bid)),
        ExecutionModel(),
        tick=D("0.01"),
        step=D("0.01"),
        multiplier=D(1),
    )


def test_stop_limit():
    waiting = OrderState("buy", "stop_limit", D(1), limit_price=D(102), stop_price=D(100))
    r = evaluate(waiting, "98.9", "99", "99")
    assert not r.triggered and r.fill is None and r.reason == "stop_not_reached"
    r = evaluate(waiting, "100.9", "101", "101")
    assert r.triggered and r.fill.price == 101 and r.fill.slippage_cost == 0
    # The price jumps past the limit: triggered, but not filled at any price.
    r = evaluate(waiting, "104.9", "105", "105")
    assert r.triggered and r.fill is None and r.reason == "limit_not_reached"
    # It stays triggered when the price comes back under the stop, and then fills as a limit order.
    armed = OrderState("buy", "stop_limit", D(1), limit_price=D(102), stop_price=D(100), triggered=True)
    assert evaluate(armed, "98.9", "99", "99").fill.price == 99
    sell = OrderState("sell", "stop_limit", D(1), limit_price=D(98), stop_price=D(100))
    assert evaluate(sell, "99", "99.1", "99").fill.price == 99
    assert evaluate(sell, "97", "97.1", "97").fill is None


def test_growth_ignores_deposits():
    points = [
        (D(1000), D(1000)),
        (D(1100), D(1000)),
        (D(2100), D(2000)),
        (D(1050), D(2000)),
        (D(550), D(1500)),
    ]
    assert growth(points) == [1, D("1.1"), D("1.1"), D("0.55"), D("0.55")]
    assert growth([(D(100), D(100)), (D(-5), D(100)), (D(10), D(115))])[1:] == [0, 0]
    assert growth([]) == []
