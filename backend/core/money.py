"""Precision-safe Decimal helpers for money, prices and quantities."""

from __future__ import annotations

import dataclasses
import decimal
import json
from decimal import ROUND_DOWN, ROUND_HALF_EVEN, Context, Decimal, localcontext
from typing import Any

from backend.core.errors import ValidationError

ZERO = Decimal(0)
ONE = Decimal(1)
STORAGE_QUANT = Decimal("1e-18")
MAX_ABS = Decimal("1e18")
CTX = Context(prec=50, rounding=ROUND_HALF_EVEN)

# NUMERIC(38, 18) needs more than Python's default 28 digits. New threads copy DefaultContext.
decimal.DefaultContext.prec = 50
decimal.getcontext().prec = 50


def d(value: Decimal | int | str) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(value)


def require_positive(name: str, value: Decimal) -> Decimal:
    if not value.is_finite() or value <= 0 or value > MAX_ABS:
        raise ValidationError("must_be_positive", f"{name} must be a positive finite number", field=name)
    return value


def require_non_negative(name: str, value: Decimal) -> Decimal:
    if not value.is_finite() or value < 0 or value > MAX_ABS:
        raise ValidationError("must_be_non_negative", f"{name} must be zero or greater", field=name)
    return value


def floor_to_step(value: Decimal, step: Decimal) -> Decimal:
    """Round toward zero to a multiple of ``step`` (never rounds risk up)."""
    require_positive("step", step)
    with localcontext(CTX):
        return (value / step).to_integral_value(rounding=ROUND_DOWN) * step


def round_to_step(value: Decimal, step: Decimal) -> Decimal:
    require_positive("step", step)
    with localcontext(CTX):
        return (value / step).to_integral_value(rounding=ROUND_HALF_EVEN) * step


def is_multiple(value: Decimal, step: Decimal) -> bool:
    with localcontext(CTX):
        return value % step == 0


def store(value: Decimal) -> Decimal:
    """Quantise to the database scale so in-memory and stored values agree."""
    with localcontext(CTX):
        return value.quantize(STORAGE_QUANT)


def plain(value: Decimal) -> str:
    """Canonical non-exponent text: ``1.50`` -> ``1.5``, ``1E+3`` -> ``1000``."""
    text = format(value.normalize(CTX), "f")
    return "0" if text in ("-0", "") else text


def jsonable(value: Any) -> Any:
    """Recursively convert to JSON types; Decimals become canonical strings."""
    from datetime import date, datetime
    from uuid import UUID

    if isinstance(value, Decimal):
        return plain(value)
    if isinstance(value, dict):
        return {str(k): jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set):
        return [jsonable(v) for v in value]
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: jsonable(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if hasattr(value, "model_dump"):
        return jsonable(value.model_dump())
    return value


def canonical_json(value: Any) -> str:
    return json.dumps(jsonable(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
