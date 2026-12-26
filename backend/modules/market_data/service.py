"""Market data access: storage first, provider on demand, with provenance and freshness on every answer."""

from __future__ import annotations

import itertools
import logging
import time as _time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from backend.adapters.base import (
    TIMEFRAMES,
    MarketDataProvider,
    ProviderCandle,
    ProviderError,
    ProviderQuote,
)
from backend.adapters.registry import KNOWN, fx_source, providers
from backend.core.clock import utcnow
from backend.core.db import session_factory
from backend.core.errors import UnavailableError, ValidationError
from backend.core.money import ONE, store
from backend.modules.instruments.models import Instrument
from backend.modules.market_data import calendars
from backend.modules.market_data.models import Candle, CandleCoverage, DataSource, FxRate, IngestionJob, Quote

log = logging.getLogger(__name__)

QUOTE_TTL = timedelta(seconds=5)
LIVE_AGE = timedelta(seconds=60)
DELAYED_AGE = timedelta(minutes=20)
FAILURE_COOLDOWN = timedelta(seconds=30)
MAX_BARS = 5000


@dataclass(frozen=True, slots=True)
class QuoteView:
    bid: Decimal | None
    ask: Decimal | None
    last: Decimal
    volume_24h: Decimal | None
    source: str
    provider_ts: datetime
    fetched_at: datetime
    freshness: str  # live | delayed | stale | closed
    market_open: bool | None
    error: str | None = None
    fallback: bool = False  # another venue answered because the instrument's own source did not

    @property
    def tradable(self) -> bool:
        """The paper engine executes only on live quotes of the instrument's own, open market."""
        return self.freshness == "live" and self.market_open is not False and not self.fallback


@dataclass(frozen=True, slots=True)
class CandleSeries:
    candles: list[Candle]
    source: str
    timeframe: str
    fetched_at: datetime | None
    freshness: str
    expected_bars: int
    missing_bars: int
    price_kind: str
    error: str | None = None
    fallback: bool = False


# --- provider calls and health -------------------------------------------------------------


def provider_for(instrument: Instrument) -> MarketDataProvider:
    if instrument.source_id is None or instrument.source_symbol is None:
        raise UnavailableError(
            "no_data_source", "this instrument has no market-data source", symbol=instrument.symbol
        )
    provider = providers().get(instrument.source_id)
    if provider is None:
        raise UnavailableError(
            "provider_not_configured",
            "the data provider is not configured on this server",
            source=instrument.source_id,
        )
    return provider


def _record_health(source_id: str, *, error: str | None, latency_ms: int | None) -> None:
    """Own transaction: provider health must survive a rollback of the calling request."""
    now = utcnow()
    values: dict[str, Any] = {"latency_ms": latency_ms}
    if error is None:
        values |= {"last_success_at": now, "consecutive_failures": 0}
    else:
        values |= {
            "last_error_at": now,
            "last_error": error[:300],
            "consecutive_failures": DataSource.consecutive_failures + 1,
        }
    with session_factory().begin() as db:
        db.execute(update(DataSource).where(DataSource.id == source_id).values(**values))


def call_provider[T](db: Session, source_id: str, fn: Callable[[], T]) -> T:
    """Run a provider call with health tracking and a short cool-down after repeated failures."""
    row = db.execute(
        select(DataSource.consecutive_failures, DataSource.last_error_at, DataSource.last_error).where(
            DataSource.id == source_id
        )
    ).first()
    if row and row[0] >= 3 and row[1] and utcnow() - row[1] < FAILURE_COOLDOWN:
        raise ProviderError(f"cooling down after repeated failures ({row[2]})")
    started = _time.monotonic()
    try:
        result = fn()
    except ProviderError as exc:
        _record_health(source_id, error=str(exc), latency_ms=None)
        log.warning("provider call failed", extra={"source": source_id, "reason": str(exc)})
        raise
    _record_health(source_id, error=None, latency_ms=int((_time.monotonic() - started) * 1000))
    return result


def source_status(db: Session) -> list[dict[str, Any]]:
    rows = {r.id: r for r in db.scalars(select(DataSource).execution_options(populate_existing=True))}
    configured = providers()
    out = []
    for info in KNOWN:
        row = rows.get(info.id)
        available = info.id in configured
        failures = row.consecutive_failures if row else 0
        out.append(
            {
                "id": info.id,
                "name": info.name,
                "asset_classes": info.asset_classes,
                "configured": available,
                "requires_key": info.requires_key,
                "realtime": info.realtime,
                "price_kind": info.price_kind,
                "delay_note": info.delay_note,
                "terms_url": info.terms_url,
                "attribution": info.attribution,
                "status": "not_configured" if not available
                else "unknown" if row is None or (row.last_success_at is None and failures == 0)
                else "ok" if failures == 0 else "degraded" if failures < 3 else "down",
                "last_success_at": row.last_success_at if row else None,
                "last_error_at": row.last_error_at if row else None,
                "last_error": row.last_error if row and failures else None,
                "latency_ms": row.latency_ms if row else None,
            }
        )  # fmt: skip
    return out


# --- quotes --------------------------------------------------------------------------------


def _freshness(quote: Quote, realtime: bool, open_: bool | None, now: datetime) -> str:
    age = now - quote.provider_ts
    if realtime and age <= LIVE_AGE:
        return "live"
    if open_ is False:
        return "closed"
    return "delayed" if age <= DELAYED_AGE else "stale"


# The same pair on another venue. Its prices differ slightly, so it is only ever shown under its own name: it never
# fills orders, values portfolios or feeds backtests, and it is not stored with the instrument's own data.
FALLBACKS = {
    ("coinbase", ours): ("kraken", theirs)
    for ours, theirs in {
        "BTC-USD": "XBTUSD", "ETH-USD": "ETHUSD", "SOL-USD": "SOLUSD", "XRP-USD": "XRPUSD", "ADA-USD": "ADAUSD",
        "DOGE-USD": "XDGUSD", "LTC-USD": "LTCUSD", "LINK-USD": "LINKUSD", "AVAX-USD": "AVAXUSD", "DOT-USD": "DOTUSD",
        "BCH-USD": "BCHUSD", "BTC-EUR": "XBTEUR", "ETH-EUR": "ETHEUR", "ETH-BTC": "ETHXBT",
    }.items()
}  # fmt: skip


def _fallback(instrument: Instrument) -> tuple[MarketDataProvider, str] | None:
    source, symbol = FALLBACKS.get((instrument.source_id or "", instrument.source_symbol or ""), ("", ""))
    provider = providers().get(source)
    return (provider, symbol) if provider else None


_FALLBACK_QUOTES: dict[tuple[str, str], tuple[float, ProviderQuote]] = {}


def _fallback_quote(db: Session, instrument: Instrument, error: str) -> QuoteView | None:
    if (found := _fallback(instrument)) is None:
        return None
    provider, symbol = found
    key, now = (provider.info.id, symbol), _time.monotonic()
    cached = _FALLBACK_QUOTES.get(key)
    if cached is None or now - cached[0] > QUOTE_TTL.total_seconds():
        try:
            q = call_provider(db, provider.info.id, lambda: provider.get_quote(symbol))
        except ProviderError:
            return None
        _FALLBACK_QUOTES[key] = cached = (now, q)
    q = cached[1]
    fresh = "live" if utcnow() - q.ts <= LIVE_AGE else "delayed"
    return QuoteView(
        q.bid, q.ask, q.last, q.volume_24h, provider.info.id, q.ts, q.ts, fresh, True, error, fallback=True
    )


def _fallback_candles(db: Session, instrument: Instrument, timeframe: str, start: datetime, end: datetime, limit: int, error: str) -> CandleSeries | None:  # fmt: skip
    """A whole series from the other venue. Two venues are never mixed within one series."""
    if (found := _fallback(instrument)) is None:
        return None
    provider, symbol = found
    try:
        fetched = call_provider(
            db, provider.info.id, lambda: provider.get_historical_candles(symbol, timeframe, start, end)
        )
    except ProviderError:
        return None
    now, span = utcnow(), timedelta(seconds=TIMEFRAMES[timeframe])
    rows = [
        Candle(
            instrument_id=instrument.id, timeframe=timeframe, ts=c.ts, open=c.open, high=c.high, low=c.low, close=c.close,
            volume=c.volume, is_closed=c.ts + span <= now, source_id=provider.info.id, ingested_at=now,
        )
        for c in {c.ts: c for c in fetched if _valid(c)}.values()
    ][-limit:]  # fmt: skip
    if not rows:
        return None
    expected = int((rows[-1].ts - rows[0].ts) / span) + 1
    return CandleSeries(
        rows,
        provider.info.id,
        timeframe,
        now,
        "live",
        expected,
        expected - len(rows),
        "ohlc",
        error,
        fallback=True,
    )


def get_quote(
    db: Session, instrument: Instrument, *, max_age: timedelta = QUOTE_TTL, allow_fallback: bool = False
) -> QuoteView:
    """Latest quote. If the provider fails: another venue when allowed, the stored quote labelled stale, or an error."""
    provider = provider_for(instrument)
    row = db.get(Quote, instrument.id, populate_existing=True)
    error = None
    if row is None or utcnow() - row.fetched_at > max_age:
        try:
            q = call_provider(
                db, provider.info.id, lambda: provider.get_quote(instrument.source_symbol or "")
            )
            if q.last <= 0 or (q.bid is not None and q.ask is not None and (q.bid <= 0 or q.bid > q.ask)):
                raise ProviderError("implausible quote")
            values = {
                "source_id": provider.info.id,
                "bid": q.bid,
                "ask": q.ask,
                "last": q.last,
                "volume_24h": q.volume_24h,
                "provider_ts": q.ts,
                "fetched_at": utcnow(),
            }
            # Own transaction: a public quote must not depend on (or lock behind) the caller's work.
            with session_factory().begin() as own:
                own.execute(
                    insert(Quote)
                    .values(instrument_id=instrument.id, **values)
                    .on_conflict_do_update(index_elements=["instrument_id"], set_=values)
                )
            row = db.get(Quote, instrument.id, populate_existing=True)
        except ProviderError as exc:
            error = str(exc)
    if error and allow_fallback and (other := _fallback_quote(db, instrument, error)):
        return other
    if row is None:
        raise UnavailableError(
            "market_data_unavailable", "no market data is available", symbol=instrument.symbol, reason=error
        )
    now = utcnow()
    open_ = calendars.is_open(instrument.exchange.calendar, now)
    freshness = "stale" if error else _freshness(row, provider.info.realtime, open_, now)
    return QuoteView(
        row.bid,
        row.ask,
        row.last,
        row.volume_24h,
        row.source_id,
        row.provider_ts,
        row.fetched_at,
        freshness,
        open_,
        error,
    )


# --- candles -------------------------------------------------------------------------------


def _valid(c: ProviderCandle) -> bool:
    return (
        c.low > 0
        and c.low <= min(c.open, c.close)
        and c.high >= max(c.open, c.close)
        and (c.volume is None or c.volume >= 0)
    )


def _ingest(
    db: Session,
    instrument: Instrument,
    timeframe: str,
    start: datetime,
    end: datetime,
    coverage_mode: str = "extend",
) -> str | None:
    """Fetch, validate and upsert a range in its own transaction. Returns an error or None.

    Coverage is one contiguous range ending at ``fetched_at``. ``extend`` grows it, ``reset`` replaces it, and
    ``detached`` leaves it alone because the fetched range does not touch it.
    """
    provider = provider_for(instrument)
    now = utcnow()
    span = timedelta(seconds=TIMEFRAMES[timeframe])
    job: dict[str, Any] = {
        "instrument_id": instrument.id,
        "timeframe": timeframe,
        "source_id": provider.info.id,
        "range_start": start,
        "range_end": end,
    }
    try:
        fetched = call_provider(
            db,
            provider.info.id,
            lambda: provider.get_historical_candles(instrument.source_symbol or "", timeframe, start, end),
        )
    except ProviderError as exc:
        with session_factory().begin() as own:
            own.add(IngestionJob(**job, status="failed", error=str(exc)[:300]))
        return str(exc)
    valid = [c for c in fetched if _valid(c)]
    good = list({c.ts: c for c in valid}.values())  # a repeated bar would make the whole insert fail
    rows = [
        {
            "instrument_id": instrument.id,
            "timeframe": timeframe,
            "ts": c.ts,
            "open": c.open,
            "high": c.high,
            "low": c.low,
            "close": c.close,
            "volume": c.volume,
            "is_closed": c.ts + span <= now,
            "source_id": provider.info.id,
            "ingested_at": now,
        }
        for c in good
    ]
    with session_factory().begin() as own:
        for i in range(0, len(rows), 1000):
            statement = insert(Candle).values(rows[i : i + 1000])
            new = statement.excluded
            own.execute(
                statement.on_conflict_do_update(
                    index_elements=["instrument_id", "timeframe", "ts"],
                    set_={k: getattr(new, k) for k in ("open", "high", "low", "close", "volume", "is_closed", "source_id", "ingested_at")},
                    # Never rewrite a closed bar with identical values: keeps ingested_at meaningful.
                    where=(Candle.is_closed.is_(False)) | (Candle.close != new.close) | (Candle.high != new.high) | (Candle.low != new.low) | (Candle.open != new.open),
                )
            )  # fmt: skip
        if coverage_mode != "detached":
            coverage = insert(CandleCoverage).values(
                instrument_id=instrument.id, timeframe=timeframe, start_ts=start, fetched_at=now
            )
            first: Any = coverage.excluded.start_ts
            if coverage_mode == "extend":
                first = func.least(CandleCoverage.start_ts, first)
            own.execute(
                coverage.on_conflict_do_update(
                    index_elements=["instrument_id", "timeframe"],
                    set_={"start_ts": first, "fetched_at": now},
                )
            )
        own.add(
            IngestionJob(
                **job,
                status="succeeded",
                rows=len(rows),
                rejected_rows=len(fetched) - len(valid),
                duplicate_rows=len(valid) - len(good),
            )
        )
    return None


def floor_time(moment: datetime, timeframe: str) -> datetime:
    seconds = TIMEFRAMES[timeframe]
    return datetime.fromtimestamp(int(moment.timestamp()) // seconds * seconds, UTC)


def get_candles(
    db: Session, instrument: Instrument, timeframe: str, *, start: datetime | None = None, end: datetime | None = None,
    limit: int = 300, refresh: bool = True, closed_only: bool = False, allow_fallback: bool = False,
) -> CandleSeries:  # fmt: skip
    if timeframe not in TIMEFRAMES:
        raise ValidationError(
            "unknown_timeframe", "unknown timeframe", field="timeframe", allowed=list(TIMEFRAMES)
        )
    provider = provider_for(instrument)
    if timeframe not in provider.info.timeframes:
        raise ValidationError(
            "timeframe_unsupported",
            "the data source does not offer this timeframe",
            field="timeframe",
            allowed=list(provider.info.timeframes),
        )
    now, span = utcnow(), timedelta(seconds=TIMEFRAMES[timeframe])
    calendar = instrument.exchange.calendar
    end = min(end or now, now)
    if start is None:
        # Venues that close need a wider window to contain ``limit`` bars.
        factor = 1.0 if calendar == "24x7" else 1.6 if calendar == "24x5" or timeframe == "1d" else 6.0
        start = end - span * (min(limit, MAX_BARS) * factor + 1)
    start = floor_time(start, timeframe)
    if (end - start) / span > MAX_BARS * 6:
        raise ValidationError(
            "range_too_large", "the requested range is too large", field="start", max_bars=MAX_BARS
        )

    error = None
    coverage = db.get(CandleCoverage, (instrument.id, timeframe), populate_existing=True)
    if refresh:
        ttl = max(min(span / 4, timedelta(minutes=10)), timedelta(seconds=10))
        # One old trade must not download every minute bar between then and now.
        budget = max((end - start) * 2, span * MAX_BARS)
        if coverage is None or start < coverage.start_ts:
            until = now if coverage is None else max(coverage.fetched_at, end)
            if until - start <= budget:
                error = _ingest(db, instrument, timeframe, start, until)
            else:
                error = _ingest(db, instrument, timeframe, start, min(end + span, now), "detached")
        elif end > coverage.fetched_at - span and now - coverage.fetched_at > ttl:
            since = floor_time(coverage.fetched_at, timeframe) - span * 2
            if now - since <= budget:
                error = _ingest(db, instrument, timeframe, since, now)
            elif now - start <= budget:
                error = _ingest(db, instrument, timeframe, start, now, "reset")
            else:
                error = _ingest(db, instrument, timeframe, start, min(end + span, now), "detached")
        coverage = db.get(CandleCoverage, (instrument.id, timeframe), populate_existing=True)
    query = select(Candle).where(
        Candle.instrument_id == instrument.id,
        Candle.timeframe == timeframe,
        Candle.ts >= start,
        Candle.ts <= end,
    )
    if closed_only:
        query = query.where(Candle.is_closed, Candle.ts + span <= end)
    rows = list(
        db.scalars(query.order_by(Candle.ts.desc()).limit(MAX_BARS).execution_options(populate_existing=True))
    )[::-1]
    # Stored bars that miss only the newest ones are better than a different venue's whole series.
    if (
        error and allow_fallback and (not rows or end - rows[-1].ts > span * 3)
        and (other := _fallback_candles(db, instrument, timeframe, start, end, limit, error))
    ):  # fmt: skip
        return other
    if not rows and error:
        raise UnavailableError(
            "market_data_unavailable", "no market data is available", symbol=instrument.symbol, reason=error
        )

    # Completeness is measured from the first bar held: earlier absence means no history, not a gap.
    present = {r.ts for r in rows}
    expected = missing = 0
    if rows:
        cursor, last = rows[0].ts, rows[-1].ts
        while cursor <= last:
            if provider.info.price_kind == "ohlc" and calendars.bar_expected(
                calendar, cursor, TIMEFRAMES[timeframe]
            ):
                expected += 1
                missing += cursor not in present
            cursor += span
    if error:
        freshness = "stale"
    elif not rows:
        freshness = "unavailable"
    else:
        allowed = span * 2 if calendar == "24x7" else span * 2 + timedelta(days=4)
        if provider.info.price_kind == "reference":
            allowed = timedelta(days=10)
        behind = end - rows[-1].ts > allowed
        freshness = "stale" if behind else "live" if provider.info.realtime else "delayed"
    trimmed = rows[-limit:]
    return CandleSeries(
        trimmed, provider.info.id, timeframe, coverage.fetched_at if coverage else None, freshness, expected, missing,
        provider.info.price_kind, error,
    )  # fmt: skip


def quality(db: Session, instrument: Instrument, timeframe: str, bars: int = 1000) -> dict[str, Any]:
    """What is known about the stored series: gaps, rejected and repeated rows, and when it was fetched."""
    provider, span = provider_for(instrument), timedelta(seconds=TIMEFRAMES[timeframe])
    calendar, now = instrument.exchange.calendar, utcnow()
    mine = (Candle.instrument_id == instrument.id, Candle.timeframe == timeframe)
    times = sorted(db.scalars(select(Candle.ts).where(*mine).order_by(Candle.ts.desc()).limit(bars)))
    gaps: list[dict[str, Any]] = []
    expected = missing = 0
    comparable = provider.info.price_kind == "ohlc" and calendar != "none"
    for before, after in itertools.pairwise(times) if comparable else ():
        expected += 1
        cursor, absent = before + span, []
        while cursor < after:
            if calendars.bar_expected(calendar, cursor, TIMEFRAMES[timeframe]):
                absent.append(cursor)
            cursor += span
        if absent:
            missing, expected = missing + len(absent), expected + len(absent)
            gaps.append({"start": absent[0], "end": absent[-1], "bars": len(absent)})
    jobs = list(
        db.scalars(
            select(IngestionJob).where(IngestionJob.instrument_id == instrument.id, IngestionJob.timeframe == timeframe)
            .order_by(IngestionJob.created_at.desc()).limit(200)
        )
    )  # fmt: skip
    coverage = db.get(CandleCoverage, (instrument.id, timeframe))
    return {
        "source": provider.info.id, "timeframe": timeframe, "calendar": calendar, "exchange_timezone": instrument.exchange.timezone,
        "stored_timezone": "UTC", "currency": instrument.quote_currency, "price_kind": provider.info.price_kind, "bars": len(times),
        "first": times[0] if times else None, "last": times[-1] if times else None, "gaps_checked": comparable,
        "expected": expected if comparable else None, "missing": missing if comparable else None, "gaps": gaps[-20:],
        "fetched_at": coverage.fetched_at if coverage else None, "fetches": len(jobs),
        "failed_fetches": sum(j.status == "failed" for j in jobs), "rejected_rows": sum(j.rejected_rows for j in jobs),
        "duplicate_rows": sum(j.duplicate_rows for j in jobs), "last_error": next((j.error for j in jobs if j.error), None),
        "corporate_actions": "adjusted_for_splits" if provider.info.id == "twelve_data" else "not_applicable", "checked_at": now,
    }  # fmt: skip


def bars_dict(candles: list[Candle]) -> dict[str, list[float]]:
    """Columnar floats for statistics and backtests."""
    return {
        "ts": [c.ts.timestamp() for c in candles],
        "open": [float(c.open) for c in candles],
        "high": [float(c.high) for c in candles],
        "low": [float(c.low) for c in candles],
        "close": [float(c.close) for c in candles],
        "volume": [float(c.volume or 0) for c in candles],
    }


def prune(db: Session, *, intraday_days: int = 90, jobs_days: int = 30) -> int:
    """Retention: drop old 1m/5m bars (re-fetchable public data) and old ingestion bookkeeping."""
    now = utcnow()
    cutoff = now - timedelta(days=intraday_days)
    deleted = db.execute(
        delete(Candle).where(Candle.timeframe.in_(("1m", "5m")), Candle.ts < cutoff)
    ).rowcount  # type: ignore[attr-defined]
    db.execute(
        update(CandleCoverage)
        .where(CandleCoverage.timeframe.in_(("1m", "5m")), CandleCoverage.start_ts < cutoff)
        .values(start_ts=cutoff)
    )
    db.execute(delete(IngestionJob).where(IngestionJob.created_at < now - timedelta(days=jobs_days)))
    return int(deleted)


# --- currency conversion -------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Conversion:
    rate: Decimal
    as_of: datetime
    source: str


# Quoted 1:1 nowhere: stablecoins and coins are converted through a real market pair instead.
MARKET_PAIRS: dict[str, tuple[str, str]] = {
    "USDT": ("kraken", "USDTUSD"),
    "USDC": ("kraken", "USDCUSD"),
    "BTC": ("coinbase", "BTC-USD"),
    "ETH": ("coinbase", "ETH-USD"),
}


def _stored_rate(db: Session, base: str, quote: str, since: datetime, until: datetime) -> Conversion | None:
    row = db.scalar(
        select(FxRate)
        .where(FxRate.base == base, FxRate.quote == quote, FxRate.as_of >= since, FxRate.as_of <= until)
        .order_by(FxRate.as_of.desc())
        .limit(1)
    )
    return Conversion(row.rate, row.as_of, row.source_id) if row else None


def _save_rate(base: str, quote: str, c: Conversion) -> None:
    with session_factory().begin() as own:
        own.execute(
            insert(FxRate)
            .values(
                base=base,
                quote=quote,
                as_of=c.as_of,
                rate=store(c.rate),
                source_id=c.source,
                fetched_at=utcnow(),
            )
            .on_conflict_do_nothing()
        )


def convert(db: Session, base: str, quote: str, *, on: datetime | None = None) -> Conversion:
    """Units of ``quote`` for one ``base``. Raises rather than assuming 1.0 when no rate exists."""
    now = utcnow()
    when = min(on or now, now)
    if base == quote:
        return Conversion(ONE, when, "identity")
    if base in MARKET_PAIRS or quote in MARKET_PAIRS:
        return _convert_market(db, base, quote, when, now)
    # A daily fixing is current for up to five days across weekends and holidays.
    fresh = (
        when - timedelta(hours=20)
        if now - when < timedelta(hours=20)
        else datetime.combine(when.date(), time(), UTC)
    )
    # The five-day floor matters: a historical rate fetched a minute ago is not today's rate.
    stored = db.scalar(
        select(FxRate)
        .where(
            FxRate.base == base,
            FxRate.quote == quote,
            FxRate.as_of <= when,
            FxRate.as_of >= when - timedelta(days=5),
        )
        .order_by(FxRate.as_of.desc())
        .limit(1)
    )
    current = now - when < timedelta(hours=20)
    if stored and (stored.as_of >= fresh or (current and now - stored.fetched_at < timedelta(hours=6))):
        return Conversion(stored.rate, stored.as_of, stored.source_id)
    try:
        day, rate = call_provider(db, "ecb", lambda: fx_source().get_rate(base, quote, when.date()))
    except ProviderError as exc:
        if stored:
            return Conversion(stored.rate, stored.as_of, stored.source_id)
        raise UnavailableError(
            "fx_unavailable", "no exchange rate is available", base=base, quote=quote, reason=str(exc)
        ) from exc
    result = Conversion(rate, datetime.combine(day, time(), UTC), "ecb")
    _refresh_rate(base, quote, result)
    return result


def _refresh_rate(base: str, quote: str, c: Conversion) -> None:
    with session_factory().begin() as own:
        statement = insert(FxRate).values(
            base=base, quote=quote, as_of=c.as_of, rate=store(c.rate), source_id=c.source, fetched_at=utcnow()
        )
        own.execute(
            statement.on_conflict_do_update(
                index_elements=["base", "quote", "as_of"], set_={"fetched_at": utcnow()}
            )
        )


def _convert_market(db: Session, base: str, quote: str, when: datetime, now: datetime) -> Conversion:
    """Convert through USD using a live pair, or that day's close for a past date."""

    def to_usd(currency: str) -> Conversion:
        if currency not in MARKET_PAIRS:
            return convert(db, currency, "USD", on=when)
        recent = now - when < timedelta(hours=1)
        since = when - timedelta(minutes=1) if recent else datetime.combine(when.date(), time(), UTC)
        until = when if recent else since
        if stored := _stored_rate(db, currency, "USD", since, until):
            return stored
        source, symbol = MARKET_PAIRS[currency]
        provider = providers().get(source)
        if provider is None:
            raise UnavailableError("fx_unavailable", "no exchange rate is available", base=base, quote=quote)
        try:
            if recent:
                q = call_provider(db, source, lambda: provider.get_quote(symbol))
                result = Conversion(q.last, now, source)
            else:
                day = datetime.combine(when.date(), time(), UTC)
                bars = call_provider(
                    db,
                    source,
                    lambda: provider.get_historical_candles(symbol, "1d", day, day + timedelta(hours=23)),
                )
                if not bars:
                    raise ProviderError("no rate for that day")
                result = Conversion(bars[0].close, day, source)
        except ProviderError as exc:
            raise UnavailableError(
                "fx_unavailable", "no exchange rate is available", base=base, quote=quote, reason=str(exc)
            ) from exc
        _save_rate(currency, "USD", result)
        return result

    a, b = to_usd(base), to_usd(quote)
    return Conversion(
        a.rate / b.rate, min(a.as_of, b.as_of), a.source if a.source != "identity" else b.source
    )


def latest_ingestions(db: Session, limit: int = 20) -> list[IngestionJob]:
    return list(db.scalars(select(IngestionJob).order_by(IngestionJob.created_at.desc()).limit(limit)))
