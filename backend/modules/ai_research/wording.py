"""Facts as plain sentences for a language model.

Models misread raw fractions and field names ("0.7256" became "0.73%"). Sentences with the unit written out leave
nothing to convert, and the prompt is shorter.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

FRACTIONS = {
    "change", "annualised", "confidence", "share", "daily_loss_used", "daily_loss_limit", "total_return", "max_drawdown",
    "buy_and_hold", "fee_rate", "slippage_rate", "ci_low", "ci_high",
}  # fmt: skip
METRICS = {
    "net_pnl": "Net result of all closed trades: {value} {currency}, from {n} trades",
    "win_rate": "Win rate (share of winning trades): {value}, from {n} trades; the true rate may be "
    "anywhere from {ci_low} to {ci_high}",
    "expectancy": "Average result per trade: {value} {currency}, from {n} trades",
    "profit_factor": "Profit factor (money won divided by money lost): {value}, from {n} trades",
    "average_r": "Average result per trade measured in units of the planned risk (R): {value} R, from {n} trades",
    "max_drawdown_pct": "Largest fall from a peak of the account: {value}, from {n} trades",
    "sharpe": "Sharpe ratio (return compared with its ups and downs): {value}, from {n} daily returns",
}
SENTENCES = {
    "quote": "{symbol} last traded at {last} {currency} ({freshness} price)",
    "price_change": "{symbol} changed by {change} over the last {bars} bars of {timeframe}",
    "range": "{symbol} moved between {low} and {high} over the last {bars} bars",
    "volatility": "Yearly volatility of {symbol} is {annualised}, measured on {bars} bars",
    "regime": "The {aspect} of {symbol} is classed as {label}, with {confidence} confidence",
    "data_gaps": "{missing} of {expected} expected bars of {symbol} are missing",
    "risk_limits": "The user's own limits: equity {equity} {currency}, daily loss at most {daily_loss_limit} of it, at most "
    "{open_positions_limit} open positions",
    "risk_today": "Lost today: {daily_loss_used} of equity (state: {state}); open positions: {open_positions}",
    "exposure": "{name}: gross exposure {gross} {currency}, net exposure {net} {currency}, leverage {leverage} times",
    "concentration": "{name}: {symbol} is {share} of the exposure; that equals {effective_positions} independent positions",
    "sample": "{n} closed trades: {wins} wins, {losses} losses, {breakeven} break-even",
    "group": "{group}: average result {expectancy} {currency} per trade, from {n} trades",
    "strategy": "Strategy {name} has {versions} saved versions",
    "backtest": "Backtest on {symbol}, {bars} bars of {timeframe}, fee {fee_rate} and slippage {slippage_rate} per side",
    "backtest_metric": "Backtest, {segment} part: return {total_return}, Sharpe ratio {sharpe}, largest fall {max_drawdown}, "
    "{trades} trades; simply holding would have returned {buy_and_hold}",
}


def _show(name: str, value: Any) -> str:
    if value is None:
        return "unknown"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value).replace("_", " ")
    if name in FRACTIONS:
        return f"{number * 100:.2f}".rstrip("0").rstrip(".") + "%"
    # Large prices need no more than two decimals; small ones keep their digits.
    return str(value) if abs(number) < 1000 else f"{number:.2f}".removesuffix(".00")


def sentence(fact: dict[str, Any]) -> str:
    code, params = fact["code"], fact["params"]
    shown = defaultdict(lambda: "unknown", {k: _show(k, v) for k, v in params.items()})
    if code == "metric" and params.get("metric") in METRICS:
        template = METRICS[params["metric"]]
        if params["metric"] in ("win_rate", "max_drawdown_pct"):
            shown["value"] = _show("share", params["value"])
        if params["metric"] == "win_rate" and "ci_low" not in params:
            template = template.split(";")[0]
    elif code in SENTENCES:
        template = SENTENCES[code]
    else:  # patterns and test warnings: names and figures as they are
        return f"{code.replace('_', ' ')}: " + ", ".join(
            f"{k.replace('_', ' ')} {v if isinstance(v, dict) else _show('', v)}" for k, v in params.items()
        )
    return template.format_map(shown)


def fact_sheet(facts: list[dict[str, Any]], unavailable: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "facts": {f["key"]: sentence(f) for f in facts},
        "unavailable": [f"{u['what']}: {u['reason']}".replace("_", " ") for u in unavailable],
    }
