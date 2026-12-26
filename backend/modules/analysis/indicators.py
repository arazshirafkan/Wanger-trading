"""Technical indicators as pure functions on closed or forming bars.

Every function returns arrays as long as its input; ``nan`` marks bars where the value is not defined yet, so a
warm-up period can never be mistaken for a reading. Definitions and sources: docs/FINANCIAL_METHODOLOGY.md.
Independent re-implementations and published examples pin them in tests/financial/test_indicators.py.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np

Array = np.ndarray
NAN = float("nan")


def _empty(n: int) -> Array:
    return np.full(n, NAN)


def _start(x: Array) -> int:
    """First index with a value; a leading warm-up may come from a previous indicator."""
    known = np.flatnonzero(~np.isnan(x))
    return int(known[0]) if len(known) else len(x)


def _windows(x: Array, n: int) -> Array:
    return np.lib.stride_tricks.sliding_window_view(x, n)


def _rolling(x: Array, n: int, fn: Callable[[Array], Array]) -> Array:
    out = _empty(len(x))
    if len(x) >= n:
        out[n - 1 :] = fn(_windows(x, n))
    return out


def sma(x: Array, n: int) -> Array:
    return _rolling(x, n, lambda w: w.mean(axis=1))


def wma(x: Array, n: int) -> Array:
    """Linearly weighted: the newest bar counts n times, the oldest once."""
    weights = np.arange(1, n + 1, dtype=float)
    return _rolling(x, n, lambda w: w @ weights / weights.sum())


def _smooth(x: Array, n: int, alpha: float) -> Array:
    """Exponential smoothing seeded with the simple average of the first n values."""
    out, first = _empty(len(x)), _start(x)
    if len(x) - first < n:
        return out
    value = float(x[first : first + n].mean())
    out[first + n - 1] = value
    for i in range(first + n, len(x)):
        value += alpha * (float(x[i]) - value)
        out[i] = value
    return out


def ema(x: Array, n: int) -> Array:
    return _smooth(x, n, 2 / (n + 1))


def rma(x: Array, n: int) -> Array:
    """Wilder's smoothing, used by RSI, ATR and ADX."""
    return _smooth(x, n, 1 / n)


def rsi(close: Array, n: int) -> Array:
    change = np.diff(close, prepend=NAN)
    gain = rma(np.where(np.isnan(change), NAN, np.maximum(change, 0)), n)
    loss = rma(np.where(np.isnan(change), NAN, np.maximum(-change, 0)), n)
    total = gain + loss
    with np.errstate(divide="ignore", invalid="ignore"):
        # A price that did not move at all is neither overbought nor oversold.
        return np.where(np.isnan(total), NAN, np.where(total == 0, 50.0, 100 * gain / total))


def macd(close: Array, fast: int, slow: int, signal: int) -> tuple[Array, Array, Array]:
    line = ema(close, fast) - ema(close, slow)
    trigger = ema(line, signal)
    return line, trigger, line - trigger


def bollinger(close: Array, n: int, width: float) -> tuple[Array, Array, Array]:
    middle = sma(close, n)
    deviation = _rolling(close, n, lambda w: w.std(axis=1))  # population deviation, as Bollinger defines it
    return middle - width * deviation, middle, middle + width * deviation


def true_range(high: Array, low: Array, close: Array) -> Array:
    before = np.concatenate([[NAN], close[:-1]])
    ranges = np.vstack([high - low, np.abs(high - before), np.abs(low - before)])
    out = ranges.max(axis=0)  # nan on the first bar, which has no previous close
    return np.asarray(out)


def atr(high: Array, low: Array, close: Array, n: int) -> Array:
    return rma(true_range(high, low, close), n)


def adx(high: Array, low: Array, close: Array, n: int) -> tuple[Array, Array, Array]:
    """(ADX, +DI, -DI) after Wilder."""
    up, down = np.diff(high, prepend=NAN), -np.diff(low, prepend=NAN)
    unknown = np.isnan(up)
    plus = np.where(unknown, NAN, np.where((up > down) & (up > 0), up, 0.0))
    minus = np.where(unknown, NAN, np.where((down > up) & (down > 0), down, 0.0))
    span = atr(high, low, close, n)
    with np.errstate(divide="ignore", invalid="ignore"):
        di_plus = np.where(span == 0, 0.0, 100 * rma(plus, n) / span)
        di_minus = np.where(span == 0, 0.0, 100 * rma(minus, n) / span)
        total = di_plus + di_minus
        dx = np.where(
            np.isnan(total), NAN, np.where(total == 0, 0.0, 100 * np.abs(di_plus - di_minus) / total)
        )
    return rma(dx, n), di_plus, di_minus


def stochastic(
    high: Array, low: Array, close: Array, n: int, smooth: int, signal: int
) -> tuple[Array, Array]:
    top, bottom = highest(high, n), lowest(low, n)
    with np.errstate(divide="ignore", invalid="ignore"):
        raw = np.where(
            np.isnan(top), NAN, np.where(top == bottom, 50.0, 100 * (close - bottom) / (top - bottom))
        )
    k = _nan_sma(raw, smooth)
    return k, _nan_sma(k, signal)


def _nan_sma(x: Array, n: int) -> Array:
    out, first = _empty(len(x)), _start(x)
    out[first:] = sma(x[first:], n)
    return out


def highest(x: Array, n: int) -> Array:
    return _rolling(x, n, lambda w: w.max(axis=1))


def lowest(x: Array, n: int) -> Array:
    return _rolling(x, n, lambda w: w.min(axis=1))


def ichimoku(high: Array, low: Array, close: Array, n1: int, n2: int, n3: int) -> dict[str, Array]:
    """Spans are shifted forward by ``n2`` bars, so the cloud at a bar was known ``n2`` bars earlier."""

    def middle(n: int) -> Array:
        return (highest(high, n) + lowest(low, n)) / 2

    def ahead(x: Array) -> Array:
        return np.concatenate([_empty(n2), x])[: len(x)]

    tenkan, kijun = middle(n1), middle(n2)
    return {
        "conversion": tenkan,
        "base": kijun,
        "span_a": ahead((tenkan + kijun) / 2),
        "span_b": ahead(middle(n3)),
        # The lagging line is the close drawn n2 bars back; it is a drawing, never an input to a decision.
        "lagging": np.concatenate([close[n2:], _empty(min(n2, len(close)))])[: len(close)],
    }


def supertrend(high: Array, low: Array, close: Array, n: int, width: float) -> tuple[Array, Array]:
    """(line, direction) with direction 1 while the line is support and -1 while it is resistance."""
    span, middle = atr(high, low, close, n), (high + low) / 2
    line, direction = _empty(len(close)), _empty(len(close))
    first = _start(span)
    if first >= len(close):
        return line, direction
    upper, lower = middle[first] + width * span[first], middle[first] - width * span[first]
    side = 1 if close[first] > middle[first] else -1
    for i in range(first, len(close)):
        if i > first:
            new_upper, new_lower = middle[i] + width * span[i], middle[i] - width * span[i]
            # A band only moves towards the price, unless the previous close broke it.
            upper = new_upper if new_upper < upper or close[i - 1] > upper else upper
            lower = new_lower if new_lower > lower or close[i - 1] < lower else lower
            side = -1 if side == 1 and close[i] < lower else 1 if side == -1 and close[i] > upper else side
        line[i], direction[i] = (lower if side == 1 else upper), side
    return line, direction


def obv(close: Array, volume: Array) -> Array:
    return np.cumsum(np.sign(np.diff(close, prepend=close[:1])) * volume)


def cci(high: Array, low: Array, close: Array, n: int) -> Array:
    typical = (high + low + close) / 3

    def compute(w: Array) -> Array:
        mean = w.mean(axis=1)
        spread = np.abs(w - mean[:, None]).mean(axis=1)
        with np.errstate(divide="ignore", invalid="ignore"):
            return np.where(spread < 1e-12 * np.abs(mean), 0.0, (w[:, -1] - mean) / (0.015 * spread))

    return _rolling(typical, n, compute)


def vwap(high: Array, low: Array, close: Array, volume: Array, session: Array) -> Array:
    """Volume-weighted typical price since the start of each session."""
    typical = (high + low + close) / 3
    out = _empty(len(close))
    money = traded = 0.0
    for i in range(len(close)):
        if i == 0 or session[i] != session[i - 1]:
            money = traded = 0.0
        money += float(typical[i] * volume[i])
        traded += float(volume[i])
        if traded > 0:
            out[i] = money / traded
    return out


def rolling_vwap(high: Array, low: Array, close: Array, volume: Array, n: int) -> Array:
    typical = (high + low + close) / 3
    money = _rolling(typical * volume, n, lambda w: w.sum(axis=1))
    traded = _rolling(volume, n, lambda w: w.sum(axis=1))
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(traded > 0, money / traded, NAN)


def roc(close: Array, n: int) -> Array:
    out = _empty(len(close))
    out[n:] = close[n:] / close[:-n] - 1
    return out


@dataclass(frozen=True, slots=True)
class Profile:
    low: float
    high: float
    volumes: list[float]
    point_of_control: float
    value_low: float
    value_high: float


def volume_profile(
    high: Array, low: Array, volume: Array, bins: int = 24, share: float = 0.7
) -> Profile | None:
    """Volume by price. Bars say nothing about where inside them trading happened, so each bar's volume is spread
    evenly over its range: an estimate, not a record of trades."""
    if len(high) == 0 or volume.sum() <= 0:
        return None
    bottom, top = float(low.min()), float(high.max())
    if top <= bottom:
        return None
    size = (top - bottom) / bins
    edges = bottom + size * np.arange(bins + 1)
    totals = np.zeros(bins)
    for h, lo, v in zip(high, low, volume, strict=True):
        if h > lo:
            overlap = np.clip(np.minimum(edges[1:], h) - np.maximum(edges[:-1], lo), 0, None)
            totals += v * overlap / (h - lo)
        else:
            totals[min(int((h - bottom) / size), bins - 1)] += v
    peak = int(totals.argmax())
    first = last = peak
    inside, goal = totals[peak], totals.sum() * share
    while inside < goal and (first > 0 or last < bins - 1):
        below = totals[first - 1] if first > 0 else -1.0
        above = totals[last + 1] if last < bins - 1 else -1.0
        if above >= below:
            last += 1
            inside += above
        else:
            first -= 1
            inside += below
    middle = (edges[peak] + edges[peak + 1]) / 2
    return Profile(bottom, top, totals.tolist(), float(middle), float(edges[first]), float(edges[last + 1]))


RETRACEMENTS = (0.0, 0.236, 0.382, 0.5, 0.618, 0.786, 1.0)
EXTENSIONS = (0.0, 0.618, 1.0, 1.272, 1.618, 2.0, 2.618)


def fibonacci_retracement(start: float, end: float) -> dict[float, float]:
    """Levels between ``end`` (0) and ``start`` (1) of a move."""
    return {r: end - (end - start) * r for r in RETRACEMENTS}


def fibonacci_extension(start: float, end: float, pullback: float) -> dict[float, float]:
    """The move from ``start`` to ``end``, projected from the end of the pullback."""
    return {r: pullback + (end - start) * r for r in EXTENSIONS}


# --- catalogue -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Param:
    name: str
    default: float
    min: float
    max: float
    integer: bool = True


@dataclass(frozen=True, slots=True)
class Indicator:
    """``needs`` names data a source may lack: "range" (real highs and lows) and "volume"."""

    name: str
    params: tuple[Param, ...]
    outputs: tuple[str, ...]
    pane: Literal["price", "own"]
    needs: frozenset[str]
    compute: Callable[[Bars, list[float]], tuple[Array, ...]]


@dataclass(frozen=True, slots=True)
class Bars:
    ts: Array
    open: Array
    high: Array
    low: Array
    close: Array
    volume: Array
    seconds: int = 86400

    @classmethod
    def of(cls, columns: dict[str, list[float]], seconds: int = 86400) -> Bars:
        ts, open_, high, low, close, volume = (
            np.asarray(columns[k], dtype=float) for k in ("ts", "open", "high", "low", "close", "volume")
        )
        return cls(ts, open_, high, low, close, volume, seconds)

    def __len__(self) -> int:
        return len(self.close)


def _period(default: int, name: str = "period", top: int = 400) -> Param:
    return Param(name, default, 1 if name in ("smooth", "signal") else 2, top)


def _vwap(b: Bars, p: list[float]) -> tuple[Array, ...]:
    # A session average has no meaning on daily bars, so there the last n bars are averaged.
    if b.seconds < 86400:
        return (vwap(b.high, b.low, b.close, b.volume, b.ts // 86400),)
    return (rolling_vwap(b.high, b.low, b.close, b.volume, int(p[0])),)


RANGE, VOLUME, NONE = frozenset({"range"}), frozenset({"volume"}), frozenset[str]()
CATALOGUE: dict[str, Indicator] = {
    i.name: i
    for i in (
        Indicator("sma", (_period(20),), ("sma",), "price", NONE, lambda b, p: (sma(b.close, int(p[0])),)),
        Indicator("ema", (_period(20),), ("ema",), "price", NONE, lambda b, p: (ema(b.close, int(p[0])),)),
        Indicator("wma", (_period(20),), ("wma",), "price", NONE, lambda b, p: (wma(b.close, int(p[0])),)),
        Indicator("vwap", (_period(20),), ("vwap",), "price", RANGE | VOLUME, _vwap),
        Indicator(
            "bollinger", (_period(20), Param("width", 2, 0.5, 5, False)), ("lower", "middle", "upper"), "price", NONE,
            lambda b, p: bollinger(b.close, int(p[0]), p[1]),
        ),
        Indicator(
            "ichimoku", (_period(9, "conversion"), _period(26, "base"), _period(52, "span")),
            ("conversion", "base", "span_a", "span_b", "lagging"), "price", RANGE,
            lambda b, p: tuple(ichimoku(b.high, b.low, b.close, int(p[0]), int(p[1]), int(p[2])).values()),
        ),
        Indicator(
            "supertrend", (_period(10), Param("width", 3, 0.5, 10, False)), ("line", "direction"), "price", RANGE,
            lambda b, p: supertrend(b.high, b.low, b.close, int(p[0]), p[1]),
        ),
        Indicator("rsi", (_period(14),), ("rsi",), "own", NONE, lambda b, p: (rsi(b.close, int(p[0])),)),
        Indicator(
            "macd", (_period(12, "fast"), _period(26, "slow"), _period(9, "signal")), ("macd", "signal", "histogram"), "own", NONE,
            lambda b, p: macd(b.close, int(p[0]), int(p[1]), int(p[2])),
        ),
        Indicator(
            "stochastic", (_period(14), _period(3, "smooth", 50), _period(3, "signal", 50)), ("k", "d"), "own", RANGE,
            lambda b, p: stochastic(b.high, b.low, b.close, int(p[0]), int(p[1]), int(p[2])),
        ),
        Indicator("adx", (_period(14),), ("adx", "plus_di", "minus_di"), "own", RANGE, lambda b, p: adx(b.high, b.low, b.close, int(p[0]))),
        Indicator("atr", (_period(14),), ("atr",), "own", RANGE, lambda b, p: (atr(b.high, b.low, b.close, int(p[0])),)),
        Indicator("cci", (_period(20),), ("cci",), "own", RANGE, lambda b, p: (cci(b.high, b.low, b.close, int(p[0])),)),
        Indicator("obv", (), ("obv",), "own", VOLUME, lambda b, _: (obv(b.close, b.volume),)),
        Indicator("roc", (_period(10),), ("roc",), "own", NONE, lambda b, p: (roc(b.close, int(p[0])),)),
    )
}  # fmt: skip


def clean(values: Array) -> list[float | None]:
    """JSON has no nan: an undefined value is null."""
    return [None if math.isnan(v) or math.isinf(v) else float(v) for v in values]


def describe() -> list[dict[str, Any]]:
    return [
        {
            "name": i.name, "pane": i.pane, "outputs": list(i.outputs), "needs": sorted(i.needs),
            "params": [{"name": p.name, "default": p.default, "min": p.min, "max": p.max, "integer": p.integer} for p in i.params],
        }
        for i in CATALOGUE.values()
    ]  # fmt: skip
