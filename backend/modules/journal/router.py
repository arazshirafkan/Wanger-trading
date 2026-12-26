from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from zoneinfo import available_timezones

from fastapi import APIRouter, Query, Response, UploadFile
from pydantic import Field, field_validator
from sqlalchemy import func, select

from backend.api.deps import CurrentUser, Db
from backend.core.config import get_settings
from backend.core.errors import NotFoundError, ValidationError
from backend.core.money import jsonable
from backend.core.platform_models import allow_purge, audit
from backend.core.schemas import Currency, Dec, In, NonNegDec, Ok, Out, Page, PosDec, UtcDatetime
from backend.core.storage import storage
from backend.modules.entitlements.service import consume
from backend.modules.instruments.router import AssetClass
from backend.modules.instruments.service import get_instrument
from backend.modules.journal import attachments, importer, service
from backend.modules.journal.models import Attachment, ImportBatch, Tag, Trade, TradeRevision
from backend.modules.market_data.router import Timeframe

router = APIRouter(prefix="/journal", tags=["journal"])
Emotion = Literal["calm", "confident", "anxious", "fearful", "greedy", "frustrated", "bored", "fomo"]
Text = Annotated[str, Field(max_length=20_000)]


class ExecutionIn(In):
    side: Literal["buy", "sell"]
    quantity: PosDec
    price: PosDec
    fee: NonNegDec = Decimal(0)
    executed_at: UtcDatetime


class TradeFields(In):
    stop_loss: PosDec | None = None
    take_profit: PosDec | None = None
    exit_price: PosDec | None = None
    closed_at: UtcDatetime | None = None
    timeframe: Timeframe | None = None
    setup: str | None = Field(default=None, max_length=80)
    group_name: str | None = Field(default=None, max_length=80)
    strategy_id: uuid.UUID | None = None
    entry_rationale: Text = ""
    exit_rationale: Text = ""
    notes: Text = ""
    emotion: Emotion | None = None
    rule_compliant: bool | None = None


class TradeIn(TradeFields):
    """Give either executions, or quantity + entry_price + opened_at."""

    instrument_id: uuid.UUID
    direction: Literal["long", "short"]
    quantity: PosDec | None = None
    entry_price: PosDec | None = None
    opened_at: UtcDatetime | None = None
    fees: NonNegDec = Decimal(0)
    tags: list[str] = Field(default=[], max_length=20)
    executions: list[ExecutionIn] = Field(default=[], max_length=200)


class TradePatch(TradeFields):
    direction: Literal["long", "short"] | None = None
    quantity: PosDec | None = None
    entry_price: PosDec | None = None
    opened_at: UtcDatetime | None = None
    fees: NonNegDec | None = None
    tags: list[str] | None = Field(default=None, max_length=20)


class ExecutionOut(Out):
    side: str
    quantity: Dec
    price: Dec
    fee: Dec
    executed_at: datetime


class AttachmentOut(Out):
    id: uuid.UUID
    filename: str
    content_type: str
    size: int
    created_at: datetime


class TradeOut(Out):
    id: uuid.UUID
    instrument_id: uuid.UUID
    symbol: str
    asset_class: str
    source: str
    direction: str
    status: str
    quantity: Dec
    entry_price: Dec
    exit_price: Dec | None
    stop_loss: Dec | None
    take_profit: Dec | None
    fees: Dec
    opened_at: datetime
    closed_at: datetime | None
    multiplier: Dec
    gross_pnl: Dec | None
    net_pnl: Dec | None
    net_pnl_base: Dec | None
    r_multiple: Dec | None
    quote_currency: str
    base_currency: str
    fx_rate: Dec | None
    timeframe: str | None
    setup: str | None
    group_name: str | None
    strategy_id: uuid.UUID | None
    strategy_name: str | None
    thesis_id: uuid.UUID | None
    entry_rationale: str
    exit_rationale: str
    notes: str
    emotion: str | None
    rule_compliant: bool | None
    violated_rules: list[Any]
    mae_r: Dec | None
    mfe_r: Dec | None
    regime: str | None
    tags: list[str]
    executions: list[ExecutionOut]
    attachments: list[AttachmentOut]

    @classmethod
    def of(cls, t: Trade) -> TradeOut:
        names = set(cls.model_fields) - {
            "symbol",
            "asset_class",
            "net_pnl_base",
            "strategy_name",
            "tags",
            "executions",
            "attachments",
        }
        return cls(
            **{n: getattr(t, n) for n in names},
            symbol=t.instrument.symbol,
            asset_class=t.instrument.asset_class,
            net_pnl_base=t.net_pnl * t.fx_rate if t.net_pnl is not None and t.fx_rate is not None else None,
            strategy_name=t.strategy.name if t.strategy else None,
            tags=[x.name for x in t.tags],
            executions=[ExecutionOut.model_validate(e) for e in t.executions],
            attachments=[AttachmentOut.model_validate(a) for a in t.attachments],
        )


class RevisionOut(Out):
    id: uuid.UUID
    created_at: datetime
    changes: dict[str, Any]


class Filters(In):
    q: str | None = Field(default=None, max_length=100)
    status: Literal["open", "closed"] | None = None
    direction: Literal["long", "short"] | None = None
    result: Literal["win", "loss"] | None = None
    source: Literal["manual", "import", "paper"] | None = None
    instrument_id: uuid.UUID | None = None
    strategy_id: uuid.UUID | None = None
    timeframe: Timeframe | None = None
    setup: str | None = None
    group_name: str | None = None
    tag: str | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None


class ListQuery(Filters):
    limit: int = Field(default=50, ge=1, le=200)
    offset: int = Field(default=0, ge=0)


@router.get("/trades")
def list_trades(user: CurrentUser, db: Db, f: Annotated[ListQuery, Query()]) -> Page[TradeOut]:
    query = service.trade_query(user.id, f.model_dump(exclude={"limit", "offset"}))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(Trade.opened_at.desc(), Trade.id).limit(f.limit).offset(f.offset))
    return Page(items=[TradeOut.of(t) for t in rows], total=total)


@router.get("/trades/export")
def export_trades(user: CurrentUser, db: Db, f: Annotated[Filters, Query()]) -> Response:
    rows = list(db.scalars(service.trade_query(user.id, f.model_dump()).order_by(Trade.opened_at)))
    audit(db, user.id, "journal.exported", "trade", count=len(rows))
    return Response(
        "\ufeff" + service.export_csv(rows),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="wanger-trades.csv"'},
    )


@router.post("/trades", status_code=201)
def create_trade(body: TradeIn, user: CurrentUser, db: Db) -> TradeOut:
    instrument = get_instrument(db, user.id, body.instrument_id)
    data = body.model_dump(exclude={"instrument_id", "tags", "executions"})
    fills = [service.Fill(e.side, e.quantity, e.price, e.fee, e.executed_at) for e in body.executions]
    trade = service.create_trade(db, user, instrument, data, fills=fills, tags=body.tags)
    db.refresh(trade)
    return TradeOut.of(trade)


@router.get("/trades/{trade_id}")
def get_trade(trade_id: uuid.UUID, user: CurrentUser, db: Db) -> TradeOut:
    return TradeOut.of(service.get_trade(db, user.id, trade_id))


@router.patch("/trades/{trade_id}")
def update_trade(trade_id: uuid.UUID, body: TradePatch, user: CurrentUser, db: Db) -> TradeOut:
    changes = body.model_dump(exclude_unset=True, exclude={"tags"})
    for key in ("direction", "quantity", "entry_price", "opened_at", "fees"):
        if key in changes and changes[key] is None:
            raise ValidationError("required", f"{key} is required", field=key)
    trade = service.get_trade(db, user.id, trade_id, lock=True)
    return TradeOut.of(service.update_trade(db, user, trade, changes, body.tags))


@router.delete("/trades/{trade_id}")
def delete_trade(trade_id: uuid.UUID, user: CurrentUser, db: Db) -> Ok:
    trade = service.get_trade(db, user.id, trade_id, lock=True)
    if trade.source == "paper":
        raise ValidationError("paper_locked", "simulated trades belong to the paper account history")
    keys = [a.storage_key for a in trade.attachments]
    audit(
        db, user.id, "trade.deleted", "trade", trade.id, symbol=trade.instrument.symbol, net_pnl=trade.net_pnl
    )
    allow_purge(db)  # the trade's own edit history goes with it
    db.delete(trade)
    db.commit()
    for key in keys:
        storage().delete(key)
    return Ok()


@router.get("/trades/{trade_id}/revisions")
def revisions(trade_id: uuid.UUID, user: CurrentUser, db: Db) -> list[RevisionOut]:
    service.get_trade(db, user.id, trade_id)
    rows = db.scalars(
        select(TradeRevision)
        .where(TradeRevision.trade_id == trade_id)
        .order_by(TradeRevision.created_at.desc())
    )
    return [RevisionOut.model_validate(r) for r in rows]


@router.get("/facets")
def facets(user: CurrentUser, db: Db) -> dict[str, list[str]]:
    def distinct(column: Any) -> list[str]:
        return list(
            db.scalars(
                select(column)
                .where(Trade.user_id == user.id, column.is_not(None))
                .distinct()
                .order_by(column)
            )
        )

    tags = list(db.scalars(select(Tag.name).where(Tag.user_id == user.id).order_by(Tag.name)))
    return {"tags": tags, "setups": distinct(Trade.setup), "groups": distinct(Trade.group_name)}


# --- attachments ---------------------------------------------------------------------------


def _read(file: UploadFile, limit: int) -> bytes:
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise ValidationError("file_size", "the file is empty or too large", field="file", max_bytes=limit)
    return data


@router.post("/trades/{trade_id}/attachments", status_code=201)
def upload_attachment(trade_id: uuid.UUID, file: UploadFile, user: CurrentUser, db: Db) -> AttachmentOut:
    trade = service.get_trade(db, user.id, trade_id)
    data = _read(file, get_settings().max_upload_bytes)
    return AttachmentOut.model_validate(attachments.add(db, trade, file.filename or "image", data))


def _attachment(db: Db, user_id: uuid.UUID, attachment_id: uuid.UUID) -> Attachment:
    row = db.scalar(select(Attachment).where(Attachment.id == attachment_id, Attachment.user_id == user_id))
    if row is None:
        raise NotFoundError("attachment")
    return row


@router.get("/attachments/{attachment_id}")
def download_attachment(attachment_id: uuid.UUID, user: CurrentUser, db: Db) -> Response:
    row = _attachment(db, user.id, attachment_id)
    return Response(
        storage().get(row.storage_key),
        media_type=row.content_type,
        headers={
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Cache-Control": "private, max-age=3600",
        },
    )


@router.delete("/attachments/{attachment_id}")
def delete_attachment(attachment_id: uuid.UUID, user: CurrentUser, db: Db) -> Ok:
    row = _attachment(db, user.id, attachment_id)
    key = row.storage_key
    db.delete(row)
    db.commit()
    storage().delete(key)
    return Ok()


# --- import --------------------------------------------------------------------------------


class ImportOptions(In):
    mapping: dict[str, str]
    date_format: Literal["auto", "dmy", "mdy"] = "auto"
    timezone: str = "UTC"
    decimal_comma: bool = False
    create_missing_class: AssetClass | None = None
    create_missing_currency: Currency | None = None
    skip_invalid: bool = False

    @field_validator("timezone")
    @classmethod
    def _zone(cls, v: str) -> str:
        if v not in available_timezones():
            raise ValueError("unknown timezone")
        return v

    def options(self) -> importer.Options:
        return importer.Options(
            self.date_format,
            self.timezone,
            self.decimal_comma,
            self.create_missing_class,
            self.create_missing_currency,
        )


class ImportOut(Out):
    id: uuid.UUID
    filename: str
    status: str
    created_at: datetime
    report: dict[str, Any]


class UploadOut(Out):
    id: uuid.UUID
    columns: list[str]
    delimiter: str
    rows: int
    preview: list[list[str]]
    mapping: dict[str, str]
    fields: list[str]
    required: list[str]


@router.post("/imports", status_code=201)
def upload_import(file: UploadFile, user: CurrentUser, db: Db) -> UploadOut:
    consume(db, user.id, "imports_per_day")
    text = importer.decode(_read(file, get_settings().max_upload_bytes))
    header, rows, delimiter = importer.read_table(text)
    batch = ImportBatch(
        user_id=user.id, filename=(file.filename or "import.csv")[:200], status="uploaded", content=text
    )
    db.add(batch)
    db.flush()
    return UploadOut(
        id=batch.id, columns=header, delimiter=delimiter, rows=len(rows), preview=[r[:40] for r in rows[:8]],
        mapping=importer.suggest_mapping(header), fields=list(importer.FIELDS), required=list(importer.REQUIRED),
    )  # fmt: skip


@router.post("/imports/{batch_id}/validate")
def validate_import(batch_id: uuid.UUID, body: ImportOptions, user: CurrentUser, db: Db) -> dict[str, Any]:
    batch = importer.get_batch(db, user.id, batch_id)
    if batch.content is None:
        raise ValidationError("import_finished", "this import was already completed")
    rows = importer.parse(db, user, batch.content, body.mapping, body.options())
    sample = [
        {"line": r.line, **{k: v for k, v in r.values.items() if k != "instrument"}}
        for r in rows
        if not r.errors
    ][:8]
    return {**importer.report(rows), "sample": jsonable(sample)}


@router.post("/imports/{batch_id}/commit")
def commit_import(batch_id: uuid.UUID, body: ImportOptions, user: CurrentUser, db: Db) -> dict[str, Any]:
    batch = importer.get_batch(db, user.id, batch_id, lock=True)
    result = importer.commit(db, user, batch, body.mapping, body.options(), body.skip_invalid)
    audit(db, user.id, "journal.imported", "import", batch.id, imported=result["imported"])
    return result


@router.get("/imports")
def list_imports(user: CurrentUser, db: Db) -> list[ImportOut]:
    rows = db.scalars(
        select(ImportBatch)
        .where(ImportBatch.user_id == user.id)
        .order_by(ImportBatch.created_at.desc())
        .limit(50)
    )
    return [ImportOut.model_validate(r) for r in rows]
