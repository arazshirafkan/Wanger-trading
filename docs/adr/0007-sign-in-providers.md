# ADR-0007: Sign-in providers and a future Wanger Hub

Status: accepted, 25 December 2026

## Context

Users may later sign in through a Wanger Hub that does not exist yet. Inventing its address would be dishonest.

## Decision

`identities` stores a provider and its subject, separate from `users`. Google is a standard OpenID Connect provider with
PKCE, `state` and `nonce`. Any other provider that publishes discovery metadata needs a new entry in the provider list
of the identity module and its client id, secret and issuer as settings; no schema change.

An outside identity is never attached to an existing account because the email matches. The owner signs in first and
links it.

## Consequences

Without Google credentials the button is not shown. Wanger Hub needs its real issuer, a client registration and an
agreement about what the profile contains.
