"""Decision Guardian rules: transparent, configurable checks of a trading plan.

The consistency score is a weighted share of passed checks. It measures how complete and
internally consistent a plan is. It is NOT a probability of profit.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from backend.core.errors import ValidationError
from backend.core.money import ZERO, is_multiple
from backend.modules.performance.domain import trading_session
from backend.modules.risk.domain import CostModel, Direction, InstrumentSpec, risk_reward, round_trip, sign

RULESET_VERSION = "guardian-1.1"
Severity = Literal["blocker", "warning", "info"]

DEFAULT_WEIGHTS: dict[str, int] = {
    "price_structure": 20,
    "stop_defined": 15,
    "target_defined": 5,
    "size_defined": 10,
    "size_valid": 10,
    "risk_within_limit": 20,
    "reward_risk": 10,
    "thesis": 10,
    "entry_rationale": 5,
    "invalidation": 10,
    "invalidation_matches_stop": 5,
    "evidence": 5,
    "holding_period": 5,
    "holding_vs_timeframe": 5,
    "entry_near_market": 5,
    "costs_vs_target": 5,
    "leverage_within_limit": 10,
    "daily_loss_limit": 15,
    "weekly_loss_limit": 10,
    "open_positions_limit": 5,
    "user_rules": 15,
}
TIMEFRAME_HOURS = {"1m": 1 / 60, "5m": 1 / 12, "15m": 0.25, "1h": 1.0, "4h": 4.0, "1d": 24.0}


@dataclass(frozen=True, slots=True)
class Limits:
    max_risk_per_trade: Decimal = Decimal("0.01")
    max_leverage: Decimal = Decimal("1")
    max_daily_loss: Decimal = Decimal("0.03")
    max_weekly_loss: Decimal = Decimal("0.06")
    max_open_positions: int = 5
    min_reward_risk: Decimal = Decimal("1.5")


@dataclass(frozen=True, slots=True)
class UserRule:
    id: str
    name: str
    kind: str
    params: dict[str, Any]


@dataclass(frozen=True, slots=True)
class Plan:
    direction: Direction
    timeframe: str
    entry: Decimal
    stop: Decimal | None
    targets: Sequence[Decimal]
    quantity: Decimal | None
    thesis: str
    entry_rationale: str
    invalidation: str
    evidence: Sequence[str]
    holding_hours: Decimal | None
    strategy_id: str | None
    order_type: str = "market"


@dataclass(frozen=True, slots=True)
class Context:
    """Facts about the account and market at evaluation time. None means unknown, never zero."""

    spec: InstrumentSpec
    equity: Decimal
    fx_rate: Decimal
    limits: Limits
    costs: CostModel
    now: datetime
    market_price: Decimal | None = None
    realised_today: Decimal | None = None
    realised_week: Decimal | None = None  # the last seven days, today included
    open_positions: int | None = None
    trades_today: int | None = None
    user_rules: Sequence[UserRule] = ()


@dataclass(slots=True)
class Check:
    code: str
    status: Literal["pass", "fail", "skipped"]
    severity: Severity
    weight: int
    params: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class Scenario:
    code: str
    exit_price: Decimal
    net_pnl: Decimal
    return_on_equity: Decimal
    r_multiple: Decimal | None


@dataclass(slots=True)
class Assessment:
    ruleset_version: str
    checks: list[Check]
    score: Decimal
    max_score: int
    earned: int
    blockers: int
    warnings: int
    risk: dict[str, Any]
    scenarios: list[Scenario]


def _user_rule(
    rule: UserRule, plan: Plan, ctx: Context, risk_fraction: Decimal | None, best_rr: Decimal | None
) -> bool | None:
    """True/False, or None when the facts needed are unknown."""
    p = rule.params
    match rule.kind:
        case "max_risk_pct":
            return None if risk_fraction is None else risk_fraction * 100 <= Decimal(str(p["value"]))
        case "min_reward_risk":
            return None if best_rr is None else best_rr >= Decimal(str(p["value"]))
        case "allowed_sessions":
            return trading_session(ctx.now) in p["values"]
        case "allowed_directions":
            return plan.direction in p["values"]
        case "allowed_timeframes":
            return plan.timeframe in p["values"]
        case "blocked_symbols":
            return ctx.spec.symbol not in p["values"]
        case "min_evidence":
            return len(plan.evidence) >= int(p["value"])
        case "max_trades_per_day":
            return None if ctx.trades_today is None else ctx.trades_today < int(p["value"])
        case "require_strategy":
            return plan.strategy_id is not None
        case "min_thesis_length":
            return len(plan.thesis.strip()) >= int(p["value"])
    raise ValidationError("unknown_rule", f"unknown rule kind {rule.kind}", field="kind")


def assess(plan: Plan, ctx: Context, weights: dict[str, int] | None = None) -> Assessment:
    w = {**DEFAULT_WEIGHTS, **(weights or {})}
    checks: list[Check] = []

    def add(code: str, passed: bool | None, severity: Severity, **params: Any) -> bool | None:
        status: Literal["pass", "fail", "skipped"] = (
            "skipped" if passed is None else "pass" if passed else "fail"
        )
        checks.append(Check(code, status, severity, w[code], params))
        return passed

    s = sign(plan.direction)
    spec = ctx.spec
    stop, targets = plan.stop, list(plan.targets)

    add("stop_defined", stop is not None, "blocker")
    add("target_defined", bool(targets), "warning")
    stop_ok = stop is None or (plan.entry - stop) * s > 0
    targets_ok = all((t - plan.entry) * s > 0 for t in targets)
    ordered = targets == sorted(targets, reverse=s < 0)
    ticks_ok = all(is_multiple(x, spec.tick_size) for x in [plan.entry, *targets, *([stop] if stop else [])])
    problems = [
        name
        for name, ok in (
            ("stop_side", stop_ok),
            ("target_side", targets_ok),
            ("target_order", ordered),
            ("tick_size", ticks_ok),
        )
        if not ok
    ]
    add("price_structure", not problems, "blocker", problems=problems, tick_size=spec.tick_size)

    qty = plan.quantity
    add("size_defined", qty is not None, "blocker")
    notional = qty * plan.entry * spec.multiplier if qty is not None else None
    if qty is None or notional is None:
        add("size_valid", None, "blocker")
    else:
        size_problems = [
            name
            for name, ok in (
                ("quantity_step", is_multiple(qty, spec.quantity_step)),
                ("min_quantity", qty >= spec.min_quantity),
                ("min_notional", notional >= spec.min_notional),
            )
            if not ok
        ]
        add("size_valid", not size_problems, "blocker", problems=size_problems, quantity_step=spec.quantity_step,
            min_quantity=spec.min_quantity, min_notional=spec.min_notional)  # fmt: skip

    risk_amount = risk_fraction = None
    if stop is not None and stop_ok and qty is not None:
        risk_amount = (
            -round_trip(plan.direction, plan.entry, stop, qty, spec, ctx.costs).net_pnl * ctx.fx_rate
        )
        risk_fraction = risk_amount / ctx.equity
    add("risk_within_limit", None if risk_fraction is None else risk_fraction <= ctx.limits.max_risk_per_trade,
        "blocker", risk=risk_fraction, limit=ctx.limits.max_risk_per_trade)  # fmt: skip
    leverage = notional * ctx.fx_rate / ctx.equity if notional is not None else None
    add("leverage_within_limit", None if leverage is None else leverage <= ctx.limits.max_leverage, "warning",
        leverage=leverage, limit=ctx.limits.max_leverage)  # fmt: skip

    ratios = []
    if stop is not None and stop_ok and targets_ok:
        ratios = [risk_reward(plan.direction, plan.entry, stop, t, spec, ctx.costs) for t in targets]
    best = max((r.net_ratio for r in ratios), default=None)
    add("reward_risk", None if best is None else best >= ctx.limits.min_reward_risk, "warning",
        ratio=best, limit=ctx.limits.min_reward_risk)  # fmt: skip
    if ratios:
        first = ratios[0]
        cost_share = 1 - first.net_ratio / first.gross_ratio
        add(
            "costs_vs_target",
            cost_share <= Decimal("0.25"),
            "warning",
            share=cost_share,
            limit=Decimal("0.25"),
        )
    else:
        add("costs_vs_target", None, "warning")

    add("thesis", len(plan.thesis.strip()) >= 20, "warning", minimum=20)
    add("entry_rationale", len(plan.entry_rationale.strip()) >= 10, "warning", minimum=10)
    has_invalidation = len(plan.invalidation.strip()) >= 10
    add("invalidation", has_invalidation, "warning", minimum=10)
    # A plan that says when it is wrong but has no exit there contradicts itself.
    add("invalidation_matches_stop", stop is not None if has_invalidation else None, "warning")
    add("evidence", bool(plan.evidence), "warning")
    add("holding_period", plan.holding_hours is not None, "info")
    if plan.holding_hours is None:
        add("holding_vs_timeframe", None, "warning")
    else:
        bars = float(plan.holding_hours) / TIMEFRAME_HOURS[plan.timeframe]
        add("holding_vs_timeframe", 1 <= bars <= 500, "warning", bars=round(bars, 2))
    if ctx.market_price is None:
        add("entry_near_market", None, "warning")
    else:
        gap = abs(plan.entry - ctx.market_price) / ctx.market_price
        limit = Decimal("0.005") if plan.order_type == "market" else Decimal("0.2")
        add("entry_near_market", gap <= limit, "warning", gap=gap, limit=limit, market_price=ctx.market_price)

    if ctx.realised_today is None:
        add("daily_loss_limit", None, "blocker")
    else:
        lost = max(-ctx.realised_today, ZERO) / ctx.equity
        planned = lost + (risk_fraction or ZERO)
        add("daily_loss_limit", planned <= ctx.limits.max_daily_loss, "blocker", lost=lost, with_trade=planned,
            limit=ctx.limits.max_daily_loss)  # fmt: skip
    if ctx.realised_week is None:
        add("weekly_loss_limit", None, "blocker")
    else:
        lost = max(-ctx.realised_week, ZERO) / ctx.equity
        planned = lost + (risk_fraction or ZERO)
        add("weekly_loss_limit", planned <= ctx.limits.max_weekly_loss, "blocker", lost=lost, with_trade=planned,
            limit=ctx.limits.max_weekly_loss)  # fmt: skip
    add("open_positions_limit", None if ctx.open_positions is None else ctx.open_positions < ctx.limits.max_open_positions,
        "warning", open=ctx.open_positions, limit=ctx.limits.max_open_positions)  # fmt: skip

    if ctx.user_rules:
        outcomes = [(r, _user_rule(r, plan, ctx, risk_fraction, best)) for r in ctx.user_rules]
        violated = [
            {"id": r.id, "name": r.name, "kind": r.kind, "params": r.params}
            for r, ok in outcomes
            if ok is False
        ]
        unknown = [r.name for r, ok in outcomes if ok is None]
        add("user_rules", not violated, "blocker", violated=violated, unknown=unknown, total=len(outcomes))
    else:
        add("user_rules", None, "blocker", total=0)

    applicable = [c for c in checks if c.status != "skipped"]
    maximum = sum(c.weight for c in applicable)
    earned = sum(c.weight for c in applicable if c.status == "pass")
    failed = [c for c in checks if c.status == "fail"]
    return Assessment(
        ruleset_version=RULESET_VERSION,
        checks=checks,
        score=Decimal(earned) / maximum if maximum else ZERO,
        max_score=maximum,
        earned=earned,
        blockers=sum(c.severity == "blocker" for c in failed),
        warnings=sum(c.severity == "warning" for c in failed),
        risk={
            "risk_amount": risk_amount,
            "risk_fraction": risk_fraction,
            "notional": notional * ctx.fx_rate if notional is not None else None,
            "leverage": leverage,
            "reward_risk": [
                {
                    "target": r.target,
                    "gross": r.gross_ratio,
                    "net": r.net_ratio,
                    "breakeven_win_rate": r.breakeven_win_rate,
                }
                for r in ratios
            ],
            "equity": ctx.equity,
            "fx_rate": ctx.fx_rate,
        },
        scenarios=_scenarios(plan, ctx, risk_amount) if qty is not None else [],
    )


def _scenarios(plan: Plan, ctx: Context, risk: Decimal | None) -> list[Scenario]:
    """What the plan yields at specific prices. These are arithmetic, not forecasts."""
    assert plan.quantity is not None
    s = sign(plan.direction)
    prices: list[tuple[str, Decimal]] = [(f"target_{i}", t) for i, t in enumerate(plan.targets, 1)]
    if plan.stop is not None:
        prices.append(("stop", plan.stop))
        prices.append(("gap_through_stop", plan.stop - s * abs(plan.entry - plan.stop) / 2))
    prices += [
        ("favourable_5pct", plan.entry * (1 + s * Decimal("0.05"))),
        ("adverse_5pct", plan.entry * (1 - s * Decimal("0.05"))),
        ("adverse_10pct", plan.entry * (1 - s * Decimal("0.10"))),
    ]
    out = []
    for code, price in prices:
        if price <= 0:
            continue
        pnl = (
            round_trip(plan.direction, plan.entry, price, plan.quantity, ctx.spec, ctx.costs).net_pnl
            * ctx.fx_rate
        )
        out.append(Scenario(code, price, pnl, pnl / ctx.equity, pnl / risk if risk and risk > 0 else None))
    return out
