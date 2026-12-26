"""Quantitative reading of one price series: structure, levels, signals, transparent score and scenarios.

Works on closed bars only. Nothing here forecasts: the score says how many of the listed conditions point the same
way right now, and every price in a scenario is a level that was measured in the data.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from statistics import NormalDist
from typing import Any, Literal

import numpy as np

from backend.modules.analysis import indicators as ind
from backend.modules.analysis.indicators import Bars

MODEL_VERSION = "analysis-1.0"
MIN_BARS = 120
SWING = 3  # bars on each side that a turning point must exceed
LEVEL_WINDOW = 250
BREAKOUT_WINDOW = 20
BIAS = 0.25

Tone = Literal["bullish", "bearish", "neutral"]


@dataclass(frozen=True, slots=True)
class Swing:
    index: int
    price: float
    kind: Literal["high", "low"]


def swings(high: np.ndarray, low: np.ndarray, side: int = SWING) -> list[Swing]:
    """Turning points that ``side`` later bars have confirmed; the newest bars can therefore not hold one."""
    out = []
    for i in range(side, len(high) - side):
        before, after = slice(i - side, i), slice(i + 1, i + side + 1)
        if high[i] > high[before].max() and high[i] >= high[after].max():
            out.append(Swing(i, float(high[i]), "high"))
        if low[i] < low[before].min() and low[i] <= low[after].min():
            out.append(Swing(i, float(low[i]), "low"))
    return out


def structure(points: Sequence[Swing]) -> dict[str, Any]:
    """Compares the last two confirmed highs and lows."""
    highs, lows = ([p for p in points if p.kind == k][-2:] for k in ("high", "low"))
    if len(highs) < 2 or len(lows) < 2:
        return {"label": "undefined", "highs": [], "lows": []}
    up_high, up_low = highs[1].price > highs[0].price, lows[1].price > lows[0].price
    down_high, down_low = highs[1].price < highs[0].price, lows[1].price < lows[0].price
    label = (
        "higher_highs_higher_lows" if up_high and up_low
        else "lower_highs_lower_lows" if down_high and down_low
        else "contracting" if down_high and up_low
        else "expanding" if up_high and down_low
        else "mixed"
    )  # fmt: skip
    return {"label": label, "highs": highs, "lows": lows}


@dataclass(slots=True)
class Level:
    price: float
    low: float
    high: float
    touches: int
    last_index: int
    kind: str = ""
    distance: float = 0.0


def levels(points: Sequence[Swing], price: float, width: float, first: int = 0) -> list[Level]:
    """Turning points closer together than ``width`` form one zone. Zones touched more often come from more evidence."""
    zones: list[list[Swing]] = []
    for p in sorted((p for p in points if p.index >= first), key=lambda p: p.price):
        if zones and p.price - zones[-1][0].price <= width:
            zones[-1].append(p)
        else:
            zones.append([p])
    out = []
    for zone in zones:
        prices = [p.price for p in zone]
        level = Level(float(np.mean(prices)), min(prices), max(prices), len(zone), max(p.index for p in zone))
        level.kind = "support" if level.price < price else "resistance"
        level.distance = level.price / price - 1
        out.append(level)
    return out


def nearest(
    found: Sequence[Level], price: float, gap: float, count: int = 3
) -> tuple[list[Level], list[Level]]:
    """(supports, resistances), closest first, leaving out zones the price is standing on."""
    below = sorted((x for x in found if x.price < price - gap), key=lambda x: -x.price)
    above = sorted((x for x in found if x.price > price + gap), key=lambda x: x.price)
    return below[:count], above[:count]


def breakout(b: Bars, atr: float, window: int = BREAKOUT_WINDOW) -> dict[str, Any]:
    """The last close against the extremes of the ``window`` bars before it."""
    top, bottom = float(b.high[-window - 1 : -1].max()), float(b.low[-window - 1 : -1].min())
    close = float(b.close[-1])
    label = "breakout_up" if close > top else "breakout_down" if close < bottom else "inside_range"
    beyond = close - top if close > top else bottom - close if close < bottom else 0.0
    return {
        "label": label,
        "range_high": top,
        "range_low": bottom,
        "beyond_atr": beyond / atr if atr > 0 else None,
        "window": window,
    }


def divergence(b: Bars, points: Sequence[Swing], rsi: np.ndarray, recent: int = 30) -> dict[str, Any]:
    """Price makes a new extreme while momentum does not: a classic, unreliable hint of tiring."""
    for kind, label, sign in (("low", "bullish_divergence", 1), ("high", "bearish_divergence", -1)):
        pair = [p for p in points if p.kind == kind][-2:]
        if len(pair) < 2 or len(b) - 1 - pair[1].index > recent or np.isnan(rsi[pair[0].index]):
            continue
        a, z = pair
        if sign * (z.price - a.price) < 0 and sign * (rsi[z.index] - rsi[a.index]) > 2:
            return {
                "label": label, "price_from": a.price, "price_to": z.price,
                "rsi_from": float(rsi[a.index]), "rsi_to": float(rsi[z.index]),
            }  # fmt: skip
    return {"label": "no_divergence"}


def statistics(close: np.ndarray, bars_per_year: float) -> dict[str, Any]:
    """Describes past returns. The interval shows how little the average return says."""
    r = np.diff(np.log(close))
    n, mean, sd = len(r), float(r.mean()), float(r.std(ddof=1))
    z = (r - mean) / r.std() if sd > 1e-15 else np.zeros(n)
    half = NormalDist().inv_cdf(0.975) * sd / math.sqrt(n)
    lag = float((z[1:] * z[:-1]).mean()) if sd > 1e-15 else 0.0
    return {
        "bars": n,
        "mean_return": mean,
        "mean_low": mean - half,
        "mean_high": mean + half,
        "volatility": sd,
        "annualised_volatility": sd * math.sqrt(bars_per_year),
        "skew": float((z**3).mean()),
        "excess_kurtosis": float((z**4).mean() - 3) if sd > 1e-15 else 0.0,
        "autocorrelation": lag,
        "autocorrelation_significant": abs(lag) > 1.96 / math.sqrt(n),
        "worst": float(math.expm1(r.min())),
        "best": float(math.expm1(r.max())),
    }


def relative_strength(close: Sequence[float], benchmark: Sequence[float]) -> dict[str, Any] | None:
    """Return minus the benchmark's return over the same, aligned bars."""
    if len(close) != len(benchmark) or len(close) < 61:
        return None
    a, b = np.asarray(close, dtype=float), np.asarray(benchmark, dtype=float)
    ra, rb = np.diff(np.log(a)), np.diff(np.log(b))
    flat = ra.std() < 1e-15 or rb.std() < 1e-15
    return {
        "excess_20": float(a[-1] / a[-21] - b[-1] / b[-21]),
        "excess_60": float(a[-1] / a[-61] - b[-1] / b[-61]),
        "correlation": None if flat else float(np.corrcoef(ra, rb)[0, 1]),
        "beta": None if flat else float(np.cov(ra, rb, ddof=1)[0, 1] / rb.var(ddof=1)),
        "bars": len(ra),
    }


@dataclass(frozen=True, slots=True)
class Evidence:
    """One condition. ``points`` runs from -1 (bearish) to 1 (bullish); it is multiplied by ``weight``."""

    code: str
    group: str
    tone: Tone
    points: float
    weight: int
    params: dict[str, float | str] = field(default_factory=dict)


def _tone(points: float) -> Tone:
    return "bullish" if points > 0 else "bearish" if points < 0 else "neutral"


def _last(x: np.ndarray) -> float | None:
    v = float(x[-1])
    return None if math.isnan(v) else v


def readings(b: Bars, *, has_range: bool, has_volume: bool) -> dict[str, float | None]:
    """The indicator values that the evidence and the interface use, on the last closed bar."""
    c = b.close
    low, _, high = ind.bollinger(c, 20, 2)
    _, _, histogram = ind.macd(c, 12, 26, 9)
    adx, plus, minus = ind.adx(b.high, b.low, c, 14)
    k, d = ind.stochastic(b.high, b.low, c, 14, 3, 3)
    _, direction = ind.supertrend(b.high, b.low, c, 10, 3)
    band = high - low
    previous = b.volume[-21:-1].mean() if has_volume else 0.0
    typical = 20 if len(c) > 40 else 10
    ob = ind.obv(c, b.volume)
    return {
        "close": float(c[-1]),
        "sma_20": _last(ind.sma(c, 20)),
        "sma_50": _last(ind.sma(c, 50)),
        "sma_200": _last(ind.sma(c, 200)),
        "ema_20": _last(ind.ema(c, 20)),
        "rsi_14": _last(ind.rsi(c, 14)),
        "macd_histogram": _last(histogram),
        "macd_histogram_previous": None if math.isnan(histogram[-2]) else float(histogram[-2]),
        "roc_20": _last(ind.roc(c, 20)),
        # On single daily prices the true range is the change from close to close.
        "atr_14": _last(ind.atr(b.high, b.low, c, 14)),
        "bollinger_position": float((c[-1] - low[-1]) / band[-1]) if band[-1] > 0 else None,
        "bollinger_width": float(band[-1] / c[-20:].mean()),
        "adx_14": _last(adx) if has_range else None,
        "plus_di": _last(plus) if has_range else None,
        "minus_di": _last(minus) if has_range else None,
        "stochastic_k": _last(k) if has_range else None,
        "stochastic_d": _last(d) if has_range else None,
        "supertrend": _last(direction) if has_range else None,
        "volume_ratio": float(b.volume[-1] / previous) if previous > 0 else None,
        # Share of the recent volume that flowed in the direction of the price change.
        "obv_flow": float((ob[-1] - ob[-1 - typical]) / b.volume[-typical:].sum())
        if has_volume and b.volume[-typical:].sum() > 0
        else None,
    }


def gather(
    b: Bars, r: dict[str, float | None], shape: dict[str, Any], out: dict[str, Any], turn: dict[str, Any]
) -> list[Evidence]:
    """The scoring framework. A condition that cannot be measured is left out, never counted as zero."""
    found: list[Evidence] = []

    def add(code: str, group: str, points: float, weight: int, **params: float | str) -> None:
        points = max(-1.0, min(1.0, points))
        found.append(Evidence(code, group, _tone(points), points, weight, params))

    close = float(b.close[-1])
    for name, weight in (("sma_50", 2), ("sma_200", 2)):
        if (value := r[name]) is not None:
            add(
                f"price_vs_{name}",
                "trend",
                1 if close > value else -1 if close < value else 0,
                weight,
                price=close,
                average=value,
            )
    fifty, long = r["sma_50"], r["sma_200"]
    if fifty is not None and long is not None:
        add(
            "averages_order",
            "trend",
            1 if fifty > long else -1 if fifty < long else 0,
            1,
            sma_50=fifty,
            sma_200=long,
        )
    adx, plus, minus = r["adx_14"], r["plus_di"], r["minus_di"]
    if adx is not None and plus is not None and minus is not None:
        # Direction only counts while the trend has strength; Wilder's own threshold is 25, 20 is where it starts.
        add(
            "directional_movement",
            "trend",
            (1 if plus > minus else -1) if adx >= 20 else 0,
            1,
            adx=adx,
            plus_di=plus,
            minus_di=minus,
        )
    label = shape["label"]
    if label != "undefined":
        add(
            "market_structure",
            "structure",
            {"higher_highs_higher_lows": 1, "lower_highs_lower_lows": -1}.get(label, 0),
            2,
            structure=label,
        )
    add("range_break", "structure", {"breakout_up": 1, "breakout_down": -1}.get(out["label"], 0), 2, state=out["label"], range_high=out["range_high"], range_low=out["range_low"])  # fmt: skip
    if (rsi := r["rsi_14"]) is not None:
        # Above 70 the push is strong but stretched, below 30 weak but stretched: both count half.
        points = 0.5 if rsi > 70 else 1.0 if rsi > 55 else -0.5 if rsi < 30 else -1.0 if rsi < 45 else 0.0
        add("rsi_level", "momentum", points, 1, rsi=rsi)
    if (h := r["macd_histogram"]) is not None:
        add("macd_histogram", "momentum", 1 if h > 0 else -1 if h < 0 else 0, 1, histogram=h)
    if turn["label"] != "no_divergence":
        add("divergence", "momentum", 1 if turn["label"].startswith("bullish") else -1, 1, kind=turn["label"])
    if (flow := r["obv_flow"]) is not None:
        add("volume_flow", "volume", 1 if flow > 0.1 else -1 if flow < -0.1 else 0, 1, flow=flow)
    return found


def score(evidence: Sequence[Evidence]) -> dict[str, Any]:
    """Weighted average of the points: -1 when every condition is bearish, 1 when every one is bullish."""
    total = sum(e.weight for e in evidence)
    value = sum(e.points * e.weight for e in evidence) / total if total else 0.0
    return {
        "value": round(value, 4),
        "label": "bullish" if value >= BIAS else "bearish" if value <= -BIAS else "neutral",
        "threshold": BIAS,
        "conditions": len(evidence),
        "bullish": sum(e.tone == "bullish" for e in evidence),
        "bearish": sum(e.tone == "bearish" for e in evidence),
        "neutral": sum(e.tone == "neutral" for e in evidence),
    }


def scenarios(
    evidence: Sequence[Evidence], supports: Sequence[Level], resistances: Sequence[Level]
) -> list[dict[str, Any]]:
    """What would have to happen, not what will. A price that was not measured stays empty."""

    def prices(found: Sequence[Level]) -> list[float]:
        return [x.price for x in found]

    def cites(tone: Tone) -> list[str]:
        return [e.code for e in evidence if e.tone == tone]

    up, down = prices(resistances), prices(supports)
    return [
        {"code": "bullish", "trigger": up[0] if up else None, "next_levels": up[1:], "invalidation": down[0] if down else None,
         "supported_by": cites("bullish"), "opposed_by": cites("bearish")},
        {"code": "bearish", "trigger": down[0] if down else None, "next_levels": down[1:], "invalidation": up[0] if up else None,
         "supported_by": cites("bearish"), "opposed_by": cites("bullish")},
        {"code": "neutral", "range_low": down[0] if down else None, "range_high": up[0] if up else None,
         "trigger": None, "next_levels": [], "invalidation": None, "supported_by": cites("neutral"), "opposed_by": []},
    ]  # fmt: skip


def percentile(history: np.ndarray) -> float | None:
    """Share of earlier values below the last one."""
    known = history[~np.isnan(history)]
    return float((known[:-1] < known[-1]).mean()) if len(known) > 50 else None


def risks(r: dict[str, float | None], atr_rank: float | None, stats: dict[str, Any], supports: Sequence[Level], resistances: Sequence[Level]) -> list[dict[str, Any]]:  # fmt: skip
    out: list[dict[str, Any]] = []
    if atr_rank is not None and atr_rank >= 0.8:
        out.append({"code": "volatility_high", "params": {"percentile": atr_rank}})
    if atr_rank is not None and atr_rank <= 0.2:
        out.append({"code": "volatility_low", "params": {"percentile": atr_rank}})
    if stats["excess_kurtosis"] > 3:
        out.append(
            {
                "code": "fat_tails",
                "params": {"worst": stats["worst"], "excess_kurtosis": stats["excess_kurtosis"]},
            }
        )
    if (rsi := r["rsi_14"]) is not None and (rsi > 70 or rsi < 30):
        out.append({"code": "stretched_up" if rsi > 70 else "stretched_down", "params": {"rsi": rsi}})
    if (ratio := r["volume_ratio"]) is not None and ratio < 0.5:
        out.append({"code": "thin_volume", "params": {"ratio": ratio}})
    if not supports:
        out.append({"code": "no_support_below", "params": {}})
    if not resistances:
        out.append({"code": "no_resistance_above", "params": {}})
    return out


def analyse(b: Bars, *, has_range: bool, has_volume: bool, bars_per_year: float) -> dict[str, Any] | None:
    """None when the history is too short to say anything."""
    if len(b) < MIN_BARS:
        return None
    r = readings(b, has_range=has_range, has_volume=has_volume)
    close, atr = float(b.close[-1]), r["atr_14"] or 0.0
    points = swings(b.high, b.low)
    shape = structure(points)
    found = levels(points, close, atr, len(b) - LEVEL_WINDOW)
    supports, resistances = nearest(found, close, atr * 0.25)
    out = breakout(b, atr)
    turn = divergence(b, points, ind.rsi(b.close, 14))
    evidence = gather(b, r, shape, out, turn)
    atr_rank = percentile(ind.atr(b.high, b.low, b.close, 14) / b.close)
    stats = statistics(b.close[-LEVEL_WINDOW - 1 :], bars_per_year)
    window = slice(-LEVEL_WINDOW, None)
    profile = (
        ind.volume_profile(b.high[window], b.low[window], b.volume[window])
        if has_volume and has_range
        else None
    )
    limitations = ["descriptive_not_predictive", "weights_are_conventions"]
    limitations += [] if has_volume else ["no_volume"]
    limitations += [] if has_range else ["single_daily_price"]
    limitations += [] if r["sma_200"] is not None else ["short_history"]
    return {
        "model_version": MODEL_VERSION,
        "bars": len(b),
        "readings": r,
        "structure": shape,
        "supports": supports,
        "resistances": resistances,
        "breakout": out,
        "reversal": turn,
        "volatility": {
            "atr": atr, "atr_fraction": atr / close, "percentile": atr_rank,
            "label": "unknown" if atr_rank is None else "high" if atr_rank >= 0.8 else "low" if atr_rank <= 0.2 else "normal",
        },
        "volume_profile": profile,
        "statistics": stats,
        "evidence": evidence,
        "score": score(evidence),
        "scenarios": scenarios(evidence, supports, resistances),
        "risks": risks(r, atr_rank, stats, supports, resistances),
        "limitations": limitations,
    }  # fmt: skip


def quick_score(b: Bars, *, has_range: bool, has_volume: bool) -> dict[str, Any] | None:
    """Score and readings alone, for the scanner and for other timeframes."""
    if len(b) < MIN_BARS:
        return None
    r = readings(b, has_range=has_range, has_volume=has_volume)
    points, out = swings(b.high, b.low), breakout(b, r["atr_14"] or 0.0)
    shape, turn = structure(points), divergence(b, points, ind.rsi(b.close, 14))
    return {
        "score": score(gather(b, r, shape, out, turn)),
        "readings": r,
        "structure": shape["label"],
        "breakout": out["label"],
        "reversal": turn["label"],
    }


def weekly(b: Bars) -> Bars:
    """Daily bars joined into ISO weeks. A week that is still running is dropped."""
    week = ((b.ts // 86400 + 3) // 7).astype(int)  # 1 January 1970 was a Thursday
    starts = np.flatnonzero(np.diff(week, prepend=week[0] - 1))
    ends = np.append(starts[1:], len(b))
    last_day = (b.ts[-1] // 86400 + 3) % 7
    if last_day < 6 and len(starts) > 1:  # keep only weeks that a later bar has closed
        starts, ends = starts[:-1], ends[:-1]
    pick = [slice(s, e) for s, e in zip(starts, ends, strict=True)]
    return Bars(
        b.ts[starts], b.open[starts], np.array([b.high[p].max() for p in pick]), np.array([b.low[p].min() for p in pick]),
        b.close[ends - 1], np.array([b.volume[p].sum() for p in pick]), 7 * 86400,
    )  # fmt: skip


def confirmation(rows: Sequence[dict[str, Any]]) -> str:
    """Whether the timeframes that could be measured point the same way."""
    labels = {r["score"]["label"] for r in rows if r["score"]}
    if len([r for r in rows if r["score"]]) < 2:
        return "not_enough_timeframes"
    return (
        "aligned"
        if len(labels) == 1
        else "conflicting"
        if {"bullish", "bearish"} <= labels
        else "partly_aligned"
    )
