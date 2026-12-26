# ADR-0012: Server sessions instead of access and refresh tokens

Status: accepted, 26 December 2026

## Context

The requirements mention refresh tokens. They belong to designs in which a signed access token is valid without asking the
server, so it must live briefly and be renewed.

## Decision

The browser holds one random token in an `HttpOnly`, `SameSite=Lax` cookie. Every request looks its hash up in `sessions`.
A session ends after 14 days, after 3 days without use, on sign-out, when the owner ends it in the device list, and, for
all other devices, when the password changes. There are no access or refresh tokens.

## Consequences

Ending a session works at once, and a script in the page cannot read the token. Each request costs one indexed query. Clients
outside a browser would need tokens of their own; none exist, so that is not built.
