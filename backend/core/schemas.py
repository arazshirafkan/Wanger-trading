"""Shared Pydantic types."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, PlainSerializer

from backend.core.money import MAX_ABS, plain

Dec = Annotated[Decimal, PlainSerializer(plain, return_type=str, when_used="json")]


def _bounded(v: Decimal) -> Decimal:
    if not v.is_finite() or abs(v) > MAX_ABS:
        raise ValueError("number out of range")
    exponent = v.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -18:
        raise ValueError("more than 18 decimal places")
    return v


DecIn = Annotated[
    Decimal, AfterValidator(_bounded), PlainSerializer(plain, return_type=str, when_used="json")
]
PosDec = Annotated[DecIn, Field(gt=0)]
NonNegDec = Annotated[DecIn, Field(ge=0)]
UtcDatetime = AwareDatetime
Currency = Annotated[str, Field(pattern=r"^[A-Z0-9]{2,10}$")]


class In(BaseModel):
    """Request bodies reject unknown fields, so a client typo is an error rather than silence."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page[T](BaseModel):
    items: list[T]
    total: int


class Ok(BaseModel):
    ok: bool = True


__all__ = [
    "Currency",
    "Dec",
    "DecIn",
    "In",
    "NonNegDec",
    "Ok",
    "Out",
    "Page",
    "PosDec",
    "UtcDatetime",
    "datetime",
]
