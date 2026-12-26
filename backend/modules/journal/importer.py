"""CSV import: detect, preview, map, validate, then commit everything in one transaction."""

from __future__ import annotations

import csv
import hashlib
import io
import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.clock import utcnow
from backend.core.errors import AppError, ConflictError, ValidationError
from backend.core.money import MAX_ABS, plain
from backend.modules.identity.models import User
from backend.modules.instruments.models import Instrument
from backend.modules.instruments.service import create_custom, visible
from backend.modules.journal import service
from backend.modules.journal.models import ImportBatch, Trade

MAX_ROWS = 10_000
FIELDS: dict[str, tuple[str, ...]] = {
    "symbol": ("symbol", "ticker", "instrument", "pair", "market", "asset"),
    "direction": ("direction", "side", "type", "position", "long/short"),
    "quantity": ("quantity", "qty", "size", "amount", "volume", "units", "contracts", "shares", "lots"),
    "entry_price": ("entry_price", "entry price", "entry", "open price", "avg entry", "buy price"),
    "exit_price": ("exit_price", "exit price", "exit", "close price", "avg exit", "sell price"),
    "opened_at": (
        "opened_at",
        "open time",
        "entry time",
        "opened",
        "open date",
        "entry date",
        "date",
        "time",
    ),
    "closed_at": ("closed_at", "close time", "exit time", "closed", "close date", "exit date"),
    "stop_loss": ("stop_loss", "stop loss", "sl", "stop"),
    "take_profit": ("take_profit", "take profit", "tp", "target"),
    "fees": ("fees", "fee", "commission", "commissions", "cost"),
    "setup": ("setup", "pattern"),
    "timeframe": ("timeframe", "tf"),
    "tags": ("tags", "labels"),
    "notes": ("notes", "note", "comment", "comments", "description"),
}
REQUIRED = ("symbol", "direction", "quantity", "entry_price", "opened_at")
DIRECTIONS = {
    "long": "long",
    "buy": "long",
    "b": "long",
    "short": "short",
    "sell": "short",
    "s": "short",
    "خرید": "long",
    "فروش": "short",
}
DATE_FORMATS = {
    "auto": (),
    "dmy": ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y", "%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M", "%d.%m.%Y", "%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%d-%m-%Y"),
    "mdy": ("%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M", "%m/%d/%Y", "%m-%d-%Y %H:%M:%S", "%m-%d-%Y %H:%M", "%m-%d-%Y"),
}  # fmt: skip
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩٫", "01234567890123456789.")


@dataclass(slots=True)
class Options:
    date_format: str = "auto"
    timezone: str = "UTC"
    decimal_comma: bool = False
    create_missing_class: str | None = None
    create_missing_currency: str | None = None


@dataclass(slots=True)
class ParsedRow:
    line: int
    values: dict[str, Any] = field(default_factory=dict)
    errors: list[dict[str, Any]] = field(default_factory=list)
    duplicate: bool = False
    key: str = ""


def decode(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", "cp1252"):
        try:
            text = raw.decode(encoding)
        except UnicodeDecodeError:
            continue
        if "\x00" not in text:
            return text
    raise ValidationError("csv_encoding", "the file is not a readable text file", field="file")


def read_table(text: str) -> tuple[list[str], list[list[str]], str]:
    sample = text[:20_000]
    try:
        delimiter = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        delimiter = ","
    csv.field_size_limit(100_000)
    try:
        rows = [r for r in csv.reader(io.StringIO(text), delimiter=delimiter) if any(c.strip() for c in r)]
    except csv.Error as exc:
        raise ValidationError(
            "csv_malformed", f"the file cannot be read as CSV: {exc}", field="file"
        ) from exc
    if len(rows) < 2:
        raise ValidationError("csv_empty", "the file needs a header row and at least one trade", field="file")
    if len(rows) - 1 > MAX_ROWS:
        raise ValidationError("csv_too_long", "the file has too many rows", field="file", max=MAX_ROWS)
    header = [h.strip() for h in rows[0]]
    if len({h.lower() for h in header}) != len(header):
        raise ValidationError("csv_duplicate_columns", "column names must be unique", field="file")
    return header, rows[1:], delimiter


def suggest_mapping(header: list[str]) -> dict[str, str]:
    lowered = {h.lower().replace("-", " ").strip(): h for h in header}
    mapping: dict[str, str] = {}
    for name, aliases in FIELDS.items():
        for alias in aliases:
            column = lowered.get(alias) or lowered.get(alias.replace("_", " "))
            if column and column not in mapping.values():
                mapping[name] = column
                break
    return mapping


def _number(raw: str, options: Options) -> Decimal:
    text = raw.translate(_DIGITS).replace("\u00a0", "").replace(" ", "").replace("−", "-")
    text = re.sub(r"^[$€£¥]|[$€£¥]$", "", text)
    text = (
        text.replace(".", "").replace(",", ".")
        if options.decimal_comma
        else text.replace(",", "").replace("٬", "")
    )
    value = Decimal(text)
    if not value.is_finite() or abs(value) > MAX_ABS:
        raise InvalidOperation
    return value


def _moment(raw: str, options: Options) -> datetime:
    text = raw.translate(_DIGITS).strip()
    parsed: datetime | None = None
    if options.date_format == "auto":
        if re.match(r"^\d{4}[-/]", text):  # only year-first is unambiguous
            parsed = datetime.fromisoformat(text.replace("/", "-"))
    else:
        for fmt in DATE_FORMATS[options.date_format]:
            try:
                parsed = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
    if parsed is None:
        raise ValueError("unrecognised date")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=ZoneInfo(options.timezone))
    return parsed.astimezone(UTC)


def _normal(symbol: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", symbol.upper())


def parse(db: Session, user: User, text: str, mapping: dict[str, str], options: Options) -> list[ParsedRow]:
    header, rows, _ = read_table(text)
    unknown = [c for c in mapping.values() if c not in header] + [f for f in mapping if f not in FIELDS]
    if unknown:
        raise ValidationError(
            "mapping_unknown", "the mapping refers to unknown columns", field="mapping", columns=unknown
        )
    missing = [f for f in REQUIRED if f not in mapping]
    if missing:
        raise ValidationError(
            "mapping_incomplete", "required fields are not mapped", field="mapping", missing=missing
        )
    position = {name: header.index(column) for name, column in mapping.items()}
    known: dict[str, Instrument] = {}
    for i in db.scalars(
        select(Instrument).where(visible(user.id)).order_by(Instrument.owner_id.nulls_last())
    ):
        known.setdefault(_normal(i.symbol), i)
    existing = set(
        db.scalars(select(Trade.import_key).where(Trade.user_id == user.id, Trade.import_key.is_not(None)))
    )
    seen: set[str] = set()
    out = []
    for number, cells in enumerate(rows, start=2):
        row = ParsedRow(line=number)
        out.append(row)
        raw = {name: (cells[i].strip() if i < len(cells) else "") for name, i in position.items()}

        def fail(name: str, code: str, value: str = "", row: ParsedRow = row) -> None:
            row.errors.append({"field": name, "code": code, "value": value[:60]})

        if len(cells) != len(header):
            fail("row", "column_count", str(len(cells)))
        for name in REQUIRED:
            if not raw[name]:
                fail(name, "required")
        symbol = raw["symbol"].upper()
        row.values["symbol"] = symbol
        instrument = known.get(_normal(symbol)) if symbol else None
        if (
            symbol
            and instrument is None
            and not (options.create_missing_class and options.create_missing_currency)
        ):
            fail("symbol", "unknown_symbol", symbol)
        row.values["instrument"] = instrument
        if raw["direction"]:
            direction = DIRECTIONS.get(raw["direction"].lower())
            if direction is None:
                fail("direction", "invalid_direction", raw["direction"])
            row.values["direction"] = direction
        for name in ("quantity", "entry_price", "exit_price", "stop_loss", "take_profit", "fees"):
            row.values[name] = None
            if raw.get(name):
                try:
                    value = _number(raw[name], options)
                except InvalidOperation:
                    fail(name, "invalid_number", raw[name])
                    continue
                if name == "fees":
                    value = abs(value)  # brokers export commissions as negative amounts
                elif name == "quantity" and value < 0 and row.values.get("direction") == "short":
                    value = -value
                if value < 0 or (value == 0 and name != "fees"):
                    fail(name, "must_be_positive", raw[name])
                row.values[name] = value
        for name in ("opened_at", "closed_at"):
            row.values[name] = None
            if raw.get(name):
                try:
                    row.values[name] = _moment(raw[name], options)
                except ValueError:
                    fail(name, "invalid_date", raw[name])
        v = row.values
        if v["fees"] is None:
            v["fees"] = Decimal(0)
        if not row.errors:
            if (v["exit_price"] is None) != (v["closed_at"] is None):
                fail("exit_price", "exit_incomplete")
            if v["closed_at"] and v["closed_at"] < v["opened_at"]:
                fail("closed_at", "closed_before_open")
            if (v["closed_at"] or v["opened_at"]) > utcnow():
                fail("opened_at", "in_future")
            if (
                v["stop_loss"]
                and (v["entry_price"] - v["stop_loss"]) * (1 if v["direction"] == "long" else -1) <= 0
            ):
                fail("stop_loss", "stop_wrong_side")
        timeframe = raw.get("timeframe", "").lower()
        if timeframe and timeframe not in ("1m", "5m", "15m", "1h", "4h", "1d"):
            fail("timeframe", "unknown_timeframe", timeframe)
        v["timeframe"] = timeframe or None
        v["setup"] = raw.get("setup", "")[:80] or None
        v["notes"] = raw.get("notes", "")[:20_000]
        v["tags"] = [t for t in re.split(r"[;,|]", raw.get("tags", "")) if t.strip()]
        if not row.errors:
            identity = [
                _normal(symbol), v["direction"], plain(v["quantity"]), plain(v["entry_price"]), v["opened_at"].isoformat(),
                plain(v["exit_price"]) if v["exit_price"] else "", v["closed_at"].isoformat() if v["closed_at"] else "",
            ]  # fmt: skip
            row.key = hashlib.sha256("|".join(identity).encode()).hexdigest()
            row.duplicate = row.key in existing or row.key in seen
            seen.add(row.key)
    return out


def report(rows: list[ParsedRow]) -> dict[str, Any]:
    bad = [r for r in rows if r.errors]
    duplicates = [r.line for r in rows if r.duplicate]
    return {
        "total": len(rows),
        "valid": len(rows) - len(bad) - len(duplicates),
        "invalid": len(bad),
        "duplicates": len(duplicates),
        "duplicate_lines": duplicates[:200],
        "errors": [{"line": r.line, "errors": r.errors} for r in bad[:200]],
    }


def commit(
    db: Session, user: User, batch: ImportBatch, mapping: dict[str, str], options: Options, skip_invalid: bool
) -> dict[str, Any]:
    if batch.status != "uploaded" or batch.content is None:
        raise ConflictError("import_finished", "this import was already completed")
    rows = parse(db, user, batch.content, mapping, options)
    summary = report(rows)
    if summary["invalid"] and not skip_invalid:
        raise ValidationError(
            "import_has_errors", "fix the invalid rows or choose to skip them", invalid=summary["invalid"]
        )
    created: dict[str, Instrument] = {}
    imported = 0
    if pending := sum(not (r.errors or r.duplicate) for r in rows):
        service.check_room(db, user.id, pending)
    for row in rows:
        if row.errors or row.duplicate:
            continue
        v = dict(row.values)
        symbol, instrument, tags = v.pop("symbol"), v.pop("instrument"), v.pop("tags")
        if instrument is None:
            instrument = created.get(_normal(symbol))
        if instrument is None:
            assert options.create_missing_class and options.create_missing_currency
            instrument = created[_normal(symbol)] = create_custom(
                db, user.id, symbol=symbol[:40], name=symbol[:40], asset_class=options.create_missing_class,
                quote_currency=options.create_missing_currency, multiplier=Decimal(1), tick_size=Decimal("0.00000001"),
                quantity_step=Decimal("0.00000001"), min_quantity=Decimal(0), min_notional=Decimal(0),
            )  # fmt: skip
        try:
            service.create_trade(
                db,
                user,
                instrument,
                {**v, "import_id": batch.id, "import_key": row.key},
                tags=tags,
                source="import",
                bulk=True,
            )
        except AppError as exc:  # abort everything: an import is all-or-nothing
            raise ValidationError(
                "import_row_failed", f"line {row.line}: {exc.message}", line=row.line, reason=exc.code
            ) from exc
        imported += 1
    summary |= {
        "imported": imported,
        "created_instruments": sorted(i.symbol for i in created.values()),
        "skipped_invalid": summary["invalid"],
    }
    batch.status, batch.mapping, batch.report, batch.content = "completed", mapping, summary, None
    db.flush()
    return summary


def get_batch(db: Session, user_id: uuid.UUID, batch_id: uuid.UUID, *, lock: bool = False) -> ImportBatch:
    from backend.core.errors import NotFoundError

    query = select(ImportBatch).where(ImportBatch.id == batch_id, ImportBatch.user_id == user_id)
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise NotFoundError("import")
    return row
