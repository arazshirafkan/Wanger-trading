from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from zoneinfo import ZoneInfo

import pytest

from backend.modules.performance.domain import (
    ClosedTrade,
    daily_returns,
    excursions,
    sharpe,
    sortino,
    summarise,
    trading_session,
    wilson_interval,
)

UTC_ZONE = ZoneInfo("UTC")
T0 = datetime(2026, 1, 1, 12, tzinfo=UTC)


def trades(pnls, gap_days=1):
    return [
        ClosedTrade(
            str(i),
            D(p),
            T0 + timedelta(days=i * gap_days),
            T0 + timedelta(days=i * gap_days) - timedelta(hours=1),
            r_multiple=D(p) / 100,
        )
        for i, p in enumerate(pnls)
    ]


def test_metrics_by_hand():
    s = summarise(trades([100, -50, 200, -100, 0] * 4), D(1000), UTC_ZONE)
    m = s["metrics"]
    assert (s["sample_size"], s["wins"], s["losses"], s["breakeven"]) == (20, 8, 8, 4)
    assert m["net_pnl"].value == D(600)
    assert m["win_rate"].value == D("0.4")
    assert m["average_win"].value == D(150)
    assert m["average_loss"].value == D(-75)
    assert m["expectancy"].value == D(30)
    assert m["profit_factor"].value == D(2)
    assert m["average_r"].value == D("0.3")
    # Equity 1000 1100 1050 1250 1150 1150 | 1250 1200 1400 1300 ...: worst fall 100 from 1250 = 8%
    assert m["max_drawdown"].value == D(100)
    assert m["max_drawdown_pct"].value == D("0.08")
    assert m["recovery_factor"].value == D(6)
    assert m["sharpe"].value is None and m["sharpe"].reason == "insufficient_sample"  # 20 days < 30


def test_small_samples_give_reasons_not_numbers():
    m = summarise(trades([10, -5]), D(1000), UTC_ZONE)["metrics"]
    for key in ("win_rate", "expectancy", "profit_factor", "sharpe"):
        assert m[key].value is None
        assert m[key].reason == "insufficient_sample"


def test_no_losses_is_undefined_not_infinite():
    m = summarise(trades([10] * 25), D(1000), UTC_ZONE)["metrics"]
    assert m["profit_factor"].value is None
    assert m["profit_factor"].reason == "undefined"


def test_missing_equity_is_reported():
    m = summarise(trades([10] * 5), None, UTC_ZONE)["metrics"]
    assert m["max_drawdown"].reason == "starting_equity_missing"


def test_empty():
    s = summarise([], D(1000), UTC_ZONE)
    assert s["sample_size"] == 0 and s["date_from"] is None
    assert s["metrics"]["net_pnl"].value == 0


def test_daily_returns_fill_quiet_days():
    r = daily_returns(trades([100, 110], gap_days=2), D(1000), UTC_ZONE)
    assert r == pytest.approx([0.1, 0.0, 0.1])


def test_sharpe_sortino():
    r = [0.01, -0.01, 0.02, 0.0]  # mean .005, sample sd .0129099; downside sqrt(.0001/4)=.005
    assert sharpe(r, 1) == pytest.approx(0.3872983)
    assert sortino(r, 1) == pytest.approx(1.0)
    assert sharpe([0.01, 0.01], 1) is None


def test_wilson():
    low, high = wilson_interval(8, 20)
    assert (low, high) == (pytest.approx(0.2188, abs=1e-4), pytest.approx(0.6134, abs=1e-4))


def test_excursions():
    assert excursions("long", D(100), D(95), [D(108), D(104)], [D(98), D(97)]) == (
        D(3),
        D(8),
        D("0.6"),
        D("1.6"),
    )
    assert excursions("short", D(100), None, [D(103)], [D(90)]) == (D(3), D(10), None, None)


@pytest.mark.parametrize(
    ("when", "session"),
    [
        (datetime(2026, 1, 15, 2, tzinfo=UTC), "asia"),
        (datetime(2026, 1, 15, 10, tzinfo=UTC), "london"),
        (datetime(2026, 1, 15, 14, tzinfo=UTC), "london_new_york"),
        (datetime(2026, 1, 15, 19, tzinfo=UTC), "new_york"),
        (datetime(2026, 1, 15, 23, tzinfo=UTC), "off_hours"),
        (datetime(2026, 7, 15, 7, 30, tzinfo=UTC), "london"),  # 08:30 in London in summer
        (datetime(2026, 1, 15, 7, 30, tzinfo=UTC), "asia"),  # 07:30 in London in winter
    ],
)
def test_sessions_follow_daylight_saving(when, session):
    assert trading_session(when) == session
