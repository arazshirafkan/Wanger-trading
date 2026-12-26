# Product requirements

## Problem

People who trade for themselves mostly judge a decision by its result. A lucky bad decision is repeated and a sound one
that lost is abandoned. Tools show prices and profits; few record what was known and intended at the time.

## People

| Who | Needs |
|---|---|
| Beginner | Learn sizing and stops without losing money; plain words |
| Part-time trader | A journal that explains results, and limits that are checked before the trade |
| Strategy builder | An honest test that says when a result is probably luck |
| Persian speaker | The whole product in Persian, right to left, with the Persian calendar if wanted |

## Principles

1. Five things stay separate: decision quality, execution quality, outcome, strategy performance and risk.
2. Every number shows its source, age or sample size.
3. No promise of profit, no signals, no pressure to trade more.
4. A check explains itself. The user can always see why.

## Requirements

| Module | Must | Where |
|---|---|---|
| Decision guardian | Block a plan without stop or size, over the risk limit or over the daily loss; warn about the rest | `/decisions` |
| Risk engine | Size from risk with fees, slippage, multiplier and currency; exposure; stress; ruin | `/risk` |
| Paper trading | Market, limit and stop orders; attached exits; partial fills; ledger equals executions | `/paper` |
| Journal | Manual, CSV and automatic entries; reasons, tags, images; edit history; export | `/journal` |
| Performance lab | 16 metrics, each with its sample; breakdowns; no metric below its minimum sample | `/performance` |
| Strategy lab | Immutable versions; costs; out-of-sample, walk-forward, sensitivity, Monte Carlo, deflated Sharpe | `/strategies` |
| Market intelligence | Quotes and candles with freshness; several instruments and timeframes | `/market` |
| Market regime | Trend, volatility, liquidity, correlation with their evidence | `/market` |
| Portfolio | Holdings, currency conversion, concentration, correlation, history | `/portfolio` |
| Decision replay | Outcome hidden first; three judgements; personal review | `/replay` |
| Learning engine | Statistical patterns with the trades behind them; lessons | `/learning` |
| AI researcher | Facts with citations; grounded model text; consent; cost ceiling | `/research` |

## Not in version 1

Real orders, broker connections, live automation, signals, social features, payments, push notifications, emails
about trades, and native phone apps.

## How success is measured

There are no users yet, so these are intentions: the share of paper trades that began with a committed plan, the share
of closed plans that were replayed, and fewer broken rules per user over time. Profit is deliberately not a measure.
The product collects no analytics; an operator who wants these figures must add them with consent.
