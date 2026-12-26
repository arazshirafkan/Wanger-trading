# Configuration

All settings are environment variables, read from `.env` as well. `sh scripts/init-env.sh` writes that file with random secrets;
[.env.example](../.env.example) explains the usual ones. **Secret** values belong in `.env` or the server's secret store, never in Git.

`POSTGRES_PASSWORD` (secret) is used by the container stack. `WANGER_DOMAIN` and `WANGER_HTTP_PORT` set the public name and the
local port. `WEB_CONCURRENCY` sets the number of API processes, see [deployment](DEPLOYMENT.md#more-people).

## Required in production

With `WANGER_ENV=production` the application refuses to start unless these are safe.

| Setting | Default | Meaning |
|---|---|---|
| `WANGER_ENV` | `development` | `development`, `test` or `production` |
| `WANGER_SECRET_KEY` | a development value | **Secret.** At least 32 random characters |
| `WANGER_DATABASE_URL` | local PostgreSQL | **Secret**, it contains the password |
| `WANGER_PUBLIC_URL` | `http://localhost:5173` | Address people open; must be `https` in production |
| `WANGER_ALLOWED_ORIGINS` | `["http://localhost:5173"]` | JSON list; `https` in production |
| `WANGER_COOKIE_SECURE` | `false` | Must be `true` in production |

## Accounts

| Setting | Default | Meaning |
|---|---|---|
| `WANGER_REGISTRATION_ENABLED`, `WANGER_PASSWORD_AUTH_ENABLED` | `true` | Allow new accounts (`false` behind the production overlay); allow passwords |
| `WANGER_SESSION_HOURS`, `WANGER_SESSION_IDLE_HOURS` | 336, 72 | Longest life of a session, and without use |
| `WANGER_RATE_LIMIT_ENABLED` | `true` | Must stay on in production |
| `WANGER_TRUSTED_PROXY_HOPS` | 0 | Reverse proxies in front of the API |
| `WANGER_GOOGLE_CLIENT_ID`, `WANGER_GOOGLE_CLIENT_SECRET` | – | Google sign-in; the second is **secret** |
| `WANGER_GOOGLE_ISSUER` | Google | Changed only by tests |

## Email

| Setting | Default | Meaning |
|---|---|---|
| `WANGER_SMTP_HOST`, `WANGER_SMTP_PORT`, `WANGER_SMTP_FROM` | –, 587, – | Any SMTP server; host and sender switch email on |
| `WANGER_SMTP_SECURITY` | `starttls` | `starttls`, `tls`, or `none` outside production |
| `WANGER_SMTP_USERNAME`, `WANGER_SMTP_PASSWORD` | – | The password is **secret** |

## Outside services

| Setting | Default | Meaning |
|---|---|---|
| `WANGER_TWELVE_DATA_API_KEY` | – | **Secret.** US shares and ETFs, free key |
| `WANGER_DISABLED_SOURCES` | `[]` | Sources not to use: `coinbase`, `kraken`, `fred`, `twelve_data`; see [DATA_LICENSES](DATA_LICENSES.md) |
| `WANGER_PROVIDER_TIMEOUT_SECONDS` | 12 | For one call to a price source |
| `WANGER_AI_BASE_URL`, `WANGER_AI_MODEL` | – | Any OpenAI-compatible endpoint |
| `WANGER_AI_API_KEY` | – | **Secret** |
| `WANGER_AI_IS_LOCAL` | `false` | `true` only if the model runs on your own machine: it removes the question for consent |
| `WANGER_AI_TIMEOUT_SECONDS`, `WANGER_AI_MAX_OUTPUT_TOKENS` | 180, 1500 | Limits of one answer |
| `WANGER_AI_INPUT_COST_PER_MTOK`, `WANGER_AI_OUTPUT_COST_PER_MTOK` | 0 | Prices in US dollars per million tokens |
| `WANGER_AI_DAILY_COST_LIMIT_USD` | 0 | Ceiling for the whole server; 0 allows no spending |

## Operation

| Setting | Default | Meaning |
|---|---|---|
| `WANGER_REDIS_URL` | `redis://localhost:6379/0` | Empty: attempts are counted per process |
| `WANGER_METRICS_TOKEN` | – | **Secret.** Switches `/metrics` on |
| `WANGER_LOG_LEVEL` | `INFO` | |
| `WANGER_UPLOAD_DIR`, `WANGER_MAX_UPLOAD_BYTES`, `WANGER_MAX_REQUEST_BYTES` | `var/uploads`, 5 MB, 8 MB | Images and request size |
| `WANGER_STATIC_DIR` | – | The built web app; set in the container image |
| `WANGER_STRATEGY_SANDBOX_ENABLED` | `true` | Python strategies; needs Linux |
| `WANGER_SANDBOX_CPU_SECONDS`, `WANGER_SANDBOX_MEMORY_MB` | 20, 512 | Limits of one strategy run |
| `WANGER_WORKER_POLL_SECONDS`, `WANGER_PAPER_POLL_SECONDS`, `WANGER_ALERT_POLL_SECONDS` | 2, 15, 30 | How often the worker looks |
| `WANGER_MARKET_DATA_FIXTURE` | `false` | Invented prices for automated tests; refused unless `WANGER_ENV=test` |
| `WANGER_VERSION` | set by the release | Shown in Settings |
