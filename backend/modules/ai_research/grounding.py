"""Accepts model output only when every number and citation in it is backed by the fact sheet."""

from __future__ import annotations

import json
import re
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

SECTIONS = ("facts", "interpretation", "speculation")
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩٫٪", "01234567890123456789.%")
_NUMBER = re.compile(r"(?<![\w.])[-+−]?\d[\d,٬]*(?:\.\d+)?")
_CITE = re.compile(r"\[(F\d+(?:\s*,\s*F\d+)*)\]")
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


def _supported(text: str, allowed: set[Decimal]) -> str | None:
    """Return the first number that is not a (rounded or percent) form of an allowed value."""
    cleaned = _CITE.sub(" ", text).translate(_DIGITS)
    for raw in _NUMBER.findall(cleaned):
        try:
            number = abs(Decimal(raw.replace(",", "").replace("٬", "").replace("−", "-")))
        except InvalidOperation:
            return str(raw)
        quantum = Decimal(1).scaleb(int(number.as_tuple().exponent))
        candidates = (v * f for v in allowed for f in (1, 100))
        if not any(
            number in (c.quantize(quantum, ROUND_HALF_UP), c.quantize(quantum, ROUND_HALF_EVEN))
            for c in candidates
        ):
            return str(raw)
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
    keys = {f["key"] for f in facts}
    allowed: set[Decimal] = set()
    for f in facts:
        _collect({k: v for k, v in f.items() if k != "key"}, allowed)
    _collect(question, allowed)
    out: list[dict[str, Any]] = []
    for section in SECTIONS:
        items = data.get(section, []) if isinstance(data, dict) else None
        if not isinstance(items, list):
            return None, "bad_shape"
        for text in items[:12]:
            if not isinstance(text, str) or not text.strip() or len(text) > 1200:
                return None, "bad_shape"
            cites = [k.strip() for group in _CITE.findall(text) for k in group.split(",")]
            if unknown := [c for c in cites if c not in keys]:
                return None, f"unknown_citation:{unknown[0]}"
            if section == "facts" and not cites:
                return None, "uncited_fact"
            if (bad := _supported(text, allowed)) is not None:
                return None, f"unsupported_number:{bad}"
            if _PROMISES.search(text):
                return None, "promise"
            out.append(
                {
                    "category": section,
                    "text": _CITE.sub("", text).strip(),
                    "cites": list(dict.fromkeys(cites)),
                }
            )
    return (out, None) if out else (None, "empty")
