# ADR-0013: One upstream line per venue, server-sent events to browsers

Status: accepted, 26 December 2026

## Context

Charts should move without each browser polling, and venues limit connections.

## Decision

Each API process opens at most one WebSocket to Coinbase and one to Kraken, only while somebody watches. Prices go to
browsers as server-sent events, twice a second at most, and only the newest price per instrument waits for a slow reader.
A line that is silent for 30 seconds is reopened with growing, random pauses. A stream lasts ten minutes, then the browser
reconnects, which checks its session again.

If Coinbase fails, prices of 14 crypto pairs may be **shown** from Kraken, labelled as a replacement. They never fill
paper orders, value portfolios, fire alerts or enter backtests, and two venues are never mixed in one series.

## Consequences

Server-sent events need no extra protocol, pass the usual proxies and reconnect by themselves. Streaming is for display;
paper orders and alerts are still evaluated by the worker from quotes it reads itself.
