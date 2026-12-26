from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query
from pydantic import Field
from sqlalchemy import select

from backend.api.deps import CurrentUser, Db
from backend.core.errors import NotFoundError, ValidationError
from backend.core.platform_models import enqueue
from backend.core.schemas import In, Ok, Out, UtcDatetime
from backend.modules.backtesting import service
from backend.modules.backtesting.models import BacktestResult, BacktestRun
from backend.modules.entitlements.service import consume
from backend.modules.instruments.service import get_instrument
from backend.modules.market_data.router import Timeframe
from backend.modules.market_data.service import provider_for
from backend.modules.strategies.models import Strategy
from backend.modules.strategies.service import get_version

router = APIRouter(prefix="/backtests", tags=["backtesting"])


class ConfigIn(In):
    initial_capital: float = Field(default=10_000, gt=0, le=1e12)
    fee_rate: float = Field(default=0.001, ge=0, le=0.05)
    slippage_rate: float = Field(default=0.0005, ge=0, le=0.05)
    allocation: float = Field(default=1.0, gt=0, le=1)
    stop_loss: float | None = Field(default=None, gt=0, lt=1)
    take_profit: float | None = Field(default=None, gt=0, le=10)
    allow_short: bool = True


class BacktestIn(In):
    version_id: uuid.UUID
    instrument_id: uuid.UUID
    timeframe: Timeframe = "1d"
    range_start: UtcDatetime | None = None
    range_end: UtcDatetime | None = None
    config: ConfigIn = ConfigIn()


class RunOut(Out):
    id: uuid.UUID
    created_at: datetime
    finished_at: datetime | None
    version_id: uuid.UUID
    version_number: int
    strategy_id: uuid.UUID
    instrument_id: uuid.UUID
    symbol: str
    timeframe: str
    range_start: datetime
    range_end: datetime
    config: dict[str, Any]
    status: str
    error: dict[str, Any] | None
    data_info: dict[str, Any]
    metrics: dict[str, dict[str, float | None]]

    @classmethod
    def of(cls, r: BacktestRun) -> RunOut:
        special = {"version_number", "strategy_id", "symbol", "metrics"}
        return cls(
            **{n: getattr(r, n) for n in cls.model_fields if n not in special}, version_number=r.version.number,
            strategy_id=r.version.strategy_id, symbol=r.instrument.symbol, metrics=service.grouped_metrics(r),
        )  # fmt: skip


class RunDetail(RunOut):
    equity: list[list[float]]
    trades: list[dict[str, Any]]
    diagnostics: dict[str, Any]


@router.post("", status_code=202)
def create_backtest(body: BacktestIn, user: CurrentUser, db: Db) -> RunOut:
    version = get_version(db, user.id, body.version_id)
    instrument = get_instrument(db, user.id, body.instrument_id)
    provider_for(instrument)
    default_start, default_end = service.default_range(body.timeframe)
    end = body.range_end or default_end
    start = body.range_start or default_start
    service.check_range(body.timeframe, start, end)
    consume(db, user.id, "backtests_per_day")
    run = BacktestRun(
        user_id=user.id, version_id=version.id, version=version, instrument_id=instrument.id, instrument=instrument,
        timeframe=body.timeframe, range_start=start, range_end=end, config=body.config.model_dump(), status="queued", metrics=[],
    )  # fmt: skip
    db.add(run)
    db.flush()
    enqueue(db, "backtest", run_id=run.id)
    db.refresh(run)
    return RunOut.of(run)


def _run(db: Db, user_id: uuid.UUID, run_id: uuid.UUID) -> BacktestRun:
    row = db.scalar(select(BacktestRun).where(BacktestRun.id == run_id, BacktestRun.user_id == user_id))
    if row is None:
        raise NotFoundError("backtest")
    return row


@router.get("")
def list_backtests(user: CurrentUser, db: Db, strategy_id: uuid.UUID | None = None) -> list[RunOut]:
    query = select(BacktestRun).where(BacktestRun.user_id == user.id)
    if strategy_id:
        query = query.where(BacktestRun.version.has(strategy_id=strategy_id))
    return [RunOut.of(r) for r in db.scalars(query.order_by(BacktestRun.created_at.desc()).limit(100))]


@router.get("/compare")
def compare_backtests(
    user: CurrentUser, db: Db, ids: Annotated[list[uuid.UUID], Query(min_length=2, max_length=6)]
) -> dict[str, Any]:
    """Finished runs side by side. ``differences`` names what else differs besides the strategy."""
    runs = [_run(db, user.id, i) for i in dict.fromkeys(ids)]
    if len(runs) < 2 or any(r.status != "succeeded" for r in runs):
        raise ValidationError("not_comparable", "choose at least two finished runs", field="ids")
    first, found = runs[0], []
    for name in ("instrument_id", "timeframe"):
        if any(getattr(r, name) != getattr(first, name) for r in runs):
            found.append(name)
    if any(
        (r.data_info.get("first"), r.data_info.get("last"))
        != (first.data_info.get("first"), first.data_info.get("last"))
        for r in runs
    ):
        found.append("period")
    found += [k for k in first.config if any(r.config.get(k) != first.config[k] for r in runs)]
    rows = []
    for r in runs:
        result = db.get_one(BacktestResult, r.id)
        step = len(result.equity) // 300 + 1
        start = r.config["initial_capital"]
        points = [
            [p[0], p[1] / start - 1]
            for i, p in enumerate(result.equity)
            if (len(result.equity) - 1 - i) % step == 0
        ]
        rows.append(
            {
                "run": RunOut.of(r).model_dump(mode="json"),
                "strategy": db.get_one(Strategy, r.version.strategy_id).name,
                "curve": points,
            }
        )
    return {"runs": rows, "differences": found}


@router.get("/{run_id}")
def get_backtest(run_id: uuid.UUID, user: CurrentUser, db: Db) -> RunDetail:
    run = _run(db, user.id, run_id)
    result = db.get(BacktestResult, run.id)
    return RunDetail(
        **RunOut.of(run).model_dump(), equity=result.equity if result else [], trades=result.trades if result else [],
        diagnostics=result.diagnostics if result else {},
    )  # fmt: skip


@router.delete("/{run_id}")
def delete_backtest(run_id: uuid.UUID, user: CurrentUser, db: Db) -> Ok:
    db.delete(_run(db, user.id, run_id))
    return Ok()
