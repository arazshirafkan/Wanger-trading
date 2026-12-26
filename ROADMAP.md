# Roadmap and status

Status words: **done** means built, tested and documented here. **Partly** names what is missing.

| Phase | Subject | Status | Missing or unproven |
|---|---|---|---|
| 0 | Audit and product documents | done | |
| 1 | Foundation: repository, schema, containers, CI | done | |
| 2 | Design system, web app, two languages, themes | done | |
| 3 | Accounts and sessions | partly | Google sign-in never used with real credentials; email tested with a local mail server, not with a provider |
| 4 | Instruments and market data | partly | Shares never tried with a real key; no source for futures prices |
| 5 | Risk engine | done | |
| 6 | Decision guardian | done | |
| 7 | Journal | done | |
| 8 | Performance lab | done | |
| 9 | Paper trading | done | Orders are checked every 15 s; no funding, borrowing cost or liquidation |
| 10 | Portfolio and market regime | done | |
| 11 | Strategy lab | done | One instrument per backtest |
| 12 | AI researcher, ten workflows | done | Tested with small local models; larger or remote ones untried |
| 13 | Decision replay | done | |
| 14 | Learning engine, reports | done | |
| 15 | Indicators, analysis, charts, live prices | done | Shares and ETFs unproven without a key; corporate actions not applied |
| 16 | Scanner, watchlists, alerts | done | Email alerts tested with a local mail server only |
| 17 | Portfolio risk, margin, weekly limit, rebalancing | done | No sector data: no free source with suitable terms |
| 18 | Hardening and release | partly | No public deployment, no outside security review, no hand test with a screen reader |

The evidence is in [docs/RELEASE_READINESS.md](docs/RELEASE_READINESS.md).

## Next

1. Connect the free outside services and test them for real: a Google OAuth client, a Twelve Data key and an SMTP server.
2. Use the product for a few weeks with real habits, and correct what gets in the way.
3. Before other people use it: a security review and permission for the data sources.

## Later, if users ask

Push notifications to phones, more brokers' CSV formats, backtests across several instruments, sign-in
through [Wanger Hub](docs/adr/0007-sign-in-providers.md) once it exists.

## Not planned for version 1

Real orders, broker connections, signals and price forecasts.
