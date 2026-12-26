"""Connects holdings with their price history for the statistics in ``analytics``."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from typing import Any

import numpy as np
from sqlalchemy.orm import Session

from backend.core.errors import AppError
from backend.modules.analysis.service import BENCHMARKS
from backend.modules.instruments.models import Instrument
from backend.modules.market_data.service import get_candles
from backend.modules.risk import analytics


def daily_closes(
    db: Session, instruments: Sequence[Instrument], days: int
) -> tuple[np.ndarray, list[str], dict[str, Any]]:
    """(closes on the days all of them share, symbols without history, window)"""
    series: list[dict[Any, float]] = []
    missing: list[str] = []
    for i in instruments:
        try:
            candles = get_candles(db, i, "1d", limit=days, closed_only=True).candles
        except AppError:
            candles = []
        if not candles:
            missing.append(i.symbol)
            continue
        series.append({c.ts: float(c.close) for c in candles})
    shared = sorted(set.intersection(*(set(s) for s in series))) if series and not missing else []
    window = {"from": shared[0] if shared else None, "to": shared[-1] if shared else None, "days": days}
    return np.array([[s[t] for s in series] for t in shared], dtype=float), missing, window


def benchmark_symbol(instruments: Sequence[Instrument], values: Sequence[Decimal]) -> str | None:
    """The usual yardstick of the asset class that holds the most value."""
    totals: dict[str, Decimal] = {}
    for i, v in zip(instruments, values, strict=True):
        totals[i.asset_class] = totals.get(i.asset_class, Decimal(0)) + abs(v)
    return BENCHMARKS.get(max(totals, key=lambda k: totals[k])) if totals else None


def analyse(
    db: Session, held: Sequence[tuple[Instrument, Decimal]], equity: Decimal | None, currency: str, complete: bool,
    days: int, benchmark: Instrument | None,
) -> dict[str, Any]:  # fmt: skip
    """Statistics of today's holdings over past prices, or the reason why there are none."""
    instruments = [i for i, _ in held]
    head: dict[str, Any] = {
        "currency": currency,
        "equity": equity,
        "required_days": analytics.MIN_RETURNS,
        "missing": [],
    }
    if not held:
        return head | {"status": "no_positions"}
    if not complete or equity is None:
        return head | {"status": "incomplete_valuation"}
    if equity <= 0:
        return head | {"status": "no_equity"}
    wanted = [*instruments, *([benchmark] if benchmark else [])]
    closes, missing, window = daily_closes(db, wanted, days)
    if benchmark and benchmark.symbol in missing and all(i.symbol != benchmark.symbol for i in instruments):
        benchmark, wanted = None, instruments
        closes, missing, window = daily_closes(db, wanted, days)
    if missing:
        return head | {"status": "missing_history", "missing": missing}
    weights = [float(v / equity) for _, v in held]
    around_the_clock = all(i.exchange.calendar == "24x7" for i in wanted)
    result = analytics.portfolio_statistics(
        weights, closes[:, : len(instruments)] if len(closes) else np.empty((0, 0)),
        closes[:, -1] if benchmark and len(closes) else None, 365.0 if around_the_clock else 252.0,
    )  # fmt: skip
    if result is None:
        return head | {
            "status": "insufficient_data",
            "window": window,
            "observations": max(len(closes) - 1, 0),
        }
    tail = [
        {
            "confidence": t.confidence, "horizon_days": t.horizon_days, "tail_observations": t.tail_observations,
            **{k: getattr(t, k) for k in ("historical_var", "historical_cvar", "parametric_var", "parametric_cvar")},
            **{f"{k}_amount": None if getattr(t, k) is None else equity * Decimal(repr(getattr(t, k)))
               for k in ("historical_var", "historical_cvar", "parametric_var", "parametric_cvar")},
        }
        for t in result["tail"]
    ]  # fmt: skip
    foreign = sorted({i.quote_currency for i in instruments if i.quote_currency != currency})
    rows = [
        {"symbol": i.symbol, "weight": w, "value": v, "risk_share": share, "annual_volatility": vol}
        for (i, v), w, share, vol in zip(
            held, weights, result["risk_share"], result["standalone_volatility"], strict=True
        )
    ]
    limitations = ["past_returns", "constant_weights", "square_root_of_time", "normal_distribution"]
    if foreign:
        limitations.append("currency_moves_ignored")
    return head | result | {
        "status": "ok", "window": window, "tail": tail, "holdings": rows, "foreign_currencies": foreign, "limitations": limitations,
        "benchmark": {"symbol": benchmark.symbol, **result["benchmark"]} if benchmark and result["benchmark"] else None,
    }  # fmt: skip
