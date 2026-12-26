"""Facts as plain sentences for a language model.

Models misread raw fractions and field names ("0.7256" became "0.73%"). Sentences with the unit written out leave
nothing to convert, and the prompt is shorter.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

FRACTIONS = {
    "change", "annualised", "confidence", "share", "daily_loss_used", "daily_loss_limit", "total_return", "max_drawdown",
    "buy_and_hold", "fee_rate", "slippage_rate", "ci_low", "ci_high", "weekly_loss_used", "weekly_loss_limit", "distance", "recent",
    "previous", "year_ago", "rate", "weight", "risk_share", "var_95", "cvar_95",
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
    "risk_limits": "The user's own limits: equity {equity} {currency}, daily loss at most {daily_loss_limit} of it, weekly loss at most "
    "{weekly_loss_limit}, at most "
    "{open_positions_limit} open positions",
    "risk_today": "Lost today: {daily_loss_used} of equity, lost in the last seven days: {weekly_loss_used} (state: {state}); open positions: {open_positions}",
    "exposure": "{name}: gross exposure {gross} {currency}, net exposure {net} {currency}, leverage {leverage} times",
    "concentration": "{name}: {symbol} is {share} of the exposure; that equals {effective_positions} independent positions",
    "sample": "{n} closed trades: {wins} wins, {losses} losses, {breakeven} break-even",
    "group": "{group}: average result {expectancy} {currency} per trade, from {n} trades",
    "analysis_score": "Conditions of {symbol} on {timeframe} bars: {bullish} bullish, {bearish} bearish, {neutral} neutral; "
    "balance {score} between minus one and plus one, called {label}. Other timeframes: {confirmation}. This describes the present, it "
    "is no forecast",
    "level": "The nearest measured {kind} of {symbol} is {price} {currency}, {distance} away, touched {touches} times",
    "comparison_return": "{symbol}, {bars} bars of {timeframe}: return {recent} over the latest {bars} bars, {previous} over the {bars} bars before them, "
    "{year_ago} over the same {bars} bars one year ago",
    "comparison_volatility": "{symbol}, {bars} bars of {timeframe}: annualised volatility {recent} in the latest {bars} bars, {previous} in "
    "the {bars} bars before them, {year_ago} in the same {bars} bars one year ago",
    "price_rank": "The price of {symbol} is at or above {share} of its closes over the last {bars} bars",
    "portfolio_value": "{name} is worth {value} {currency} in {positions} positions",
    "holding": "{name}: {symbol} is {weight} of the value and causes {risk_share} of the ups and downs",
    "portfolio_risk": "{name}: yearly volatility {annualised}, largest fall {max_drawdown}; on the worst twentieth of the days it lost "
    "at least {var_95}, on average {cvar_95} on those days, measured on {observations} past days",
    "correlation": "{name}: the average correlation of the holdings is {average}, where one means they move together",
    "strategy": "Strategy {name} has {versions} saved versions",
    "backtest": "Backtest on {symbol}, {bars} bars of {timeframe}, fee {fee_rate} and slippage {slippage_rate} per side",
    "backtest_metric": "Backtest, {segment} part: return {total_return}, Sharpe ratio {sharpe}, largest fall {max_drawdown}, "
    "{trades} trades; simply holding would have returned {buy_and_hold}",
}


# Numbers that belong to the wording of a definition. An answer may repeat them when it cites the definition.
SCALE_ENDS = (0, 50, 100, 200)
INDICATORS = {
    "rsi_14": ("The RSI over 14 bars", "RSI compares the size of recent rises with recent falls, from 0 to 100. High values mean strong "
               "buying, not that a fall must follow"),
    "macd_histogram": ("The MACD histogram", "The MACD histogram shows whether short-term momentum is growing (above zero) or fading "
                       "(below zero). It reacts late and gives many false turns in sideways markets"),
    "adx_14": ("The ADX over 14 bars", "ADX measures how strong a trend is, not its direction. Low values mean there is hardly a trend"),
    "atr_14": ("The ATR over 14 bars", "ATR is the usual distance the price travels within one bar, in the currency of the price"),
    "sma_50": ("The average price of 50 bars", "A 50-bar average smooths the price. It always lags behind it"),
    "sma_200": ("The average price of 200 bars", "A 200-bar average shows the long-term course. It turns very late"),
    "stochastic_k": ("The stochastic oscillator", "The stochastic oscillator shows where the price stands inside its recent range, from 0 "
                     "at the bottom to 100 at the top. In a strong trend it can stay at one end for long"),
}  # fmt: skip
MACRO = {
    "DFF": "The US federal funds rate", "DGS10": "The yield of 10-year US government bonds",
    "T10Y2Y": "The gap between 10-year and 2-year US bond yields", "CPIAUCSL": "The US consumer price index",
    "UNRATE": "The US unemployment rate", "VIXCLS": "The VIX, the expected swings of US shares",
    "DTWEXBGS": "The broad US dollar index",
}  # fmt: skip


def _macro(p: dict[str, Any]) -> str:
    level = _show("rate", p["rate"]) if "rate" in p else _show("value", p.get("value"))
    text = f"{MACRO.get(p['series'], p['series'])} is {level}"
    if "points" in p:
        unit = "percentage points" if p["unit"] == "percent" else "points"
        text += f", a change of {_show('points', p['points'])} {unit} since the figure before"
    elif "change" in p:
        since = "a year earlier" if p["change_kind"] == "yearly_percent" else "the figure before"
        text += f", a change of {_show('change', p['change'])} from {since}"
    return text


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
    if code == "macro":
        return _macro(params)
    if code in ("indicator", "definition") and params["name"] in INDICATORS:
        label, meaning = INDICATORS[params["name"]]
        return (
            meaning
            if code == "definition"
            else f"{label} of {params['symbol']} is {_show('value', params['value'])}"
        )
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
