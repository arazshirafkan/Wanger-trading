# Architecture

One Python application split into modules, one background worker, one PostgreSQL database and a React app.
The reasons are in [docs/adr](docs/adr/README.md).

```mermaid
flowchart LR
  B[Browser: React app] -->|same-origin JSON, session cookie| A[API: FastAPI]
  A --> P[(PostgreSQL)]
  W[Worker] --> P
  A -.->|rate limits, optional| R[(Redis)]
  A -->|live prices, server-sent events| B
  A --> M[Market and FX sources]
  W --> M
  A -.->|optional, with consent| L[Language model]
  W --> S[Strategy sandbox process]
  A --> S
```

## Layout

| Path | Contents |
|---|---|
| `apps/web` | React, TypeScript, Vite and Tailwind. `src/i18n` holds every visible string in both languages |
| `backend/core` | Settings, database, money, errors, security, logging, storage |
| `backend/modules/*` | One folder per module: `domain.py` (pure rules), `service.py` (use cases), `router.py`, `models.py` |
| `backend/adapters` | Outside services: market data, currency rates, language models |
| `backend/api` | Application assembly, request dependencies, health |
| `backend/workers` | Durable jobs and periodic tasks |
| `packages/sdk` | The small library that user strategies import |
| `packages/contracts` | The generated OpenAPI contract; the web app's types come from it |
| `migrations` | Alembic revisions |
| `infrastructure`, `scripts` | HTTPS overlay, backup and restore, document checks |

`domain.py` files take values and return values. They have no database, network or clock, which is what makes the
financial reference tests exact.

## How a request is handled

1. Middleware gives it an id, limits its size and later adds the security headers.
2. `backend/api/deps.py` loads the session, checks the CSRF token on writes and applies rate limits.
3. The router validates input with Pydantic and calls a service. Every query on user data filters by the owner;
   another person's id gives 404.
4. The transaction commits **before** the response is sent, so a success seen by the browser is saved.
5. Errors always have the shape in [the API contract](docs/API_CONTRACT.md#errors).

## The worker

| Task | Interval | Notes |
|---|---|---|
| Jobs: backtest, trade enrichment, learning, currency rebasing | 2 s poll | Claimed with `SKIP LOCKED`, retried with back-off |
| Paper orders | 15 s | One worker at a time, by advisory lock |
| Alerts | 30 s | Fire once when a condition becomes true; an unknown value never fires |
| Scanner | 60 s | Measures what is due, oldest first |
| Equity curves | 15 min | A gap when an account cannot be valued |
| Portfolio and exposure history | hourly | One stored value per day |
| Clean-up | hourly | [Retention rules](docs/DATABASE_SCHEMA.md#retention) |

Live prices are explained in [ADR-0013](docs/adr/0013-live-prices.md). Several workers may run. If one dies, its jobs return to the queue after 15 minutes.

## Rules that hold everywhere

- **Money is exact.** `Decimal` in Python, `NUMERIC(38,18)` in PostgreSQL, strings in JSON
  ([ADR-0004](docs/adr/0004-decimal-money-float-statistics.md)).
- **Unknown is not zero.** A missing price, rate or stop gives "not available" with a reason.
- **History cannot be edited.** Decisions, ledgers and executions are append-only in the database itself.
- **Decision, execution and outcome are separate** in storage, in calculations and on screen.
- **A degraded service says so.** Stale quotes are labelled and never fill an order. A price from a replacement venue is
  labelled and only shown.
- **Load waits in a queue.** 16 requests are worked on at once and 4 slow ones beside them; the others wait without holding
  a thread or a connection. Results that are the same for everybody are shared for ten seconds.
