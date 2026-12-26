"""Indicators against TA-Lib (an independent C library), a published example and by-hand cases."""

import numpy as np
import pytest
import talib

from backend.modules.analysis import indicators as ind

RNG = np.random.default_rng(3)


def market(n=400):
    close = 100 * np.exp(np.cumsum(RNG.normal(0, 0.02, n)))
    open_ = close * np.exp(RNG.normal(0, 0.01, n))
    high = np.maximum(open_, close) * (1 + np.abs(RNG.normal(0, 0.008, n)))
    low = np.minimum(open_, close) * (1 - np.abs(RNG.normal(0, 0.008, n)))
    return open_, high, low, close, RNG.uniform(10, 1000, n)


OPEN, H, L, C, V = market()


def same(ours, theirs, skip=0):
    """Equal values, and undefined at exactly the same bars after ``skip``."""
    ours, theirs = np.asarray(ours)[skip:], np.asarray(theirs)[skip:]
    assert (np.isnan(ours) == np.isnan(theirs)).all()
    np.testing.assert_allclose(ours, theirs, rtol=1e-9, atol=1e-9)


@pytest.mark.parametrize("n", [2, 14, 50])
def test_against_talib(n):
    same(ind.sma(C, n), talib.SMA(C, n))
    same(ind.ema(C, n), talib.EMA(C, n))
    same(ind.wma(C, n), talib.WMA(C, n))
    same(ind.rsi(C, n), talib.RSI(C, n))
    same(ind.atr(H, L, C, n), talib.ATR(H, L, C, n))
    same(ind.cci(H, L, C, n), talib.CCI(H, L, C, n))
    same(ind.roc(C, n), talib.ROCP(C, n))
    for ours, theirs in zip(ind.bollinger(C, n, 2), talib.BBANDS(C, n, 2, 2)[::-1], strict=True):
        same(ours, theirs)


def test_stochastic_and_obv_against_talib():
    # TA-Lib reports %K only from the bar where %D exists too.
    for ours, theirs in zip(
        ind.stochastic(H, L, C, 14, 3, 3), talib.STOCH(H, L, C, 14, 3, 0, 3, 0), strict=True
    ):
        same(ours, theirs, skip=17)
    # OBV has no natural zero: only its changes carry meaning.
    np.testing.assert_allclose(np.diff(ind.obv(C, V)), np.diff(talib.OBV(C, V)))


def test_seeds_converge():
    """MACD and ADX start from different seeds than TA-Lib; the difference must die out."""
    for ours, theirs in zip(ind.macd(C, 12, 26, 9), talib.MACD(C, 12, 26, 9), strict=True):
        np.testing.assert_allclose(ours[250:], theirs[250:], atol=1e-6)
    adx, plus, minus = ind.adx(H, L, C, 14)
    np.testing.assert_allclose(adx[395:], talib.ADX(H, L, C, 14)[395:], rtol=1e-6)
    np.testing.assert_allclose(plus[395:], talib.PLUS_DI(H, L, C, 14)[395:], rtol=1e-6)
    np.testing.assert_allclose(minus[395:], talib.MINUS_DI(H, L, C, 14)[395:], rtol=1e-6)


def test_published_rsi_example():
    """The worked example of StockCharts' ChartSchool (14 periods)."""
    closes = [44.3389, 44.0902, 44.1497, 43.6124, 44.3278, 44.8264, 45.0955, 45.4245, 45.8433, 46.0826, 45.8931,
              46.0328, 45.6140, 46.2820, 46.2820, 46.0028, 46.0328, 46.4116, 46.2222, 45.6439]  # fmt: skip
    got = ind.rsi(np.array(closes), 14)[14:]
    np.testing.assert_allclose(got, [70.53, 66.32, 66.55, 69.41, 66.36, 57.97], atol=0.01)


def test_ichimoku_uses_only_the_past():
    spans = ind.ichimoku(H, L, C, 9, 26, 52)
    i = 200
    middle = lambda n, end: (H[end - n + 1 : end + 1].max() + L[end - n + 1 : end + 1].min()) / 2  # noqa: E731
    assert spans["conversion"][i] == pytest.approx(middle(9, i))
    assert spans["base"][i] == pytest.approx(middle(26, i))
    assert spans["span_a"][i] == pytest.approx((middle(9, i - 26) + middle(26, i - 26)) / 2)
    assert spans["span_b"][i] == pytest.approx(middle(52, i - 26))
    assert spans["lagging"][i] == C[i + 26]


def test_no_indicator_changes_when_the_future_changes():
    """Everything except the lagging line, which is drawn backwards by definition."""
    cut = 300
    full = ind.Bars(np.arange(400) * 86400.0, OPEN, H, L, C, V)
    short = ind.Bars(*(x[:cut] for x in (full.ts, OPEN, H, L, C, V)))
    for i in ind.CATALOGUE.values():
        params = [p.default for p in i.params]
        for name, a, b in zip(i.outputs, i.compute(full, params), i.compute(short, params), strict=True):
            assert len(b) == cut
            if name != "lagging":
                np.testing.assert_allclose(a[:cut], b, err_msg=i.name)


def reference_supertrend(n, width):
    """Second implementation, written from the definition with explicit band arrays."""
    span, line = talib.ATR(H, L, C, n), []
    up = down = side = None
    for i in range(len(C)):
        if np.isnan(span[i]):
            line.append(np.nan)
            continue
        mid = (H[i] + L[i]) / 2
        raw_up, raw_down = mid + width * span[i], mid - width * span[i]
        if side is None:
            up, down, side = raw_up, raw_down, "bull" if C[i] > mid else "bear"
        else:
            up = min(raw_up, up) if C[i - 1] <= up else raw_up
            down = max(raw_down, down) if C[i - 1] >= down else raw_down
            if side == "bull" and C[i] < down:
                side = "bear"
            elif side == "bear" and C[i] > up:
                side = "bull"
        line.append(down if side == "bull" else up)
    return np.array(line)


def test_supertrend_against_second_implementation():
    line, direction = ind.supertrend(H, L, C, 10, 3)
    same(line, reference_supertrend(10, 3))
    known = ~np.isnan(line)
    assert set(np.unique(direction[known])) == {-1, 1}


def test_vwap():
    day = np.array([1, 1, 2, 2])
    h, lo, c, v = (np.array(x, dtype=float) for x in ([3, 6, 9, 9], [3, 6, 9, 9], [3, 6, 9, 9], [1, 3, 0, 2]))
    np.testing.assert_allclose(ind.vwap(h, lo, c, v, day), [3, 5.25, np.nan, 9])
    np.testing.assert_allclose(ind.rolling_vwap(h, lo, c, v, 2), [np.nan, 5.25, 6, 9])


def test_volume_profile_by_hand():
    """One bar over 0-4 with volume 4 and one flat bar at 2.5 with volume 6."""
    p = ind.volume_profile(np.array([4.0, 2.5]), np.array([0.0, 2.5]), np.array([4.0, 6.0]), bins=4)
    assert p is not None
    np.testing.assert_allclose(p.volumes, [1, 1, 7, 1])
    assert (p.point_of_control, p.value_low, p.value_high) == (2.5, 2, 3)
    assert ind.volume_profile(H, L, np.zeros_like(V)) is None
    whole = ind.volume_profile(H, L, V)
    assert whole is not None and sum(whole.volumes) == pytest.approx(V.sum())


def test_fibonacci():
    levels = ind.fibonacci_retracement(100, 200)
    assert levels[0.382] == pytest.approx(161.8) and levels[0.0] == 200 and levels[1.0] == 100
    down = ind.fibonacci_retracement(200, 100)
    assert down[0.618] == pytest.approx(161.8)
    assert ind.fibonacci_extension(100, 200, 150)[1.618] == pytest.approx(311.8)


def test_flat_and_short_series():
    flat = np.full(60, 5.0)
    assert ind.rsi(flat, 14)[-1] == 50
    assert ind.adx(flat, flat, flat, 14)[0][-1] == 0
    assert ind.stochastic(flat, flat, flat, 14, 3, 3)[0][-1] == 50
    assert ind.cci(flat, flat, flat, 20)[-1] == 0
    tiny = ind.Bars(*(np.array([1.0, 2.0]) for _ in range(6)))
    for i in ind.CATALOGUE.values():
        for name, out in zip(i.outputs, i.compute(tiny, [p.default for p in i.params]), strict=True):
            assert len(out) == 2, i.name
            assert name in ("obv", "lagging") or np.isnan(out).all(), i.name
