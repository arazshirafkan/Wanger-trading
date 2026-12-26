"""Bar-by-bar backtest simulation and robustness diagnostics.

Statistics use binary floats: results are estimates whose modelling error is many orders of
magnitude larger than floating-point error (ADR-0004). Money that users own in the product
(ledger, journal, risk) always uses Decimal.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from statistics import NormalDist
from typing import Any

import numpy as np

from backend.core.errors import ValidationError

Bars = dict[str, list[float]]
Targets = Sequence[int | None]
EULER = 0.5772156649015329


@dataclass(frozen=True, slots=True)
class SimConfig:
    initial_capital: float = 10_000.0
    fee_rate: float = 0.001
    slippage_rate: float = 0.0005
    allocation: float = 1.0
    stop_loss: float | None = None
    take_profit: float | None = None
    allow_short: bool = True
    bars_per_year: float = 365.0


@dataclass(slots=True)
class SimTrade:
    direction: int
    entry_index: int
    entry_price: float
    quantity: float
    exit_index: int = -1
    exit_price: float = 0.0
    pnl: float = 0.0
    return_pct: float = 0.0
    reason: str = ""
    fees: float = 0.0
    slippage: float = 0.0  # already part of the fill prices; kept to show what it cost


@dataclass(frozen=True, slots=True)
class SimResult:
    equity: list[float]
    trades: list[SimTrade]
    exposure: float


def slice_bars(bars: Bars, start: int, end: int) -> Bars:
    return {k: v[start:end] for k, v in bars.items()}


def simulate(bars: Bars, targets: Targets, cfg: SimConfig) -> SimResult:
    """Signals from bar i fill at the open of bar i+1. Stops are checked intrabar, stop before target."""
    o, h, low, c = bars["open"], bars["high"], bars["low"], bars["close"]
    n = len(c)
    if n < 2 or len(targets) != n:
        raise ValidationError("not_enough_data", "backtest needs at least two bars and one target per bar")
    cash, trade, pending = cfg.initial_capital, None, None
    equity: list[float] = []
    trades: list[SimTrade] = []
    in_market = 0

    def close(t: SimTrade, i: int, price: float, reason: str) -> float:
        fill = price * (1 - t.direction * cfg.slippage_rate)
        gross = (fill - t.entry_price) * t.quantity * t.direction
        fees = fill * t.quantity * cfg.fee_rate
        entry_fee = t.entry_price * t.quantity * cfg.fee_rate
        t.exit_index, t.exit_price, t.reason = i, fill, reason
        t.pnl = gross - fees - entry_fee
        t.fees = fees + entry_fee
        t.slippage += abs(price - fill) * t.quantity
        t.return_pct = t.pnl / (t.entry_price * t.quantity)
        trades.append(t)
        return gross - fees

    for i in range(n):
        if pending is not None:
            current = trade.direction if trade else 0
            if pending != current:
                if trade:
                    cash += close(trade, i, o[i], "signal")
                    trade = None
                if pending != 0 and cash > 0 and (pending > 0 or cfg.allow_short):
                    fill = o[i] * (1 + pending * cfg.slippage_rate)
                    # Reserve the entry fee, so a fully allocated account does not go into debt.
                    quantity = cash * cfg.allocation / (fill * (1 + cfg.fee_rate))
                    cash -= fill * quantity * cfg.fee_rate
                    trade = SimTrade(pending, i, fill, quantity, slippage=abs(fill - o[i]) * quantity)
            pending = None
        if trade:
            in_market += 1
            k = trade.direction
            stop = trade.entry_price * (1 - k * cfg.stop_loss) if cfg.stop_loss else None
            goal = trade.entry_price * (1 + k * cfg.take_profit) if cfg.take_profit else None
            if stop is not None and (low[i] <= stop if k > 0 else h[i] >= stop):
                cash += close(trade, i, min(o[i], stop) if k > 0 else max(o[i], stop), "stop_loss")
                trade = None
            elif goal is not None and (h[i] >= goal if k > 0 else low[i] <= goal):
                cash += close(trade, i, max(o[i], goal) if k > 0 else min(o[i], goal), "take_profit")
                trade = None
        if i == n - 1 and trade:
            cash += close(trade, i, c[i], "end_of_data")
            trade = None
        open_pnl = (c[i] - trade.entry_price) * trade.quantity * trade.direction if trade else 0.0
        equity.append(cash + open_pnl)
        wanted = targets[i]
        previous = targets[i - 1] if i else None
        if wanted is not None:
            held = trade.direction if trade else 0
            # After a stop-out, wait for the strategy to change its mind before re-entering.
            if wanted != held and (trade is not None or wanted == 0 or wanted != previous or i == 0):
                pending = wanted
    return SimResult(equity, trades, in_market / n)


def _returns(equity: Sequence[float], initial: float) -> np.ndarray:
    series = np.asarray([initial, *equity], dtype=float)
    if (series <= 0).any():
        first = int(np.argmax(series <= 0))
        series = series[:first]
    return np.diff(series) / series[:-1] if len(series) > 1 else np.asarray([])


def _sharpe(returns: np.ndarray, periods: float) -> float | None:
    if len(returns) < 20:
        return None
    sd = returns.std(ddof=1)
    return float(returns.mean() / sd * math.sqrt(periods)) if sd > 1e-15 else None


def metrics(result: SimResult, bars: Bars, cfg: SimConfig) -> dict[str, float | int | None]:
    equity = np.asarray([cfg.initial_capital, *result.equity])
    peaks = np.maximum.accumulate(equity)
    returns = _returns(result.equity, cfg.initial_capital)
    years = len(result.equity) / cfg.bars_per_year
    total = equity[-1] / cfg.initial_capital - 1
    pnls = [t.pnl for t in result.trades]
    wins, losses = [p for p in pnls if p > 0], [p for p in pnls if p < 0]
    downside = math.sqrt(float(np.mean(np.minimum(returns, 0) ** 2))) if len(returns) else 0.0
    enough = len(returns) >= 20
    deepest = float(((peaks - equity) / peaks).max())
    cagr = float((1 + total) ** (1 / years) - 1) if years >= 0.5 and total > -1 else None
    fall = float((peaks - equity).max())
    under = longest = 0
    for below in equity < peaks:
        under = under + 1 if below else 0
        longest = max(longest, under)
    hold = np.asarray([bars["open"][0], *bars["close"]], dtype=float)
    hold_returns = np.diff(hold) / hold[:-1]
    return {
        "bars": len(result.equity),
        "trades": len(pnls),
        "total_return": float(total),
        "net_profit": float(equity[-1] - cfg.initial_capital),
        "cagr": cagr,
        "annual_volatility": float(returns.std(ddof=1) * math.sqrt(cfg.bars_per_year)) if enough else None,
        "max_drawdown": deepest,
        "longest_drawdown_bars": longest,
        "calmar": cagr / deepest if cagr is not None and deepest > 1e-12 else None,
        "recovery_factor": float(equity[-1] - cfg.initial_capital) / fall if fall > 1e-9 else None,
        "sharpe": _sharpe(returns, cfg.bars_per_year),
        "sortino": float(returns.mean() / downside * math.sqrt(cfg.bars_per_year))
        if enough and downside > 1e-15
        else None,
        "win_rate": len(wins) / len(pnls) if len(pnls) >= 5 else None,
        "profit_factor": sum(wins) / -sum(losses) if losses and len(pnls) >= 5 else None,
        "average_win": float(np.mean(wins)) if wins else None,
        "average_loss": float(np.mean(losses)) if losses else None,
        "expectancy": float(np.mean(pnls)) if len(pnls) >= 5 else None,
        "average_bars_held": float(np.mean([t.exit_index - t.entry_index for t in result.trades]))
        if pnls
        else None,
        "total_fees": sum(t.fees for t in result.trades),
        "total_slippage": sum(t.slippage for t in result.trades),
        "average_trade_return": float(np.mean([t.return_pct for t in result.trades])) if pnls else None,
        "exposure": result.exposure,
        "buy_and_hold_return": bars["close"][-1] / bars["open"][0] - 1,
        "buy_and_hold_max_drawdown": float((1 - hold / np.maximum.accumulate(hold)).max()),
        "buy_and_hold_sharpe": _sharpe(hold_returns, cfg.bars_per_year),
    }


def monthly_returns(equity: Sequence[float], ts: Sequence[float], initial: float) -> list[list[float | None]]:
    """[year, month, return] per calendar month in UTC. The first and last month may be incomplete."""
    last: dict[tuple[int, int], float] = {}
    for value, t in zip(equity, ts, strict=True):
        day = datetime.fromtimestamp(t, UTC)
        last[(day.year, day.month)] = value
    out: list[list[float | None]] = []
    before = initial
    for (year, month), value in last.items():
        out.append([year, month, value / before - 1 if before > 0 else None])
        before = value
    return out


def underwater(equity: Sequence[float], initial: float) -> list[float]:
    """Fall from the highest value so far, as a negative fraction or zero."""
    values = np.asarray(equity, dtype=float)
    peaks = np.maximum(np.maximum.accumulate(values), initial)
    return [float(x) for x in values / peaks - 1]


def optimisation(
    bars: Bars, grid: Sequence[dict[str, float]], targets: Sequence[Targets], cfg: SimConfig, split: int
) -> dict[str, Any]:
    """Every parameter set on the first 70% and on the unseen rest.

    ``rank_correlation`` tells whether doing well before helped afterwards. Near zero or below, choosing the best row
    means choosing luck.
    """
    parts = (slice_bars(bars, 0, split), slice_bars(bars, split, len(bars["close"])))
    rows: list[dict[str, Any]] = []
    for params, t in zip(grid, targets, strict=True):
        before = metrics(simulate(parts[0], t[:split], cfg), parts[0], cfg)
        after = metrics(simulate(parts[1], t[split:], cfg), parts[1], cfg)
        keys = ("sharpe", "total_return", "max_drawdown", "trades")
        rows.append(
            {
                "params": params,
                "in_sample": {k: before[k] for k in keys},
                "out_of_sample": {k: after[k] for k in keys},
            }
        )
    pairs = [(r["in_sample"]["sharpe"], r["out_of_sample"]["sharpe"]) for r in rows]
    known = np.asarray([p for p in pairs if p[0] is not None and p[1] is not None], dtype=float)
    correlation = None
    if len(known) >= 8:
        ranks = np.apply_along_axis(_ranks, 0, known)
        if ranks.std(axis=0).min() > 0:
            correlation = float(np.corrcoef(ranks.T)[0, 1])
    order = sorted(range(len(rows)), key=lambda i: -(rows[i]["in_sample"]["sharpe"] if rows[i]["in_sample"]["sharpe"] is not None else -math.inf))  # fmt: skip
    return {"rows": [{**rows[i], "is_default": i == 0} for i in order], "rank_correlation": correlation}


def _ranks(x: np.ndarray) -> np.ndarray:
    """Ranks where equal values share their mean rank (Spearman)."""
    _, inverse, counts = np.unique(x, return_inverse=True, return_counts=True)
    ends = np.cumsum(counts)
    return np.asarray((ends - (counts - 1) / 2)[inverse])


LIMITATIONS = [
    "survivorship",
    "one_instrument",
    "next_open_fill",
    "no_funding_or_borrowing_cost",
    "unlimited_liquidity",
]


def monte_carlo(
    trades: Sequence[SimTrade], cfg: SimConfig, *, runs: int = 2000, seed: int = 7
) -> dict[str, Any] | None:
    """Bootstrap trade returns with replacement. Shows the spread luck alone could produce."""
    if len(trades) < 20:
        return None
    r = np.asarray([t.return_pct for t in trades]) * cfg.allocation
    rng = np.random.default_rng(seed)
    growth = np.cumprod(1 + np.maximum(rng.choice(r, size=(runs, len(r))), -1), axis=1)
    growth = np.concatenate([np.ones((runs, 1)), growth], axis=1)
    peaks = np.maximum.accumulate(growth, axis=1)
    drawdowns = ((peaks - growth) / peaks).max(axis=1)
    final = growth[:, -1] - 1
    q = [5, 25, 50, 75, 95]
    return {
        "runs": runs,
        "seed": seed,
        "trades": len(r),
        "final_return": dict(zip(map(str, q), np.percentile(final, q).tolist(), strict=True)),
        "max_drawdown": dict(zip(map(str, q), np.percentile(drawdowns, q).tolist(), strict=True)),
        "probability_of_loss": float((final < 0).mean()),
    }


def parameter_grid(parameters: Sequence[dict[str, Any]], *, limit: int = 48) -> list[dict[str, float]]:
    """Evenly spaced grid across each range, with at most ``limit`` combinations; defaults included."""
    default = {p["name"]: float(p["default"]) for p in parameters}
    if not parameters:
        return [default]
    per_axis = max(int(limit ** (1 / len(parameters))), 2)
    while per_axis > 1 and per_axis ** len(parameters) > limit:
        per_axis -= 1
    axes = []
    for p in parameters:
        raw = np.linspace(p["min"], p["max"], per_axis) if per_axis > 1 else [p["default"]]
        snapped = {
            min(max(p["min"] + round((v - p["min"]) / p["step"]) * p["step"], p["min"]), p["max"])
            for v in raw
        }
        axes.append(sorted(float(round(v)) if p.get("integer", True) else float(v) for v in snapped))
    grid = [dict(zip(default, combo, strict=True)) for combo in itertools.product(*axes)]
    return [default, *(g for g in grid if g != default)]


def neighbours(parameters: Sequence[dict[str, Any]]) -> list[tuple[str, dict[str, float]]]:
    """One-at-a-time perturbations of -20%, -10%, +10%, +20% of each parameter's range."""
    default = {p["name"]: float(p["default"]) for p in parameters}
    out: list[tuple[str, dict[str, float]]] = []
    for p in parameters:
        seen = {default[p["name"]]}
        for shift in (-0.2, -0.1, 0.1, 0.2):
            value = min(max(p["default"] + shift * (p["max"] - p["min"]), p["min"]), p["max"])
            value = float(round(value)) if p.get("integer", True) else float(value)
            if value not in seen:
                seen.add(value)
                out.append((p["name"], {**default, p["name"]: value}))
    return out


def walk_forward(
    bars: Bars, grid: Sequence[dict[str, float]], targets: Sequence[Targets], cfg: SimConfig, folds: int = 4
) -> dict[str, Any] | None:
    """Anchored walk-forward: choose the best Sharpe on all data so far, then trade the next unseen block."""
    n = len(bars["close"])
    block = n // (folds + 1)
    if block < 40:
        return None
    rows, capital = [], cfg.initial_capital
    for fold in range(1, folds + 1):
        split, end = block * fold, (block * (fold + 1) if fold < folds else n)
        train_bars = slice_bars(bars, 0, split)
        scored = []
        for i, t in enumerate(targets):
            m = metrics(simulate(train_bars, t[:split], cfg), train_bars, cfg)
            scored.append((m["sharpe"] if m["sharpe"] is not None else -math.inf, -i))
        best_score, neg = max(scored)
        best = -neg
        test_bars = slice_bars(bars, split, end)
        test = metrics(simulate(test_bars, targets[best][split:end], cfg), test_bars, cfg)
        capital *= 1 + (test["total_return"] or 0.0)
        rows.append(
            {
                "fold": fold,
                "train_bars": split,
                "test_bars": end - split,
                "test_from": bars["ts"][split],
                "test_to": bars["ts"][end - 1],
                "params": grid[best],
                "train_sharpe": best_score if math.isfinite(best_score) else None,
                "test_sharpe": test["sharpe"],
                "test_return": test["total_return"],
                "test_max_drawdown": test["max_drawdown"],
                "test_trades": test["trades"],
            }
        )
    return {
        "folds": rows,
        "combined_test_return": capital / cfg.initial_capital - 1,
        "combinations": len(grid),
    }


def deflated_sharpe(returns: np.ndarray, trial_sharpes: Sequence[float], periods: float) -> float | None:
    """Bailey & Lopez de Prado (2014): probability that the true Sharpe beats the best of N lucky trials.

    ``trial_sharpes`` are annualised; everything is converted to per-bar units.
    """
    if len(returns) < 60 or returns.std() < 1e-15 or len(trial_sharpes) < 2:
        return None
    observed = float(returns.mean() / returns.std(ddof=1))
    z = (returns - returns.mean()) / returns.std()
    skew, kurtosis = float((z**3).mean()), float((z**4).mean())
    spread = float(np.std(np.asarray(trial_sharpes) / math.sqrt(periods), ddof=1))
    trials, normal = len(trial_sharpes), NormalDist()
    expected_max = spread * (
        (1 - EULER) * normal.inv_cdf(1 - 1 / trials) + EULER * normal.inv_cdf(1 - 1 / (trials * math.e))
    )
    variance = 1 - skew * observed + (kurtosis - 1) / 4 * observed**2
    if variance <= 0:
        return None
    return normal.cdf((observed - expected_max) * math.sqrt(len(returns) - 1) / math.sqrt(variance))


def diagnostics(
    bars: Bars,
    parameters: Sequence[dict[str, Any]],
    grid: Sequence[dict[str, float]],
    targets: Sequence[Targets],
    neighbour_sets: Sequence[tuple[str, dict[str, float]]],
    neighbour_targets: Sequence[Targets],
    cfg: SimConfig,
) -> dict[str, Any]:
    """Everything except the headline run. ``grid[0]`` must be the default parameter set."""
    n = len(bars["close"])
    split = int(n * 0.7)
    in_bars, out_bars = slice_bars(bars, 0, split), slice_bars(bars, split, n)
    base = targets[0]
    in_sample = metrics(simulate(in_bars, base[:split], cfg), in_bars, cfg)
    out_sample = metrics(simulate(out_bars, base[split:], cfg), out_bars, cfg)
    results = [simulate(bars, t, cfg) for t in targets]
    all_metrics = [metrics(r, bars, cfg) for r in results]
    sharpes = [m["sharpe"] for m in all_metrics if m["sharpe"] is not None]
    sensitivity: list[dict[str, Any]] = []
    for (name, params), t in zip(neighbour_sets, neighbour_targets, strict=True):
        m = metrics(simulate(bars, t, cfg), bars, cfg)
        sensitivity.append(
            {
                "parameter": name,
                "value": params[name],
                "sharpe": m["sharpe"],
                "total_return": m["total_return"],
            }
        )
    tuned = optimisation(bars, grid, targets, cfg, split) if len(targets) > 1 else None
    walk = walk_forward(bars, grid, targets, cfg)
    dsr = deflated_sharpe(_returns(results[0].equity, cfg.initial_capital), sharpes, cfg.bars_per_year)

    flags: list[dict[str, Any]] = []
    if (all_metrics[0]["trades"] or 0) < 30:
        flags.append(
            {"code": "few_trades", "severity": "high", "value": all_metrics[0]["trades"], "threshold": 30}
        )
    a, b = in_sample["sharpe"], out_sample["sharpe"]
    if a is not None and b is not None and a > 0 and b < 0.5 * a:
        flags.append({"code": "out_of_sample_decay", "severity": "high", "value": b, "threshold": 0.5 * a})
    base_sharpe = all_metrics[0]["sharpe"]
    around = [s["sharpe"] for s in sensitivity if s["sharpe"] is not None]
    if (
        base_sharpe is not None
        and base_sharpe > 0
        and around
        and float(np.median(around)) < 0.5 * base_sharpe
    ):
        flags.append(
            {
                "code": "fragile_parameters",
                "severity": "high",
                "value": float(np.median(around)),
                "threshold": 0.5 * base_sharpe,
            }
        )
    if dsr is not None and dsr < 0.95:
        flags.append({"code": "deflated_sharpe_low", "severity": "medium", "value": dsr, "threshold": 0.95})
    if tuned and tuned["rank_correlation"] is not None and tuned["rank_correlation"] < 0.2:
        flags.append(
            {
                "code": "optimisation_does_not_carry_over",
                "severity": "high",
                "value": tuned["rank_correlation"],
                "threshold": 0.2,
            }
        )
    if walk and walk["combined_test_return"] <= 0:
        flags.append(
            {
                "code": "walk_forward_unprofitable",
                "severity": "high",
                "value": walk["combined_test_return"],
                "threshold": 0.0,
            }
        )
    return {
        "in_sample": in_sample,
        "out_of_sample": out_sample,
        "split_at": bars["ts"][split],
        "walk_forward": walk,
        "sensitivity": sensitivity,
        "trials": len(targets),
        "optimisation": tuned,
        "limitations": LIMITATIONS,
        "deflated_sharpe_probability": dsr,
        "monte_carlo": monte_carlo(results[0].trades, cfg),
        "flags": flags,
    }


def trade_dicts(trades: Sequence[SimTrade], ts: Sequence[float]) -> list[dict[str, Any]]:
    return [{**asdict(t), "entry_ts": ts[t.entry_index], "exit_ts": ts[t.exit_index]} for t in trades]
