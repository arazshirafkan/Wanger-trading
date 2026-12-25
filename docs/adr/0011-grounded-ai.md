# ADR-0011: Language-model text must be backed by facts

Status: accepted, 25 December 2026

## Context

Language models state wrong numbers confidently, and private trades should not leave the server unasked.

## Decision

The researcher first collects facts with fixed code and gives rule-based readings. A configured model may then explain
them; its answer is discarded unless every number and citation matches the fact sheet. A remote model needs the user's
consent and a daily cost ceiling set by the operator.

## Consequences

The product is complete without a model. Good answers are sometimes discarded. A wrong conclusion drawn from right
numbers can still pass, so statements are labelled as interpretation or speculation.
