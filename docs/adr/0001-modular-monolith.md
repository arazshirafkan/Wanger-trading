# ADR-0001: One modular application instead of services

Status: accepted, 25 December 2026

## Context

The product has twelve modules that share users, instruments and prices, and one small team. Separate services would
add network failures and distributed transactions without solving a problem we have.

## Decision

One FastAPI application and one worker share the `backend` package. Modules own their tables and expose services;
pure rules sit in `domain.py`. The specification's sketch had `apps/api` and `packages/ui`: the backend is one
top-level package instead, and the interface components live in `apps/web/src/ui` because only one app uses them.

## Consequences

Simple to run and test. A module that must scale alone can be split off along its service boundary.
