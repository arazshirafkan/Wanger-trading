# Risk engine specification

Implemented in `backend/modules/risk/domain.py` and pinned by `tests/financial/test_risk_reference.py`. All arithmetic
is `Decimal` except correlation, volatility and risk of ruin, which are estimates.

## Symbols

`E` entry, `X` exit, `S` stop, `T` target, `Q` quantity, `M` contract multiplier, `s` = +1 long or −1 short, `f` fee per
side as a fraction of value, `k` slippage per side as a fraction, `c` fee per contract per side, `R` account-currency
value of one unit of the quote currency.

## Round trip

Slippage always works against the trader.

```
entry fill  E' = E · (1 + s·k)
exit fill   X' = X · (1 − s·k)
gross       = (X − E) · s · Q · M
fees        = (E' + X') · Q · M · f + 2 · Q · c
net         = (X' − E') · s · Q · M − fees
```

## Position size

```
budget    = equity · risk fraction    (or an amount)
per unit  = − net(E → S, Q = 1) · R
Q         = budget / per unit, rounded DOWN to the quantity step
```

Rounding down means the stated risk is never exceeded at the stop price. A gap through the stop can still lose more;
the decision guardian shows that scenario.

**Example.** Equity 10,000, risk 1 %, long at 100, stop 95, no costs: the budget is 100, the loss per unit is 5, so `Q` =
20 and the position is worth 2,000. With `f` = 0.1 % and `k` = 0, one unit loses 5 + 0.195, so `Q` = 19.249… before rounding.

Refused, each with its own error code: a stop on the wrong side or equal to the entry, zero or negative prices, NaN and
infinity, risk above 100 %, and a size below the minimum quantity or value.

## Reward to risk

`gross = |T − E| / |E − S|`; `net = net(E → T) / −net(E → S)`. The win rate that breaks even is `1 / (1 + net)`. It is
arithmetic about the plan, not an estimate of the chance to win.

## Drawdown

The largest fall from a running peak: `max((peak − value) / peak)`. The series starts with the starting equity, so an
immediate loss counts.

## Exposure

`gross = Σ|value|`, `net = Σ value`. Concentration is `HHI = Σ share²`, and the effective number of positions is `1 / HHI`.

Stress multiplies each position by a price shock, chosen by instrument, then asset class, then `*`. It is first order:
no volatility, liquidity or correlation effects.

Correlation is Pearson on log returns at shared times. A pair with fewer than 20 shared returns is shown as unknown.

VaR, CVaR, risk contribution and margin are defined in the [methodology](FINANCIAL_METHODOLOGY.md#portfolio-risk). The named
stress scenarios are assumptions by asset class, not reconstructions of real events.

## Risk of ruin

With `m` and `v` the mean and variance of the log growth of one trade and `L = ln(1 − D)` for a drawdown `D`:

```
P = 1 if m ≤ 0, else exp(2·m·L / v)
```

This assumes independent trades, a constant edge, a fixed risk fraction and an unlimited horizon, and approximates
trades by a continuous process. Every assumption is returned with the result and shown.

## Limits

| Limit | Default | When exceeded |
|---|---|---|
| Risk per trade | 1 % of equity | Blocks the plan |
| Loss per day, with the new trade at its stop | 3 % | Blocks the plan |
| Loss over the last seven days, with the new trade at its stop | 6 % | Blocks the plan |
| Reward to risk after costs | 1.5 | Warns |
| Open positions | 5 | Warns |
| Leverage | 1× | Warns |

Soft limits set by the user can be acknowledged and the acknowledgement is recorded. A plan that cannot be computed,
such as one without a stop, cannot be committed at all.

## Consistency score

The weighted share of passed checks among those that apply; the weights are visible and adjustable. It measures how
complete a plan is. **It is not a probability of profit.** Results carry the ruleset version (`guardian-1.1`).
