# Contributing

Set up the project as described in the [README](README.md#develop). Before you push:

```sh
uv run ruff format . && uv run ruff check . && uv run mypy
uv run pytest -n 4
uv run python scripts/check_docs.py
cd apps/web && npm run typecheck && npm run lint && npm test && npm run build && npm run e2e
```

If you change the API, regenerate the contract and its types:

```sh
uv run python -m backend.cli openapi packages/contracts/openapi.json && npm run gen:api --prefix apps/web
```

## Rules

1. Money is `Decimal`, never `float`. A new formula needs a worked example in `tests/financial` and an entry in
   [RISK_ENGINE_SPEC](docs/RISK_ENGINE_SPEC.md).
2. A value that is not known is shown as not known. No sample prices or placeholder results outside `tests`.
3. No visible text in components. Add it to `en.ts` **and** `fa.ts`; a test compares them.
4. Every query on user data filters by the owner. A new resource joins the isolation test.
5. No real orders and no broker credentials ([ADR-0006](docs/adr/0006-paper-trading-only.md)).
6. Never edit a migration that has been released, and never delete user data in one.
7. Do not skip a failing test or loosen a security check to get a green build.
8. Never commit `.env`, tokens, real trades or anybody's personal data.

Branch from `main`, keep a change to one subject, and say in the pull request what you checked and what you did not.
Decisions that are hard to reverse get a short record in [docs/adr](docs/adr/README.md).

Contributions are accepted under the project's [licence](LICENSE).
