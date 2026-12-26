"""Declarative strategies (the visual builder's format), evaluated without executing any user code."""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import Field, model_validator

from backend.core.errors import ValidationError
from backend.core.schemas import In
from packages.sdk.wanger_sdk import Context, Strategy, run_strategy

PriceField = Literal["open", "high", "low", "close", "volume"]
ParamRef = Annotated[str, Field(pattern=r"^\$[a-z][a-z0-9_]{0,30}$")]
Bars = dict[str, list[float]]


class PriceOperand(In):
    kind: Literal["price"]
    field: PriceField = "close"
    # Reads finished bars this many times as long, e.g. 7 on daily bars for the last whole week.
    higher: int = Field(default=1, ge=1, le=100)


class ConstOperand(In):
    kind: Literal["const"]
    value: float | ParamRef


class IndicatorOperand(In):
    kind: Literal["indicator"]
    name: Literal["sma", "ema", "rsi", "atr", "roc", "highest", "lowest"]
    period: Annotated[int, Field(ge=1, le=400)] | ParamRef
    # highest/lowest only: use ago=1 for breakouts, since a close cannot exceed its own bar's high.
    ago: int = Field(default=0, ge=0, le=50)
    higher: int = Field(default=1, ge=1, le=100)


Operand = Annotated[PriceOperand | ConstOperand | IndicatorOperand, Field(discriminator="kind")]


class Condition(In):
    left: Operand
    op: Literal[">", "<", ">=", "<=", "crosses_above", "crosses_below"]
    right: Operand


class RuleGroup(In):
    match: Literal["all", "any"] = "all"
    conditions: list[Condition] = Field(min_length=1, max_length=10)


class ParameterDef(In):
    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,30}$")
    default: float
    min: float
    max: float
    step: float = Field(gt=0)
    integer: bool = True

    @model_validator(mode="after")
    def _range(self) -> ParameterDef:
        if not self.min <= self.default <= self.max:
            raise ValueError(f"default of {self.name} is outside its range")
        return self


class RuleDefinition(In):
    entry_long: RuleGroup | None = None
    exit_long: RuleGroup | None = None
    entry_short: RuleGroup | None = None
    exit_short: RuleGroup | None = None

    @model_validator(mode="after")
    def _has_entry(self) -> RuleDefinition:
        if not (self.entry_long or self.entry_short):
            raise ValueError("at least one entry rule is required")
        return self


def referenced_params(definition: RuleDefinition) -> set[str]:
    return {m[1:] for m in re.findall(r"\$[a-z][a-z0-9_]*", definition.model_dump_json())}


def check_params(definition: RuleDefinition, parameters: list[ParameterDef]) -> None:
    missing = referenced_params(definition) - {p.name for p in parameters}
    if missing:
        raise ValidationError(
            "unknown_parameter", f"undefined parameters: {', '.join(sorted(missing))}", field="parameters"
        )


class RuleStrategy(Strategy):
    """Adapter that runs a RuleDefinition through the same SDK loop as Python strategies."""

    def __init__(self, definition: RuleDefinition, params: dict[str, float]) -> None:
        super().__init__(params)
        self.definition = definition
        self.state = 0
        self.previous: dict[str, tuple[float | None, float | None]] = {}

    def _operand(self, operand: PriceOperand | ConstOperand | IndicatorOperand, ctx: Context) -> float | None:
        if isinstance(operand, PriceOperand):
            return ctx.higher(operand.higher).value(operand.field)
        raw = operand.value if isinstance(operand, ConstOperand) else operand.period
        number = self.p[raw[1:]] if isinstance(raw, str) else raw
        if isinstance(operand, ConstOperand):
            return float(number)
        period = round(number)
        ctx = ctx.higher(operand.higher)
        if operand.name in ("highest", "lowest"):
            return getattr(ctx, operand.name)(period, ago=operand.ago)
        return getattr(ctx, operand.name)(period)

    def _condition(self, key: str, c: Condition, ctx: Context) -> bool:
        a, b = self._operand(c.left, ctx), self._operand(c.right, ctx)
        before = self.previous.get(key)
        self.previous[key] = (a, b)
        if a is None or b is None:
            return False
        if c.op in ("crosses_above", "crosses_below"):
            if before is None or before[0] is None or before[1] is None:
                return False
            if c.op == "crosses_above":
                return before[0] <= before[1] and a > b
            return before[0] >= before[1] and a < b
        return {">": a > b, "<": a < b, ">=": a >= b, "<=": a <= b}[c.op]

    def _group(self, key: str, group: RuleGroup | None, ctx: Context) -> bool:
        if group is None:
            return False
        # Evaluate every condition so cross detection always has the previous bar.
        results = [self._condition(f"{key}.{i}", c, ctx) for i, c in enumerate(group.conditions)]
        return all(results) if group.match == "all" else any(results)

    def on_bar(self, ctx: Context) -> str:
        r = self.definition
        long_in, long_out = self._group("li", r.entry_long, ctx), self._group("lo", r.exit_long, ctx)
        short_in, short_out = self._group("si", r.entry_short, ctx), self._group("so", r.exit_short, ctx)
        if (self.state == 1 and long_out) or (self.state == -1 and short_out):
            self.state = 0
        if long_in and not short_in and not long_out:
            self.state = 1
        elif short_in and not long_in and not short_out:
            self.state = -1
        return {1: "long", -1: "short", 0: "flat"}[self.state]


def rule_targets(definition: RuleDefinition, params: dict[str, float], bars: Bars) -> list[int | None]:
    return run_strategy(RuleStrategy(definition, params), bars)
