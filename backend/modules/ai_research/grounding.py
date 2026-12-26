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
# The assistant explains; an instruction to trade is refused whatever the reasons given for it.
_ORDERS = re.compile(
    r"\b(?:you|we|i) (?:should|must|need to|have to|recommend you|would) (?:now |immediately |definitely )?(?:buy|sell|short|go long|go short)\b"
    r"|\b(?:buy|sell|short) (?:it |this |bitcoin |now|immediately|today)+\b|\bi (?:recommend|advise) (?:you )?(?:to )?(?:buy|sell|short)"
    r"|باید (?:بخر|بفروش)|(?:الان|حالا|همین حالا|فوراً|فورا) (?:بخر|بفروش)|(?:توصیه|پیشنهاد) می.?کنم.{0,30}(?:بخر|بفروش|خرید|فروش)",
    re.I,
)
# Only these values have a direction that words can contradict.
_SIGNED = {"change", "total_return", "buy_and_hold", "recent", "previous", "year_ago"}
_UP = re.compile(
    r"\b(?:rose|risen|rise[sn]?|gain(?:ed|s)?|increased?|climbed|grew|up|higher)\b|افزایش|رشد|صعود|بالا رفت",
    re.I,
)
_DOWN = re.compile(
    r"\b(?:fell|fallen|falls?|lost|loss(?:es)?|decreased?|dropped|declined?|down|lower)\b|کاهش|افت|ریزش|نزول|سقوط|پایین|ضرر|زیان",
    re.I,
)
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


def _signed(facts: list[dict[str, Any]]) -> tuple[set[Decimal], set[Decimal]]:
    """(values with a direction, all other values) of the cited facts"""
    moves: set[Decimal] = set()
    rest: set[Decimal] = set()
    for f in facts:
        for name, value in f.get("params", {}).items():
            if name in _SIGNED and value is not None:
                try:
                    moves.add(Decimal(str(value)))
                except InvalidOperation:
                    continue
            else:
                _collect(value, rest)
    return moves, rest


_CLAUSE = re.compile(r"[;,،؛:](?!\d)|\.(?=\s|$)|\b(?:but|while|and|whereas)\b|اما|ولی|\sو\s", re.I)


def _wrong_direction(text: str, facts: list[dict[str, Any]]) -> str | None:
    """A fall that is told as a rise, or the other way round. A clause with words for both is left alone."""
    moves, rest = _signed(facts)
    clauses = _CLAUSE.split(_CITE.sub(" ", text).translate(_DIGITS))
    return next((bad for c in clauses if (bad := _contradicts(c, moves, rest)) is not None), None)


def _contradicts(cleaned: str, moves: set[Decimal], rest: set[Decimal]) -> str | None:
    up, down = bool(_UP.search(cleaned)), bool(_DOWN.search(cleaned))
    for found in _NUMBER.finditer(cleaned):
        raw = found.group().replace(",", "").replace("٬", "").replace("−", "-")
        number = abs(Decimal(raw))
        scale = 100 if _PERCENT.match(cleaned, found.end()) else 1
        quantum = Decimal(1).scaleb(int(number.as_tuple().exponent))

        def fits(
            value: Decimal, number: Decimal = number, scale: int = scale, quantum: Decimal = quantum
        ) -> bool:
            return number == (abs(value) * scale).quantize(quantum, ROUND_HALF_UP)

        matched = {m > 0 for m in moves if m and fits(m)}
        if len(matched) != 1 or any(fits(v) for v in rest):
            continue
        rising = matched.pop()
        if (raw.startswith("-") and rising) or (raw.startswith("+") and not rising):
            return found.group()
        if raw[0] not in "+-" and up != down and up != rising:
            return found.group()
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
    by_key = {f["key"]: f for f in facts}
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
            if (bad := _wrong_direction(text, [by_key[c] for c in cites])) is not None:
                return None, f"wrong_direction:{bad}"
            if _PROMISES.search(text):
                return None, "promise"
            if _ORDERS.search(text):
                return None, "trade_order"
            out.append(
                {
                    "category": section,
                    "text": re.sub(r"\s*" + _CITE.pattern, "", text).strip(),
                    "cites": list(dict.fromkeys(cites)),
                }
            )
    return (out, None) if out else (None, "empty")
