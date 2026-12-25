from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from backend.core.errors import AppError, ValidationError
from backend.modules.instruments.models import Instrument
from backend.modules.market_data.models import Candle
from backend.modules.market_data.service import CandleSeries, bars_dict, get_candles
from backend.modules.market_regime import domain
from backend.modules.market_regime.models import RegimeSnapshot


def _aligned(a: list[Candle], b: list[Candle]) -> tuple[list[float], list[float]]:
    other = {c.ts: float(c.close) for c in b}
    pairs = [(float(c.close), other[c.ts]) for c in a if c.ts in other]
    return [x for x, _ in pairs], [y for _, y in pairs]


def classify_series(series: CandleSeries, benchmark: CandleSeries | None = None) -> dict[str, Any] | None:
    """Classification from closed bars only; the forming bar would make the label flicker."""
    closed = [c for c in series.candles if c.is_closed]
    bars = bars_dict(closed)
    has_volume = bool(closed) and all(c.volume is not None for c in closed)
    result = domain.classify(bars["close"], bars["volume"] if has_volume else None)
    if result is None:
        return None
    if benchmark is not None:
        x, y = _aligned(closed, [c for c in benchmark.candles if c.is_closed])
        shift = domain.correlation_shift(x, y)
        if shift is not None:
            result["correlation"] = shift
            result["limitations"] = [i for i in result["limitations"] if i != "no_benchmark"]
    result |= {
        "range_start": closed[0].ts, "range_end": closed[-1].ts, "source": series.source, "timeframe": series.timeframe,
        "freshness": series.freshness, "missing_bars": series.missing_bars,
    }  # fmt: skip
    return result


def analyse(
    db: Session, instrument: Instrument, timeframe: str, benchmark: Instrument | None
) -> dict[str, Any]:
    series = get_candles(db, instrument, timeframe, limit=600)
    bench = (
        get_candles(db, benchmark, timeframe, limit=600)
        if benchmark and benchmark.id != instrument.id
        else None
    )
    result = classify_series(series, bench)
    if result is None:
        raise ValidationError(
            "not_enough_data",
            "not enough history to classify",
            required=domain.MIN_BARS,
            available=len(series.candles),
        )
    closed = [c for c in series.candles if c.is_closed]
    result["benchmark"] = benchmark.symbol if bench and benchmark else None
    result["history"] = [
        {"ts": closed[h["index"]].ts, "trend": h["trend"], "volatility": h["volatility"]}
        for h in domain.history([float(c.close) for c in closed])
    ]
    db.execute(
        insert(RegimeSnapshot)
        .values(
            instrument_id=instrument.id, timeframe=timeframe, as_of=result["range_end"], model_version=domain.MODEL_VERSION,
            trend=result["trend"]["label"], volatility=result["volatility"]["label"],
            detail={"trend": result["trend"], "volatility": result["volatility"], "liquidity": result["liquidity"]},
        )
        .on_conflict_do_nothing()
    )  # fmt: skip
    return result


def regime_label_at(db: Session, instrument: Instrument, moment: datetime) -> str | None:
    """Daily trend label using only bars that had closed by ``moment``."""
    try:
        series = get_candles(db, instrument, "1d", end=moment, limit=400, closed_only=True)
    except AppError:
        return None
    result = domain.classify([float(c.close) for c in series.candles])
    return str(result["trend"]["label"]) if result else None
