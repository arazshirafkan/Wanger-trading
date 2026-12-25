"""Trading statistics. Each metric is a value or an explicit reason why there is none."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import partial
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np

from backend.core.money import ZERO
from backend.modules.risk.domain import max_drawdown

MIN_TRADES = 5
MIN_RATIO_TRADES = 20
MIN_DAYS = 30
DAYS_PER_YEAR = 365


@dataclass(frozen=True, slots=True)
class ClosedTrade:
    id: str
    net_pnl: Decimal
    closed_at: datetime
    opened_at: datetime
    r_multiple: Decimal | None = None
    mae_r: Decimal | None = None
    mfe_r: Decimal | None = None
    fees: Decimal = ZERO
    dimensions: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Metric:
    value: Decimal | float | None
    n: int
    reason: str | None = None


def _need(n: int, minimum: int, compute: Callable[[], Decimal | float | None]) -> Metric:
    if n < minimum:
        return Metric(None, n, "insufficient_sample")
    value = compute()
    return Metric(value, n, None if value is not None else "undefined")


def _mean(values: Sequence[Decimal]) -> Decimal | None:
    return sum(values, ZERO) / len(values) if values else None


def wilson_interval(wins: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    """95% Wilson score interval for a win rate."""
    if n == 0:
        return None
    p = wins / n
    denominator = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denominator
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denominator
    return max(centre - half, 0.0), min(centre + half, 1.0)


def equity_curve(trades: Sequence[ClosedTrade], initial: Decimal) -> list[tuple[datetime, Decimal]]:
    points, equity = [], initial
    for t in sorted(trades, key=lambda x: (x.closed_at, x.id)):
        equity += t.net_pnl
        points.append((t.closed_at, equity))
    return points


def daily_returns(trades: Sequence[ClosedTrade], initial: Decimal, tz: ZoneInfo) -> list[float] | None:
    """Realised P&L per calendar day over that day's opening equity, zero-filled. None if equity hits zero."""
    by_day: dict[date, Decimal] = {}
    for t in trades:
        day = t.closed_at.astimezone(tz).date()
        by_day[day] = by_day.get(day, ZERO) + t.net_pnl
    if not by_day:
        return []
    out, equity, day = [], initial, min(by_day)
    while day <= max(by_day):
        if equity <= 0:
            return None
        pnl = by_day.get(day, ZERO)
        out.append(float(pnl / equity))
        equity += pnl
        day += timedelta(days=1)
    return out


def sharpe(returns: Sequence[float], periods: float) -> float | None:
    if len(returns) < 2:
        return None
    a = np.asarray(returns)
    sd = a.std(ddof=1)
    return float(a.mean() / sd * math.sqrt(periods)) if sd > 1e-15 else None


def sortino(returns: Sequence[float], periods: float) -> float | None:
    """Downside deviation uses every observation, with gains counted as zero."""
    if len(returns) < 2:
        return None
    a = np.asarray(returns)
    downside = math.sqrt(float(np.mean(np.minimum(a, 0) ** 2)))
    return float(a.mean() / downside * math.sqrt(periods)) if downside > 1e-15 else None


def summarise(trades: Sequence[ClosedTrade], initial: Decimal | None, tz: ZoneInfo) -> dict[str, Any]:
    n = len(trades)
    wins = [t.net_pnl for t in trades if t.net_pnl > 0]
    losses = [t.net_pnl for t in trades if t.net_pnl < 0]
    rs = [t.r_multiple for t in trades if t.r_multiple is not None]
    maes = [t.mae_r for t in trades if t.mae_r is not None]
    mfes = [t.mfe_r for t in trades if t.mfe_r is not None]
    net = sum((t.net_pnl for t in trades), ZERO)
    gross_loss = -sum(losses, ZERO)
    metrics: dict[str, Metric] = {
        "net_pnl": Metric(net, n),
        "fees": Metric(sum((t.fees for t in trades), ZERO), n),
        "win_rate": _need(n, MIN_TRADES, lambda: Decimal(len(wins)) / n),
        "loss_rate": _need(n, MIN_TRADES, lambda: Decimal(len(losses)) / n),
        "average_win": _need(len(wins), 1, lambda: _mean(wins)),
        "average_loss": _need(len(losses), 1, lambda: _mean(losses)),
        "expectancy": _need(n, MIN_TRADES, lambda: net / n),
        "profit_factor": _need(
            n, MIN_RATIO_TRADES, lambda: sum(wins, ZERO) / gross_loss if gross_loss > 0 else None
        ),
        "average_r": _need(len(rs), MIN_TRADES, lambda: _mean(rs)),
        "average_mae_r": _need(len(maes), MIN_TRADES, lambda: _mean(maes)),
        "average_mfe_r": _need(len(mfes), MIN_TRADES, lambda: _mean(mfes)),
    }
    curve: list[tuple[datetime, Decimal]] = []
    if initial is None or initial <= 0:
        for key in ("max_drawdown", "max_drawdown_pct", "recovery_factor", "sharpe", "sortino"):
            metrics[key] = Metric(None, n, "starting_equity_missing")
    else:
        curve = equity_curve(trades, initial)
        dd = max_drawdown([initial, *(e for _, e in curve)])
        metrics["max_drawdown"] = Metric(dd.amount, n)
        metrics["max_drawdown_pct"] = Metric(dd.fraction, n)
        metrics["recovery_factor"] = _need(
            n, MIN_RATIO_TRADES, lambda: net / dd.amount if dd.amount > 0 else None
        )
        returns = daily_returns(trades, initial, tz)
        for key, fn in (("sharpe", sharpe), ("sortino", sortino)):
            if returns is None:
                metrics[key] = Metric(None, n, "equity_exhausted")
            elif n < MIN_RATIO_TRADES:
                metrics[key] = Metric(None, n, "insufficient_sample")
            else:
                metrics[key] = _need(len(returns), MIN_DAYS, partial(fn, returns, DAYS_PER_YEAR))
    ordered = sorted(t.closed_at for t in trades)
    return {
        "sample_size": n,
        "wins": len(wins),
        "losses": len(losses),
        "breakeven": n - len(wins) - len(losses),
        "date_from": ordered[0] if ordered else None,
        "date_to": ordered[-1] if ordered else None,
        "win_rate_ci": wilson_interval(len(wins), n) if n >= MIN_TRADES else None,
        "metrics": metrics,
        "equity_curve": curve,
    }


def group_by(trades: Sequence[ClosedTrade], dimension: str) -> list[dict[str, Any]]:
    groups: dict[str, list[ClosedTrade]] = {}
    for t in trades:
        groups.setdefault(t.dimensions.get(dimension, "unspecified"), []).append(t)
    rows = []
    for key, items in groups.items():
        wins = sum(t.net_pnl > 0 for t in items)
        rs = [t.r_multiple for t in items if t.r_multiple is not None]
        enough = len(items) >= MIN_TRADES
        rows.append(
            {
                "key": key,
                "n": len(items),
                "net_pnl": sum((t.net_pnl for t in items), ZERO),
                "win_rate": Decimal(wins) / len(items) if enough else None,
                "win_rate_ci": wilson_interval(wins, len(items)) if enough else None,
                "expectancy": sum((t.net_pnl for t in items), ZERO) / len(items) if enough else None,
                "average_r": _mean(rs) if len(rs) >= MIN_TRADES else None,
            }
        )
    return sorted(rows, key=lambda r: (-r["n"], r["key"]))


_SESSIONS = (
    ("asia", "Asia/Tokyo", 9, 18),
    ("london", "Europe/London", 8, 16),
    ("new_york", "America/New_York", 8, 17),
)


def trading_session(moment: datetime) -> str:
    """Major session by local (DST-aware) business hours. Overlap London/New York is its own label."""
    active = [
        name for name, tz, start, end in _SESSIONS if start <= moment.astimezone(ZoneInfo(tz)).hour < end
    ]
    if "london" in active and "new_york" in active:
        return "london_new_york"
    return active[-1] if active else "off_hours"


def excursions(
    direction: str, entry: Decimal, stop: Decimal | None, highs: Sequence[Decimal], lows: Sequence[Decimal]
) -> tuple[Decimal, Decimal, Decimal | None, Decimal | None]:
    """(MAE, MFE) in price units and in R. MAE and MFE are non-negative distances from entry."""
    high, low = max(highs), min(lows)
    if direction == "long":
        mae, mfe = max(entry - low, ZERO), max(high - entry, ZERO)
    else:
        mae, mfe = max(high - entry, ZERO), max(entry - low, ZERO)
    risk = abs(entry - stop) if stop is not None else ZERO
    return mae, mfe, (mae / risk if risk > 0 else None), (mfe / risk if risk > 0 else None)
