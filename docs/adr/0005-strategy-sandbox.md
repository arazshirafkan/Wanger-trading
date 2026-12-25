# ADR-0005: User strategies run in a locked-down process

Status: accepted, 25 December 2026

## Context

Python inside the API process can reach every secret and every user's data. Language-level restrictions alone have
always been escaped.

## Decision

Several independent layers: a syntax-tree screen that explains what is refused; a separate process without environment
or site packages; restricted builtins; CPU, memory, file and process limits; and a seccomp allow-list that denies
opening files, sockets and new programs even if everything above fails. The reply is checked as untrusted input.
Linux only: elsewhere Python strategies are refused, and rule-based strategies still work.

## Consequences

No third-party libraries in strategies. A kernel flaw reachable through the few allowed system calls would remain, so a
public installation should run the worker on its own host or set `WANGER_STRATEGY_SANDBOX_ENABLED=false`.
