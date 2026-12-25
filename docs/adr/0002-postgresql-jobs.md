# ADR-0002: Jobs live in PostgreSQL; Redis is optional

Status: accepted, 25 December 2026

## Context

Backtests and order evaluation must survive a restart. A broker would be a second place that can lose work.

## Decision

A `jobs` table claimed with `FOR UPDATE SKIP LOCKED`. A job is queued in the same transaction as the data it is about.
Redis holds only rate-limit counters; without it each process counts for itself.

## Consequences

No lost or phantom jobs, one system to back up. Throughput is limited by polling, which is ample here. Run Redis when
more than one API process is used, or limits apply per process.
