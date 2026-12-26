"""Accepts model output only when every citation exists and every number comes from the facts cited beside it."""

from __future__ import annotations

import json
import re
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

SECTIONS = ("facts", "interpretation", "speculation")
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩٫٪", "01234567890123456789.%")
_NUMBER = re.compile(r"(?<![\w.])[-+−]?\d[\d,٬]*(?:\.\d+)?")
_CITE = re.compile(r"\[(F\d+(?:\s*,\s*F\d+)*)\]")
# Also "30 to 90.3%", where one sign serves both numbers.
_PERCENT = re.compile(
    r"\s*(?:(?:to|and|تا|و|[-–])\s*[-+−]?\d[\d,٬]*(?:\.\d+)?\s*)?(?:%|percent\b|per cent\b|درصد)", re.I
)
_BARE = re.compile(r"(?<![\w\[])F\d+(?!\w)")  # "F1 shows ..." is a citation too
_PROMISES = re.compile(
    r"guarantee[ds]?\b|risk[- ]free|sure (?:profit|win)|certain to (?:rise|fall)|تضمین|سود قطعی|بدون ریسک",
    re.I,
)


def _collect(value: Any, out: set[Decimal]) -> None:
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, dict):
        for v in value.values():
            _collect(v, out)
    elif isinstance(value, list | tuple):
        for v in value:
            _collect(v, out)
    else:
        for raw in _NUMBER.findall(str(value).translate(_DIGITS)):
            out.add(abs(Decimal(raw.replace(",", "").replace("−", "-"))))


def _unsupported(text: str, facts: set[Decimal], asked: set[Decimal]) -> str | None:
    """Return the first number that is not a rounded form of an allowed value.

    Facts hold fractions. With a percent sign a number must be a fact times 100, without one the fact itself, so
    "0.73%" for 0.7256 is refused.
    """
    cleaned = _CITE.sub(" ", text).translate(_DIGITS)
    for found in _NUMBER.finditer(cleaned):
        raw = found.group()
        try:
            number = abs(Decimal(raw.replace(",", "").replace("٬", "").replace("−", "-")))
        except InvalidOperation:
            return raw
        if number in asked:
            continue
        scale = 100 if _PERCENT.match(cleaned, found.end()) else 1
        quantum = Decimal(1).scaleb(int(number.as_tuple().exponent))
        if not any(
            number in (c.quantize(quantum, ROUND_HALF_UP), c.quantize(quantum, ROUND_HALF_EVEN))
            and abs(number - c) <= c / 20  # "1" is no fair rounding of 0.73
            for c in (v * scale for v in facts)
        ):
            return raw
    return None


def parse_and_check(
    raw: str, facts: list[dict[str, Any]], question: str
) -> tuple[list[dict[str, Any]] | None, str | None]:
    """Return (statements, None) or (None, reason for rejection)."""
    match = re.search(r"\{.*\}", raw, re.S)
    if not match:
        return None, "not_json"
    try:
        data = json.loads(match.group(0))
    except ValueError:
        return None, "not_json"
    numbers: dict[str, set[Decimal]] = {}
    for f in facts:
        _collect({k: v for k, v in f.items() if k != "key"}, numbers.setdefault(f["key"], set()))
    asked: set[Decimal] = set()
    _collect(question, asked)
    out: list[dict[str, Any]] = []
    for section in SECTIONS:
        items = data.get(section, []) if isinstance(data, dict) else None
        if not isinstance(items, list):
            return None, "bad_shape"
        for item in items[:12]:
            # Servers without structured output may answer with plain strings that cite as "[F1]".
            text, sources = (item.get("text"), item.get("sources")) if isinstance(item, dict) else (item, [])
            if not isinstance(sources, list) or not all(isinstance(k, str) for k in sources):
                return None, "bad_shape"
            if not isinstance(text, str) or not text.strip() or len(text) > 1200:
                return None, "bad_shape"
            cites = sources + [k.strip() for group in _CITE.findall(text) for k in group.split(",")]
            cites += _BARE.findall(_CITE.sub(" ", text))
            if unknown := [c for c in cites if c not in numbers]:
                return None, f"unknown_citation:{unknown[0]}"
            if section == "facts" and not cites:
                return None, "uncited_fact"
            # A right number beside the wrong fact is still a wrong statement.
            if (bad := _unsupported(text, set().union(*(numbers[c] for c in cites)), asked)) is not None:
                return None, f"unsupported_number:{bad}"
            if _PROMISES.search(text):
                return None, "promise"
            out.append(
                {
                    "category": section,
                    "text": re.sub(r"\s*" + _CITE.pattern, "", text).strip(),
                    "cites": list(dict.fromkeys(cites)),
                }
            )
    return (out, None) if out else (None, "empty")
