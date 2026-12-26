"""Drawings on a chart and saved chart arrangements."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import Field, model_validator
from sqlalchemy import func, select

from backend.api.deps import CurrentUser, Db
from backend.core.errors import ConflictError, NotFoundError
from backend.core.schemas import In, Ok, Out, PosDec, UtcDatetime
from backend.modules.analysis.service import parse_specs
from backend.modules.charts.models import ChartDrawing, ChartLayout
from backend.modules.entitlements.service import check_count
from backend.modules.instruments.service import get_instrument
from backend.modules.market_data.router import Timeframe

router = APIRouter(prefix="/charts", tags=["charts"])

Kind = Literal["trendline", "horizontal", "fib_retracement", "fib_extension", "rectangle", "note"]
POINTS: dict[str, int] = {
    "trendline": 2, "horizontal": 1, "fib_retracement": 2, "fib_extension": 3, "rectangle": 2, "note": 1,
}  # fmt: skip


class Point(In):
    ts: UtcDatetime
    price: PosDec


class DrawingIn(In):
    kind: Kind
    points: Annotated[list[Point], Field(min_length=1, max_length=3)]
    text: Annotated[str, Field(max_length=200)] = ""
    color: Literal["accent", "up", "down", "muted", "warn"] = "accent"

    @model_validator(mode="after")
    def _shape(self) -> DrawingIn:
        if len(self.points) != POINTS[self.kind]:
            raise ValueError(f"{self.kind} needs {POINTS[self.kind]} points")
        if self.kind == "note" and not self.text:
            raise ValueError("a note needs text")
        if self.kind.startswith("fib") and self.points[0].price == self.points[1].price:
            raise ValueError("the first two points must have different prices")
        return self


class DrawingOut(Out):
    id: uuid.UUID
    kind: str
    points: list[Point]
    text: str
    color: str
    updated_at: datetime


class Pane(In):
    instrument_id: uuid.UUID
    timeframe: Timeframe
    chart: Literal["candles", "bars", "line", "area"] = "candles"
    scale: Literal["linear", "log", "percent"] = "linear"
    volume: bool = True
    indicators: Annotated[list[Annotated[str, Field(max_length=60)]], Field(max_length=12)] = []

    @model_validator(mode="after")
    def _known(self) -> Pane:
        parse_specs(",".join(self.indicators))
        return self


class LayoutConfig(In):
    panes: Annotated[list[Pane], Field(min_length=1, max_length=4)]


class LayoutIn(In):
    name: Annotated[str, Field(min_length=1, max_length=60)]
    config: LayoutConfig


class LayoutOut(Out):
    id: uuid.UUID
    name: str
    config: LayoutConfig
    updated_at: datetime


def _drawing(db: Db, user_id: uuid.UUID, drawing_id: uuid.UUID) -> ChartDrawing:
    row = db.scalar(
        select(ChartDrawing).where(ChartDrawing.id == drawing_id, ChartDrawing.user_id == user_id)
    )
    if row is None:
        raise NotFoundError("drawing")
    return row


def _layout(db: Db, user_id: uuid.UUID, layout_id: uuid.UUID) -> ChartLayout:
    row = db.scalar(select(ChartLayout).where(ChartLayout.id == layout_id, ChartLayout.user_id == user_id))
    if row is None:
        raise NotFoundError("layout")
    return row


@router.get("/drawings/{instrument_id}")
def drawings(instrument_id: uuid.UUID, user: CurrentUser, db: Db) -> list[DrawingOut]:
    get_instrument(db, user.id, instrument_id)
    rows = db.scalars(
        select(ChartDrawing)
        .where(ChartDrawing.user_id == user.id, ChartDrawing.instrument_id == instrument_id)
        .order_by(ChartDrawing.created_at)
    )
    return [DrawingOut.model_validate(r) for r in rows]


@router.post("/drawings/{instrument_id}", status_code=201)
def draw(instrument_id: uuid.UUID, body: DrawingIn, user: CurrentUser, db: Db) -> DrawingOut:
    get_instrument(db, user.id, instrument_id)
    count = (
        db.scalar(select(func.count()).select_from(ChartDrawing).where(ChartDrawing.user_id == user.id)) or 0
    )
    check_count(db, user.id, "chart_drawings", count)
    row = ChartDrawing(user_id=user.id, instrument_id=instrument_id, **body.model_dump(mode="json"))
    db.add(row)
    db.flush()
    return DrawingOut.model_validate(row)


@router.put("/drawings/item/{drawing_id}")
def redraw(drawing_id: uuid.UUID, body: DrawingIn, user: CurrentUser, db: Db) -> DrawingOut:
    row = _drawing(db, user.id, drawing_id)
    for key, value in body.model_dump(mode="json").items():
        setattr(row, key, value)
    db.flush()
    db.refresh(row)
    return DrawingOut.model_validate(row)


@router.delete("/drawings/item/{drawing_id}")
def erase(drawing_id: uuid.UUID, user: CurrentUser, db: Db) -> Ok:
    db.delete(_drawing(db, user.id, drawing_id))
    return Ok()


@router.get("/layouts")
def layouts(user: CurrentUser, db: Db) -> list[LayoutOut]:
    rows = db.scalars(select(ChartLayout).where(ChartLayout.user_id == user.id).order_by(ChartLayout.name))
    return [LayoutOut.model_validate(r) for r in rows]


def _checked(db: Db, user_id: uuid.UUID, body: LayoutIn, but: uuid.UUID | None = None) -> None:
    for pane in body.config.panes:
        get_instrument(db, user_id, pane.instrument_id)
    taken = db.scalar(
        select(ChartLayout.id).where(ChartLayout.user_id == user_id, ChartLayout.name == body.name)
    )
    if taken and taken != but:
        raise ConflictError("name_taken", "you already have one with this name", field="name")


@router.post("/layouts", status_code=201)
def save_layout(body: LayoutIn, user: CurrentUser, db: Db) -> LayoutOut:
    count = (
        db.scalar(select(func.count()).select_from(ChartLayout).where(ChartLayout.user_id == user.id)) or 0
    )
    check_count(db, user.id, "chart_layouts", count)
    _checked(db, user.id, body)
    row = ChartLayout(user_id=user.id, name=body.name, config=body.config.model_dump(mode="json"))
    db.add(row)
    db.flush()
    return LayoutOut.model_validate(row)


@router.put("/layouts/{layout_id}")
def update_layout(layout_id: uuid.UUID, body: LayoutIn, user: CurrentUser, db: Db) -> LayoutOut:
    row = _layout(db, user.id, layout_id)
    _checked(db, user.id, body, row.id)
    row.name, row.config = body.name, body.config.model_dump(mode="json")
    db.flush()
    db.refresh(row)
    return LayoutOut.model_validate(row)


@router.delete("/layouts/{layout_id}")
def delete_layout(layout_id: uuid.UUID, user: CurrentUser, db: Db) -> Ok:
    db.delete(_layout(db, user.id, layout_id))
    return Ok()
