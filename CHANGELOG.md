# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/).

## [Unreleased]

First complete version, 0.1.0. Not deployed or tagged yet.

### Security
- A strategy can no longer fill the worker's memory with output; the other corrections are in `docs/SECURITY_AUDIT.md`.
- Registration is closed behind the production overlay.

### Added
- `check-services` proves Google, Twelve Data and email with the operator's own settings; `create-user` makes accounts.
- `WANGER_DISABLED_SOURCES`, and a reading of every source's licence in `docs/DATA_LICENSES.md`.
- Indicator library checked against TA-Lib, and an analysis of each instrument with evidence, levels, scenarios and limits.
- Charts with 15 indicators, volume profile, drawings, Fibonacci tools, live prices and saved layouts.
- Scanner, watchlists and favourites; alerts on price and indicators, in the app or by email.
- VaR, CVaR, risk contribution, margin, volatility-based sizing, stress scenarios and a weekly loss limit.
- Stop-limit orders, equity curves and results for paper accounts; rebalancing scenarios for portfolios.
- Strategies on several timeframes, optimisation, monthly returns, trade distribution and comparison of backtests.
- Four more research workflows, among them published economic figures from FRED, and an evaluation set.
- A public first page, a command palette, and `/metrics` for a monitor.
- Accounts with password sign-in and optional Google sign-in, sessions, data export and account deletion.
- Address confirmation and password reset by email, and two-step sign-in with recovery codes.
- Instrument registry and market data from Coinbase, Kraken, FRED and Twelve Data, with currency rates from Frankfurter.
- Risk engine, decision guardian with personal rules, and locked decision snapshots.
- Journal with CSV import and export, images and edit history; performance analysis.
- Paper trading with orders, partial fills, a ledger and reconciliation.
- Portfolios, exposure, correlation and market regime.
- Strategy versions as rules or sandboxed Python, backtests and over-fitting diagnostics.
- Decision replay, learning insights, lessons, the AI researcher and reports.
- A web app in English and Persian, light and dark, for phone, tablet and desktop.
- A local language model as an optional part of the container stack.
- Container stack, HTTPS overlay, backup, verified restore, and continuous integration.

### Changed
- Sessions end after three days without use.
- Only the language in use is downloaded.
- The analysis of an instrument is shared for ten seconds, and at most four password hashes are computed at once.
