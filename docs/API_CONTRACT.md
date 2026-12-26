# API contract

The exact contract is generated from the code: [`packages/contracts/openapi.json`](../packages/contracts/openapi.json).
CI fails when it, or the web app's types, are out of date. In development, browse it at `/api/v1/docs`.

## Conventions

- The base path is `/api/v1`. Bodies are JSON; times are ISO 8601 in UTC.
- **Money, prices and quantities are strings**, such as `"0.10"`, in both directions. Statistics are numbers.
- `null` means unknown or not applicable, never zero.
- Unknown fields are rejected with 422.
- Lists that can grow take `limit` and `offset`.

## Session

`POST /api/v1/auth/login` sets the session cookie and returns a `csrf_token`. Send the token as `x-csrf-token` on every
`POST`, `PUT`, `PATCH` and `DELETE`. `GET /api/v1/auth/session` returns it again after a page reload.

With two-step sign-in, a login without `code` answers 401 `mfa_required`; send the same request again with the code.

## Errors

```json
{"error": {"code": "stop_wrong_side", "message": "...", "field": "stop_loss", "params": {}, "request_id": "..."}}
```

Clients should act on `code`; `message` is for developers and always English. `request_id` also appears in the logs and
in the `x-request-id` header.

| Status | Meaning |
|---|---|
| 401 | Not signed in, or the session ended |
| 402 | A limit of the plan is reached; `params` names it. Nothing is charged |
| 403 | CSRF token missing or wrong, or not allowed |
| 404 | Does not exist **or belongs to someone else** |
| 409 | Conflicts with the current state, for example a locked decision |
| 422 | Invalid input; `field` names it |
| 429 | Rate limit |
| 503 | An outside source or optional feature is not available, nothing was invented in its place; or `server_busy`: try again after `retry-after` seconds |

## Main routes

| Area | Routes |
|---|---|
| Plan | `POST /api/v1/decisions`, `POST /api/v1/decisions/{id}/assess`, `POST /api/v1/decisions/{id}/commit` |
| Analysis | `GET /api/v1/analysis/{id}`, `GET /api/v1/analysis/{id}/series` with `names=sma:50,rsi:14`, `GET /api/v1/analysis/indicators` |
| Live prices | `GET /api/v1/market/stream` with `ids=…`: server-sent events `ticks` and `state` |
| Scanner, watchlists, alerts | `GET /api/v1/scanner`, `GET /api/v1/watchlists`, `POST /api/v1/alerts` |
| Portfolio risk | `GET /api/v1/risk/analytics/{scope}/{id}`, `POST /api/v1/portfolios/{id}/rebalance` |
| Paper order | `POST /api/v1/paper/accounts/{id}/orders`: `client_key` makes a repeated request safe |
| Ledger check | `GET /api/v1/paper/accounts/{id}/reconciliation` |
| CSV import | `POST /api/v1/journal/imports`, `POST /api/v1/journal/imports/{id}/validate`, `POST /api/v1/journal/imports/{id}/commit` |
| Backtest | `POST /api/v1/backtests` queues a run; poll `GET /api/v1/backtests/{id}`; `GET /api/v1/backtests/compare` puts runs side by side |
| Replay | `GET /api/v1/replay/{id}` |
| Export | `GET /api/v1/me/export` |

`GET /health` says the process runs. `GET /ready` reports the database, Redis and the worker.

## Compatibility

Until 1.0 the contract may change; the changelog names breaking changes. From 1.0 on, breaking changes need `/api/v2`.
