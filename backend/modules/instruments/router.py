from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import Field, model_validator
from sqlalchemy.exc import IntegrityError

from backend.api.deps import CurrentUser, Db, ip_limit
from backend.core.clock import utcnow
from backend.core.errors import ConflictError, NotFoundError
from backend.core.schemas import Currency, Dec, In, NonNegDec, Ok, Out, PosDec
from backend.modules.instruments import service
from backend.modules.instruments.models import Instrument
from backend.modules.market_data import calendars

router = APIRouter(prefix="/instruments", tags=["instruments"])
AssetClass = Literal["crypto", "forex", "stock", "etf", "index", "commodity", "future"]


class InstrumentOut(Out):
    id: uuid.UUID
    symbol: str
    name: str
    asset_class: str
    exchange: str
    exchange_name: str
    base_currency: str | None
    quote_currency: str
    status: str
    trading_hours: str
    market_open: bool | None
    source_id: str | None
    is_custom: bool
    multiplier: Dec
    tick_size: Dec
    quantity_step: Dec
    min_quantity: Dec
    min_notional: Dec
    spec_verified_at: datetime | None

    @classmethod
    def of(cls, i: Instrument) -> InstrumentOut:
        return cls(
            id=i.id, symbol=i.symbol, name=i.name, asset_class=i.asset_class, exchange=i.exchange.code,
            exchange_name=i.exchange.name, base_currency=i.base_asset.code if i.base_asset else None,
            quote_currency=i.quote_currency, status=i.status, trading_hours=i.exchange.calendar,
            market_open=calendars.is_open(i.exchange.calendar, utcnow()), source_id=i.source_id,
            is_custom=i.owner_id is not None, multiplier=i.spec.multiplier, tick_size=i.spec.tick_size,
            quantity_step=i.spec.quantity_step, min_quantity=i.spec.min_quantity, min_notional=i.spec.min_notional,
            spec_verified_at=i.spec.verified_at,
        )  # fmt: skip


class CustomIn(In):
    """Either a provider symbol (specs are fetched) or a fully manual definition."""

    source_id: Literal["coinbase", "kraken", "twelve_data"] | None = None
    source_symbol: str | None = Field(default=None, pattern=r"^[A-Za-z0-9.\-]{1,30}$")
    symbol: str | None = Field(default=None, pattern=r"^[A-Za-z0-9.\-_/]{1,40}$")
    name: str | None = Field(default=None, min_length=1, max_length=160)
    asset_class: AssetClass | None = None
    quote_currency: Currency | None = None
    multiplier: PosDec = Decimal(1)
    tick_size: PosDec = Decimal("0.01")
    quantity_step: PosDec = Decimal("0.00000001")
    min_quantity: NonNegDec = Decimal(0)
    min_notional: NonNegDec = Decimal(0)

    @model_validator(mode="after")
    def _shape(self) -> CustomIn:
        if self.source_id:
            if not self.source_symbol:
                raise ValueError("source_symbol is required with source_id")
        elif not (self.symbol and self.name and self.asset_class and self.quote_currency):
            raise ValueError("symbol, name, asset_class and quote_currency are required")
        return self


@router.get("")
def list_instruments(
    user: CurrentUser,
    db: Db,
    q: Annotated[str | None, Query(max_length=60)] = None,
    asset_class: AssetClass | None = None,
) -> list[InstrumentOut]:
    return [InstrumentOut.of(i) for i in service.search(db, user.id, q, asset_class)]


@router.get("/{instrument_id}")
def get_instrument(instrument_id: uuid.UUID, user: CurrentUser, db: Db) -> InstrumentOut:
    return InstrumentOut.of(service.get_instrument(db, user.id, instrument_id))


@router.post("", status_code=201, dependencies=[Depends(ip_limit("instrument", 60, 3600))])
def create_instrument(body: CustomIn, user: CurrentUser, db: Db) -> InstrumentOut:
    if body.source_id and body.source_symbol:
        row = service.create_from_provider(db, user.id, body.source_id, body.source_symbol.upper())
    else:
        assert body.symbol and body.name and body.asset_class and body.quote_currency
        row = service.create_custom(
            db, user.id, symbol=body.symbol.upper(), name=body.name, asset_class=body.asset_class,
            quote_currency=body.quote_currency, multiplier=body.multiplier, tick_size=body.tick_size,
            quantity_step=body.quantity_step, min_quantity=body.min_quantity, min_notional=body.min_notional,
        )  # fmt: skip
    return InstrumentOut.of(row)


@router.delete("/{instrument_id}")
def delete_instrument(instrument_id: uuid.UUID, user: CurrentUser, db: Db) -> Ok:
    row = service.get_instrument(db, user.id, instrument_id)
    if row.owner_id != user.id:
        raise NotFoundError("instrument")
    try:
        db.delete(row)
        db.flush()
    except IntegrityError as exc:
        raise ConflictError("in_use", "this instrument is used by your records") from exc
    return Ok()
