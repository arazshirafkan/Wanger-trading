# ADR-0006: Paper trading only, filled from live quotes

Status: accepted, 25 December 2026

## Context

Version 1 must not touch real money. Simulations that fill at the last price teach bad habits.

## Decision

There is no broker adapter and no field for broker credentials. The `quote-v1` model fills at the live bid or ask plus
slippage, caps each fill at a share of the average minute volume, and stores its assumptions with every execution.
Stale quotes and closed markets never fill. Position accounting is margin style; the balance is the sum of the
ledger.

## Consequences

Quotes are polled, so a price touched between two checks can be missed; the interface says so. Funding, borrowing cost and
liquidation are not modelled.
