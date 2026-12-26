"""Measures every followed instrument on a schedule and answers filters from the stored result."""

from __future__ import annotations

import logging
import uuid
from datetime import timedelta
from typing import Any, Literal

import numpy as np
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from backend.adapters.base import TIMEFRAMES
from backend.adapters.registry import providers
from backend.core.clock import utcnow
from backend.core.db import session_factory
from backend.core.errors import AppError
from backend.core.logging import error_tracker
from backend.modules.analysis import domain
from backend.modules.analysis.service import closed_bars
from backend.modules.instruments.models import Instrument
from backend.modules.instruments.service import visible
from backend.modules.market_data import calendars
from backend.modules.market_data.service import CandleSeries, get_candles
from backend.modules.watchlists.models import MarketSnapshot, WatchlistItem

log = logging.getLogger(__name__)
SCANNED: tuple[Literal["1h"], Literal["1d"]] = ("1h", "1d")
REFRESH = {"1h": timedelta(minutes=10), "1d": timedelta(minutes=15)}
UNUSUAL_MOVE, UNUSUAL_VOLUME = 2.5, 2.5
Sort = Literal["change", "change_5", "change_20", "volume_ratio", "volatility", "rsi", "score", "symbol"]


def measure(instrument: Instrument, series: CandleSeries) -> dict[str, Any] | None:
    """Readings come from closed bars; only ``price`` and ``change`` include the bar that is still forming."""
    bars, has_range, has_volume = closed_bars(series)
    found = domain.quick_score(bars, has_range=has_range, has_volume=has_volume)
    if found is None:
        return None
    r, close = found["readings"], bars.close
    returns = np.diff(np.log(close[-62:]))
    usual = returns[:-1].std(ddof=1)
    unusual: list[str] = []
    if usual > 0 and abs(returns[-1]) > UNUSUAL_MOVE * usual:
        unusual.append("move_up" if returns[-1] > 0 else "move_down")
    if (r["volume_ratio"] or 0) > UNUSUAL_VOLUME:
        unusual.append("volume")
    latest, previous = series.candles[-1], series.candles[-2]
    per_year = calendars.bars_per_year(instrument.exchange.calendar, TIMEFRAMES[series.timeframe])
    return {
        "price": latest.close, "change": float(latest.close / previous.close - 1),
        "change_5": float(close[-1] / close[-6] - 1), "change_20": float(close[-1] / close[-21] - 1),
        "volume_ratio": r["volume_ratio"], "volatility": float(returns.std(ddof=1) * per_year**0.5),
        "atr_fraction": (r["atr_14"] or 0.0) / float(close[-1]), "rsi": r["rsi_14"], "adx": r["adx_14"],
        "score": found["score"]["value"], "bias": found["score"]["label"], "structure": found["structure"],
        "breakout": found["breakout"], "unusual": unusual, "spark": [float(x) for x in close[-30:]],
        "source_id": series.source, "freshness": series.freshness, "as_of": latest.ts, "computed_at": utcnow(),
    }  # fmt: skip


def followed(db: Session) -> list[Instrument]:
    """Shared instruments, and private ones that sit on a watchlist, whose source works on this server."""
    listed = select(WatchlistItem.instrument_id)
    rows = db.scalars(
        select(Instrument).where(
            Instrument.source_id.in_(providers()), Instrument.status == "trading",
            or_(Instrument.owner_id.is_(None), Instrument.id.in_(listed)),
        ).order_by(Instrument.symbol)
    )  # fmt: skip
    return list(rows)


def refresh(timeframe: str, budget: float = 240.0) -> dict[str, int]:
    """Re-measure whatever is due, oldest first. One failing instrument does not stop the others."""
    factory, started, done, failed = session_factory(), utcnow(), 0, 0
    with factory() as db:
        ages = {i: t for i, t in db.execute(select(MarketSnapshot.instrument_id, MarketSnapshot.computed_at).where(MarketSnapshot.timeframe == timeframe))}  # fmt: skip
        due = [i for i in followed(db) if i.id not in ages or started - ages[i.id] >= REFRESH[timeframe]]
        due = [i for i in due if timeframe in providers()[i.source_id or ""].info.timeframes]
    due.sort(key=lambda i: (i.id in ages, ages.get(i.id, started)))
    for instrument in due:
        if (utcnow() - started).total_seconds() > budget:
            break
        try:
            with factory.begin() as db:
                series = get_candles(db, instrument, timeframe, limit=300)
                values = measure(instrument, series)
                if values is None:
                    continue
                statement = insert(MarketSnapshot).values(
                    instrument_id=instrument.id, timeframe=timeframe, **values
                )
                db.execute(
                    statement.on_conflict_do_update(
                        index_elements=["instrument_id", "timeframe"], set_=values
                    )
                )
                done += 1
        except AppError as exc:
            failed += 1
            log.warning("scan skipped an instrument", extra={"symbol": instrument.symbol, "reason": exc.code})
        except Exception as exc:
            failed += 1
            error_tracker.capture(exc, task="scanner", symbol=instrument.symbol)
    return {"done": done, "failed": failed, "due": len(due)}


def scan(
    db: Session, user_id: uuid.UUID, *, timeframe: str, asset_class: str | None = None, watchlist_id: uuid.UUID | None = None,
    bias: str | None = None, breakout: str | None = None, unusual: bool = False, sort: Sort = "score", descending: bool = True,
    **bounds: float | None,
) -> list[tuple[MarketSnapshot, Instrument]]:  # fmt: skip
    """``bounds`` are ``<column>_min`` and ``<column>_max``. A row without the reading never matches a bound on it."""
    s = MarketSnapshot
    query = (
        select(s, Instrument)
        .join(Instrument, Instrument.id == s.instrument_id)
        .where(visible(user_id), s.timeframe == timeframe)
    )
    if asset_class:
        query = query.where(Instrument.asset_class == asset_class)
    if watchlist_id:
        query = query.where(
            s.instrument_id.in_(
                select(WatchlistItem.instrument_id).where(WatchlistItem.watchlist_id == watchlist_id)
            )
        )
    if bias:
        query = query.where(s.bias == bias)
    if breakout:
        query = query.where(s.breakout == breakout)
    if unusual:
        query = query.where(func.jsonb_array_length(s.unusual) > 0)
    for name, value in bounds.items():
        if value is not None:
            column = getattr(s, name[:-4])
            query = query.where(column >= value if name.endswith("_min") else column <= value)
    by = Instrument.symbol if sort == "symbol" else getattr(s, sort)
    query = query.order_by((by.desc() if descending else by.asc()).nulls_last(), Instrument.symbol).limit(500)
    return [(a, b) for a, b in db.execute(query).unique()]
