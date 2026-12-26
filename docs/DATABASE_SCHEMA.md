# Database schema

PostgreSQL 16. The columns, constraints and indexes are defined by the models in `backend/modules/*/models.py` and
created by the revisions in `migrations/versions`; this page explains what the tables are for.
**A** marks append-only tables, which the database itself protects ([ADR-0009](adr/0009-append-only-history.md)).

## Accounts and access

| Table | Contents | |
|---|---|---|
| `users` | Accounts and preferences |  |
| `identities` | External sign-in identities |  |
| `email_tokens` | One-time links sent by email, hashed |  |
| `sessions` | Signed-in sessions, token hashed |  |
| `entitlements` | Plan and overrides per user |  |
| `usage_records` | Daily use of metered limits |  |
| `audit_logs` | Security-relevant actions | A |
| `notifications` | In-app notices |  |

## Instruments and market data

| Table | Contents | |
|---|---|---|
| `instruments` | Registry; `owner_id` is empty for shared ones |  |
| `instrument_specs` | Multiplier, tick, step, minimums |  |
| `assets` | Currencies and coins |  |
| `exchanges` | Markets with calendar and time zone |  |
| `data_sources` | Health of each price source |  |
| `quotes` | Latest quote per instrument |  |
| `candles` | Price bars |  |
| `candle_coverage` | The contiguous range held per series |  |
| `ingestion_jobs` | Downloads and rejected rows |  |
| `fx_rates` | Daily currency rates |  |
| `regime_snapshots` | Computed regimes |  |
| `market_snapshots` | Latest scanner reading per instrument and timeframe |  |
| `macro_observations` | Published economic figures from FRED |  |

## Watching the market

| Table | Contents | |
|---|---|---|
| `watchlists` | Named lists; one per user holds the favourites |  |
| `watchlist_items` | Instruments of a list, in the user's order |  |
| `alerts` | Conditions to watch and their state |  |
| `alert_events` | Each time an alert fired, with the readings that caused it |  |
| `chart_drawings` | Lines, levels, Fibonacci tools and notes on a chart |  |
| `chart_layouts` | Saved arrangements of up to four charts |  |

## Decisions and risk

| Table | Contents | |
|---|---|---|
| `trade_theses` | Decisions: the plan and its state |  |
| `decision_snapshots` | The locked copy with its SHA-256 | A |
| `decision_checks` | Each check of a locked decision | A |
| `decision_events` | Timeline of a decision | A |
| `replay_sessions` | The user's review of a decision |  |
| `user_rules` | Personal trading rules |  |
| `guardian_settings` | The user's check weights |  |
| `risk_profiles` | Equity and costs |  |
| `risk_limits` | Limits of a profile |  |
| `risk_assessments` | Saved risk calculations |  |
| `exposures` | Exposure history of paper accounts |  |

## Paper trading

| Table | Contents | |
|---|---|---|
| `paper_accounts` | Simulated accounts and their cost model |  |
| `paper_orders` | Simulated orders |  |
| `paper_executions` | Simulated fills with their assumptions | A |
| `paper_positions` | Open and closed positions |  |
| `ledger_entries` | Every movement of simulated money | A |
| `paper_equity` | Equity curve of each account, with the deposits so far |  |

## Journal and learning

| Table | Contents | |
|---|---|---|
| `trades` | Journal entries |  |
| `executions` | Fills of a journal trade |  |
| `trade_revisions` | Previous values of edited trades | A |
| `tags` | Journal tags |  |
| `trade_tags` | Trade to tag |  |
| `attachments` | Image records; files are in the upload directory |  |
| `import_batches` | CSV files being checked, and their reports |  |
| `learning_insights` | Detected patterns with their evidence |  |
| `lesson_progress` | Completed lessons |  |

## Portfolio, strategies and research

| Table | Contents | |
|---|---|---|
| `portfolios` | Portfolios and cash |  |
| `portfolio_positions` | Holdings |  |
| `portfolio_valuations` | One stored value per day |  |
| `strategies` | Strategy names and state |  |
| `strategy_versions` | Immutable strategy definitions | A |
| `strategy_parameters` | Parameters with their ranges | A |
| `backtest_runs` | Runs, settings and data description |  |
| `backtest_results` | Equity, trades and diagnostics |  |
| `backtest_metrics` | Metrics per segment |  |
| `research_sessions` | Research conversations |  |
| `research_messages` | Questions and answers |  |
| `citations` | Facts behind each answer |  |
| `ai_usage` | Tokens, cost and result of each model call |  |
| `reports` | Saved report contents |  |

## System

| Table | Contents | |
|---|---|---|
| `jobs` | Durable background work |  |
| `worker_heartbeats` | Which workers are alive |  |

## Conventions

- Keys are UUIDs. Times are `timestamptz` in UTC. Money, prices and quantities are `NUMERIC(38,18)`.
- Every table with personal data has a `user_id`, or belongs to a row that has one, with `ON DELETE CASCADE`.
- Check constraints repeat the important rules, so a bug in the application cannot store an impossible state.
- The balance of a paper account is not a column. It is the sum of `ledger_entries`.

## Differences from the original outline

| Outline | Here | Reason |
|---|---|---|
| `orders` | `executions` and `paper_orders` | A journal trade records fills; only paper trading has orders |
| `behavioral_patterns` | `learning_insights` | One kind of finding, one table |
| `replay_events`, `replay_snapshots` | computed | [ADR-0008](adr/0008-replay-review-is-separate.md) |

## Retention

| Data | Kept |
|---|---|
| Everything the user entered | Until the user deletes it or the account |
| Bars of 1 and 5 minutes | 90 days; other bars stay |
| Finished jobs | 14 days |
| Download records | 30 days |
| Equity curve of paper accounts | Every point for a while, then thinned out |
| Unfinished CSV imports | The file's contents are removed after one day |
| Expired sessions and email links | Removed hourly; a session also ends after three days without use |
| `audit_logs` | Until the account is deleted |

Deleting an account removes its rows and files at once. Backups made earlier still contain them until they expire, so
choose how long backups are kept accordingly.

## Migrations

`alembic upgrade head` runs before the application starts and takes a lock, so two containers cannot collide. Integration
tests run every revision up, down and up again, and check that the models and the database agree.
