"""Trade records: derived P&L, revision history, tags and exports."""

from __future__ import annotations

import csv
import io
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from backend.core.clock import utcnow
from backend.core.errors import NotFoundError, UnavailableError, ValidationError
from backend.core.money import ZERO, jsonable, plain, store
from backend.core.platform_models import audit, enqueue
from backend.modules.entitlements.service import check_count
from backend.modules.identity.models import User
from backend.modules.instruments.models import Instrument
from backend.modules.journal.models import Execution, Tag, Trade, TradeRevision
from backend.modules.market_data.service import convert
from backend.modules.risk.domain import sign
from backend.modules.strategies.models import Strategy

EDITABLE = (
    "direction", "quantity", "entry_price", "exit_price", "stop_loss", "take_profit", "fees", "opened_at", "closed_at",
    "timeframe", "setup", "group_name", "strategy_id", "entry_rationale", "exit_rationale", "notes", "emotion",
    "rule_compliant", "violated_rules",
)  # fmt: skip
# Prices of paper trades come from the simulation and cannot be edited by hand.
PAPER_LOCKED = {
    "direction",
    "quantity",
    "entry_price",
    "exit_price",
    "fees",
    "opened_at",
    "closed_at",
    "stop_loss",
    "take_profit",
}


@dataclass(frozen=True, slots=True)
class Fill:
    side: str
    quantity: Decimal
    price: Decimal
    fee: Decimal
    executed_at: datetime


def summarise_fills(direction: str, fills: Sequence[Fill]) -> dict[str, Any]:
    """Volume-weighted entry and exit derived from individual executions."""
    ordered = sorted(fills, key=lambda f: f.executed_at)
    entry_side = "buy" if direction == "long" else "sell"
    if not ordered or ordered[0].side != entry_side:
        raise ValidationError(
            "first_execution_side", "the first execution must open the trade", field="executions"
        )
    held = ZERO
    for f in ordered:
        held += f.quantity if f.side == entry_side else -f.quantity
        if held < 0:
            raise ValidationError(
                "executions_overclose", "executions close more than was opened", field="executions"
            )
    entries = [f for f in ordered if f.side == entry_side]
    exits = [f for f in ordered if f.side != entry_side]
    quantity = sum((f.quantity for f in entries), ZERO)
    closed = held == 0
    return {
        "quantity": store(quantity),
        "entry_price": store(sum((f.quantity * f.price for f in entries), ZERO) / quantity),
        "exit_price": store(sum((f.quantity * f.price for f in exits), ZERO) / quantity) if closed else None,
        "fees": sum((f.fee for f in ordered), ZERO),
        "opened_at": ordered[0].executed_at,
        "closed_at": ordered[-1].executed_at if closed else None,
    }


def recompute(db: Session, trade: Trade, base_currency: str) -> None:
    """Derive status, P&L, R and conversion. A missing exchange rate stays missing (never 1.0)."""
    s = sign(trade.direction)  # type: ignore[arg-type]
    if trade.stop_loss is not None and (trade.entry_price - trade.stop_loss) * s <= 0:
        raise ValidationError(
            "stop_wrong_side",
            "stop-loss must be below entry for a long and above entry for a short",
            field="stop_loss",
        )
    if (trade.exit_price is None) != (trade.closed_at is None):
        raise ValidationError(
            "exit_incomplete", "exit price and close time must be given together", field="exit_price"
        )
    if trade.closed_at and trade.closed_at < trade.opened_at:
        raise ValidationError("closed_before_open", "a trade cannot close before it opens", field="closed_at")
    if (trade.closed_at or trade.opened_at) > utcnow():
        raise ValidationError("in_future", "trade times cannot be in the future", field="opened_at")
    trade.status = "closed" if trade.closed_at else "open"
    trade.base_currency = base_currency
    if trade.closed_at is None or trade.exit_price is None:
        trade.gross_pnl = trade.net_pnl = trade.r_multiple = trade.fx_rate = trade.fx_as_of = None
        return
    units = trade.quantity * trade.multiplier
    gross = (trade.exit_price - trade.entry_price) * s * units
    trade.gross_pnl, trade.net_pnl = store(gross), store(gross - trade.fees)
    risk = abs(trade.entry_price - trade.stop_loss) * units if trade.stop_loss is not None else ZERO
    trade.r_multiple = store((gross - trade.fees) / risk) if risk > 0 else None
    try:
        conversion = convert(db, trade.quote_currency, base_currency, on=trade.closed_at)
        trade.fx_rate, trade.fx_as_of = store(conversion.rate), conversion.as_of
    except UnavailableError:
        trade.fx_rate = trade.fx_as_of = None


def _strategy(db: Session, user_id: uuid.UUID, strategy_id: uuid.UUID | None) -> None:
    if strategy_id and not db.scalar(
        select(Strategy.id).where(Strategy.id == strategy_id, Strategy.user_id == user_id)
    ):
        raise NotFoundError("strategy")


def set_tags(db: Session, user_id: uuid.UUID, trade: Trade, names: Sequence[str]) -> None:
    wanted = list(dict.fromkeys(n.strip().lower()[:40] for n in names if n.strip()))
    found = {t.name: t for t in db.scalars(select(Tag).where(Tag.user_id == user_id, Tag.name.in_(wanted)))}
    for name in wanted:
        if name not in found:
            found[name] = Tag(user_id=user_id, name=name)
            db.add(found[name])
    trade.tags = [found[n] for n in wanted]


def check_room(db: Session, user_id: uuid.UUID, adding: int = 1) -> None:
    count = db.scalar(select(func.count()).select_from(Trade).where(Trade.user_id == user_id)) or 0
    check_count(db, user_id, "journal_trades", count + adding - 1)


def create_trade(
    db: Session, user: User, instrument: Instrument, data: dict[str, Any], *, fills: Sequence[Fill] = (),
    tags: Sequence[str] = (), source: str = "manual", bulk: bool = False,
) -> Trade:  # fmt: skip
    """``bulk`` is for importers, which check the plan limit once and flush in batches themselves."""
    if not bulk:
        check_room(db, user.id)
    _strategy(db, user.id, data.get("strategy_id"))
    if fills:
        data = {**data, **summarise_fills(data["direction"], fills)}
    for key in ("quantity", "entry_price", "opened_at"):
        if data.get(key) is None:
            raise ValidationError("required", f"{key} is required", field=key)
    trade = Trade(
        id=uuid.uuid4(), user_id=user.id, instrument_id=instrument.id, instrument=instrument, multiplier=instrument.spec.multiplier,
        quote_currency=instrument.quote_currency, base_currency=user.base_currency, source=source, status="open",
        executions=[Execution(side=f.side, quantity=f.quantity, price=f.price, fee=f.fee, executed_at=f.executed_at) for f in fills],
        **data,
    )  # fmt: skip
    recompute(db, trade, user.base_currency)
    db.add(trade)
    if tags:
        set_tags(db, user.id, trade, tags)
    if not bulk:
        db.flush()
    if trade.status == "closed" and instrument.source_id:
        enqueue(db, "trade_enrich", trade_id=trade.id)
    return trade


def get_trade(db: Session, user_id: uuid.UUID, trade_id: uuid.UUID, *, lock: bool = False) -> Trade:
    query = select(Trade).where(Trade.id == trade_id, Trade.user_id == user_id)
    row = db.scalar(query.with_for_update(of=Trade) if lock else query)
    if row is None:
        raise NotFoundError("trade")
    return row


def update_trade(
    db: Session, user: User, trade: Trade, changes: dict[str, Any], tags: Sequence[str] | None
) -> Trade:
    if trade.source == "paper" and (locked := PAPER_LOCKED & changes.keys()):
        raise ValidationError(
            "paper_locked", "simulated executions cannot be edited", field=sorted(locked)[0]
        )
    if trade.executions and (
        locked := {"quantity", "entry_price", "exit_price", "fees", "opened_at", "closed_at"} & changes.keys()
    ):
        raise ValidationError(
            "derived_from_executions", "this value is derived from executions", field=sorted(locked)[0]
        )
    _strategy(db, user.id, changes.get("strategy_id"))
    diff: dict[str, Any] = {}
    for key, value in changes.items():
        assert key in EDITABLE
        before = getattr(trade, key)
        if before != value:
            diff[key] = {"from": jsonable(before), "to": jsonable(value)}
            setattr(trade, key, value)
    if tags is not None:
        before_tags = sorted(t.name for t in trade.tags)
        set_tags(db, user.id, trade, tags)
        after_tags = sorted(t.name for t in trade.tags)
        if before_tags != after_tags:
            diff["tags"] = {"from": before_tags, "to": after_tags}
    if diff:
        recompute(db, trade, user.base_currency)
        db.add(TradeRevision(trade_id=trade.id, changes=diff))
        audit(db, user.id, "trade.updated", "trade", trade.id, fields=sorted(diff))
        if trade.status == "closed" and trade.instrument.source_id and diff.keys() & PAPER_LOCKED:
            trade.mae_r = trade.mfe_r = trade.regime = None
            enqueue(db, "trade_enrich", trade_id=trade.id)
    db.flush()
    db.refresh(trade)
    return trade


def trade_query(user_id: uuid.UUID, f: dict[str, Any]) -> Select[Trade]:
    q = select(Trade).where(Trade.user_id == user_id)
    for key in (
        "status",
        "direction",
        "instrument_id",
        "strategy_id",
        "source",
        "timeframe",
        "setup",
        "group_name",
    ):
        if f.get(key) is not None:
            q = q.where(getattr(Trade, key) == f[key])
    if f.get("date_from"):
        q = q.where(Trade.opened_at >= f["date_from"])
    if f.get("date_to"):
        q = q.where(Trade.opened_at <= f["date_to"])
    if f.get("tag"):
        q = q.where(Trade.tags.any(Tag.name == f["tag"].lower()))
    if f.get("result") == "win":
        q = q.where(Trade.net_pnl > 0)
    elif f.get("result") == "loss":
        q = q.where(Trade.net_pnl < 0)
    if text := f.get("q"):
        term = "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        q = q.where(
            or_(
                Trade.notes.ilike(term), Trade.setup.ilike(term), Trade.entry_rationale.ilike(term),
                Trade.exit_rationale.ilike(term), Trade.group_name.ilike(term),
                Trade.instrument.has(Instrument.symbol.ilike(term)),
            )
        )  # fmt: skip
    return q


CSV_COLUMNS = (
    "id", "symbol", "direction", "status", "quantity", "entry_price", "exit_price", "stop_loss", "take_profit", "fees",
    "opened_at", "closed_at", "gross_pnl", "net_pnl", "quote_currency", "fx_rate", "base_currency", "r_multiple", "timeframe",
    "strategy", "setup", "group_name", "tags", "emotion", "rule_compliant", "source", "entry_rationale", "exit_rationale", "notes",
)  # fmt: skip


def _cell(value: Any) -> str:
    """Neutralise spreadsheet formulas: text that starts with a trigger character is quoted."""
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return plain(value)
    if isinstance(value, datetime):
        return value.isoformat()
    text = str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def export_csv(trades: Sequence[Trade]) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(CSV_COLUMNS)
    for t in trades:
        special = {
            "symbol": t.instrument.symbol,
            "strategy": t.strategy.name if t.strategy else None,
            "tags": ";".join(x.name for x in t.tags),
        }
        writer.writerow([_cell(special[c] if c in special else getattr(t, c)) for c in CSV_COLUMNS])
    return out.getvalue()


def enrich_trade(db: Session, trade_id: uuid.UUID) -> None:
    """Worker job: MAE/MFE and market regime at entry, from stored market data."""
    from datetime import timedelta

    from backend.adapters.base import TIMEFRAMES
    from backend.modules.market_data.service import get_candles, provider_for
    from backend.modules.market_regime.service import regime_label_at
    from backend.modules.performance.domain import excursions

    trade = db.get(Trade, trade_id)
    if trade is None or trade.closed_at is None or not trade.instrument.source_id:
        return
    provider = provider_for(trade.instrument)
    if provider.info.price_kind == "ohlc":
        duration = (trade.closed_at - trade.opened_at).total_seconds()
        # Finest timeframe that covers the trade in at most 1000 bars.
        choices = [t for t in provider.info.timeframes if duration / TIMEFRAMES[t] <= 1000]
        frame = choices[0] if choices else "1d"
        span = timedelta(seconds=TIMEFRAMES[frame])
        series = get_candles(
            db, trade.instrument, frame, start=trade.opened_at, end=trade.closed_at, limit=2000
        )
        # Only whole bars inside the trade count: outer bars contain prices from before entry or after exit.
        inside = [c for c in series.candles if c.ts >= trade.opened_at and c.ts + span <= trade.closed_at]
        prices = [trade.entry_price, trade.exit_price or trade.entry_price]
        _, _, trade.mae_r, trade.mfe_r = excursions(
            trade.direction,
            trade.entry_price,
            trade.stop_loss,
            [*(c.high for c in inside), *prices],
            [*(c.low for c in inside), *prices],
        )
    trade.regime = regime_label_at(db, trade.instrument, trade.opened_at)


def rebase_trades(db: Session, user: User) -> int:
    """Worker job after a base-currency change: re-derive conversions of closed trades."""
    rows = db.scalars(
        select(Trade).where(Trade.user_id == user.id, Trade.base_currency != user.base_currency)
    )
    count = 0
    for trade in rows:
        recompute(db, trade, user.base_currency)
        count += 1
    return count
