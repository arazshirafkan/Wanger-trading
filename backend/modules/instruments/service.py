from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.orm import Session

from backend.adapters.base import ProviderError
from backend.adapters.registry import providers
from backend.core.clock import utcnow
from backend.core.errors import ConflictError, NotFoundError, UnavailableError, ValidationError
from backend.modules.entitlements.service import check_count
from backend.modules.instruments.models import Asset, Exchange, Instrument, InstrumentSpecRow
from backend.modules.risk.domain import InstrumentSpec


def visible(user_id: uuid.UUID) -> ColumnElement[bool]:
    return or_(Instrument.owner_id.is_(None), Instrument.owner_id == user_id)


def get_instrument(db: Session, user_id: uuid.UUID, instrument_id: uuid.UUID) -> Instrument:
    row = db.scalar(select(Instrument).where(Instrument.id == instrument_id, visible(user_id)))
    if row is None:
        raise NotFoundError("instrument")
    return row


def search(db: Session, user_id: uuid.UUID, q: str | None, asset_class: str | None) -> list[Instrument]:
    query = select(Instrument).where(visible(user_id))
    if asset_class:
        query = query.where(Instrument.asset_class == asset_class)
    if q:
        term = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        query = query.where(or_(Instrument.symbol.ilike(f"%{term}%"), Instrument.name.ilike(f"%{term}%")))
    return list(db.scalars(query.order_by(Instrument.asset_class, Instrument.symbol).limit(500)))


def domain_spec(row: Instrument) -> InstrumentSpec:
    s = row.spec
    return InstrumentSpec(
        symbol=row.symbol,
        asset_class=row.asset_class,
        base_currency=row.base_asset.code if row.base_asset else None,
        quote_currency=row.quote_currency,
        multiplier=s.multiplier,
        tick_size=s.tick_size,
        quantity_step=s.quantity_step,
        min_quantity=s.min_quantity,
        min_notional=s.min_notional,
    )


def _check_new(db: Session, user_id: uuid.UUID, symbol: str) -> None:
    owned = db.scalar(select(func.count()).select_from(Instrument).where(Instrument.owner_id == user_id)) or 0
    check_count(db, user_id, "custom_instruments", owned)
    if db.scalar(select(Instrument.id).where(visible(user_id), Instrument.symbol == symbol)):
        raise ConflictError(
            "instrument_exists", "an instrument with this symbol already exists", field="symbol"
        )


def create_custom(
    db: Session, user_id: uuid.UUID, *, symbol: str, name: str, asset_class: str, quote_currency: str,
    multiplier: Decimal, tick_size: Decimal, quantity_step: Decimal, min_quantity: Decimal, min_notional: Decimal,
) -> Instrument:  # fmt: skip
    """A private instrument without market data, for the journal, risk sizing and manual portfolios."""
    _check_new(db, user_id, symbol)
    venue = db.scalars(select(Exchange).where(Exchange.code == "CUSTOM")).one()
    row = Instrument(
        owner_id=user_id, symbol=symbol, name=name, asset_class=asset_class, exchange_id=venue.id, quote_currency=quote_currency,
        spec=InstrumentSpecRow(
            multiplier=multiplier, tick_size=tick_size, quantity_step=quantity_step, min_quantity=min_quantity, min_notional=min_notional
        ),
    )  # fmt: skip
    db.add(row)
    db.flush()
    db.refresh(row)
    return row


PROVIDER_VENUE = {"coinbase": "COINBASE", "kraken": "KRAKEN", "twelve_data": "NASDAQ"}


def create_from_provider(db: Session, user_id: uuid.UUID, source_id: str, source_symbol: str) -> Instrument:
    """A private instrument whose specs are read from the provider, so nothing is typed by hand."""
    from backend.modules.market_data.service import call_provider

    provider = providers().get(source_id)
    if provider is None or source_id not in PROVIDER_VENUE:
        raise UnavailableError("provider_not_configured", "this provider is not available", source=source_id)
    try:
        found = call_provider(db, source_id, lambda: provider.get_instrument(source_symbol))
    except ProviderError as exc:
        raise ValidationError(
            "symbol_not_found",
            "the provider does not know this symbol",
            field="source_symbol",
            reason=str(exc),
        ) from exc
    _check_new(db, user_id, found.symbol)
    venue = db.scalars(select(Exchange).where(Exchange.code == PROVIDER_VENUE[source_id])).one()
    base = db.scalar(select(Asset).where(Asset.code == found.base)) if found.base else None
    row = Instrument(
        owner_id=user_id, symbol=found.symbol, name=found.name, asset_class=found.asset_class, exchange_id=venue.id,
        base_asset_id=base.id if base else None, quote_currency=found.quote, status=found.status, source_id=source_id,
        source_symbol=found.symbol,
        spec=InstrumentSpecRow(
            multiplier=Decimal(1), tick_size=found.tick_size, quantity_step=found.quantity_step,
            min_quantity=found.min_quantity, min_notional=found.min_notional, verified_at=utcnow(),
        ),
    )  # fmt: skip
    db.add(row)
    db.flush()
    db.refresh(row)
    return row


def sync_specs(db: Session) -> tuple[int, list[str]]:
    """Refresh tick, step and minimums of shared instruments from providers that publish them."""
    done, failed = 0, []
    for row in db.scalars(
        select(Instrument).where(
            Instrument.owner_id.is_(None), Instrument.source_id.in_(("coinbase", "kraken"))
        )
    ):
        provider = providers().get(row.source_id or "")
        if provider is None:
            continue
        try:
            p = provider.get_instrument(row.source_symbol or "")
        except ProviderError as exc:
            failed.append(f"{row.symbol}: {exc}")
            continue
        row.spec.tick_size, row.spec.quantity_step = p.tick_size, p.quantity_step
        row.spec.min_quantity, row.spec.min_notional = p.min_quantity, p.min_notional
        row.spec.verified_at, row.status = utcnow(), p.status
        done += 1
    return done, failed
