import math

import numpy as np
import pytest

from backend.modules.backtesting import engine
from backend.modules.backtesting.engine import SimConfig, simulate
from backend.modules.strategies.rules import RuleDefinition, rule_targets
from packages.sdk.wanger_sdk import Context, Strategy, run_strategy

FREE = SimConfig(initial_capital=1000, fee_rate=0, slippage_rate=0)


def bars(closes, opens=None, highs=None, lows=None):
    opens = opens or [closes[0], *closes[:-1]]
    return {
        "ts": [float(i * 86400) for i in range(len(closes))], "open": opens, "close": closes, "volume": [1.0] * len(closes),
        "high": highs or [max(o, c) for o, c in zip(opens, closes, strict=True)],
        "low": lows or [min(o, c) for o, c in zip(opens, closes, strict=True)],
    }  # fmt: skip


def test_signal_fills_at_the_next_open():
    b = bars([100.0, 110.0, 120.0, 130.0], opens=[100.0, 105.0, 112.0, 121.0])
    r = simulate(b, [1, None, 0, None], FREE)
    (t,) = r.trades
    assert (t.entry_index, t.entry_price, t.exit_index, t.exit_price) == (1, 105.0, 3, 121.0)
    assert r.equity[-1] == pytest.approx(1000 * 121 / 105)


def test_short_and_costs():
    cfg = SimConfig(initial_capital=1000, fee_rate=0.001, slippage_rate=0.01, allocation=0.5)
    r = simulate(bars([100.0, 100.0, 90.0], opens=[100.0, 100.0, 90.0]), [-1, 0, None], cfg)
    entry, exit_ = 99.0, 90.9
    qty = 500 / (entry * 1.001)
    assert r.trades[0].pnl == pytest.approx((entry - exit_) * qty - 0.001 * qty * (entry + exit_))
    assert r.equity[-1] == pytest.approx(1000 + r.trades[0].pnl)


def test_stop_before_target_and_gap():
    cfg = SimConfig(initial_capital=1000, fee_rate=0, slippage_rate=0, stop_loss=0.05, take_profit=0.05)
    b = bars(
        [100.0, 100.0, 100.0],
        opens=[100.0, 100.0, 100.0],
        highs=[100.0, 106.0, 100.0],
        lows=[100.0, 94.0, 100.0],
    )
    assert simulate(b, [1, None, None], cfg).trades[0].reason == "stop_loss"
    gap = bars([100.0, 100.0, 80.0], opens=[100.0, 100.0, 85.0], lows=[100.0, 99.0, 80.0])
    assert simulate(gap, [1, None, None], cfg).trades[0].exit_price == 85.0  # not the 95 stop level


def test_no_reentry_until_signal_changes():
    cfg = SimConfig(initial_capital=1000, fee_rate=0, slippage_rate=0, stop_loss=0.05)
    b = bars([100.0, 100.0, 90.0, 90.0, 90.0], opens=[100.0, 100.0, 100.0, 90.0, 90.0])
    assert len(simulate(b, [1, 1, 1, 1, 1], cfg).trades) == 1


def test_equity_reconciles_with_trades():
    rng = np.random.default_rng(3)
    closes = (100 * np.exp(np.cumsum(rng.normal(0, 0.02, 500)))).tolist()
    targets = [int(x) for x in rng.integers(-1, 2, 500)]
    r = simulate(bars(closes), targets, SimConfig())
    assert r.equity[-1] == pytest.approx(10_000 + sum(t.pnl for t in r.trades))


SMA = RuleDefinition.model_validate(
    {
        "entry_long": {
            "conditions": [
                {
                    "left": {"kind": "indicator", "name": "sma", "period": "$fast"},
                    "op": "crosses_above",
                    "right": {"kind": "indicator", "name": "sma", "period": 5},
                }
            ]
        },
        "exit_long": {
            "conditions": [
                {
                    "left": {"kind": "indicator", "name": "sma", "period": "$fast"},
                    "op": "crosses_below",
                    "right": {"kind": "indicator", "name": "sma", "period": 5},
                }
            ]
        },
    }
)


def test_rules_have_no_look_ahead():
    """Changing the future must not change any past decision."""
    closes = [100 + 10 * math.sin(i / 7) + (i % 5) for i in range(200)]
    full = rule_targets(SMA, {"fast": 2}, bars(closes))
    changed = closes[:120] + [c * 3 for c in closes[120:]]
    assert rule_targets(SMA, {"fast": 2}, bars(changed))[:120] == full[:120]
    assert {0, 1} <= set(full)


def test_sdk_indicators():
    b = bars([1.0, 2.0, 3.0, 4.0, 5.0], highs=[2.0, 3.0, 4.0, 5.0, 6.0], lows=[0.0, 1.0, 2.0, 3.0, 4.0])
    c = Context(b)
    for _ in range(5):
        c._advance()
    assert c.sma(3) == 4
    assert c.highest(2) == 6 and c.highest(2, ago=1) == 5
    assert c.rsi(4) == 100
    assert c.atr(3) == 2
    assert c.roc(1) == pytest.approx(0.25)
    assert c.sma(9) is None
    with pytest.raises(ValueError):
        c.value("close", ago=-1)


def test_ema_incremental_equals_direct():
    seen = []

    class S(Strategy):
        def on_bar(self, ctx):
            seen.append(ctx.ema(3))

    closes = [1.0, 4.0, 2.0, 8.0, 5.0]
    run_strategy(S(), bars(closes))
    value, expected = closes[0], []
    for i, x in enumerate(closes):
        value = value if i == 0 else value + (x - value) * 0.5
        expected.append(value if i >= 2 else None)
    assert seen == pytest.approx(expected)


def test_grid_and_neighbours():
    p = [
        {"name": "a", "default": 10, "min": 5, "max": 50, "step": 1},
        {"name": "b", "default": 0.5, "min": 0, "max": 1, "step": 0.1, "integer": False},
    ]
    grid = engine.parameter_grid(p)
    assert grid[0] == {"a": 10, "b": 0.5}
    assert len(grid) <= 49 and len({tuple(g.items()) for g in grid}) == len(grid)
    assert all(5 <= g["a"] <= 50 and 0 <= g["b"] <= 1 for g in grid)
    assert {n for n, _ in engine.neighbours(p)} == {"a", "b"}


def test_noise_is_flagged_as_unproven():
    """Best of many random strategies must not pass the deflated Sharpe test."""
    rng = np.random.default_rng(5)
    returns = rng.normal(0, 0.01, (40, 500))
    sharpes = [float(r.mean() / r.std(ddof=1) * math.sqrt(365)) for r in returns]
    best = returns[int(np.argmax(sharpes))]
    assert engine.deflated_sharpe(best, sharpes, 365) < 0.95
    strong = rng.normal(0.004, 0.01, 500)
    assert engine.deflated_sharpe(strong, sharpes, 365) > 0.99


def test_monte_carlo_is_seeded_and_needs_a_sample():
    b = bars([100.0 + (i % 7) for i in range(300)])
    r = simulate(b, [1 if i % 4 < 2 else 0 for i in range(300)], SimConfig())
    assert engine.monte_carlo(r.trades, SimConfig()) == engine.monte_carlo(r.trades, SimConfig())
    assert engine.monte_carlo(r.trades[:5], SimConfig()) is None


# --- figures added for the report ------------------------------------------------------------


def test_report_metrics_by_hand():
    """Two trades: 100 -> 120 and 120 -> 90, with 1% fees and no slippage, half of the cash each time."""
    cfg = SimConfig(initial_capital=1000, fee_rate=0.01, slippage_rate=0.02, allocation=0.5, bars_per_year=5)
    b = bars([100.0, 110.0, 120.0, 120.0, 90.0, 90.0], opens=[100.0, 100.0, 110.0, 120.0, 120.0, 90.0])
    r = simulate(b, [1, None, 0, 1, 0, None], cfg)
    m = engine.metrics(r, b, cfg)
    assert len(r.trades) == 2
    for t in r.trades:
        raw_in, raw_out = t.entry_price / 1.02, t.exit_price / 0.98
        assert t.slippage == pytest.approx((t.entry_price - raw_in + raw_out - t.exit_price) * t.quantity)
        assert t.fees == pytest.approx(0.01 * (t.entry_price + t.exit_price) * t.quantity)
        # Without costs the same trade would have earned exactly this much more.
        assert t.pnl + t.fees + t.slippage == pytest.approx((raw_out - raw_in) * t.quantity)
    pnls = [t.pnl for t in r.trades]
    assert m["net_profit"] == pytest.approx(sum(pnls)) and m["total_fees"] == pytest.approx(
        sum(t.fees for t in r.trades)
    )
    assert m["average_win"] == pytest.approx(pnls[0]) and m["average_loss"] == pytest.approx(pnls[1])
    peak = max([1000, *r.equity])
    assert m["recovery_factor"] == pytest.approx(sum(pnls) / (peak - r.equity[-1]))
    assert m["calmar"] == pytest.approx(m["cagr"] / m["max_drawdown"])
    assert m["buy_and_hold_max_drawdown"] == pytest.approx(0.25)
    assert m["longest_drawdown_bars"] == 3
    assert engine.underwater(r.equity, 1000)[-1] == pytest.approx(r.equity[-1] / peak - 1)


def test_monthly_returns_compound_to_the_total():
    rng = np.random.default_rng(8)
    equity = list(1000 * np.cumprod(1 + rng.normal(0, 0.01, 400)))
    ts = [1_700_000_000 + i * 86400 for i in range(400)]
    rows = engine.monthly_returns(equity, ts, 1000)
    assert len(rows) == 14 and rows[0][:2] == [2023, 11]
    assert math.prod(1 + r[2] for r in rows) == pytest.approx(equity[-1] / 1000)


def test_optimisation_on_noise_and_on_a_real_edge():
    rng = np.random.default_rng(12)
    noise = bars(list(100 * np.cumprod(1 + rng.normal(0, 0.02, 1000))))
    grid = [{"x": float(i)} for i in range(30)]
    random = [[int(v) for v in rng.integers(-1, 2, 1000)] for _ in grid]
    out = engine.optimisation(noise, grid, random, FREE, 700)
    assert abs(out["rank_correlation"]) < 0.45
    best = [r["in_sample"]["sharpe"] for r in out["rows"]]
    assert best == sorted(best, reverse=True) and sum(r["is_default"] for r in out["rows"]) == 1
    # Now set i knows the coming move on i of 30 bars: better sets stay better.
    rets = np.diff(noise["close"], append=noise["close"][-1])
    informed = [
        [int(np.sign(rets[j])) if rng.random() < i / 30 else 0 for j in range(1000)] for i in range(30)
    ]
    assert engine.optimisation(noise, grid, informed, FREE, 700)["rank_correlation"] > 0.8


# --- longer bars -----------------------------------------------------------------------------


class Weekly(Strategy):
    def on_bar(self, ctx):
        h = ctx.higher(7)
        self.seen.append(
            (ctx.timestamp, h.timestamp, h.open, h.high, h.low, h.close, h.volume, h.sma(2), h.ema(2))
        )


def weekly(b):
    s = Weekly()
    s.seen = []
    run_strategy(s, b)
    return s.seen


def test_higher_bars():
    """Day 4 (5 January 1970) is a Monday, so the first whole week closes on day 10."""
    rng = np.random.default_rng(4)
    b = bars([float(x) for x in 100 + rng.normal(0, 1, 40).cumsum()])
    seen = weekly(b)
    # Days 0-3 finish the week that began before the data; its bar is real but short.
    assert all(s[1] is None for s in seen[:3]) and seen[3][5] == b["close"][3]
    assert all(s[5] == b["close"][3] for s in seen[4:10])
    s = seen[10]
    week = slice(4, 11)
    assert s[1:7] == (4 * 86400, b["open"][4], max(b["high"][week]), min(b["low"][week]), b["close"][10], 7.0)
    assert s[7] == pytest.approx((b["close"][3] + b["close"][10]) / 2)


def test_higher_bars_do_not_look_ahead():
    rng = np.random.default_rng(4)
    closes = [float(x) for x in 100 + rng.normal(0, 1, 60).cumsum()]
    whole = weekly(bars(closes))
    for cut in range(5, 60, 6):
        assert weekly(bars(closes[:cut])) == whole[:cut]


def test_higher_bar_with_missing_days():
    """Without Saturday and Sunday the week is known to be over only when Monday comes."""
    b = bars([float(i) for i in range(1, 40)])
    keep = [i for i in range(39) if (i + 3) % 7 < 5]
    b = {k: [v[i] for i in keep] for k, v in b.items()}
    seen = {int(s[0] / 86400): s for s in weekly(b)}
    assert seen[8][1] == -3 * 86400 and seen[11][1] == 4 * 86400 and seen[11][5] == b["close"][keep.index(8)]


def test_higher_in_rules():
    side = {"kind": "indicator", "name": "sma", "period": 2, "higher": 7}
    rule = {"conditions": [{"left": {"kind": "price", "field": "close"}, "op": ">", "right": side}]}
    definition = RuleDefinition.model_validate({"entry_long": rule})
    b = bars([100.0] * 30 + [200.0] * 5)
    targets = rule_targets(definition, {}, b)
    assert targets[:30] == [0] * 30 and targets[30] == 1
