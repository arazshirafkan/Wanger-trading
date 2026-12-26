"""Paper trading application service.

Every state change happens while holding a row lock on the account, and every fill comes from a
live quote. Without a live quote nothing is executed.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, aliased

from backend.core.clock import utcnow
from backend.core.errors import ConflictError, NotFoundError, UnavailableError, ValidationError
from backend.core.money import ZERO, is_multiple, jsonable, store
from backend.core.platform_models import audit, enqueue
from backend.modules.decisions.models import DecisionEvent, TradeThesis
from backend.modules.identity.models import User
from backend.modules.instruments.models import Instrument
from backend.modules.journal.models import Execution, Trade
from backend.modules.journal.service import Fill as JournalFill
from backend.modules.journal.service import recompute, summarise_fills
from backend.modules.market_data.service import QuoteView, convert, get_quote
from backend.modules.notifications.service import notify
from backend.modules.paper_trading.domain import (
    ACTIVE,
    ExecutionModel,
    Fill,
    MarketQuote,
    OrderState,
    Position,
    apply_fill,
    evaluate_order,
    growth,
    transition,
    unrealised,
)
from backend.modules.paper_trading.models import (
    LedgerEntry,
    PaperAccount,
    PaperEquityPoint,
    PaperExecution,
    PaperOrder,
    PaperPosition,
)
from backend.modules.risk.domain import Holding, max_drawdown

log = logging.getLogger(__name__)


def get_account(
    db: Session, user_id: uuid.UUID, account_id: uuid.UUID, *, lock: bool = False
) -> PaperAccount:
    query = select(PaperAccount).where(PaperAccount.id == account_id, PaperAccount.user_id == user_id)
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise NotFoundError("paper account")
    return row


def balance(db: Session, account_id: uuid.UUID) -> Decimal:
    return (
        db.scalar(
            select(func.coalesce(func.sum(LedgerEntry.amount), 0)).where(LedgerEntry.account_id == account_id)
        )
        or ZERO
    )


def open_positions(db: Session, account_id: uuid.UUID) -> list[PaperPosition]:
    return list(
        db.scalars(
            select(PaperPosition)
            .where(PaperPosition.account_id == account_id, PaperPosition.closed_at.is_(None))
            .order_by(PaperPosition.opened_at)
        )
    )


@dataclass(slots=True)
class ValuedPosition:
    row: PaperPosition
    mark: Decimal | None
    mark_ts: datetime | None
    freshness: str
    market_value: Decimal | None
    unrealised_pnl: Decimal | None


@dataclass(slots=True)
class Valuation:
    balance: Decimal
    equity: Decimal | None
    unrealised: Decimal | None
    gross_exposure: Decimal | None
    buying_power: Decimal | None
    complete: bool
    positions: list[ValuedPosition]


def _mark(position: PaperPosition, quote: QuoteView) -> Decimal:
    """Value at the price a close would hit: bid for longs, ask for shorts."""
    return (quote.bid if position.quantity > 0 else quote.ask) or quote.last


def value_account(db: Session, account: PaperAccount) -> Valuation:
    """Totals are None, not partial sums, when any position cannot be valued."""
    cash = balance(db, account.id)
    items: list[ValuedPosition] = []
    for p in open_positions(db, account.id):
        try:
            quote = get_quote(db, p.instrument)
            rate = convert(db, p.instrument.quote_currency, account.currency).rate
        except UnavailableError:
            items.append(ValuedPosition(p, None, None, "unavailable", None, None))
            continue
        mark, multiplier = _mark(p, quote), p.instrument.spec.multiplier
        pnl = unrealised(Position(p.quantity, p.average_price), mark, multiplier) * rate
        items.append(
            ValuedPosition(
                p, mark, quote.provider_ts, quote.freshness, p.quantity * mark * multiplier * rate, pnl
            )
        )
    complete = all(i.unrealised_pnl is not None for i in items)
    if not complete:
        return Valuation(cash, None, None, None, None, False, items)
    pnl_total = sum((i.unrealised_pnl or ZERO for i in items), ZERO)
    gross = sum((abs(i.market_value or ZERO) for i in items), ZERO)
    equity = cash + pnl_total
    return Valuation(
        cash, equity, pnl_total, gross, max(equity * account.max_leverage - gross, ZERO), True, items
    )


def net_deposits(db: Session, account_id: uuid.UUID) -> Decimal:
    return (
        db.scalar(
            select(func.coalesce(func.sum(LedgerEntry.amount), 0)).where(
                LedgerEntry.account_id == account_id, LedgerEntry.kind.in_(("deposit", "withdrawal"))
            )
        )
        or ZERO
    )


EQUITY_EVERY = timedelta(minutes=15)


def record_equity(db: Session, account: PaperAccount, *, force: bool = False) -> bool:
    """Store a point of the equity curve. An account that cannot be valued leaves a gap, not a guess."""
    now = utcnow()
    last = db.scalar(
        select(PaperEquityPoint).where(PaperEquityPoint.account_id == account.id).order_by(PaperEquityPoint.ts.desc()).limit(1)
    )  # fmt: skip
    if last is not None and not force and now - last.ts < EQUITY_EVERY - timedelta(seconds=30):
        return False
    v = value_account(db, account)
    if v.equity is None:
        return False
    deposits = net_deposits(db, account.id)
    if last is not None and not v.positions and (last.equity, last.deposits) == (store(v.equity), deposits):
        return False  # nothing happened and nothing is open
    db.add(
        PaperEquityPoint(
            account_id=account.id, ts=now, equity=store(v.equity), balance=v.balance, deposits=deposits
        )
    )
    db.flush()
    return True


def thin_equity(db: Session) -> int:
    """After 30 days one point a day is enough: the last one of each day stays."""
    later = aliased(PaperEquityPoint)
    old = PaperEquityPoint.ts < utcnow() - timedelta(days=30)
    same_day = func.date_trunc("day", later.ts, "UTC") == func.date_trunc("day", PaperEquityPoint.ts, "UTC")
    newer = select(later.ts).where(
        later.account_id == PaperEquityPoint.account_id, later.ts > PaperEquityPoint.ts, same_day
    )
    result = db.execute(
        delete(PaperEquityPoint).where(old, newer.exists()).execution_options(synchronize_session=False)
    )
    return int(getattr(result, "rowcount", 0))


def performance(db: Session, user: User, account: PaperAccount) -> dict[str, Any]:
    """Equity curve with deposits taken out, and the statistics of the account's closed trades."""
    from backend.modules.performance import domain as statistics
    from backend.modules.performance.service import closed_trade

    record_equity(db, account)
    rows = list(
        db.scalars(
            select(PaperEquityPoint)
            .where(PaperEquityPoint.account_id == account.id)
            .order_by(PaperEquityPoint.ts)
        )
    )
    index = growth([(r.equity, r.deposits) for r in rows])
    trades = list(
        db.scalars(
            select(Trade).where(
                Trade.paper_account_id == account.id, Trade.user_id == user.id, Trade.status == "closed",
                Trade.fx_rate.is_not(None), Trade.base_currency == user.base_currency,
            )
        )
    )  # fmt: skip
    zone = ZoneInfo(user.timezone)
    summary = statistics.summarise([closed_trade(t, zone) for t in trades], None, zone)
    costs = db.execute(
        select(
            func.coalesce(func.sum(PaperExecution.fee * PaperExecution.fx_rate), 0),
            func.coalesce(func.sum(PaperExecution.slippage_cost * PaperExecution.fx_rate), 0),
            func.coalesce(func.sum(PaperExecution.realised_pnl * PaperExecution.fx_rate), 0),
            func.count(),
        ).where(PaperExecution.account_id == account.id)
    ).one()
    worst = max_drawdown(index) if index else None
    step = len(rows) // 400 + 1
    curve = [
        {"ts": r.ts, "equity": r.equity, "index": x}
        for n, (r, x) in enumerate(zip(rows, index, strict=True)) if (len(rows) - 1 - n) % step == 0
    ]  # fmt: skip
    return {
        "currency": account.currency, "curve": curve, "time_weighted_return": index[-1] - 1 if index else None,
        "max_drawdown": worst.fraction if worst else None, "current_drawdown": worst.current_fraction if worst else None,
        "fees": costs[0], "slippage": costs[1], "realised_pnl": costs[2], "executions": costs[3],
        "trade_currency": user.base_currency, "trades": {k: summary[k] for k in ("sample_size", "wins", "losses", "win_rate_ci", "metrics")},
        "minimum_trades": statistics.MIN_TRADES,
    }  # fmt: skip


def holdings(valuation: Valuation) -> list[Holding]:
    return [
        Holding(
            i.row.instrument.symbol,
            i.row.instrument.asset_class,
            i.row.instrument.quote_currency,
            i.market_value,
        )
        for i in valuation.positions
        if i.market_value is not None
    ]


def create_account(db: Session, user: User, data: dict[str, Any], initial: Decimal) -> PaperAccount:
    account = PaperAccount(user_id=user.id, **data)
    db.add(account)
    db.flush()
    db.add(LedgerEntry(account_id=account.id, kind="deposit", amount=initial, memo="initial"))
    audit(db, user.id, "paper_account.created", "paper_account", account.id, initial=initial)
    db.flush()
    return account


def transfer(db: Session, account: PaperAccount, amount: Decimal, kind: str) -> None:
    if kind == "withdrawal":
        v = value_account(db, account)
        if v.equity is None:
            raise UnavailableError("market_data_unavailable", "positions cannot be valued right now")
        free = min(v.balance, v.equity - (v.gross_exposure or ZERO) / account.max_leverage)
        if amount > free:
            raise ValidationError(
                "insufficient_funds",
                "not enough free balance",
                field="amount",
                available=str(max(free, ZERO)),
            )
    db.add(LedgerEntry(account_id=account.id, kind=kind, amount=amount if kind == "deposit" else -amount))
    db.flush()


# --- orders --------------------------------------------------------------------------------


def _event(db: Session, thesis_id: uuid.UUID | None, kind: str, **detail: Any) -> None:
    if thesis_id:
        db.add(DecisionEvent(thesis_id=thesis_id, kind=kind, detail=jsonable(detail)))


def place_order(
    db: Session, user: User, account: PaperAccount, instrument: Instrument, data: dict[str, Any]
) -> PaperOrder:
    """Validate and store an order, then try to execute it immediately. The account must be locked."""
    key = data.get("client_key")
    if key:
        existing = db.scalar(
            select(PaperOrder).where(PaperOrder.account_id == account.id, PaperOrder.client_key == key)
        )
        if existing:
            return existing  # a repeated submission is the same order
    if account.archived:
        raise ConflictError("account_archived", "this account is archived")
    if instrument.status != "trading":
        raise ConflictError("instrument_halted", "this instrument is not trading")
    spec, qty = instrument.spec, data["quantity"]
    if not is_multiple(qty, spec.quantity_step):
        raise ValidationError(
            "quantity_step",
            "quantity is not a multiple of the step",
            field="quantity",
            step=str(spec.quantity_step),
        )
    if qty < spec.min_quantity:
        raise ValidationError(
            "below_min_quantity",
            "quantity is below the minimum",
            field="quantity",
            min_quantity=str(spec.min_quantity),
        )
    for name in ("limit_price", "stop_price", "stop_loss", "take_profit"):
        if data.get(name) is not None and not is_multiple(data[name], spec.tick_size):
            raise ValidationError(
                "tick_size",
                "price is not a multiple of the tick size",
                field=name,
                tick_size=str(spec.tick_size),
            )
    required = {
        "market": (), "limit": ("limit_price",), "stop": ("stop_price",), "stop_limit": ("limit_price", "stop_price"),
    }[data["type"]]  # fmt: skip
    for name in ("limit_price", "stop_price"):
        if (data.get(name) is not None) != (name in required):
            raise ValidationError("order_price", "the price fields do not match the order type", field=name)

    quote = get_quote(db, instrument)  # raises when there is no data at all
    if data["type"] == "market" and not quote.tradable:
        raise UnavailableError(
            "market_not_tradable", "no live quote: new executions are paused", freshness=quote.freshness
        )
    buy = data["side"] == "buy"
    if (
        data["type"] == "stop_limit"
        and (data["limit_price"] < data["stop_price"]) == buy
        and data["limit_price"] != data["stop_price"]
    ):
        # A buy limit under its own stop could only fill after the price has turned back.
        raise ValidationError(
            "stop_limit_order", "the limit must be at or beyond the stop", field="limit_price"
        )
    reference = (
        data.get("limit_price") or data.get("stop_price") or (quote.ask if buy else quote.bid) or quote.last
    )
    if qty * reference * spec.multiplier < spec.min_notional:
        raise ValidationError(
            "below_min_notional",
            "order value is below the minimum",
            field="quantity",
            min_notional=str(spec.min_notional),
        )
    direction = 1 if buy else -1
    for name, side in (("stop_loss", -1), ("take_profit", 1)):
        if data.get(name) is not None and (data[name] - reference) * direction * side <= 0:
            code = "stop_wrong_side" if name == "stop_loss" else "target_wrong_side"
            raise ValidationError(code, f"{name} is on the wrong side of the order price", field=name)
    if thesis_id := data.get("thesis_id"):
        _check_thesis(db, user.id, thesis_id, instrument, data)
    position = _position(db, account.id, instrument.id)
    if data.get("reduce_only") and not _reduces(position, data["side"]):
        raise ValidationError("reduce_only", "there is no position to reduce", field="reduce_only")
    if not data.get("reduce_only"):
        _check_buying_power(db, account, instrument, data["side"], qty, reference)

    order = PaperOrder(account_id=account.id, instrument_id=instrument.id, instrument=instrument, **data)
    db.add(order)
    db.flush()
    _event(
        db,
        order.thesis_id,
        "order_placed",
        order_id=order.id,
        side=order.side,
        type=order.type,
        quantity=qty,
        reference_price=reference,
    )
    process_order(db, account, order, quote)
    db.flush()
    db.refresh(order)
    return order


def _check_thesis(
    db: Session, user_id: uuid.UUID, thesis_id: uuid.UUID, instrument: Instrument, data: dict[str, Any]
) -> None:
    thesis = db.scalar(select(TradeThesis).where(TradeThesis.id == thesis_id, TradeThesis.user_id == user_id))
    if thesis is None:
        raise NotFoundError("decision")
    if thesis.status != "committed":
        raise ConflictError("decision_not_committed", "commit the decision before ordering from it")
    if thesis.instrument_id != instrument.id or (thesis.direction == "long") != (data["side"] == "buy"):
        raise ValidationError("decision_mismatch", "the order does not match the decision", field="thesis_id")
    if db.scalar(
        select(PaperOrder.id).where(
            PaperOrder.thesis_id == thesis_id,
            PaperOrder.parent_id.is_(None),
            PaperOrder.status.not_in(("canceled", "rejected")),
        )
    ):
        raise ConflictError("decision_already_ordered", "this decision already has an order")


def _position(db: Session, account_id: uuid.UUID, instrument_id: uuid.UUID) -> PaperPosition | None:
    return db.scalar(
        select(PaperPosition).where(
            PaperPosition.account_id == account_id,
            PaperPosition.instrument_id == instrument_id,
            PaperPosition.closed_at.is_(None),
        )
    )


def _reduces(position: PaperPosition | None, side: str) -> bool:
    return position is not None and (position.quantity > 0) == (side == "sell")


def _check_buying_power(
    db: Session, account: PaperAccount, instrument: Instrument, side: str, qty: Decimal, price: Decimal
) -> None:
    """Exposure after the order must stay within equity x leverage. Pure reductions always pass."""
    v = value_account(db, account)
    if v.equity is None or v.gross_exposure is None:
        raise UnavailableError("market_data_unavailable", "positions cannot be valued right now")
    held = next((i.row.quantity for i in v.positions if i.row.instrument_id == instrument.id), ZERO)
    after = held + (qty if side == "buy" else -qty)
    rate = convert(db, instrument.quote_currency, account.currency).rate
    added = max(abs(after) - abs(held), ZERO) * price * instrument.spec.multiplier * rate
    fee = qty * price * instrument.spec.multiplier * rate * account.fee_rate
    if added > 0 and v.gross_exposure + added + fee > v.equity * account.max_leverage:
        raise ValidationError(
            "insufficient_buying_power",
            "the order exceeds the account's buying power",
            field="quantity",
            available=str(store(v.equity * account.max_leverage - v.gross_exposure)),
            required=str(store(added + fee)),
        )


def process_order(db: Session, account: PaperAccount, order: PaperOrder, quote: QuoteView) -> bool:
    """Evaluate one active order against one quote. Returns True when something was filled."""
    if order.status not in ACTIVE or not quote.tradable:
        return False
    remaining = order.quantity - order.filled_quantity
    if order.reduce_only:
        position = _position(db, account.id, order.instrument_id)
        if not _reduces(position, order.side):
            _finish(db, order, "canceled", "position_closed")
            return False
        assert position is not None
        remaining = min(remaining, abs(position.quantity))
    spec = order.instrument.spec
    model = ExecutionModel(account.fee_rate, account.slippage_bps, account.participation)
    result = evaluate_order(
        OrderState(order.side, order.type, remaining, order.limit_price, order.stop_price, order.triggered),  # type: ignore[arg-type]
        MarketQuote(quote.bid, quote.ask, quote.last, quote.volume_24h),
        model, tick=spec.tick_size, step=spec.quantity_step, multiplier=spec.multiplier,
    )  # fmt: skip
    order.triggered = result.triggered
    if result.fill is None:
        return False
    if not order.reduce_only:
        try:
            _check_buying_power(
                db, account, order.instrument, order.side, result.fill.quantity, result.fill.price
            )
        except ValidationError as exc:
            _finish(db, order, "rejected" if order.filled_quantity == 0 else "canceled", exc.code)
            return False
    _execute(db, account, order, result.fill, quote)
    return True


def _finish(db: Session, order: PaperOrder, status: str, reason: str) -> None:
    order.status = transition(order.status, status)
    order.status_reason = reason
    _event(db, order.thesis_id, f"order_{status}", order_id=order.id, reason=reason)


def _execute(db: Session, account: PaperAccount, order: PaperOrder, fill: Fill, quote: QuoteView) -> None:
    rate = convert(db, order.instrument.quote_currency, account.currency)
    provenance = {
        "quote_source": quote.source, "quote_ts": quote.provider_ts, "bid": quote.bid, "ask": quote.ask, "last": quote.last,
        "reference_price": fill.reference_price, "fx_source": rate.source, "fx_as_of": rate.as_of,
    }  # fmt: skip
    assumptions = jsonable({**fill.assumptions, **provenance})
    # A fill that flips the position is booked as a close plus an open, so each has its own trade.
    position = _position(db, account.id, order.instrument_id)
    parts = [fill.quantity]
    if position is not None and _reduces(position, order.side) and fill.quantity > abs(position.quantity):
        parts = [abs(position.quantity), fill.quantity - abs(position.quantity)]
    for quantity in parts:
        _book(db, account, order, fill, quantity, rate.rate, assumptions)
    order.filled_quantity = store(order.filled_quantity + fill.quantity)
    order.status = transition(
        order.status, "filled" if order.filled_quantity >= order.quantity else "partially_filled"
    )
    db.flush()
    if order.parent_id is None and not order.reduce_only:
        _sync_brackets(db, account, order)
    db.flush()
    notify(
        db, account.user_id, "paper_fill", dedupe=f"fill:{order.id}:{order.filled_quantity}", symbol=order.instrument.symbol,
        side=order.side, quantity=fill.quantity, price=fill.price, account_id=account.id,
    )  # fmt: skip


def _book(
    db: Session,
    account: PaperAccount,
    order: PaperOrder,
    fill: Fill,
    quantity: Decimal,
    rate: Decimal,
    assumptions: dict[str, Any],
) -> None:
    now, multiplier = utcnow(), order.instrument.spec.multiplier
    share = quantity / fill.quantity
    fee = store(fill.fee * share)
    row = _position(db, account.id, order.instrument_id)
    before = Position(row.quantity, row.average_price) if row else Position()
    after, realised = apply_fill(before, order.side, quantity, fill.price, multiplier)  # type: ignore[arg-type]
    realised = store(realised)
    execution = PaperExecution(
        account_id=account.id, order_id=order.id, instrument_id=order.instrument_id, side=order.side, quantity=quantity,
        price=fill.price, fee=fee, realised_pnl=realised, slippage_cost=store(fill.slippage_cost * share), fx_rate=store(rate),
        executed_at=now, assumptions=assumptions,
    )  # fmt: skip
    db.add(execution)
    db.flush()
    if fee > 0:
        db.add(
            LedgerEntry(
                account_id=account.id, kind="fee", amount=-store(fee * rate), execution_id=execution.id
            )
        )
    if realised != 0:
        db.add(
            LedgerEntry(
                account_id=account.id,
                kind="realised_pnl",
                amount=store(realised * rate),
                execution_id=execution.id,
            )
        )
    if row is None:
        row = PaperPosition(
            account_id=account.id, instrument_id=order.instrument_id, instrument=order.instrument, thesis_id=order.thesis_id,
            quantity=ZERO, average_price=ZERO, realised_pnl=ZERO, fees=ZERO, opened_at=now,
        )  # fmt: skip
        db.add(row)
    row.quantity = store(after.quantity)
    row.average_price = store(after.average_price) if after.quantity else row.average_price
    row.realised_pnl += realised
    row.fees += fee
    _event(db, row.thesis_id, "fill", order_id=order.id, side=order.side, quantity=quantity, price=fill.price, fee=fee,
           realised_pnl=realised, slippage=fill.slippage_cost * share)  # fmt: skip
    if after.quantity == 0:
        row.closed_at = now
    _journal(db, account, order, row, execution)
    if after.quantity == 0:
        _cancel_reducers(db, account.id, order)
        _event(db, row.thesis_id, "position_closed", realised_pnl=row.realised_pnl, fees=row.fees)
        if row.thesis_id and (thesis := db.get(TradeThesis, row.thesis_id)):
            thesis.status = "closed"
        notify(
            db, account.user_id, "paper_position_closed", severity="success" if row.realised_pnl > row.fees else "info",
            dedupe=f"position:{row.id}", symbol=order.instrument.symbol, pnl=row.realised_pnl - row.fees,
            currency=order.instrument.quote_currency, trade_id=row.trade_id,
        )  # fmt: skip


def _journal(
    db: Session, account: PaperAccount, order: PaperOrder, position: PaperPosition, execution: PaperExecution
) -> None:
    """Mirror the position into the journal, so paper and manual trades share one analysis path."""
    user = db.get_one(User, account.user_id)
    if position.trade_id is None:
        thesis = db.get(TradeThesis, position.thesis_id) if position.thesis_id else None
        trade = Trade(
            user_id=user.id, instrument_id=order.instrument_id, instrument=order.instrument, source="paper",
            direction="long" if position.quantity > 0 else "short", status="open", quantity=execution.quantity,
            entry_price=execution.price, opened_at=execution.executed_at, multiplier=order.instrument.spec.multiplier,
            quote_currency=order.instrument.quote_currency, base_currency=user.base_currency, fees=ZERO,
            stop_loss=order.stop_loss, take_profit=order.take_profit, paper_account_id=account.id, thesis_id=position.thesis_id,
            violated_rules=[], executions=[], tags=[],
        )  # fmt: skip
        if thesis is not None:
            _copy_thesis(db, thesis, trade)
        db.add(trade)
        db.flush()
        position.trade_id = trade.id
    else:
        trade = db.get_one(Trade, position.trade_id)
    trade.executions.append(
        Execution(
            side=execution.side,
            quantity=execution.quantity,
            price=execution.price,
            fee=execution.fee,
            executed_at=execution.executed_at,
        )
    )
    fills = [JournalFill(e.side, e.quantity, e.price, e.fee, e.executed_at) for e in trade.executions]
    for key, value in summarise_fills(trade.direction, fills).items():
        setattr(trade, key, value)
    if (
        trade.stop_loss is not None
        and (trade.entry_price - trade.stop_loss) * (1 if trade.direction == "long" else -1) <= 0
    ):
        trade.stop_loss = None  # slippage carried the entry past the planned stop
    recompute(db, trade, user.base_currency)
    db.flush()
    if trade.status == "closed":
        enqueue(db, "trade_enrich", trade_id=trade.id)
        enqueue(db, "learning_refresh", user_id=user.id)


def _copy_thesis(db: Session, thesis: TradeThesis, trade: Trade) -> None:
    from backend.modules.strategies.models import StrategyVersion

    trade.timeframe = thesis.timeframe
    trade.entry_rationale = "\n\n".join(x for x in (thesis.thesis, thesis.entry_rationale) if x)
    trade.emotion = thesis.emotional_state
    if thesis.strategy_version_id and (version := db.get(StrategyVersion, thesis.strategy_version_id)):
        trade.strategy_id = version.strategy_id
    if thesis.snapshot:
        rules = next((c for c in thesis.snapshot.checks if c.code == "user_rules"), None)
        violated = rules.params.get("violated", []) if rules else []
        limits = [
            c.code for c in thesis.snapshot.checks
            if c.status == "fail" and c.code in ("risk_within_limit", "daily_loss_limit", "leverage_within_limit", "open_positions_limit")
        ]  # fmt: skip
        trade.violated_rules = [r["name"] for r in violated] + limits
        trade.rule_compliant = not trade.violated_rules


def _sync_brackets(db: Session, account: PaperAccount, parent: PaperOrder) -> None:
    """Keep protective reduce-only orders sized to what the parent has actually filled."""
    children = {c.type: c for c in db.scalars(select(PaperOrder).where(PaperOrder.parent_id == parent.id))}
    side = "sell" if parent.side == "buy" else "buy"
    for kind, price, column in (
        ("stop", parent.stop_loss, "stop_price"),
        ("limit", parent.take_profit, "limit_price"),
    ):
        if price is None:
            continue
        child = children.get(kind)
        if child is None:
            db.add(
                PaperOrder(
                    account_id=account.id, instrument_id=parent.instrument_id, thesis_id=parent.thesis_id, side=side, type=kind,
                    quantity=parent.filled_quantity, reduce_only=True, parent_id=parent.id, **{column: price},
                )
            )  # fmt: skip
        elif child.status in ACTIVE:
            child.quantity = parent.filled_quantity


def _cancel_reducers(db: Session, account_id: uuid.UUID, current: PaperOrder) -> None:
    """After a position closes, nothing may be left that would act on it, or reopen it."""
    if current.parent_id and (parent := db.get(PaperOrder, current.parent_id)) and parent.status in ACTIVE:
        _finish(db, parent, "canceled", "position_closed")
    rows = db.scalars(
        select(PaperOrder).where(
            PaperOrder.account_id == account_id, PaperOrder.instrument_id == current.instrument_id, PaperOrder.reduce_only,
            PaperOrder.status.in_(ACTIVE), PaperOrder.id != current.id,
        )
    )  # fmt: skip
    for row in rows:
        _finish(db, row, "canceled", "position_closed")


def cancel_order(db: Session, account: PaperAccount, order_id: uuid.UUID) -> PaperOrder:
    order = db.scalar(
        select(PaperOrder).where(PaperOrder.id == order_id, PaperOrder.account_id == account.id)
    )
    if order is None:
        raise NotFoundError("order")
    _finish(db, order, "canceled", "user")
    db.flush()
    db.refresh(order)
    return order


def close_position(db: Session, user: User, account: PaperAccount, position_id: uuid.UUID) -> PaperOrder:
    row = db.scalar(
        select(PaperPosition).where(
            PaperPosition.id == position_id,
            PaperPosition.account_id == account.id,
            PaperPosition.closed_at.is_(None),
        )
    )
    if row is None:
        raise NotFoundError("position")
    side = "sell" if row.quantity > 0 else "buy"
    data = {"side": side, "type": "market", "quantity": abs(row.quantity), "reduce_only": True}
    return place_order(db, user, account, row.instrument, data)


def run_engine(db_factory: Any) -> dict[str, int]:
    """Worker pass: evaluate active orders account by account, each account in its own transaction."""
    with db_factory() as db:
        accounts = list(
            db.scalars(select(PaperOrder.account_id).where(PaperOrder.status.in_(ACTIVE)).distinct())
        )
    filled = evaluated = paused = 0
    for account_id in accounts:
        try:
            with db_factory.begin() as db:
                account = db.scalar(
                    select(PaperAccount)
                    .where(PaperAccount.id == account_id)
                    .with_for_update(skip_locked=True)
                )
                if account is None:
                    continue
                orders = db.scalars(
                    select(PaperOrder)
                    .where(PaperOrder.account_id == account_id, PaperOrder.status.in_(ACTIVE))
                    # Stops before limits: when both could fill, assume the worse outcome.
                    .order_by(PaperOrder.type.in_(("stop", "stop_limit")).desc(), PaperOrder.created_at)
                ).all()
                for order in orders:
                    evaluated += 1
                    try:
                        quote = get_quote(db, order.instrument)
                        if not quote.tradable:
                            paused += 1
                            continue
                        filled += process_order(db, account, order, quote)
                    except UnavailableError:
                        paused += 1
        except Exception:
            log.exception("paper engine failed for one account", extra={"account_id": str(account_id)})
    return {"evaluated": evaluated, "filled": filled, "paused": paused}


# --- reconciliation ------------------------------------------------------------------------


def reconcile(db: Session, account: PaperAccount) -> dict[str, Any]:
    """Rebuild positions and cash from executions and compare them with the stored state."""
    issues: list[dict[str, Any]] = []
    executions = list(
        db.scalars(
            select(PaperExecution)
            .where(PaperExecution.account_id == account.id)
            .order_by(PaperExecution.executed_at, PaperExecution.created_at)
        )
    )
    rebuilt: dict[uuid.UUID, Position] = {}
    expected_cash = ZERO
    symbols: dict[uuid.UUID, str] = {}
    for e in executions:
        symbols[e.instrument_id] = e.instrument.symbol
        position, realised = apply_fill(
            rebuilt.get(e.instrument_id, Position()), e.side, e.quantity, e.price, e.instrument.spec.multiplier  # type: ignore[arg-type]
        )  # fmt: skip
        rebuilt[e.instrument_id] = position
        if abs(store(realised) - e.realised_pnl) > Decimal("1e-9"):
            issues.append(
                {
                    "code": "realised_pnl",
                    "symbol": e.instrument.symbol,
                    "expected": realised,
                    "stored": e.realised_pnl,
                }
            )
        expected_cash += store(e.realised_pnl * e.fx_rate) - store(e.fee * e.fx_rate)
    stored = {p.instrument_id: p for p in open_positions(db, account.id)}
    for instrument_id in rebuilt.keys() | stored.keys():
        want = rebuilt.get(instrument_id, Position())
        have = stored.get(instrument_id)
        quantity = have.quantity if have else ZERO
        if want.quantity != quantity or (
            have and abs(want.average_price - have.average_price) > Decimal("1e-9")
        ):
            issues.append(
                {
                    "code": "position",
                    "symbol": symbols.get(instrument_id),
                    "expected": want.quantity,
                    "stored": quantity,
                }
            )
    traded = db.scalar(
        select(func.coalesce(func.sum(LedgerEntry.amount), 0)).where(
            LedgerEntry.account_id == account.id, LedgerEntry.kind.in_(("realised_pnl", "fee"))
        )
    )
    if abs((traded or ZERO) - expected_cash) > Decimal("1e-9"):
        issues.append({"code": "ledger", "expected": expected_cash, "stored": traded})
    filled = db.execute(
        select(PaperOrder.id, PaperOrder.filled_quantity, func.coalesce(func.sum(PaperExecution.quantity), 0))
        .outerjoin(PaperExecution, PaperExecution.order_id == PaperOrder.id)
        .where(PaperOrder.account_id == account.id)
        .group_by(PaperOrder.id)
    )
    for order_id, have_qty, sum_qty in filled:
        if have_qty != sum_qty:
            issues.append(
                {"code": "order_fill", "order_id": order_id, "expected": sum_qty, "stored": have_qty}
            )
    return {"ok": not issues, "checked_executions": len(executions), "issues": issues, "checked_at": utcnow()}
