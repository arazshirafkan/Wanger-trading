"""Deterministic risk mathematics. Pure functions, Decimal arithmetic, no I/O.

Formulas are specified in docs/RISK_ENGINE_SPEC.md and pinned by tests/financial.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

import numpy as np

from backend.core.errors import ValidationError
from backend.core.money import ONE, ZERO, floor_to_step, require_non_negative, require_positive

Direction = Literal["long", "short"]


@dataclass(frozen=True, slots=True)
class InstrumentSpec:
    symbol: str
    asset_class: str
    base_currency: str | None
    quote_currency: str
    multiplier: Decimal = ONE
    tick_size: Decimal = Decimal("0.01")
    quantity_step: Decimal = Decimal("0.00000001")
    min_quantity: Decimal = ZERO
    min_notional: Decimal = ZERO


@dataclass(frozen=True, slots=True)
class CostModel:
    """``fee_rate``/``slippage_rate`` are fractions per side; ``fee_per_unit`` is per contract per side."""

    fee_rate: Decimal = ZERO
    slippage_rate: Decimal = ZERO
    fee_per_unit: Decimal = ZERO

    def __post_init__(self) -> None:
        for name in ("fee_rate", "slippage_rate"):
            value = require_non_negative(name, getattr(self, name))
            if value >= ONE:
                raise ValidationError("rate_too_large", f"{name} must be below 1", field=name)
        require_non_negative("fee_per_unit", self.fee_per_unit)


@dataclass(frozen=True, slots=True)
class RoundTrip:
    gross_pnl: Decimal
    fees: Decimal
    slippage: Decimal
    net_pnl: Decimal
    entry_fill: Decimal
    exit_fill: Decimal


def sign(direction: Direction) -> int:
    if direction not in ("long", "short"):
        raise ValidationError("invalid_direction", "direction must be long or short", field="direction")
    return 1 if direction == "long" else -1


def round_trip(
    direction: Direction,
    entry: Decimal,
    exit_: Decimal,
    quantity: Decimal,
    spec: InstrumentSpec,
    costs: CostModel | None = None,
) -> RoundTrip:
    """P&L in quote currency of entering at ``entry`` and leaving at ``exit_``; slippage is always adverse."""
    costs = costs or CostModel()
    require_positive("entry_price", entry)
    require_positive("exit_price", exit_)
    require_positive("quantity", quantity)
    s = sign(direction)
    entry_fill = entry * (1 + s * costs.slippage_rate)
    exit_fill = exit_ * (1 - s * costs.slippage_rate)
    units = quantity * spec.multiplier
    gross = (exit_ - entry) * s * units
    after_slippage = (exit_fill - entry_fill) * s * units
    fees = (entry_fill + exit_fill) * units * costs.fee_rate + 2 * quantity * costs.fee_per_unit
    return RoundTrip(gross, fees, gross - after_slippage, after_slippage - fees, entry_fill, exit_fill)


def check_stop(direction: Direction, entry: Decimal, stop: Decimal) -> None:
    require_positive("entry_price", entry)
    require_positive("stop_loss", stop)
    if (entry - stop) * sign(direction) <= 0:
        raise ValidationError(
            "stop_wrong_side",
            "stop-loss must be below entry for a long and above entry for a short",
            field="stop_loss",
        )


@dataclass(frozen=True, slots=True)
class PositionSize:
    quantity: Decimal
    raw_quantity: Decimal
    risk_budget: Decimal
    actual_risk: Decimal
    actual_risk_fraction: Decimal
    risk_per_unit: Decimal
    notional: Decimal
    leverage: Decimal
    fees_at_stop: Decimal
    slippage_at_stop: Decimal
    fx_rate: Decimal


def position_size(
    *,
    direction: Direction,
    entry: Decimal,
    stop: Decimal,
    equity: Decimal,
    spec: InstrumentSpec,
    risk_fraction: Decimal | None = None,
    risk_amount: Decimal | None = None,
    costs: CostModel | None = None,
    fx_rate: Decimal = ONE,
) -> PositionSize:
    """Largest quantity whose loss at the stop, costs included, stays within the risk budget.

    ``fx_rate`` converts one unit of quote currency into account currency. Quantity is always
    rounded down to the instrument's step, so rounding can only reduce risk.
    """
    check_stop(direction, entry, stop)
    require_positive("equity", equity)
    require_positive("fx_rate", fx_rate)
    if (risk_fraction is None) == (risk_amount is None):
        raise ValidationError("risk_mode", "give exactly one of risk_fraction or risk_amount", field="risk")
    if risk_fraction is not None:
        require_positive("risk_fraction", risk_fraction)
        if risk_fraction > 1:
            raise ValidationError(
                "risk_fraction_range", "risk_fraction must be at most 1", field="risk_fraction"
            )
        budget = equity * risk_fraction
    else:
        assert risk_amount is not None
        budget = require_positive("risk_amount", risk_amount)

    per_unit = -round_trip(direction, entry, stop, ONE, spec, costs).net_pnl * fx_rate
    raw = budget / per_unit
    quantity = floor_to_step(raw, spec.quantity_step)
    if quantity <= 0 or quantity < spec.min_quantity:
        raise ValidationError(
            "below_min_quantity",
            "the risk budget is too small for the minimum tradable quantity",
            field="quantity",
            raw_quantity=str(raw),
            min_quantity=str(max(spec.min_quantity, spec.quantity_step)),
        )
    notional_quote = quantity * entry * spec.multiplier
    if notional_quote < spec.min_notional:
        raise ValidationError(
            "below_min_notional",
            "the position is below the instrument's minimum notional",
            field="quantity",
            notional=str(notional_quote),
            min_notional=str(spec.min_notional),
        )
    at_stop = round_trip(direction, entry, stop, quantity, spec, costs)
    risk = -at_stop.net_pnl * fx_rate
    notional = notional_quote * fx_rate
    return PositionSize(
        quantity=quantity,
        raw_quantity=raw,
        risk_budget=budget,
        actual_risk=risk,
        actual_risk_fraction=risk / equity,
        risk_per_unit=per_unit,
        notional=notional,
        leverage=notional / equity,
        fees_at_stop=at_stop.fees * fx_rate,
        slippage_at_stop=at_stop.slippage * fx_rate,
        fx_rate=fx_rate,
    )


@dataclass(frozen=True, slots=True)
class RiskReward:
    target: Decimal
    gross_ratio: Decimal
    net_ratio: Decimal
    breakeven_win_rate: Decimal | None


def risk_reward(
    direction: Direction,
    entry: Decimal,
    stop: Decimal,
    target: Decimal,
    spec: InstrumentSpec,
    costs: CostModel | None = None,
) -> RiskReward:
    """Reward divided by risk, before and after costs. A net ratio <= 0 means costs consume the target."""
    check_stop(direction, entry, stop)
    require_positive("take_profit", target)
    if (target - entry) * sign(direction) <= 0:
        raise ValidationError(
            "target_wrong_side",
            "take-profit must be above entry for a long and below entry for a short",
            field="take_profits",
        )
    gross = abs(target - entry) / abs(entry - stop)
    risk = -round_trip(direction, entry, stop, ONE, spec, costs).net_pnl
    reward = round_trip(direction, entry, target, ONE, spec, costs).net_pnl
    net = reward / risk
    return RiskReward(target, gross, net, ONE / (ONE + net) if net > 0 else None)


@dataclass(frozen=True, slots=True)
class Drawdown:
    amount: Decimal
    fraction: Decimal
    peak_index: int
    trough_index: int
    current_fraction: Decimal


def max_drawdown(equity: Sequence[Decimal]) -> Drawdown:
    """Largest peak-to-trough fall. The fraction is relative to the running peak."""
    if not equity:
        raise ValidationError("empty_series", "equity series is empty", field="equity")
    peak, peak_i = equity[0], 0
    worst = Drawdown(ZERO, ZERO, 0, 0, ZERO)
    for i, value in enumerate(equity):
        if value > peak:
            peak, peak_i = value, i
        if peak <= 0:
            raise ValidationError(
                "non_positive_equity", "drawdown needs a positive equity peak", field="equity"
            )
        fraction = (peak - value) / peak
        if fraction > worst.fraction:
            worst = Drawdown(peak - value, fraction, peak_i, i, ZERO)
    current = (peak - equity[-1]) / peak
    return Drawdown(worst.amount, worst.fraction, worst.peak_index, worst.trough_index, current)


@dataclass(frozen=True, slots=True)
class Holding:
    """A valued position. ``market_value`` is signed and in reporting currency."""

    key: str
    asset_class: str
    currency: str
    market_value: Decimal


@dataclass(frozen=True, slots=True)
class Slice:
    key: str
    value: Decimal
    share: Decimal


@dataclass(frozen=True, slots=True)
class Exposure:
    gross: Decimal
    net: Decimal
    long: Decimal
    short: Decimal
    gross_leverage: Decimal | None
    by_instrument: list[Slice]
    by_asset_class: list[Slice]
    by_currency: list[Slice]
    hhi: Decimal | None
    effective_positions: Decimal | None
    largest_share: Decimal | None


def exposure(holdings: Sequence[Holding], equity: Decimal | None = None) -> Exposure:
    gross = sum((abs(h.market_value) for h in holdings), ZERO)
    net = sum((h.market_value for h in holdings), ZERO)
    long = sum((h.market_value for h in holdings if h.market_value > 0), ZERO)

    def group(attr: str) -> list[Slice]:
        totals: dict[str, Decimal] = defaultdict(lambda: ZERO)
        for h in holdings:
            totals[getattr(h, attr)] += abs(h.market_value)
        slices = [Slice(k, v, v / gross if gross else ZERO) for k, v in totals.items()]
        return sorted(slices, key=lambda x: (-x.value, x.key))

    by_instrument = group("key")
    hhi = sum((s.share**2 for s in by_instrument), ZERO) if gross else None
    return Exposure(
        gross=gross,
        net=net,
        long=long,
        short=long - net,
        gross_leverage=gross / equity if equity and equity > 0 else None,
        by_instrument=by_instrument,
        by_asset_class=group("asset_class"),
        by_currency=group("currency"),
        hhi=hhi,
        effective_positions=ONE / hhi if hhi else None,
        largest_share=by_instrument[0].share if by_instrument and gross else None,
    )


@dataclass(frozen=True, slots=True)
class StressRow:
    key: str
    shock: Decimal
    pnl: Decimal


def stress(holdings: Sequence[Holding], shocks: dict[str, Decimal]) -> tuple[Decimal, list[StressRow]]:
    """First-order P&L of instantaneous price shocks keyed by instrument, asset class, or ``*``."""
    for key, shock in shocks.items():
        if not shock.is_finite() or shock < -1:
            raise ValidationError("shock_range", "a price shock cannot be below -100%", field=key)
    rows = []
    for h in holdings:
        shock = shocks.get(h.key, shocks.get(h.asset_class, shocks.get("*", ZERO)))
        rows.append(StressRow(h.key, shock, h.market_value * shock))
    return sum((r.pnl for r in rows), ZERO), rows


MIN_CORRELATION_SAMPLES = 20


@dataclass(frozen=True, slots=True)
class Correlation:
    keys: list[str]
    matrix: list[list[float | None]]
    samples: list[list[int]]


def correlation_matrix(prices: dict[str, dict[int, float]]) -> Correlation:
    """Pearson correlation of log returns over the timestamps each pair shares.

    Pairs with fewer than MIN_CORRELATION_SAMPLES shared returns are reported as null.
    """
    keys = list(prices)
    matrix: list[list[float | None]] = [[None] * len(keys) for _ in keys]
    samples = [[0] * len(keys) for _ in keys]
    for i, a in enumerate(keys):
        for j in range(i, len(keys)):
            b = keys[j]
            shared = sorted(prices[a].keys() & prices[b].keys())
            n = max(len(shared) - 1, 0)
            samples[i][j] = samples[j][i] = n
            if n < MIN_CORRELATION_SAMPLES:
                continue
            ra = np.diff(np.log([prices[a][t] for t in shared]))
            rb = np.diff(np.log([prices[b][t] for t in shared]))
            if ra.std() == 0 or rb.std() == 0:
                continue
            value = 1.0 if i == j else float(np.corrcoef(ra, rb)[0, 1])
            matrix[i][j] = matrix[j][i] = value
    return Correlation(keys, matrix, samples)


def annualised_volatility(prices: Sequence[float], periods_per_year: float) -> float | None:
    if len(prices) < MIN_CORRELATION_SAMPLES + 1:
        return None
    returns = np.diff(np.log(prices))
    return float(returns.std(ddof=1) * math.sqrt(periods_per_year))


RUIN_ASSUMPTIONS = [
    "independent_trades",
    "constant_edge",
    "fixed_fraction",
    "diffusion_approximation",
    "infinite_horizon",
]


@dataclass(frozen=True, slots=True)
class RiskOfRuin:
    probability: float
    expected_log_growth: float
    edge_per_trade_r: float
    kelly_fraction: float
    assumptions: list[str]


def risk_of_ruin(
    win_rate: float, payoff_ratio: float, risk_fraction: float, ruin_drawdown: float
) -> RiskOfRuin:
    """Probability of ever losing ``ruin_drawdown`` of equity (diffusion approximation).

    With m and v the mean and variance of per-trade log growth and L = ln(1 - ruin_drawdown):
    P = exp(2 m L / v) if m > 0, otherwise 1.
    """
    checks = {"win_rate": win_rate, "risk_fraction": risk_fraction, "ruin_drawdown": ruin_drawdown}
    for name, value in checks.items():
        if not math.isfinite(value) or not 0 < value < 1:
            raise ValidationError("must_be_fraction", f"{name} must be strictly between 0 and 1", field=name)
    if not math.isfinite(payoff_ratio) or payoff_ratio <= 0:
        raise ValidationError("must_be_positive", "payoff_ratio must be positive", field="payoff_ratio")
    up, down = math.log1p(payoff_ratio * risk_fraction), math.log1p(-risk_fraction)
    mean = win_rate * up + (1 - win_rate) * down
    variance = win_rate * (1 - win_rate) * (up - down) ** 2
    probability = 1.0 if mean <= 0 else math.exp(2 * mean * math.log1p(-ruin_drawdown) / variance)
    return RiskOfRuin(
        probability=min(probability, 1.0),
        expected_log_growth=mean,
        edge_per_trade_r=win_rate * payoff_ratio - (1 - win_rate),
        kelly_fraction=max(win_rate - (1 - win_rate) / payoff_ratio, 0.0),
        assumptions=RUIN_ASSUMPTIONS,
    )
