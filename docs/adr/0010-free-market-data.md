# ADR-0010: Only free, documented market-data sources

Status: accepted, 25 December 2026

## Context

The project must cost nothing, and data must never be invented.

## Decision

Coinbase and Kraken for crypto and forex, FRED for index and commodity reference closes, Twelve Data for shares with the
user's own free key, and Frankfurter for daily currency rates. Futures contracts have specifications but no free legal
price source, so they show "no data source".

## Consequences

Forex from Kraken is that venue's price, not the interbank market. Free terms may not allow public redisplay; a public
operator must check them.
