from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from backend.adapters.base import TIMEFRAMES
from backend.core.clock import utcnow
from backend.core.errors import AppError, ValidationError
from backend.core.money import jsonable
from backend.modules.backtesting import engine
from backend.modules.backtesting.models import BacktestMetric, BacktestResult, BacktestRun
from backend.modules.backtesting.sandbox import run_code
from backend.modules.market_data import calendars
from backend.modules.market_data.service import MAX_BARS, bars_dict, get_candles
from backend.modules.notifications.service import notify
from backend.modules.strategies.models import StrategyVersion
from backend.modules.strategies.rules import RuleDefinition, rule_targets

log = logging.getLogger(__name__)
MIN_BARS = 60


def compute_targets(
    version: StrategyVersion, bars: engine.Bars, runs: list[dict[str, float]]
) -> list[list[int | None]]:
    if version.kind == "python":
        assert version.code is not None
        return run_code(version.code, bars, runs)
    definition = RuleDefinition.model_validate(version.definition)
    return [rule_targets(definition, params, bars) for params in runs]


def execute(db: Session, run_id: uuid.UUID) -> None:
    """Worker job. A user error (bad code, no data) is stored on the run; it is not retried."""
    run = db.get(BacktestRun, run_id)
    if run is None or run.status not in ("queued", "running"):
        return
    run.status = "running"
    db.commit()
    try:
        _execute(db, run)
        run.status = "succeeded"
    except AppError as exc:
        db.rollback()
        run = db.get_one(BacktestRun, run_id)
        run.status, run.error = "failed", exc.to_dict()
    run.finished_at = utcnow()
    notify(
        db, run.user_id, f"backtest_{run.status}", severity="success" if run.status == "succeeded" else "warning",
        dedupe=f"backtest:{run.id}", run_id=run.id, symbol=run.instrument.symbol,
    )  # fmt: skip
    db.commit()


def _execute(db: Session, run: BacktestRun) -> None:
    series = get_candles(
        db,
        run.instrument,
        run.timeframe,
        start=run.range_start,
        end=run.range_end,
        limit=MAX_BARS,
        closed_only=True,
    )
    candles = [c for c in series.candles if c.ts >= run.range_start]
    if len(candles) < MIN_BARS:
        raise ValidationError(
            "not_enough_data", "not enough history for this range", required=MIN_BARS, available=len(candles)
        )
    bars = bars_dict(candles)
    calendar = run.instrument.exchange.calendar
    cfg = engine.SimConfig(
        **run.config, bars_per_year=calendars.bars_per_year(calendar, TIMEFRAMES[run.timeframe])
    )
    parameters = [
        {
            "name": p.name,
            "default": p.default,
            "min": p.min,
            "max": p.max,
            "step": p.step,
            "integer": p.integer,
        }
        for p in run.version.parameters
    ]
    grid = engine.parameter_grid(parameters)
    nearby = engine.neighbours(parameters)
    targets = compute_targets(run.version, bars, [*grid, *(p for _, p in nearby)])
    base = engine.simulate(bars, targets[0], cfg)
    full = engine.metrics(base, bars, cfg)
    extra = engine.diagnostics(
        bars, parameters, grid, targets[: len(grid)], nearby, targets[len(grid) :], cfg
    )
    for segment, values in (
        ("full", full),
        ("in_sample", extra.pop("in_sample")),
        ("out_of_sample", extra.pop("out_of_sample")),
    ):
        run.metrics += [
            BacktestMetric(segment=segment, name=k, value=float(v) if v is not None else None)
            for k, v in values.items()
        ]
    if series.freshness == "stale" and utcnow() - run.range_end < timedelta(days=2):
        extra["flags"].append({"code": "stale_data", "severity": "medium", "value": None, "threshold": None})
    if series.missing_bars:
        extra["flags"].append(
            {"code": "missing_bars", "severity": "medium", "value": series.missing_bars, "threshold": 0}
        )
    if series.price_kind == "reference":
        extra["flags"].append(
            {"code": "reference_prices", "severity": "high", "value": None, "threshold": None}
        )
    # Thin long curves for storage; the last point is always kept.
    step = max(len(base.equity) // 1000, 1)
    first = bars["close"][0]
    under = engine.underwater(base.equity, cfg.initial_capital)
    extra["monthly_returns"] = engine.monthly_returns(base.equity, bars["ts"], cfg.initial_capital)
    curve = [
        [
            bars["ts"][i],
            round(base.equity[i], 6),
            round(cfg.initial_capital * bars["close"][i] / first, 6),
            round(under[i], 6),
        ]
        for i in range(len(base.equity))
        if i % step == 0 or i == len(base.equity) - 1
    ]
    db.add(
        BacktestResult(
            run_id=run.id,
            equity=curve,
            trades=engine.trade_dicts(base.trades[:2000], bars["ts"]),
            diagnostics=extra,
        )
    )
    run.data_info = jsonable(
        {
            "source": series.source, "bars": len(candles), "first": candles[0].ts, "last": candles[-1].ts,
            "missing_bars": series.missing_bars, "price_kind": series.price_kind, "fetched_at": series.fetched_at,
        }
    )  # fmt: skip


def default_range(timeframe: str, bars: int = 1000) -> tuple[datetime, datetime]:
    end = utcnow()
    return end - timedelta(seconds=TIMEFRAMES[timeframe] * bars), end


def check_range(timeframe: str, start: datetime, end: datetime) -> None:
    if start >= end or start < datetime(2009, 1, 1, tzinfo=UTC):
        raise ValidationError("invalid_range", "the start must be before the end", field="range_start")
    bars = (end - start).total_seconds() / TIMEFRAMES[timeframe]
    if bars > MAX_BARS:
        raise ValidationError(
            "range_too_large", "the range has too many bars", field="range_start", max_bars=MAX_BARS
        )


def grouped_metrics(run: BacktestRun) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for m in run.metrics:
        out.setdefault(m.segment, {})[m.name] = m.value
    return out
