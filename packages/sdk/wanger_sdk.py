"""Wanger strategy SDK.

A strategy sees one bar at a time and returns the position it wants *after* that bar closes:
``"long"``, ``"short"``, ``"flat"`` or ``None`` (keep the current target). The backtester fills
at the NEXT bar's open, so a strategy can never trade on a price it has not yet seen.

    from wanger_sdk import Strategy

    class MyStrategy(Strategy):
        params = {"fast": 10, "slow": 30}

        def on_bar(self, ctx):
            fast, slow = ctx.sma(self.p["fast"]), ctx.sma(self.p["slow"])
            if fast is None or slow is None:
                return None
            return "long" if fast > slow else "flat"

This module is standard-library free on purpose: it is loaded inside the sandbox.
"""

import itertools


class Strategy:
    params: dict = {}

    def __init__(self, overrides=None):
        self.p = {**self.params, **(overrides or {})}

    def on_bar(self, ctx):
        raise NotImplementedError


class Context:
    """Read-only view of the bars up to and including the current one."""

    def __init__(self, bars):
        self._bars = bars  # dict of lists: ts, open, high, low, close, volume
        self._n = 0
        self._ema = {}
        self._higher = {}

    def _advance(self):
        self._n += 1
        close = self._bars["close"][self._n - 1]
        for period, value in self._ema.items():
            self._ema[period] = value + (close - value) * 2 / (period + 1)
        for group in self._higher.values():
            group.push(self._bars, self._n - 1)

    def higher(self, factor):
        """The same tools on bars ``factor`` times as long, e.g. ``ctx.higher(7).sma(10)`` on daily bars.

        Only finished longer bars are visible, so nothing of the running week or day leaks in. Seven daily
        bars make a week that begins on Monday; other lengths are counted from 1 January 1970 (UTC).
        """
        factor = int(factor)
        if factor < 1:
            raise ValueError("factor must be >= 1")
        if factor == 1:
            return self
        if factor not in self._higher:
            group = _Group(self._bars["ts"], factor)
            for i in range(self._n):
                group.push(self._bars, i)
            self._higher[factor] = group
        return self._higher[factor].ctx

    @property
    def index(self):
        return self._n - 1

    def _series(self, field):
        if field not in self._bars:
            raise ValueError("unknown field: " + str(field))
        return self._bars[field]

    def value(self, field="close", ago=0):
        i = self._n - 1 - int(ago)
        if ago < 0:
            raise ValueError("ago must be >= 0: the future is not available")
        return self._series(field)[i] if i >= 0 else None

    @property
    def open(self):
        return self.value("open")

    @property
    def high(self):
        return self.value("high")

    @property
    def low(self):
        return self.value("low")

    @property
    def close(self):
        return self.value("close")

    @property
    def volume(self):
        return self.value("volume")

    @property
    def timestamp(self):
        return self.value("ts")

    def history(self, field="close", length=50):
        length = int(length)
        if length < 1:
            raise ValueError("length must be >= 1")
        return list(self._series(field)[max(self._n - length, 0) : self._n])

    def _window(self, field, period):
        period = int(period)
        if period < 1:
            raise ValueError("period must be >= 1")
        if self._n < period:
            return None
        return self._series(field)[self._n - period : self._n]

    def sma(self, period, field="close"):
        window = self._window(field, period)
        return sum(window) / len(window) if window else None

    def ema(self, period):
        """EMA of close, seeded with the first close; None until ``period`` bars exist."""
        period = int(period)
        if period < 1:
            raise ValueError("period must be >= 1")
        if self._n < period:
            return None
        if period not in self._ema:
            closes = self._bars["close"]
            value = closes[0]
            for i in range(1, self._n):
                value += (closes[i] - value) * 2 / (period + 1)
            self._ema[period] = value
        return self._ema[period]

    def highest(self, period, field="high", ago=0):
        end = self._n - int(ago)
        if ago < 0 or end < period:
            return None
        return max(self._series(field)[end - int(period) : end])

    def lowest(self, period, field="low", ago=0):
        end = self._n - int(ago)
        if ago < 0 or end < period:
            return None
        return min(self._series(field)[end - int(period) : end])

    def rsi(self, period=14):
        """Cutler's RSI (simple averages), which does not depend on where history starts."""
        window = self._window("close", int(period) + 1)
        if not window:
            return None
        gain = loss = 0.0
        for i in range(1, len(window)):
            a, b = window[i - 1], window[i]
            if b > a:
                gain += b - a
            else:
                loss += a - b
        if gain + loss == 0:
            return 50.0
        return 100.0 * gain / (gain + loss)

    def atr(self, period=14):
        period = int(period)
        if self._n < period + 1:
            return None
        h, low, c = self._bars["high"], self._bars["low"], self._bars["close"]
        total = 0.0
        for i in range(self._n - period, self._n):
            total += max(h[i] - low[i], abs(h[i] - c[i - 1]), abs(low[i] - c[i - 1]))
        return total / period

    def roc(self, period=10):
        window = self._window("close", int(period) + 1)
        return window[-1] / window[0] - 1 if window and window[0] else None


class _Group:
    """Joins bars into longer ones, and shows each only once its last moment has passed."""

    def __init__(self, ts, factor):
        gaps = [b - a for a, b in itertools.pairwise(ts)]
        self.span = min(gaps) if gaps else 1
        self.width = self.span * factor
        week = 7 * 86400
        self.offset = 3 * 86400 if self.width % week == 0 else 0  # 1 January 1970 was a Thursday
        self.key = None
        self.bar = []
        self.ctx = Context({name: [] for name in ("ts", "open", "high", "low", "close", "volume")})

    def push(self, bars, i):
        ts = bars["ts"][i]
        key = (ts + self.offset) // self.width
        if key != self.key:
            self._finish()  # its last bars were missing
            self.key = key
            start = key * self.width - self.offset
            self.bar = [
                start,
                bars["open"][i],
                bars["high"][i],
                bars["low"][i],
                bars["close"][i],
                bars["volume"][i],
            ]
        else:
            self.bar[2] = max(self.bar[2], bars["high"][i])
            self.bar[3] = min(self.bar[3], bars["low"][i])
            self.bar[4] = bars["close"][i]
            self.bar[5] += bars["volume"][i]
        if ts + self.span >= (key + 1) * self.width - self.offset:
            self._finish()

    def _finish(self):
        if not self.bar:
            return
        for name, value in zip(("ts", "open", "high", "low", "close", "volume"), self.bar, strict=True):
            self.ctx._bars[name].append(value)
        self.bar = []
        self.ctx._advance()


def run_strategy(strategy, bars):
    """Return one target per bar: 1, -1, 0 or None."""
    codes = {"long": 1, "short": -1, "flat": 0, None: None}
    ctx, out = Context(bars), []
    for _ in range(len(bars["close"])):
        ctx._advance()
        target = strategy.on_bar(ctx)
        if target not in codes:
            raise ValueError("on_bar must return 'long', 'short', 'flat' or None")
        out.append(codes[target])
    return out
