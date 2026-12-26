# Release readiness

Version 0.1.0, 26 December 2026.

**Ready** for personal use on one's own computer. **Not ready** for the public: see [open points](#open-points).

## Evidence

| Check | Result |
|---|---|
| Backend tests with real PostgreSQL and Redis | 285 passed |
| Frontend unit tests | 16 passed |
| Browser tests on the built application | 15 passed in each of Chromium, Firefox and WebKit (Safari's engine), among them the full twelve-step path |
| Real market-data providers | 4 passed (Coinbase, Kraken, FRED, Frankfurter) |
| Real language model | Answers in English and Persian through the whole container stack ([details](AI_POLICY.md#free-ways-to-connect-a-model)) |
| Production mode | Run behind Caddy with HTTPS on `localhost` |
| Formatting, lint, types | clean in both languages |
| Migrations | up, down and up again; models and database agree |
| Containers | stack built and healthy; read-only, no capabilities, unprivileged user |
| Backup | restored into a side database and into a new server; 63 comparisons equal; a damaged file was refused |
| Known vulnerabilities | none in Python or JavaScript packages |
| Secrets in the Git history | none |
| Accessibility | no WCAG 2.1 A or AA finding by axe on 18 pages in each language |

## Performance

Measured on one 4-core development machine with a journal of 5,000 trades, middle of five calls. Other work ran on the machine at times, so treat the
differences as approximate:

| Action | Before tuning | After |
|---|---|---|
| Import 5,000 trades from CSV | 22.8 s | 4.4 s |
| Performance lab | 0.90 s | 0.61 s |
| Overview | 0.91 s, 218 KB | 0.62 s, 20 KB |
| Learning centre | 1.6 s | 0.54 s |
| Journal page | 0.04 s | 0.05 s |

The first page load transfers about 150 KB of compressed script; the price chart adds 59 KB when it is opened.

**Many people at once** (`scripts/load_test.py`, one server process, the test client on the same four cores; each person
does something about once a second):

| People | Median | 95 % under | Errors |
|---|---|---|---|
| 50 | 17 ms | 50 ms | 0 |
| 100 | 86 ms | 0.3 s | 0 |
| 200 | 0.9 s | 2.6 s | 0 |

The first run of this test locked the server up at 50 people: threads waited for database connections whose holders
waited for threads. Requests now queue before they take either, and `tests/integration/test_load.py` guards it.

## Security review

A self-review of the code, not an independent one. Problems found and corrected during development:

| Found | Correction |
|---|---|
| `TRUNCATE` bypassed the append-only protection | A statement trigger, migration 0003 |
| Uploaded photos kept their location and camera data although the interface promised otherwise | Metadata and appended data are removed. 833 random images stayed pixel-identical; damaged files are refused |
| Several escape tests for the strategy sandbox passed without reaching the sandbox | Rewritten to attack the kernel filter directly |
| The imaging library first used for that had a published vulnerability without a fix | CI refused the build; the library was removed, not exempted |

Remaining limits are listed in [SECURITY.md](../SECURITY.md#known-limits).

## Open points

| Point | Needs |
|---|---|
| Google sign-in | A client id and secret from Google Cloud Console (free) |
| Shares and ETFs | A Twelve Data key (free) |
| Email through a real provider | The settings of an SMTP server |
| Public deployment | The owner's decision, a server and a domain |
| Data display to others | Permission under the terms of each source |
| Independent security review | A reviewer |
