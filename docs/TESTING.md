# Testing

| Kind | Where | Outside services | Command |
|---|---|---|---|
| Unit | `tests/unit`, `apps/web/src/**/*.test.*` | none | `uv run pytest tests/unit`, `npm test` |
| Financial reference | `tests/financial` | none | `uv run pytest tests/financial` |
| Researcher evaluation | `tests/evaluation` | PostgreSQL | `uv run pytest tests/evaluation` |
| Integration, **real** database and Redis | `tests/integration` | PostgreSQL, Redis | `uv run pytest tests/integration` |
| Integration, **mocked** providers | `tests/integration/test_external_mocks.py` | simulated HTTP answers | same |
| Security | `tests/security` | PostgreSQL | `uv run pytest tests/security` |
| Browser | `apps/web/e2e` | PostgreSQL, deterministic test market | `npm run e2e` |
| **Real external providers** | `tests/external` | Coinbase, Kraken, FRED, Frankfurter; a language model if one is configured | `uv run pytest -m external tests/external` |

All but the last are required. The last runs weekly and on demand, because an outage elsewhere must not block a change.

## Set-up

Tests need a database whose user may create databases. The default is
`postgresql+psycopg://wanger:wanger@localhost:5432/wanger_test`; set `WANGER_TEST_DATABASE_URL` to change it. Names must
contain `test`, and the test tools refuse to recreate any other database.

Browser tests start the whole application themselves. Run `npm run build` in `apps/web` first, and
`npx playwright install chromium` once. CI repeats them in the engines of Firefox and Safari
(`WANGER_E2E_BROWSERS=firefox,webkit`).

## What the financial tests compare with

Expected values are worked out by hand or by a second, independent method, not copied from the program's output. They cover
long and short, currencies, contract multipliers, fees, slippage, partial fills, rounding, very large and very small
values, and invalid input. Indicators are compared with TA-Lib as well.

## Load

```sh
python scripts/load_test.py http://localhost:8100 --users 100 --seconds 30 --pid <server> --database postgresql://…
```

It reports the median, 95 % and 99 % response times, errors, processor, memory and database connections. Use it only against
your own test installation. The server of the browser tests (`python -m tests.e2e_server`) is suitable.

## What the browser tests cover

- The full path: sign up, portfolio, holding, plan, blocked plan, sizing, commitment, paper order, fill, close, journal,
  performance, replay, export.
- CSV import with a bad row, a backtest, refused Python, hostile text, and one user opening another's trade.
- Confirming an address and resetting a password through real emails; setting up, using and removing two-step sign-in.
- Charts with indicators and drawings, analysis, scanner, watchlists, an alert that fires, saved layouts, stop-limit orders,
  rebalancing, risk tools and the comparison of backtests.
- Every page in English/light and Persian/dark: WCAG 2.1 A and AA rules with axe, no raw `undefined` or untranslated
  controls. All pages at 360 px without sideways scrolling.
- Any script error or content-security violation fails the test.

## Not covered

- Real Google sign-in: no credentials exist; it is tested against a simulated provider. Remote language models: only local
  ones were tried.
- Twelve Data against the real service: no key exists.
- The Safari application itself (its engine is tested), screen readers by hand, and runs over days.
