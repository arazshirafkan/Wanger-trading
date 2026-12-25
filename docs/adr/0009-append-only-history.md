# ADR-0009: The database enforces append-only history

Status: accepted, 25 December 2026

## Context

A journal that can be silently rewritten is worthless for learning.

## Decision

Triggers reject `UPDATE`, `DELETE` and `TRUNCATE` on the history tables. Decision snapshots also carry a SHA-256 of
their content. Deleting an account or an owned parent record opts in for one transaction with
`SET LOCAL wanger.allow_purge = 'on'`.

## Consequences

Corrections are new rows. A database superuser can still remove triggers, so the hash is evidence of accidental or
casual change, not proof against the operator.
