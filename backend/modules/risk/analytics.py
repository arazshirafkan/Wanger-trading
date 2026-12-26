"""Statistical risk of a set of holdings, margin arithmetic and volatility-based sizing. Pure functions.

Money that a user could act on stays Decimal; statistics of past returns are floats. Every estimate here describes
past returns applied to today's holdings, not what will happen.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from statistics import NormalDist
from typing import Any

import numpy as np

from backend.core.errors import ValidationError
from backend.core.money import ONE, floor_to_step, require_positive
from backend.modules.risk.domain import Direction, sign

MIN_RETURNS = 60
NORMAL = NormalDist()


@dataclass(frozen=True, slots=True)
class TailRisk:
    """Losses as positive fractions of the value the weights refer to."""

    confidence: float
    horizon_days: int
    historical_var: float | None
    historical_cvar: float | None
    parametric_var: float
    parametric_cvar: float
    tail_observations: int


def tail_risk(returns: np.ndarray, confidence: float, horizon: int = 1) -> TailRisk:
    """Historical figures need at least five observations in the tail; otherwise they are None.

    Historical VaR is the loss that was exceeded on fewer than ``1 - confidence`` of the days, CVaR the mean of the days
    at or beyond it. The parametric figures assume a normal distribution with zero mean. A horizon beyond one
    day scales with the square root of time, which assumes independent days.
    """
    if not 0.5 < confidence < 1:
        raise ValidationError("must_be_fraction", "confidence must be between 0.5 and 1", field="confidence")
    if horizon < 1:
        raise ValidationError("must_be_positive", "horizon must be at least one day", field="horizon")
    losses = np.sort(-returns)[::-1]
    # Guarded against 0.05 * 100 = 5.000000000000004
    tail = math.floor((1 - confidence) * len(losses) + 1e-9)
    scale = math.sqrt(horizon)
    z = NORMAL.inv_cdf(confidence)
    sigma = float(returns.std(ddof=1))
    enough = tail >= 5
    return TailRisk(
        confidence=confidence, horizon_days=horizon,
        historical_var=max(float(losses[tail - 1]), 0.0) * scale if enough else None,
        historical_cvar=max(float(losses[:tail].mean()), 0.0) * scale if enough else None,
        parametric_var=z * sigma * scale, parametric_cvar=NORMAL.pdf(z) / (1 - confidence) * sigma * scale,
        tail_observations=tail,
    )  # fmt: skip


def drawdown(values: np.ndarray) -> tuple[float, float, int, int]:
    """(deepest fall, current fall, index of the peak, index of the trough) as fractions of the running peak."""
    peaks = np.maximum.accumulate(values)
    falls = 1 - values / peaks
    trough = int(falls.argmax())
    return float(falls[trough]), float(falls[-1]), int(values[: trough + 1].argmax()), trough


def portfolio_statistics(
    weights: Sequence[float], closes: np.ndarray, benchmark: np.ndarray | None = None, periods: float = 365.0
) -> dict[str, Any] | None:
    """``closes`` has one row per shared day and one column per holding; ``weights`` are signed shares of equity.

    Weights are held constant over the window, as if rebalanced every day.
    """
    if len(closes) < MIN_RETURNS + 1 or not len(weights):
        return None
    w = np.asarray(weights, dtype=float)
    r = closes[1:] / closes[:-1] - 1
    cov = np.atleast_2d(np.cov(r, rowvar=False, ddof=1))
    p = r @ w
    variance = float(w @ cov @ w)
    sigma = math.sqrt(max(variance, 0.0))
    alone = np.sqrt(np.diag(cov))
    share = w * (cov @ w) / variance if variance > 1e-18 else np.zeros(len(w))
    weighted = float(np.abs(w) @ alone)
    with np.errstate(invalid="ignore", divide="ignore"):
        corr = cov / np.outer(alone, alone)
    pairs = corr[np.triu_indices(len(w), 1)]
    pairs = pairs[np.isfinite(pairs)]
    deepest, current, _, _ = drawdown(np.concatenate([[1.0], np.cumprod(1 + p)]))
    out: dict[str, Any] = {
        "observations": len(p),
        "daily_volatility": sigma,
        "annual_volatility": sigma * math.sqrt(periods),
        "tail": [tail_risk(p, c, h) for c in (0.95, 0.99) for h in (1, 10)],
        "worst_day": float(p.min()),
        "best_day": float(p.max()),
        "max_drawdown": deepest,
        "current_drawdown": current,
        "average_correlation": float(pairs.mean()) if len(pairs) else None,
        # How much volatility the mix removes compared with holding everything in lockstep.
        "diversification_ratio": weighted / sigma if sigma > 1e-12 else None,
        "risk_share": [float(x) for x in share],
        "standalone_volatility": [float(x) * math.sqrt(periods) for x in alone],
        "benchmark": None,
    }
    if benchmark is not None and len(benchmark) == len(closes):
        b = benchmark[1:] / benchmark[:-1] - 1
        spread = p - b
        flat = b.std() < 1e-15 or p.std() < 1e-15
        out["benchmark"] = {
            "beta": None if flat else float(np.cov(p, b, ddof=1)[0, 1] / b.var(ddof=1)),
            "correlation": None if flat else float(np.corrcoef(p, b)[0, 1]),
            "tracking_error": float(spread.std(ddof=1)) * math.sqrt(periods),
            "return": float(np.prod(1 + b) - 1),
            "portfolio_return": float(np.prod(1 + p) - 1),
        }
    return out


@dataclass(frozen=True, slots=True)
class Margin:
    initial_margin: Decimal
    maintenance_margin: Decimal
    liquidation_price: Decimal | None
    distance: Decimal | None
    stop_before_liquidation: bool | None


def margin(
    direction: Direction, entry: Decimal, notional: Decimal, leverage: Decimal, maintenance_rate: Decimal, stop: Decimal | None = None
) -> Margin:  # fmt: skip
    """Isolated margin without funding or fees: liquidation where margin + P&L equals the maintenance margin.

    Long: P = E (1 - 1/L) / (1 - m). Short: P = E (1 + 1/L) / (1 + m). Real venues use tiers and their own
    formulas, so this is an estimate. An unleveraged long cannot be liquidated.
    """
    require_positive("entry_price", entry)
    require_positive("notional", notional)
    if not leverage.is_finite() or leverage < 1:
        raise ValidationError("leverage_range", "leverage must be at least 1", field="leverage")
    if not 0 <= maintenance_rate < 1:
        raise ValidationError(
            "must_be_fraction", "the maintenance rate must be below 1", field="maintenance_rate"
        )
    if maintenance_rate >= ONE / leverage:
        raise ValidationError(
            "leverage_range", "at this leverage the position would be liquidated at once", field="leverage",
            max_leverage=str((ONE / maintenance_rate).quantize(Decimal("0.01"))),
        )  # fmt: skip
    s = sign(direction)
    price = entry * (1 - s / leverage) / (1 - s * maintenance_rate)
    liquidation = price if price > 0 else None
    return Margin(
        initial_margin=notional / leverage,
        maintenance_margin=notional * maintenance_rate,
        liquidation_price=liquidation,
        distance=abs(liquidation / entry - 1) if liquidation is not None else None,
        stop_before_liquidation=(stop - liquidation) * s > 0
        if stop is not None and liquidation is not None
        else None,
    )


def atr_stop(direction: Direction, entry: Decimal, atr: Decimal, multiple: Decimal, tick: Decimal) -> Decimal:
    """Entry minus (long) or plus (short) ``multiple`` average true ranges, rounded away from the entry."""
    require_positive("atr", atr)
    require_positive("multiple", multiple)
    s = sign(direction)
    raw = entry - s * atr * multiple
    if raw <= 0:
        raise ValidationError(
            "stop_not_positive", "this distance puts the stop at or below zero", field="multiple"
        )
    down = floor_to_step(raw, tick)
    stop = down if s > 0 or down == raw else down + tick
    return require_positive("stop_loss", stop)


def volatility_target_notional(equity: Decimal, target: Decimal, annual_volatility: Decimal) -> Decimal:
    """Position value whose own yearly volatility equals ``target`` of equity."""
    require_positive("equity", equity)
    require_positive("target", target)
    require_positive("volatility", annual_volatility)
    return equity * target / annual_volatility


def target_weights(method: str, volatilities: Sequence[float], invested: float) -> list[float]:
    """Long-only weights that add up to ``invested``."""
    if not volatilities:
        return []
    if method == "equal":
        return [invested / len(volatilities)] * len(volatilities)
    if any(not v > 0 for v in volatilities):
        raise ValidationError("flat_prices", "a holding without price changes has no volatility to weigh by")
    inverse = [1 / v for v in volatilities]
    return [invested * x / sum(inverse) for x in inverse]
