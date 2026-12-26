"""Transparent statistical market-regime classification (descriptive, never a forecast)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from statistics import NormalDist
from typing import Any

import numpy as np

MODEL_VERSION = "regime-stat-1.0"
TREND_WINDOW = 50
VOL_WINDOW = 20
MIN_BARS = 150
_NORMAL = NormalDist()

THRESHOLDS = {
    "trend_t": 6.0,
    "trend_efficiency": 0.25,
    "vol_high_pct": 0.8,
    "vol_low_pct": 0.2,
    "liquidity_z": 2.0,
    "correlation_p": 0.01,
}


def _trend(closes: np.ndarray) -> dict[str, Any]:
    """OLS slope of log price (t-stat widened for autocorrelated residuals) and Kaufman efficiency."""
    y = np.log(closes[-TREND_WINDOW:])
    x = np.arange(len(y), dtype=float)
    x -= x.mean()
    slope = float((x * y).sum() / (x * x).sum())
    residual = y - y.mean() - slope * x
    sse = float((residual**2).sum())
    se = math.sqrt(sse / (len(y) - 2) / float((x * x).sum()))
    if se > 1e-15:
        rho = float((residual[1:] * residual[:-1]).sum() / sse)
        rho = min(max(rho, 0.0), 0.95)
        se *= math.sqrt((1 + rho) / (1 - rho))
    t = slope / se if se > 1e-15 else (0.0 if abs(slope) < 1e-15 else math.copysign(99.0, slope))
    path = float(np.abs(np.diff(y)).sum())
    efficiency = abs(float(y[-1] - y[0])) / path if path > 0 else 0.0
    strength = min(abs(t) / THRESHOLDS["trend_t"], efficiency / THRESHOLDS["trend_efficiency"])
    trending = strength >= 1
    return {
        "label": ("trending_up" if slope > 0 else "trending_down") if trending else "ranging",
        # 0.5 on the decision boundary, rising as both tests move away from it.
        "confidence": round(1 - 0.5 / strength if trending else 1 - 0.5 * strength, 3),
        "evidence": {"slope_per_bar": slope, "t_stat": round(t, 3), "efficiency_ratio": round(efficiency, 4)},
    }


def _volatility(closes: np.ndarray) -> dict[str, Any]:
    returns = np.diff(np.log(closes))
    windows = np.lib.stride_tricks.sliding_window_view(returns, VOL_WINDOW).std(axis=1, ddof=1)
    current = float(windows[-1])
    rank = float((windows[:-1] < current).mean())
    high, low = THRESHOLDS["vol_high_pct"], THRESHOLDS["vol_low_pct"]
    label = "high_volatility" if rank >= high else "low_volatility" if rank <= low else "normal_volatility"
    distance = min(abs(rank - high), abs(rank - low)) / 0.3
    return {
        "label": label,
        "confidence": round(0.5 + 0.5 * min(distance, 1.0), 3),
        "evidence": {
            "bar_volatility": current,
            "percentile": round(rank, 4),
            "history_windows": len(windows) - 1,
        },
    }


def _liquidity(volumes: np.ndarray | None) -> dict[str, Any] | None:
    if volumes is None or (volumes[-MIN_BARS:] <= 0).any():
        return None
    logs = np.log(volumes[-MIN_BARS:])
    recent, prior = logs[-10:], logs[:-10]
    sd = prior.std(ddof=1)
    if sd < 1e-12:
        return None
    z = float((recent.mean() - prior.mean()) / (sd / math.sqrt(10)))
    limit = THRESHOLDS["liquidity_z"]
    label = "liquidity_rising" if z >= limit else "liquidity_falling" if z <= -limit else "liquidity_stable"
    return {
        "label": label,
        "confidence": round(min(0.5 + 0.25 * abs(abs(z) - limit), 0.99), 3),
        "evidence": {
            "z_score": round(z, 3),
            "volume_ratio": round(math.exp(float(recent.mean() - prior.mean())), 4),
        },
    }


def correlation_shift(a: Sequence[float], b: Sequence[float], recent: int = 30) -> dict[str, Any] | None:
    """Fisher z-test: correlation of the last ``recent`` returns against the preceding returns."""
    ra, rb = np.diff(np.log(a)), np.diff(np.log(b))
    if len(ra) != len(rb) or len(ra) < recent * 3:
        return None
    pairs = [(ra[:-recent], rb[:-recent]), (ra[-recent:], rb[-recent:])]
    if any(x.std() < 1e-15 or y.std() < 1e-15 for x, y in pairs):
        return None
    before, now = (min(max(float(np.corrcoef(x, y)[0, 1]), -0.9999), 0.9999) for x, y in pairs)
    se = math.sqrt(1 / (len(ra) - recent - 3) + 1 / (recent - 3))
    z = (math.atanh(now) - math.atanh(before)) / se
    p = 2 * (1 - _NORMAL.cdf(abs(z)))
    return {
        "label": "correlation_shift" if p < THRESHOLDS["correlation_p"] else "correlation_stable",
        "confidence": round(1 - p, 3) if p < THRESHOLDS["correlation_p"] else round(max(p, 0.5), 3),
        "evidence": {
            "before": round(before, 4),
            "recent": round(now, 4),
            "p_value": round(p, 5),
            "recent_bars": recent,
        },
    }


def classify(
    closes: Sequence[float], volumes: Sequence[float] | None = None, benchmark: Sequence[float] | None = None
) -> dict[str, Any] | None:
    """None when there is not enough history. ``benchmark`` must be aligned with ``closes``."""
    if len(closes) < MIN_BARS:
        return None
    c = np.asarray(closes, dtype=float)
    limitations = ["descriptive_not_predictive", "thresholds_are_conventions"]
    liquidity = _liquidity(np.asarray(volumes, dtype=float) if volumes is not None else None)
    if liquidity is None:
        limitations.append("no_volume")
    correlation = correlation_shift(closes, benchmark) if benchmark is not None else None
    if correlation is None:
        limitations.append("no_benchmark")
    return {
        "model_version": MODEL_VERSION,
        "trend": _trend(c),
        "volatility": _volatility(c),
        "liquidity": liquidity,
        "correlation": correlation,
        "thresholds": THRESHOLDS,
        "bars": len(closes),
        "limitations": limitations,
    }


def history(closes: Sequence[float], step: int = 5, points: int = 60) -> list[dict[str, Any]]:
    """Past classifications, each computed only from data available at that bar."""
    out = []
    for end in range(len(closes), MIN_BARS - 1, -step):
        c = np.asarray(closes[:end], dtype=float)
        out.append({"index": end - 1, "trend": _trend(c)["label"], "volatility": _volatility(c)["label"]})
        if len(out) >= points:
            break
    return out[::-1]
