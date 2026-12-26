from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from pydantic import Field
from sqlalchemy import func, select

from backend.api.deps import CurrentUser, Db
from backend.core.money import jsonable
from backend.core.platform_models import audit
from backend.core.schemas import Currency, Dec, DecIn, In, Out, Page, PosDec
from backend.modules.entitlements.service import check_count
from backend.modules.instruments.service import get_instrument
from backend.modules.market_data.service import convert
from backend.modules.paper_trading import service
from backend.modules.paper_trading.models import (
    LedgerEntry,
    PaperAccount,
    PaperExecution,
    PaperOrder,
    PaperPosition,
)

router = APIRouter(prefix="/paper", tags=["paper trading"])
Rate = Annotated[DecIn, Field(ge=0, le=Decimal("0.05"))]


class ExecutionModelIn(In):
    name: str = Field(min_length=1, max_length=80)
    fee_rate: Rate = Decimal("0.001")
    slippage_bps: Annotated[DecIn, Field(ge=0, le=500)] = Decimal(2)
    participation: Annotated[DecIn, Field(gt=0, le=1)] = Decimal("0.1")
    max_leverage: Annotated[DecIn, Field(ge=1, le=100)] = Decimal(1)


class AccountIn(ExecutionModelIn):
    currency: Currency = "USD"
    initial_balance: Annotated[DecIn, Field(gt=0, le=Decimal("1e12"))]


class AccountPatch(In):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    fee_rate: Rate | None = None
    slippage_bps: Annotated[DecIn, Field(ge=0, le=500)] | None = None
    participation: Annotated[DecIn, Field(gt=0, le=1)] | None = None
    max_leverage: Annotated[DecIn, Field(ge=1, le=100)] | None = None
    archived: bool | None = None


class PositionOut(Out):
    id: uuid.UUID
    instrument_id: uuid.UUID
    symbol: str
    quote_currency: str
    quantity: Dec
    average_price: Dec
    realised_pnl: Dec
    fees: Dec
    opened_at: datetime
    closed_at: datetime | None
    thesis_id: uuid.UUID | None
    trade_id: uuid.UUID | None
    mark: Dec | None = None
    mark_ts: datetime | None = None
    freshness: str | None = None
    market_value: Dec | None = None
    unrealised_pnl: Dec | None = None

    @classmethod
    def of(cls, p: PaperPosition, v: service.ValuedPosition | None = None) -> PositionOut:
        return cls(
            id=p.id, instrument_id=p.instrument_id, symbol=p.instrument.symbol, quote_currency=p.instrument.quote_currency,
            quantity=p.quantity, average_price=p.average_price, realised_pnl=p.realised_pnl, fees=p.fees,
            opened_at=p.opened_at, closed_at=p.closed_at, thesis_id=p.thesis_id, trade_id=p.trade_id,
            mark=v.mark if v else None, mark_ts=v.mark_ts if v else None, freshness=v.freshness if v else None,
            market_value=v.market_value if v else None, unrealised_pnl=v.unrealised_pnl if v else None,
        )  # fmt: skip


class AccountOut(Out):
    id: uuid.UUID
    name: str
    currency: str
    fee_rate: Dec
    slippage_bps: Dec
    participation: Dec
    max_leverage: Dec
    archived: bool
    created_at: datetime
    balance: Dec
    equity: Dec | None
    unrealised_pnl: Dec | None
    gross_exposure: Dec | None
    buying_power: Dec | None
    net_deposits: Dec
    complete: bool
    positions: list[PositionOut]


class OrderIn(In):
    instrument_id: uuid.UUID
    side: Literal["buy", "sell"]
    type: Literal["market", "limit", "stop", "stop_limit"]
    quantity: PosDec
    limit_price: PosDec | None = None
    stop_price: PosDec | None = None
    stop_loss: PosDec | None = None
    take_profit: PosDec | None = None
    reduce_only: bool = False
    thesis_id: uuid.UUID | None = None
    client_key: str | None = Field(default=None, max_length=64)


class OrderOut(Out):
    id: uuid.UUID
    created_at: datetime
    instrument_id: uuid.UUID
    symbol: str
    thesis_id: uuid.UUID | None
    parent_id: uuid.UUID | None
    side: str
    type: str
    quantity: Dec
    filled_quantity: Dec
    limit_price: Dec | None
    stop_price: Dec | None
    stop_loss: Dec | None
    take_profit: Dec | None
    reduce_only: bool
    status: str
    status_reason: str | None

    @classmethod
    def of(cls, o: PaperOrder) -> OrderOut:
        return cls(
            symbol=o.instrument.symbol, **{n: getattr(o, n) for n in cls.model_fields if n != "symbol"}
        )


class ExecutionOut(Out):
    id: uuid.UUID
    order_id: uuid.UUID
    symbol: str
    side: str
    quantity: Dec
    price: Dec
    fee: Dec
    realised_pnl: Dec
    slippage_cost: Dec
    fx_rate: Dec
    executed_at: datetime
    assumptions: dict[str, Any]


class LedgerOut(Out):
    id: uuid.UUID
    created_at: datetime
    kind: str
    amount: Dec
    balance: Dec
    memo: str
    execution_id: uuid.UUID | None


class TransferIn(In):
    kind: Literal["deposit", "withdrawal"]
    amount: Annotated[DecIn, Field(gt=0, le=Decimal("1e12"))]


def _out(db: Db, a: PaperAccount) -> AccountOut:
    v = service.value_account(db, a)
    deposits = service.net_deposits(db, a.id)
    return AccountOut(
        id=a.id, name=a.name, currency=a.currency, fee_rate=a.fee_rate, slippage_bps=a.slippage_bps, participation=a.participation,
        max_leverage=a.max_leverage, archived=a.archived, created_at=a.created_at, balance=v.balance, equity=v.equity,
        unrealised_pnl=v.unrealised, gross_exposure=v.gross_exposure, buying_power=v.buying_power, net_deposits=deposits,
        complete=v.complete, positions=[PositionOut.of(p.row, p) for p in v.positions],
    )  # fmt: skip


@router.get("/accounts")
def list_accounts(user: CurrentUser, db: Db) -> list[AccountOut]:
    rows = db.scalars(
        select(PaperAccount)
        .where(PaperAccount.user_id == user.id)
        .order_by(PaperAccount.archived, PaperAccount.created_at)
    )
    return [_out(db, a) for a in rows]


@router.post("/accounts", status_code=201)
def create_account(body: AccountIn, user: CurrentUser, db: Db) -> AccountOut:
    count = (
        db.scalar(
            select(func.count())
            .select_from(PaperAccount)
            .where(PaperAccount.user_id == user.id, ~PaperAccount.archived)
        )
        or 0
    )
    check_count(db, user.id, "paper_accounts", count)
    if body.currency != user.base_currency:
        convert(db, body.currency, user.base_currency)  # refuse a currency that can never be converted
    account = service.create_account(
        db, user, body.model_dump(exclude={"initial_balance"}), body.initial_balance
    )
    service.record_equity(db, account)
    return _out(db, account)


@router.get("/accounts/{account_id}")
def get_account(account_id: uuid.UUID, user: CurrentUser, db: Db) -> AccountOut:
    return _out(db, service.get_account(db, user.id, account_id))


@router.patch("/accounts/{account_id}")
def update_account(account_id: uuid.UUID, body: AccountPatch, user: CurrentUser, db: Db) -> AccountOut:
    account = service.get_account(db, user.id, account_id, lock=True)
    changes = body.model_dump(exclude_none=True)
    for key, value in changes.items():
        setattr(account, key, value)
    audit(db, user.id, "paper_account.updated", "paper_account", account.id, **changes)
    db.flush()
    return _out(db, account)


@router.post("/accounts/{account_id}/transfers")
def transfer(account_id: uuid.UUID, body: TransferIn, user: CurrentUser, db: Db) -> AccountOut:
    account = service.get_account(db, user.id, account_id, lock=True)
    service.record_equity(
        db, account, force=True
    )  # the value just before, so the transfer is not mistaken for a result
    service.transfer(db, account, body.amount, body.kind)
    service.record_equity(db, account, force=True)
    return _out(db, account)


@router.post("/accounts/{account_id}/orders", status_code=201)
def place_order(account_id: uuid.UUID, body: OrderIn, user: CurrentUser, db: Db) -> OrderOut:
    account = service.get_account(db, user.id, account_id, lock=True)
    instrument = get_instrument(db, user.id, body.instrument_id)
    return OrderOut.of(
        service.place_order(db, user, account, instrument, body.model_dump(exclude={"instrument_id"}))
    )


@router.get("/accounts/{account_id}/orders")
def list_orders(
    account_id: uuid.UUID, user: CurrentUser, db: Db, active: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100, offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[OrderOut]:  # fmt: skip
    service.get_account(db, user.id, account_id)
    query = select(PaperOrder).where(PaperOrder.account_id == account_id)
    if active is not None:
        query = query.where(
            PaperOrder.status.in_(service.ACTIVE) if active else PaperOrder.status.not_in(service.ACTIVE)
        )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(PaperOrder.created_at.desc()).limit(limit).offset(offset))
    return Page(items=[OrderOut.of(o) for o in rows], total=total)


@router.post("/accounts/{account_id}/orders/{order_id}/cancel")
def cancel_order(account_id: uuid.UUID, order_id: uuid.UUID, user: CurrentUser, db: Db) -> OrderOut:
    account = service.get_account(db, user.id, account_id, lock=True)
    return OrderOut.of(service.cancel_order(db, account, order_id))


@router.post("/accounts/{account_id}/positions/{position_id}/close")
def close_position(account_id: uuid.UUID, position_id: uuid.UUID, user: CurrentUser, db: Db) -> OrderOut:
    account = service.get_account(db, user.id, account_id, lock=True)
    return OrderOut.of(service.close_position(db, user, account, position_id))


@router.get("/accounts/{account_id}/positions")
def position_history(account_id: uuid.UUID, user: CurrentUser, db: Db) -> list[PositionOut]:
    service.get_account(db, user.id, account_id)
    rows = db.scalars(
        select(PaperPosition)
        .where(PaperPosition.account_id == account_id, PaperPosition.closed_at.is_not(None))
        .order_by(PaperPosition.closed_at.desc())
        .limit(200)
    )
    return [PositionOut.of(p) for p in rows]


@router.get("/accounts/{account_id}/executions")
def list_executions(account_id: uuid.UUID, user: CurrentUser, db: Db) -> list[ExecutionOut]:
    service.get_account(db, user.id, account_id)
    rows = db.scalars(
        select(PaperExecution)
        .where(PaperExecution.account_id == account_id)
        .order_by(PaperExecution.executed_at.desc())
        .limit(200)
    )
    return [
        ExecutionOut(
            symbol=e.instrument.symbol,
            **{n: getattr(e, n) for n in ExecutionOut.model_fields if n != "symbol"},
        )
        for e in rows
    ]


@router.get("/accounts/{account_id}/ledger")
def ledger(account_id: uuid.UUID, user: CurrentUser, db: Db) -> list[LedgerOut]:
    """Newest first, with the running balance after each entry."""
    service.get_account(db, user.id, account_id)
    running = (
        func.sum(LedgerEntry.amount).over(order_by=(LedgerEntry.created_at, LedgerEntry.id)).label("balance")
    )
    rows = db.execute(
        select(LedgerEntry, running)
        .where(LedgerEntry.account_id == account_id)
        .order_by(LedgerEntry.created_at.desc(), LedgerEntry.id.desc())
        .limit(500)
    )
    return [
        LedgerOut(
            id=e.id,
            created_at=e.created_at,
            kind=e.kind,
            amount=e.amount,
            balance=b,
            memo=e.memo,
            execution_id=e.execution_id,
        )
        for e, b in rows
    ]


@router.get("/accounts/{account_id}/performance")
def performance(account_id: uuid.UUID, user: CurrentUser, db: Db) -> dict[str, Any]:
    account = service.get_account(db, user.id, account_id, lock=True)
    return dict(jsonable(service.performance(db, user, account)))


@router.get("/accounts/{account_id}/reconciliation")
def reconciliation(account_id: uuid.UUID, user: CurrentUser, db: Db) -> dict[str, Any]:
    account = service.get_account(db, user.id, account_id, lock=True)
    return dict(jsonable(service.reconcile(db, account)))
