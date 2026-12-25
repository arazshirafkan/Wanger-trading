# ADR-0008: A person's review never changes computed facts

Status: accepted, 25 December 2026

## Context

After the outcome is known, people remember their reasons differently.

## Decision

Replay is computed from the locked snapshot, order events and stored prices. The user's ratings and lessons go to
`replay_sessions` and are shown beside the computed scores, never mixed into them. The outcome stays hidden until asked
for. Copies of replay frames are not stored, so there are no `replay_events` or `replay_snapshots` tables.

## Consequences

A replay can always be recomputed. If a data source later drops old intraday bars, the chart may be shorter; the
snapshot is unaffected.
