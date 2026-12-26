from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.adapters.base import TIMEFRAMES
from backend.core.clock import utcnow
from backend.core.errors import AppError, ValidationError
from backend.modules.analysis import domain
from backend.modules.analysis import indicators as ind
from backend.modules.instruments.models import Instrument
from backend.modules.market_data import calendars
from backend.modules.market_data.service import CandleSeries, bars_dict, get_candles, provider_for
from backend.modules.market_regime.service import aligned, classify_series

HISTORY = 600
# The instrument other instruments of a class are measured against.
BENCHMARKS = {"crypto": "BTC-USD", "stock": "SPY", "etf": "SPY", "index": "SP500"}


def closed_bars(series: CandleSeries) -> tuple[ind.Bars, bool, bool]:
    """(bars, has_range, has_volume) without the forming bar."""
    closed = [c for c in series.candles if c.is_closed]
    has_volume = bool(closed) and all(c.volume is not None for c in closed) and any(c.volume for c in closed)
    return (
        ind.Bars.of(bars_dict(closed), TIMEFRAMES[series.timeframe]),
        series.price_kind == "ohlc",
        has_volume,
    )


def benchmark_for(db: Session, instrument: Instrument) -> Instrument | None:
    symbol = BENCHMARKS.get(instrument.asset_class)
    if symbol is None or symbol == instrument.symbol:
        return None
    return db.scalar(select(Instrument).where(Instrument.owner_id.is_(None), Instrument.symbol == symbol))


def _provenance(series: CandleSeries) -> dict[str, Any]:
    closed = [c for c in series.candles if c.is_closed]
    return {
        "source": series.source, "timeframe": series.timeframe, "freshness": series.freshness, "price_kind": series.price_kind,
        "fetched_at": series.fetched_at, "first_bar": closed[0].ts if closed else None, "last_bar": closed[-1].ts if closed else None,
        "missing_bars": series.missing_bars, "expected_bars": series.expected_bars, "error": series.error, "fallback": series.fallback,
    }  # fmt: skip


def timeframe_rows(db: Session, instrument: Instrument, chosen: str) -> list[dict[str, Any]]:
    """The same score on several timeframes. Weeks are built from daily bars."""
    offered = provider_for(instrument).info.timeframes
    rows: list[dict[str, Any]] = []
    for name in [t for t in ("1h", "4h", "1d") if t in offered or t == chosen]:
        try:
            series = get_candles(
                db, instrument, name, limit=HISTORY * (2 if name == "1d" else 1), allow_fallback=True
            )
        except AppError as exc:
            rows.append({"timeframe": name, "score": None, "reason": exc.code})
            continue
        bars, has_range, has_volume = closed_bars(series)
        rows.append(_row(name, domain.quick_score(bars, has_range=has_range, has_volume=has_volume)))
        if name == "1d" and len(bars):
            rows.append(
                _row(
                    "1w", domain.quick_score(domain.weekly(bars), has_range=has_range, has_volume=has_volume)
                )
            )
    return rows


def _row(name: str, found: dict[str, Any] | None) -> dict[str, Any]:
    if found is None:
        return {"timeframe": name, "score": None, "reason": "not_enough_data"}
    return {
        "timeframe": name,
        "score": found["score"],
        "structure": found["structure"],
        "rsi": found["readings"]["rsi_14"],
        "reason": None,
    }


def analyse(db: Session, instrument: Instrument, timeframe: str) -> dict[str, Any]:
    """The whole decision sheet, or ``status: insufficient_data`` instead of a guess."""
    series = get_candles(db, instrument, timeframe, limit=HISTORY, allow_fallback=True)
    bars, has_range, has_volume = closed_bars(series)
    per_year = calendars.bars_per_year(instrument.exchange.calendar, TIMEFRAMES[timeframe])
    result = domain.analyse(bars, has_range=has_range, has_volume=has_volume, bars_per_year=per_year)
    head = {
        "instrument_id": instrument.id, "symbol": instrument.symbol, "currency": instrument.quote_currency,
        "computed_at": utcnow(), "data": _provenance(series), "required_bars": domain.MIN_BARS,
    }  # fmt: skip
    if result is None:
        return head | {"status": "insufficient_data", "bars": len(bars)}
    regime = classify_series(series)
    strength = None
    if (benchmark := benchmark_for(db, instrument)) is not None:
        try:
            other = get_candles(db, benchmark, timeframe, limit=HISTORY, allow_fallback=True)
            a, b = aligned(
                [c for c in series.candles if c.is_closed], [c for c in other.candles if c.is_closed]
            )
            if (strength := domain.relative_strength(a[-251:], b[-251:])) is not None:
                strength["benchmark"] = benchmark.symbol
        except AppError:
            strength = None
    if strength is None:
        result["limitations"].append("no_benchmark")
    rows = timeframe_rows(db, instrument, timeframe)

    def when(index: int) -> Any:
        return datetime.fromtimestamp(bars.ts[index], UTC)

    result["structure"] = {
        "label": result["structure"]["label"],
        "points": [{"kind": p.kind, "price": p.price, "ts": when(p.index)} for p in [*result["structure"]["highs"], *result["structure"]["lows"]]],
    }  # fmt: skip
    for side in ("supports", "resistances"):
        result[side] = [
            {"price": x.price, "low": x.low, "high": x.high, "touches": x.touches, "distance": x.distance, "last_touch": when(x.last_index)}
            for x in result[side]
        ]  # fmt: skip
    return head | result | {
        "status": "ok", "regime": regime, "relative_strength": strength, "timeframes": rows, "confirmation": domain.confirmation(rows),
    }  # fmt: skip


def parse_specs(text: str) -> list[tuple[ind.Indicator, list[float]]]:
    """``sma:50,bollinger:20:2`` into catalogue entries with checked parameters."""
    out = []
    for part in [p for p in text.split(",") if p.strip()]:
        name, *raw = part.strip().split(":")
        entry = ind.CATALOGUE.get(name)
        if entry is None:
            raise ValidationError("unknown_indicator", "unknown indicator", field="names", name=name[:30])
        if len(raw) > len(entry.params):
            raise ValidationError("indicator_parameters", "too many parameters", field="names", name=name)
        values = [p.default for p in entry.params]
        for i, text_value in enumerate(raw):
            p = entry.params[i]
            try:
                value = float(text_value)
            except ValueError:
                value = float("nan")
            if not p.min <= value <= p.max or (p.integer and value != int(value)):
                raise ValidationError(
                    "indicator_parameters",
                    "parameter out of range",
                    field="names",
                    name=name,
                    min=p.min,
                    max=p.max,
                )
            values[i] = value
        out.append((entry, values))
    if len(out) > 12:
        raise ValidationError("too_many_indicators", "at most 12 indicators at once", field="names", max=12)
    return out


def indicator_series(
    db: Session, instrument: Instrument, timeframe: str, names: str, limit: int
) -> dict[str, Any]:
    """Values for the chart. The forming bar is included and named, because its values still change."""
    specs = parse_specs(names)
    warmup = max((int(max(v, default=0)) * 4 for _, v in specs), default=0)
    series = get_candles(db, instrument, timeframe, limit=min(limit + warmup, 4000), allow_fallback=True)
    candles = series.candles
    has_range = series.price_kind == "ohlc"
    has_volume = any(c.volume for c in candles) and all(c.volume is not None for c in candles)
    bars = ind.Bars.of(bars_dict(candles), TIMEFRAMES[timeframe])
    out = []
    for entry, values in specs:
        item: dict[str, Any] = {
            "name": entry.name, "params": dict(zip([p.name for p in entry.params], values, strict=True)), "pane": entry.pane, "reason": None,
        }  # fmt: skip
        if "range" in entry.needs and not has_range:
            item |= {"reason": "single_daily_price", "outputs": {}}
        elif "volume" in entry.needs and not has_volume:
            item |= {"reason": "no_volume", "outputs": {}}
        elif not candles:
            item |= {"reason": "not_enough_data", "outputs": {}}
        else:
            arrays = entry.compute(bars, values)
            item["outputs"] = {
                k: ind.clean(np.asarray(a[-limit:])) for k, a in zip(entry.outputs, arrays, strict=True)
            }
        out.append(item)
    shown = candles[-limit:]
    return {
        "ts": [c.ts for c in shown], "indicators": out, "data": _provenance(series),
        "provisional_from": next((c.ts for c in shown if not c.is_closed), None),
    }  # fmt: skip


def volume_profile(db: Session, instrument: Instrument, timeframe: str, limit: int) -> dict[str, Any]:
    series = get_candles(db, instrument, timeframe, limit=limit, allow_fallback=True)
    bars, has_range, has_volume = closed_bars(series)
    profile = ind.volume_profile(bars.high, bars.low, bars.volume, 40) if has_range and has_volume else None
    reason = None if profile else "single_daily_price" if not has_range else "no_volume"
    return {"profile": profile, "reason": reason, "bars": len(bars), "data": _provenance(series)}
