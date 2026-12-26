# Release readiness

Version 0.1.0, 26 December 2026.

**Ready** for personal use on one's own computer. **Not ready** for the public: see [open points](#open-points).

## Evidence

| Check | Result |
|---|---|
| Backend tests with real PostgreSQL and Redis | 495 passed |
| Frontend unit tests | 25 passed |
| Browser tests on the built application | 27 in each of Chromium, Firefox and WebKit (Safari's engine) |
| Real market-data providers | 4 passed (Coinbase, Kraken, FRED, Frankfurter) |
| Real live prices | 37 price events in 20 seconds from Coinbase and Kraken through the server; both lines closed after the reader left |
| Real language model | `gemma3:4b`, 12 tests ([details](AI_POLICY.md#free-ways-to-connect-a-model)) |
| Container stack | Built, started with two API processes, healthy |
| Production mode | Run behind Caddy with HTTPS on `localhost`, for the version before the upgrade; the overlay is validated by CI |
| Formatting, lint, types | Clean in both languages |
| Migrations | Up, down and up again; models and database agree |
| Backup | Verified, and restored into an empty database; 73 comparisons equal. A target that holds files was refused |
| Known vulnerabilities | None in Python or JavaScript packages |
| Secrets in the Git history | None |
| Accessibility | No WCAG 2.1 A or AA finding by axe on 23 pages in each language |

**Not tested:** Google sign-in, Twelve Data and an email provider with real accounts; a public server; Safari itself; a screen
reader used by a person; runs over days.

## Performance

`scripts/load_test.py` against one API process and one worker on a four-core machine that also ran the database and the
test client. Each person does something about once a second: eleven kinds of reading, among them the analysis of an
instrument, and new trades.

| People | Requests/s | Median | 95 % under | 99 % under | Errors | Processor cores | Memory | Database connections |
|---|---|---|---|---|---|---|---|---|
| 10 | 8 | 11 ms | 24 ms | 227 ms | 0 | 0.3 | 381 MB | 10 |
| 50 | 42 | 12 ms | 38 ms | 106 ms | 0 | 1.2 | 383 MB | 15 |
| 100 | 78 | 34 ms | 353 ms | 497 ms | 0 | 1.9 | 601 MB | 24 |
| 200 | 85 | 674 ms | 2.1 s | 2.7 s | 0 | 2.3 | 594 MB | 23 |
| 200, two API processes | 113 | 49 ms | 1.2 s | 4.0 s | 0 | 1.9 | 903 MB | 49 |

**Limits.** One process is comfortable up to about 100 people. When 400 people registered within ten seconds, some were turned
away with 503 and `retry-after`; nothing locked up. Invented prices were used, so the speed of outside sources is not included.

What this test found and what was done:

| Found | Correction | Effect |
|---|---|---|
| Threads waited for database connections whose holders waited for threads; the server locked up at 50 people | Requests queue before they take either; `tests/integration/test_load.py` guards it | No lock-up since |
| The same analysis was computed for each person | Shared for ten seconds | Median at 100 people from 886 ms to 34 ms |
| Many sign-ins at once took 64 MB each | At most four at a time | Peak at 200 people from 1.2 GB to 0.6 GB |

With a journal of 5,000 trades (measured before the upgrade): import 4.4 s, performance lab 0.61 s, overview 0.62 s. The first page
load transfers about 97 KB of compressed script in English; charts and other pages load when they are opened.

## Security review

A self-review of the code, not an independent one. Problems found and corrected during development:

| Found | Correction |
|---|---|
| `TRUNCATE` bypassed the append-only protection | A statement trigger, migration 0003 |
| Uploaded photos kept their location and camera data although the interface promised otherwise | Metadata and appended data are removed. 833 random images stayed pixel-identical; damaged files are refused |
| Several escape tests for the strategy sandbox passed without reaching the sandbox | Rewritten to attack the kernel filter directly |
| A new route could be added without a cross-user test | The test compares its list with the API contract and fails |
| Sessions stayed valid for 14 days even when unused | They end after three unused days |
| Many sign-ins at once could fill the memory | At most four password hashes at a time |
| The imaging library first used for that had a published vulnerability without a fix | CI refused the build; the library was removed, not exempted |

Remaining limits are listed in [SECURITY.md](../SECURITY.md#known-limits).

## Open points

| Point | Needs |
|---|---|
| Google sign-in | A client id and secret from Google Cloud Console (free) |
| Shares and ETFs | A Twelve Data key (free) |
| Email through a real provider | The settings of an SMTP server |
| Futures prices, sector data, corporate actions | A source that is free and permits the use; none is known |
| Public deployment | The owner's decision, a server and a domain |
| Data display to others | Permission under the terms of each source |
| Independent security review | A reviewer |
