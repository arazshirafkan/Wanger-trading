# ADR-0003: Synchronous database access

Status: accepted, 25 December 2026

## Context

Requests are short transactions. Async sessions make lazy loading and transaction boundaries easy to get wrong.

## Decision

Synchronous SQLAlchemy with psycopg in FastAPI's thread pool. The transaction commits before the response is sent.

## Consequences

Concurrency is bounded by the thread and connection pools. Add API processes to go beyond it.
