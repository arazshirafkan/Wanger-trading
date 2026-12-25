"""Reference cases worked out by hand (see comments), not by calling the code under test."""

from decimal import Decimal as D

import pytest

from backend.core.errors import ValidationError
from backend.modules.risk.domain import (
    CostModel,
    Holding,
    InstrumentSpec,
    correlation_matrix,
    exposure,
    max_drawdown,
    position_size,
    risk_of_ruin,
    risk_reward,
    round_trip,
    stress,
)

STOCK = InstrumentSpec("AAPL", "stock", None, "USD", D(1), D("0.01"), D(1), D(1), D(0))
BTC = InstrumentSpec(
    "BTC-USD", "crypto", "BTC", "USD", D(1), D("0.01"), D("0.00000001"), D("0.00000001"), D(1)
)
ES = InstrumentSpec("ES", "future", None, "USD", D(50), D("0.25"), D(1), D(1), D(0))
JPY = InstrumentSpec("USDJPY", "forex", "USD", "JPY", D(1), D("0.001"), D(1000), D(1000), D(0))


def size(**kw):
    base = dict(
        direction="long", entry=D(100), stop=D(95), equity=D(10_000), spec=STOCK, risk_fraction=D("0.01")
    )
    return position_size(**{**base, **kw})


def test_long_fixed_fraction():
    s = size()  # 10000 x 1% = 100; 100 / (100-95) = 20 shares
    assert (s.quantity, s.actual_risk, s.notional, s.leverage) == (D(20), D(100), D(2000), D("0.2"))


def test_short_fixed_amount():
    s = size(direction="short", entry=D(50), stop=D(52), risk_fraction=None, risk_amount=D(75))
    assert s.quantity == D(37)  # 75 / 2 = 37.5, rounded down
    assert s.actual_risk == D(74)


def test_future_multiplier():
    # Stop 10 points away x 50 USD = 500 per contract; 1% of 250k = 2500 -> 5 contracts
    s = size(spec=ES, entry=D(5000), stop=D(4990), equity=D(250_000))
    assert s.quantity == D(5)
    assert s.notional == D(1_250_000)
    assert s.leverage == D(5)


def test_currency_conversion_jpy():
    # Risk 0.5 JPY per unit, 1 JPY = 0.0065 USD -> 0.00325 USD per unit; 100/0.00325 = 30769.2 -> 30000 (lot 1000)
    s = size(spec=JPY, entry=D("150.000"), stop=D("149.500"), fx_rate=D("0.0065"))
    assert s.quantity == D(30000)
    assert s.actual_risk == D("97.5")
    assert s.notional == D(30000) * 150 * D("0.0065")


def test_costs_are_inside_the_budget():
    # fee 0.1%/side, slippage 0.05%/side, long 100 -> 95
    # entry fill 100.05, exit fill 94.9525: loss 5.0975; fees (100.05+94.9525)*0.001 = 0.1950025 -> 5.2925025/unit
    costs = CostModel(D("0.001"), D("0.0005"))
    s = size(spec=BTC, costs=costs)
    assert s.risk_per_unit == D("5.2925025")
    assert s.quantity == D("18.89465333")  # 100 / 5.2925025 = 18.894653332...
    assert D("99.9999") < s.actual_risk <= D(100)


def test_per_contract_fee():
    # ES 10-point stop = 500, plus 2.50 per side = 505 per contract; 2500/505 = 4.95 -> 4
    s = size(spec=ES, entry=D(5000), stop=D(4990), equity=D(250_000), costs=CostModel(fee_per_unit=D("2.5")))
    assert s.quantity == D(4)
    assert s.actual_risk == D(2020)


@pytest.mark.parametrize(
    ("direction", "entry", "exit_", "gross"),
    [
        ("long", "100", "110", "100"),
        ("long", "100", "90", "-100"),
        ("short", "100", "90", "100"),
        ("short", "100", "110", "-100"),
    ],
)
def test_round_trip_signs(direction, entry, exit_, gross):
    assert round_trip(direction, D(entry), D(exit_), D(10), STOCK).net_pnl == D(gross)


def test_round_trip_costs_short():
    # short 10 @100 -> 90, fee 0.1%, slip 0.1%: sell at 99.9, buy at 90.09
    # after slippage (99.9-90.09)*10 = 98.1; fees (99.9+90.09)*10*0.001 = 1.8999; net 96.2001
    r = round_trip("short", D(100), D(90), D(10), STOCK, CostModel(D("0.001"), D("0.001")))
    assert (r.gross_pnl, r.slippage, r.fees, r.net_pnl) == (D(100), D("1.9"), D("1.8999"), D("96.2001"))


def test_reward_risk():
    r = risk_reward("long", D(100), D(95), D(115), STOCK)
    assert (r.gross_ratio, r.net_ratio, r.breakeven_win_rate) == (D(3), D(3), D("0.25"))


def test_reward_risk_can_be_eaten_by_costs():
    r = risk_reward("long", D(100), D(95), D("100.10"), STOCK, CostModel(D("0.001"), D("0.001")))
    assert r.net_ratio < 0
    assert r.breakeven_win_rate is None


def test_max_drawdown():
    # 100 120 90 130 104: 120->90 = 25%; 130->104 = 20%
    d = max_drawdown([D(x) for x in (100, 120, 90, 130, 104)])
    assert (d.amount, d.fraction, d.peak_index, d.trough_index, d.current_fraction) == (
        D(30),
        D("0.25"),
        1,
        2,
        D("0.2"),
    )
    assert max_drawdown([D(1), D(2), D(3)]).fraction == 0


def test_exposure_and_hhi():
    e = exposure([Holding("A", "stock", "USD", D(600)), Holding("B", "crypto", "EUR", D(-400))], D(1000))
    assert (e.gross, e.net, e.long, e.short, e.gross_leverage) == (D(1000), D(200), D(600), D(400), D(1))
    assert e.hhi == D("0.52")  # 0.6^2 + 0.4^2
    assert [s.key for s in e.by_instrument] == ["A", "B"]


def test_empty_exposure_has_no_ratios():
    e = exposure([])
    assert (e.gross, e.hhi, e.largest_share, e.gross_leverage) == (0, None, None, None)


def test_stress_precedence():
    h = [
        Holding("BTC", "crypto", "USD", D(1000)),
        Holding("ETH", "crypto", "USD", D(500)),
        Holding("X", "stock", "USD", D(-200)),
    ]
    total, rows = stress(h, {"BTC": D("-0.5"), "crypto": D("-0.2"), "*": D("0.1")})
    assert [r.pnl for r in rows] == [D(-500), D(-100), D(-20)]
    assert total == D(-620)


def test_risk_of_ruin_formula():
    # p=0.5, b=2, f=0.1: up=ln1.2=0.1823216, dn=ln0.9=-0.1053605; m=0.0384805; v=0.25*0.2876821^2=0.0206902
    # P = exp(2*0.0384805*ln(0.5)/0.0206902) = exp(-2.57830) = 0.07590
    r = risk_of_ruin(0.5, 2, 0.1, 0.5)
    assert r.probability == pytest.approx(0.0759, abs=2e-4)
    assert r.kelly_fraction == pytest.approx(0.25)
    assert r.edge_per_trade_r == pytest.approx(0.5)


def test_no_edge_means_certain_ruin():
    assert risk_of_ruin(0.5, 1, 0.02, 0.5).probability == 1.0


def test_correlation():
    ts = range(40)
    a = {t: 100 * (1.01 if t % 2 else 1.0) for t in ts}
    b = {t: 50 / (1.01 if t % 2 else 1.0) for t in ts}
    c = correlation_matrix({"A": a, "B": b, "S": {t: 1.0 + t for t in range(5)}})
    assert c.matrix[0][1] == pytest.approx(-1)
    assert c.matrix[0][2] is None  # too few shared samples is not zero correlation
    assert c.samples[0][1] == 39


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"stop": D(100)}, "stop_wrong_side"),
        ({"stop": D(105)}, "stop_wrong_side"),
        ({"direction": "short"}, "stop_wrong_side"),
        ({"entry": D(0)}, "must_be_positive"),
        ({"entry": D("NaN")}, "must_be_positive"),
        ({"equity": D(-1)}, "must_be_positive"),
        ({"equity": D("Infinity")}, "must_be_positive"),
        ({"risk_fraction": D(0)}, "must_be_positive"),
        ({"risk_fraction": D("1.01")}, "risk_fraction_range"),
        ({"risk_amount": D(5)}, "risk_mode"),
        ({"risk_fraction": None}, "risk_mode"),
        ({"fx_rate": D(0)}, "must_be_positive"),
        ({"equity": D(100)}, "below_min_quantity"),  # budget 1 < 5 per share: an error, never a silent zero
    ],
)
def test_invalid_input_is_an_error(change, code):
    with pytest.raises(ValidationError) as e:
        size(**change)
    assert e.value.code == code


@pytest.mark.parametrize("equity", ["0.05", "1e7"])
def test_extreme_values_never_exceed_budget(equity):
    spec = InstrumentSpec("X", "crypto", None, "USD", D(1), D("1e-12"), D("1e-18"), D(0), D(0))
    s = position_size(
        direction="long",
        entry=D("0.000000012345"),
        stop=D("0.000000012344"),
        equity=D(equity),
        spec=spec,
        risk_fraction=D("0.01"),
    )
    assert D(0) < s.actual_risk <= D(equity) * D("0.01")


def test_decimal_has_no_binary_drift():
    r = round_trip("long", D("0.1"), D("0.3"), D(3), STOCK)
    assert r.net_pnl == D("0.6")
