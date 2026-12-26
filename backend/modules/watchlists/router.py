from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.api.deps import CurrentUser, Db
from backend.core.errors import ConflictError, NotFoundError, ValidationError
from backend.core.schemas import Dec, In, Ok, Out
from backend.modules.entitlements.service import check_count
from backend.modules.identity.models import User
from backend.modules.instruments.models import Instrument
from backend.modules.instruments.service import get_instrument
from backend.modules.watchlists import scanner
from backend.modules.watchlists.models import MarketSnapshot, Watchlist, WatchlistItem

router = APIRouter(prefix="/watchlists", tags=["watchlists"])
scanner_router = APIRouter(prefix="/scanner", tags=["scanner"])
MAX_ITEMS = 200
FAVOURITES = "Favourites"


class SnapshotOut(Out):
    timeframe: str
    price: Dec
    change: float
    change_5: float
    change_20: float
    volume_ratio: float | None
    volatility: float
    atr_fraction: float
    rsi: float | None
    adx: float | None
    score: float
    bias: str
    structure: str
    breakout: str
    unusual: list[Any]
    spark: list[Any]
    source_id: str
    freshness: str
    as_of: datetime
    computed_at: datetime


class RowOut(Out):
    instrument_id: uuid.UUID
    symbol: str
    name: str
    asset_class: str
    quote_currency: str
    source_id: str | None
    snapshot: SnapshotOut | None


class WatchlistOut(Out):
    id: uuid.UUID
    name: str
    is_favourites: bool
    items: list[RowOut]


class NameIn(In):
    name: Annotated[str, Field(min_length=1, max_length=60)]


class ItemsIn(In):
    instrument_ids: Annotated[list[uuid.UUID], Field(max_length=MAX_ITEMS)]


def _row(i: Instrument, s: MarketSnapshot | None) -> RowOut:
    return RowOut(
        instrument_id=i.id, symbol=i.symbol, name=i.name, asset_class=i.asset_class, quote_currency=i.quote_currency,
        source_id=i.source_id, snapshot=SnapshotOut.model_validate(s) if s else None,
    )  # fmt: skip


def _out(db: Session, lists: list[Watchlist]) -> list[WatchlistOut]:
    ids = {x.instrument_id for w in lists for x in w.items}
    found = {s.instrument_id: s for s in db.scalars(select(MarketSnapshot).where(MarketSnapshot.instrument_id.in_(ids), MarketSnapshot.timeframe == "1d"))}  # fmt: skip
    return [
        WatchlistOut(
            id=w.id, name=w.name, is_favourites=w.is_favourites,
            items=[_row(x.instrument, found.get(x.instrument_id)) for x in w.items],
        )
        for w in lists
    ]  # fmt: skip


def own(db: Session, user: User, watchlist_id: uuid.UUID) -> Watchlist:
    row = db.scalar(select(Watchlist).where(Watchlist.id == watchlist_id, Watchlist.user_id == user.id))
    if row is None:
        raise NotFoundError("watchlist")
    return row


def _free_name(db: Session, user: User, name: str, but: uuid.UUID | None = None) -> None:
    taken = db.scalar(select(Watchlist.id).where(Watchlist.user_id == user.id, Watchlist.name == name))
    if taken and taken != but:
        raise ConflictError("name_taken", "you already have one with this name", field="name")


def _count(db: Session, user: User) -> int:
    return db.scalar(select(func.count()).select_from(Watchlist).where(Watchlist.user_id == user.id)) or 0


@router.get("")
def list_watchlists(user: CurrentUser, db: Db) -> list[WatchlistOut]:
    rows = db.scalars(
        select(Watchlist).where(Watchlist.user_id == user.id)
        .order_by(Watchlist.is_favourites.desc(), Watchlist.created_at)
    )  # fmt: skip
    return _out(db, list(rows))


@router.post("", status_code=201)
def create(body: NameIn, user: CurrentUser, db: Db) -> WatchlistOut:
    check_count(db, user.id, "watchlists", _count(db, user))
    _free_name(db, user, body.name)
    row = Watchlist(user_id=user.id, name=body.name)
    db.add(row)
    db.flush()
    return _out(db, [row])[0]


@router.patch("/{watchlist_id}")
def rename(watchlist_id: uuid.UUID, body: NameIn, user: CurrentUser, db: Db) -> WatchlistOut:
    row = own(db, user, watchlist_id)
    _free_name(db, user, body.name, row.id)
    row.name = body.name
    db.flush()
    return _out(db, [row])[0]


@router.delete("/{watchlist_id}")
def remove(watchlist_id: uuid.UUID, user: CurrentUser, db: Db) -> Ok:
    db.delete(own(db, user, watchlist_id))
    return Ok()


@router.put("/{watchlist_id}/items")
def set_items(watchlist_id: uuid.UUID, body: ItemsIn, user: CurrentUser, db: Db) -> WatchlistOut:
    """Replaces the whole list, in this order."""
    row = own(db, user, watchlist_id)
    ids = list(dict.fromkeys(body.instrument_ids))
    present = {x.instrument_id: x for x in row.items}
    for i in ids:
        if i not in present:
            get_instrument(db, user.id, i)  # 404 for someone else's instrument
    row.items = [
        _moved(present[i], n) if i in present else WatchlistItem(instrument_id=i, position=n)
        for n, i in enumerate(ids)
    ]
    db.flush()
    db.expire(row)
    return _out(db, [row])[0]


def _moved(item: WatchlistItem, position: int) -> WatchlistItem:
    item.position = position
    return item


@router.put("/favourites/{instrument_id}")
def favourite(instrument_id: uuid.UUID, user: CurrentUser, db: Db) -> Ok:
    get_instrument(db, user.id, instrument_id)
    # The user row serialises two clicks that would both create the list.
    db.execute(select(User.id).where(User.id == user.id).with_for_update())
    row = db.scalar(select(Watchlist).where(Watchlist.user_id == user.id, Watchlist.is_favourites))
    if row is None:
        name = FAVOURITES
        while db.scalar(select(Watchlist.id).where(Watchlist.user_id == user.id, Watchlist.name == name)):
            name += " *"
        row = Watchlist(user_id=user.id, name=name, is_favourites=True)
        db.add(row)
        db.flush()
    if len(row.items) >= MAX_ITEMS:
        raise ValidationError("too_many_items", "this list is full", max=MAX_ITEMS)
    if all(x.instrument_id != instrument_id for x in row.items):
        row.items.append(WatchlistItem(instrument_id=instrument_id, position=max((x.position for x in row.items), default=-1) + 1))  # fmt: skip
    return Ok()


@router.delete("/favourites/{instrument_id}")
def unfavourite(instrument_id: uuid.UUID, user: CurrentUser, db: Db) -> Ok:
    row = db.scalar(select(Watchlist).where(Watchlist.user_id == user.id, Watchlist.is_favourites))
    if row is not None:
        row.items = [x for x in row.items if x.instrument_id != instrument_id]
    return Ok()


class ScanOut(Out):
    items: list[RowOut]
    total_measured: int
    oldest: datetime | None


@scanner_router.get("")
def scan(
    user: CurrentUser, db: Db, timeframe: Literal["1h", "1d"] = "1d", asset_class: Annotated[str | None, Query(max_length=20)] = None,
    watchlist_id: uuid.UUID | None = None, bias: Literal["bullish", "bearish", "neutral"] | None = None,
    breakout: Literal["breakout_up", "breakout_down", "inside_range"] | None = None, unusual: bool = False,
    change_min: float | None = None, change_max: float | None = None, volume_ratio_min: float | None = None,
    volatility_min: float | None = None, volatility_max: float | None = None,
    rsi_min: float | None = None, rsi_max: float | None = None,
    sort: scanner.Sort = "score", descending: bool = True,
) -> ScanOut:  # fmt: skip
    """Filters over the latest readings. ``oldest`` tells how old the oldest answer is."""
    if watchlist_id:
        own(db, user, watchlist_id)
    rows = scanner.scan(
        db, user.id, timeframe=timeframe, asset_class=asset_class, watchlist_id=watchlist_id, bias=bias, breakout=breakout,
        unusual=unusual, sort=sort, descending=descending, change_min=change_min, change_max=change_max,
        volume_ratio_min=volume_ratio_min, volatility_min=volatility_min, volatility_max=volatility_max,
        rsi_min=rsi_min, rsi_max=rsi_max,
    )  # fmt: skip
    total = scanner.scan(db, user.id, timeframe=timeframe) if len(rows) < 500 else rows
    return ScanOut(
        items=[_row(i, s) for s, i in rows],
        total_measured=len(total),
        oldest=min((s.computed_at for s, _ in rows), default=None),
    )
