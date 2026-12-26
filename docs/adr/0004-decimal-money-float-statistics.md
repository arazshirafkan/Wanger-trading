# ADR-0004: Decimal for money, floats for statistics

Status: accepted, 25 December 2026

## Context

Binary floats cannot represent 0.1, so balances drift. Simulating thousands of bars in Decimal is slow, and there the
modelling error is far larger than the rounding error.

## Decision

Anything a user owns or decides on (prices, quantities, fees, ledgers, risk, performance sums) is `Decimal` with 50
digits of working precision, `NUMERIC(38,18)` in the database and a string in JSON. Backtest statistics, regime
statistics and significance tests use floats and are labelled as estimates.

## Consequences

Ledgers reconcile exactly. The browser formats money but never calculates balances.
