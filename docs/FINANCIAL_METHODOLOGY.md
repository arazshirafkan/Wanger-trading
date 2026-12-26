# Financial methodology

How the numbers on screen are made, and what they cannot tell. Position sizing, costs, exposure and risk of ruin are in
the [risk engine specification](RISK_ENGINE_SPEC.md).

Rules for every figure:

- Only **closed bars** are used, except the live price and the scanner's "change". The bar that is still forming is drawn
  as unfinished, and indicator values on it are marked provisional.
- A value that cannot be computed is absent, with a reason. Warm-up periods are empty, not zero.
- FRED publishes one price per day. Indicators that need a high and a low, or volume, are refused for such series.
- Money is `Decimal`; indicators and statistics are floating-point numbers.

## Indicators

Implemented in `backend/modules/analysis/indicators.py`. `tests/financial/test_indicators.py` checks them against second
implementations, hand-worked values and [TA-Lib](https://ta-lib.org), which is used only by the tests.

| Indicator | Default | Definition |
|---|---|---|
| SMA, WMA | 20 | Mean of the last *n* closes; WMA weights them 1 … *n* |
| EMA | 20 | `α = 2 / (n + 1)`, seeded with the SMA of the first *n* values |
| RSI | 14 | Wilder's smoothing (`α = 1 / n`); 50 when the price did not move at all |
| MACD | 12, 26, 9 | EMA difference, its EMA, and the difference between both |
| Bollinger Bands | 20, 2 | SMA ± *k* population standard deviations |
| ATR | 14 | Wilder's smoothing of the true range; starts at the second bar |
| ADX, +DI, −DI | 14 | Wilder |
| Stochastic | 14, 3, 3 | Slow %K and %D; 50 when the range is zero |
| Ichimoku | 9, 26, 52 | Spans drawn 26 bars ahead. The lagging line is a drawing and never feeds a decision |
| Supertrend | 10, 3 | Bands of 3 ATR around the middle of the bar that only tighten until the close breaks them |
| CCI | 20 | Typical price, mean absolute deviation, factor 0.015 |
| OBV | – | Running sum of volume with the sign of the price change |
| ROC | 10 | Price change over *n* bars |
| VWAP | – | From midnight UTC on intraday bars. On daily bars a session average means nothing, so the last 20 bars are averaged |
| Volume profile | 40 bands | Each bar's volume is spread evenly over its range: **an estimate**, because bars do not say at which price trading happened |
| Fibonacci | – | Retracement and projection of a move that the user marks |

Two programs can differ in the first bars of an EMA, RSI or ATR because they seed it differently. After a few hundred bars
the difference disappears.

## Analysis of an instrument

Needs at least 120 closed bars; with fewer the answer is "insufficient data". Up to 600 bars are read.

| Part | Method |
|---|---|
| Structure | A turning point is higher (lower) than 3 bars on each side, so the newest 3 bars can never hold one. The last two highs and lows are compared |
| Support, resistance | Turning points of the last 250 bars less than one ATR apart form a zone. The number of touches is shown |
| Breakout | Last close against the highest high and lowest low of the 20 bars before it |
| Reversal hint | Price makes a new extreme while RSI does not. Common and unreliable; the interface says so |
| Statistics | Mean log return with its 95 % interval, volatility, skew, excess kurtosis, autocorrelation with its significance |
| Relative strength | Return minus Bitcoin's (crypto) or the S&P 500's over the same bars, with beta and correlation |
| Other timeframes | The same score on the neighbouring timeframes, and whether they agree |

### The score

Each condition gives −1 (bearish) to 1 (bullish) and has a fixed weight. The score is the weighted mean of the conditions
that could be measured; the others are left out, not counted as zero. From 0.25 it reads "bullish", from −0.25 "bearish".

| Condition | Weight |
|---|---|
| Close against SMA 50; close against SMA 200 | 2 each |
| SMA 50 against SMA 200; directional movement, if ADX is at least 20 | 1 each |
| Market structure; 20-bar breakout | 2 each |
| RSI level (above 70 or below 30 counts half); MACD histogram; divergence | 1 each |
| Volume flow (OBV) | 1 |

**The weights are conventions, not results.** Nobody has shown that this score predicts prices, and it must not be read as a
probability. Several conditions measure almost the same thing, so agreement among them is weaker evidence than it looks.

### Scenarios

Three "if … then" descriptions. Every price in them is a measured level; when none was found, the field stays empty. They
are not entries, stops or targets, and no probability is given.

## Scanner

Every 10 to 15 minutes the worker measures all shared instruments, and private ones on a watchlist, on 1h and 1d bars.
*Unusual* means the last closed bar moved more than 2.5 times the usual deviation of the previous 60, or its volume was
more than 2.5 times the mean of the 20 before.

## Portfolio risk

Today's holdings are applied to past daily returns, with constant weights. Needs 60 shared returns.

| Figure | Definition |
|---|---|
| Historical VaR | The loss exceeded on fewer than 1 − *c* of the days. Shown only with 5 or more days in the tail: 100 days for 95 %, 500 for 99 % |
| Historical CVaR | Mean loss on the days at or beyond VaR |
| Parametric VaR, CVaR | Normal distribution with mean zero. Understates rare losses |
| 10-day figures | One day × √10, which assumes independent days |
| Risk contribution | `wᵢ (Σw)ᵢ / wᵀΣw`; adds up to 1 |
| Diversification ratio | Weighted volatility of the parts divided by volatility of the whole |
| Rebalancing | Equal or inverse-volatility weights over long holdings. A calculation; no orders are created |

VaR says nothing about how bad the days beyond it are, and the past window may contain no crisis.

## Margin

Isolated margin without fees or funding. Long: `P = E (1 − 1/L) / (1 − m)`. Short: `P = E (1 + 1/L) / (1 + m)`. Real venues use
tiers and formulas of their own, so the liquidation price is an estimate.

## Paper trading results

The equity curve is stored every 15 minutes while something changes. Deposits are taken out of the growth figure
(time-weighted). Fills use live quotes, fees, slippage and at most a tenth of the average minute's volume per evaluation. There is no market impact,
queue position, funding or borrowing cost, so **real results would usually be worse**.

## Backtests

- A signal from closed bar *i* is filled at the open of bar *i* + 1, with fees and slippage. If the stop and the target are
  both inside one bar, the stop is assumed to come first.
- A higher timeframe becomes visible only after its bar has closed.
- The first 70 % of the data chooses parameters and the last 30 % judges them; walk-forward repeats that on moving windows.
- The Sharpe ratio is deflated for the number of variations tried. Fewer than 30 trades raises a warning.
- Sharpe and Sortino use a risk-free rate of zero and are annualised with the number of bars the market trades per year.

| Metric | Definition | Absent when |
|---|---|---|
| Yearly growth | `(1 + total) ^ (1 / years) − 1` | under half a year |
| Sharpe | mean / standard deviation of bar returns × √bars per year | under 20 bars |
| Sortino | mean / downside deviation from zero × √bars per year | under 20 bars |
| Calmar | yearly growth / largest drawdown | either is missing |
| Recovery factor | net profit / largest fall in money | no fall |
| Profit factor, win rate, expectancy | from closed trades after costs | under 5 trades |

**Known limits, also shown on each result:** only instruments that still trade are listed (survivorship), one instrument at
a time, unlimited liquidity, no funding or borrowing cost.

## Not offered

Sector allocation, because no free source of sector data with suitable terms is known. Corporate actions are not applied:
the free share source is unproven here, so treat long share histories with care.
