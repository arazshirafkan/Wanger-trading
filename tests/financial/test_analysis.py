"""The decision engine on series whose right answer is known by construction."""

import numpy as np
import pytest

from backend.modules.analysis import domain as d
from backend.modules.analysis.indicators import Bars


def bars(close, spread=0.5, volume=None, start=0):
    close = np.asarray(close, dtype=float)
    opened = np.concatenate([close[:1], close[:-1]])
    return Bars(
        (np.arange(len(close)) + start) * 86400.0, opened, np.maximum(opened, close) + spread, np.minimum(opened, close) - spread,
        close, np.full(len(close), 100.0) if volume is None else np.asarray(volume, dtype=float),
    )  # fmt: skip


def run(b, **kw):
    return d.analyse(b, **{"has_range": True, "has_volume": True, "bars_per_year": 365, **kw})


def zigzag(n, drift):
    return 200 + drift * np.arange(n) + 6 * np.sin(np.arange(n) * 2 * np.pi / 20)


def test_direction_and_mirror():
    up, down = run(bars(zigzag(300, 0.3))), run(bars(zigzag(300, -0.3)))
    assert up["score"]["label"] == "bullish" and up["structure"]["label"] == "higher_highs_higher_lows"
    assert down["score"]["label"] == "bearish" and down["structure"]["label"] == "lower_highs_lower_lows"
    assert run(bars(zigzag(300, 0)))["structure"]["label"] in ("mixed", "contracting", "expanding")


def test_score_can_be_recomputed_from_the_evidence():
    r = run(bars(zigzag(300, 0.3)))
    e = r["evidence"]
    assert r["score"]["value"] == pytest.approx(
        sum(x.points * x.weight for x in e) / sum(x.weight for x in e), abs=1e-4
    )
    assert -1 <= r["score"]["value"] <= 1 and all(-1 <= x.points <= 1 for x in e)
    assert r["score"]["conditions"] == r["score"]["bullish"] + r["score"]["bearish"] + r["score"]["neutral"]


def test_insufficient_history_gives_nothing():
    assert run(bars(zigzag(d.MIN_BARS - 1, 0.3))) is None
    assert run(bars(zigzag(d.MIN_BARS, 0.3))) is not None


def test_every_scenario_price_was_measured():
    """No price is made up: each one is the mean of confirmed turning points of the series."""
    rng = np.random.default_rng(5)
    for _ in range(20):
        b = bars(200 * np.exp(np.cumsum(rng.normal(0, 0.015, 300))), spread=1)
        r = run(b)
        points = [p.price for p in d.swings(b.high, b.low)]
        for level in r["supports"] + r["resistances"]:
            members = [p for p in points if level.low <= p <= level.high]
            assert members and level.touches <= len(members)
            assert min(members) <= level.price <= max(members)
        known = {x.price for x in r["supports"] + r["resistances"]} | {None}
        for s in r["scenarios"]:
            used = [
                s["trigger"],
                s["invalidation"],
                *s["next_levels"],
                s.get("range_low"),
                s.get("range_high"),
            ]
            assert set(used) <= known
        close = b.close[-1]
        assert all(x.price < close for x in r["supports"]) and all(x.price > close for x in r["resistances"])


def test_missing_levels_stay_empty():
    r = run(bars(np.linspace(100, 400, 200)))
    assert r["resistances"] == []
    bullish = next(s for s in r["scenarios"] if s["code"] == "bullish")
    assert bullish["trigger"] is None and bullish["next_levels"] == []
    assert "no_resistance_above" in {x["code"] for x in r["risks"]}


def test_levels_merge_and_count():
    points = [d.Swing(i, p, "high") for i, p in enumerate((100, 100.4, 100.8, 105, 90))]
    found = d.levels(points, price=98, width=1)
    assert [(round(x.price, 2), x.touches, x.kind) for x in found] == [
        (90, 1, "support"), (100.4, 3, "resistance"), (105, 1, "resistance")]  # fmt: skip


def test_swings_need_confirmation():
    high = np.array([1, 2, 3, 9, 3, 2, 1, 2, 3, 9.0])
    assert [(p.index, p.kind) for p in d.swings(high, high) if p.kind == "high"] == [(3, "high")]
    assert not [p for p in d.swings(high[:6], high[:6]) if p.kind == "high"]


def test_breakout():
    base = np.concatenate([zigzag(299, 0), [260]])
    out = run(bars(base))["breakout"]
    assert out["label"] == "breakout_up" and out["range_high"] < 260 and out["beyond_atr"] > 0
    base[-1] = 120
    assert run(bars(base))["breakout"]["label"] == "breakout_down"


def test_divergence():
    """Two falling lows; the second is reached in a hesitant decline, so momentum is better there."""
    first = np.concatenate(
        [np.full(100, 100.0) + np.sin(np.arange(100)), np.linspace(100, 80, 8), np.linspace(82, 95, 12)]
    )
    second = np.concatenate(
        [first, np.linspace(94, 79, 30) + np.tile([0, 1.2], 15)[::-1], np.linspace(80, 86, 6)]
    )
    r = run(bars(second, spread=0.1))["reversal"]
    assert (
        r["label"] == "bullish_divergence" and r["price_to"] < r["price_from"] and r["rsi_to"] > r["rsi_from"]
    )


def test_sources_without_range_or_volume():
    b = bars(zigzag(300, 0.3), spread=0)
    r = run(b, has_range=False, has_volume=False)
    codes = {e.code for e in r["evidence"]}
    assert not codes & {"directional_movement", "volume_flow"}
    assert (
        r["volume_profile"] is None
        and r["readings"]["adx_14"] is None
        and r["readings"]["volume_ratio"] is None
    )
    assert {"no_volume", "single_daily_price"} <= set(r["limitations"])


def test_statistics():
    r = np.random.default_rng(1).normal(0.001, 0.02, 4000)
    s = d.statistics(100 * np.exp(np.concatenate([[0], np.cumsum(r)])), 365)
    assert s["volatility"] == pytest.approx(r.std(ddof=1)) and s["annualised_volatility"] == pytest.approx(
        r.std(ddof=1) * 365**0.5
    )
    assert s["mean_low"] < r.mean() < s["mean_high"]
    assert abs(s["skew"]) < 0.15 and abs(s["excess_kurtosis"]) < 0.3 and abs(s["autocorrelation"]) < 0.05
    follow = np.zeros(2000)
    for i in range(1, 2000):
        follow[i] = 0.4 * follow[i - 1] + r[i]
    t = d.statistics(np.exp(np.cumsum(follow)), 365)
    assert t["autocorrelation"] == pytest.approx(0.4, abs=0.06) and t["autocorrelation_significant"]


def test_relative_strength():
    r = np.random.default_rng(2).normal(0, 0.01, 200)
    b = 100 * np.exp(np.cumsum(r))
    a = 100 * np.exp(np.cumsum(2 * r))
    s = d.relative_strength(a, b)
    assert s["beta"] == pytest.approx(2) and s["correlation"] == pytest.approx(1)
    assert s["excess_20"] == pytest.approx(a[-1] / a[-21] - b[-1] / b[-21])
    assert d.relative_strength(a[:50], b[:50]) is None


def test_weeks():
    """4 January 1971 was a Monday. Sixteen days make two whole weeks and two days that are not a week yet."""
    monday = 368
    b = bars(np.arange(1, 17), spread=0, start=monday)
    w = d.weekly(b)
    assert list(w.close) == [7, 14] and list(w.ts / 86400) == [monday, monday + 7]
    assert list(w.high) == [7, 14] and list(w.open) == [1, 7] and list(w.volume) == [700, 700]
    complete = d.weekly(bars(np.arange(1, 15), start=monday))
    assert list(complete.close) == [7, 14]


def test_confirmation():
    row = lambda label: {"score": {"label": label} if label else None}  # noqa: E731
    assert d.confirmation([row("bullish"), row("bullish"), row(None)]) == "aligned"
    assert d.confirmation([row("bullish"), row("bearish")]) == "conflicting"
    assert d.confirmation([row("bullish"), row("neutral")]) == "partly_aligned"
    assert d.confirmation([row("bullish"), row(None)]) == "not_enough_timeframes"


def test_the_future_does_not_change_the_past():
    long = zigzag(300, 0.2)
    longer = np.concatenate([long, [5, 900, 5]])
    a, b = (
        run(bars(long)),
        run(
            Bars(
                *(x[:300] for x in (lambda q: (q.ts, q.open, q.high, q.low, q.close, q.volume))(bars(longer)))
            )
        ),
    )
    assert a["score"] == b["score"] and a["readings"] == b["readings"]
