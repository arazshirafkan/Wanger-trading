"""Alert rules: what a condition may compare, how it is measured and when it fires."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta
from typing import Annotated, Any, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from backend.adapters import mail
from backend.core.clock import utcnow
from backend.core.config import get_settings
from backend.core.errors import AppError
from backend.core.logging import error_tracker
from backend.core.platform_models import enqueue
from backend.modules.alerts.models import Alert, AlertEvent
from backend.modules.analysis import indicators as ind
from backend.modules.analysis.service import closed_bars, parse_specs
from backend.modules.identity.models import User
from backend.modules.market_data.service import CandleSeries, QuoteView, get_candles, get_quote
from backend.modules.notifications.service import notify

log = logging.getLogger(__name__)
BARS = 500


class Operand(BaseModel):
    """``price`` is the live quote; everything else is read from closed bars of the alert's timeframe."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["price", "close", "change", "indicator", "value"]
    value: Annotated[float, Field(ge=-1e12, le=1e12, allow_inf_nan=False)] | None = None
    bars: Annotated[int, Field(ge=1, le=200)] | None = None  # for "change"
    name: Annotated[str, Field(max_length=60)] | None = None  # "rsi:14"
    output: Annotated[str, Field(max_length=20)] | None = None

    @model_validator(mode="after")
    def _complete(self) -> Operand:
        if self.kind == "value" and self.value is None:
            raise ValueError("a value is needed")
        if self.kind == "change" and self.bars is None:
            raise ValueError("the number of bars is needed")
        if self.kind == "indicator":
            specs = parse_specs(self.name or "")
            if len(specs) != 1:
                raise ValueError("one indicator is needed")
            entry = specs[0][0]
            self.output = self.output or entry.outputs[0]
            if self.output not in entry.outputs or self.output in ("lagging",):
                raise ValueError("unknown output")
        return self


class Condition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    left: Operand
    op: Literal["above", "below", "crosses_above", "crosses_below"]
    right: Operand

    @model_validator(mode="after")
    def _sensible(self) -> Condition:
        if self.left.kind == "value":
            raise ValueError("the left side must be something that is measured")
        if self.left == self.right:
            raise ValueError("both sides are the same")
        if self.op.startswith("crosses") and "price" in (self.left.kind, self.right.kind):
            raise ValueError("a crossing is measured on closed bars; use the close instead of the live price")
        return self


class Missing(Exception):
    """The value cannot be measured now; carries a code for the user."""


class Reader:
    """Values of one instrument and timeframe, fetched at most once per round."""

    def __init__(self, db: Session, alert: Alert) -> None:
        self._db, self._alert = db, alert
        self._quote: QuoteView | None = None
        self._series: CandleSeries | None = None
        self._bars: tuple[ind.Bars, bool, bool] | None = None

    def quote(self) -> QuoteView:
        if self._quote is None:
            self._quote = get_quote(self._db, self._alert.instrument, max_age=timedelta(seconds=15))
        if self._quote.freshness == "stale":
            raise Missing("stale_data")
        return self._quote

    def bars(self) -> tuple[ind.Bars, bool, bool]:
        if self._bars is None:
            self._series = get_candles(self._db, self._alert.instrument, self._alert.timeframe, limit=BARS)
            self._bars = closed_bars(self._series)
        if self._series is not None and self._series.freshness == "stale":
            raise Missing("stale_data")
        return self._bars

    @property
    def source(self) -> str | None:
        return self._quote.source if self._quote else self._series.source if self._series else None

    def last_price(self) -> Any:
        if self._quote:
            return self._quote.last
        return self._series.candles[-1].close if self._series and self._series.candles else None

    def read(self, o: Operand) -> tuple[float | None, float]:
        """(value one closed bar earlier, value now)"""
        if o.kind == "value":
            return o.value, float(o.value or 0)
        if o.kind == "price":
            return None, float(self.quote().last)
        b, has_range, has_volume = self.bars()
        if o.kind == "close":
            line = b.close
        elif o.kind == "change":
            line = ind.roc(b.close, o.bars or 1)
        else:
            entry, params = parse_specs(o.name or "")[0]
            if "range" in entry.needs and not has_range:
                raise Missing("single_daily_price")
            if "volume" in entry.needs and not has_volume:
                raise Missing("no_volume")
            line = np.asarray(entry.compute(b, params)[entry.outputs.index(o.output or "")])
        if len(line) < 2 or np.isnan(line[-1]):
            raise Missing("not_enough_data")
        return None if np.isnan(line[-2]) else float(line[-2]), float(line[-1])


def check(condition: Condition, reader: Reader) -> tuple[bool, dict[str, float | None]]:
    left_before, left = reader.read(condition.left)
    right_before, right = reader.read(condition.right)
    if condition.op == "above":
        met = left > right
    elif condition.op == "below":
        met = left < right
    elif left_before is None or right_before is None:
        raise Missing("not_enough_data")
    elif condition.op == "crosses_above":
        met = left_before <= right_before and left > right
    else:
        met = left_before >= right_before and left < right
    return met, {"left": left, "right": right}


def evaluate(db: Session, alert: Alert, now: datetime, reader: Reader | None = None) -> bool:
    """One check of one alert. True when it fired."""
    if alert.expires_at is not None and alert.expires_at <= now:
        alert.status = "expired"
        return False
    reader = reader or Reader(db, alert)
    alert.checked_at = now
    try:
        results = [(c, *check(c, reader)) for c in (Condition.model_validate(c) for c in alert.conditions)]
        alert.problem = None
    except Missing as exc:
        alert.problem = str(exc)
        return False  # unknown is neither true nor false: the last known state stays
    except AppError as exc:
        alert.problem = exc.code[:60]
        return False
    met = (all if alert.match == "all" else any)(r[1] for r in results)
    if not met:
        alert.is_met = False
        return False
    if alert.is_met:
        return False
    if alert.triggered_at and now - alert.triggered_at < timedelta(minutes=alert.cooldown_minutes):
        return False  # is_met stays false, so it fires after the pause if it is still true then
    alert.is_met, alert.triggered_at, alert.trigger_count = True, now, alert.trigger_count + 1
    if not alert.repeat:
        alert.status = "done"
    price = reader.last_price()
    event = AlertEvent(
        id=uuid.uuid4(), user_id=alert.user_id, alert_id=alert.id, instrument_id=alert.instrument_id, name=alert.name,
        symbol=alert.instrument.symbol, price=price, source_id=reader.source,
        readings=[{"condition": c.model_dump(exclude_none=True), "met": ok, **values} for c, ok, values in results],
    )  # fmt: skip
    db.add(event)
    notify(
        db, alert.user_id, "alert_triggered", severity="warning", dedupe=f"alert:{event.id}", name=alert.name,
        symbol=alert.instrument.symbol, price=price, instrument_id=alert.instrument_id, currency=alert.instrument.quote_currency,
    )  # fmt: skip
    if alert.email:
        enqueue(db, "alert_email", event_id=event.id)
    return True


def run_round(factory: sessionmaker[Session]) -> dict[str, int]:
    """Check every active alert. Each one is committed alone, so an error stays with its own alert."""
    with factory() as db:
        ids = list(
            db.scalars(
                select(Alert.id).join(User, User.id == Alert.user_id).where(Alert.status == "active", User.is_active)
                .order_by(Alert.instrument_id, Alert.timeframe)
            )
        )  # fmt: skip
    fired = failed = 0
    for alert_id in ids:
        try:
            with factory.begin() as db:
                alert = db.scalar(
                    select(Alert).where(Alert.id == alert_id).with_for_update(of=Alert, skip_locked=True)
                )
                if alert is not None and alert.status == "active":
                    fired += evaluate(db, alert, utcnow())
        except Exception as exc:
            failed += 1
            error_tracker.capture(exc, task="alerts", alert=str(alert_id))
    return {"checked": len(ids), "fired": fired, "failed": failed}


TEXTS = {
    "en": (
        "Alert: {name}",
        'Your alert "{name}" on {symbol} was met at {at} UTC.\nPrice then: {price} {currency} (source: {source}).\n\n{link}\n\n'
        "This message states that the condition you chose was met. It is not advice.\n",
    ),
    "fa": (
        "هشدار: {name}",
        "شرط هشدار «{name}» برای {symbol} در {at} (UTC) برقرار شد.\nقیمت در آن لحظه: {price} {currency} (منبع: {source}).\n\n{link}\n\n"
        "این پیام فقط می‌گوید شرطی که خودتان گذاشتید برقرار شده است و توصیه نیست.\n",
    ),
}


def send_email(db: Session, event_id: uuid.UUID) -> None:
    """Runs in the worker. Only a confirmed address is ever written to."""
    event = db.get(AlertEvent, event_id)
    user = db.get(User, event.user_id) if event else None
    if (
        event is None
        or user is None
        or event.emailed_at
        or not user.is_active
        or user.email_verified_at is None
    ):
        return
    from backend.core.money import plain
    from backend.modules.instruments.models import Instrument

    instrument = db.get_one(Instrument, event.instrument_id)
    subject, body = TEXTS["fa" if user.locale == "fa" else "en"]
    values = {
        "name": " ".join(event.name.split()), "symbol": event.symbol, "at": f"{event.created_at:%Y-%m-%d %H:%M}",
        "price": plain(event.price) if event.price is not None else "?", "currency": instrument.quote_currency, "source": event.source_id or "?",
        "link": f"{get_settings().public_url}/market/{event.instrument_id}",
    }  # fmt: skip
    mail.send(user.email, subject.format(**values), body.format(**values))
    db.execute(update(AlertEvent).where(AlertEvent.id == event.id).values(emailed_at=utcnow()))
